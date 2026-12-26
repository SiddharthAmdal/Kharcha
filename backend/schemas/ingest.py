from __future__ import annotations

from datetime import date
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from backend.schemas.common import (
    AccountType,
    Category,
    FinancialSnapshot,
    TransactionType,
)
from backend.schemas.transaction import TransactionResponse


class RedactionSummary(BaseModel):
    stripped_fields: List[str]
    masked_tokens_count: int


class RedactedStatementRow(BaseModel):
    date: date
    type: str
    amount: float = Field(..., gt=0.0)
    desc: str = Field(..., min_length=1, max_length=500)

    @field_validator("type")
    @classmethod
    def normalize_row_type(cls, v: str) -> str:
        norm = v.strip().upper()
        if norm not in {"DEBIT", "CREDIT", "DR", "CR"}:
            raise ValueError("type must be one of DEBIT, CREDIT, DR, CR")
        return "DEBIT" if norm in {"DEBIT", "DR"} else "CREDIT"


class SampleStatementResponse(BaseModel):
    source_label: str
    redaction_summary: RedactionSummary
    rows: List[RedactedStatementRow]


class StatementIngestRequest(BaseModel):
    source_label: str = Field(default="Redacted Statement", min_length=1, max_length=200)
    rows: List[RedactedStatementRow] = Field(..., min_length=1, max_length=500)


class StatementIngestResponse(BaseModel):
    imported_count: int
    duplicates_flagged_count: int
    needs_review_count: int
    atm_transfers_detected: int
    fallback_used: bool
    transactions: List[TransactionResponse]
    snapshot: FinancialSnapshot


class ExtractedReceiptData(BaseModel):
    date: date
    merchant: str
    amount: float = Field(..., gt=0.0)
    account: AccountType
    type: TransactionType
    category: Category
    confidence: float = Field(..., ge=0.0, le=1.0)
    date_confirmed: bool = True
    raw_ocr_text_redacted: str


class ReceiptIngestResponse(BaseModel):
    extracted: ExtractedReceiptData
    extracted_items: List[ExtractedReceiptData] = Field(default_factory=list)
    is_pdf_statement: bool = False
    is_suspected_duplicate: bool
    duplicate_of_id: Optional[str] = None
    saved_transaction: Optional[TransactionResponse] = None
    saved_transactions: List[TransactionResponse] = Field(default_factory=list)
    snapshot: FinancialSnapshot
    fallback_used: bool
