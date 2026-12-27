from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, DEMO_USER_ID, get_db, run_idempotent_sqlite_migrations
from backend.main import app
from backend.models import SplitEntry, Transaction, UserProfile
from backend.seed import reset_and_seed_session
from backend.services.finance_engine import compute_financial_personality
from backend.services.sarvam_service import sarvam_service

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
        reset_and_seed_session(db, DEMO_USER_ID, reference_now=FIXED_NOW)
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


def _register_user(client: TestClient, email: str, name: str, **extra) -> dict:
    payload = {
        "email": email,
        "password": "password123",
        "name": name,
        "monthly_budget": 10000,
        "bank_balance": 4000,
        "cash_balance": 1000,
        "emergency_reserve": 1000,
        **extra,
    }
    res = client.post("/api/v1/auth/register", json=payload)
    assert res.status_code == 201, res.text
    return res.json()


def test_regret_toggle_isolation_summary_and_weaponized_warnings(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: None)
    monkeypatch.delenv("VOICE_AGENT_TOOLS_KEY", raising=False)

    # 1. Seeded Aarav demo ledger already has 3 realistic regretted transactions (₹777 total)
    demo_reg = client.get("/api/v1/insights/regrets")
    assert demo_reg.status_code == 200
    assert demo_reg.json()["regret_count"] == 3
    assert demo_reg.json()["regret_total"] == 777.0
    assert demo_reg.json()["top_regret_category"] == "food_dining"

    # 2. Cross-user isolation on regret toggling
    user_a = _register_user(client, "regret_a@example.com", "Riya A")
    user_b = _register_user(client, "regret_b@example.com", "Rohan B")
    hdr_a = {"Authorization": f"Bearer {user_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {user_b['access_token']}"}

    created = client.post(
        "/api/v1/transactions",
        headers=hdr_a,
        json={
            "date": "2026-12-24",
            "account": "bank",
            "type": "expense",
            "category": "shopping",
            "amount": 1200.0,
            "merchant": "Sneaker Drop",
        },
    )
    assert created.status_code == 201
    txn_id = created.json()["transaction"]["id"]

    # User B cannot toggle User A's transaction
    assert client.patch(
        f"/api/v1/transactions/{txn_id}/regret",
        headers=hdr_b,
        json={"is_regretted": True, "regret_note": "hijack"},
    ).status_code == 404

    # User A marks transaction as regretted
    toggled = client.patch(
        f"/api/v1/transactions/{txn_id}/regret",
        headers=hdr_a,
        json={"is_regretted": True, "regret_note": "Wore once, total impulse buy"},
    )
    assert toggled.status_code == 200
    assert toggled.json()["transaction"]["is_regretted"] is True
    assert toggled.json()["transaction"]["regret_note"] == "Wore once, total impulse buy"
    assert toggled.json()["regret_summary"]["regret_total"] == 1200.0
    assert toggled.json()["regret_summary"]["regret_count"] == 1

    # User B's regret summary stays 0
    assert client.get("/api/v1/insights/regrets", headers=hdr_b).json()["regret_count"] == 0

    # 3. POST /api/v1/purchase/evaluate injects regret reminder on WAIT/AVOID verdict
    eval_web = client.post(
        "/api/v1/purchase/evaluate",
        headers=hdr_a,
        json={"item_name": "Designer Jacket", "amount": 3200.0, "category": "shopping"},
    )
    assert eval_web.status_code == 200
    reasoning = eval_web.json()["explanation"]["reasoning"]
    assert "regret" in reasoning.lower()
    assert "1,200" in reasoning

    # 4. GET /api/v1/voice-tools/context & POST /api/v1/voice-tools/evaluate inject regrets
    uid_a = user_a["user"]["id"]
    v_ctx = client.get(f"/api/v1/voice-tools/context?user_id={uid_a}")
    assert v_ctx.status_code == 200
    assert v_ctx.json()["regret_total"] == 1200.0
    assert v_ctx.json()["regret_count"] == 1
    assert "regretted" in v_ctx.json()["briefing_summary"].lower()

    v_eval = client.post(
        "/api/v1/voice-tools/evaluate",
        json={"user_id": uid_a, "item_name": "Designer Jacket", "amount": 3200.0, "category": "shopping"},
    )
    assert v_eval.status_code == 200
    assert v_eval.json()["verdict"] in ("WAIT", "AVOID")
    assert "1,200" in v_eval.json()["spoken_advice"]
    assert "Sneaker Drop" in v_eval.json()["spoken_advice"]

    # 5. Unmarking regret clears note & summary
    unmarked = client.patch(
        f"/api/v1/transactions/{txn_id}/regret",
        headers=hdr_a,
        json={"is_regretted": False},
    )
    assert unmarked.status_code == 200
    assert unmarked.json()["transaction"]["is_regretted"] is False
    assert unmarked.json()["transaction"]["regret_note"] is None
    assert unmarked.json()["regret_summary"]["regret_count"] == 0


