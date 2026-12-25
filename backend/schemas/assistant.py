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


class AssistantQueryResponse(BaseModel):
    query: str
    answer: str
    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available: bool
    suggested_followups: List[str]
    data_snapshot_used: Dict[str, Any]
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
    fallback_used: bool
