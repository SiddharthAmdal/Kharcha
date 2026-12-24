from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db
from backend.main import app
from backend.models import FixedCommitment, ImpulseShieldItem, Transaction
from backend.schemas.common import (
    AccountType,
    Category,
    ShieldStatus,
    TransactionSource,
    TransactionType,
    VerificationStatus,
)
from backend.seed import reset_and_seed_session
from backend.services.finance_engine import (
    apply_cash_reconciliation,
    build_dashboard_response,
    compute_financial_snapshot,
    compute_purchase_affordability,
    compute_shield_summary,
    find_duplicate_transaction,
    record_transaction,
)

FIXED_NOW = datetime(2026, 12, 25, 14, 30, 0, tzinfo=timezone.utc)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    import backend.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    db = TestingSessionLocal()
    try:
        reset_and_seed_session(db, "default_demo", reference_now=FIXED_NOW)
        yield db
    finally:
        db.close()


@pytest.fixture()
def client(db_session: Session) -> TestClient:
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_seeded_safe_to_spend_baseline(db_session: Session):
    snap = compute_financial_snapshot(db_session, "default_demo", as_of=FIXED_NOW)

    assert snap.monthly_allowance == 10000.0
    assert snap.bank_balance == 6600.0
    assert snap.cash_balance == 850.0
    assert snap.total_available == 7450.0
    assert snap.reserved_commitments == 3700.0
    assert snap.emergency_reserve == 1000.0
    assert snap.pending_goal_contributions == 500.0
    assert snap.safe_to_spend == 2250.0
    assert snap.deficit_below_floor == 0.0
    assert snap.days_remaining_in_cycle == 7
    assert snap.safe_per_day == round(2250.0 / 7, 2)
    assert snap.safe_per_week == 2250.0
    assert snap.total_income_this_cycle == 10000.0
    assert snap.total_spent_this_cycle == 2750.0
    assert snap.unreviewed_inbox_count == 1


def test_unrounded_intermediate_arithmetic(db_session: Session):
    before = compute_financial_snapshot(db_session, "default_demo", as_of=FIXED_NOW)
    for idx in range(3):
        record_transaction(
            db_session,
            "default_demo",
            txn_date=date(2026, 12, 25),
            account=AccountType.CASH.value,
            txn_type=TransactionType.EXPENSE.value,
            category=Category.OTHER.value,
            amount=10.004,
            merchant=f"Micro Test {idx}",
        )

    after = compute_financial_snapshot(db_session, "default_demo", as_of=FIXED_NOW)
    # 3 * 10.004 = 30.012 -> rounded at serialization to 30.01 (NOT 3 * 10.00 = 30.00)
    assert after.cash_balance == round(before.cash_balance - 30.012, 2)
    assert after.cash_balance == 819.99


def test_atm_withdrawal_and_cash_deposit_excluded_from_spend_and_income(db_session: Session):
    before = compute_financial_snapshot(db_session, "default_demo", as_of=FIXED_NOW)

    # ATM withdrawal: ₹500 bank -> cash
    record_transaction(
        db_session,
        "default_demo",
        txn_date=date(2026, 12, 25),
        account=AccountType.BANK.value,
        txn_type=TransactionType.ATM_WITHDRAWAL.value,
        category=Category.TRANSFER.value,
        amount=500.0,
        merchant="HDFC ATM",
    )
    after_atm = compute_financial_snapshot(db_session, "default_demo", as_of=FIXED_NOW)
    assert after_atm.bank_balance == before.bank_balance - 500.0
    assert after_atm.cash_balance == before.cash_balance + 500.0
    assert after_atm.total_available == before.total_available
    assert after_atm.total_spent_this_cycle == before.total_spent_this_cycle
    assert after_atm.total_income_this_cycle == before.total_income_this_cycle

    # Cash deposit: ₹200 cash -> bank
    record_transaction(
        db_session,
        "default_demo",
        txn_date=date(2026, 12, 25),
        account=AccountType.CASH.value,
        txn_type=TransactionType.CASH_DEPOSIT.value,
        category=Category.TRANSFER.value,
        amount=200.0,
        merchant="CDM Cash Deposit",
    )
    after_dep = compute_financial_snapshot(db_session, "default_demo", as_of=FIXED_NOW)
    assert after_dep.bank_balance == after_atm.bank_balance + 200.0
    assert after_dep.cash_balance == after_atm.cash_balance - 200.0
    assert after_dep.total_available == before.total_available
    assert after_dep.total_spent_this_cycle == before.total_spent_this_cycle
    assert after_dep.total_income_this_cycle == before.total_income_this_cycle


