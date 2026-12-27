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
    # Check seeded splits on dashboard: Rohan owes 450, you owe Priya 300 -> net +150,
    # true_safe_to_spend_after_splits = max(0, 2250 + 450 - 300) = 2400.0
    dash0 = client.get("/api/v1/dashboard").json()
    assert dash0["total_owed_to_you"] == 450.0
    assert dash0["total_you_owe"] == 300.0
    assert dash0["net_split_balance"] == 150.0
    assert dash0["true_safe_to_spend_after_splits"] == 2400.0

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

    # 2. Confirm splits -> total_you_owe becomes 500, total_owed_to_you becomes 950,
    # net = +450, true_safe = max(0, 2250 + 950 - 500) = 2700.0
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
    assert cb["true_safe_to_spend_after_splits"] == 2700.0

    kabir_id = next(s["id"] for s in cb["saved_splits"] if s["person_name"] == "Kabir")

    # 3. Settle Kabir's ₹200 split -> total_you_owe drops to 300, net = +650, true_safe = 2250 + 650 = 2900.0
    s_res = client.patch(f"/api/v1/splits/{kabir_id}/settle")
    assert s_res.status_code == 200
    assert s_res.json()["split"]["settled"] is True
    assert s_res.json()["total_you_owe"] == 300.0
    assert s_res.json()["true_safe_to_spend_after_splits"] == 2900.0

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


def test_date_confirmed_backlog_filtering_and_confirm_endpoint(client: TestClient):
    # Create an unconfirmed-date transaction (e.g., unclear date from voice/receipt)
    created = client.post(
        "/api/v1/transactions",
        json={
            "date": "2026-12-25",
            "account": "cash",
            "type": "expense",
            "category": "food_dining",
            "amount": 95.0,
            "merchant": "Late Night Tea",
            "date_confirmed": False,
        },
    )
    assert created.status_code == 201
    txn_id = created.json()["transaction"]["id"]
    assert created.json()["transaction"]["date_confirmed"] is False

    # Backlog filter returns the unconfirmed item & backlog_count == 1
    backlog = client.get("/api/v1/transactions?needs_date_confirmation=true").json()
    assert backlog["backlog_count"] == 1
    assert any(t["id"] == txn_id for t in backlog["items"])

    # Confirmed filter excludes it
    confirmed = client.get("/api/v1/transactions?needs_date_confirmation=false").json()
    assert not any(t["id"] == txn_id for t in confirmed["items"])

    # Confirm the date via PATCH /transactions/{id}/date
    patched = client.patch(f"/api/v1/transactions/{txn_id}/date", json={"date": "2026-12-24"})
    assert patched.status_code == 200
    assert patched.json()["transaction"]["date"] == "2026-12-24"
    assert patched.json()["transaction"]["date_confirmed"] is True

    # Backlog is now empty & exact date filter finds it
    backlog_after = client.get("/api/v1/transactions?needs_date_confirmation=true").json()
    assert backlog_after["backlog_count"] == 0
    exact = client.get("/api/v1/transactions?date=2026-12-24&needs_date_confirmation=false").json()
    assert any(t["id"] == txn_id for t in exact["items"])

    # 404 on unknown transaction_id
    assert client.patch("/api/v1/transactions/txn_missing/date", json={"date": "2026-12-24"}).status_code == 404


