from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel


class LateNightLeaksSummary(BaseModel):
    count: int
    total_amount: float
    merchants: List[str]


class RecurringLeakItem(BaseModel):
    merchant: str
    category: str
    occurrences: int
    average_amount: float
    estimated_annual_cost: float


class RecurringLeaksSummary(BaseModel):
    count: int
    estimated_monthly_total: float
    estimated_annual_total: float
    items: List[RecurringLeakItem]


class MicroSpendLeaksSummary(BaseModel):
    count: int
    total_amount: float
    merchants: List[str]


class SilentLeaksResponse(BaseModel):
    as_of: str
    late_night_spends: LateNightLeaksSummary
    recurring_leaks: RecurringLeaksSummary
    micro_spend_leaks: MicroSpendLeaksSummary
    total_leak_exposure: float


class WeeklyBriefingResponse(BaseModel):
    script: str
    language_code: str = "en-IN"
    translation_fallback: bool = False
    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available: bool = False
    voice_source: Optional[Literal["bulbul", "cloned_voice"]] = None
    fallback_used: bool = False
    digest_payload: Dict[str, Any]
