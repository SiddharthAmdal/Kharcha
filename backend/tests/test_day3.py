from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db
from backend.main import app
from backend.seed import reset_and_seed_session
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


def _make_fake_purchase_sarvam_client(include_ocr: bool = False) -> MagicMock:
    fake = MagicMock()

    if include_ocr:
        fake.doc_ai.parse.return_value = SimpleNamespace(job_id="job_prod_01", status="pending")
        fake.doc_ai.get_status.return_value = SimpleNamespace(job_id="job_prod_01", status="completed")
        fake.doc_ai.get_results.return_value = SimpleNamespace(
            documents=[
                SimpleNamespace(
                    pages=[
                        SimpleNamespace(
                            blocks=[
                                SimpleNamespace(
                                    reading_order=1,
                                    text="Amazon.in\nSony WH-CH520 Wireless Headphones\nDeal Price: ₹2,500",
                                )
                            ]
                        )
                    ]
                )
            ]
        )

    fake.decisions.create.return_value = SimpleNamespace(
        answers={
            "verdict": SimpleNamespace(
                choice="WAIT",
                confidence=0.674,
                probabilities={"BUY": 0.082, "WAIT": 0.674, "AVOID": 0.244},
            )
        }
    )

    def _chat_completions(model, messages, **kwargs):
        assert kwargs.get("reasoning_effort") == "low"
        assert kwargs.get("max_tokens", 0) >= 512
        system_text = messages[0]["content"].lower()
        if "ocr text" in system_text or "e-commerce" in system_text:
            payload = {
                "date": "2026-12-25",
                "merchant": "Sony WH-CH520 Wireless Headphones",
                "amount": 2500.0,
                "account": "bank",
                "type": "expense",
                "category": "electronics",
                "confidence": 0.95,
            }
        else:
            payload = {
                "headline": "Hold off — ₹2,500 exceeds your Safe-to-Spend and dips into your Laptop goal pledge.",
                "reasoning": "Even though your bank balance shows ₹6,600, your Safe-to-Spend is ₹2,250 after commitments, emergency reserve, and goal pledges.",
                "suggested_action": "Park these headphones in your 48-Hour Impulse Shield.",
            }
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
        )

    fake.chat.completions.side_effect = _chat_completions
    return fake


def test_purchase_assess_json_headphones_flow(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    fake_client = _make_fake_purchase_sarvam_client(include_ocr=False)
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_client)

    baseline = client.get("/api/v1/dashboard").json()["snapshot"]
    baseline_safe = baseline["safe_to_spend"]  # 2250.0 on seeded persona

    res = client.post(
        "/api/v1/purchase/assess",
        json={
            "item_name": "Sony WH-CH520 Wireless Headphones",
            "amount": 2500.0,
            "category": "electronics",
            "account": "bank",
            "urgency": "low",
            "notes": "Year-end sale on Amazon",
        },
    )
    assert res.status_code == 200
    body = res.json()

    assert body["assessment_id"].startswith("asmt_")
    assert body["input_source"] == "manual"
    assert body["recommendation"] == "WAIT"
    assert round(sum(body["probabilities"].values()), 4) == 1.0
    assert body["fallback_used"] is False
    assert body["can_park_in_shield"] is True
    assert body["requires_convince_me_gate"] is True

    math = body["affordability_math"]
    assert math["safe_to_spend_before"] == baseline_safe
    assert math["safe_to_spend_after"] == 0.0
    assert math["exceeds_safe_to_spend"] is True
    assert math["shortfall_beyond_safe"] == round(max(0.0, 2500.0 - baseline_safe), 2)
    assert math["delays_goal_pledge_by"] == round(max(0.0, 2500.0 - baseline_safe), 2)
    assert math["touches_emergency_reserve"] is False  # 2500 <= 2250 + 500


def test_purchase_assess_screenshot_multipart_flow(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    fake_client = _make_fake_purchase_sarvam_client(include_ocr=True)
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_client)

    baseline_safe = client.get("/api/v1/dashboard").json()["snapshot"]["safe_to_spend"]

    res = client.post(
        "/api/v1/purchase/assess",
        files={"image": ("amazon_sony.png", b"\x89PNG\r\n\x1a\nFAKEPRODUCT", "image/png")},
        data={"urgency": "low", "notes": "Saw deal banner"},
    )
    assert res.status_code == 200
    body = res.json()

    assert body["input_source"] == "screenshot"
    assert body["item"]["item_name"] == "Sony WH-CH520 Wireless Headphones"
    assert body["item"]["amount"] == 2500.0
    assert body["item"]["category"] == "electronics"
    assert round(sum(body["probabilities"].values()), 4) == 1.0
    assert body["affordability_math"]["safe_to_spend_after"] == 0.0
    assert body["affordability_math"]["shortfall_beyond_safe"] == round(max(0.0, 2500.0 - baseline_safe), 2)
    assert body["affordability_math"]["touches_emergency_reserve"] is False


