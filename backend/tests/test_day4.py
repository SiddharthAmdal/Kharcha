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
from backend.models import PurchaseOverride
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


def _make_fake_day4_client(
    *,
    stt_transcript: str = "Kal shaam ko auto mein 120 gaya aur chai samosa pe 80 kharch hua, abhi wallet mein 600 bacha hai",
    stt_lang: str = "hi-IN",
    tts_fail: bool = False,
) -> MagicMock:
    fake = MagicMock()

    def _stt_transcribe(**kwargs):
        assert kwargs.get("model") == "saaras:v4"
        assert kwargs.get("mode") == "codemix"
        return SimpleNamespace(transcript=stt_transcript, language_code=stt_lang)

    fake.speech_to_text.transcribe.side_effect = _stt_transcribe

    if tts_fail:
        fake.text_to_speech.convert.side_effect = TimeoutError("Simulated Bulbul TTS timeout")
    else:
        def _tts_convert(**kwargs):
            assert kwargs.get("model") == "bulbul:v4-flash"
            assert kwargs.get("language_code") in ("en-IN", "hi-IN")
            assert kwargs.get("speaker")
            return SimpleNamespace(audios=["UklGRiQAAABXQVZFZm10IBAAAAABAAEA"])

        fake.text_to_speech.convert.side_effect = _tts_convert

    def _decisions_create(model, state, questions, request_options=None):
        if "updated_verdict" in questions:
            return SimpleNamespace(
                answers={
                    "updated_verdict": SimpleNamespace(
                        choice="WAIT",
                        confidence=0.635,
                        probabilities={"BUY": 0.215, "WAIT": 0.635, "AVOID": 0.150},
                    ),
                    "justification_strength": SimpleNamespace(score=1.68, confidence=0.8),
                }
            )
        return SimpleNamespace(
            answers={
                "verdict": SimpleNamespace(
                    choice="WAIT",
                    confidence=0.674,
                    probabilities={"BUY": 0.082, "WAIT": 0.674, "AVOID": 0.244},
                )
            }
        )

    fake.decisions.create.side_effect = _decisions_create

    def _chat_completions(model, messages, **kwargs):
        assert model == "sarvam-105b-conversations"
        assert kwargs.get("reasoning_effort") == "low"
        assert kwargs.get("max_tokens", 0) >= 512
        sys_text = messages[0]["content"].lower()
        if "physical wallet cash" in sys_text:
            payload = {
                "items": [
                    {
                        "date": "2026-12-24",
                        "type": "expense",
                        "account": "cash",
                        "category": "transport",
                        "amount": 120.0,
                        "merchant": "Auto Ride",
                        "description": "auto mein 120",
                        "confidence": 0.95,
                    },
                    {
                        "date": "2026-12-24",
                        "type": "expense",
                        "account": "cash",
                        "category": "food_dining",
                        "amount": 80.0,
                        "merchant": "Chai & Samosa",
                        "description": "chai samosa pe 80",
                        "confidence": 0.93,
                    },
                ],
                "detected_actual_cash_on_hand": 600.0,
            }
        elif "convince me first" in sys_text:
            payload = {
                "detected_triggers": ["fomo_sale_urgency", "partial_replacement_need"],
                "coach_response": (
                    "A broken earphone is frustrating, but spending ₹2,500 right now still leaves "
                    "you with ₹0 Safe-to-Spend for 7 days. Park it in the 48-Hour Impulse Shield first."
                ),
            }
        elif "authoritative" in messages[1]["content"].lower():
            payload = {
                "answer": (
                    "You can safely spend ₹2,250.00 this week across the remaining 7 days. "
                    "Your bank and cash total ₹7,450.00, with ₹3,700.00 reserved for PG rent & mess, "
                    "₹1,000.00 for your emergency reserve, and ₹500.00 for your Laptop goal."
                ),
                "suggested_followups": [
                    "Where did most of my money go this month?",
                    "How much have I saved in my 48-Hour Impulse Shield?",
                ],
            }
        else:
            payload = {
                "headline": "Hold off on the Sony Headphones.",
                "reasoning": "Buying for ₹2,500 exceeds your Safe-to-Spend.",
                "suggested_action": "Park in 48-Hour Impulse Shield.",
            }
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
        )

    fake.chat.completions.side_effect = _chat_completions
    return fake


