from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile as StarletteUploadFile

from backend.database import get_db
from backend.dependencies import APIError, get_session_id
from backend.models import UserProfile
from backend.schemas.profile import VoiceCloneDeleteResponse, VoiceCloneResponse
from backend.services.sarvam_service import SUPPORTED_LANGUAGES, sarvam_service

router = APIRouter(prefix="/voice", tags=["Voice Cloning"])

MAX_CLONE_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB


@router.post("/clone", response_model=VoiceCloneResponse)
async def clone_user_voice(
    request: Request,
    name: str = Form(default="Future Self"),
    language_code: str = Form(default="en-IN"),
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> VoiceCloneResponse:
    """
    Create an instant cloned voice via Sarvam Content Studio strictly in-memory (BytesIO)
    and persist cloned_voice_id + cloned_voice_name on the active UserProfile.
    """
    form = await request.form()
    audio_field = form.get("audio") or form.get("file")
    if not isinstance(audio_field, StarletteUploadFile):
        raise APIError(422, "VALIDATION_ERROR", "Provide an 'audio' (or 'file') WAV/MP3 clip.")

    audio_bytes = await audio_field.read()
    if not audio_bytes:
        raise APIError(422, "VALIDATION_ERROR", "Uploaded reference audio clip is empty.")
    if len(audio_bytes) > MAX_CLONE_AUDIO_BYTES:
        raise APIError(422, "VALIDATION_ERROR", "Reference audio exceeds maximum allowed size of 10 MB.")

    lang = language_code.strip() if language_code.strip() in SUPPORTED_LANGUAGES else "en-IN"
    created = sarvam_service.create_cloned_voice(
        audio_bytes=audio_bytes,
        filename=audio_field.filename or "voice_sample.wav",
        name=name,
        language_code=lang,
        content_type=audio_field.content_type or "audio/wav",
    )

    profile = db.query(UserProfile).filter(UserProfile.session_id == session_id).first()
    if profile is None:
        raise APIError(404, "NOT_FOUND", "User profile not found.")

    profile.cloned_voice_id = created["voice_id"]
    profile.cloned_voice_name = created["voice_name"]
    db.commit()

    return VoiceCloneResponse(
        cloned=True,
        session_id=session_id,
        cloned_voice_id=created["voice_id"],
        cloned_voice_name=created["voice_name"],
        language_code=created["language_code"],
        message=f"Cloned voice '{created['voice_name']}' saved for Impulse Shield nudges.",
    )


@router.delete("/clone", response_model=VoiceCloneDeleteResponse)
def delete_cloned_voice(
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> VoiceCloneDeleteResponse:
    profile = db.query(UserProfile).filter(UserProfile.session_id == session_id).first()
    if profile is None:
        raise APIError(404, "NOT_FOUND", "User profile not found.")

    old_id: Optional[str] = profile.cloned_voice_id
    if old_id:
        sarvam_service.delete_cloned_voice(old_id)

    profile.cloned_voice_id = None
    profile.cloned_voice_name = None
    db.commit()

    return VoiceCloneDeleteResponse(
        deleted=True,
        session_id=session_id,
        message="Cloned voice removed; Kharcha will use Bulbul v4 Flash.",
    )
