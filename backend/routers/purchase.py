from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile as StarletteUploadFile

from backend.database import get_db
from backend.dependencies import APIError, get_session_id
from backend.models import PurchaseAssessment
from backend.schemas.common import AccountType, Category, Recommendation, UrgencyLevel
from backend.schemas.purchase import (
    AffordabilityMath,
    PurchaseAssessRequest,
    PurchaseAssessResponse,
    PurchaseExplanation,
    PurchaseItemSummary,
)
from backend.services.finance_engine import compute_purchase_affordability, format_iso_utc
from backend.services.sarvam_service import sarvam_service

router = APIRouter(prefix="/purchase", tags=["Impulse Purchase Engine"])

ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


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

    affordability_dict = compute_purchase_affordability(
        db,
        session_id=session_id,
        amount=float(amount),
        account=account.value,
    )

    item_summary_dict = {
        "item_name": item_name,
        "amount": round(float(amount), 2),
        "category": category.value,
        "account": account.value,
        "urgency": urgency.value,
    }

    decision = sarvam_service.assess_purchase_decision(item_summary_dict, affordability_dict)
    recommendation: Recommendation = decision["recommendation"]
    probabilities = decision["probabilities"]
    explanation_dict = decision["explanation"]
    fallback_used = bool(decision["fallback_used"]) or ocr_fallback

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
        created_at=format_iso_utc(now),
    )