def test_cash_checkin_parse_text_and_voice_read_only_then_confirm_reconciliation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    fake_client = _make_fake_day4_client()
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_client)

    before_snap = client.get("/api/v1/dashboard").json()["snapshot"]
    assert before_snap["cash_balance"] == 850.0

    # 1. Text JSON parse (read-only preview)
    parse_text = client.post(
        "/api/v1/cash/checkin/parse",
        json={
            "text": "Kal shaam ko auto mein 120 gaya aur chai samosa pe 80 kharch hua, abhi wallet mein 600 bacha hai",
            "reference_date": "2026-12-25",
        },
    )
    assert parse_text.status_code == 200
    pt = parse_text.json()
    assert pt["fallback_used"] is False
    assert pt["current_cash_balance"] == 850.0
    assert len(pt["parsed_items"]) == 2
    assert pt["total_parsed_spend"] == 200.0
    assert pt["projected_cash_after_items"] == 650.0
    assert pt["detected_actual_cash_on_hand"] == 600.0
    assert pt["reconciliation_delta"] == -50.0
    assert "explicit" in pt["reconciliation_note"].lower()

    # 2. Voice multipart parse via Saaras v4 (also read-only)
    parse_voice = client.post(
        "/api/v1/cash/checkin/parse",
        files={"audio": ("checkin.webm", b"WEBMFAKEAUDIO", "audio/webm")},
        data={"reference_date": "2026-12-25"},
    )
    assert parse_voice.status_code == 200
    pv = parse_voice.json()
    assert pv["reconciliation_delta"] == -50.0
    assert pv["projected_cash_after_items"] == 650.0

    # Verify DB is 100% untouched after both /parse calls
    mid_snap = client.get("/api/v1/dashboard").json()["snapshot"]
    assert mid_snap["cash_balance"] == before_snap["cash_balance"]
    assert mid_snap["safe_to_spend"] == before_snap["safe_to_spend"]

    # 3. Confirm items + actual_cash_on_hand=600.0 -> logs 2 items + explicit ₹50 reconciliation expense
    confirm = client.post(
        "/api/v1/cash/checkin/confirm",
        json={
            "items": [
                {
                    "date": "2026-12-24",
                    "type": "expense",
                    "category": "transport",
                    "amount": 120.0,
                    "merchant": "Auto Ride",
                    "description": "Auto to campus",
                },
                {
                    "date": "2026-12-24",
                    "type": "expense",
                    "category": "food_dining",
                    "amount": 80.0,
                    "merchant": "Chai & Samosa",
                    "description": "Evening snacks",
                },
            ],
            "actual_cash_on_hand": 600.0,
        },
    )
    assert confirm.status_code == 201
    cb = confirm.json()
    assert cb["reconciliation_applied"] is True
    assert cb["reconciliation_amount"] == -50.0
    assert len(cb["saved_transactions"]) == 3
    recon = cb["saved_transactions"][-1]
    assert recon["category"] == "cash_reconciliation"
    assert recon["amount"] == 50.0
    assert recon["verification_status"] == "user_estimated"
    assert cb["snapshot"]["cash_balance"] == 600.0
    assert cb["snapshot"]["safe_to_spend"] == 2000.0


