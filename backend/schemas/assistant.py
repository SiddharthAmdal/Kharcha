from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ConversationTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=1500)


class AssistantQueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    conversation_history: List[ConversationTurn] = Field(default_factory=list)
    include_tts: bool = False
    language_code: Optional[str] = Field(default=None, min_length=2, max_length=16)


class AssistantQueryResponse(BaseModel):
    query: str
    answer: str
    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available: bool
    suggested_followups: List[str]
    data_snapshot_used: Dict[str, Any]
    language_code: str = "en-IN"
    translation_fallback: bool = False
    fallback_used: bool


class AssistantVoiceResponse(BaseModel):
    transcript: str
    detected_language: str
    answer: str
    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available: bool
    suggested_followups: List[str]
    data_snapshot_used: Dict[str, Any]
    language_code: str = "en-IN"
    translation_fallback: bool = False
    fallback_used: bool


class AssistantRoastRequest(BaseModel):
    tone: Literal["strict_ca", "desi_mom", "brutal_honest"] = "strict_ca"
    language_code: Optional[str] = Field(default=None, min_length=2, max_length=16)
    include_tts: bool = False


class AssistantRoastResponse(BaseModel):
    tone: str
    model_used: str
    roast: str
    actionable_cut: str
    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available: bool
    data_snapshot_used: Dict[str, Any]
    language_code: str = "en-IN"
    translation_fallback: bool = False
    fallback_used: bool
