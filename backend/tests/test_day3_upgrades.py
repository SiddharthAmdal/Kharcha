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


def test_impulse_resist_boosts_goal_and_updates_dashboard(client: TestClient):
    dash_before = client.get("/api/v1/dashboard").json()
    assert dash_before["money_saved_by_resisting"] == 3299.0
    assert dash_before["impulses_dodged_count"] == 2

    # Park ₹2,500 headphones in shield
    shield_item = client.post(
        "/api/v1/shield",
        json={"item_name": "Sony Headphones", "amount": 2500.0, "category": "electronics"},
    ).json()["item"]
    item_id = shield_item["id"]

    # 404 on unknown item_id or unknown boost_goal_id
    assert client.post("/api/v1/impulse/unknown_id/resist", json={}).status_code == 404
    assert client.post(
        f"/api/v1/impulse/{item_id}/resist",
        json={"boost_goal_id": "goal_missing"},
    ).status_code == 404

    # Resist and boost Coding Laptop Upgrade goal (+₹2,500 -> 12,500 + 2,500 = 15,000)
    res = client.post(
        f"/api/v1/impulse/{item_id}/resist",
        json={"boost_goal_id": "goal_laptop_01"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["item"]["status"] == "resisted"
    assert body["item"]["boosted_goal_id"] == "goal_laptop_01"
    assert body["saved_amount"] == 2500.0
    assert body["boosted_goal"]["current_amount"] == 15000.0
    assert body["money_saved_by_resisting"] == 5799.0
    assert body["impulses_dodged_count"] == 3

    # Re-resisting an already resolved item returns 400
    again = client.post(f"/api/v1/impulse/{item_id}/resist", json={})
    assert again.status_code == 400
    assert again.json()["error"] == "ALREADY_RESOLVED"

    # Dashboard reflects updated resisted savings & boosted goal
    dash_after = client.get("/api/v1/dashboard").json()
    assert dash_after["money_saved_by_resisting"] == 5799.0
    assert dash_after["impulses_dodged_count"] == 3


def test_silent_leak_detector_and_token_factory_roast_wiring(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    # 1. Deterministic leaks endpoint lights up immediately on seeded Aarav data
    leaks_res = client.get("/api/v1/insights/leaks")
    assert leaks_res.status_code == 200
    leaks = leaks_res.json()

    assert leaks["late_night_spends"]["count"] == 2
    assert leaks["late_night_spends"]["total_amount"] == 565.0  # Swiggy 245 + Zomato 320
    assert set(leaks["late_night_spends"]["merchants"]) == {"Swiggy", "Zomato"}

    assert leaks["recurring_leaks"]["count"] == 2  # Spotify Student (₹59) + Jio Prepaid (₹299)
    assert leaks["recurring_leaks"]["estimated_monthly_total"] == 358.0
    assert leaks["recurring_leaks"]["estimated_annual_total"] == 4296.0

    assert leaks["micro_spend_leaks"]["count"] >= 4
    assert leaks["micro_spend_leaks"]["total_amount"] > 0

    # 2. Verify exact leaks payload flows into Token Factory roast prompt
    captured_contexts = []
    fake = MagicMock()

    def _chat_v2(**kwargs):
        ctx = json.loads(kwargs["messages"][1]["content"])
        captured_contexts.append(ctx)
        payload = {
            "roast": "CA Audit: Late-night Swiggy & Zomato orders drained ₹565.00 and recurring plans cost ₹4,296.00/year!",
            "actionable_cut": "Stop ordering food after 11 PM.",
        }
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
        )

    fake.chat.completions_v2.side_effect = _chat_v2
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake)

    roast_res = client.post("/api/v1/assistant/roast", json={"tone": "strict_ca"})
    assert roast_res.status_code == 200
    assert len(captured_contexts) == 1
    assert captured_contexts[0]["leaks"]["late_night_spends"]["total_amount"] == 565.0
    assert captured_contexts[0]["leaks"]["recurring_leaks"]["estimated_annual_total"] == 4296.0


def test_udhaar_splits_parse_confirm_list_settle_and_dashboard_true_safe(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    # Check seeded splits on dashboard: Rohan owes 450, you owe Priya 300 -> net +150, true_safe = 2250 - 300 = 1950
    dash0 = client.get("/api/v1/dashboard").json()
    assert dash0["total_owed_to_you"] == 450.0
    assert dash0["total_you_owe"] == 300.0
    assert dash0["net_split_balance"] == 150.0
    assert dash0["true_safe_to_spend_after_splits"] == 1950.0

    # Mock Saaras + 105b-conversations for voice/text split parsing
    fake = MagicMock()
    fake.speech_to_text.transcribe.return_value = SimpleNamespace(
        transcript="Kabir ko 200 dene hain pizza ke aur Ananya owes me 500 for movie tickets",
        language_code="hi-IN",
    )
    fake.chat.completions.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {
                            "splits": [
                                {
                                    "person_name": "Kabir",
                                    "amount": 200.0,
                                    "direction": "you_owe",
                                    "description": "Pizza split",
                                    "confidence": 0.94,
                                },
                                {
                                    "person_name": "Ananya",
                                    "amount": 500.0,
                                    "direction": "owed_to_you",
                                    "description": "Movie tickets",
                                    "confidence": 0.95,
                                },
                            ]
                        }
                    )
                )
            )
        ]
    )
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake)

    # 1. Read-only parse via voice
    p_res = client.post(
        "/api/v1/splits/parse",
        files={"audio": ("udhaar.webm", b"WEBMFAKEAUDIO", "audio/webm")},
    )
    assert p_res.status_code == 200
    assert len(p_res.json()["parsed_splits"]) == 2
    assert p_res.json()["fallback_used"] is False

    # DB unchanged after read-only parse
    assert client.get("/api/v1/splits").json()["total_you_owe"] == 300.0

    # 2. Confirm splits -> total_you_owe becomes 500, total_owed_to_you becomes 950, true_safe = 2250 - 500 = 1750
    c_res = client.post(
        "/api/v1/splits/confirm",
        json={
            "items": [
                {"person_name": "Kabir", "amount": 200.0, "direction": "you_owe", "description": "Pizza split"},
                {"person_name": "Ananya", "amount": 500.0, "direction": "owed_to_you", "description": "Movie tickets"},
            ]
        },
    )
    assert c_res.status_code == 201
    cb = c_res.json()
    assert cb["total_you_owe"] == 500.0
    assert cb["total_owed_to_you"] == 950.0
    assert cb["net_split_balance"] == 450.0
    assert cb["true_safe_to_spend_after_splits"] == 1750.0

    kabir_id = next(s["id"] for s in cb["saved_splits"] if s["person_name"] == "Kabir")

    # 3. Settle Kabir's ₹200 split -> total_you_owe drops back to 300, true_safe returns to 1950
    s_res = client.patch(f"/api/v1/splits/{kabir_id}/settle")
    assert s_res.status_code == 200
    assert s_res.json()["split"]["settled"] is True
    assert s_res.json()["total_you_owe"] == 300.0
    assert s_res.json()["true_safe_to_spend_after_splits"] == 1950.0

    # 404 on unknown split_id
    assert client.patch("/api/v1/splits/split_missing/settle").status_code == 404


