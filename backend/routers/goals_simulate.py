from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import APIError, get_session_id
from backend.models import SavingsGoal
from backend.schemas.common import (
    Category,
    TransactionSource,
    TransactionType,
    VerificationStatus,
)
from backend.schemas.goal_simulate import (
    GoalCreateRequest,
    GoalDeleteResponse,
    GoalMutationResponse,
    GoalPatchRequest,
    GoalResponse,
    GoalsListResponse,
    SimulateBaselineSnapshot,
    SimulateRequest,
    SimulateResponse,
)
from backend.services.finance_engine import (
    compute_financial_snapshot,
    record_transaction,
    run_what_if_simulation,
)

router = APIRouter(tags=["Goals & Simulator"])


def _serialize_goal(goal: SavingsGoal) -> GoalResponse:
    target = float(goal.target_amount)
    current = float(goal.current_amount)
    pledge = float(goal.monthly_pledge)
    contributed = float(goal.contributed_this_cycle)

    remaining = max(0.0, target - current)
    progress = (current / target * 100.0) if target > 0 else 0.0
    if remaining <= 0.0:
        est_months = 0.0
    elif pledge > 0.0:
        est_months = round(remaining / pledge, 1)
    else:
        est_months = None

    return GoalResponse(
        id=goal.id,
        title=goal.title,
        target_amount=round(target, 2),
        current_amount=round(current, 2),
        monthly_pledge=round(pledge, 2),
        contributed_this_cycle=round(contributed, 2),
        remaining_amount=round(remaining, 2),
        progress_percent=round(min(100.0, progress), 2),
        estimated_months_to_goal=est_months,
        target_date=goal.target_date,
        is_active=goal.is_active,
    )


@router.get("/goals", response_model=GoalsListResponse)
def list_goals(
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> GoalsListResponse:
    rows = (
        db.query(SavingsGoal)
        .filter(SavingsGoal.session_id == session_id)
        .order_by(SavingsGoal.created_at.asc())
        .all()
    )
    return GoalsListResponse(items=[_serialize_goal(g) for g in rows])


@router.post("/goals", response_model=GoalMutationResponse, status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreateRequest,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> GoalMutationResponse:
    goal = SavingsGoal(
        id=f"goal_{uuid.uuid4().hex[:10]}",
        session_id=session_id,
        title=payload.title,
        target_amount=float(payload.target_amount),
        current_amount=float(payload.current_amount),
        monthly_pledge=float(payload.monthly_pledge),
        contributed_this_cycle=0.0,
        target_date=payload.target_date,
        is_active=True,
        created_at=datetime.now(timezone.utc),
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)

    snapshot = compute_financial_snapshot(db, session_id)
    return GoalMutationResponse(goal=_serialize_goal(goal), snapshot=snapshot)


@router.patch("/goals/{goal_id}", response_model=GoalMutationResponse)
def update_goal(
    goal_id: str,
    payload: GoalPatchRequest,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> GoalMutationResponse:
    goal = (
        db.query(SavingsGoal)
        .filter(SavingsGoal.id == goal_id, SavingsGoal.session_id == session_id)
        .first()
    )
    if goal is None:
        raise APIError(404, "NOT_FOUND", f"Savings goal '{goal_id}' not found.")

    if payload.title is not None:
        goal.title = payload.title
    if payload.target_amount is not None:
        goal.target_amount = float(payload.target_amount)
    if payload.monthly_pledge is not None:
        goal.monthly_pledge = float(payload.monthly_pledge)
    if payload.target_date is not None:
        goal.target_date = payload.target_date
    if payload.is_active is not None:
        goal.is_active = payload.is_active

    if payload.add_contribution is not None:
        contrib = float(payload.add_contribution)
        goal.current_amount = float(goal.current_amount) + contrib
        goal.contributed_this_cycle = float(goal.contributed_this_cycle) + contrib
        db.commit()
        db.refresh(goal)

        if payload.deduct_from_account is not None:
            record_transaction(
                db,
                session_id=session_id,
                txn_date=datetime.now(timezone.utc).date(),
                account=payload.deduct_from_account.value,
                txn_type=TransactionType.EXPENSE.value,
                category=Category.OTHER.value,
                amount=contrib,
                merchant=f"Goal Contribution: {goal.title}",
                raw_description=f"Allocated toward savings goal {goal.id}",
                verification_status=VerificationStatus.VERIFIED.value,
                confidence=1.0,
                source=TransactionSource.MANUAL.value,
                check_duplicate=False,
            )
    else:
        db.commit()
        db.refresh(goal)

    snapshot = compute_financial_snapshot(db, session_id)
    return GoalMutationResponse(goal=_serialize_goal(goal), snapshot=snapshot)


@router.delete("/goals/{goal_id}", response_model=GoalDeleteResponse)
def delete_goal(
    goal_id: str,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> GoalDeleteResponse:
    goal = (
        db.query(SavingsGoal)
        .filter(SavingsGoal.id == goal_id, SavingsGoal.session_id == session_id)
        .first()
    )
    if goal is None:
        raise APIError(404, "NOT_FOUND", f"Savings goal '{goal_id}' not found.")

    db.delete(goal)
    db.commit()
    snapshot = compute_financial_snapshot(db, session_id)
    return GoalDeleteResponse(deleted_id=goal_id, snapshot=snapshot)


@router.post("/simulate", response_model=SimulateResponse)
def simulate_what_if(
    payload: SimulateRequest,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> SimulateResponse:
    result = run_what_if_simulation(
        db,
        session_id=session_id,
        scenario_type=payload.scenario_type,
        params=payload.params,
    )
    return SimulateResponse(
        scenario_type=payload.scenario_type,
        baseline_snapshot=SimulateBaselineSnapshot(**result["baseline_snapshot"]),
        projected=result["projected"],
        timeline_projection=result["timeline_projection"],
        summary_text=result["summary_text"],
    )