def test_duplicate_detection_and_exclusion_from_totals(db_session: Session):
    before = compute_financial_snapshot(db_session, "default_demo", as_of=FIXED_NOW)

    # Existing seeded Swiggy transaction is 2026-12-22, ₹245.0, bank
    dup_match = find_duplicate_transaction(
        db_session,
        session_id="default_demo",
        txn_date=date(2026, 12, 23),  # +1 day within ±1 day window
        amount=245.0,
        account=AccountType.BANK.value,
        merchant="Swiggy",
        raw_description="UPI/SWIGGY/[MASKED_ID]/ORDER",
    )
    assert dup_match is not None
    assert dup_match.id == "txn_seed_swiggy_01"

    new_txn = record_transaction(
        db_session,
        "default_demo",
        txn_date=date(2026, 12, 23),
        account=AccountType.BANK.value,
        txn_type=TransactionType.EXPENSE.value,
        category=Category.FOOD_DINING.value,
        amount=245.0,
        merchant="Swiggy",
        raw_description="UPI/SWIGGY/[MASKED_ID]/ORDER",
        source=TransactionSource.STATEMENT.value,
        check_duplicate=True,
    )
    assert new_txn.is_duplicate is True
    assert new_txn.duplicate_of_id == "txn_seed_swiggy_01"
    assert new_txn.verification_status == VerificationStatus.NEEDS_REVIEW.value

    after = compute_financial_snapshot(db_session, "default_demo", as_of=FIXED_NOW)
    assert after.bank_balance == before.bank_balance
    assert after.total_spent_this_cycle == before.total_spent_this_cycle
    assert after.unreviewed_inbox_count == before.unreviewed_inbox_count + 1


def test_refund_linking_and_category_netting(db_session: Session):
    dash_before = build_dashboard_response(db_session, "default_demo", as_of=FIXED_NOW)
    food_before = next(c for c in dash_before.category_breakdown if c.category == Category.FOOD_DINING)
    # Seeded food_dining: Swiggy 245 + Zomato 320 - Zomato Refund 120 + Third Wave 212 + Canteen 110 + Chai 90 = 857.0
    assert food_before.amount == 857.0

    # Add another refund linked to Swiggy (₹45.0)
    record_transaction(
        db_session,
        "default_demo",
        txn_date=date(2026, 12, 24),
        account=AccountType.BANK.value,
        txn_type=TransactionType.REFUND.value,
        category=Category.REFUND.value,
        amount=45.0,
        merchant="Swiggy Partial Refund",
        refund_of_id="txn_seed_swiggy_01",
    )

    dash_after = build_dashboard_response(db_session, "default_demo", as_of=FIXED_NOW)
    food_after = next(c for c in dash_after.category_breakdown if c.category == Category.FOOD_DINING)
    assert food_after.amount == 812.0
    assert dash_after.snapshot.total_income_this_cycle == 10000.0  # Refund must NOT inflate income
    assert dash_after.snapshot.total_spent_this_cycle == 2705.0
    assert dash_after.snapshot.bank_balance == 6645.0


def test_bill_payment_flips_commitment_is_paid_without_double_counting(db_session: Session):
    before = compute_financial_snapshot(db_session, "default_demo", as_of=FIXED_NOW)

    record_transaction(
        db_session,
        "default_demo",
        txn_date=date(2026, 12, 25),
        account=AccountType.BANK.value,
        txn_type=TransactionType.BILL_PAYMENT.value,
        category=Category.RENT_UTILITIES.value,
        amount=2200.0,
        merchant="PG Hostel Rent Share",
        commitment_id="cmt_01",
    )

    cmt = db_session.query(FixedCommitment).filter(FixedCommitment.id == "cmt_01").first()
    assert cmt is not None and cmt.is_paid is True

    after = compute_financial_snapshot(db_session, "default_demo", as_of=FIXED_NOW)
    assert after.bank_balance == before.bank_balance - 2200.0
    assert after.reserved_commitments == before.reserved_commitments - 2200.0
    # Safe-to-spend stays identical because ₹2,200 was already reserved
    assert after.safe_to_spend == before.safe_to_spend


def test_cash_reconciliation_explicit_delta_no_silent_reset(db_session: Session):
    # Spend ₹200 cash -> expected cash becomes 850 - 200 = 650
    record_transaction(
        db_session,
        "default_demo",
        txn_date=date(2026, 12, 25),
        account=AccountType.CASH.value,
        txn_type=TransactionType.EXPENSE.value,
        category=Category.TRANSPORT.value,
        amount=200.0,
        merchant="Auto & Snacks",
    )

    # User counts ₹600 in wallet -> explicit -₹50 cash_reconciliation expense
    recon_txn, delta = apply_cash_reconciliation(
        db_session, "default_demo", actual_cash_on_hand=600.0, as_of=FIXED_NOW
    )
    assert recon_txn is not None
    assert delta == -50.0
    assert recon_txn.category == Category.CASH_RECONCILIATION.value
    assert recon_txn.type == TransactionType.EXPENSE.value
    assert recon_txn.verification_status == VerificationStatus.USER_ESTIMATED.value

    snap = compute_financial_snapshot(db_session, "default_demo", as_of=FIXED_NOW)
    assert snap.cash_balance == 600.0
    assert snap.safe_to_spend == 2000.0  # Ready for the ₹2,500 headphones demo!