def test_pdf_bank_statement_ingestion_multi_row_and_wav_voice_clone(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    fake = MagicMock()
    fake.doc_ai.parse.return_value = SimpleNamespace(job_id="job_pdf_01", status="pending")
    fake.doc_ai.get_status.return_value = SimpleNamespace(job_id="job_pdf_01", status="completed")
    fake.doc_ai.get_results.return_value = SimpleNamespace(
        documents=[
            SimpleNamespace(
                pages=[
                    SimpleNamespace(
                        blocks=[
                            SimpleNamespace(
                                reading_order=1,
                                text=(
                                    "Statement PAN ABCDE1234F\n"
                                    "2026-12-24 UPI/BLINKIT/998877665544 310.00\n"
                                    "2026-12-25 UPI/UBER INDIA/445566778899 145.00"
                                ),
                            )
                        ]
                    )
                ]
            )
        ]
    )
    fake.chat.completions.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {
                            "transactions": [
                                {
                                    "date": "2026-12-24",
                                    "merchant": "Blinkit",
                                    "amount": 310.0,
                                    "type": "expense",
                                    "category": "groceries",
                                    "confidence": 0.94,
                                },
                                {
                                    "date": "2026-12-25",
                                    "merchant": "Uber India",
                                    "amount": 145.0,
                                    "type": "expense",
                                    "category": "transport",
                                    "confidence": 0.93,
                                },
                            ]
                        }
                    )
                )
            )
        ]
    )

    def _create_voice(**kwargs):
        file_arg = kwargs["file"]
        assert isinstance(file_arg, tuple) and len(file_arg) == 3
        assert file_arg[0].endswith(".wav")
        assert file_arg[2] == "audio/wav"
        return SimpleNamespace(status="ok", data={"voice_id": "vc_wav_01"})

    fake.voice_cloning.create_voice.side_effect = _create_voice
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake)

    before_bank = client.get("/api/v1/dashboard").json()["snapshot"]["bank_balance"]

    # 1. PDF bank statement ingestion extracts both rows and updates bank_balance
    pdf_res = client.post(
        "/api/v1/ingest/receipt",
        files={"file": ("hdfc_dec.pdf", b"%PDF-1.4\nFAKE PDF BYTES", "application/pdf")},
        data={"auto_save": "true"},
    )
    assert pdf_res.status_code == 201
    body = pdf_res.json()
    assert body["is_pdf_statement"] is True
    assert len(body["extracted_items"]) == 2
    assert len(body["saved_transactions"]) == 2
    assert "ABCDE1234F" not in body["extracted"]["raw_ocr_text_redacted"]
    assert body["snapshot"]["bank_balance"] == round(before_bank - 455.0, 2)

    # 2. WAV upload to /voice/clone passes 3-tuple (filename.wav, BytesIO, audio/wav)
    clone_res = client.post(
        "/api/v1/voice/clone",
        files={"audio": ("recording.wav", b"RIFF\x24\x00\x00\x00WAVEfmt ", "audio/wav")},
        data={"name": "Future Aarav", "language_code": "en-IN"},
    )
    assert clone_res.status_code == 200
    assert clone_res.json()["cloned_voice_id"] == "vc_wav_01"


def test_pdf_prior_month_expense_and_cash_expense_update_balances_leaks_and_roast(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    before_snap = client.get("/api/v1/dashboard").json()["snapshot"]
    before_leaks = client.get("/api/v1/insights/leaks").json()

    # 1. Add a bank statement expense dated from an earlier month (outside Dec 1-31 cycle)
    stmt_res = client.post(
        "/api/v1/transactions",
        json={
            "date": "2026-10-15",
            "account": "bank",
            "type": "expense",
            "category": "food_dining",
            "amount": 180.0,
            "merchant": "Corner Bakery PDF",
            "source": "statement",
        },
    )
    assert stmt_res.status_code == 201
    after_stmt = stmt_res.json()["snapshot"]
    assert after_stmt["bank_balance"] == round(before_snap["bank_balance"] - 180.0, 2)
    assert after_stmt["safe_to_spend"] == round(before_snap["safe_to_spend"] - 180.0, 2)
    assert after_stmt["total_spent_this_cycle"] == round(before_snap["total_spent_this_cycle"] + 180.0, 2)

    # Verify earlier-month PDF statement row appears in GET /insights/leaks (micro_spend_leaks)
    after_leaks = client.get("/api/v1/insights/leaks").json()
    assert after_leaks["micro_spend_leaks"]["count"] == before_leaks["micro_spend_leaks"]["count"] + 1
    assert "Corner Bakery PDF" in after_leaks["micro_spend_leaks"]["merchants"]

    # 2. Log a cash expense -> immediately reduces cash_balance and safe_to_spend
    cash_res = client.post(
        "/api/v1/cash/checkin/confirm",
        json={
            "items": [
                {
                    "date": "2026-12-25",
                    "type": "expense",
                    "category": "transport",
                    "amount": 75.0,
                    "merchant": "Auto to Mall",
                }
            ]
        },
    )
    assert cash_res.status_code == 201
    after_cash = cash_res.json()["snapshot"]
    assert after_cash["cash_balance"] == round(before_snap["cash_balance"] - 75.0, 2)
    assert after_cash["safe_to_spend"] == round(after_stmt["safe_to_spend"] - 75.0, 2)

    # 3. Verify Token Factory roast receives updated safe_to_spend and micro_spend_leaks
    captured = []
    fake = MagicMock()

    def _chat_v2(**kwargs):
        captured.append(json.loads(kwargs["messages"][1]["content"]))
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps({"roast": "CA roast", "actionable_cut": "Cut snacks"})
                    )
                )
            ]
        )

    fake.chat.completions_v2.side_effect = _chat_v2
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake)

    roast_res = client.post("/api/v1/assistant/roast", json={"tone": "strict_ca"})
    assert roast_res.status_code == 200
    assert captured[0]["snapshot"]["safe_to_spend"] == after_cash["safe_to_spend"]
    assert "Corner Bakery PDF" in captured[0]["leaks"]["micro_spend_leaks"]["merchants"]


