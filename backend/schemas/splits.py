from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

from backend.schemas.common import FinancialSnapshot


class SplitParseRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1500)


class ParsedSplitItem(BaseModel):
    temp_id: str
    person_name: str
    amount: float = Field(..., gt=0.0)
    direction: Literal["owed_to_you", "you_owe"]
    description: Optional[str] = None
    confidence: float = Field(..., ge=0.0, le=1.0)


class SplitParseResponse(BaseModel):
    transcript: str
    detected_language: str
    parsed_splits: List[ParsedSplitItem]
    fallback_used: bool


class SplitEntryInput(BaseModel):
    person_name: str = Field(..., min_length=1, max_length=120)
    amount: float = Field(..., gt=0.0)
    direction: Literal["owed_to_you", "you_owe"]
    description: Optional[str] = Field(default=None, max_length=300)


class SplitConfirmRequest(BaseModel):
    items: List[SplitEntryInput] = Field(..., min_length=1)


class SplitEntryResponse(BaseModel):
    id: str
    person_name: str
    amount: float
    direction: Literal["owed_to_you", "you_owe"]
    description: Optional[str] = None
    settled: bool
    created_at: str


class SplitListResponse(BaseModel):
    total_owed_to_you: float
    total_you_owe: float
    net_split_balance: float
    true_safe_to_spend_after_splits: float
    open_splits: List[SplitEntryResponse]
    settled_splits: List[SplitEntryResponse]


class SplitConfirmResponse(BaseModel):
    saved_splits: List[SplitEntryResponse]
    total_owed_to_you: float
    total_you_owe: float
    net_split_balance: float
    true_safe_to_spend_after_splits: float
    snapshot: FinancialSnapshot


class SplitSettleResponse(BaseModel):
    split: SplitEntryResponse
    total_owed_to_you: float
    total_you_owe: float
    net_split_balance: float
    true_safe_to_spend_after_splits: float
    snapshot: FinancialSnapshot
