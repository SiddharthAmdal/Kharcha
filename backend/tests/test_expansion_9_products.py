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
from backend.services.sarvam_service import SUPPORTED_LANGUAGES, sarvam_service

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


def _make_fake_expansion_client(
    *,
    translate_fail: bool = False,
    dictate_fail: bool = False,
    roast_fail: bool = False,
    clone_convert_fail: bool = False,
) -> MagicMock:
    fake = MagicMock()

    # 1. Mayura translation
    if translate_fail:
        fake.text.translate.side_effect = TimeoutError("Mayura timeout")
    else:
        def _translate(**kwargs):
            target = kwargs["target_language_code"]
            return SimpleNamespace(
                translated_text=f"[{target}] {kwargs['input']}",
                source_language_code=kwargs["source_language_code"],
            )

        fake.text.translate.side_effect = _translate

    # 2. Sarvam Dictate (keyterm-aware)
    if dictate_fail:
        fake.dictate.transcribe.side_effect = TimeoutError("Dictate timeout")
    else:
        def _dictate(**kwargs):
            vocab = kwargs.get("vocabulary") or []
            words = [v["word"] if isinstance(v, dict) else str(v) for v in vocab]
            assert any("Coding Laptop Upgrade" in w for w in words)
            assert any("PG Hostel Rent Share" in w for w in words)
            return SimpleNamespace(
                transcript="Sale ends tonight and my PAN is ABCDE1234F, need it for Coding Laptop Upgrade",
                language_code="en-IN",
            )

        fake.dictate.transcribe.side_effect = _dictate

    # Saaras fallback STT
    fake.speech_to_text.transcribe.return_value = SimpleNamespace(
        transcript="Fallback Saaras transcript", language_code="en-IN"
    )

    # 3. Prism + 105b-conversations
    fake.decisions.create.return_value = SimpleNamespace(
        answers={
            "verdict": SimpleNamespace(
                choice="WAIT",
                confidence=0.70,
                probabilities={"BUY": 0.10, "WAIT": 0.70, "AVOID": 0.20},
            ),
            "updated_verdict": SimpleNamespace(
                choice="WAIT",
                confidence=0.65,
                probabilities={"BUY": 0.20, "WAIT": 0.65, "AVOID": 0.15},
            ),
            "justification_strength": SimpleNamespace(score=2.0, confidence=0.8),
        }
    )

    def _chat_v1(**kwargs):
        sys_txt = kwargs["messages"][0]["content"].lower()
        if "convince me first" in sys_txt:
            payload = {
                "detected_triggers": ["fomo_sale_urgency"],
                "coach_response": "Wait 48 hours before spending ₹2,500 on Sony Headphones.",
            }
        elif "authoritative" in kwargs["messages"][1]["content"].lower():
            payload = {
                "answer": "Your safe_to_spend is ₹2,250.00 right now.",
                "suggested_followups": ["How much did I spend on food?"],
            }
        else:
            payload = {
                "headline": "Hold off on ₹2,500 Sony Headphones.",
                "reasoning": "Your Safe-to-Spend is ₹2,250.00.",
                "suggested_action": "Park in 48-Hour Impulse Shield.",
            }
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
        )

    fake.chat.completions.side_effect = _chat_v1

    # 4. Token Factory completions_v2
    if roast_fail:
        fake.chat.completions_v2.side_effect = TimeoutError("Token Factory timeout")
    else:
        def _chat_v2(**kwargs):
            assert kwargs["model"] == "glm5.3-flash"
            payload = {
                "roast": "CA Audit: You have ₹7,450.00 total, but ₹3,700.00 is locked in bills — only ₹2,250.00 is Safe-to-Spend!",
                "actionable_cut": "Cut Swiggy & Zomato orders by ₹500 this week.",
            }
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
            )

        fake.chat.completions_v2.side_effect = _chat_v2

    # 5. Content Studio Voice Cloning
    fake.voice_cloning.create_voice.return_value = SimpleNamespace(
        status="ok",
        data={"voice_id": "vc_future_self_01"},
    )
    if clone_convert_fail:
        fake.voice_cloning.convert.side_effect = TimeoutError("Clone convert timeout")
    else:
        fake.voice_cloning.convert.return_value = SimpleNamespace(
            audio_b64="Q0xPTkVEX1ZPSUNFX1dBVg=="
        )

    # 6. Bulbul v4 Flash fallback TTS
    fake.text_to_speech.convert.return_value = SimpleNamespace(
        audios=["QlVMQlVMX1ZPSUNFX1dBVg=="]
    )

    return fake


