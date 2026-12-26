from __future__ import annotations

import calendar
import re
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from backend.dependencies import APIError
from backend.models import (
    FixedCommitment,
    ImpulseShieldItem,
    SavingsGoal,
    SplitEntry,
    Transaction,
    UserProfile,
)
from backend.schemas.common import (
    AccountType,
    Category,
    FinancialSnapshot,
    ScenarioType,
    ShieldStatus,
    TransactionSource,
    TransactionType,
    VerificationStatus,
)
from backend.schemas.dashboard import (
    CategoryBreakdownItem,
    DashboardGoalSummary,
    DashboardInsight,
    DashboardResponse,
    DashboardShieldSummary,
    SpendingTrendItem,
)
from backend.schemas.profile import FixedCommitmentResponse
from backend.schemas.transaction import TransactionResponse


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def format_iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_cycle_bounds(today: date, cycle_start_day: int = 1) -> Tuple[date, date]:
    """Compute inclusive (cycle_start_date, cycle_end_date) for a billing/allowance cycle."""
    day = max(1, min(28, cycle_start_day))
    if today.day >= day:
        start = date(today.year, today.month, day)
        if today.month == 12:
            next_start = date(today.year + 1, 1, day)
        else:
            next_start = date(today.year, today.month + 1, day)
    else:
        if today.month == 1:
            start = date(today.year - 1, 12, day)
        else:
            start = date(today.year, today.month - 1, day)
        next_start = date(today.year, today.month, day)

    if day == 1:
        last_day = calendar.monthrange(start.year, start.month)[1]
        end = date(start.year, start.month, last_day)
    else:
        end = next_start - timedelta(days=1)
    return start, end