def test_financial_personality_deterministic_archetypes_and_fallback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: None)

    res = client.get("/api/v1/insights/personality")
    assert res.status_code == 200
    data = res.json()
    assert data["archetype_name"] == "Midnight Swiggy Bandit"
    assert len(data["traits"]) == 3
    assert 0 <= data["risk_score"] <= 100
    assert data["roast_one_liner"]
    assert data["fallback_used"] is True

    # Direct deterministic classification check: Silent Strategist vs The Group Banker
    profile = UserProfile(
        session_id="p_test",
        user_id="p_test",
        name="Calm Saver",
        monthly_allowance=10000.0,
        emergency_reserve=2000.0,
    )
    calm_txns = [
        Transaction(
            id="t1",
            session_id="p_test",
            user_id="p_test",
            date=date(2026, 12, 10),
            account="bank",
            type="expense",
            category="groceries",
            amount=500.0,
            merchant="DMart",
            is_regretted=False,
            created_at=datetime(2026, 12, 10, 14, 0, tzinfo=timezone.utc),
        )
    ]
    calm_res = compute_financial_personality(calm_txns, [], profile)
    assert calm_res["archetype_name"] == "Silent Strategist"

    banker_splits = [
        SplitEntry(
            id="sp1",
            session_id="p_test",
            user_id="p_test",
            person_name="Arjun",
            amount=1500.0,
            direction="owed_to_you",
            settled=False,
        )
    ]
    banker_res = compute_financial_personality(calm_txns, banker_splits, profile)
    assert banker_res["archetype_name"] == "The Group Banker"


def test_anomaly_detection_flags_outlier_debits_and_credits(client: TestClient):
    reg = _register_user(client, "anom@example.com", "Anom Tester", monthly_budget=10000, bank_balance=9000, cash_balance=1000)
    hdr = {"Authorization": f"Bearer {reg['access_token']}"}

    # 3 normal food debits + 1 huge food spike
    for i, (amt, merch) in enumerate([(100.0, "Tapri 1"), (110.0, "Tapri 2"), (120.0, "Tapri 3"), (950.0, "Fancy Steakhouse")]):
        r = client.post(
            "/api/v1/transactions",
            headers=hdr,
            json={
                "date": f"2026-12-{10 + i:02d}",
                "account": "bank",
                "type": "expense",
                "category": "food_dining",
                "amount": amt,
                "merchant": merch,
            },
        )
        assert r.status_code == 201

    # 3 normal refunds + 1 huge credit spike
    for i, (amt, merch) in enumerate([(50.0, "Refund 1"), (60.0, "Refund 2"), (55.0, "Refund 3"), (900.0, "Big Airline Refund")]):
        r = client.post(
            "/api/v1/transactions",
            headers=hdr,
            json={
                "date": f"2026-12-{15 + i:02d}",
                "account": "bank",
                "type": "refund",
                "category": "refund",
                "amount": amt,
                "merchant": merch,
            },
        )
        assert r.status_code == 201

    leaks_res = client.get("/api/v1/insights/leaks", headers=hdr)
    assert leaks_res.status_code == 200
    anomalies = leaks_res.json()["anomalies"]
    assert len(anomalies) >= 2

    debit_anom = next((a for a in anomalies if a["merchant"] == "Fancy Steakhouse"), None)
    credit_anom = next((a for a in anomalies if a["merchant"] == "Big Airline Refund"), None)
    assert debit_anom is not None and debit_anom["direction"] == "debit" and debit_anom["multiplier"] >= 2.2
    assert credit_anom is not None and credit_anom["direction"] == "credit" and credit_anom["multiplier"] >= 2.2


