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


def test_active_caller_handoff_and_expiry_fallback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    from datetime import timedelta
    from backend.routers import voice_tools as vt

    monkeypatch.delenv("VOICE_AGENT_TOOLS_KEY", raising=False)
    vt.clear_active_caller()

    # Register a new user with distinct balances (safe_to_spend = 7500 + 500 - 500 = 7500)
    reg = _register_user(
        client,
        "meera.handoff@example.com",
        "Meera Nair",
        monthly_budget=20000,
        bank_balance=7500,
        cash_balance=500,
        emergency_reserve=500,
    )
    meera_id = reg["user"]["id"]
    meera_hdr = {"Authorization": f"Bearer {reg['access_token']}"}

    # 1. Register Meera as active caller via JWT
    reg_caller = client.post("/api/v1/voice-tools/active-caller", headers=meera_hdr)
    assert reg_caller.status_code == 200
    assert reg_caller.json() == {"status": "ok", "user_id": meera_id}

    # 2. /voice-tools/context with omitted, "auto", OR "kharcha_demo_user" all resolve to Meera
    for query in ("", "?user_id=auto", "?user_id=kharcha_demo_user"):
        ctx = client.get(f"/api/v1/voice-tools/context{query}")
        assert ctx.status_code == 200
        assert ctx.json()["user_id"] == meera_id
        assert ctx.json()["user_name"] == "Meera Nair"
        assert ctx.json()["safe_to_spend"] == 7500.0

    # 3. /voice-tools/shield with user_id="kharcha_demo_user" writes to Meera's ledger (not Aarav)
    shd = client.post(
        "/api/v1/voice-tools/shield",
        json={"user_id": "kharcha_demo_user", "item_name": "Kindle Paperwhite", "amount": 13999.0},
    )
    assert shd.status_code == 201
    shield_id = shd.json()["shield_id"]

    meera_shields = client.get("/api/v1/shield", headers=meera_hdr).json()["items"]
    assert any(item["id"] == shield_id for item in meera_shields)

    # 4. Calling /active-caller without JWT (Switch to Demo / Logout) falls back to Aarav
    cleared = client.post("/api/v1/voice-tools/active-caller")
    assert cleared.status_code == 200
    assert cleared.json() == {"status": "ok", "user_id": DEMO_USER_ID}

    demo_ctx = client.get("/api/v1/voice-tools/context")
    assert demo_ctx.status_code == 200
    assert demo_ctx.json()["user_id"] == DEMO_USER_ID
    assert demo_ctx.json()["safe_to_spend"] == 2250.0

    # 5. Expiring the 15-minute TTL also falls back cleanly to kharcha_demo_user
    client.post("/api/v1/voice-tools/active-caller", headers=meera_hdr)
    with vt._ACTIVE_CALLER_LOCK:
        vt._ACTIVE_CALLER["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)

    expired_ctx = client.get("/api/v1/voice-tools/context")
    assert expired_ctx.status_code == 200
    assert expired_ctx.json()["user_id"] == DEMO_USER_ID
    vt.clear_active_caller()


def test_voice_delete_expense_protection_duplication_and_scoping(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    from backend.routers import voice_tools as vt

    monkeypatch.delenv("VOICE_AGENT_TOOLS_KEY", raising=False)
    vt.clear_active_caller()

    user_a = _register_user(client, "vdel_a@example.com", "Dev A", bank_balance=5000, cash_balance=500, emergency_reserve=500)
    user_b = _register_user(client, "vdel_b@example.com", "Dev B", bank_balance=4000, cash_balance=500, emergency_reserve=500)
    uid_a = user_a["user"]["id"]
    uid_b = user_b["user"]["id"]
    hdr_a = {"Authorization": f"Bearer {user_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {user_b['access_token']}"}

    # Register User A as active caller
    assert client.post("/api/v1/voice-tools/active-caller", headers=hdr_a).status_code == 200

    # 1. Log a ₹250 voice expense (safe_to_spend 5000 -> 4750)
    first_log = client.post(
        "/api/v1/voice-tools/expense",
        json={"merchant": "Filter Coffee", "amount": 250.0, "category": "food", "payment_mode": "upi"},
    )
    assert first_log.status_code == 201
    assert first_log.json()["duplicate_prevented"] is False
    assert first_log.json()["new_safe_to_spend"] == 4750.0
    voice_txn_id = first_log.json()["transaction_id"]

    # 2. Immediate retry within 15s is deduplicated cleanly
    dup_log = client.post(
        "/api/v1/voice-tools/expense",
        json={"merchant": "Filter Coffee", "amount": 250.0, "category": "food", "payment_mode": "upi"},
    )
    assert dup_log.status_code == 201
    assert dup_log.json()["duplicate_prevented"] is True
    assert dup_log.json()["transaction_id"] == voice_txn_id
    assert dup_log.json()["new_safe_to_spend"] == 4750.0

    # 3. Create a protected bank-statement transaction for User A
    stmt_txn = client.post(
        "/api/v1/transactions",
        headers=hdr_a,
        json={
            "date": "2026-12-25",
            "account": "bank",
            "type": "expense",
            "category": "shopping",
            "amount": 900.0,
            "merchant": "Amazon Imported",
            "source": "statement",
        },
    )
    assert stmt_txn.status_code == 201
    stmt_txn_id = stmt_txn.json()["transaction"]["id"]

    # Attempting to delete statement-imported expense via voice is strictly refused (403)
    refused = client.post(
        "/api/v1/voice-tools/delete-expense",
        json={"merchant": "Amazon Imported", "amount": 900.0},
    )
    assert refused.status_code == 403
    assert refused.json()["error"] == "PROTECTED_SOURCE"
    assert "uploaded bank statement or UPI screenshot" in refused.json()["message"]

    # 4. Cross-user scoping: switching active caller to User B cannot delete User A's voice expense
    assert client.post("/api/v1/voice-tools/active-caller", headers=hdr_b).status_code == 200
    cross = client.post(
        "/api/v1/voice-tools/delete-expense",
        json={"expense_id": voice_txn_id},
    )
    assert cross.status_code == 404

    # 5. Switching back to User A deletes the voice expense and restores Safe-to-Spend (3850 -> 4100)
    assert client.post("/api/v1/voice-tools/active-caller", headers=hdr_a).status_code == 200
    deleted = client.post(
        "/api/v1/voice-tools/delete-expense",
        json={"merchant": "Filter Coffee", "amount": 250.0},
    )
    assert deleted.status_code == 200
    body = deleted.json()
    assert body["deleted"] is True
    assert body["deleted_transaction"]["id"] == voice_txn_id
    assert body["new_safe_to_spend"] == 4100.0  # 5000 - 900 (Amazon Imported)

    # Confirm protected statement row still exists
    a_items = client.get("/api/v1/transactions", headers=hdr_a).json()["items"]
    assert any(t["id"] == stmt_txn_id for t in a_items)
    assert not any(t["id"] == voice_txn_id for t in a_items)
    assert uid_a != uid_b
    vt.clear_active_caller()


def test_roast_persona_prompts_strictly_forbid_beta_for_strict_ca_and_friend():
    ca_prompt = sarvam_service.build_roast_system_prompt("strict_ca").lower()
    friend_prompt = sarvam_service.build_roast_system_prompt("brutal_honest").lower()
    mom_prompt = sarvam_service.build_roast_system_prompt("desi_mom").lower()

    assert "chartered accountant" in ca_prompt
    assert "never use 'beta'" in ca_prompt
    assert "never use 'beta'" in friend_prompt
    assert "indian mom" in mom_prompt
    assert "use 'beta'" in mom_prompt


def test_voice_query_expenses_filters_aggregates_and_isolation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    from backend.routers import voice_tools as vt

    monkeypatch.delenv("VOICE_AGENT_TOOLS_KEY", raising=False)
    vt.clear_active_caller()

    user_a = _register_user(client, "vquery_a@example.com", "Query A", bank_balance=10000, cash_balance=1000, emergency_reserve=1000)
    user_b = _register_user(client, "vquery_b@example.com", "Query B", bank_balance=8000, cash_balance=500, emergency_reserve=500)
    hdr_a = {"Authorization": f"Bearer {user_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {user_b['access_token']}"}

    # Seed 4 distinct expenses for User A across merchants and categories
    t1 = client.post(
        "/api/v1/transactions",
        headers=hdr_a,
        json={"date": "2026-12-20", "account": "bank", "type": "expense", "category": "food_dining", "amount": 320.0, "merchant": "Swiggy"},
    ).json()["transaction"]["id"]
    t2 = client.post(
        "/api/v1/transactions",
        headers=hdr_a,
        json={"date": "2026-12-25", "account": "bank", "type": "expense", "category": "food_dining", "amount": 480.0, "merchant": "Swiggy Instamart"},
    ).json()["transaction"]["id"]
    t3 = client.post(
        "/api/v1/transactions",
        headers=hdr_a,
        json={"date": "2026-12-27", "account": "bank", "type": "expense", "category": "shopping", "amount": 1500.0, "merchant": "Myntra"},
    ).json()["transaction"]["id"]
    t4 = client.post(
        "/api/v1/transactions",
        headers=hdr_a,
        json={"date": "2026-12-28", "account": "cash", "type": "expense", "category": "transport", "amount": 120.0, "merchant": "Rapido"},
    ).json()["transaction"]["id"]
    assert all([t1, t2, t3, t4])

    # Flag Myntra as regretted
    reg = client.patch(
        f"/api/v1/transactions/{t3}/regret",
        headers=hdr_a,
        json={"is_regretted": True, "regret_note": "Impulse sneakers"},
    )
    assert reg.status_code == 200

    # Set User A as active caller
    assert client.post("/api/v1/voice-tools/active-caller", headers=hdr_a).status_code == 200

    # 1. Unfiltered query with limit=2: totals MUST reflect all 4 expenses (2420), transactions capped at 2
    res_all = client.post("/api/v1/voice-tools/expenses", json={"limit": 2})
    assert res_all.status_code == 200
    body_all = res_all.json()
    assert body_all["transaction_count"] == 4
    assert body_all["total_spent"] == 2420.0
    assert len(body_all["transactions"]) == 2
    assert body_all["category_breakdown"][0] == {"category": "shopping", "total": 1500.0, "count": 1}
    assert body_all["category_breakdown"][1] == {"category": "food_dining", "total": 800.0, "count": 2}
    assert body_all["top_merchants"][0]["merchant"] == "Myntra"
    assert "4 expenses" in body_all["spoken_summary"]
    assert isinstance(body_all["categories_text"], str) and len(body_all["categories_text"]) > 0
    assert "shopping: ₹1,500 (1)" in body_all["categories_text"]
    assert isinstance(body_all["top_merchants_text"], str) and len(body_all["top_merchants_text"]) > 0
    assert "Myntra: ₹1,500 (1)" in body_all["top_merchants_text"]
    assert isinstance(body_all["transactions_text"], str) and len(body_all["transactions_text"]) > 0
    assert "Myntra ₹1,500" in body_all["transactions_text"]
    assert "REGRET: Impulse sneakers" in body_all["transactions_text"]

    # 2. Filter by merchant substring ("swiggy")
    res_swiggy = client.post("/api/v1/voice-tools/expenses", json={"merchant": "swiggy"})
    assert res_swiggy.status_code == 200
    body_swiggy = res_swiggy.json()
    assert body_swiggy["transaction_count"] == 2
    assert body_swiggy["total_spent"] == 800.0
    assert "swiggy" in body_swiggy["spoken_summary"].lower()

    # 3. Filter by category ("food_dining")
    res_food = client.post("/api/v1/voice-tools/expenses", json={"category": "food_dining"})
    assert res_food.status_code == 200
    assert res_food.json()["transaction_count"] == 2
    assert res_food.json()["total_spent"] == 800.0

    # 4. Filter by only_regrets=True
    res_regrets = client.post("/api/v1/voice-tools/expenses", json={"only_regrets": True})
    assert res_regrets.status_code == 200
    body_regrets = res_regrets.json()
    assert body_regrets["transaction_count"] == 1
    assert body_regrets["total_spent"] == 1500.0
    assert body_regrets["transactions"][0]["id"] == t3
    assert body_regrets["transactions"][0]["is_regret"] is True
    assert body_regrets["transactions"][0]["regret_note"] == "Impulse sneakers"

    # 5. Active-Caller Handoff isolation: switch active caller to User B (has 0 expenses)
    assert client.post("/api/v1/voice-tools/active-caller", headers=hdr_b).status_code == 200
    res_b = client.post("/api/v1/voice-tools/expenses", json={})
    assert res_b.status_code == 200
    assert res_b.json()["transaction_count"] == 0
    assert res_b.json()["total_spent"] == 0.0
    assert res_b.json()["transactions"] == []
    assert res_b.json()["categories_text"] == "None"
    assert res_b.json()["top_merchants_text"] == "None"
    assert res_b.json()["transactions_text"] == "No matching transactions."

    vt.clear_active_caller()