def test_mayura_10_languages_and_fallback(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    # 1. GET /languages returns English + all 10 Indian languages
    langs_res = client.get("/api/v1/languages")
    assert langs_res.status_code == 200
    codes = [item["code"] for item in langs_res.json()["languages"]]
    expected = ["en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "mr-IN", "bn-IN", "gu-IN", "pa-IN", "od-IN"]
    assert codes == expected
    assert len(SUPPORTED_LANGUAGES) == 11

    # 2. PATCH /profile/language persists preferred_language
    upd = client.patch("/api/v1/profile/language", json={"preferred_language": "ta-IN"})
    assert upd.status_code == 200
    assert upd.json()["preferred_language"] == "ta-IN"
    assert client.get("/api/v1/profile").json()["preferred_language"] == "ta-IN"

    # Reject unsupported language
    bad = client.patch("/api/v1/profile/language", json={"preferred_language": "fr-FR"})
    assert bad.status_code == 422

    # 3. Assistant query automatically uses preferred_language='ta-IN' and translates via Mayura
    fake = _make_fake_expansion_client()
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake)

    q_res = client.post("/api/v1/assistant/query", json={"query": "What is my safe to spend?"})
    assert q_res.status_code == 200
    qb = q_res.json()
    assert qb["language_code"] == "ta-IN"
    assert qb["translation_fallback"] is False
    assert qb["answer"].startswith("[ta-IN]")

    # 4. Mayura failure degrades gracefully with translation_fallback=True
    fake_fail = _make_fake_expansion_client(translate_fail=True)
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_fail)
    q_fb = client.post(
        "/api/v1/assistant/query",
        json={"query": "What is my safe to spend?", "language_code": "kn-IN"},
    )
    assert q_fb.status_code == 200
    assert q_fb.json()["translation_fallback"] is True
    assert "₹2,250" in q_fb.json()["answer"]


def test_sarvam_dictate_keyterms_and_pii_scrub_on_override(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    fake = _make_fake_expansion_client()
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake)

    # Create assessment first
    asmt = client.post(
        "/api/v1/purchase/assess",
        json={"item_name": "Sony Headphones", "amount": 2500.0, "category": "electronics"},
    ).json()

    # Override via multipart audio -> triggers Dictate with SQLite goals/commitments/merchants keyterms + PII scrub
    res = client.post(
        f"/api/v1/purchase/{asmt['assessment_id']}/override",
        files={"audio": ("override.webm", b"WEBMFAKEAUDIO", "audio/webm")},
        data={"include_tts": "true"},
    )
    assert res.status_code == 200
    body = res.json()
    assert fake.dictate.transcribe.called
    assert "ABCDE1234F" not in body["user_transcript"]
    assert "[REDACTED_PAN]" in body["user_transcript"]
    assert "Coding Laptop Upgrade" in body["user_transcript"]


def test_token_factory_spending_roast_and_deterministic_fallback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    fake = _make_fake_expansion_client()
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake)

    res = client.post(
        "/api/v1/assistant/roast",
        json={"tone": "strict_ca", "language_code": "hi-IN", "include_tts": True},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["model_used"] == "glm5.3-flash"
    assert body["fallback_used"] is False
    assert body["language_code"] == "hi-IN"
    assert body["roast"].startswith("[hi-IN]")
    assert body["tts_available"] is True
    assert body["audio_base64"] is not None
    assert body["data_snapshot_used"]["safe_to_spend"] == 2250.0

    # Fallback when Token Factory times out
    fake_fail = _make_fake_expansion_client(roast_fail=True)
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_fail)
    res_fb = client.post("/api/v1/assistant/roast", json={"tone": "desi_mom"})
    assert res_fb.status_code == 200
    fb = res_fb.json()
    assert fb["fallback_used"] is True
    assert fb["model_used"] == "deterministic-fallback"
    assert "2,250.00" in fb["roast"]


