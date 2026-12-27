from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile as StarletteUploadFile

from backend.database import get_db
from backend.dependencies import APIError, get_session_id
from backend.models import (
    FixedCommitment,
    PurchaseAssessment,
    PurchaseOverride,
    SavingsGoal,
    Transaction,
    UserProfile,
)
from backend.schemas.common import AccountType, Category, Recommendation, UrgencyLevel
from backend.schemas.purchase import (
    AffordabilityMath,
    ExcuseEvaluation,
    PurchaseAssessRequest,
    PurchaseAssessResponse,
    PurchaseExplanation,
    PurchaseItemSummary,
    PurchaseOverrideRequest,
    PurchaseOverrideResponse,
)
from backend.services.finance_engine import (
    compute_purchase_affordability,
    compute_regret_summary,
    format_iso_utc,
)
from backend.services.pii_guard import scrub_pii
from backend.services.sarvam_service import SUPPORTED_LANGUAGES, sarvam_service

router = APIRouter(prefix="/purchase", tags=["Impulse Purchase Engine"])

ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB


def _parse_enum_or_422(enum_cls, raw_val: str, field_name: str):
    try:
        return enum_cls(raw_val.strip().lower())
    except ValueError as exc:
        allowed = ", ".join(e.value for e in enum_cls)
        raise APIError(
            422,
            "VALIDATION_ERROR",
            f"Invalid field '{field_name}': expected one of [{allowed}].",
        ) from exc


