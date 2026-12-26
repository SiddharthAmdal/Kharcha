from __future__ import annotations

from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field

from backend.schemas.common import (
    AccountType,
    Category,
    FinancialSnapshot,
    Recommendation,
    ShieldStatus,
)
from backend.schemas.transaction import TransactionResponse


class ShieldFullSummary(BaseModel):
    active_cooling_count: int
    active_cooling_value: float
    still_considering_count: int
    purchased_count: int
    abandoned_count: int
    total_saved_abandoned: float


class ShieldItemResponse(BaseModel):
    id: str
    assessment_id: Optional[str] = None
    item_name: str
    amount: float
    category: Category
    status: ShieldStatus
    initial_recommendation: Optional[Recommendation] = None
    created_at: str
    cooling_off_until: str
    hours_remaining: float
    is_cooling_complete: bool
    resolved_at: Optional[str] = None
    boosted_goal_id: Optional[str] = None
    notes: Optional[str] = None


class ShieldListResponse(BaseModel):
    summary: ShieldFullSummary
    items: List[ShieldItemResponse]


class ShieldCreateRequest(BaseModel):
    assessment_id: Optional[str] = None
    item_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    amount: Optional[float] = Field(default=None, gt=0.0)
    category: Optional[Category] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class ShieldCreateResponse(BaseModel):
    item: ShieldItemResponse
    summary: ShieldFullSummary


class ShieldPatchRequest(BaseModel):
    status: ShieldStatus
    record_transaction: bool = True
    account: AccountType = AccountType.BANK
    notes: Optional[str] = Field(default=None, max_length=500)


class ShieldPatchResponse(BaseModel):
    item: ShieldItemResponse
    summary: ShieldFullSummary
    created_transaction: Optional[TransactionResponse] = None
    snapshot: FinancialSnapshot


class ImpulseResistRequest(BaseModel):
    boost_goal_id: Optional[Union[str, int]] = None


class ImpulseResistResponse(BaseModel):
    item: ShieldItemResponse
    saved_amount: float
    boosted_goal: Optional[Dict[str, Any]] = None
    money_saved_by_resisting: float
    impulses_dodged_count: int
    snapshot: FinancialSnapshot
