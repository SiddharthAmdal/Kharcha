from datetime import date
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict


class TransactionType(str, Enum):
    EXPENSE = "expense"
    INCOME = "income"
    REFUND = "refund"
    TRANSFER = "transfer"
    ATM_WITHDRAWAL = "atm_withdrawal"
    CASH_DEPOSIT = "cash_deposit"
    BILL_PAYMENT = "bill_payment"


class AccountType(str, Enum):
    BANK = "bank"
    CASH = "cash"


class Category(str, Enum):
    FOOD_DINING = "food_dining"
    GROCERIES = "groceries"
    TRANSPORT = "transport"
    RENT_UTILITIES = "rent_utilities"
    ACADEMICS = "academics"
    SHOPPING = "shopping"
    ENTERTAINMENT = "entertainment"
    ELECTRONICS = "electronics"
    HEALTH = "health"
    SUBSCRIPTIONS = "subscriptions"
    CASH_RECONCILIATION = "cash_reconciliation"
    TRANSFER = "transfer"
    INCOME_ALLOWANCE = "income_allowance"
    REFUND = "refund"
    OTHER = "other"


class VerificationStatus(str, Enum):
    VERIFIED = "verified"
    HIGH_CONFIDENCE = "high_confidence"
    NEEDS_REVIEW = "needs_review"
    USER_ESTIMATED = "user_estimated"
    MANUAL = "manual"


class Recommendation(str, Enum):
    BUY = "BUY"
    WAIT = "WAIT"
    AVOID = "AVOID"


class ShieldStatus(str, Enum):
    COOLING_OFF = "cooling_off"
    STILL_CONSIDERING = "still_considering"
    PURCHASED = "purchased"
    ABANDONED = "abandoned"
    RESISTED = "resisted"


class ScenarioType(str, Enum):
    PURCHASE_IMPACT = "purchase_impact"
    SPENDING_REDUCTION = "spending_reduction"
    UNEXPECTED_EXPENSE = "unexpected_expense"
    GOAL_PLAN = "goal_plan"


class TransactionSource(str, Enum):
    SEED = "seed"
    STATEMENT = "statement"
    RECEIPT_OCR = "receipt_ocr"
    CASH_CHECKIN = "cash_checkin"
    MANUAL = "manual"
    SHIELD_PURCHASE = "shield_purchase"


class UrgencyLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ErrorResponse(BaseModel):
    error: str
    message: str


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str
    sarvam_configured: bool


class FinancialSnapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    as_of: str
    cycle_start_date: date
    cycle_end_date: date
    days_remaining_in_cycle: int
    monthly_allowance: float
    bank_balance: float
    cash_balance: float
    total_available: float
    reserved_commitments: float
    emergency_reserve: float
    pending_goal_contributions: float
    safe_to_spend: float
    deficit_below_floor: float
    safe_per_day: float
    safe_per_week: float
    total_income_this_cycle: float
    total_spent_this_cycle: float
    unreviewed_inbox_count: int