def test_purchase_affordability_emergency_reserve_threshold(db_session: Session):
    # Bring cash from 850 -> 600 so safe_to_spend = 2000.0, pending_goal_contributions = 500.0
    record_transaction(
        db_session,
        "default_demo",
        txn_date=date(2026, 12, 25),
        account=AccountType.CASH.value,
        txn_type=TransactionType.EXPENSE.value,
        category=Category.FOOD_DINING.value,
        amount=250.0,
        merchant="Cash Check-In Spend",
    )

    # Exactly ₹2,500 == safe_to_spend (2000) + pending_goal_contributions (500):
    # Shortfall absorbed by pending goal pledge; does NOT touch emergency reserve.
    math_2500 = compute_purchase_affordability(db_session, "default_demo", amount=2500.0, as_of=FIXED_NOW)
    assert math_2500["safe_to_spend_before"] == 2000.0
    assert math_2500["safe_to_spend_after"] == 0.0
    assert math_2500["exceeds_safe_to_spend"] is True
    assert math_2500["shortfall_beyond_safe"] == 500.0
    assert math_2500["delays_goal_pledge_by"] == 500.0
    assert math_2500["touches_emergency_reserve"] is False

    # ₹2,501 > safe_to_spend (2000) + pending_goal_contributions (500):
    # Now touches emergency reserve!
    math_2501 = compute_purchase_affordability(db_session, "default_demo", amount=2501.0, as_of=FIXED_NOW)
    assert math_2501["touches_emergency_reserve"] is True
    assert math_2501["delays_goal_pledge_by"] == 500.0


def test_shield_savings_counts_abandoned_only(db_session: Session):
    # Add cooling_off and purchased items — neither may increment total_saved_abandoned
    db_session.add_all(
        [
            ImpulseShieldItem(
                id="shld_cool_1",
                session_id="default_demo",
                item_name="Sony Headphones",
                amount=2500.0,
                category=Category.ELECTRONICS.value,
                status=ShieldStatus.COOLING_OFF.value,
                created_at=FIXED_NOW,
                cooling_off_until=FIXED_NOW + timedelta(hours=48),
            ),
            ImpulseShieldItem(
                id="shld_bought_1",
                session_id="default_demo",
                item_name="Running Shoes",
                amount=1999.0,
                category=Category.SHOPPING.value,
                status=ShieldStatus.PURCHASED.value,
                created_at=FIXED_NOW - timedelta(days=3),
                cooling_off_until=FIXED_NOW - timedelta(days=1),
                resolved_at=FIXED_NOW,
            ),
        ]
    )
    db_session.commit()

    summary = compute_shield_summary(db_session, "default_demo")
    assert summary.active_cooling_count == 1
    assert summary.active_cooling_value == 2500.0
    assert summary.abandoned_count == 2
    assert summary.total_saved_abandoned == 3299.0


def test_day1_api_endpoints_and_error_contract(client: TestClient):
    # 1. Health
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    # 2. Dashboard
    dash = client.get("/api/v1/dashboard")
    assert dash.status_code == 200
    body = dash.json()
    assert body["snapshot"]["safe_to_spend"] == 2250.0
    assert body["shield_summary"]["total_saved_abandoned"] == 3299.0

    # 3. Profile GET & PATCH
    prof = client.get("/api/v1/profile")
    assert prof.status_code == 200
    assert prof.json()["name"] == "Aarav Sharma"

    patched = client.patch("/api/v1/profile", json={"emergency_reserve": 1200.0})
    assert patched.status_code == 200
    assert patched.json()["emergency_reserve"] == 1200.0

    # 4. Transactions CRUD
    created = client.post(
        "/api/v1/transactions",
        json={
            "date": "2026-12-25",
            "account": "bank",
            "type": "expense",
            "category": "food_dining",
            "amount": 180.0,
            "merchant": "CTR Benne Dosa",
        },
    )
    assert created.status_code == 201
    txn_id = created.json()["transaction"]["id"]

    updated = client.patch(
        f"/api/v1/transactions/{txn_id}",
        json={"verification_status": "verified", "amount": 200.0},
    )
    assert updated.status_code == 200
    assert updated.json()["transaction"]["amount"] == 200.0

    deleted = client.delete(f"/api/v1/transactions/{txn_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted_id"] == txn_id

    # 5. Demo reset restores baseline
    reset = client.post("/api/v1/demo/reset")
    assert reset.status_code == 200
    assert reset.json()["snapshot"]["emergency_reserve"] == 1000.0

    # 6. Standard error shape on 404 and 422
    not_found = client.delete("/api/v1/transactions/txn_does_not_exist")
    assert not_found.status_code == 404
    assert not_found.json()["error"] == "NOT_FOUND"
    assert "message" in not_found.json()

    invalid = client.post(
        "/api/v1/transactions",
        json={
            "date": "2026-12-25",
            "account": "bank",
            "type": "expense",
            "category": "food_dining",
            "amount": -50.0,
            "merchant": "Negative Test",
        },
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"] == "VALIDATION_ERROR"

    # 7. Session isolation via X-Demo-Session
    sess_res = client.get("/api/v1/dashboard", headers={"X-Demo-Session": "judge_tab_42"})
    assert sess_res.status_code == 200
    assert sess_res.json()["snapshot"]["safe_to_spend"] == 2250.0