def _normalize_merchant_text(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
    # Strip common UPI/banking noise tokens so 'UPI/SWIGGY/9921/ORDER' matches 'Swiggy'
    noise = {"upi", "imps", "neft", "pos", "atm", "wdl", "order", "payment", "pay", "masked", "id", "card", "ref"}
    tokens = [tok for tok in cleaned.split() if tok and tok not in noise and not tok.isdigit()]
    return " ".join(tokens)


def merchant_similarity(a: str, b: str) -> float:
    norm_a = _normalize_merchant_text(a)
    norm_b = _normalize_merchant_text(b)
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b or norm_a in norm_b or norm_b in norm_a:
        return 1.0
    return SequenceMatcher(None, norm_a, norm_b).ratio()


def find_duplicate_transaction(
    db: Session,
    session_id: str,
    txn_date: date,
    amount: float,
    account: str,
    merchant: str,
    raw_description: Optional[str] = None,
    exclude_id: Optional[str] = None,
) -> Optional[Transaction]:
    """
    Detect suspected duplicate:
      - date within ±1 day
      - exact amount (within 1 paise)
      - same account
      - normalized merchant/description similarity >= 0.75
    """
    min_date = txn_date - timedelta(days=1)
    max_date = txn_date + timedelta(days=1)

    candidates = (
        db.query(Transaction)
        .filter(
            Transaction.session_id == session_id,
            Transaction.is_duplicate.is_(False),
            Transaction.account == account,
            Transaction.date >= min_date,
            Transaction.date <= max_date,
        )
        .all()
    )

    candidate_text = f"{merchant} {raw_description or ''}".strip()
    for existing in candidates:
        if exclude_id and existing.id == exclude_id:
            continue
        if abs(existing.amount - amount) >= 0.01:
            continue
        existing_text = f"{existing.merchant} {existing.raw_description or ''}".strip()
        sim = max(
            merchant_similarity(merchant, existing.merchant),
            merchant_similarity(candidate_text, existing_text),
        )
        if sim >= 0.75:
            return existing
    return None


def _compute_raw_metrics(
    db: Session,
    session_id: str,
    as_of: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Core deterministic calculation keeping all intermediate arithmetic UNROUNDED.
    Rounding happens only at serialization time.
    """
    now = as_of or _utcnow()
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    today = now.date()

    profile = db.query(UserProfile).filter(UserProfile.session_id == session_id).first()
    if profile is None:
        raise ValueError(f"Profile not found for session_id={session_id}")

    cycle_start, cycle_end = get_cycle_bounds(today, profile.cycle_start_day)
    days_remaining = max(1, (cycle_end - today).days + 1)

    all_txns: List[Transaction] = (
        db.query(Transaction)
        .filter(Transaction.session_id == session_id)
        .order_by(Transaction.date.desc(), Transaction.created_at.desc())
        .all()
    )
    commitments: List[FixedCommitment] = (
        db.query(FixedCommitment)
        .filter(FixedCommitment.session_id == session_id)
        .order_by(FixedCommitment.due_date.asc())
        .all()
    )
    goals: List[SavingsGoal] = (
        db.query(SavingsGoal)
        .filter(SavingsGoal.session_id == session_id)
        .order_by(SavingsGoal.created_at.asc())
        .all()
    )

    bank_balance: float = float(profile.opening_bank_balance)
    cash_balance: float = float(profile.opening_cash_balance)
    total_income_this_cycle: float = 0.0
    total_spent_this_cycle: float = 0.0
    unreviewed_inbox_count: int = 0

    txn_by_id: Dict[str, Transaction] = {t.id: t for t in all_txns}

    for txn in all_txns:
        if txn.verification_status == VerificationStatus.NEEDS_REVIEW.value:
            unreviewed_inbox_count += 1

        # Financial Integrity Rule #5: Duplicates are strictly excluded from all math.
        if txn.is_duplicate:
            continue

        in_cycle = cycle_start <= txn.date <= cycle_end
        # Non-seed user-ingested transactions (PDF statements, receipts, manual/cash) always flow into
        # cycle spend analytics even when a real bank statement carries dates from an earlier month.
        include_in_cycle_analytics = in_cycle or (txn.source != TransactionSource.SEED.value)
        amt = float(txn.amount)
        t_type = txn.type

        # Financial Integrity Rules #1, #2, #3: Atomic internal transfers
        if t_type == TransactionType.ATM_WITHDRAWAL.value:
            bank_balance -= amt
            cash_balance += amt
            continue

        if t_type == TransactionType.CASH_DEPOSIT.value:
            cash_balance -= amt
            bank_balance += amt
            continue

        if t_type == TransactionType.TRANSFER.value:
            continue

        if t_type == TransactionType.INCOME.value:
            if txn.account == AccountType.BANK.value:
                bank_balance += amt
            else:
                cash_balance += amt
            if include_in_cycle_analytics and txn.category != Category.CASH_RECONCILIATION.value:
                total_income_this_cycle += amt
            continue

        # Financial Integrity Rule #4: Refunds credit account & net spend rather than inflating income
        if t_type == TransactionType.REFUND.value:
            if txn.account == AccountType.BANK.value:
                bank_balance += amt
            else:
                cash_balance += amt
            if include_in_cycle_analytics:
                total_spent_this_cycle -= amt
            continue

        # expense or bill_payment
        if t_type in (TransactionType.EXPENSE.value, TransactionType.BILL_PAYMENT.value):
            if txn.account == AccountType.BANK.value:
                bank_balance -= amt
            else:
                cash_balance -= amt
            if include_in_cycle_analytics:
                total_spent_this_cycle += amt

    total_spent_this_cycle = max(0.0, total_spent_this_cycle)
    total_available = bank_balance + cash_balance

    reserved_commitments = sum(
        float(c.amount) for c in commitments if (not c.is_paid and c.due_date <= cycle_end)
    )
    emergency_reserve = float(profile.emergency_reserve)
    pending_goal_contributions = sum(
        max(0.0, float(g.monthly_pledge) - float(g.contributed_this_cycle))
        for g in goals
        if g.is_active
    )

    raw_discretionary = (
        total_available
        - reserved_commitments
        - emergency_reserve
        - pending_goal_contributions
    )
    safe_to_spend = max(0.0, raw_discretionary)
    deficit_below_floor = max(0.0, -raw_discretionary)
    safe_per_day = safe_to_spend / days_remaining
    safe_per_week = min(safe_to_spend, safe_per_day * min(7, days_remaining))

    return {
        "now": now,
        "today": today,
        "profile": profile,
        "cycle_start_date": cycle_start,
        "cycle_end_date": cycle_end,
        "days_remaining_in_cycle": days_remaining,
        "monthly_allowance": float(profile.monthly_allowance),
        "bank_balance": bank_balance,
        "cash_balance": cash_balance,
        "total_available": total_available,
        "reserved_commitments": reserved_commitments,
        "emergency_reserve": emergency_reserve,
        "pending_goal_contributions": pending_goal_contributions,
        "raw_discretionary": raw_discretionary,
        "safe_to_spend": safe_to_spend,
        "deficit_below_floor": deficit_below_floor,
        "safe_per_day": safe_per_day,
        "safe_per_week": safe_per_week,
        "total_income_this_cycle": total_income_this_cycle,
        "total_spent_this_cycle": total_spent_this_cycle,
        "unreviewed_inbox_count": unreviewed_inbox_count,
        "all_txns": all_txns,
        "txn_by_id": txn_by_id,
        "commitments": commitments,
        "goals": goals,
    }


def serialize_snapshot(raw: Dict[str, Any]) -> FinancialSnapshot:
    return FinancialSnapshot(
        as_of=format_iso_utc(raw["now"]),
        cycle_start_date=raw["cycle_start_date"],
        cycle_end_date=raw["cycle_end_date"],
        days_remaining_in_cycle=raw["days_remaining_in_cycle"],
        monthly_allowance=round(raw["monthly_allowance"], 2),
        bank_balance=round(raw["bank_balance"], 2),
        cash_balance=round(raw["cash_balance"], 2),
        total_available=round(raw["total_available"], 2),
        reserved_commitments=round(raw["reserved_commitments"], 2),
        emergency_reserve=round(raw["emergency_reserve"], 2),
        pending_goal_contributions=round(raw["pending_goal_contributions"], 2),
        safe_to_spend=round(raw["safe_to_spend"], 2),
        deficit_below_floor=round(raw["deficit_below_floor"], 2),
        safe_per_day=round(raw["safe_per_day"], 2),
        safe_per_week=round(raw["safe_per_week"], 2),
        total_income_this_cycle=round(raw["total_income_this_cycle"], 2),
        total_spent_this_cycle=round(raw["total_spent_this_cycle"], 2),
        unreviewed_inbox_count=raw["unreviewed_inbox_count"],
    )


def compute_financial_snapshot(
    db: Session,
    session_id: str,
    as_of: Optional[datetime] = None,
) -> FinancialSnapshot:
    raw = _compute_raw_metrics(db, session_id, as_of=as_of)
    return serialize_snapshot(raw)


def compute_purchase_affordability(
    db: Session,
    session_id: str,
    amount: float,
    account: str = AccountType.BANK.value,
    as_of: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Deterministic affordability math for Impulse Purchase Reasoning Engine.
    Rule: touches_emergency_reserve is True ONLY when amount > (safe_to_spend + pending_goal_contributions),
    meaning shortfalls absorb pending goal pledges first, then emergency reserve.
    """
    raw = _compute_raw_metrics(db, session_id, as_of=as_of)
    amt = float(amount)
    safe_before = raw["safe_to_spend"]
    pending_goals = raw["pending_goal_contributions"]
    days_remaining = raw["days_remaining_in_cycle"]
    monthly_allowance = raw["monthly_allowance"]

    safe_after = max(0.0, safe_before - amt)
    shortfall_beyond_safe = max(0.0, amt - safe_before)
    delays_goal_pledge_by = min(shortfall_beyond_safe, pending_goals)
    touches_emergency_reserve = amt > (safe_before + pending_goals)

    recorded_account_balance = (
        raw["bank_balance"] if account == AccountType.BANK.value else raw["cash_balance"]
    )
    pct_of_allowance = (amt / monthly_allowance * 100.0) if monthly_allowance > 0 else 0.0
    pct_of_safe = (amt / safe_before * 100.0) if safe_before > 0 else (100.0 if amt > 0 else 0.0)
    safe_per_day_after = safe_after / days_remaining

    return {
        "recorded_account_balance": round(recorded_account_balance, 2),
        "total_available_before": round(raw["total_available"], 2),
        "safe_to_spend_before": round(safe_before, 2),
        "safe_to_spend_after": round(safe_after, 2),
        "exceeds_safe_to_spend": amt > safe_before,
        "shortfall_beyond_safe": round(shortfall_beyond_safe, 2),
        "touches_emergency_reserve": touches_emergency_reserve,
        "delays_goal_pledge_by": round(delays_goal_pledge_by, 2),
        "pct_of_monthly_allowance": round(pct_of_allowance, 2),
        "pct_of_safe_to_spend": round(pct_of_safe, 2),
        "safe_per_day_before": round(raw["safe_per_day"], 2),
        "safe_per_day_after": round(safe_per_day_after, 2),
        "days_remaining_in_cycle": days_remaining,
    }


def serialize_transaction(txn: Transaction) -> TransactionResponse:
    return TransactionResponse(
        id=txn.id,
        date=txn.date,
        account=AccountType(txn.account),
        type=TransactionType(txn.type),
        category=Category(txn.category),
        amount=round(float(txn.amount), 2),
        merchant=txn.merchant,
        raw_description=txn.raw_description,
        verification_status=VerificationStatus(txn.verification_status),
        confidence=round(float(txn.confidence), 4),
        source=TransactionSource(txn.source),
        is_duplicate=txn.is_duplicate,
        duplicate_of_id=txn.duplicate_of_id,
        refund_of_id=txn.refund_of_id,
        commitment_id=txn.commitment_id,
        date_confirmed=bool(getattr(txn, "date_confirmed", True)),
        created_at=format_iso_utc(txn.created_at),
    )


def record_transaction(
    db: Session,
    session_id: str,
    *,
    txn_date: date,
    account: str,
    txn_type: str,
    category: str,
    amount: float,
    merchant: str,
    raw_description: Optional[str] = None,
    verification_status: str = VerificationStatus.MANUAL.value,
    confidence: float = 1.0,
    source: str = TransactionSource.MANUAL.value,
    refund_of_id: Optional[str] = None,
    commitment_id: Optional[str] = None,
    date_confirmed: bool = True,
    check_duplicate: bool = False,
) -> Transaction:
    """
    Central ledger write path enforcing:
      - bill_payment flips linked FixedCommitment.is_paid = True
      - optional duplicate flagging (excluding duplicates from balance math)
    """
    is_dup = False
    dup_of_id: Optional[str] = None
    final_status = verification_status

    if check_duplicate:
        existing_dup = find_duplicate_transaction(
            db,
            session_id=session_id,
            txn_date=txn_date,
            amount=amount,
            account=account,
            merchant=merchant,
            raw_description=raw_description,
        )
        if existing_dup is not None:
            is_dup = True
            dup_of_id = existing_dup.id
            final_status = VerificationStatus.NEEDS_REVIEW.value

    if txn_type == TransactionType.BILL_PAYMENT.value and commitment_id and not is_dup:
        commitment = (
            db.query(FixedCommitment)
            .filter(
                FixedCommitment.id == commitment_id,
                FixedCommitment.session_id == session_id,
            )
            .first()
        )
        if commitment is not None:
            commitment.is_paid = True

    txn = Transaction(
        id=f"txn_{uuid.uuid4().hex[:10]}",
        session_id=session_id,
        date=txn_date,
        account=account,
        type=txn_type,
        category=category,
        amount=float(amount),
        merchant=merchant,
        raw_description=raw_description,
        verification_status=final_status,
        confidence=float(confidence),
        source=source,
        is_duplicate=is_dup,
        duplicate_of_id=dup_of_id,
        refund_of_id=refund_of_id,
        commitment_id=commitment_id,
        date_confirmed=bool(date_confirmed),
        created_at=_utcnow(),
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)
    return txn


def apply_cash_reconciliation(
    db: Session,
    session_id: str,
    actual_cash_on_hand: float,
    reconcile_date: Optional[date] = None,
    as_of: Optional[datetime] = None,
) -> Tuple[Optional[Transaction], float]:
    """
    Explicit, auditable cash-on-hand reconciliation (Financial Integrity Rule #6).
    Never silently resets cash_balance; logs a cash_reconciliation delta transaction if |delta| >= 0.01.
    Returns (created_transaction_or_none, delta = actual - expected).
    """
    raw = _compute_raw_metrics(db, session_id, as_of=as_of)
    expected_cash = raw["cash_balance"]
    delta = float(actual_cash_on_hand) - expected_cash

    if abs(delta) < 0.01:
        return None, 0.0

    txn_type = TransactionType.EXPENSE.value if delta < 0 else TransactionType.INCOME.value
    txn = record_transaction(
        db,
        session_id=session_id,
        txn_date=reconcile_date or raw["today"],
        account=AccountType.CASH.value,
        txn_type=txn_type,
        category=Category.CASH_RECONCILIATION.value,
        amount=abs(delta),
        merchant="Wallet Cash Reconciliation",
        raw_description=(
            f"Explicit cash-on-hand count adjustment "
            f"(expected {round(expected_cash, 2)}, counted {round(float(actual_cash_on_hand), 2)})"
        ),
        verification_status=VerificationStatus.USER_ESTIMATED.value,
        confidence=1.0,
        source=TransactionSource.CASH_CHECKIN.value,
        check_duplicate=False,
    )
    return txn, round(delta, 2)


def compute_category_breakdown(raw: Dict[str, Any]) -> List[CategoryBreakdownItem]:
    """
    Net category spending in the current cycle:
      - Sums expense & bill_payment transactions (non-duplicate)
      - Nets linked refunds against the original expense's category
    """
    cycle_start: date = raw["cycle_start_date"]
    cycle_end: date = raw["cycle_end_date"]
    all_txns: List[Transaction] = raw["all_txns"]
    txn_by_id: Dict[str, Transaction] = raw["txn_by_id"]

    totals: Dict[str, float] = defaultdict(float)
    counts: Dict[str, int] = defaultdict(int)

    for txn in all_txns:
        in_cycle = cycle_start <= txn.date <= cycle_end
        include = in_cycle or (txn.source != TransactionSource.SEED.value)
        if txn.is_duplicate or not include:
            continue
        if txn.type in (TransactionType.EXPENSE.value, TransactionType.BILL_PAYMENT.value):
            totals[txn.category] += float(txn.amount)
            counts[txn.category] += 1
        elif txn.type == TransactionType.REFUND.value and txn.refund_of_id:
            orig = txn_by_id.get(txn.refund_of_id)
            if orig is not None:
                totals[orig.category] -= float(txn.amount)

    # Clamp any category net below 0 to 0.0
    net_totals = {cat: max(0.0, amt) for cat, amt in totals.items() if amt > 0.0}
    total_spend = sum(net_totals.values())

    items: List[CategoryBreakdownItem] = []
    for cat, amt in sorted(net_totals.items(), key=lambda kv: kv[1], reverse=True):
        pct = (amt / total_spend * 100.0) if total_spend > 0 else 0.0
        items.append(
            CategoryBreakdownItem(
                category=Category(cat),
                amount=round(amt, 2),
                percentage_of_spend=round(pct, 2),
                transaction_count=counts[cat],
            )
        )
    return items


def compute_spending_trend(raw: Dict[str, Any]) -> List[SpendingTrendItem]:
    cycle_start: date = raw["cycle_start_date"]
    cycle_end: date = raw["cycle_end_date"]
    all_txns: List[Transaction] = raw["all_txns"]

    daily_bank: Dict[date, float] = defaultdict(float)
    daily_cash: Dict[date, float] = defaultdict(float)

    for txn in all_txns:
        in_cycle = cycle_start <= txn.date <= cycle_end
        include = in_cycle or (txn.source != TransactionSource.SEED.value)
        if txn.is_duplicate or not include:
            continue
        if txn.type in (TransactionType.EXPENSE.value, TransactionType.BILL_PAYMENT.value):
            if txn.account == AccountType.BANK.value:
                daily_bank[txn.date] += float(txn.amount)
            else:
                daily_cash[txn.date] += float(txn.amount)
        elif txn.type == TransactionType.REFUND.value:
            if txn.account == AccountType.BANK.value:
                daily_bank[txn.date] -= float(txn.amount)
            else:
                daily_cash[txn.date] -= float(txn.amount)

    all_dates = sorted(set(daily_bank.keys()) | set(daily_cash.keys()))
    trend: List[SpendingTrendItem] = []
    for d in all_dates:
        b = max(0.0, daily_bank[d])
        c = max(0.0, daily_cash[d])
        trend.append(
            SpendingTrendItem(
                date=d,
                bank_spent=round(b, 2),
                cash_spent=round(c, 2),
                total_spent=round(b + c, 2),
            )
        )
    return trend


def compute_shield_summary(db: Session, session_id: str) -> DashboardShieldSummary:
    """
    Financial Integrity Rule #8:
    ONLY items with status == 'abandoned' count toward total_saved_abandoned.
    """
    items = (
        db.query(ImpulseShieldItem)
        .filter(ImpulseShieldItem.session_id == session_id)
        .all()
    )
    active_cooling = [i for i in items if i.status == ShieldStatus.COOLING_OFF.value]
    abandoned = [i for i in items if i.status == ShieldStatus.ABANDONED.value]

    return DashboardShieldSummary(
        active_cooling_count=len(active_cooling),
        active_cooling_value=round(sum(float(i.amount) for i in active_cooling), 2),
        abandoned_count=len(abandoned),
        total_saved_abandoned=round(sum(float(i.amount) for i in abandoned), 2),
    )


def compute_splits_summary(db: Session, session_id: str) -> Dict[str, float]:
    """Deterministic totals for open (unsettled) Udhaar / Split-the-Bill entries."""
    open_splits = (
        db.query(SplitEntry)
        .filter(SplitEntry.session_id == session_id, SplitEntry.settled.is_(False))
        .all()
    )
    owed_to_you = sum(float(s.amount) for s in open_splits if s.direction == "owed_to_you")
    you_owe = sum(float(s.amount) for s in open_splits if s.direction == "you_owe")
    return {
        "total_owed_to_you": owed_to_you,
        "total_you_owe": you_owe,
        "net_split_balance": owed_to_you - you_owe,
    }


def compute_true_safe_after_splits(safe_to_spend: float, splits_summary: Dict[str, float]) -> float:
    """
    Net splits-adjusted Safe-to-Spend including BOTH owed_to_you (+) and you_owe (-):
      max(0.0, safe_to_spend + total_owed_to_you - total_you_owe)
    """
    return max(0.0, float(safe_to_spend) + float(splits_summary["net_split_balance"]))


def compute_resisted_savings(db: Session, session_id: str) -> Tuple[float, int]:
    """
    Deterministic total saved & count across dodged impulses (status in {'resisted', 'abandoned'}).
    """
    dodged = (
        db.query(ImpulseShieldItem)
        .filter(
            ImpulseShieldItem.session_id == session_id,
            ImpulseShieldItem.status.in_([ShieldStatus.RESISTED.value, ShieldStatus.ABANDONED.value]),
        )
        .all()
    )
    total_saved = sum(float(i.amount) for i in dodged)
    return total_saved, len(dodged)


def detect_silent_leaks(
    db: Session,
    session_id: str,
    as_of: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    100% deterministic Silent Leak & Late-Night Spend Detector:
      1. Late-night discretionary spends (23:00–03:00)
      2. Recurring/subscription leaks (same merchant appearing 2+ times with similar charges)
      3. Micro-spend frequency leaks (frequent small food/snack/delivery orders <= ₹250)
    """
    raw = _compute_raw_metrics(db, session_id, as_of=as_of)
    cycle_start: date = raw["cycle_start_date"]
    cycle_end: date = raw["cycle_end_date"]
    all_txns: List[Transaction] = [t for t in raw["all_txns"] if not t.is_duplicate]

    discretionary_cats = {
        Category.FOOD_DINING.value,
        Category.SHOPPING.value,
        Category.ENTERTAINMENT.value,
        Category.ELECTRONICS.value,
        Category.OTHER.value,
    }
    micro_cats = {
        Category.FOOD_DINING.value,
        Category.GROCERIES.value,
        Category.ENTERTAINMENT.value,
    }

    # 1. Late-night discretionary spends (23:00 to 03:00)
    late_night_txns: List[Transaction] = []
    for txn in all_txns:
        if txn.type not in (TransactionType.EXPENSE.value, TransactionType.BILL_PAYMENT.value):
            continue
        if txn.category not in discretionary_cats:
            continue
        hr = txn.created_at.hour if txn.created_at else 12
        if hr >= 23 or hr < 3:
            late_night_txns.append(txn)

    late_night_total = sum(float(t.amount) for t in late_night_txns)
    late_night_merchants = list(dict.fromkeys(t.merchant for t in late_night_txns))

    # 2. Recurring / subscription leaks (same normalized merchant 2+ times across distinct dates)
    by_merchant: Dict[str, List[Transaction]] = defaultdict(list)
    for txn in all_txns:
        if txn.type not in (TransactionType.EXPENSE.value, TransactionType.BILL_PAYMENT.value):
            continue
        norm_key = _normalize_merchant_text(txn.merchant) or txn.merchant.lower().strip()
        by_merchant[norm_key].append(txn)

    recurring_items: List[Dict[str, Any]] = []
    recurring_monthly_total = 0.0
    for _key, group in by_merchant.items():
        distinct_dates = {t.date for t in group}
        if len(group) < 2 or len(distinct_dates) < 2:
            continue
        amounts = [float(t.amount) for t in group]
        avg_amt = sum(amounts) / len(amounts)
        if avg_amt <= 0:
            continue
        is_similar = all(abs(a - avg_amt) / avg_amt <= 0.25 for a in amounts)
        is_sub_cat = any(
            t.category in (Category.SUBSCRIPTIONS.value, Category.RENT_UTILITIES.value) for t in group
        )
        if is_similar or is_sub_cat:
            annual_est = avg_amt * 12.0
            recurring_monthly_total += avg_amt
            recurring_items.append(
                {
                    "merchant": group[0].merchant,
                    "category": group[0].category,
                    "occurrences": len(group),
                    "average_amount": round(avg_amt, 2),
                    "estimated_annual_cost": round(annual_est, 2),
                }
            )
    recurring_items.sort(key=lambda x: x["estimated_annual_cost"], reverse=True)

    # 3. Micro-spend frequency leaks (<= ₹250 in food/snack/delivery during current cycle or newly ingested)
    micro_txns: List[Transaction] = [
        t
        for t in all_txns
        if ((cycle_start <= t.date <= cycle_end) or (t.source != TransactionSource.SEED.value))
        and t.type == TransactionType.EXPENSE.value
        and t.category in micro_cats
        and float(t.amount) <= 250.0
    ]
    micro_total = sum(float(t.amount) for t in micro_txns)
    micro_merchants = list(dict.fromkeys(t.merchant for t in micro_txns))

    return {
        "as_of": format_iso_utc(raw["now"]),
        "late_night_spends": {
            "count": len(late_night_txns),
            "total_amount": round(late_night_total, 2),
            "merchants": late_night_merchants,
        },
        "recurring_leaks": {
            "count": len(recurring_items),
            "estimated_monthly_total": round(recurring_monthly_total, 2),
            "estimated_annual_total": round(recurring_monthly_total * 12.0, 2),
            "items": recurring_items,
        },
        "micro_spend_leaks": {
            "count": len(micro_txns),
            "total_amount": round(micro_total, 2),
            "merchants": micro_merchants,
        },
        "total_leak_exposure": round(late_night_total + recurring_monthly_total + micro_total, 2),
    }


def build_weekly_briefing_digest(
    db: Session,
    session_id: str,
    as_of: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Deterministic machine-readable digest_payload for GET /api/v1/briefing/weekly
    and Sarvam Cowork weekly digest automation.
    """
    raw = _compute_raw_metrics(db, session_id, as_of=as_of)
    snap = serialize_snapshot(raw)
    today: date = raw["today"]
    week_start = today - timedelta(days=6)

    weekly_spent = 0.0
    cash_recon_delta = 0.0
    for txn in raw["all_txns"]:
        if txn.is_duplicate:
            continue
        in_week = week_start <= txn.date <= today
        recently_ingested = (
            txn.source != TransactionSource.SEED.value
            and txn.created_at is not None
            and txn.created_at.date() >= week_start
        )
        if not (in_week or recently_ingested):
            continue
        if txn.category == Category.CASH_RECONCILIATION.value:
            cash_recon_delta += -float(txn.amount) if txn.type == TransactionType.EXPENSE.value else float(txn.amount)
        if txn.type in (TransactionType.EXPENSE.value, TransactionType.BILL_PAYMENT.value):
            weekly_spent += float(txn.amount)
        elif txn.type == TransactionType.REFUND.value:
            weekly_spent -= float(txn.amount)
    weekly_spent = max(0.0, weekly_spent)

    cat_breakdown = compute_category_breakdown(raw)
    top_cat = cat_breakdown[0] if cat_breakdown else None

    money_saved_resisting, impulses_dodged = compute_resisted_savings(db, session_id)
    splits = compute_splits_summary(db, session_id)
    leaks = detect_silent_leaks(db, session_id, as_of=as_of)

    # Identify top silent leak deterministically
    candidates = [
        ("late_night_spends", leaks["late_night_spends"]["total_amount"], f"Late-night orders ({leaks['late_night_spends']['count']} orders)"),
        ("micro_spend_leaks", leaks["micro_spend_leaks"]["total_amount"], f"Frequent small food/snack orders ({leaks['micro_spend_leaks']['count']} orders)"),
        ("recurring_leaks", leaks["recurring_leaks"]["estimated_monthly_total"], f"Recurring subscriptions ({leaks['recurring_leaks']['count']} plans)"),
    ]
    top_leak_key, top_leak_amt, top_leak_label = max(candidates, key=lambda item: item[1])

    active_goals = [g for g in raw["goals"] if g.is_active]
    primary_goal = active_goals[0] if active_goals else None
    primary_goal_progress = (
        (float(primary_goal.current_amount) / float(primary_goal.target_amount) * 100.0)
        if (primary_goal and float(primary_goal.target_amount) > 0)
        else 0.0
    )

    return {
        "as_of": snap.as_of,
        "week_start": week_start.isoformat(),
        "week_end": today.isoformat(),
        "weekly_total_spent": round(weekly_spent, 2),
        "top_category": top_cat.category.value if top_cat else "none",
        "top_category_amount": top_cat.amount if top_cat else 0.0,
        "safe_to_spend": snap.safe_to_spend,
        "true_safe_to_spend_after_splits": round(compute_true_safe_after_splits(raw["safe_to_spend"], splits), 2),
        "money_saved_by_resisting": round(money_saved_resisting, 2),
        "impulses_dodged_count": impulses_dodged,
        "cash_reconciliation_delta": round(cash_recon_delta, 2),
        "top_silent_leak": {
            "type": top_leak_key,
            "label": top_leak_label,
            "amount": round(top_leak_amt, 2),
        },
        "total_owed_to_you": round(splits["total_owed_to_you"], 2),
        "total_you_owe": round(splits["total_you_owe"], 2),
        "net_split_balance": round(splits["net_split_balance"], 2),
        "primary_goal_title": primary_goal.title if primary_goal else None,
        "primary_goal_progress_percent": round(min(100.0, primary_goal_progress), 2),
    }


def build_dashboard_response(
    db: Session,
    session_id: str,
    as_of: Optional[datetime] = None,
) -> DashboardResponse:
    raw = _compute_raw_metrics(db, session_id, as_of=as_of)
    snapshot = serialize_snapshot(raw)

    commitments_upcoming = [
        FixedCommitmentResponse(
            id=c.id,
            title=c.title,
            amount=round(float(c.amount), 2),
            due_date=c.due_date,
            category=Category(c.category),
            is_paid=c.is_paid,
        )
        for c in raw["commitments"]
        if not c.is_paid
    ]

    category_breakdown = compute_category_breakdown(raw)
    spending_trend = compute_spending_trend(raw)

    goals_summary = [
        DashboardGoalSummary(
            id=g.id,
            title=g.title,
            target_amount=round(float(g.target_amount), 2),
            current_amount=round(float(g.current_amount), 2),
            monthly_pledge=round(float(g.monthly_pledge), 2),
            contributed_this_cycle=round(float(g.contributed_this_cycle), 2),
            progress_percent=round(
                (float(g.current_amount) / float(g.target_amount) * 100.0)
                if float(g.target_amount) > 0
                else 0.0,
                2,
            ),
            target_date=g.target_date,
        )
        for g in raw["goals"]
        if g.is_active
    ]

    shield_summary = compute_shield_summary(db, session_id)
    money_saved_resisting, impulses_dodged = compute_resisted_savings(db, session_id)
    splits_summary = compute_splits_summary(db, session_id)
    true_safe_after_splits = compute_true_safe_after_splits(raw["safe_to_spend"], splits_summary)
    recent_transactions = [serialize_transaction(t) for t in raw["all_txns"][:10]]

    # Grounded deterministic insights using exact snapshot numbers
    insights: List[DashboardInsight] = [
        DashboardInsight(
            type="reality_check",
            severity="info",
            text=(
                f"Although your bank + wallet shows ₹{snapshot.total_available:,.2f}, "
                f"₹{snapshot.reserved_commitments:,.2f} is reserved for upcoming commitments, "
                f"₹{snapshot.emergency_reserve:,.2f} protects your emergency reserve, and "
                f"₹{snapshot.pending_goal_contributions:,.2f} is pledged to active goals — "
                f"leaving ₹{snapshot.safe_to_spend:,.2f} truly Safe-to-Spend "
                f"(₹{snapshot.safe_per_day:,.2f}/day)."
            ),
        )
    ]

    if category_breakdown:
        top = category_breakdown[0]
        label = top.category.value.replace("_", " ").title()
        insights.append(
            DashboardInsight(
                type="category_watch",
                severity="warning" if top.percentage_of_spend >= 35.0 else "info",
                text=(
                    f"{label} accounts for {top.percentage_of_spend:.1f}% "
                    f"(₹{top.amount:,.2f}) of your net spending this cycle."
                ),
            )
        )

    if shield_summary.total_saved_abandoned > 0:
        insights.append(
            DashboardInsight(
                type="shield_savings",
                severity="positive",
                text=(
                    f"You have saved ₹{shield_summary.total_saved_abandoned:,.2f} "
                    f"by abandoning {shield_summary.abandoned_count} impulse purchases "
                    f"in your 48-Hour Impulse Shield."
                ),
            )
        )

    return DashboardResponse(
        snapshot=snapshot,
        commitments_upcoming=commitments_upcoming,
        category_breakdown=category_breakdown,
        spending_trend=spending_trend,
        goals_summary=goals_summary,
        shield_summary=shield_summary,
        money_saved_by_resisting=round(money_saved_resisting, 2),
        impulses_dodged_count=impulses_dodged,
        total_owed_to_you=round(splits_summary["total_owed_to_you"], 2),
        total_you_owe=round(splits_summary["total_you_owe"], 2),
        net_split_balance=round(splits_summary["net_split_balance"], 2),
        true_safe_to_spend_after_splits=round(true_safe_after_splits, 2),
        recent_transactions=recent_transactions,
        insights=insights,
    )


def _find_goal_or_404(goals: List[SavingsGoal], goal_id: Optional[str]) -> Optional[SavingsGoal]:
    if not goal_id:
        return None
    for g in goals:
        if g.id == goal_id:
            return g
    raise APIError(404, "NOT_FOUND", f"Savings goal '{goal_id}' not found.")


def _compute_net_category_totals_unrounded(raw: Dict[str, Any]) -> Dict[str, float]:
    """Unrounded net spending per category for the current cycle."""
    cycle_start: date = raw["cycle_start_date"]
    cycle_end: date = raw["cycle_end_date"]
    all_txns: List[Transaction] = raw["all_txns"]
    txn_by_id: Dict[str, Transaction] = raw["txn_by_id"]

    totals: Dict[str, float] = defaultdict(float)
    for txn in all_txns:
        in_cycle = cycle_start <= txn.date <= cycle_end
        include = in_cycle or (txn.source != TransactionSource.SEED.value)
        if txn.is_duplicate or not include:
            continue
        if txn.type in (TransactionType.EXPENSE.value, TransactionType.BILL_PAYMENT.value):
            totals[txn.category] += float(txn.amount)
        elif txn.type == TransactionType.REFUND.value and txn.refund_of_id:
            orig = txn_by_id.get(txn.refund_of_id)
            if orig is not None:
                totals[orig.category] -= float(txn.amount)
    return {cat: max(0.0, amt) for cat, amt in totals.items()}


def run_what_if_simulation(
    db: Session,
    session_id: str,
    scenario_type: ScenarioType,
    params: Dict[str, Any],
    as_of: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    100% deterministic Python What-If Financial Simulator.
    NEVER mutates database state. Keeps all intermediate arithmetic unrounded
    and rounds to 2 decimals (1 decimal for months) only upon serialization.
    """
    raw = _compute_raw_metrics(db, session_id, as_of=as_of)
    safe_before: float = raw["safe_to_spend"]
    safe_per_day_before: float = raw["safe_per_day"]
    emergency_before: float = raw["emergency_reserve"]
    pending_goals_before: float = raw["pending_goal_contributions"]
    total_avail_before: float = raw["total_available"]
    days_remaining: int = raw["days_remaining_in_cycle"]
    monthly_allowance: float = raw["monthly_allowance"]
    goals: List[SavingsGoal] = raw["goals"]

    baseline_snapshot = {
        "safe_to_spend": round(safe_before, 2),
        "safe_per_day": round(safe_per_day_before, 2),
        "emergency_reserve": round(emergency_before, 2),
        "total_available": round(total_avail_before, 2),
    }

    if scenario_type == ScenarioType.PURCHASE_IMPACT:
        amount = float(params.get("amount") or 0.0)
        if amount <= 0:
            raise APIError(422, "VALIDATION_ERROR", "params.amount must be greater than 0.")
        item_name = str(params.get("item_name") or "Prospective Purchase")
        goal = _find_goal_or_404(goals, params.get("goal_id"))

        new_safe = max(0.0, safe_before - amount)
        new_safe_per_day = new_safe / days_remaining
        shortfall = max(0.0, amount - safe_before)
        goal_pledge_hit = min(shortfall, pending_goals_before)
        emergency_hit = max(0.0, amount - (safe_before + pending_goals_before))
        emergency_remaining = max(0.0, emergency_before - emergency_hit)
        emergency_intact = emergency_hit <= 0.0

        goal_impact = None
        timeline = []
        if goal is not None:
            remaining_goal = max(0.0, float(goal.target_amount) - float(goal.current_amount))
            pledge = float(goal.monthly_pledge)
            months_before = (remaining_goal / pledge) if pledge > 0 else 0.0
            # Buying absorbs shortfall or reduces goal progress by goal_pledge_hit (or full amount if funded from goal)
            effective_hit = goal_pledge_hit if goal_pledge_hit > 0 else min(amount, remaining_goal)
            months_after = ((remaining_goal + effective_hit) / pledge) if pledge > 0 else 0.0
            goal_impact = {
                "goal_id": goal.id,
                "goal_title": goal.title,
                "months_before": round(months_before, 1),
                "months_after": round(months_after, 1),
                "months_delayed": round(max(0.0, months_after - months_before), 1),
            }
            for m in range(1, 7):
                base_bal = min(float(goal.target_amount), float(goal.current_amount) + pledge * m)
                sim_bal = min(
                    float(goal.target_amount),
                    max(0.0, float(goal.current_amount) + pledge * m - effective_hit),
                )
                timeline.append(
                    {
                        "month_index": m,
                        "label": f"Month {m}",
                        "baseline_goal_balance": round(base_bal, 2),
                        "simulated_goal_balance": round(sim_bal, 2),
                    }
                )
        else:
            for m in range(1, 7):
                timeline.append(
                    {
                        "month_index": m,
                        "label": f"Month {m}",
                        "baseline_safe_balance": round(safe_before * m, 2),
                        "simulated_safe_balance": round(max(0.0, safe_before * m - amount), 2),
                    }
                )

        projected = {
            "item_name": item_name,
            "purchase_amount": round(amount, 2),
            "new_safe_to_spend": round(new_safe, 2),
            "new_safe_per_day": round(new_safe_per_day, 2),
            "shortfall_beyond_safe": round(shortfall, 2),
            "goal_pledge_impact": round(goal_pledge_hit, 2),
            "emergency_reserve_intact": emergency_intact,
            "emergency_reserve_remaining": round(emergency_remaining, 2),
            "goal_impact": goal_impact,
        }
        summary_text = (
            f"Buying {item_name} for ₹{amount:,.2f} changes your Safe-to-Spend from "
            f"₹{safe_before:,.2f} to ₹{new_safe:,.2f} (₹{new_safe_per_day:,.2f}/day)"
            + (
                f" and leaves your ₹{emergency_before:,.2f} emergency reserve intact."
                if emergency_intact
                else f" and reduces your emergency reserve to ₹{emergency_remaining:,.2f}."
            )
        )
        return {
            "scenario_type": scenario_type.value,
            "baseline_snapshot": baseline_snapshot,
            "projected": projected,
            "timeline_projection": timeline,
            "summary_text": summary_text,
        }

    if scenario_type == ScenarioType.SPENDING_REDUCTION:
        cat_str = str(params.get("category") or Category.FOOD_DINING.value)
        try:
            category = Category(cat_str)
        except ValueError as exc:
            raise APIError(422, "VALIDATION_ERROR", f"Invalid category '{cat_str}'.") from exc

        horizon_months = int(params.get("horizon_months") or 6)
        if horizon_months < 1 or horizon_months > 60:
            raise APIError(422, "VALIDATION_ERROR", "params.horizon_months must be between 1 and 60.")

        cat_totals = _compute_net_category_totals_unrounded(raw)
        baseline_cat_spend = cat_totals.get(category.value, 0.0)

        reduction_amount_param = params.get("reduction_amount")
        reduction_percent_param = params.get("reduction_percent")

        if reduction_amount_param is not None:
            monthly_savings = max(0.0, float(reduction_amount_param))
            reduction_pct = (monthly_savings / baseline_cat_spend * 100.0) if baseline_cat_spend > 0 else 0.0
        else:
            reduction_pct = float(reduction_percent_param if reduction_percent_param is not None else 20.0)
            if reduction_pct <= 0 or reduction_pct > 100:
                raise APIError(422, "VALIDATION_ERROR", "params.reduction_percent must be in (0, 100].")
            monthly_savings = baseline_cat_spend * (reduction_pct / 100.0)

        cumulative_savings = monthly_savings * horizon_months
        new_safe = safe_before + monthly_savings
        new_safe_per_day = new_safe / days_remaining

        goal = _find_goal_or_404(goals, params.get("redirect_to_goal_id"))
        goal_impact = None
        timeline = []

        if goal is not None:
            remaining_goal = max(0.0, float(goal.target_amount) - float(goal.current_amount))
            pledge = float(goal.monthly_pledge)
            months_before = (remaining_goal / pledge) if pledge > 0 else 0.0
            new_pledge = pledge + monthly_savings
            months_after = (remaining_goal / new_pledge) if new_pledge > 0 else 0.0
            months_saved = max(0.0, months_before - months_after)
            goal_impact = {
                "goal_id": goal.id,
                "goal_title": goal.title,
                "months_before": round(months_before, 1),
                "months_after": round(months_after, 1),
                "months_saved": round(months_saved, 1),
            }
            for m in range(1, horizon_months + 1):
                base_bal = min(float(goal.target_amount), float(goal.current_amount) + pledge * m)
                sim_bal = min(float(goal.target_amount), float(goal.current_amount) + new_pledge * m)
                timeline.append(
                    {
                        "month_index": m,
                        "label": f"Month {m}",
                        "baseline_goal_balance": round(base_bal, 2),
                        "simulated_goal_balance": round(sim_bal, 2),
                    }
                )
        else:
            for m in range(1, horizon_months + 1):
                timeline.append(
                    {
                        "month_index": m,
                        "label": f"Month {m}",
                        "cumulative_savings": round(monthly_savings * m, 2),
                    }
                )

        projected = {
            "category": category.value,
            "baseline_category_spend": round(baseline_cat_spend, 2),
            "reduction_percent": round(reduction_pct, 2),
            "monthly_savings_unlocked": round(monthly_savings, 2),
            "horizon_months": horizon_months,
            "cumulative_savings": round(cumulative_savings, 2),
            "new_safe_to_spend": round(new_safe, 2),
            "new_safe_per_day": round(new_safe_per_day, 2),
            "emergency_reserve_intact": True,
            "emergency_reserve_remaining": round(emergency_before, 2),
            "goal_impact": goal_impact,
        }
        cat_label = category.value.replace("_", " ").title()
        goal_phrase = (
            f" and helps you reach {goal.title} {round(goal_impact['months_saved'], 1)} months faster."
            if goal_impact is not None
            else "."
        )
        summary_text = (
            f"Cutting {cat_label} by {round(reduction_pct, 1)}% saves ₹{monthly_savings:,.2f}/month "
            f"(₹{cumulative_savings:,.2f} over {horizon_months} months){goal_phrase}"
        )
        return {
            "scenario_type": scenario_type.value,
            "baseline_snapshot": baseline_snapshot,
            "projected": projected,
            "timeline_projection": timeline,
            "summary_text": summary_text,
        }

    if scenario_type == ScenarioType.UNEXPECTED_EXPENSE:
        amount = float(params.get("amount") or 0.0)
        if amount <= 0:
            raise APIError(422, "VALIDATION_ERROR", "params.amount must be greater than 0.")
        label = str(params.get("label") or "Unexpected Expense")

        new_safe = max(0.0, safe_before - amount)
        new_safe_per_day = new_safe / days_remaining
        shortfall = max(0.0, amount - safe_before)
        goal_pledge_hit = min(shortfall, pending_goals_before)
        emergency_hit = max(0.0, amount - (safe_before + pending_goals_before))
        emergency_remaining = max(0.0, emergency_before - emergency_hit)
        deficit_beyond_emergency = max(0.0, emergency_hit - emergency_before)
        emergency_intact = emergency_hit <= 0.0

        # Months to rebuild emergency_hit at 10% of monthly allowance per month
        monthly_rebuild = max(100.0, monthly_allowance * 0.10)
        rebuild_months = (emergency_hit / monthly_rebuild) if emergency_hit > 0 else 0.0

        timeline = []
        for m in range(1, 7):
            rebuilt = min(emergency_before, emergency_remaining + monthly_rebuild * m)
            timeline.append(
                {
                    "month_index": m,
                    "label": f"Month {m}",
                    "emergency_reserve_balance": round(rebuilt, 2),
                }
            )

        projected = {
            "label": label,
            "expense_amount": round(amount, 2),
            "new_safe_to_spend": round(new_safe, 2),
            "new_safe_per_day": round(new_safe_per_day, 2),
            "shortfall_beyond_safe": round(shortfall, 2),
            "goal_pledge_impact": round(goal_pledge_hit, 2),
            "emergency_reserve_intact": emergency_intact,
            "emergency_reserve_remaining": round(emergency_remaining, 2),
            "deficit_beyond_emergency": round(deficit_beyond_emergency, 2),
            "estimated_months_to_rebuild_emergency": round(rebuild_months, 1),
        }
        summary_text = (
            f"An unexpected ₹{amount:,.2f} expense ({label}) leaves ₹{new_safe:,.2f} Safe-to-Spend "
            f"(₹{new_safe_per_day:,.2f}/day) and ₹{emergency_remaining:,.2f} in your emergency reserve."
        )
        return {
            "scenario_type": scenario_type.value,
            "baseline_snapshot": baseline_snapshot,
            "projected": projected,
            "timeline_projection": timeline,
            "summary_text": summary_text,
        }

    if scenario_type == ScenarioType.GOAL_PLAN:
        goal = _find_goal_or_404(goals, params.get("goal_id"))
        target_amount = float(
            params.get("target_amount")
            if params.get("target_amount") is not None
            else (goal.target_amount if goal is not None else 0.0)
        )
        current_amount = float(
            params.get("current_amount")
            if params.get("current_amount") is not None
            else (goal.current_amount if goal is not None else 0.0)
        )
        if target_amount <= 0:
            raise APIError(422, "VALIDATION_ERROR", "params.target_amount must be greater than 0.")

        target_months = int(params.get("target_months") or 12)
        if target_months < 1 or target_months > 120:
            raise APIError(422, "VALIDATION_ERROR", "params.target_months must be between 1 and 120.")

        remaining = max(0.0, target_amount - current_amount)
        required_monthly = remaining / target_months
        required_weekly = required_monthly / 4.3333333333
        pct_allowance = (required_monthly / monthly_allowance * 100.0) if monthly_allowance > 0 else 0.0
        current_pledge = float(goal.monthly_pledge) if goal is not None else 0.0
        extra_monthly_needed = max(0.0, required_monthly - current_pledge)
        is_feasible = extra_monthly_needed <= safe_before

        timeline = []
        steps = min(target_months, 12)
        for m in range(1, steps + 1):
            base_bal = min(target_amount, current_amount + current_pledge * m)
            sim_bal = min(target_amount, current_amount + required_monthly * m)
            timeline.append(
                {
                    "month_index": m,
                    "label": f"Month {m}",
                    "baseline_goal_balance": round(base_bal, 2),
                    "simulated_goal_balance": round(sim_bal, 2),
                }
            )

        projected = {
            "goal_id": goal.id if goal is not None else None,
            "goal_title": goal.title if goal is not None else str(params.get("title") or "Savings Goal"),
            "target_amount": round(target_amount, 2),
            "current_amount": round(current_amount, 2),
            "remaining_amount": round(remaining, 2),
            "target_months": target_months,
            "required_monthly_savings": round(required_monthly, 2),
            "required_weekly_savings": round(required_weekly, 2),
            "extra_monthly_needed": round(extra_monthly_needed, 2),
            "pct_of_monthly_allowance": round(pct_allowance, 2),
            "is_feasible_within_current_safe": is_feasible,
            "emergency_reserve_intact": True,
            "emergency_reserve_remaining": round(emergency_before, 2),
        }
        summary_text = (
            f"To reach ₹{target_amount:,.2f} in {target_months} months (₹{remaining:,.2f} remaining), "
            f"save ₹{required_monthly:,.2f}/month (₹{required_weekly:,.2f}/week, "
            f"{round(pct_allowance, 1)}% of your monthly allowance)."
        )
        return {
            "scenario_type": scenario_type.value,
            "baseline_snapshot": baseline_snapshot,
            "projected": projected,
            "timeline_projection": timeline,
            "summary_text": summary_text,
        }

    raise APIError(422, "VALIDATION_ERROR", f"Unsupported scenario_type '{scenario_type}'.")
