from datetime import date
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.common import Category, FinancialSnapshot


class FixedCommitmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    amount: float
    due_date: date
    category: Category
    is_paid: bool


class FixedCommitmentInput(BaseModel):
    id: Optional[str] = None
    title: str = Field(..., min_length=1, max_length=160)
    amount: float = Field(..., ge=0.0)
    due_date: date
    category: Category = Category.RENT_UTILITIES
    is_paid: bool = False


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    session_id: str
    name: str
    persona_tag: str
    monthly_allowance: float
    emergency_reserve: float
    cycle_start_day: int
    opening_bank_balance: float
    opening_cash_balance: float
    preferred_language: str = "en-IN"
    cloned_voice_id: Optional[str] = None
    cloned_voice_name: Optional[str] = None
    commitments: List[FixedCommitmentResponse]


class LanguageOption(BaseModel):
    code: str
    name: str
    native_name: str


class LanguageListResponse(BaseModel):
    default_language: str = "en-IN"
    languages: List[LanguageOption]


class LanguageUpdateRequest(BaseModel):
    preferred_language: str = Field(..., min_length=2, max_length=16)


class LanguageUpdateResponse(BaseModel):
    session_id: str
    preferred_language: str
    language_name: str


class VoiceCloneResponse(BaseModel):
    cloned: bool = True
    session_id: str
    cloned_voice_id: str
    cloned_voice_name: str
    language_code: str
    message: str


class VoiceCloneDeleteResponse(BaseModel):
    deleted: bool = True
    session_id: str
    message: str


class ProfileUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    monthly_allowance: Optional[float] = Field(default=None, ge=0.0)
    emergency_reserve: Optional[float] = Field(default=None, ge=0.0)
    commitments: Optional[List[FixedCommitmentInput]] = None


class DemoResetResponse(BaseModel):
    reset: bool = True
    session_id: str
    persona_name: str
    message: str
    snapshot: FinancialSnapshot
