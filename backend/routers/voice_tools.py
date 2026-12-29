from __future__ import annotations

import hmac
import os
import threading
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, Header, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import DEMO_USER_ID, get_db
from backend.deps import APIError, get_current_user_id
from backend.models import ImpulseShieldItem, SavingsGoal, SplitEntry, Transaction, User, UserProfile
from backend.schemas.common import AccountType, Category, TransactionSource, TransactionType, VerificationStatus
from backend.seed import ensure_session_seeded
from backend.services.finance_engine import (
    compute_financial_snapshot,
    compute_purchase_affordability,
    compute_regret_summary,
    compute_splits_summary,
    format_iso_utc,
    record_transaction,
)

router = APIRouter(prefix="/voice-tools", tags=["Voice Agent Tools"])

PROTECTED_IMPORT_SOURCES = frozenset(
    {"statement", "receipt", "receipt_ocr", "upi_screenshot", "document_ai"}
)
VOICE_DUPLICATE_WINDOW_SECONDS = 15

ACTIVE_CALLER_TTL = timedelta(minutes=15)
_ACTIVE_CALLER_LOCK = threading.Lock()
_ACTIVE_CALLER: dict[str, Optional[object]] = {"user_id": None, "expires_at": None}


def set_active_caller(user_id: Optional[str]) -> str:
    cleaned = (user_id or "").strip()
    with _ACTIVE_CALLER_LOCK:
        if not cleaned or cleaned == DEMO_USER_ID:
            _ACTIVE_CALLER["user_id"] = None
            _ACTIVE_CALLER["expires_at"] = None
            return DEMO_USER_ID
        _ACTIVE_CALLER["user_id"] = cleaned
        _ACTIVE_CALLER["expires_at"] = datetime.now(timezone.utc) + ACTIVE_CALLER_TTL
        return cleaned


def clear_active_caller() -> None:
    with _ACTIVE_CALLER_LOCK:
        _ACTIVE_CALLER["user_id"] = None
        _ACTIVE_CALLER["expires_at"] = None


def get_active_caller_user_id() -> Optional[str]:
    now = datetime.now(timezone.utc)
    with _ACTIVE_CALLER_LOCK:
        uid = _ACTIVE_CALLER.get("user_id")
        exp = _ACTIVE_CALLER.get("expires_at")
        if isinstance(uid, str) and isinstance(exp, datetime) and exp > now:
            return uid
        _ACTIVE_CALLER["user_id"] = None
        _ACTIVE_CALLER["expires_at"] = None
        return None


