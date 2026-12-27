from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import APIError, get_session_id
from backend.models import UserProfile
from backend.schemas.insights_briefing import (
    FinancialForecastResponse,
    FinancialPersonalityResponse,
    RegretSummaryResponse,
    SilentLeaksResponse,
    WeeklyBriefingResponse,
)
from backend.services.finance_engine import (
    build_weekly_briefing_digest,
    compute_financial_forecast_for_session,
    compute_financial_personality_for_session,
    compute_regret_summary,
    detect_silent_leaks,
)
from backend.services.sarvam_service import SUPPORTED_LANGUAGES, sarvam_service

router = APIRouter(tags=["Insights & Weekly Briefing"])


def _resolve_lang(db: Session, session_id: str, language_code: Optional[str]) -> tuple[Optional[UserProfile], str]:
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
    return profile, effective_lang


@router.get("/insights/leaks", response_model=SilentLeaksResponse)
def get_silent_leaks(
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> SilentLeaksResponse:
    """
    100% deterministic Silent Leak, Late-Night Spend & Anomaly Detector.
    """
    leaks = detect_silent_leaks(db, session_id)
    return SilentLeaksResponse(**leaks)


@router.get("/insights/regrets", response_model=RegretSummaryResponse)
def get_regrets_summary(
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> RegretSummaryResponse:
    """
    100% deterministic Weaponized Regret Tracking summary.
    """
    summary = compute_regret_summary(db, session_id)
    return RegretSummaryResponse(**summary)


@router.get("/insights/personality", response_model=FinancialPersonalityResponse)
def get_financial_personality(
    language_code: Optional[str] = None,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> FinancialPersonalityResponse:
    """
    Deterministic Financial Personality Archetype + Sarvam 105B 1-line roast (with fallback & Mayura translation).
    """
    _profile, effective_lang = _resolve_lang(db, session_id, language_code)
    personality = compute_financial_personality_for_session(db, session_id)
    roast_line, fallback_used = sarvam_service.generate_personality_roast(personality)

    tagline = personality["tagline"]
    translation_fallback = False
    if effective_lang != "en-IN":
        tr_roast = sarvam_service.translate_text(roast_line, effective_lang)
        tr_tag = sarvam_service.translate_text(tagline, effective_lang)
        roast_line = tr_roast["translated_text"]
        tagline = tr_tag["translated_text"]
        translation_fallback = bool(tr_roast["translation_fallback"] or tr_tag["translation_fallback"])

    return FinancialPersonalityResponse(
        archetype_name=personality["archetype_name"],
        tagline=tagline,
        badge_emoji=personality["badge_emoji"],
        traits=personality["traits"],
        risk_score=personality["risk_score"],
        roast_one_liner=roast_line,
        language_code=effective_lang,
        translation_fallback=translation_fallback,
        fallback_used=fallback_used,
    )


@router.get("/insights/forecast", response_model=FinancialForecastResponse)
def get_financial_forecast(
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> FinancialForecastResponse:
    """
    100% deterministic 30 / 60 / 90-day forecasting across Current Pace, Cut Leaks, and Impulse Shield + Zero Regret.
    """
    forecast = compute_financial_forecast_for_session(db, session_id)
    return FinancialForecastResponse(**forecast)


@router.get("/briefing/weekly", response_model=WeeklyBriefingResponse)
def get_weekly_briefing(
    language_code: Optional[str] = None,
    include_tts: bool = True,
    use_cloned_voice: bool = False,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> WeeklyBriefingResponse:
    """
    30-Second Spoken 'Weekly Kharcha Briefing' (Cowork-Ready):
      - Deterministic digest_payload from finance_engine.py
      - Grounded 30s spoken script via sarvam-105b-conversations (with deterministic template fallback)
      - Optional Mayura translation (when language_code != 'en-IN')
      - Optional Content Studio cloned voice or Bulbul v4 Flash audio
    """
    profile, effective_lang = _resolve_lang(db, session_id, language_code)

    digest_payload = build_weekly_briefing_digest(db, session_id)
    digest_payload["regrets"] = compute_regret_summary(db, session_id)
    script_res = sarvam_service.generate_weekly_briefing_script(digest_payload)
    script_text = script_res["script"]
    fallback_used = bool(script_res["fallback_used"])

    translation_fallback = False
    if effective_lang != "en-IN":
        tr = sarvam_service.translate_text(script_text, effective_lang)
        script_text = tr["translated_text"]
        translation_fallback = tr["translation_fallback"]

    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available = False
    voice_source: Optional[str] = None

    if include_tts:
        if use_cloned_voice and profile and profile.cloned_voice_id:
            tts = sarvam_service.synthesize_cloned_speech(
                script_text, voice_id=profile.cloned_voice_id, language_code=effective_lang
            )
            voice_source = tts.get("voice_source")
        else:
            tts = sarvam_service.synthesize_speech(script_text, language_code=effective_lang)
            voice_source = "bulbul" if tts["tts_available"] else None
        audio_base64 = tts["audio_base64"]
        audio_mime_type = tts["audio_mime_type"]
        tts_available = bool(tts["tts_available"])

    return WeeklyBriefingResponse(
        script=script_text,
        language_code=effective_lang,
        translation_fallback=translation_fallback,
        audio_base64=audio_base64,
        audio_mime_type=audio_mime_type,
        tts_available=tts_available,
        voice_source=voice_source,  # type: ignore[arg-type]
        fallback_used=fallback_used,
        digest_payload=digest_payload,
    )