def test_30_60_90_day_financial_forecast_three_scenarios(client: TestClient):
    res = client.get("/api/v1/insights/forecast")
    assert res.status_code == 200
    data = res.json()
    scenarios = {s["scenario_key"]: s for s in data["scenarios"]}
    assert set(scenarios.keys()) == {"current_pace", "cut_leaks", "impulse_shield_zero_regret"}

    cur = scenarios["current_pace"]
    cut = scenarios["cut_leaks"]
    shd = scenarios["impulse_shield_zero_regret"]

    assert cur["monthly_savings_delta"] == 0.0
    assert cut["monthly_savings_delta"] > 0.0
    assert shd["monthly_savings_delta"] > 0.0
    assert cut["day_90"] > cur["day_90"]
    assert shd["day_90"] > cur["day_90"]
    assert cut["days_saved_on_goal"] > 0
    assert shd["days_saved_on_goal"] > 0


def test_pdf_fallback_hardening_rejects_raw_pdf_metadata(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: None)

    corrupted_pdf = (
        b"%PDF-1.4\n"
        b"1 0 obj\n"
        b"<< /Type /XObject /Subtype /Image /Width 1024 /Height 768 /BitsPerComponent 8 /Length 4096 /Filter /FlateDecode >>\n"
        b"stream\n\x00\x01\x02\x03\nendstream\nendobj\n%%EOF\n"
    )
    res = client.post(
        "/api/v1/ingest/receipt",
        files={"file": ("corrupted_scan.pdf", corrupted_pdf, "application/pdf")},
        data={"auto_save": "false"},
    )
    assert res.status_code == 422
    assert res.json()["error"] == "OCR_EXTRACTION_FAILED"
    assert "BitsPerComponent" not in res.json()["message"]


def test_idempotent_sqlite_migration_adds_regret_columns_on_legacy_db(tmp_path: Path):
    db_file = tmp_path / "legacy_pre_push2.db"
    legacy_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    with legacy_engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE transactions (
                    id VARCHAR(64) PRIMARY KEY,
                    session_id VARCHAR(128) NOT NULL,
                    user_id VARCHAR(128) NOT NULL DEFAULT 'kharcha_demo_user',
                    date DATE NOT NULL,
                    account VARCHAR(16) NOT NULL,
                    type VARCHAR(32) NOT NULL,
                    category VARCHAR(64) NOT NULL,
                    amount FLOAT NOT NULL,
                    merchant VARCHAR(160) NOT NULL,
                    raw_description VARCHAR(500),
                    verification_status VARCHAR(32) NOT NULL DEFAULT 'manual',
                    confidence FLOAT NOT NULL DEFAULT 1.0,
                    source VARCHAR(32) NOT NULL DEFAULT 'manual',
                    is_duplicate BOOLEAN NOT NULL DEFAULT 0,
                    duplicate_of_id VARCHAR(64),
                    refund_of_id VARCHAR(64),
                    commitment_id VARCHAR(64),
                    date_confirmed BOOLEAN NOT NULL DEFAULT 1,
                    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO transactions (id, session_id, date, account, type, category, amount, merchant)
                VALUES ('txn_old_reg', 'kharcha_demo_user', '2026-12-20', 'bank', 'expense', 'food_dining', 200.0, 'Zomato')
                """
            )
        )

    import backend.models  # noqa: F401

    Base.metadata.create_all(bind=legacy_engine)
    run_idempotent_sqlite_migrations(legacy_engine)
    run_idempotent_sqlite_migrations(legacy_engine)

    SessionMaker = sessionmaker(autocommit=False, autoflush=False, bind=legacy_engine, future=True)
    with SessionMaker() as s:
        txn = s.query(Transaction).filter(Transaction.id == "txn_old_reg").first()
        assert txn is not None
        assert txn.is_regretted is False
        assert txn.regret_note is None
