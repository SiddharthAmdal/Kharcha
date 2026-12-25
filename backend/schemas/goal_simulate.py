from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from backend.schemas.common import AccountType, FinancialSnapshot, ScenarioType


class GoalResponse(BaseModel):
    id: str
    title: str
    target_amount: float
    current_amount: float
    monthly_pledge: float
    contributed_this_cycle: float
    remaining_amount: float
    progress_percent: float
    estimated_months_to_goal: Optional[float] = None
    target_date: Optional[date] = None
    is_active: bool


class GoalsListResponse(BaseModel):
    items: List[GoalResponse]


class GoalCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    target_amount: float = Field(..., gt=0.0)
    current_amount: float = Field(default=0.0, ge=0.0)
    monthly_pledge: float = Field(default=0.0, ge=0.0)
    target_date: Optional[date] = None


class GoalPatchRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=160)
    target_amount: Optional[float] = Field(default=None, gt=0.0)
    monthly_pledge: Optional[float] = Field(default=None, ge=0.0)
    add_contribution: Optional[float] = Field(default=None, gt=0.0)
    deduct_from_account: Optional[AccountType] = None
    target_date: Optional[date] = None
    is_active: Optional[bool] = None


class GoalMutationResponse(BaseModel):
    goal: GoalResponse
    snapshot: FinancialSnapshot


class GoalDeleteResponse(BaseModel):
    deleted_id: str
    snapshot: FinancialSnapshot


class SimulateRequest(BaseModel):
    scenario_type: ScenarioType
    params: Dict[str, Any] = Field(default_factory=dict)


class SimulateBaselineSnapshot(BaseModel):
    safe_to_spend: float
    safe_per_day: float
    emergency_reserve: float
    total_available: float


class SimulateResponse(BaseModel):
    scenario_type: ScenarioType
    baseline_snapshot: SimulateBaselineSnapshot
    projected: Dict[str, Any]
    timeline_projection: List[Dict[str, Any]]
    summary_text: str