def test_dynamic_balance_flow_bank_old_unconfirmed_and_cash_expense(client: TestClient):
    headers = {"X-Demo-Session": "fresh_dynamic_balance_session"}

    # 1. Fresh demo session starts at Aarav's exact seeded baseline
    d0 = client.get("/api/v1/dashboard", headers=headers).json()["snapshot"]
    assert d0["bank_balance"] == 6600.0
    assert d0["cash_balance"] == 850.0
    assert d0["safe_to_spend"] == 2250.0

    # 2. ₹500 bank expense with older date (2025-11-10) AND date_confirmed=False
    r1 = client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "date": "2025-11-10",
            "account": "bank",
            "type": "expense",
            "category": "food_dining",
            "amount": 500.0,
            "merchant": "Old PDF Statement Entry",
            "date_confirmed": False,
            "source": "statement",
        },
    )
    assert r1.status_code == 201
    d1 = client.get("/api/v1/dashboard", headers=headers).json()["snapshot"]
    assert d1["bank_balance"] == 6100.0
    assert d1["cash_balance"] == 850.0
    assert d1["safe_to_spend"] == 1750.0

    # 3. ₹150 cash expense immediately reduces cash_balance and safe_to_spend
    r2 = client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "date": "2026-12-26",
            "account": "cash",
            "type": "expense",
            "category": "transport",
            "amount": 150.0,
            "merchant": "Auto Ride",
            "date_confirmed": True,
            "source": "cash_checkin",
        },
    )
    assert r2.status_code == 201
    d2 = client.get("/api/v1/dashboard", headers=headers).json()["snapshot"]
    assert d2["bank_balance"] == 6100.0
    assert d2["cash_balance"] == 700.0
    assert d2["safe_to_spend"] == 1600.0


def test_mixed_upi_and_cash_checkin_routes_to_bank_and_cash_separately(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    headers = {"X-Demo-Session": "mixed_upi_cash_session"}
    # Force deterministic regex fallback parser so mixed UPI + cash routing is tested directly
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: None)

    before = client.get("/api/v1/dashboard", headers=headers).json()["snapshot"]
    assert before["bank_balance"] == 6600.0
    assert before["cash_balance"] == 850.0

    # 1. Parse mixed utterance
    parse_res = client.post(
        "/api/v1/cash/checkin/parse",
        headers=headers,
        json={"text": "spent 2000 via UPI on groceries and 80 in cash on auto"},
    )
    assert parse_res.status_code == 200
    items = parse_res.json()["parsed_items"]
    assert len(items) == 2

    upi_item = next(i for i in items if i["amount"] == 2000.0)
    cash_item = next(i for i in items if i["amount"] == 80.0)
    assert upi_item["account"] == "bank"
    assert cash_item["account"] == "cash"
    # Projected cash only deducts the ₹80 cash item (850 - 80 = 770)
    assert parse_res.json()["projected_cash_after_items"] == 770.0

    # 2. Confirm both items and verify bank vs cash balances update independently
    confirm_res = client.post(
        "/api/v1/cash/checkin/confirm",
        headers=headers,
        json={
            "items": [
                {
                    "date": upi_item["date"],
                    "account": upi_item["account"],
                    "type": "expense",
                    "category": upi_item["category"],
                    "amount": upi_item["amount"],
                    "merchant": upi_item["merchant"],
                },
                {
                    "date": cash_item["date"],
                    "account": cash_item["account"],
                    "type": "expense",
                    "category": cash_item["category"],
                    "amount": cash_item["amount"],
                    "merchant": cash_item["merchant"],
                },
            ]
        },
    )
    assert confirm_res.status_code == 201
    after = client.get("/api/v1/dashboard", headers=headers).json()["snapshot"]
    assert after["bank_balance"] == 4600.0  # 6600 - 2000
    assert after["cash_balance"] == 770.0   # 850 - 80
    assert after["safe_to_spend"] == 170.0  # 2250 - 2080


