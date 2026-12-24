from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import APIError, get_session_id
from backend.models import Transaction
from backend.schemas.common import (
    AccountType,
    Category,
    TransactionSource,
    TransactionType,
    VerificationStatus,
)
from backend.schemas.transaction import (
    TransactionCreateRequest,
    TransactionDeleteResponse,
    TransactionListResponse,
    TransactionMutationResponse,
    TransactionUpdateRequest,
)
from backend.services.finance_engine import (
    compute_financial_snapshot,
    record_transaction,
    serialize_transaction,
)

router = APIRouter(prefix="/transactions", tags=["Transactions"])


@router.get("", response_model=TransactionListResponse)
def list_transactions(
    account: Optional[AccountType] = None,
    type: Optional[TransactionType] = None,
    category: Optional[Category] = None,
    verification_status: Optional[VerificationStatus] = None,
    include_duplicates: bool = True,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> TransactionListResponse:
    q = db.query(Transaction).filter(Transaction.session_id == session_id)

    if account is not None:
        q = q.filter(Transaction.account == account.value)
    if type is not None:
        q = q.filter(Transaction.type == type.value)
    if category is not None:
        q = q.filter(Transaction.category == category.value)
    if verification_status is not None:
        q = q.filter(Transaction.verification_status == verification_status.value)
    if not include_duplicates:
        q = q.filter(Transaction.is_duplicate.is_(False))
    if start_date is not None:
        q = q.filter(Transaction.date >= start_date)
    if end_date is not None:
        q = q.filter(Transaction.date <= end_date)

    total_count = q.count()
    unreviewed_count = (
        db.query(Transaction)
        .filter(
            Transaction.session_id == session_id,
            Transaction.verification_status == VerificationStatus.NEEDS_REVIEW.value,
        )
        .count()
    )

    rows = (
        q.order_by(Transaction.date.desc(), Transaction.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    return TransactionListResponse(
        total_count=total_count,
        unreviewed_count=unreviewed_count,
        items=[serialize_transaction(t) for t in rows],
    )


@router.post("", response_model=TransactionMutationResponse, status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: TransactionCreateRequest,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> TransactionMutationResponse:
    if payload.refund_of_id:
        orig = (
            db.query(Transaction)
            .filter(Transaction.id == payload.refund_of_id, Transaction.session_id == session_id)
            .first()
        )
        if orig is None:
            raise APIError(404, "NOT_FOUND", f"Original transaction '{payload.refund_of_id}' not found.")

    txn = record_transaction(
        db,
        session_id=session_id,
        txn_date=payload.date,
        account=payload.account.value,
        txn_type=payload.type.value,
        category=payload.category.value,
        amount=payload.amount,
        merchant=payload.merchant,
        raw_description=payload.raw_description,
        verification_status=VerificationStatus.MANUAL.value,
        confidence=1.0,
        source=TransactionSource.MANUAL.value,
        refund_of_id=payload.refund_of_id,
        commitment_id=payload.commitment_id,
        check_duplicate=False,
    )
    snapshot = compute_financial_snapshot(db, session_id)
    return TransactionMutationResponse(
        transaction=serialize_transaction(txn),
        snapshot=snapshot,
    )


@router.patch("/{transaction_id}", response_model=TransactionMutationResponse)
def update_transaction(
    transaction_id: str,
    payload: TransactionUpdateRequest,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> TransactionMutationResponse:
    txn = (
        db.query(Transaction)
        .filter(Transaction.id == transaction_id, Transaction.session_id == session_id)
        .first()
    )
    if txn is None:
        raise APIError(404, "NOT_FOUND", f"Transaction '{transaction_id}' not found.")

    if payload.date is not None:
        txn.date = payload.date
    if payload.account is not None:
        txn.account = payload.account.value
    if payload.category is not None:
        txn.category = payload.category.value
    if payload.merchant is not None:
        txn.merchant = payload.merchant
    if payload.amount is not None:
        txn.amount = float(payload.amount)
    if payload.type is not None:
        txn.type = payload.type.value
    if payload.verification_status is not None:
        txn.verification_status = payload.verification_status.value
    if payload.is_duplicate is not None:
        txn.is_duplicate = payload.is_duplicate
        if not payload.is_duplicate:
            txn.duplicate_of_id = None
    if payload.refund_of_id is not None:
        txn.refund_of_id = payload.refund_of_id

    db.commit()
    db.refresh(txn)
    snapshot = compute_financial_snapshot(db, session_id)
    return TransactionMutationResponse(
        transaction=serialize_transaction(txn),
        snapshot=snapshot,
    )


@router.delete("/{transaction_id}", response_model=TransactionDeleteResponse)
def delete_transaction(
    transaction_id: str,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> TransactionDeleteResponse:
    txn = (
        db.query(Transaction)
        .filter(Transaction.id == transaction_id, Transaction.session_id == session_id)
        .first()
    )
    if txn is None:
        raise APIError(404, "NOT_FOUND", f"Transaction '{transaction_id}' not found.")

    db.delete(txn)
    db.commit()
    snapshot = compute_financial_snapshot(db, session_id)
    return TransactionDeleteResponse(
        deleted_id=transaction_id,
        snapshot=snapshot,
    )
