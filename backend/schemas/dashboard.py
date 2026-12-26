from datetime import date
from typing import List, Literal, Optional

from pydantic import BaseModel

from backend.schemas.common import Category, FinancialSnapshot
from backend.schemas.profile import FixedCommitmentResponse
from backend.schemas.transaction import TransactionResponse


class CategoryBreakdownItem(BaseModel):
    category: Category
    amount: float
    percentage_of_spend: float
    transaction_count: int


class SpendingTrendItem(BaseModel):
    date: date
    bank_spent: float
    cash_spent: float
    total_spent: float


class DashboardGoalSummary(BaseModel):
    id: str
    title: str
    target_amount: float
    current_amount: float
    monthly_pledge: float
    contributed_this_cycle: float
    progress_percent: float
    target_date: Optional[date] = None


class DashboardShieldSummary(BaseModel):
    active_cooling_count: int
    active_cooling_value: float
    abandoned_count: int
    total_saved_abandoned: float


class DashboardInsight(BaseModel):
    type: str
    severity: Literal["info", "warning", "positive"]
    text: str


class DashboardResponse(BaseModel):
    snapshot: FinancialSnapshot
    commitments_upcoming: List[FixedCommitmentResponse]
    category_breakdown: List[CategoryBreakdownItem]
    spending_trend: List[SpendingTrendItem]
    goals_summary: List[DashboardGoalSummary]
    shield_summary: DashboardShieldSummary
    money_saved_by_resisting: float = 0.0
    impulses_dodged_count: int = 0
    total_owed_to_you: float = 0.0
    total_you_owe: float = 0.0
    net_split_balance: float = 0.0
    true_safe_to_spend_after_splits: float = 0.0
    recent_transactions: List[TransactionResponse]
    insights: List[DashboardInsight]