def test_voice_agent_level1_passthrough_forwards_method_params_headers_and_body(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    from backend.routers import voice_agent

    captured: dict = {}

    class _FakeResponse:
        status_code = 201
        content = b'{"session_id":"sess_123","token":"tok_abc"}'
        headers = {"content-type": "application/json"}

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def request(self, method, url, params=None, content=None, headers=None):
            captured["method"] = method
            captured["url"] = url
            captured["params"] = params
            captured["content"] = content
            captured["headers"] = headers
            return _FakeResponse()

    monkeypatch.setattr(voice_agent, "_resolve_voice_agents_api_key", lambda: "sk_test_voice_agent_key")
    monkeypatch.setattr(voice_agent.httpx, "AsyncClient", _FakeAsyncClient)

    res = client.post(
        "/api/sarvam/v1/sessions?org_id=org_1",
        json={"app_id": "Kharcha-Co--ab64af69-2539", "user_id": "kharcha_demo_user"},
    )
    assert res.status_code == 201
    assert res.headers["content-type"].startswith("application/json")
    assert res.json() == {"session_id": "sess_123", "token": "tok_abc"}
    assert captured["method"] == "POST"
    assert captured["url"] == "https://apps.sarvam.ai/api/app-runtime/v1/sessions"
    assert captured["params"] == [("org_id", "org_1")]
    assert captured["headers"]["X-API-Key"] == "sk_test_voice_agent_key"
    assert "application/json" in captured["headers"]["Content-Type"]
    assert b"Kharcha-Co--ab64af69-2539" in captured["content"]


def test_root_health_and_cowork_weekly_digest_auth_and_payload(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    # Root /health check for Railway
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json() == {"status": "ok"}

    # Force deterministic fallback for briefing script so test runs offline
    from backend.config import Settings
    from backend.routers import cowork as cowork_router

    monkeypatch.setattr(sarvam_service, "_get_client", lambda: None)
    monkeypatch.delenv("COWORK_API_KEY", raising=False)
    monkeypatch.setattr(cowork_router, "get_settings", lambda: Settings(cowork_api_key=""))

    # Unset COWORK_API_KEY -> open in local dev
    headers = {"X-Demo-Session": "cowork_digest_session"}
    r_open = client.get("/api/v1/cowork/weekly-digest", headers=headers)
    assert r_open.status_code == 200
    data = r_open.json()
    assert data["skill"] == "kharcha-weekly-spend-watch"
    assert data["digest_payload"]["safe_to_spend"] == 2250.0
    assert data["spoken_summary"]

    # Set COWORK_API_KEY -> requires matching X-Cowork-Key header
    monkeypatch.setenv("COWORK_API_KEY", "secret-cowork-token")
    r_missing = client.get("/api/v1/cowork/weekly-digest", headers=headers)
    assert r_missing.status_code == 401
    r_wrong = client.get(
        "/api/v1/cowork/weekly-digest",
        headers={**headers, "X-Cowork-Key": "wrong-token"},
    )
    assert r_wrong.status_code == 401
    r_ok = client.get(
        "/api/v1/cowork/weekly-digest",
        headers={**headers, "X-Cowork-Key": "secret-cowork-token"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["digest_payload"]["safe_to_spend"] == 2250.0


def test_humanize_for_tts_removes_snake_case_underscores():
    raw = "Your `safe_to_spend` is ₹2,250 and total_available is ₹7,450 (net_split_balance: ₹150)."
    cleaned = sarvam_service._humanize_for_tts(raw)
    assert "_" not in cleaned
    assert "`" not in cleaned
    assert "safe to spend" in cleaned
    assert "total available" in cleaned
    assert "net split balance" in cleaned


def test_database_path_resolution_for_railway_volume():
    from backend.config import Settings

    s_abs = Settings(database_path="/data/kharcha.db")
    assert s_abs.resolved_database_url == "sqlite:////data/kharcha.db"

    s_rel = Settings(database_path="./local_test.db")
    assert s_rel.resolved_database_url == "sqlite:///./local_test.db"

    s_default = Settings(database_path="")
    assert s_default.resolved_database_url == s_default.database_url