def _verify_voice_tools_key(
    x_voice_agent_key: Optional[str] = Header(default=None, alias="X-Voice-Agent-Key"),
) -> None:
    expected = (os.getenv("VOICE_AGENT_TOOLS_KEY") or get_settings().voice_agent_tools_key or "").strip()
    if not expected:
        # Open in local dev when VOICE_AGENT_TOOLS_KEY is not configured
        return
    provided = (x_voice_agent_key or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise APIError(401, "UNAUTHORIZED", "Invalid or missing X-Voice-Agent-Key header.")


def _resolve_user_id(db: Session, requested_user_id: Optional[str]) -> str:
    cleaned = (requested_user_id or "").strip()
    if not cleaned or cleaned.lower() == "auto" or cleaned == DEMO_USER_ID:
        active_uid = get_active_caller_user_id()
        if active_uid and db.query(User.id).filter(User.id == active_uid).first() is not None:
            uid = active_uid
        else:
            uid = DEMO_USER_ID
    else:
        uid = cleaned
    ensure_session_seeded(db, uid)
    return uid


def _normalize_category(raw: Optional[str]) -> Category:
    val = (raw or "").strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {
        "food": "food_dining",
        "dining": "food_dining",
        "snacks": "food_dining",
        "chai": "food_dining",
        "grocery": "groceries",
        "auto": "transport",
        "cab": "transport",
        "travel": "transport",
        "rent": "rent_utilities",
        "bills": "rent_utilities",
        "utilities": "rent_utilities",
        "gadgets": "electronics",
        "tech": "electronics",
        "movies": "entertainment",
        "subs": "subscriptions",
        "subscription": "subscriptions",
        "medical": "health",
        "books": "education",
    }
    mapped = aliases.get(val, val)
    try:
        return Category(mapped)
    except ValueError:
        return Category.OTHER


def _normalize_account(payment_mode: Optional[str]) -> AccountType:
    mode = (payment_mode or "").strip().lower()
    if mode in {"cash", "pocket", "wallet", "notes"}:
        return AccountType.CASH
    return AccountType.BANK


def _fmt_rupees(amount: float) -> str:
    return f"₹{round(amount):,}"


class VoiceContextResponse(BaseModel):
    user_id: str
    user_name: str
    safe_to_spend: float
    bank_balance: float
    cash_balance: float
    monthly_spent: float
    top_goal_name: Optional[str] = None
    top_goal_remaining: float = 0.0
    pending_udhaar_owed_to_me: float = 0.0
    pending_udhaar_i_owe: float = 0.0
    active_shield_count: int = 0
    regret_total: float = 0.0
    regret_count: int = 0
    briefing_summary: str


class VoiceEvaluateRequest(BaseModel):
    user_id: Optional[str] = None
    item_name: str = Field(..., min_length=1, max_length=200)
    amount: float = Field(..., gt=0)
    category: Optional[str] = None


class VoiceEvaluateResponse(BaseModel):
    verdict: Literal["BUY", "WAIT", "AVOID"]
    safe_to_spend_after: float
    goal_delay_days: int
    spoken_advice: str


class VoiceShieldRequest(BaseModel):
    user_id: Optional[str] = None
    item_name: str = Field(..., min_length=1, max_length=200)
    amount: float = Field(..., gt=0)
    category: Optional[str] = None
    note: Optional[str] = None


class VoiceShieldResponse(BaseModel):
    shield_id: str
    status: Literal["locked"] = "locked"
    unlock_at: str
    spoken_confirmation: str


class VoiceExpenseRequest(BaseModel):
    user_id: Optional[str] = None
    amount: float = Field(..., gt=0)
    merchant: str = Field(..., min_length=1, max_length=160)
    category: Optional[str] = None
    payment_mode: Optional[str] = "upi"
    note: Optional[str] = None


class VoiceExpenseResponse(BaseModel):
    transaction_id: str
    new_safe_to_spend: float
    spoken_confirmation: str
    duplicate_prevented: bool = False


class VoiceDeleteExpenseRequest(BaseModel):
    user_id: Optional[str] = None
    expense_id: Optional[str] = None
    merchant: Optional[str] = Field(default=None, max_length=160)
    description: Optional[str] = Field(default=None, max_length=200)
    amount: Optional[float] = Field(default=None, gt=0)


class DeletedTransactionSummary(BaseModel):
    id: str
    merchant: str
    amount: float
    account: str
    category: str
    source: str


class VoiceDeleteExpenseResponse(BaseModel):
    deleted: bool
    deleted_transaction: Optional[DeletedTransactionSummary] = None
    new_safe_to_spend: float
    spoken_confirmation: str


class VoiceSplitRequest(BaseModel):
    user_id: Optional[str] = None
    friend_name: str = Field(..., min_length=1, max_length=120)
    amount: float = Field(..., gt=0)
    direction: Optional[str] = "owed_to_me"
    note: Optional[str] = None


class VoiceSplitResponse(BaseModel):
    split_id: str
    spoken_confirmation: str


class ActiveCallerResponse(BaseModel):
    status: Literal["ok"] = "ok"
    user_id: str


@router.post("/active-caller", response_model=ActiveCallerResponse)
def register_active_caller(
    current_user_id: str = Depends(get_current_user_id),
) -> ActiveCallerResponse:
    """
    Register the currently authenticated user as the active Call Kharcha caller for 15 minutes.
    Calling this without a JWT (Demo Mode / logout) clears the active caller back to `kharcha_demo_user`.
    """
    resolved = set_active_caller(current_user_id)
    return ActiveCallerResponse(status="ok", user_id=resolved)


@router.delete("/active-caller", response_model=ActiveCallerResponse)
def clear_active_caller_endpoint() -> ActiveCallerResponse:
    clear_active_caller()
    return ActiveCallerResponse(status="ok", user_id=DEMO_USER_ID)


@router.get("/context", response_model=VoiceContextResponse)
def voice_get_context(
    user_id: Optional[str] = Query(default=None),
    _auth: None = Depends(_verify_voice_tools_key),
    db: Session = Depends(get_db),
) -> VoiceContextResponse:
    uid = _resolve_user_id(db, user_id)
    profile = db.query(UserProfile).filter(UserProfile.session_id == uid).first()
    snap = compute_financial_snapshot(db, uid)
    splits = compute_splits_summary(db, uid)

    active_goals = (
        db.query(SavingsGoal)
        .filter(SavingsGoal.session_id == uid, SavingsGoal.is_active.is_(True))
        .order_by(SavingsGoal.created_at.asc())
        .all()
    )
    top_goal = active_goals[0] if active_goals else None
    top_goal_name = top_goal.title if top_goal else None
    top_goal_remaining = (
        round(max(0.0, float(top_goal.target_amount) - float(top_goal.current_amount)), 2)
        if top_goal
        else 0.0
    )

    active_shield_count = (
        db.query(ImpulseShieldItem)
        .filter(
            ImpulseShieldItem.session_id == uid,
            ImpulseShieldItem.status.in_(["cooling_off", "still_considering"]),
        )
        .count()
    )

    regrets = compute_regret_summary(db, uid)
    user_name = profile.name if profile else "Friend"
    first_name = user_name.split()[0] if user_name else "Friend"
    goal_bit = (
        f" and {_fmt_rupees(top_goal_remaining)} left for your {top_goal_name} goal"
        if top_goal_name
        else ""
    )
    regret_bit = (
        f" You have also flagged {_fmt_rupees(regrets['regret_total'])} across {regrets['regret_count']} regretted purchases."
        if regrets["regret_total"] > 0
        else ""
    )
    briefing_summary = (
        f"Hi {first_name}, your safe to spend right now is {_fmt_rupees(snap.safe_to_spend)} "
        f"with {_fmt_rupees(snap.bank_balance)} in bank and {_fmt_rupees(snap.cash_balance)} in cash{goal_bit}.{regret_bit}"
    )

    return VoiceContextResponse(
        user_id=uid,
        user_name=user_name,
        safe_to_spend=snap.safe_to_spend,
        bank_balance=snap.bank_balance,
        cash_balance=snap.cash_balance,
        monthly_spent=snap.total_spent_this_cycle,
        top_goal_name=top_goal_name,
        top_goal_remaining=top_goal_remaining,
        pending_udhaar_owed_to_me=splits["total_owed_to_you"],
        pending_udhaar_i_owe=splits["total_you_owe"],
        active_shield_count=active_shield_count,
        regret_total=regrets["regret_total"],
        regret_count=regrets["regret_count"],
        briefing_summary=briefing_summary,
    )


@router.post("/evaluate", response_model=VoiceEvaluateResponse)
def voice_evaluate_purchase(
    payload: VoiceEvaluateRequest,
    _auth: None = Depends(_verify_voice_tools_key),
    db: Session = Depends(get_db),
) -> VoiceEvaluateResponse:
    uid = _resolve_user_id(db, payload.user_id)
    math = compute_purchase_affordability(db, uid, amount=float(payload.amount))

    touches_reserve = bool(math["touches_emergency_reserve"])
    shortfall = float(math["shortfall_beyond_safe"])
    safe_before = float(math["safe_to_spend_before"])
    safe_after = float(math["safe_to_spend_after"])
    pct_of_safe = float(math["pct_of_safe_to_spend"])
    delays_goal_by = float(math["delays_goal_pledge_by"])

    if touches_reserve or (shortfall > 0 and payload.amount > max(1.0, safe_before * 1.25)):
        verdict: Literal["BUY", "WAIT", "AVOID"] = "AVOID"
    elif shortfall > 0 or pct_of_safe > 50.0:
        verdict = "WAIT"
    else:
        verdict = "BUY"

    primary_goal = (
        db.query(SavingsGoal)
        .filter(SavingsGoal.session_id == uid, SavingsGoal.is_active.is_(True))
        .order_by(SavingsGoal.created_at.asc())
        .first()
    )
    goal_delay_days = 0
    if primary_goal and float(primary_goal.monthly_pledge) > 0 and delays_goal_by > 0:
        goal_delay_days = int(round((delays_goal_by / float(primary_goal.monthly_pledge)) * 30.0))

    regrets = compute_regret_summary(db, uid)
    req_cat = _normalize_category(payload.category).value
    matching_regret = next(
        (r for r in regrets["recent_regrets"] if r["category"] == req_cat),
        regrets["recent_regrets"][0] if regrets["recent_regrets"] else None,
    )
    regret_reminder = ""
    if verdict in ("WAIT", "AVOID") and regrets["regret_total"] > 0:
        item_clause = f" including {matching_regret['merchant']}" if matching_regret else ""
        regret_reminder = (
            f" You already regretted {_fmt_rupees(regrets['regret_total'])} of impulse buys this month{item_clause}."
        )

    if verdict == "BUY":
        spoken_advice = (
            f"You can comfortably afford {payload.item_name} for {_fmt_rupees(payload.amount)}. "
            f"Your safe to spend will still be {_fmt_rupees(safe_after)}."
        )
    elif verdict == "WAIT":
        delay_note = (
            f" and could delay your {primary_goal.title} goal by about {goal_delay_days} days"
            if primary_goal and goal_delay_days > 0
            else ""
        )
        spoken_advice = (
            f"I recommend waiting on {payload.item_name} for {_fmt_rupees(payload.amount)}. "
            f"It leaves your safe to spend at {_fmt_rupees(safe_after)}{delay_note}.{regret_reminder} "
            f"Want me to lock it in your 48 hour Impulse Shield?"
        )
    else:
        spoken_advice = (
            f"Better avoid buying {payload.item_name} for {_fmt_rupees(payload.amount)} right now. "
            f"It goes {_fmt_rupees(shortfall)} beyond your safe to spend and puts your reserve at risk.{regret_reminder} "
            f"Let's park it in your 48 hour Impulse Shield instead."
        )

    return VoiceEvaluateResponse(
        verdict=verdict,
        safe_to_spend_after=safe_after,
        goal_delay_days=goal_delay_days,
        spoken_advice=spoken_advice,
    )


@router.post("/shield", response_model=VoiceShieldResponse, status_code=status.HTTP_201_CREATED)
def voice_add_to_shield(
    payload: VoiceShieldRequest,
    _auth: None = Depends(_verify_voice_tools_key),
    db: Session = Depends(get_db),
) -> VoiceShieldResponse:
    uid = _resolve_user_id(db, payload.user_id)
    now = datetime.now(timezone.utc)
    unlock_dt = now + timedelta(hours=48)
    shield_id = f"shd_{uuid.uuid4().hex[:10]}"

    item = ImpulseShieldItem(
        id=shield_id,
        session_id=uid,
        user_id=uid,
        assessment_id=None,
        item_name=payload.item_name.strip(),
        amount=float(payload.amount),
        category=_normalize_category(payload.category).value,
        status="cooling_off",
        initial_recommendation="WAIT",
        created_at=now,
        cooling_off_until=unlock_dt,
        notes=payload.note.strip() if payload.note else "Added during Call Kharcha voice check",
    )
    db.add(item)
    db.commit()

    unlock_iso = format_iso_utc(unlock_dt)
    return VoiceShieldResponse(
        shield_id=shield_id,
        status="locked",
        unlock_at=unlock_iso,
        spoken_confirmation=(
            f"Done! I locked {item.item_name} for {_fmt_rupees(item.amount)} in your 48 hour Impulse Shield. "
            f"Check back in two days to see if you still want it."
        ),
    )


@router.post("/expense", response_model=VoiceExpenseResponse, status_code=status.HTTP_201_CREATED)
def voice_log_expense(
    payload: VoiceExpenseRequest,
    _auth: None = Depends(_verify_voice_tools_key),
    db: Session = Depends(get_db),
) -> VoiceExpenseResponse:
    uid = _resolve_user_id(db, payload.user_id)
    account = _normalize_account(payload.payment_mode)
    category = _normalize_category(payload.category)
    now = datetime.now(timezone.utc)
    today = now.date()
    cleaned_merchant = payload.merchant.strip()
    amt = float(payload.amount)

    # 15-second duplicate guard to prevent accidental double-logging on voice retries
    recent_cutoff = now - timedelta(seconds=VOICE_DUPLICATE_WINDOW_SECONDS)
    recent_candidates = (
        db.query(Transaction)
        .filter(
            Transaction.session_id == uid,
            Transaction.type == TransactionType.EXPENSE.value,
        )
        .order_by(Transaction.created_at.desc())
        .limit(5)
        .all()
    )
    for existing in recent_candidates:
        ex_created = existing.created_at
        if ex_created is not None:
            if ex_created.tzinfo is None:
                ex_created = ex_created.replace(tzinfo=timezone.utc)
            if (
                ex_created >= recent_cutoff
                and abs(float(existing.amount) - amt) < 0.01
                and existing.merchant.strip().lower() == cleaned_merchant.lower()
            ):
                snap = compute_financial_snapshot(db, uid)
                return VoiceExpenseResponse(
                    transaction_id=existing.id,
                    new_safe_to_spend=snap.safe_to_spend,
                    duplicate_prevented=True,
                    spoken_confirmation=(
                        f"I already logged {_fmt_rupees(existing.amount)} at {existing.merchant} a moment ago, "
                        f"so I skipped the duplicate. Your safe to spend is still {_fmt_rupees(snap.safe_to_spend)}."
                    ),
                )

    txn = record_transaction(
        db,
        session_id=uid,
        txn_date=today,
        account=account,
        txn_type=TransactionType.EXPENSE,
        category=category,
        amount=amt,
        merchant=cleaned_merchant,
        raw_description=payload.note.strip() if payload.note else f"Logged via Call Kharcha ({account.value})",
        verification_status=VerificationStatus.VERIFIED,
        confidence=1.0,
        source=TransactionSource.CASH_CHECKIN,
        date_confirmed=True,
    )
    db.commit()

    snap = compute_financial_snapshot(db, uid)
    mode_label = "cash" if account == AccountType.CASH else "bank UPI"
    return VoiceExpenseResponse(
        transaction_id=txn.id,
        new_safe_to_spend=snap.safe_to_spend,
        duplicate_prevented=False,
        spoken_confirmation=(
            f"Logged {_fmt_rupees(txn.amount)} at {txn.merchant} from {mode_label}. "
            f"Your updated safe to spend is {_fmt_rupees(snap.safe_to_spend)}."
        ),
    )


@router.post("/delete-expense", response_model=VoiceDeleteExpenseResponse)
def voice_delete_expense(
    payload: VoiceDeleteExpenseRequest,
    _auth: None = Depends(_verify_voice_tools_key),
    db: Session = Depends(get_db),
) -> VoiceDeleteExpenseResponse:
    """
    Voice-safe deletion of a single manually-logged or voice-logged expense for the active user.
    Strictly refuses deletion of transactions imported from uploaded bank statements or UPI screenshots.
    """
    uid = _resolve_user_id(db, payload.user_id)

    candidates = (
        db.query(Transaction)
        .filter(Transaction.session_id == uid)
        .order_by(Transaction.created_at.desc(), Transaction.date.desc())
        .all()
    )

    match: Optional[Transaction] = None
    if payload.expense_id and payload.expense_id.strip():
        target_id = payload.expense_id.strip()
        match = next((t for t in candidates if t.id == target_id), None)
    else:
        needle = (payload.merchant or payload.description or "").strip().lower()
        target_amt = float(payload.amount) if payload.amount is not None else None
        for txn in candidates:
            if txn.type not in (TransactionType.EXPENSE.value, TransactionType.BILL_PAYMENT.value):
                continue
            if target_amt is not None and abs(float(txn.amount) - target_amt) >= 0.01:
                continue
            if needle:
                haystack = f"{txn.merchant or ''} {txn.raw_description or ''}".lower()
                if needle not in haystack:
                    continue
            match = txn
            break

    if match is None:
        raise APIError(
            404,
            "NOT_FOUND",
            "I couldn't find a matching expense in your ledger to delete.",
        )

    src = (match.source or "manual").strip().lower()
    if src in PROTECTED_IMPORT_SOURCES:
        raise APIError(
            403,
            "PROTECTED_SOURCE",
            "That transaction came from an uploaded bank statement or UPI screenshot, so I can't delete it. "
            "I can only remove expenses logged manually or by voice.",
        )

    summary = DeletedTransactionSummary(
        id=match.id,
        merchant=match.merchant,
        amount=round(float(match.amount), 2),
        account=match.account,
        category=match.category,
        source=src,
    )
    db.delete(match)
    db.commit()

    snap = compute_financial_snapshot(db, uid)
    return VoiceDeleteExpenseResponse(
        deleted=True,
        deleted_transaction=summary,
        new_safe_to_spend=snap.safe_to_spend,
        spoken_confirmation=(
            f"Removed {_fmt_rupees(summary.amount)} at {summary.merchant} from your ledger. "
            f"Your updated safe to spend is {_fmt_rupees(snap.safe_to_spend)}."
        ),
    )


@router.post("/split", response_model=VoiceSplitResponse, status_code=status.HTTP_201_CREATED)
def voice_log_split(
    payload: VoiceSplitRequest,
    _auth: None = Depends(_verify_voice_tools_key),
    db: Session = Depends(get_db),
) -> VoiceSplitResponse:
    uid = _resolve_user_id(db, payload.user_id)
    raw_dir = (payload.direction or "owed_to_me").strip().lower()
    if raw_dir in {"i_owe", "you_owe", "owe"}:
        db_direction = "you_owe"
        phrase = f"you owe {payload.friend_name.strip()} {_fmt_rupees(payload.amount)}"
    else:
        db_direction = "owed_to_you"
        phrase = f"{payload.friend_name.strip()} owes you {_fmt_rupees(payload.amount)}"

    split_id = f"spl_{uuid.uuid4().hex[:10]}"
    entry = SplitEntry(
        id=split_id,
        session_id=uid,
        user_id=uid,
        person_name=payload.friend_name.strip(),
        amount=float(payload.amount),
        direction=db_direction,
        description=payload.note.strip() if payload.note else "Logged via Call Kharcha",
        settled=False,
    )
    db.add(entry)
    db.commit()

    return VoiceSplitResponse(
        split_id=split_id,
        spoken_confirmation=f"Got it, I noted in your splits ledger that {phrase}.",
    )


class VoiceQueryExpensesRequest(BaseModel):
    user_id: Optional[str] = None
    merchant: Optional[str] = None
    category: Optional[str] = None
    days: Optional[int] = None
    only_regrets: Optional[bool] = False
    limit: Optional[int] = 15


class VoiceCategoryAggregate(BaseModel):
    category: str
    total: float
    count: int


class VoiceMerchantAggregate(BaseModel):
    merchant: str
    total: float
    count: int


class VoiceExpenseItem(BaseModel):
    id: str
    date: str
    merchant: str
    amount: float
    category: str
    source: str
    is_regret: bool
    regret_note: Optional[str] = None


class VoiceQueryExpensesResponse(BaseModel):
    transaction_count: int
    total_spent: float
    category_breakdown: List[VoiceCategoryAggregate]
    top_merchants: List[VoiceMerchantAggregate]
    transactions: List[VoiceExpenseItem]
    spoken_summary: str
    categories_text: str
    top_merchants_text: str
    transactions_text: str


@router.post("/expenses", response_model=VoiceQueryExpensesResponse)
def voice_query_expenses(
    payload: VoiceQueryExpensesRequest,
    _auth: None = Depends(_verify_voice_tools_key),
    db: Session = Depends(get_db),
) -> VoiceQueryExpensesResponse:
    uid = _resolve_user_id(db, payload.user_id)
    txns = (
        db.query(Transaction)
        .filter(
            Transaction.session_id == uid,
            Transaction.is_duplicate.is_(False),
            Transaction.type.in_(
                [TransactionType.EXPENSE.value, TransactionType.BILL_PAYMENT.value]
            ),
        )
        .order_by(Transaction.date.desc(), Transaction.created_at.desc())
        .all()
    )

    filtered = list(txns)

    if payload.days is not None and payload.days > 0:
        cutoff = datetime.now(timezone.utc).date() - timedelta(days=payload.days)
        filtered = [t for t in filtered if t.date >= cutoff]

    if payload.only_regrets:
        filtered = [t for t in filtered if bool(t.is_regretted)]

    merchant_filter = (payload.merchant or "").strip()
    if merchant_filter:
        needle = merchant_filter.lower()
        filtered = [
            t
            for t in filtered
            if needle in f"{t.merchant or ''} {t.raw_description or ''}".lower()
        ]

    category_filter = (payload.category or "").strip()
    if category_filter:
        raw_cat = category_filter.lower()
        norm_cat = _normalize_category(raw_cat).value
        if norm_cat != Category.OTHER.value or raw_cat == Category.OTHER.value:
            allowed_cats = {raw_cat, norm_cat}
        else:
            allowed_cats = {raw_cat}
        filtered = [
            t
            for t in filtered
            if (t.category or "").strip().lower() in allowed_cats
        ]

    transaction_count = len(filtered)
    total_spent = round(sum(float(t.amount) for t in filtered), 2)

    cat_map: dict[str, list[float]] = defaultdict(lambda: [0.0, 0])
    merch_map: dict[str, list[float]] = defaultdict(lambda: [0.0, 0])
    for t in filtered:
        c = t.category or Category.OTHER.value
        cat_map[c][0] += float(t.amount)
        cat_map[c][1] += 1

        m = (t.merchant or "Unknown").strip() or "Unknown"
        merch_map[m][0] += float(t.amount)
        merch_map[m][1] += 1

    category_breakdown = [
        VoiceCategoryAggregate(
            category=cat,
            total=round(vals[0], 2),
            count=int(vals[1]),
        )
        for cat, vals in sorted(cat_map.items(), key=lambda kv: (-kv[1][0], kv[0]))
    ]

    top_merchants = [
        VoiceMerchantAggregate(
            merchant=merch,
            total=round(vals[0], 2),
            count=int(vals[1]),
        )
        for merch, vals in sorted(merch_map.items(), key=lambda kv: (-kv[1][0], kv[0]))[:5]
    ]

    effective_limit = max(1, min(25, payload.limit if payload.limit is not None else 15))
    items = [
        VoiceExpenseItem(
            id=t.id,
            date=t.date.isoformat(),
            merchant=t.merchant,
            amount=round(float(t.amount), 2),
            category=t.category,
            source=t.source or TransactionSource.MANUAL.value,
            is_regret=bool(t.is_regretted),
            regret_note=t.regret_note,
        )
        for t in filtered[:effective_limit]
    ]

    parts: list[str] = []
    if payload.only_regrets:
        parts.append("regretted")
    if merchant_filter:
        parts.append(merchant_filter)
    elif category_filter:
        parts.append(category_filter.replace("_", " "))
    descriptor = f"{' '.join(parts)} " if parts else ""
    days_suffix = f" in the last {payload.days} days" if (payload.days is not None and payload.days > 0) else ""

    if transaction_count == 0:
        spoken_summary = f"You have no {descriptor}expenses logged{days_suffix}."
    else:
        noun = "expense" if transaction_count == 1 else "expenses"
        latest = filtered[0]
        latest_date = latest.date.strftime("%b %d")
        spoken_summary = (
            f"You have {transaction_count} {descriptor}{noun}{days_suffix} totaling "
            f"{_fmt_rupees(total_spent)}. Your most recent was "
            f"{_fmt_rupees(float(latest.amount))} at {latest.merchant} on {latest_date}."
        )

    categories_text = (
        ", ".join(
            f"{c.category}: {_fmt_rupees(c.total)} ({c.count})"
            for c in category_breakdown
        )
        if category_breakdown
        else "None"
    )
    top_merchants_text = (
        ", ".join(
            f"{m.merchant}: {_fmt_rupees(m.total)} ({m.count})"
            for m in top_merchants
        )
        if top_merchants
        else "None"
    )
    if items:
        txn_parts: list[str] = []
        for item in items:
            tags = [item.category, item.source]
            if item.is_regret:
                tags.append(f"REGRET: {item.regret_note}" if item.regret_note else "REGRET")
            txn_parts.append(
                f"{item.date} {item.merchant} {_fmt_rupees(item.amount)} [{', '.join(tags)}]"
            )
        transactions_text = "; ".join(txn_parts)
    else:
        transactions_text = "No matching transactions."

    return VoiceQueryExpensesResponse(
        transaction_count=transaction_count,
        total_spent=total_spent,
        category_breakdown=category_breakdown,
        top_merchants=top_merchants,
        transactions=items,
        spoken_summary=spoken_summary,
        categories_text=categories_text,
        top_merchants_text=top_merchants_text,
        transactions_text=transactions_text,
    )
