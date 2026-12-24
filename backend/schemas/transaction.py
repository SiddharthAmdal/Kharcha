from datetime import date
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.common import (
    AccountType,
    Category,
    FinancialSnapshot,
    TransactionSource,
    TransactionType,
    VerificationStatus,
)


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    date: date
    account: AccountType
    type: TransactionType
    category: Category
    amount: float
    merchant: str
    raw_description: Optional[str] = None
    verification_status: VerificationStatus
    confidence: float
    source: TransactionSource
    is_duplicate: bool
    duplicate_of_id: Optional[str] = None
    refund_of_id: Optional[str] = None
    commitment_id: Optional[str] = None
    created_at: str


class TransactionListResponse(BaseModel):
    total_count: int
    unreviewed_count: int
    items: List[TransactionResponse]


class TransactionCreateRequest(BaseModel):
    date: date
    account: AccountType
    type: TransactionType
    category: Category
    amount: float = Field(..., gt=0.0)
    merchant: str = Field(..., min_length=1, max_length=160)
    raw_description: Optional[str] = Field(default=None, max_length=500)
    refund_of_id: Optional[str] = None
    commitment_id: Optional[str] = None


class TransactionUpdateRequest(BaseModel):
    date: Optional[date] = None
    account: Optional[AccountType] = None
    category: Optional[Category] = None
    merchant: Optional[str] = Field(default=None, min_length=1, max_length=160)
    amount: Optional[float] = Field(default=None, gt=0.0)
    type: Optional[TransactionType] = None
    verification_status: Optional[VerificationStatus] = None
    is_duplicate: Optional[bool] = None
    refund_of_id: Optional[str] = None


class TransactionMutationResponse(BaseModel):
    transaction: TransactionResponse
    snapshot: FinancialSnapshot


class TransactionDeleteResponse(BaseModel):
    deleted_id: str
    snapshot: FinancialSnapshot
