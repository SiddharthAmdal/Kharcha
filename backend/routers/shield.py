from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import APIError, get_session_id
from backend.models import ImpulseShieldItem, PurchaseAssessment, SavingsGoal
from backend.schemas.common import (
    Category,
    Recommendation,
    ShieldStatus,
    TransactionSource,
    TransactionType,
    VerificationStatus,
)
from backend.schemas.shield import (
    ImpulseResistRequest,
    ImpulseResistResponse,
    ShieldCreateRequest,
    ShieldCreateResponse,
    ShieldFullSummary,
    ShieldItemResponse,
    ShieldListResponse,
    ShieldPatchRequest,
    ShieldPatchResponse,
)
from backend.services.finance_engine import (
    compute_financial_snapshot,
    compute_resisted_savings,
    format_iso_utc,
    record_transaction,
    serialize_transaction,
)

router = APIRouter(prefix="/shield", tags=["48-Hour Impulse Shield"])
impulse_router = APIRouter(prefix="/impulse", tags=["48-Hour Impulse Shield"])

ALLOWED_TRANSITIONS = {
    ShieldStatus.COOLING_OFF.value: {
        ShieldStatus.ABANDONED.value,
        ShieldStatus.RESISTED.value,
        ShieldStatus.PURCHASED.value,
        ShieldStatus.STILL_CONSIDERING.value,
    },
    ShieldStatus.STILL_CONSIDERING.value: {
        ShieldStatus.ABANDONED.value,
        ShieldStatus.RESISTED.value,
        ShieldStatus.PURCHASED.value,
        ShieldStatus.COOLING_OFF.value,
    },
    # Terminal states cannot transition
    ShieldStatus.ABANDONED.value: set(),
    ShieldStatus.RESISTED.value: set(),
    ShieldStatus.PURCHASED.value: set(),
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _serialize_shield_item(item: ImpulseShieldItem, now: Optional[datetime] = None) -> ShieldItemResponse:
    ref_now = now or _utcnow()
    until = _as_utc(item.cooling_off_until)
    is_terminal = item.status in (
        ShieldStatus.ABANDONED.value,
        ShieldStatus.RESISTED.value,
        ShieldStatus.PURCHASED.value,
    )
    if is_terminal:
        hours_remaining = 0.0
        is_complete = True
    else:
        delta_hours = (until - ref_now).total_seconds() / 3600.0
        hours_remaining = round(max(0.0, delta_hours), 2)
        is_complete = delta_hours <= 0.0

    rec = Recommendation(item.initial_recommendation) if item.initial_recommendation else None
    return ShieldItemResponse(
        id=item.id,
        assessment_id=item.assessment_id,
        item_name=item.item_name,
        amount=round(float(item.amount), 2),
        category=Category(item.category),
        status=ShieldStatus(item.status),
        initial_recommendation=rec,
        created_at=format_iso_utc(item.created_at),
        cooling_off_until=format_iso_utc(item.cooling_off_until),
        hours_remaining=hours_remaining,
        is_cooling_complete=is_complete,
        resolved_at=format_iso_utc(item.resolved_at) if item.resolved_at else None,
        boosted_goal_id=item.boosted_goal_id,
        notes=item.notes,
    )


def _build_full_shield_summary(db: Session, session_id: str) -> ShieldFullSummary:
    """
    Financial Integrity Rule #8:
    total_saved_abandoned sums amount ONLY for items with status == 'abandoned'.
    """
    items = (
        db.query(ImpulseShieldItem)
        .filter(ImpulseShieldItem.session_id == session_id)
        .all()
    )
    cooling = [i for i in items if i.status == ShieldStatus.COOLING_OFF.value]
    considering = [i for i in items if i.status == ShieldStatus.STILL_CONSIDERING.value]
    purchased = [i for i in items if i.status == ShieldStatus.PURCHASED.value]
    abandoned = [i for i in items if i.status == ShieldStatus.ABANDONED.value]

    return ShieldFullSummary(
        active_cooling_count=len(cooling),
        active_cooling_value=round(sum(float(i.amount) for i in cooling), 2),
        still_considering_count=len(considering),
        purchased_count=len(purchased),
        abandoned_count=len(abandoned),
        total_saved_abandoned=round(sum(float(i.amount) for i in abandoned), 2),
    )


@router.get("", response_model=ShieldListResponse)
def list_shield_items(
    status_filter: Optional[ShieldStatus] = None,
    status: Optional[ShieldStatus] = None,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> ShieldListResponse:
    effective_status = status or status_filter
    q = db.query(ImpulseShieldItem).filter(ImpulseShieldItem.session_id == session_id)
    if effective_status is not None:
        q = q.filter(ImpulseShieldItem.status == effective_status.value)

    rows = q.order_by(ImpulseShieldItem.created_at.desc()).all()
    now = _utcnow()
    return ShieldListResponse(
        summary=_build_full_shield_summary(db, session_id),
        items=[_serialize_shield_item(i, now=now) for i in rows],
    )


@router.post("", response_model=ShieldCreateResponse, status_code=status.HTTP_201_CREATED)
def create_shield_item(
    payload: ShieldCreateRequest,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> ShieldCreateResponse:
    assessment: Optional[PurchaseAssessment] = None
    if payload.assessment_id:
        assessment = (
            db.query(PurchaseAssessment)
            .filter(
                PurchaseAssessment.id == payload.assessment_id,
                PurchaseAssessment.session_id == session_id,
            )
            .first()
        )
        if assessment is None:
            raise APIError(404, "NOT_FOUND", f"Purchase assessment '{payload.assessment_id}' not found.")

    item_name = payload.item_name or (assessment.item_name if assessment else None)
    amount = payload.amount if payload.amount is not None else (assessment.amount if assessment else None)
    category = (
        payload.category.value
        if payload.category is not None
        else (assessment.category if assessment else Category.OTHER.value)
    )
    initial_rec = assessment.recommendation if assessment else None

    if not item_name or amount is None or amount <= 0:
        raise APIError(
            422,
            "VALIDATION_ERROR",
            "Provide either a valid 'assessment_id' or both 'item_name' and positive 'amount'.",
        )

    now = _utcnow()
    item = ImpulseShieldItem(
        id=f"shld_{uuid.uuid4().hex[:10]}",
        session_id=session_id,
        assessment_id=payload.assessment_id,
        item_name=item_name,
        amount=float(amount),
        category=category,
        status=ShieldStatus.COOLING_OFF.value,
        initial_recommendation=initial_rec,
        created_at=now,
        cooling_off_until=now + timedelta(hours=48),
        resolved_at=None,
        notes=payload.notes,
    )
    db.add(item)
    db.commit()
    db.refresh(item)

    return ShieldCreateResponse(
        item=_serialize_shield_item(item, now=now),
        summary=_build_full_shield_summary(db, session_id),
    )


@router.patch("/{shield_id}", response_model=ShieldPatchResponse)
def update_shield_item(
    shield_id: str,
    payload: ShieldPatchRequest,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> ShieldPatchResponse:
    item = (
        db.query(ImpulseShieldItem)
        .filter(
            ImpulseShieldItem.id == shield_id,
            ImpulseShieldItem.session_id == session_id,
        )
        .first()
    )
    if item is None:
        raise APIError(404, "NOT_FOUND", f"Impulse Shield item '{shield_id}' not found.")

    allowed_next = ALLOWED_TRANSITIONS.get(item.status, set())
    if payload.status.value not in allowed_next:
        raise APIError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot transition Impulse Shield item from '{item.status}' to '{payload.status.value}'.",
        )

    now = _utcnow()
    item.status = payload.status.value
    if payload.notes is not None:
        item.notes = payload.notes

    if payload.status in (ShieldStatus.ABANDONED, ShieldStatus.PURCHASED):
        item.resolved_at = now
    elif payload.status == ShieldStatus.COOLING_OFF:
        item.cooling_off_until = now + timedelta(hours=48)
        item.resolved_at = None

    db.commit()
    db.refresh(item)

    created_txn_resp = None
    if payload.status == ShieldStatus.PURCHASED and payload.record_transaction:
        txn = record_transaction(
            db,
            session_id=session_id,
            txn_date=now.date(),
            account=payload.account.value,
            txn_type=TransactionType.EXPENSE.value,
            category=item.category,
            amount=float(item.amount),
            merchant=item.item_name,
            raw_description=f"Purchased from 48-Hour Impulse Shield ({item.id})",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=1.0,
            source=TransactionSource.SHIELD_PURCHASE.value,
            check_duplicate=False,
        )
        created_txn_resp = serialize_transaction(txn)

    snapshot = compute_financial_snapshot(db, session_id)
    return ShieldPatchResponse(
        item=_serialize_shield_item(item, now=now),
        summary=_build_full_shield_summary(db, session_id),
        created_transaction=created_txn_resp,
        snapshot=snapshot,
    )


@impulse_router.post("/{item_id}/resist", response_model=ImpulseResistResponse)
def resist_impulse_and_boost_goal(
    item_id: str,
    payload: Optional[ImpulseResistRequest] = None,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> ImpulseResistResponse:
    """
    'Impulse Dodged -> Goal Boost' loop:
      - Marks an active impulse item as 'resisted' with timestamp.
      - If boost_goal_id is provided, atomically adds the saved amount to the target goal's progress.
      - Returns 404 if item_id or boost_goal_id does not exist, and 400 if item is already resolved.
    """
    item = (
        db.query(ImpulseShieldItem)
        .filter(
            ImpulseShieldItem.id == item_id,
            ImpulseShieldItem.session_id == session_id,
        )
        .first()
    )
    if item is None:
        raise APIError(404, "NOT_FOUND", f"Impulse item '{item_id}' not found.")

    if item.status in (
        ShieldStatus.RESISTED.value,
        ShieldStatus.ABANDONED.value,
        ShieldStatus.PURCHASED.value,
    ):
        raise APIError(
            400,
            "ALREADY_RESOLVED",
            f"Impulse item '{item_id}' is already resolved with status '{item.status}'.",
        )

    boost_goal_id_raw = payload.boost_goal_id if payload else None
    boost_goal_id = str(boost_goal_id_raw) if boost_goal_id_raw is not None else None

    target_goal: Optional[SavingsGoal] = None
    if boost_goal_id:
        target_goal = (
            db.query(SavingsGoal)
            .filter(
                SavingsGoal.id == boost_goal_id,
                SavingsGoal.session_id == session_id,
            )
            .first()
        )
        if target_goal is None:
            raise APIError(404, "NOT_FOUND", f"Savings goal '{boost_goal_id}' not found.")

    now = _utcnow()
    saved_amt = float(item.amount)
    item.status = ShieldStatus.RESISTED.value
    item.resolved_at = now
    item.boosted_goal_id = boost_goal_id

    boosted_goal_summary = None
    if target_goal is not None:
        target_goal.current_amount = float(target_goal.current_amount) + saved_amt
        target_goal.contributed_this_cycle = float(target_goal.contributed_this_cycle) + saved_amt

    db.commit()
    db.refresh(item)
    if target_goal is not None:
        db.refresh(target_goal)
        progress_pct = (
            (float(target_goal.current_amount) / float(target_goal.target_amount) * 100.0)
            if float(target_goal.target_amount) > 0
            else 0.0
        )
        boosted_goal_summary = {
            "id": target_goal.id,
            "title": target_goal.title,
            "current_amount": round(float(target_goal.current_amount), 2),
            "target_amount": round(float(target_goal.target_amount), 2),
            "progress_percent": round(min(100.0, progress_pct), 2),
        }

    money_saved, dodged_count = compute_resisted_savings(db, session_id)
    snapshot = compute_financial_snapshot(db, session_id)

    return ImpulseResistResponse(
        item=_serialize_shield_item(item, now=now),
        saved_amount=round(saved_amt, 2),
        boosted_goal=boosted_goal_summary,
        money_saved_by_resisting=round(money_saved, 2),
        impulses_dodged_count=dodged_count,
        snapshot=snapshot,
    )
