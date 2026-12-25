from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import APIError, get_session_id
from backend.schemas.assistant import (
    AssistantQueryRequest,
    AssistantQueryResponse,
    AssistantVoiceResponse,
    ConversationTurn,
)
from backend.services.finance_engine import build_dashboard_response
from backend.services.sarvam_service import sarvam_service

router = APIRouter(prefix="/assistant", tags=["AI Financial Assistant"])

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB


def _build_sql_grounding_context(db: Session, session_id: str) -> tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Execute deterministic SQL/Python queries via finance_engine to ground the AI assistant.
    Returns (full_sql_context_for_llm, compact_data_snapshot_used_for_response).
    """
    dash = build_dashboard_response(db, session_id)
    snap = dash.snapshot

    compact_snapshot = {
        "total_available": snap.total_available,
        "bank_balance": snap.bank_balance,
        "cash_balance": snap.cash_balance,
        "reserved_commitments": snap.reserved_commitments,
        "emergency_reserve": snap.emergency_reserve,
        "pending_goal_contributions": snap.pending_goal_contributions,
        "safe_to_spend": snap.safe_to_spend,
        "safe_per_week": snap.safe_per_week,
        "safe_per_day": snap.safe_per_day,
        "days_remaining_in_cycle": snap.days_remaining_in_cycle,
        "total_spent_this_cycle": snap.total_spent_this_cycle,
        "total_income_this_cycle": snap.total_income_this_cycle,
    }

    full_context = {
        "snapshot": compact_snapshot,
        "commitments_upcoming": [
            {"title": c.title, "amount": c.amount, "due_date": c.due_date.isoformat()}
            for c in dash.commitments_upcoming
        ],
        "category_breakdown": [
            {
                "category": c.category.value,
                "amount": c.amount,
                "percentage_of_spend": c.percentage_of_spend,
                "transaction_count": c.transaction_count,
            }
            for c in dash.category_breakdown
        ],
        "goals": [
            {
                "title": g.title,
                "target_amount": g.target_amount,
                "current_amount": g.current_amount,
                "monthly_pledge": g.monthly_pledge,
                "contributed_this_cycle": g.contributed_this_cycle,
                "progress_percent": g.progress_percent,
            }
            for g in dash.goals_summary
        ],
        "shield_summary": dash.shield_summary.model_dump(),
        "recent_transactions": [
            {
                "date": t.date.isoformat(),
                "merchant": t.merchant,
                "amount": t.amount,
                "type": t.type.value,
                "category": t.category.value,
                "account": t.account.value,
            }
            for t in dash.recent_transactions
            if not t.is_duplicate
        ][:8],
    }
    return full_context, compact_snapshot


@router.post("/query", response_model=AssistantQueryResponse)
def assistant_text_query(
    payload: AssistantQueryRequest,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> AssistantQueryResponse:
    full_context, compact_snapshot = _build_sql_grounding_context(db, session_id)
    history = [turn.model_dump() for turn in payload.conversation_history]

    reply = sarvam_service.generate_assistant_reply(
        user_message=payload.query,
        sql_context=full_context,
        recent_history=history,
    )

    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available = False
    if payload.include_tts:
        tts = sarvam_service.synthesize_speech(reply["answer"], language_code="en-IN")
        audio_base64 = tts["audio_base64"]
        audio_mime_type = tts["audio_mime_type"]
        tts_available = bool(tts["tts_available"])

    return AssistantQueryResponse(
        query=payload.query,
        answer=reply["answer"],
        audio_base64=audio_base64,
        audio_mime_type=audio_mime_type,
        tts_available=tts_available,
        suggested_followups=reply["suggested_followups"],
        data_snapshot_used=compact_snapshot,
        fallback_used=bool(reply["fallback_used"]),
    )


@router.post("/voice", response_model=AssistantVoiceResponse)
async def assistant_voice_query(
    audio: UploadFile = File(...),
    conversation_history_json: Optional[str] = Form(default=None),
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> AssistantVoiceResponse:
    """
    End-to-end voice assistant:
      Saaras v4 (codemix STT in-memory) -> deterministic SQL grounding -> sarvam-105b-conversations -> Bulbul v4 Flash TTS.
    """
    audio_bytes = await audio.read()
    if not audio_bytes:
        raise APIError(422, "VALIDATION_ERROR", "Uploaded audio file is empty.")
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise APIError(422, "VALIDATION_ERROR", "Audio file exceeds maximum allowed size of 10 MB.")

    history: List[Dict[str, str]] = []
    if conversation_history_json and conversation_history_json.strip():
        try:
            raw_hist = json.loads(conversation_history_json)
            if isinstance(raw_hist, list):
                for item in raw_hist:
                    turn = ConversationTurn.model_validate(item)
                    history.append(turn.model_dump())
        except Exception as exc:
            raise APIError(
                422,
                "VALIDATION_ERROR",
                "Invalid conversation_history_json; expected JSON array of {role, content}.",
            ) from exc

    stt = sarvam_service.transcribe_audio(
        audio_bytes=audio_bytes,
        filename=audio.filename or "query.webm",
        content_type=audio.content_type or "audio/webm",
        mode="codemix",
    )
    transcript = stt["transcript"]
    detected_language = stt["detected_language"]

    full_context, compact_snapshot = _build_sql_grounding_context(db, session_id)
    reply = sarvam_service.generate_assistant_reply(
        user_message=transcript,
        sql_context=full_context,
        recent_history=history,
    )

    tts_lang = "hi-IN" if detected_language.startswith("hi") else "en-IN"
    tts = sarvam_service.synthesize_speech(reply["answer"], language_code=tts_lang)

    return AssistantVoiceResponse(
        transcript=transcript,
        detected_language=detected_language,
        answer=reply["answer"],
        audio_base64=tts["audio_base64"],
        audio_mime_type=tts["audio_mime_type"],
        tts_available=bool(tts["tts_available"]),
        suggested_followups=reply["suggested_followups"],
        data_snapshot_used=compact_snapshot,
        fallback_used=bool(reply["fallback_used"]),
    )