@router.post("/assess", response_model=PurchaseAssessResponse)
@router.post("/evaluate", response_model=PurchaseAssessResponse, include_in_schema=True)
async def assess_purchase(
    request: Request,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> PurchaseAssessResponse:
    """
    Evaluate a prospective purchase via:
      - application/json (manual entry)
      - multipart/form-data (product screenshot processed strictly in-memory via Sarvam Vision + optional overrides)
    """
    content_type = (request.headers.get("content-type") or "").lower()

    input_source: str = "manual"
    item_name: Optional[str] = None
    amount: Optional[float] = None
    category: Category = Category.OTHER
    account: AccountType = AccountType.BANK
    urgency: UrgencyLevel = UrgencyLevel.LOW
    notes: Optional[str] = None
    requested_lang: Optional[str] = None
    include_tts: bool = False
    use_cloned_voice: bool = False
    ocr_fallback = False

    if "multipart/form-data" in content_type:
        form = await request.form()
        image_field = form.get("image")

        if isinstance(image_field, StarletteUploadFile):
            mime = (image_field.content_type or "").lower()
            if mime not in ALLOWED_IMAGE_TYPES:
                raise APIError(
                    422,
                    "VALIDATION_ERROR",
                    f"Unsupported image type '{mime or 'unknown'}'. Allowed: image/png, image/jpeg, image/webp.",
                )
            file_bytes = await image_field.read()
            if not file_bytes:
                raise APIError(422, "VALIDATION_ERROR", "Uploaded product screenshot is empty.")
            if len(file_bytes) > MAX_IMAGE_BYTES:
                raise APIError(422, "VALIDATION_ERROR", "Image exceeds maximum allowed size of 5 MB.")

            extracted, ocr_fallback = sarvam_service.extract_receipt_image(
                file_bytes=file_bytes,
                filename=image_field.filename or "product.png",
                content_type=mime,
            )
            input_source = "screenshot"
            item_name = extracted.merchant
            amount = extracted.amount
            category = extracted.category
            account = extracted.account

        # Optional form overrides
        raw_name = form.get("item_name")
        if isinstance(raw_name, str) and raw_name.strip():
            item_name = raw_name.strip()[:200]

        raw_amount = form.get("amount")
        if isinstance(raw_amount, str) and raw_amount.strip():
            try:
                amount = float(raw_amount.strip())
            except ValueError as exc:
                raise APIError(422, "VALIDATION_ERROR", "Invalid field 'amount': must be a number.") from exc

        raw_category = form.get("category")
        if isinstance(raw_category, str) and raw_category.strip():
            category = _parse_enum_or_422(Category, raw_category, "category")

        raw_account = form.get("account")
        if isinstance(raw_account, str) and raw_account.strip():
            account = _parse_enum_or_422(AccountType, raw_account, "account")

        raw_urgency = form.get("urgency")
        if isinstance(raw_urgency, str) and raw_urgency.strip():
            urgency = _parse_enum_or_422(UrgencyLevel, raw_urgency, "urgency")

        raw_notes = form.get("notes")
        if isinstance(raw_notes, str) and raw_notes.strip():
            notes = raw_notes.strip()[:500]

        raw_lang = form.get("language_code")
        if isinstance(raw_lang, str) and raw_lang.strip():
            requested_lang = raw_lang.strip()

        raw_tts = form.get("include_tts")
        if isinstance(raw_tts, str) and raw_tts.strip().lower() in ("true", "1", "yes"):
            include_tts = True

        raw_clone = form.get("use_cloned_voice")
        if isinstance(raw_clone, str) and raw_clone.strip().lower() in ("true", "1", "yes"):
            use_cloned_voice = True

        if not item_name or amount is None or amount <= 0:
            raise APIError(
                422,
                "VALIDATION_ERROR",
                "Provide either a readable product screenshot ('image') or both 'item_name' and positive 'amount'.",
            )
    else:
        try:
            body = await request.json()
        except Exception as exc:
            raise APIError(422, "VALIDATION_ERROR", "Request body must be valid JSON or multipart/form-data.") from exc

        try:
            payload = PurchaseAssessRequest.model_validate(body)
        except ValidationError as exc:
            first = exc.errors()[0] if exc.errors() else {}
            loc = ".".join(str(p) for p in first.get("loc", []))
            msg = f"Invalid field '{loc}': {first.get('msg', 'validation failed')}" if loc else "Validation error."
            raise APIError(422, "VALIDATION_ERROR", msg) from exc

        item_name = payload.item_name
        amount = payload.amount
        category = payload.category
        account = payload.account
        urgency = payload.urgency
        notes = payload.notes
        requested_lang = payload.language_code
        include_tts = payload.include_tts
        use_cloned_voice = payload.use_cloned_voice

    profile = db.query(UserProfile).filter(UserProfile.session_id == session_id).first()
    effective_lang = requested_lang or (profile.preferred_language if profile else "en-IN")
    if effective_lang not in SUPPORTED_LANGUAGES:
        allowed = ", ".join(SUPPORTED_LANGUAGES.keys())
        raise APIError(422, "VALIDATION_ERROR", f"Unsupported language_code '{effective_lang}'. Supported: [{allowed}].")

    affordability_dict = compute_purchase_affordability(
        db,
        session_id=session_id,
        amount=float(amount),
        account=account.value,
    )
    regret_summary = compute_regret_summary(db, session_id)
    matching_regret = next(
        (r for r in regret_summary["recent_regrets"] if r["category"] == category.value),
        regret_summary["recent_regrets"][0] if regret_summary["recent_regrets"] else None,
    )

    item_summary_dict = {
        "item_name": item_name,
        "amount": round(float(amount), 2),
        "category": category.value,
        "account": account.value,
        "urgency": urgency.value,
        "regret_memory": {
            "regret_count": regret_summary["regret_count"],
            "regret_total": regret_summary["regret_total"],
            "top_regret_item": matching_regret["merchant"] if matching_regret else None,
            "top_regret_note": matching_regret.get("note") if matching_regret else None,
        },
    }

    decision = sarvam_service.assess_purchase_decision(item_summary_dict, affordability_dict)
    recommendation: Recommendation = decision["recommendation"]
    probabilities = decision["probabilities"]
    explanation_dict = dict(decision["explanation"])
    fallback_used = bool(decision["fallback_used"]) or ocr_fallback

    # Weaponize past regrets on WAIT/AVOID verdicts so the user gets a receipt-backed reminder
    if (
        recommendation in (Recommendation.WAIT, Recommendation.AVOID)
        and regret_summary["regret_total"] > 0
        and "regret" not in (explanation_dict.get("reasoning") or "").lower()
    ):
        top_item_str = f" — including {matching_regret['merchant']}" if matching_regret else ""
        regret_line = (
            f" Regret check: you already regretted ₹{round(regret_summary['regret_total']):,} "
            f"across {regret_summary['regret_count']} buy(s){top_item_str}."
        )
        explanation_dict["reasoning"] = f"{explanation_dict.get('reasoning', '').strip()}{regret_line}".strip()

    now = datetime.now(timezone.utc)
    assessment_id = f"asmt_{uuid.uuid4().hex[:10]}"

    record = PurchaseAssessment(
        id=assessment_id,
        session_id=session_id,
        input_source=input_source,
        item_name=item_name,
        amount=float(amount),
        category=category.value,
        account=account.value,
        urgency=urgency.value,
        notes=notes,
        recommendation=recommendation.value,
        prob_buy=float(probabilities["BUY"]),
        prob_wait=float(probabilities["WAIT"]),
        prob_avoid=float(probabilities["AVOID"]),
        affordability_math_json=json.dumps(affordability_dict),
        explanation_json=json.dumps(explanation_dict),
        fallback_used=fallback_used,
        created_at=now,
    )
    db.add(record)
    db.commit()

    translation_fallback = False
    if effective_lang != "en-IN":
        tr_head = sarvam_service.translate_text(explanation_dict["headline"], effective_lang)
        tr_reas = sarvam_service.translate_text(explanation_dict["reasoning"], effective_lang)
        tr_act = sarvam_service.translate_text(explanation_dict["suggested_action"], effective_lang)
        explanation_dict = {
            "headline": tr_head["translated_text"],
            "reasoning": tr_reas["translated_text"],
            "suggested_action": tr_act["translated_text"],
        }
        translation_fallback = (
            tr_head["translation_fallback"]
            or tr_reas["translation_fallback"]
            or tr_act["translation_fallback"]
        )

    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available = False
    voice_source: Optional[str] = None

    should_speak = include_tts or (
        bool(profile and profile.cloned_voice_id) and recommendation in (Recommendation.WAIT, Recommendation.AVOID)
    )
    if should_speak:
        spoken_msg = f"{explanation_dict['headline']} {explanation_dict['suggested_action']}"
        if profile and profile.cloned_voice_id and (use_cloned_voice or recommendation in (Recommendation.WAIT, Recommendation.AVOID)):
            tts = sarvam_service.synthesize_cloned_speech(
                spoken_msg, voice_id=profile.cloned_voice_id, language_code=effective_lang
            )
            voice_source = tts.get("voice_source")
        else:
            tts = sarvam_service.synthesize_speech(spoken_msg, language_code=effective_lang)
            voice_source = "bulbul" if tts["tts_available"] else None
        audio_base64 = tts["audio_base64"]
        audio_mime_type = tts["audio_mime_type"]
        tts_available = bool(tts["tts_available"])

    return PurchaseAssessResponse(
        assessment_id=assessment_id,
        input_source=input_source,  # type: ignore[arg-type]
        item=PurchaseItemSummary(
            item_name=item_name,
            amount=round(float(amount), 2),
            category=category,
            account=account,
            urgency=urgency,
        ),
        recommendation=recommendation,
        probabilities=probabilities,
        affordability_math=AffordabilityMath(**affordability_dict),
        explanation=PurchaseExplanation(**explanation_dict),
        can_park_in_shield=True,
        requires_convince_me_gate=(recommendation != Recommendation.BUY),
        fallback_used=fallback_used,
        language_code=effective_lang,
        translation_fallback=translation_fallback,
        audio_base64=audio_base64,
        audio_mime_type=audio_mime_type,
        tts_available=tts_available,
        voice_source=voice_source,  # type: ignore[arg-type]
        created_at=format_iso_utc(now),
    )


@router.post("/{assessment_id}/override", response_model=PurchaseOverrideResponse)
async def override_purchase_assessment(
    assessment_id: str,
    request: Request,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> PurchaseOverrideResponse:
    """
    'Convince Me First' voice/text override gate:
      - Accepts application/json (reason_text) OR multipart/form-data (audio via Saaras v4 codemix in-memory, or reason_text).
      - Re-evaluates via sarvam-prism + sarvam-105b-conversations grounded in deterministic affordability math.
      - Persists PurchaseOverride record linked to assessment_id.
      - Optionally attaches Bulbul v4 Flash spoken warning (graceful audio_base64=None on TTS failure).
    """
    assessment = (
        db.query(PurchaseAssessment)
        .filter(
            PurchaseAssessment.id == assessment_id,
            PurchaseAssessment.session_id == session_id,
        )
        .first()
    )
    if assessment is None:
        raise APIError(404, "NOT_FOUND", f"Purchase assessment '{assessment_id}' not found.")

    profile = db.query(UserProfile).filter(UserProfile.session_id == session_id).first()

    content_type = (request.headers.get("content-type") or "").lower()
    user_transcript = ""
    include_tts = True
    use_cloned_voice = False
    requested_lang: Optional[str] = None
    detected_language = "en-IN"

    if "multipart/form-data" in content_type:
        form = await request.form()
        audio_field = form.get("audio") or form.get("file")
        reason_field = form.get("reason_text")

        raw_tts = form.get("include_tts")
        if isinstance(raw_tts, str) and raw_tts.strip().lower() in ("false", "0", "no"):
            include_tts = False

        raw_clone = form.get("use_cloned_voice")
        if isinstance(raw_clone, str) and raw_clone.strip().lower() in ("true", "1", "yes"):
            use_cloned_voice = True

        raw_lang = form.get("language_code")
        if isinstance(raw_lang, str) and raw_lang.strip():
            requested_lang = raw_lang.strip()

        if isinstance(audio_field, StarletteUploadFile):
            audio_bytes = await audio_field.read()
            if not audio_bytes:
                raise APIError(422, "VALIDATION_ERROR", "Uploaded audio file is empty.")
            if len(audio_bytes) > MAX_AUDIO_BYTES:
                raise APIError(422, "VALIDATION_ERROR", "Audio file exceeds maximum allowed size of 10 MB.")

            # Pull active goal names, commitment titles, and top merchant names from SQLite as Dictate keyterms
            goal_terms = [
                g.title
                for g in db.query(SavingsGoal)
                .filter(SavingsGoal.session_id == session_id, SavingsGoal.is_active.is_(True))
                .all()
            ]
            commitment_terms = [
                c.title
                for c in db.query(FixedCommitment)
                .filter(FixedCommitment.session_id == session_id)
                .all()
            ]
            merchant_terms = [
                t.merchant
                for t in db.query(Transaction)
                .filter(Transaction.session_id == session_id, Transaction.is_duplicate.is_(False))
                .order_by(Transaction.date.desc())
                .limit(10)
                .all()
            ]
            vocab_terms: List[str] = list(dict.fromkeys([assessment.item_name] + goal_terms + commitment_terms + merchant_terms))

            stt = sarvam_service.dictate_justification(
                audio_bytes=audio_bytes,
                filename=audio_field.filename or "override.webm",
                content_type=audio_field.content_type or "audio/webm",
                vocabulary_terms=vocab_terms,
                language_code=requested_lang or (profile.preferred_language if profile else None),
            )
            user_transcript = stt["transcript"]
            detected_language = stt["detected_language"]
        elif isinstance(reason_field, str) and reason_field.strip():
            user_transcript = scrub_pii(reason_field.strip())
        else:
            raise APIError(422, "VALIDATION_ERROR", "Provide either an 'audio' recording or 'reason_text'.")
    else:
        try:
            body = await request.json()
        except Exception as exc:
            raise APIError(422, "VALIDATION_ERROR", "Request body must be valid JSON or multipart/form-data.") from exc

        try:
            payload = PurchaseOverrideRequest.model_validate(body)
        except ValidationError as exc:
            first = exc.errors()[0] if exc.errors() else {}
            loc = ".".join(str(p) for p in first.get("loc", []))
            msg = f"Invalid field '{loc}': {first.get('msg', 'validation failed')}" if loc else "Validation error."
            raise APIError(422, "VALIDATION_ERROR", msg) from exc

        user_transcript = scrub_pii(payload.reason_text.strip())
        include_tts = payload.include_tts
        use_cloned_voice = payload.use_cloned_voice
        requested_lang = payload.language_code

    effective_lang = requested_lang or (profile.preferred_language if profile else "en-IN")
    if effective_lang not in SUPPORTED_LANGUAGES:
        allowed = ", ".join(SUPPORTED_LANGUAGES.keys())
        raise APIError(422, "VALIDATION_ERROR", f"Unsupported language_code '{effective_lang}'. Supported: [{allowed}].")

    affordability_math = json.loads(assessment.affordability_math_json)
    assessment_context = {
        "item": {
            "item_name": assessment.item_name,
            "amount": round(float(assessment.amount), 2),
            "category": assessment.category,
            "account": assessment.account,
            "urgency": assessment.urgency,
        },
        "initial_recommendation": assessment.recommendation,
        "affordability_math": affordability_math,
    }

    evaluation = sarvam_service.evaluate_purchase_override(assessment_context, user_transcript)
    updated_rec: Recommendation = evaluation["updated_recommendation"]

    override_row = PurchaseOverride(
        id=f"ovr_{uuid.uuid4().hex[:10]}",
        session_id=session_id,
        assessment_id=assessment.id,
        user_transcript=user_transcript,
        justification_score=float(evaluation["justification_score"]),
        detected_triggers_json=json.dumps(evaluation["detected_triggers"]),
        updated_recommendation=updated_rec.value,
        updated_probabilities_json=json.dumps(evaluation["updated_probabilities"]),
        gate_outcome=evaluation["gate_outcome"],
        coach_response=evaluation["coach_response"],
        fallback_used=bool(evaluation["fallback_used"]),
        created_at=datetime.now(timezone.utc),
    )
    db.add(override_row)
    db.commit()

    coach_text = evaluation["coach_response"]
    translation_fallback = False
    if effective_lang != "en-IN":
        tr = sarvam_service.translate_text(coach_text, effective_lang)
        coach_text = tr["translated_text"]
        translation_fallback = tr["translation_fallback"]

    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available = False
    voice_source: Optional[str] = None
    if include_tts:
        if profile and profile.cloned_voice_id and (use_cloned_voice or evaluation["gate_outcome"] != "OVERRIDE_GRANTED"):
            tts = sarvam_service.synthesize_cloned_speech(
                coach_text, voice_id=profile.cloned_voice_id, language_code=effective_lang
            )
            voice_source = tts.get("voice_source")
        else:
            tts_lang = effective_lang if effective_lang != "en-IN" else ("hi-IN" if detected_language.startswith("hi") else "en-IN")
            tts = sarvam_service.synthesize_speech(coach_text, language_code=tts_lang)
            voice_source = "bulbul" if tts["tts_available"] else None
        audio_base64 = tts["audio_base64"]
        audio_mime_type = tts["audio_mime_type"]
        tts_available = bool(tts["tts_available"])

    return PurchaseOverrideResponse(
        assessment_id=assessment.id,
        user_transcript=user_transcript,
        excuse_evaluation=ExcuseEvaluation(
            justification_score=evaluation["justification_score"],
            detected_triggers=evaluation["detected_triggers"],
            updated_recommendation=updated_rec,
            updated_probabilities=evaluation["updated_probabilities"],
            gate_outcome=evaluation["gate_outcome"],
        ),
        coach_response=coach_text,
        audio_base64=audio_base64,
        audio_mime_type=audio_mime_type,
        tts_available=tts_available,
        voice_source=voice_source,  # type: ignore[arg-type]
        language_code=effective_lang,
        translation_fallback=translation_fallback,
        fallback_used=bool(evaluation["fallback_used"]),
    )