def test_desi_mom_roast_uses_verified_female_bulbul_speaker(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    from typing import get_args
    from sarvamai.types import TextToSpeechSpeaker
    from backend.services.sarvam_service import DESI_MOM_TTS_SPEAKER

    # Verify the configured Desi Mom speaker is in sarvamai's official bulbul:v4-flash speaker allowlist
    valid_speakers = set()
    for arg in get_args(TextToSpeechSpeaker):
        valid_speakers.update(get_args(arg))
    assert DESI_MOM_TTS_SPEAKER in valid_speakers

    fake = _make_fake_expansion_client()
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake)

    # 1. Desi Mom persona uses the expressive female Bulbul v4 Flash speaker
    res_mom = client.post(
        "/api/v1/assistant/roast",
        json={"tone": "desi_mom", "language_code": "en-IN", "include_tts": True},
    )
    assert res_mom.status_code == 200
    assert res_mom.json()["tts_available"] is True
    mom_call = fake.text_to_speech.convert.call_args.kwargs
    assert mom_call["model"] == "bulbul:v4-flash"
    assert mom_call["speaker"] == DESI_MOM_TTS_SPEAKER

    # 2. Other personas (e.g. strict_ca) remain untouched on the default speaker
    fake.text_to_speech.convert.reset_mock()
    res_ca = client.post(
        "/api/v1/assistant/roast",
        json={"tone": "strict_ca", "language_code": "en-IN", "include_tts": True},
    )
    assert res_ca.status_code == 200
    ca_call = fake.text_to_speech.convert.call_args.kwargs
    assert ca_call["model"] == "bulbul:v4-flash"
    assert ca_call["speaker"] == "shubh_enhi_companion"


def test_content_studio_voice_clone_lifecycle_and_bulbul_fallback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    fake = _make_fake_expansion_client()
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake)

    # 1. Clone voice -> persisted on profile
    c_res = client.post(
        "/api/v1/voice/clone",
        files={"audio": ("mom_clip.wav", b"RIFFFAKEWAV", "audio/wav")},
        data={"name": "Mom Mode", "language_code": "en-IN"},
    )
    assert c_res.status_code == 200
    cb = c_res.json()
    assert cb["cloned"] is True
    assert cb["cloned_voice_id"] == "vc_future_self_01"
    assert client.get("/api/v1/profile").json()["cloned_voice_id"] == "vc_future_self_01"

    # 2. Purchase assess (WAIT verdict) automatically uses cloned voice for Impulse Shield warning
    a_res = client.post(
        "/api/v1/purchase/assess",
        json={"item_name": "Sony Headphones", "amount": 2500.0, "category": "electronics"},
    )
    assert a_res.status_code == 200
    ab = a_res.json()
    assert ab["tts_available"] is True
    assert ab["voice_source"] == "cloned_voice"
    assert ab["audio_base64"] == "Q0xPTkVEX1ZPSUNFX1dBVg=="

    # 3. If cloned voice synthesis fails, seamlessly falls back to Bulbul v4 Flash
    fake_clone_fail = _make_fake_expansion_client(clone_convert_fail=True)
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_clone_fail)
    a_fb = client.post(
        "/api/v1/purchase/assess",
        json={"item_name": "Sony Headphones", "amount": 2500.0, "category": "electronics"},
    )
    assert a_fb.status_code == 200
    assert a_fb.json()["tts_available"] is True
    assert a_fb.json()["voice_source"] == "bulbul"
    assert a_fb.json()["audio_base64"] == "QlVMQlVMX1ZPSUNFX1dBVg=="

    # 4. DELETE /voice/clone clears profile cloned_voice_id
    d_res = client.delete("/api/v1/voice/clone")
    assert d_res.status_code == 200
    assert d_res.json()["deleted"] is True
    assert client.get("/api/v1/profile").json()["cloned_voice_id"] is None
