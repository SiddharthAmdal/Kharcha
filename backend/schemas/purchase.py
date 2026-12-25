from __future__ import annotations

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from backend.schemas.common import AccountType, Category, Recommendation, UrgencyLevel


class PurchaseAssessRequest(BaseModel):
    item_name: str = Field(..., min_length=1, max_length=200)
    amount: float = Field(..., gt=0.0)
    category: Category = Category.OTHER
    account: AccountType = AccountType.BANK
    urgency: UrgencyLevel = UrgencyLevel.LOW
    notes: Optional[str] = Field(default=None, max_length=500)
    language_code: Optional[str] = Field(default=None, min_length=2, max_length=16)
    include_tts: bool = False
    use_cloned_voice: bool = False


class PurchaseItemSummary(BaseModel):
    item_name: str
    amount: float
    category: Category
    account: AccountType
    urgency: UrgencyLevel


class AffordabilityMath(BaseModel):
    recorded_account_balance: float
    total_available_before: float
    safe_to_spend_before: float
    safe_to_spend_after: float
    exceeds_safe_to_spend: bool
    shortfall_beyond_safe: float
    touches_emergency_reserve: bool
    delays_goal_pledge_by: float
    pct_of_monthly_allowance: float
    pct_of_safe_to_spend: float
    safe_per_day_before: float
    safe_per_day_after: float
    days_remaining_in_cycle: int


class PurchaseExplanation(BaseModel):
    headline: str
    reasoning: str
    suggested_action: str


class PurchaseAssessResponse(BaseModel):
    assessment_id: str
    input_source: Literal["manual", "screenshot"]
    item: PurchaseItemSummary
    recommendation: Recommendation
    probabilities: Dict[str, float]
    affordability_math: AffordabilityMath
    explanation: PurchaseExplanation
    can_park_in_shield: bool
    requires_convince_me_gate: bool
    fallback_used: bool
    language_code: str = "en-IN"
    translation_fallback: bool = False
    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available: bool = False
    voice_source: Optional[Literal["bulbul", "cloned_voice"]] = None
    created_at: str


class PurchaseOverrideRequest(BaseModel):
    reason_text: str = Field(..., min_length=1, max_length=1500)
    include_tts: bool = True
    language_code: Optional[str] = Field(default=None, min_length=2, max_length=16)
    use_cloned_voice: bool = False


class ExcuseEvaluation(BaseModel):
    justification_score: float = Field(..., ge=0.0, le=1.0)
    detected_triggers: List[str]
    updated_recommendation: Recommendation
    updated_probabilities: Dict[str, float]
    gate_outcome: Literal["OVERRIDE_GRANTED", "COOLDOWN_RECOMMENDED", "HARD_WARNING"]


class PurchaseOverrideResponse(BaseModel):
    assessment_id: str
    user_transcript: str
    excuse_evaluation: ExcuseEvaluation
    coach_response: str
    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available: bool
    voice_source: Optional[Literal["bulbul", "cloned_voice"]] = None
    language_code: str = "en-IN"
    translation_fallback: bool = False
    fallback_used: bool
