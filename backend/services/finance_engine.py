from __future__ import annotations

import calendar
import re
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from backend.models import (
    FixedCommitment,
    ImpulseShieldItem,
    SavingsGoal,
    Transaction,
    UserProfile,
)
from backend.schemas.common import (
    AccountType,
    Category,
    FinancialSnapshot,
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
            if in_cycle and txn.category != Category.CASH_RECONCILIATION.value:
                total_income_this_cycle += amt
            continue

        # Financial Integrity Rule #4: Refunds credit account & net spend rather than inflating income
        if t_type == TransactionType.REFUND.value:
            if txn.account == AccountType.BANK.value:
                bank_balance += amt
            else:
                cash_balance += amt
            if in_cycle:
                total_spent_this_cycle -= amt
            continue

        # expense or bill_payment
        if t_type in (TransactionType.EXPENSE.value, TransactionType.BILL_PAYMENT.value):
            if txn.account == AccountType.BANK.value:
                bank_balance -= amt
            else:
                cash_balance -= amt
            if in_cycle:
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
        if txn.is_duplicate or not (cycle_start <= txn.date <= cycle_end):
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
        if txn.is_duplicate or not (cycle_start <= txn.date <= cycle_end):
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
        recent_transactions=recent_transactions,
        insights=insights,
    )
