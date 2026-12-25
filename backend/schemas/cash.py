from __future__ import annotations

from datetime import date
from typing import List, Optional

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from backend.schemas.common import Category, FinancialSnapshot, TransactionType
from backend.schemas.transaction import TransactionResponse


class CashCheckInParseRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    text: str = Field(..., min_length=1, max_length=2000)
    reference_date: Optional[date] = None
    actual_cash_on_hand: Optional[float] = Field(
        default=None,
        ge=0.0,
        validation_alias=AliasChoices("actual_cash_on_hand", "counted_cash_balance"),
    )


class ParsedCashItem(BaseModel):
    temp_id: str
    date: date
    type: TransactionType = TransactionType.EXPENSE
    category: Category = Category.OTHER
    amount: float = Field(..., gt=0.0)
    merchant: str
    description: Optional[str] = None
    confidence: float = Field(..., ge=0.0, le=1.0)


class CashCheckInParseResponse(BaseModel):
    transcript: str
    detected_language: str
    current_cash_balance: float
    parsed_items: List[ParsedCashItem]
    total_parsed_spend: float
    projected_cash_after_items: float
    detected_actual_cash_on_hand: Optional[float] = None
    reconciliation_delta: Optional[float] = None
    reconciliation_note: Optional[str] = None
    fallback_used: bool


class CashCheckInItemInput(BaseModel):
    date: date
    type: TransactionType = TransactionType.EXPENSE
    category: Category = Category.OTHER
    amount: float = Field(..., gt=0.0)
    merchant: str = Field(..., min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=500)


class CashCheckInConfirmRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: List[CashCheckInItemInput] = Field(default_factory=list)
    actual_cash_on_hand: Optional[float] = Field(
        default=None,
        ge=0.0,
        validation_alias=AliasChoices("actual_cash_on_hand", "counted_cash_balance"),
    )


class CashCheckInConfirmResponse(BaseModel):
    saved_transactions: List[TransactionResponse]
    reconciliation_applied: bool
    reconciliation_amount: float
    snapshot: FinancialSnapshot