def test_weekly_briefing_digest_mayura_tts_and_fallback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    fake = MagicMock()
    fake.chat.completions.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {
                            "script": (
                                "This week your Safe-to-Spend is ₹2,250.00, you saved ₹3,299.00 by dodging 2 impulses, "
                                "and your Coding Laptop Upgrade goal is at 27.78%."
                            )
                        }
                    )
                )
            )
        ]
    )
    fake.text.translate.return_value = SimpleNamespace(
        translated_text="[ta-IN] Weekly Kharcha Briefing ₹2,250.00",
        source_language_code="en-IN",
    )
    fake.text_to_speech.convert.return_value = SimpleNamespace(
        audios=["QlVMQlVMX0JSSUVGSU5H"]
    )
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake)

    res = client.get("/api/v1/briefing/weekly?language_code=ta-IN&include_tts=true")
    assert res.status_code == 200
    body = res.json()
    assert body["language_code"] == "ta-IN"
    assert body["translation_fallback"] is False
    assert body["fallback_used"] is False
    assert body["tts_available"] is True
    assert body["voice_source"] == "bulbul"
    assert body["audio_base64"] == "QlVMQlVMX0JSSUVGSU5H"
    assert body["script"].startswith("[ta-IN]")

    digest = body["digest_payload"]
    assert digest["safe_to_spend"] == 2250.0
    assert digest["money_saved_by_resisting"] == 3299.0
    assert digest["impulses_dodged_count"] == 2
    assert digest["net_split_balance"] == 150.0
    assert digest["primary_goal_title"] == "Coding Laptop Upgrade"
    assert digest["primary_goal_progress_percent"] == 27.78

    # Deterministic fallback when Sarvam times out
    failing = MagicMock()
    failing.chat.completions.side_effect = TimeoutError("105b timeout")
    failing.text_to_speech.convert.side_effect = TimeoutError("Bulbul timeout")
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: failing)

    res_fb = client.get("/api/v1/briefing/weekly?include_tts=true")
    assert res_fb.status_code == 200
    fb = res_fb.json()
    assert fb["fallback_used"] is True
    assert fb["tts_available"] is False
    assert fb["audio_base64"] is None
    assert "2,250.00" in fb["script"]
