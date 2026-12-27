from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.config import Settings
from backend.database import Base, DEMO_USER_ID, get_db, run_idempotent_sqlite_migrations
from backend.main import app
from backend.models import ImpulseShieldItem, SplitEntry, Transaction, UserProfile
from backend.routers import voice_tools as voice_tools_router
from backend.seed import reset_and_seed_session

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


def _register(client: TestClient, email: str, name: str, **extra) -> dict:
    payload = {
        "email": email,
        "password": "password123",
        "name": name,
        "monthly_budget": 18000,
        "bank_balance": 10000,
        "cash_balance": 2000,
        "emergency_reserve": 2000,
        **extra,
    }
    res = client.post("/api/v1/auth/register", json=payload)
    assert res.status_code == 201, res.text
    return res.json()


def test_auth_register_login_me_onboarding_and_invalid_jwt(client: TestClient):
    reg = _register(
        client,
        email="ananya@college.edu",
        name="Ananya Rao",
        custom_categories=["Chai & Filter Coffee", "Gym"],
        goals=[{"title": "MacBook Air", "target_amount": 80000, "monthly_pledge": 2000}],
    )
    assert reg["token_type"] == "bearer"
    token = reg["access_token"]
    user = reg["user"]
    assert user["email"] == "ananya@college.edu"
    assert user["name"] == "Ananya Rao"
    assert user["custom_categories"] == ["Chai & Filter Coffee", "Gym"]

    # Duplicate registration rejected with 409
    dup = client.post(
        "/api/v1/auth/register",
        json={"email": "ananya@college.edu", "password": "password123", "name": "Dup"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"] == "EMAIL_EXISTS"

    # Login wrong password -> 401
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "ananya@college.edu", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401

    # Login valid -> 200
    ok_login = client.post(
        "/api/v1/auth/login",
        json={"email": "ananya@college.edu", "password": "password123"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["user"]["id"] == user["id"]

    # /auth/me without token or with garbage token -> 401
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401
    assert client.get("/api/v1/dashboard", headers={"Authorization": "Bearer bad.token"}).status_code == 401

    # /auth/me with valid token -> exact deterministic snapshot (10000 + 2000 - 2000 reserve - 2000 goal = 8000)
    auth_headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/v1/auth/me", headers=auth_headers)
    assert me.status_code == 200
    snap = me.json()["snapshot"]
    assert snap["bank_balance"] == 10000.0
    assert snap["cash_balance"] == 2000.0
    assert snap["safe_to_spend"] == 8000.0

    # PUT /auth/onboarding updates profile, categories, and goals
    ob = client.put(
        "/api/v1/auth/onboarding",
        headers=auth_headers,
        json={
            "monthly_budget": 20000,
            "bank_balance": 12000,
            "cash_balance": 1500,
            "emergency_reserve": 2500,
            "custom_categories": ["Books", "Mess"],
            "goals": [{"title": "Goa Trip", "target_amount": 15000, "monthly_pledge": 1000}],
        },
    )
    assert ob.status_code == 200
    assert ob.json()["user"]["custom_categories"] == ["Books", "Mess"]
    assert ob.json()["snapshot"]["bank_balance"] == 12000.0
    assert ob.json()["snapshot"]["cash_balance"] == 1500.0
    # 12000 + 1500 - 2500 reserve - 1000 goal = 10000
    assert ob.json()["snapshot"]["safe_to_spend"] == 10000.0


def test_strict_cross_user_isolation_and_demo_preservation(client: TestClient):
    user_a = _register(client, email="usera@example.com", name="User A", bank_balance=5000, cash_balance=500, emergency_reserve=500)
    user_b = _register(client, email="userb@example.com", name="User B", bank_balance=9000, cash_balance=1000, emergency_reserve=1000)

    hdr_a = {"Authorization": f"Bearer {user_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {user_b['access_token']}"}

    # User A creates expense, shield item, and split
    txn_a = client.post(
        "/api/v1/transactions",
        headers=hdr_a,
        json={
            "date": "2026-12-25",
            "account": "bank",
            "type": "expense",
            "category": "food_dining",
            "amount": 450.0,
            "merchant": "User A Cafe",
        },
    )
    assert txn_a.status_code == 201

    shd_a = client.post(
        "/api/v1/shield",
        headers=hdr_a,
        json={"item_name": "Mechanical Keyboard", "amount": 3200.0, "category": "electronics"},
    )
    assert shd_a.status_code == 201

    spl_a = client.post(
        "/api/v1/splits/confirm",
        headers=hdr_a,
        json={"items": [{"person_name": "Rohan", "amount": 250.0, "direction": "owed_to_you", "description": "Pizza"}]},
    )
    assert spl_a.status_code == 201

    # User B creates one ₹99 expense
    txn_b = client.post(
        "/api/v1/transactions",
        headers=hdr_b,
        json={
            "date": "2026-12-25",
            "account": "cash",
            "type": "expense",
            "category": "food_dining",
            "amount": 99.0,
            "merchant": "User B Chai",
        },
    )
    assert txn_b.status_code == 201

    # Verify User B sees ZERO of User A's records
    b_txns = client.get("/api/v1/transactions", headers=hdr_b).json()["items"]
    assert len(b_txns) == 1
    assert b_txns[0]["merchant"] == "User B Chai"
    assert client.get("/api/v1/shield", headers=hdr_b).json()["items"] == []
    assert client.get("/api/v1/splits", headers=hdr_b).json()["open_splits"] == []

    # Verify User A sees ONLY User A's records
    a_txns = client.get("/api/v1/transactions", headers=hdr_a).json()["items"]
    assert len(a_txns) == 1
    assert a_txns[0]["merchant"] == "User A Cafe"
    assert len(client.get("/api/v1/shield", headers=hdr_a).json()["items"]) == 1
    assert len(client.get("/api/v1/splits", headers=hdr_a).json()["open_splits"]) == 1

    # Calling /demo/reset as User A must NOT wipe User A's personal account
    reset_res = client.post("/api/v1/demo/reset", headers=hdr_a)
    assert reset_res.status_code == 200
    assert reset_res.json()["session_id"] == DEMO_USER_ID
    a_txns_after = client.get("/api/v1/transactions", headers=hdr_a).json()["items"]
    assert len(a_txns_after) == 1
    assert a_txns_after[0]["merchant"] == "User A Cafe"

    # Unauthenticated visitor lands on Aarav's demo ledger completely intact
    demo_dash = client.get("/api/v1/dashboard").json()["snapshot"]
    assert demo_dash["bank_balance"] == 6600.0
    assert demo_dash["cash_balance"] == 850.0
    assert demo_dash["safe_to_spend"] == 2250.0


def test_voice_tools_all_5_endpoints_auth_and_persistence(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("VOICE_AGENT_TOOLS_KEY", "voice-secret-key-123")
    monkeypatch.setattr(voice_tools_router, "get_settings", lambda: Settings(voice_agent_tools_key="voice-secret-key-123"))

    # Missing or wrong X-Voice-Agent-Key -> 401
    assert client.get("/api/v1/voice-tools/context").status_code == 401
    assert client.get("/api/v1/voice-tools/context", headers={"X-Voice-Agent-Key": "wrong"}).status_code == 401

    v_headers = {"X-Voice-Agent-Key": "voice-secret-key-123"}

    # Register a fresh user to verify strict user_id scoping on all 5 tools
    reg = _register(
        client,
        email="voiceuser@example.com",
        name="Kabir Verma",
        bank_balance=4000,
        cash_balance=1000,
        emergency_reserve=1000,
        goals=[{"title": "Coding Laptop", "target_amount": 40000, "monthly_pledge": 1000}],
    )
    uid = reg["user"]["id"]
    user_headers = {"Authorization": f"Bearer {reg['access_token']}"}

    # 1. GET /voice-tools/context (safe_to_spend = 4000 + 1000 - 1000 reserve - 1000 goal = 3000)
    ctx_res = client.get(f"/api/v1/voice-tools/context?user_id={uid}", headers=v_headers)
    assert ctx_res.status_code == 200
    ctx = ctx_res.json()
    assert ctx["user_id"] == uid
    assert ctx["user_name"] == "Kabir Verma"
    assert ctx["safe_to_spend"] == 3000.0
    assert ctx["top_goal_name"] == "Coding Laptop"
    assert ctx["top_goal_remaining"] == 40000.0
    assert "_" not in ctx["briefing_summary"]

    # 2. POST /voice-tools/evaluate
    eval_res = client.post(
        "/api/v1/voice-tools/evaluate",
        headers=v_headers,
        json={"user_id": uid, "item_name": "Sony Headphones", "amount": 2500.0, "category": "electronics"},
    )
    assert eval_res.status_code == 200
    ev = eval_res.json()
    assert ev["verdict"] in ("WAIT", "AVOID")
    assert ev["safe_to_spend_after"] == 500.0
    assert ev["goal_delay_days"] >= 0
    assert "Sony Headphones" in ev["spoken_advice"]

    # 3. POST /voice-tools/shield -> persists real ImpulseShieldItem for uid
    shd_res = client.post(
        "/api/v1/voice-tools/shield",
        headers=v_headers,
        json={"user_id": uid, "item_name": "Sony Headphones", "amount": 2500.0, "note": "Wait 48h"},
    )
    assert shd_res.status_code == 201
    shd = shd_res.json()
    assert shd["status"] == "locked"
    assert shd["shield_id"].startswith("shd_")
    assert shd["unlock_at"].endswith("Z")

    user_shields = client.get("/api/v1/shield", headers=user_headers).json()["items"]
    assert any(item["id"] == shd["shield_id"] for item in user_shields)

    # 4. POST /voice-tools/expense -> persists real Transaction and updates safe_to_spend
    exp_res = client.post(
        "/api/v1/voice-tools/expense",
        headers=v_headers,
        json={"user_id": uid, "amount": 200.0, "merchant": "Third Wave Coffee", "category": "food", "payment_mode": "upi"},
    )
    assert exp_res.status_code == 201
    exp = exp_res.json()
    assert exp["new_safe_to_spend"] == 2800.0

    user_dash = client.get("/api/v1/dashboard", headers=user_headers).json()["snapshot"]
    assert user_dash["bank_balance"] == 3800.0
    assert user_dash["safe_to_spend"] == 2800.0

    # 5. POST /voice-tools/split -> persists real SplitEntry for uid
    spl_res = client.post(
        "/api/v1/voice-tools/split",
        headers=v_headers,
        json={"user_id": uid, "friend_name": "Meera", "amount": 350.0, "direction": "i_owe", "note": "Cab share"},
    )
    assert spl_res.status_code == 201
    spl = spl_res.json()
    assert spl["split_id"].startswith("spl_")

    ctx_after = client.get(f"/api/v1/voice-tools/context?user_id={uid}", headers=v_headers).json()
    assert ctx_after["active_shield_count"] == 1
    assert ctx_after["pending_udhaar_i_owe"] == 350.0
    assert ctx_after["safe_to_spend"] == 2800.0

    # Omitting user_id defaults cleanly to kharcha_demo_user (Aarav)
    demo_ctx = client.get("/api/v1/voice-tools/context", headers=v_headers).json()
    assert demo_ctx["user_id"] == DEMO_USER_ID
    assert demo_ctx["safe_to_spend"] == 2250.0


def test_idempotent_sqlite_migration_on_legacy_db_without_user_id(tmp_path: Path):
    db_file = tmp_path / "legacy_railway.db"
    legacy_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    # Simulate an existing Railway SQLite database created BEFORE Push 1 (missing user_id columns)
    with legacy_engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE user_profiles (
                    session_id VARCHAR(128) PRIMARY KEY,
                    name VARCHAR(120) NOT NULL,
                    persona_tag VARCHAR(64) NOT NULL DEFAULT 'college_student',
                    monthly_allowance FLOAT NOT NULL DEFAULT 10000.0,
                    emergency_reserve FLOAT NOT NULL DEFAULT 1000.0,
                    cycle_start_day INTEGER NOT NULL DEFAULT 1,
                    opening_bank_balance FLOAT NOT NULL DEFAULT 6600.0,
                    opening_cash_balance FLOAT NOT NULL DEFAULT 850.0,
                    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE transactions (
                    id VARCHAR(64) PRIMARY KEY,
                    session_id VARCHAR(128) NOT NULL,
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
                    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        )
        conn.execute(
            text(
                "INSERT INTO user_profiles (session_id, name) VALUES ('kharcha_demo_user', 'Aarav Sharma')"
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO transactions (id, session_id, date, account, type, category, amount, merchant)
                VALUES ('txn_legacy_1', 'kharcha_demo_user', '2026-12-20', 'bank', 'expense', 'food_dining', 150.0, 'Swiggy')
                """
            )
        )

    # Run create_all + idempotent migration twice (must never fail on re-run)
    import backend.models  # noqa: F401

    Base.metadata.create_all(bind=legacy_engine)
    run_idempotent_sqlite_migrations(legacy_engine)
    run_idempotent_sqlite_migrations(legacy_engine)

    # Confirm ORM queries work cleanly with no OperationalError: no such column
    SessionMaker = sessionmaker(autocommit=False, autoflush=False, bind=legacy_engine, future=True)
    with SessionMaker() as s:
        prof = s.query(UserProfile).filter(UserProfile.session_id == "kharcha_demo_user").first()
        txn = s.query(Transaction).filter(Transaction.id == "txn_legacy_1").first()
        assert prof is not None and prof.user_id == "kharcha_demo_user"
        assert txn is not None and txn.user_id == "kharcha_demo_user"
        assert txn.date_confirmed is True
        assert s.query(ImpulseShieldItem).count() == 0
        assert s.query(SplitEntry).count() == 0
