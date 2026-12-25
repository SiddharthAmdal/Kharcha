from __future__ import annotations

from typing import Dict, Literal, Optional

from pydantic import BaseModel, Field

from backend.schemas.common import AccountType, Category, Recommendation, UrgencyLevel


class PurchaseAssessRequest(BaseModel):
    item_name: str = Field(..., min_length=1, max_length=200)
    amount: float = Field(..., gt=0.0)
    category: Category = Category.OTHER
    account: AccountType = AccountType.BANK
    urgency: UrgencyLevel = UrgencyLevel.LOW
    notes: Optional[str] = Field(default=None, max_length=500)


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
    created_at: str
