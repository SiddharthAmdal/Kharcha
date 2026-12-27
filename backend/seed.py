from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from backend.models import (
    FixedCommitment,
    ImpulseShieldItem,
    PurchaseAssessment,
    PurchaseOverride,
    SavingsGoal,
    SplitEntry,
    Transaction,
    UserProfile,
)
from backend.schemas.common import (
    AccountType,
    Category,
    ShieldStatus,
    TransactionSource,
    TransactionType,
    VerificationStatus,
)

DEMO_PERSONA_DISPLAY = "Aarav Sharma (College Student — Bengaluru)"


def _clamp_day(year: int, month: int, day: int) -> date:
    max_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day, max_day))


def _sid(session_id: str, suffix: str) -> str:
    """Create session-scoped primary keys so multiple concurrent demo sessions never collide."""
    if session_id == "default_demo":
        return suffix
    return f"{session_id}_{suffix}"


def reset_and_seed_session(
    db: Session,
    session_id: str,
    reference_now: Optional[datetime] = None,
) -> UserProfile:
    """
    Wipes and seeds a single session_id with the Aarav Sharma (Bengaluru college student)
    demo persona matching API_CONTRACT.md baselines:
      - Monthly allowance: ₹10,000
      - Bank balance: ₹6,600.0 | Cash balance: ₹850.0 -> Total available: ₹7,450.0
      - Unpaid commitments: ₹3,700.0 (PG rent ₹2,200 + Mess ₹1,500)
      - Emergency reserve: ₹1,000.0
      - Pending goal contributions: ₹500.0 (Coding Laptop Upgrade: ₹1,500 pledge - ₹1,000 contributed)
      - Safe-to-Spend: ₹2,250.0
      - 19 transactions (18 active including ATM withdrawal & linked Zomato refund + 1 flagged Swiggy duplicate)
      - 3 Impulse Shield items (2 abandoned = ₹3,299.0 saved, 1 still_considering = ₹0 saved)
    """
    now = reference_now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    today = now.date()
    y, m = today.year, today.month

    # Wipe only this session's records
    db.query(SplitEntry).filter(SplitEntry.session_id == session_id).delete()
    db.query(PurchaseOverride).filter(PurchaseOverride.session_id == session_id).delete()
    db.query(ImpulseShieldItem).filter(ImpulseShieldItem.session_id == session_id).delete()
    db.query(PurchaseAssessment).filter(PurchaseAssessment.session_id == session_id).delete()
    db.query(Transaction).filter(Transaction.session_id == session_id).delete()
    db.query(SavingsGoal).filter(SavingsGoal.session_id == session_id).delete()
    db.query(FixedCommitment).filter(FixedCommitment.session_id == session_id).delete()
    db.query(UserProfile).filter(UserProfile.session_id == session_id).delete()
    db.flush()

    # Opening bank balance includes ₹358.00 offsetting the 2 prior-month recurring subscription rows
    # (Spotify ₹59 + Jio ₹299) so current-cycle bank_balance (₹6,600) and total_spent_this_cycle (₹2,750) remain exact.
    profile = UserProfile(
        session_id=session_id,
        name="Aarav Sharma",
        persona_tag="college_student",
        monthly_allowance=10000.0,
        emergency_reserve=1000.0,
        cycle_start_day=1,
        opening_bank_balance=358.0,
        opening_cash_balance=200.0,
        created_at=now - timedelta(days=35),
        updated_at=now,
    )
    db.add(profile)
    db.flush()

    commitments = [
        FixedCommitment(
            id=_sid(session_id, "cmt_01"),
            session_id=session_id,
            title="PG Hostel Rent Share",
            amount=2200.0,
            due_date=_clamp_day(y, m, 28),
            category=Category.RENT_UTILITIES.value,
            is_paid=False,
        ),
        FixedCommitment(
            id=_sid(session_id, "cmt_02"),
            session_id=session_id,
            title="College Mess Monthly Dues",
            amount=1500.0,
            due_date=_clamp_day(y, m, 29),
            category=Category.RENT_UTILITIES.value,
            is_paid=False,
        ),
    ]
    db.add_all(commitments)

    laptop_goal = SavingsGoal(
        id=_sid(session_id, "goal_laptop_01"),
        session_id=session_id,
        title="Coding Laptop Upgrade",
        target_amount=45000.0,
        current_amount=12500.0,
        monthly_pledge=1500.0,
        contributed_this_cycle=1000.0,
        target_date=date(y + 1, 8, 31),
        is_active=True,
        created_at=now - timedelta(days=20),
    )
    db.add(laptop_goal)

    swiggy_id = _sid(session_id, "txn_seed_swiggy_01")
    zomato_id = _sid(session_id, "txn_seed_zomato_01")

    def _d(day_of_month: int) -> date:
        # Keep seeded transaction dates on or before today within the active month
        capped = min(day_of_month, today.day)
        return _clamp_day(y, m, max(1, capped))

    prev_y, prev_m = (y - 1, 12) if m == 1 else (y, m - 1)
    late_night_1 = datetime.combine(_d(22), datetime.min.time(), tzinfo=timezone.utc).replace(hour=23, minute=42)
    late_night_2 = datetime.combine(_d(15), datetime.min.time(), tzinfo=timezone.utc).replace(hour=0, minute=28)

    txns = [
        # Prior-month recurring subscription rows (enables recurring leak detection without altering current-cycle totals)
        Transaction(
            id=_sid(session_id, "txn_seed_prev_spotify"),
            session_id=session_id,
            date=_clamp_day(prev_y, prev_m, 4),
            account=AccountType.BANK.value,
            type=TransactionType.EXPENSE.value,
            category=Category.SUBSCRIPTIONS.value,
            amount=59.0,
            merchant="Spotify Student",
            raw_description="UPI/SPOTIFY INDIA/[MASKED_ID]/AUTOPAY",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.99,
            source=TransactionSource.SEED.value,
            created_at=now - timedelta(days=34),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_prev_jio"),
            session_id=session_id,
            date=_clamp_day(prev_y, prev_m, 5),
            account=AccountType.BANK.value,
            type=TransactionType.EXPENSE.value,
            category=Category.RENT_UTILITIES.value,
            amount=299.0,
            merchant="Jio Prepaid Recharge",
            raw_description="UPI/JIO/[MASKED_ID]/PREPAID",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.99,
            source=TransactionSource.SEED.value,
            created_at=now - timedelta(days=33),
        ),
        # 1. Monthly Allowance (+10,000 bank)
        Transaction(
            id=_sid(session_id, "txn_seed_01"),
            session_id=session_id,
            date=_d(1),
            account=AccountType.BANK.value,
            type=TransactionType.INCOME.value,
            category=Category.INCOME_ALLOWANCE.value,
            amount=10000.0,
            merchant="Monthly Family Allowance",
            raw_description="IMPS/ALLOWANCE/PARENTS/[MASKED_ID]",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=1.0,
            source=TransactionSource.SEED.value,
            created_at=now - timedelta(days=20),
        ),
        # 2. ATM Withdrawal (1,500 bank -> cash; excluded from spend/income)
        Transaction(
            id=_sid(session_id, "txn_seed_02"),
            session_id=session_id,
            date=_d(3),
            account=AccountType.BANK.value,
            type=TransactionType.ATM_WITHDRAWAL.value,
            category=Category.TRANSFER.value,
            amount=1500.0,
            merchant="SBI ATM Campus Gate",
            raw_description="ATM-CASH-WDL/BLR/[MASKED_CARD]",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.99,
            source=TransactionSource.SEED.value,
            created_at=now - timedelta(days=18),
        ),
        # 3–12. Bank expenses + linked Zomato refund (net bank spend = 1,900.0 -> bank_balance = 6,600.0)
        Transaction(
            id=swiggy_id,
            session_id=session_id,
            date=_d(22),
            account=AccountType.BANK.value,
            type=TransactionType.EXPENSE.value,
            category=Category.FOOD_DINING.value,
            amount=245.0,
            merchant="Swiggy",
            raw_description="UPI/SWIGGY/[MASKED_ID]/ORDER",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.96,
            source=TransactionSource.SEED.value,
            is_regretted=True,
            regret_note="Late night craving, wasn't worth it",
            created_at=late_night_1,
        ),
        Transaction(
            id=zomato_id,
            session_id=session_id,
            date=_d(15),
            account=AccountType.BANK.value,
            type=TransactionType.EXPENSE.value,
            category=Category.FOOD_DINING.value,
            amount=320.0,
            merchant="Zomato",
            raw_description="UPI/ZOMATO/[MASKED_ID]/DINNER",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.96,
            source=TransactionSource.SEED.value,
            is_regretted=True,
            regret_note="Ordered out when mess food was already paid",
            created_at=late_night_2,
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_05"),
            session_id=session_id,
            date=_d(16),
            account=AccountType.BANK.value,
            type=TransactionType.REFUND.value,
            category=Category.REFUND.value,
            amount=120.0,
            merchant="Zomato Refund",
            raw_description="UPI/REFUND/ZOMATO/[MASKED_ID]",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.97,
            source=TransactionSource.SEED.value,
            refund_of_id=zomato_id,
            created_at=now - timedelta(days=9),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_06"),
            session_id=session_id,
            date=_d(8),
            account=AccountType.BANK.value,
            type=TransactionType.EXPENSE.value,
            category=Category.GROCERIES.value,
            amount=285.0,
            merchant="Blinkit",
            raw_description="UPI/BLINKIT/[MASKED_ID]/GROCERY",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.95,
            source=TransactionSource.SEED.value,
            created_at=now - timedelta(days=15),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_07"),
            session_id=session_id,
            date=_d(11),
            account=AccountType.BANK.value,
            type=TransactionType.EXPENSE.value,
            category=Category.TRANSPORT.value,
            amount=160.0,
            merchant="Uber Auto",
            raw_description="UPI/UBER INDIA/[MASKED_ID]/RIDE",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.94,
            source=TransactionSource.SEED.value,
            created_at=now - timedelta(days=13),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_08"),
            session_id=session_id,
            date=_d(6),
            account=AccountType.BANK.value,
            type=TransactionType.EXPENSE.value,
            category=Category.TRANSPORT.value,
            amount=200.0,
            merchant="Namma Metro",
            raw_description="UPI/BMRCL METRO/[MASKED_ID]/TOPUP",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.98,
            source=TransactionSource.SEED.value,
            created_at=now - timedelta(days=16),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_09"),
            session_id=session_id,
            date=_d(5),
            account=AccountType.BANK.value,
            type=TransactionType.EXPENSE.value,
            category=Category.RENT_UTILITIES.value,
            amount=299.0,
            merchant="Jio Prepaid Recharge",
            raw_description="UPI/JIO/[MASKED_ID]/PREPAID",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.99,
            source=TransactionSource.SEED.value,
            created_at=now - timedelta(days=17),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_10"),
            session_id=session_id,
            date=_d(4),
            account=AccountType.BANK.value,
            type=TransactionType.EXPENSE.value,
            category=Category.SUBSCRIPTIONS.value,
            amount=59.0,
            merchant="Spotify Student",
            raw_description="UPI/SPOTIFY INDIA/[MASKED_ID]/AUTOPAY",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.99,
            source=TransactionSource.SEED.value,
            created_at=now - timedelta(days=18),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_11"),
            session_id=session_id,
            date=_d(12),
            account=AccountType.BANK.value,
            type=TransactionType.EXPENSE.value,
            category=Category.ACADEMICS.value,
            amount=240.0,
            merchant="Sapna Book House",
            raw_description="UPI/SAPNA BOOKS/[MASKED_ID]/TEXTBOOK",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.95,
            source=TransactionSource.SEED.value,
            created_at=now - timedelta(days=12),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_12"),
            session_id=session_id,
            date=_d(20),
            account=AccountType.BANK.value,
            type=TransactionType.EXPENSE.value,
            category=Category.FOOD_DINING.value,
            amount=212.0,
            merchant="Third Wave Coffee",
            raw_description="UPI/THIRD WAVE/[MASKED_ID]/CAFE",
            verification_status=VerificationStatus.VERIFIED.value,
            confidence=0.95,
            source=TransactionSource.SEED.value,
            is_regretted=True,
            regret_note="Impulse fancy coffee before class",
            created_at=now - timedelta(days=5),
        ),
        # 13–19. Cash expenses (total = 850.0 -> cash_balance = 200 + 1500 - 850 = 850.0)
        Transaction(
            id=_sid(session_id, "txn_seed_13"),
            session_id=session_id,
            date=_d(7),
            account=AccountType.CASH.value,
            type=TransactionType.EXPENSE.value,
            category=Category.FOOD_DINING.value,
            amount=110.0,
            merchant="College Canteen",
            raw_description="Lunch thali with batchmates",
            verification_status=VerificationStatus.USER_ESTIMATED.value,
            confidence=0.92,
            source=TransactionSource.CASH_CHECKIN.value,
            created_at=now - timedelta(days=15),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_14"),
            session_id=session_id,
            date=_d(10),
            account=AccountType.CASH.value,
            type=TransactionType.EXPENSE.value,
            category=Category.TRANSPORT.value,
            amount=140.0,
            merchant="Auto to Koramangala",
            raw_description="Cash auto ride",
            verification_status=VerificationStatus.USER_ESTIMATED.value,
            confidence=0.92,
            source=TransactionSource.CASH_CHECKIN.value,
            created_at=now - timedelta(days=13),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_15"),
            session_id=session_id,
            date=_d(14),
            account=AccountType.CASH.value,
            type=TransactionType.EXPENSE.value,
            category=Category.FOOD_DINING.value,
            amount=90.0,
            merchant="Chai & Samosa Tapri",
            raw_description="Evening tapri snacks",
            verification_status=VerificationStatus.USER_ESTIMATED.value,
            confidence=0.91,
            source=TransactionSource.CASH_CHECKIN.value,
            created_at=now - timedelta(days=10),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_16"),
            session_id=session_id,
            date=_d(17),
            account=AccountType.CASH.value,
            type=TransactionType.EXPENSE.value,
            category=Category.ACADEMICS.value,
            amount=150.0,
            merchant="Campus Xerox & Printouts",
            raw_description="Lab manual binding and printouts",
            verification_status=VerificationStatus.USER_ESTIMATED.value,
            confidence=0.93,
            source=TransactionSource.CASH_CHECKIN.value,
            created_at=now - timedelta(days=8),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_17"),
            session_id=session_id,
            date=_d(19),
            account=AccountType.CASH.value,
            type=TransactionType.EXPENSE.value,
            category=Category.GROCERIES.value,
            amount=180.0,
            merchant="Local Kirana & Fruits",
            raw_description="Bananas, milk, curd",
            verification_status=VerificationStatus.USER_ESTIMATED.value,
            confidence=0.90,
            source=TransactionSource.CASH_CHECKIN.value,
            created_at=now - timedelta(days=6),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_18"),
            session_id=session_id,
            date=_d(21),
            account=AccountType.CASH.value,
            type=TransactionType.EXPENSE.value,
            category=Category.TRANSPORT.value,
            amount=80.0,
            merchant="BMTC Bus Tickets",
            raw_description="Campus commute tickets",
            verification_status=VerificationStatus.USER_ESTIMATED.value,
            confidence=0.92,
            source=TransactionSource.CASH_CHECKIN.value,
            created_at=now - timedelta(days=4),
        ),
        Transaction(
            id=_sid(session_id, "txn_seed_19"),
            session_id=session_id,
            date=_d(23),
            account=AccountType.CASH.value,
            type=TransactionType.EXPENSE.value,
            category=Category.HEALTH.value,
            amount=100.0,
            merchant="Apollo Pharmacy",
            raw_description="Cold medicine & ORS",
            verification_status=VerificationStatus.USER_ESTIMATED.value,
            confidence=0.94,
            source=TransactionSource.CASH_CHECKIN.value,
            created_at=now - timedelta(days=2),
        ),
        # 20. Flagged Duplicate Test Case (excluded from all balances/totals, needs_review = 1)
        Transaction(
            id=_sid(session_id, "txn_dup_09"),
            session_id=session_id,
            date=_d(22),
            account=AccountType.BANK.value,
            type=TransactionType.EXPENSE.value,
            category=Category.FOOD_DINING.value,
            amount=245.0,
            merchant="Swiggy",
            raw_description="UPI/SWIGGY/[MASKED_ID]/ORDER",
            verification_status=VerificationStatus.NEEDS_REVIEW.value,
            confidence=0.89,
            source=TransactionSource.STATEMENT.value,
            is_duplicate=True,
            duplicate_of_id=swiggy_id,
            created_at=now - timedelta(days=2),
        ),
    ]
    db.add_all(txns)

    # Seed Impulse Shield items: 2 abandoned (₹3,299 saved), 1 still_considering (₹0 saved)
    shield_items = [
        ImpulseShieldItem(
            id=_sid(session_id, "shld_seed_01"),
            session_id=session_id,
            item_name="Mechanical RGB Keyboard",
            amount=2499.0,
            category=Category.ELECTRONICS.value,
            status=ShieldStatus.ABANDONED.value,
            initial_recommendation="AVOID",
            created_at=now - timedelta(days=12),
            cooling_off_until=now - timedelta(days=10),
            resolved_at=now - timedelta(days=10),
            notes="Skipped after 48h cooldown; laptop keyboard works fine.",
        ),
        ImpulseShieldItem(
            id=_sid(session_id, "shld_seed_02"),
            session_id=session_id,
            item_name="Graphic Hoodie Flash Sale",
            amount=800.0,
            category=Category.SHOPPING.value,
            status=ShieldStatus.ABANDONED.value,
            initial_recommendation="WAIT",
            created_at=now - timedelta(days=7),
            cooling_off_until=now - timedelta(days=5),
            resolved_at=now - timedelta(days=5),
            notes="Did not need another hoodie.",
        ),
        ImpulseShieldItem(
            id=_sid(session_id, "shld_seed_03"),
            session_id=session_id,
            item_name="LED Study Desk Lamp",
            amount=699.0,
            category=Category.ACADEMICS.value,
            status=ShieldStatus.STILL_CONSIDERING.value,
            initial_recommendation="WAIT",
            created_at=now - timedelta(days=4),
            cooling_off_until=now - timedelta(days=2),
            resolved_at=None,
            notes="Waiting to see if roommate shares one.",
        ),
    ]
    db.add_all(shield_items)

    # Seed 2 realistic college Udhaar / Split-the-Bill entries
    splits = [
        SplitEntry(
            id=_sid(session_id, "split_seed_01"),
            session_id=session_id,
            person_name="Rohan",
            amount=450.0,
            direction="owed_to_you",
            description="Meghana Biryani group dinner split",
            settled=False,
            created_at=now - timedelta(days=3),
        ),
        SplitEntry(
            id=_sid(session_id, "split_seed_02"),
            session_id=session_id,
            person_name="Priya",
            amount=300.0,
            direction="you_owe",
            description="Shared cab to Majestic railway station",
            settled=False,
            created_at=now - timedelta(days=2),
        ),
    ]
    db.add_all(splits)

    db.commit()
    db.refresh(profile)
    return profile


def ensure_session_seeded(db: Session, session_id: str) -> UserProfile:
    profile = db.query(UserProfile).filter(UserProfile.session_id == session_id).first()
    if profile is not None:
        return profile
    # Never auto-seed Aarav's demo ledger onto a registered user account
    from backend.models.user import User

    registered = db.query(User).filter(User.id == session_id).first()
    if registered is not None:
        profile = UserProfile(
            session_id=registered.id,
            user_id=registered.id,
            name=registered.name,
            persona_tag="registered_user",
            monthly_allowance=0.0,
            emergency_reserve=0.0,
            cycle_start_day=1,
            opening_bank_balance=0.0,
            opening_cash_balance=0.0,
            preferred_language="en-IN",
        )
        db.add(profile)
        db.commit()
        db.refresh(profile)
        return profile
    return reset_and_seed_session(db, session_id)