def test_purchase_override_text_voice_404_and_timeout_fallback(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    fake_client = _make_fake_day4_client(
        stt_transcript="Yaar sale khatam ho jayegi tonight and my old earphones stopped working"
    )
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_client)

    # First create a purchase assessment
    assess = client.post(
        "/api/v1/purchase/assess",
        json={"item_name": "Sony WH-CH520 Wireless Headphones", "amount": 2500.0, "category": "electronics"},
    ).json()
    asmt_id = assess["assessment_id"]

    # 1. Text JSON override with TTS
    res_text = client.post(
        f"/api/v1/purchase/{asmt_id}/override",
        json={"reason_text": "Sale ends tonight and my old earphones broke", "include_tts": True},
    )
    assert res_text.status_code == 200
    rt = res_text.json()
    assert rt["assessment_id"] == asmt_id
    assert rt["fallback_used"] is False
    assert rt["tts_available"] is True
    assert rt["audio_base64"] is not None
    assert rt["audio_mime_type"] == "audio/wav"
    assert round(sum(rt["excuse_evaluation"]["updated_probabilities"].values()), 4) == 1.0
    assert rt["excuse_evaluation"]["gate_outcome"] == "COOLDOWN_RECOMMENDED"

    # 2. Voice multipart override via Saaras v4
    res_voice = client.post(
        f"/api/v1/purchase/{asmt_id}/override",
        files={"audio": ("excuse.webm", b"WEBMFAKEVOICE", "audio/webm")},
        data={"include_tts": "true"},
    )
    assert res_voice.status_code == 200
    rv = res_voice.json()
    assert "earphones stopped working" in rv["user_transcript"]
    assert rv["tts_available"] is True

    # Verify overrides persisted in DB against assessment_id
    persisted = db_session.query(PurchaseOverride).filter(PurchaseOverride.assessment_id == asmt_id).all()
    assert len(persisted) == 2

    # 3. 404 on invalid assessment_id
    res_404 = client.post(
        "/api/v1/purchase/asmt_does_not_exist/override",
        json={"reason_text": "Need it now"},
    )
    assert res_404.status_code == 404
    assert res_404.json()["error"] == "NOT_FOUND"

    # 4. Clean fallback when Sarvam times out
    failing = MagicMock()
    failing.decisions.create.side_effect = TimeoutError("Prism timeout")
    failing.text_to_speech.convert.side_effect = TimeoutError("Bulbul timeout")
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: failing)

    res_fb = client.post(
        f"/api/v1/purchase/{asmt_id}/override",
        json={"reason_text": "Sale ends tonight!", "include_tts": True},
    )
    assert res_fb.status_code == 200
    rfb = res_fb.json()
    assert rfb["fallback_used"] is True
    assert rfb["tts_available"] is False
    assert rfb["audio_base64"] is None
    assert round(sum(rfb["excuse_evaluation"]["updated_probabilities"].values()), 4) == 1.0


def test_assistant_query_and_voice_sql_grounding_pii_scrub_and_tts_fallback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    # 1. Text query grounded in live SQLite snapshot
    fake_client = _make_fake_day4_client(
        stt_transcript="Is hafte safely kitna kharch kar sakta hoon? My PAN is ABCDE1234F and phone 9876543210",
        stt_lang="hi-IN",
        tts_fail=False,
    )
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_client)

    q_res = client.post(
        "/api/v1/assistant/query",
        json={
            "query": "How much can I safely spend this week?",
            "conversation_history": [
                {"role": "user", "content": "Did my ATM withdrawal count as spending?"},
                {"role": "assistant", "content": "No, ATM withdrawals are bank-to-cash transfers."},
            ],
            "include_tts": False,
        },
    )
    assert q_res.status_code == 200
    qb = q_res.json()
    assert qb["fallback_used"] is False
    assert qb["tts_available"] is False
    assert qb["audio_base64"] is None
    assert qb["data_snapshot_used"]["safe_to_spend"] == 2250.0
    assert qb["data_snapshot_used"]["total_available"] == 7450.0
    assert qb["data_snapshot_used"]["reserved_commitments"] == 3700.0
    assert len(qb["suggested_followups"]) >= 2

    # 2. Voice query: verifies PII scrubbing in STT transcript AND graceful TTS fallback (200 OK with audio_base64=None)
    fake_tts_fail = _make_fake_day4_client(
        stt_transcript="Is hafte safely kitna kharch kar sakta hoon? My PAN is ABCDE1234F and phone 9876543210",
        stt_lang="hi-IN",
        tts_fail=True,
    )
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_tts_fail)

    v_res = client.post(
        "/api/v1/assistant/voice",
        files={"audio": ("query.webm", b"WEBMFAKEQUERY", "audio/webm")},
    )
    assert v_res.status_code == 200
    vb = v_res.json()
    assert "ABCDE1234F" not in vb["transcript"]
    assert "9876543210" not in vb["transcript"]
    assert "[REDACTED_PAN]" in vb["transcript"]
    assert "[REDACTED_NUM]" in vb["transcript"]
    assert vb["answer"]  # Full grounded text answer still returned
    assert vb["audio_base64"] is None  # Graceful TTS degradation
    assert vb["tts_available"] is False
    assert vb["data_snapshot_used"]["safe_to_spend"] == 2250.0
