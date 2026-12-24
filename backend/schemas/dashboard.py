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
    recent_transactions: List[TransactionResponse]
    insights: List[DashboardInsight]
