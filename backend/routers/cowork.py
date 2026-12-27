from __future__ import annotations

import hmac
import os
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import get_db
from backend.dependencies import APIError, get_session_id
from backend.models import UserProfile
from backend.services.finance_engine import build_weekly_briefing_digest
from backend.services.sarvam_service import SUPPORTED_LANGUAGES, sarvam_service

router = APIRouter(tags=["Indus Cowork"])


class CoworkWeeklyDigestResponse(BaseModel):
    skill: str = "kharcha-weekly-spend-watch"
    session_id: str
    language_code: str
    digest_payload: Dict[str, Any]
    spoken_summary: str
    translation_fallback: bool = False
    fallback_used: bool = False
    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available: bool = False
    voice_source: Optional[Literal["bulbul", "cloned_voice"]] = None


def _verify_cowork_key(x_cowork_key: Optional[str] = Header(default=None, alias="X-Cowork-Key")) -> None:
    expected = (os.getenv("COWORK_API_KEY") or get_settings().cowork_api_key or "").strip()
    if not expected:
        # Unset in local development -> allow requests freely
        return
    provided = (x_cowork_key or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise APIError(401, "UNAUTHORIZED", "Invalid or missing X-Cowork-Key header.")


@router.get(
    "/cowork/weekly-digest",
    response_model=CoworkWeeklyDigestResponse,
    summary="Indus Cowork Weekly Spend Watch Digest",
    description=(
        "Returns Kharcha's 100% deterministic weekly financial digest formatted for the "
        "`kharcha-weekly-spend-watch` Indus Cowork skill. When `COWORK_API_KEY` is configured "
        "in the environment, requests must include a matching `X-Cowork-Key` header."
    ),
)
def get_cowork_weekly_digest(
    language_code: Optional[str] = None,
    include_tts: bool = False,
    use_cloned_voice: bool = False,
    _auth: None = Depends(_verify_cowork_key),
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> CoworkWeeklyDigestResponse:
    profile = db.query(UserProfile).filter(UserProfile.session_id == session_id).first()
    effective_lang = (
        language_code.strip()
        if language_code
        else (profile.preferred_language if profile else "en-IN")
    )
    if effective_lang not in SUPPORTED_LANGUAGES:
        allowed = ", ".join(SUPPORTED_LANGUAGES.keys())
        raise APIError(
            422,
            "VALIDATION_ERROR",
            f"Unsupported language_code '{effective_lang}'. Supported: [{allowed}].",
        )

    digest_payload = build_weekly_briefing_digest(db, session_id)
    script_res = sarvam_service.generate_weekly_briefing_script(digest_payload)
    script_text = script_res["script"]
    fallback_used = bool(script_res["fallback_used"])

    translation_fallback = False
    if effective_lang != "en-IN":
        tr = sarvam_service.translate_text(script_text, effective_lang)
        script_text = tr["translated_text"]
        translation_fallback = bool(tr["translation_fallback"])

    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available = False
    voice_source: Optional[Literal["bulbul", "cloned_voice"]] = None

    if include_tts:
        if use_cloned_voice and profile and profile.cloned_voice_id:
            tts = sarvam_service.synthesize_cloned_speech(
                script_text, voice_id=profile.cloned_voice_id, language_code=effective_lang
            )
            voice_source = tts.get("voice_source")  # type: ignore[assignment]
        else:
            tts = sarvam_service.synthesize_speech(script_text, language_code=effective_lang)
            voice_source = "bulbul" if tts["tts_available"] else None
        audio_base64 = tts["audio_base64"]
        audio_mime_type = tts["audio_mime_type"]
        tts_available = bool(tts["tts_available"])

    return CoworkWeeklyDigestResponse(
        skill="kharcha-weekly-spend-watch",
        session_id=session_id,
        language_code=effective_lang,
        digest_payload=digest_payload,
        spoken_summary=script_text,
        translation_fallback=translation_fallback,
        fallback_used=fallback_used,
        audio_base64=audio_base64,
        audio_mime_type=audio_mime_type,
        tts_available=tts_available,
        voice_source=voice_source,
    )