def test_purchase_assess_clean_fallback_on_sarvam_timeout(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    failing = MagicMock()
    failing.decisions.create.side_effect = TimeoutError("Simulated Prism timeout")
    failing.chat.completions.side_effect = TimeoutError("Simulated 105b timeout")
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: failing)

    res = client.post(
        "/api/v1/purchase/assess",
        json={
            "item_name": "Sony WH-CH520 Wireless Headphones",
            "amount": 2500.0,
            "category": "electronics",
            "account": "bank",
            "urgency": "low",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["fallback_used"] is True
    assert body["recommendation"] in ("WAIT", "AVOID")
    assert round(sum(body["probabilities"].values()), 4) == 1.0
    assert "2,500" in body["explanation"]["headline"] or "2,500" in body["explanation"]["reasoning"]


def test_impulse_shield_lifecycle_and_state_transitions(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    fake_client = _make_fake_purchase_sarvam_client(include_ocr=False)
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_client)

    # 1. Create an assessment and park it in the 48-Hour Impulse Shield using assessment_id
    assess = client.post(
        "/api/v1/purchase/assess",
        json={
            "item_name": "Sony WH-CH520 Wireless Headphones",
            "amount": 2500.0,
            "category": "electronics",
        },
    ).json()

    created = client.post(
        "/api/v1/shield",
        json={"assessment_id": assess["assessment_id"], "notes": "Cooling off 48h"},
    )
    assert created.status_code == 201
    c_body = created.json()
    shield_id = c_body["item"]["id"]
    assert c_body["item"]["item_name"] == "Sony WH-CH520 Wireless Headphones"
    assert c_body["item"]["amount"] == 2500.0
    assert c_body["item"]["status"] == "cooling_off"
    assert c_body["item"]["hours_remaining"] > 47.0
    assert c_body["summary"]["total_saved_abandoned"] == 3299.0  # Unchanged while cooling_off

    # 2. Abandon item -> total_saved_abandoned increases by ₹2,500
    abandoned = client.patch(
        f"/api/v1/shield/{shield_id}",
        json={"status": "abandoned", "notes": "Decided to save for laptop"},
    )
    assert abandoned.status_code == 200
    a_body = abandoned.json()
    assert a_body["item"]["status"] == "abandoned"
    assert a_body["summary"]["total_saved_abandoned"] == 5799.0
    assert a_body["created_transaction"] is None

    # 3. Attempting to transition an already abandoned item -> 409 INVALID_STATE_TRANSITION
    invalid_transition = client.patch(
        f"/api/v1/shield/{shield_id}",
        json={"status": "purchased"},
    )
    assert invalid_transition.status_code == 409
    assert invalid_transition.json()["error"] == "INVALID_STATE_TRANSITION"

    # 4. Create another shield item and mark purchased with record_transaction=True
    before_snap = client.get("/api/v1/dashboard").json()["snapshot"]
    created2 = client.post(
        "/api/v1/shield",
        json={"item_name": "USB-C Hub", "amount": 800.0, "category": "electronics"},
    ).json()
    shield_id_2 = created2["item"]["id"]

    purchased = client.patch(
        f"/api/v1/shield/{shield_id_2}",
        json={"status": "purchased", "record_transaction": True, "account": "bank"},
    )
    assert purchased.status_code == 200
    p_body = purchased.json()
    assert p_body["item"]["status"] == "purchased"
    assert p_body["summary"]["total_saved_abandoned"] == 5799.0  # Purchased does NOT count as saved
    assert p_body["created_transaction"] is not None
    assert p_body["created_transaction"]["amount"] == 800.0
    assert p_body["created_transaction"]["source"] == "shield_purchase"
    assert p_body["snapshot"]["bank_balance"] == round(before_snap["bank_balance"] - 800.0, 2)
    assert p_body["snapshot"]["safe_to_spend"] == round(before_snap["safe_to_spend"] - 800.0, 2)


def test_goals_crud_and_contributions_affect_safe_to_spend(client: TestClient):
    before_snap = client.get("/api/v1/dashboard").json()["snapshot"]
    assert before_snap["pending_goal_contributions"] == 500.0

    # 1. List goals
    listed = client.get("/api/v1/goals")
    assert listed.status_code == 200
    assert len(listed.json()["items"]) == 1
    assert listed.json()["items"][0]["id"] == "goal_laptop_01"

    # 2. Create a new goal with ₹1,000 monthly pledge -> pending_goal_contributions += 1000, safe_to_spend -= 1000
    created = client.post(
        "/api/v1/goals",
        json={
            "title": "Goa Semester-End Trip",
            "target_amount": 8000.0,
            "current_amount": 1000.0,
            "monthly_pledge": 1000.0,
            "target_date": "2027-05-31",
        },
    )
    assert created.status_code == 201
    goal_id = created.json()["goal"]["id"]
    snap_after_create = created.json()["snapshot"]
    assert snap_after_create["pending_goal_contributions"] == 1500.0
    assert snap_after_create["safe_to_spend"] == round(before_snap["safe_to_spend"] - 1000.0, 2)

    # 3. Contribute ₹500 to Goa goal deducting from bank -> bank_balance -500 AND pending_goal_contributions -500
    patched = client.patch(
        f"/api/v1/goals/{goal_id}",
        json={"add_contribution": 500.0, "deduct_from_account": "bank"},
    )
    assert patched.status_code == 200
    p_body = patched.json()
    assert p_body["goal"]["current_amount"] == 1500.0
    assert p_body["goal"]["contributed_this_cycle"] == 500.0
    assert p_body["snapshot"]["pending_goal_contributions"] == 1000.0
    assert p_body["snapshot"]["bank_balance"] == round(before_snap["bank_balance"] - 500.0, 2)
    # Safe-to-spend stays invariant when fulfilling an already-pledged goal contribution from bank
    assert p_body["snapshot"]["safe_to_spend"] == snap_after_create["safe_to_spend"]

    # 4. Delete the Goa goal -> pending_goal_contributions drops back to 500.0, safe_to_spend increases by 500.0
    deleted = client.delete(f"/api/v1/goals/{goal_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted_id"] == goal_id
    assert deleted.json()["snapshot"]["pending_goal_contributions"] == 500.0
    assert deleted.json()["snapshot"]["safe_to_spend"] == round(snap_after_create["safe_to_spend"] + 500.0, 2)


def test_simulate_all_four_scenarios_deterministic_and_read_only(client: TestClient):
    snap_before = client.get("/api/v1/dashboard").json()["snapshot"]

    # 1. purchase_impact (₹2,500 headphones against ₹2,250 safe + ₹500 pending goal pledge)
    sim1 = client.post(
        "/api/v1/simulate",
        json={
            "scenario_type": "purchase_impact",
            "params": {"item_name": "Wireless Headphones", "amount": 2500.0, "goal_id": "goal_laptop_01"},
        },
    )
    assert sim1.status_code == 200
    s1 = sim1.json()
    assert s1["projected"]["new_safe_to_spend"] == 0.0
    assert s1["projected"]["shortfall_beyond_safe"] == 250.0
    assert s1["projected"]["emergency_reserve_intact"] is True
    assert s1["projected"]["goal_impact"]["goal_id"] == "goal_laptop_01"
    assert len(s1["timeline_projection"]) == 6

    # 2. spending_reduction (30% cut on food_dining = 30% of ₹857.0 = ₹257.10/mo -> ₹1,542.60 over 6 months)
    sim2 = client.post(
        "/api/v1/simulate",
        json={
            "scenario_type": "spending_reduction",
            "params": {
                "category": "food_dining",
                "reduction_percent": 30.0,
                "horizon_months": 6,
                "redirect_to_goal_id": "goal_laptop_01",
            },
        },
    )
    assert sim2.status_code == 200
    s2 = sim2.json()
    assert s2["projected"]["baseline_category_spend"] == 857.0
    assert s2["projected"]["monthly_savings_unlocked"] == 257.1
    assert s2["projected"]["cumulative_savings"] == 1542.6
    assert s2["projected"]["goal_impact"]["months_before"] == 21.7
    assert s2["projected"]["goal_impact"]["months_after"] == round(32500.0 / (1500.0 + 257.1), 1)
    assert s2["projected"]["goal_impact"]["months_saved"] > 3.0

    # 3. unexpected_expense (₹3,000 phone repair -> exceeds ₹2,250 safe + ₹500 goal pledge -> hits ₹250 emergency reserve)
    sim3 = client.post(
        "/api/v1/simulate",
        json={
            "scenario_type": "unexpected_expense",
            "params": {"amount": 3000.0, "label": "Phone Screen Repair"},
        },
    )
    assert sim3.status_code == 200
    s3 = sim3.json()
    assert s3["projected"]["new_safe_to_spend"] == 0.0
    assert s3["projected"]["emergency_reserve_intact"] is False
    assert s3["projected"]["emergency_reserve_remaining"] == 750.0

    # 4. goal_plan (₹45,000 target, ₹12,500 current -> ₹32,500 remaining over 12 months = ₹2,708.33/mo)
    sim4 = client.post(
        "/api/v1/simulate",
        json={
            "scenario_type": "goal_plan",
            "params": {
                "goal_id": "goal_laptop_01",
                "target_amount": 45000.0,
                "current_amount": 12500.0,
                "target_months": 12,
            },
        },
    )
    assert sim4.status_code == 200
    s4 = sim4.json()
    assert s4["projected"]["remaining_amount"] == 32500.0
    assert s4["projected"]["required_monthly_savings"] == round(32500.0 / 12, 2)
    assert len(s4["timeline_projection"]) == 12

    # Confirm DB state was NEVER mutated by any simulation
    snap_after = client.get("/api/v1/dashboard").json()["snapshot"]
    assert snap_after["bank_balance"] == snap_before["bank_balance"]
    assert snap_after["cash_balance"] == snap_before["cash_balance"]
    assert snap_after["safe_to_spend"] == snap_before["safe_to_spend"]
    assert snap_after["pending_goal_contributions"] == snap_before["pending_goal_contributions"]
