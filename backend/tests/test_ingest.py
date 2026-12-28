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
from backend.services.pii_guard import scrub_pii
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


def _make_fake_sarvam_client_for_statement() -> MagicMock:
    fake = MagicMock()

    def _decisions_create(model, state, questions, request_options=None):
        desc = str(state.get("description", "")).lower()
        if "atm" in desc:
            t_choice, c_choice = "atm_withdrawal", "transfer"
        elif "refund" in desc:
            t_choice, c_choice = "refund", "refund"
        elif "spotify" in desc:
            t_choice, c_choice = "expense", "subscriptions"
        elif "swiggy" in desc:
            t_choice, c_choice = "expense", "food_dining"
        else:
            t_choice, c_choice = "expense", "other"

        return SimpleNamespace(
            answers={
                "transaction_type": SimpleNamespace(choice=t_choice, confidence=0.96),
                "category": SimpleNamespace(choice=c_choice, confidence=0.94),
            }
        )

    def _chat_completions(model, messages, **kwargs):
        assert kwargs.get("reasoning_effort") == "low"
        assert kwargs.get("max_tokens", 0) >= 512
        user_msg = messages[-1]["content"].lower()
        if "swiggy" in user_msg:
            merchant = "Swiggy"
        elif "atm" in user_msg:
            merchant = "ATM Cash Withdrawal"
        elif "zomato" in user_msg:
            merchant = "Zomato Refund"
        elif "spotify" in user_msg:
            merchant = "Spotify India"
        else:
            merchant = "Merchant"
        content = json.dumps({"merchant": merchant})
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    fake.decisions.create.side_effect = _decisions_create
    fake.chat.completions.side_effect = _chat_completions
    return fake


def _make_fake_sarvam_client_for_ocr(ocr_text: str, structured_json: dict) -> MagicMock:
    fake = MagicMock()
    fake.doc_ai.parse.return_value = SimpleNamespace(job_id="job_test_01", status="pending")
    fake.doc_ai.get_status.return_value = SimpleNamespace(job_id="job_test_01", status="completed")
    fake.doc_ai.get_results.return_value = SimpleNamespace(
        documents=[
            SimpleNamespace(
                pages=[
                    SimpleNamespace(
                        blocks=[
                            SimpleNamespace(reading_order=1, text=ocr_text),
                        ]
                    )
                ]
            )
        ]
    )

    def _chat_completions(model, messages, **kwargs):
        assert kwargs.get("reasoning_effort") == "low"
        assert kwargs.get("max_tokens", 0) >= 512
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(structured_json)))]
        )

    fake.chat.completions.side_effect = _chat_completions
    return fake


def test_sample_statement_contract(client: TestClient):
    res = client.get("/api/v1/ingest/sample-statement")
    assert res.status_code == 200
    body = res.json()
    assert "source_label" in body
    assert len(body["redaction_summary"]["stripped_fields"]) >= 4
    assert body["redaction_summary"]["masked_tokens_count"] > 0
    assert len(body["rows"]) == 4
    for row in body["rows"]:
        assert set(row.keys()) == {"date", "type", "amount", "desc"}


def test_statement_rejects_multipart_raw_upload(client: TestClient):
    res = client.post(
        "/api/v1/ingest/statement",
        files={"file": ("hdfc_statement.csv", b"date,type,amount,desc\n2026-12-23,DEBIT,245,SWIGGY", "text/csv")},
    )
    assert res.status_code == 400
    body = res.json()
    assert body["error"] == "RAW_STATEMENT_REJECTED"
    assert "message" in body


@pytest.mark.parametrize(
    "bad_desc,secret_token",
    [
        ("UPI/SWIGGY/ABCDE1234F/ORDER", "ABCDE1234F"),
        ("NEFT/HDFC0001234/RENT", "HDFC0001234"),
        ("UPI/PAYMENT/123456789012/ORDER", "123456789012"),
        ("UPI/aarav.sharma@gmail.com/CAFE", "aarav.sharma@gmail.com"),
    ],
)
def test_statement_rejects_unmasked_pii(client: TestClient, bad_desc: str, secret_token: str):
    res = client.post(
        "/api/v1/ingest/statement",
        json={
            "source_label": "Leaky.csv",
            "rows": [
                {
                    "date": "2026-12-24",
                    "type": "DEBIT",
                    "amount": 250.0,
                    "desc": bad_desc,
                }
            ],
        },
    )
    assert res.status_code == 422
    body = res.json()
    assert body["error"] == "PII_DETECTED"
    # Never echo raw PII back in error messages
    assert secret_token not in body["message"]


def test_statement_ingest_imports_flags_duplicate_and_handles_atm_transfer(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    fake_client = _make_fake_sarvam_client_for_statement()
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_client)

    before_snap = client.get("/api/v1/dashboard").json()["snapshot"]

    sample = client.get("/api/v1/ingest/sample-statement").json()
    res = client.post(
        "/api/v1/ingest/statement",
        json={"source_label": sample["source_label"], "rows": sample["rows"]},
    )
    assert res.status_code == 201
    body = res.json()

    assert body["imported_count"] == 4
    assert body["duplicates_flagged_count"] == 1
    assert body["atm_transfers_detected"] == 1
    assert body["fallback_used"] is False

    # Verify duplicate Swiggy row is flagged and excluded
    swiggy_row = next(t for t in body["transactions"] if t["merchant"] == "Swiggy")
    assert swiggy_row["is_duplicate"] is True
    assert swiggy_row["verification_status"] == "needs_review"

    # Verify ATM row is atm_withdrawal (bank -> cash transfer)
    atm_row = next(t for t in body["transactions"] if t["type"] == "atm_withdrawal")
    assert atm_row["is_duplicate"] is False
    assert atm_row["category"] == "transfer"

    # Balance math check:
    # - Swiggy ₹245 duplicate -> ignored
    # - ATM ₹500 -> bank -500, cash +500 (spend unchanged)
    # - Zomato refund ₹120 -> bank +120, spend -120
    # - Spotify ₹199 -> bank -199, spend +199
    # Net bank change = -500 + 120 - 199 = -579.0
    # Net cash change = +500.0
    # Net total_available change = -79.0
    # Net spend change = +199 - 120 = +79.0
    after_snap = body["snapshot"]
    assert after_snap["bank_balance"] == round(before_snap["bank_balance"] - 579.0, 2)
    assert after_snap["cash_balance"] == round(before_snap["cash_balance"] + 500.0, 2)
    assert after_snap["total_available"] == round(before_snap["total_available"] - 79.0, 2)
    assert after_snap["total_spent_this_cycle"] == round(before_snap["total_spent_this_cycle"] + 79.0, 2)
    assert after_snap["safe_to_spend"] == round(before_snap["safe_to_spend"] - 79.0, 2)


def test_statement_ingest_uses_fallback_when_prism_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    failing_client = MagicMock()
    failing_client.decisions.create.side_effect = TimeoutError("Simulated Prism timeout")
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: failing_client)

    res = client.post(
        "/api/v1/ingest/statement",
        json={
            "source_label": "FallbackTest.csv",
            "rows": [
                {
                    "date": "2026-12-24",
                    "type": "DEBIT",
                    "amount": 350.0,
                    "desc": "ATM-CASH-WDL/BLR/[MASKED_CARD]",
                }
            ],
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["fallback_used"] is True
    assert body["atm_transfers_detected"] == 1
    assert body["transactions"][0]["type"] == "atm_withdrawal"


def test_receipt_ingest_upi_receipt_and_pii_scrubbing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    raw_ocr = (
        "Paid to Third Wave Coffee\n"
        "UPI ID: thirdwave@okaxis\n"
        "UTR: 435912345678\n"
        "PAN: ABCDE1234F\n"
        "Email: aarav@example.com\n"
        "Amount: ₹210.00\n"
        "Completed 25 Dec 2026"
    )
    fake_client = _make_fake_sarvam_client_for_ocr(
        ocr_text=raw_ocr,
        structured_json={
            "date": "2026-12-25",
            "merchant": "Third Wave Coffee",
            "amount": 210.0,
            "account": "bank",
            "type": "expense",
            "category": "food_dining",
            "confidence": 0.91,
        },
    )
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_client)

    before_snap = client.get("/api/v1/dashboard").json()["snapshot"]
    res = client.post(
        "/api/v1/ingest/receipt",
        files={"file": ("gpay_receipt.png", b"\x89PNG\r\n\x1a\nFAKEIMAGEBYTES", "image/png")},
        data={"auto_save": "true"},
    )
    assert res.status_code == 201
    body = res.json()

    assert body["fallback_used"] is False
    assert body["extracted"]["merchant"] == "Third Wave Coffee"
    assert body["extracted"]["amount"] == 210.0
    assert body["extracted"]["category"] == "food_dining"

    redacted = body["extracted"]["raw_ocr_text_redacted"]
    assert "435912345678" not in redacted
    assert "ABCDE1234F" not in redacted
    assert "thirdwave@okaxis" not in redacted
    assert "aarav@example.com" not in redacted
    assert "[REDACTED_PAN]" in redacted
    assert "[REDACTED_NUM]" in redacted

    assert body["saved_transaction"] is not None
    assert body["saved_transaction"]["source"] == "receipt_ocr"
    assert body["snapshot"]["bank_balance"] == round(before_snap["bank_balance"] - 210.0, 2)


def test_receipt_ingest_product_screenshot_preview_mode(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    raw_ocr = (
        "Amazon.in\n"
        "Sony WH-CH520 Wireless Bluetooth Headphones\n"
        "Deal Price: ₹2,500\n"
        "M.R.P.: ₹5,990 (58% off)\n"
        "FREE delivery Tomorrow"
    )
    fake_client = _make_fake_sarvam_client_for_ocr(
        ocr_text=raw_ocr,
        structured_json={
            "date": "2026-12-25",
            "merchant": "Sony WH-CH520 Wireless Headphones",
            "amount": 2500.0,
            "account": "bank",
            "type": "expense",
            "category": "electronics",
            "confidence": 0.94,
        },
    )
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: fake_client)

    before_snap = client.get("/api/v1/dashboard").json()["snapshot"]
    res = client.post(
        "/api/v1/ingest/receipt",
        files={"file": ("amazon_headphones.webp", b"RIFFFAKEWEBP", "image/webp")},
        data={"auto_save": "false"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["extracted"]["merchant"] == "Sony WH-CH520 Wireless Headphones"
    assert body["extracted"]["amount"] == 2500.0
    assert body["extracted"]["category"] == "electronics"
    assert body["saved_transaction"] is None
    assert body["snapshot"]["bank_balance"] == before_snap["bank_balance"]


def test_receipt_ingest_handles_ocr_failure_cleanly_with_422(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    failing_client = MagicMock()
    failing_client.doc_ai.parse.return_value = SimpleNamespace(job_id="job_fail_01", status="failed")
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: failing_client)

    res = client.post(
        "/api/v1/ingest/receipt",
        files={"file": ("blurry.jpg", b"\xff\xd8\xffFAKEJPG", "image/jpeg")},
    )
    assert res.status_code == 422
    body = res.json()
    assert body["error"] == "OCR_EXTRACTION_FAILED"
    assert "message" in body


def test_scrub_pii_helper_directly():
    sample = "Call 9876543210 PAN ABCDE1234F IFSC SBIN0001234 email test@domain.in upi user@ybl"
    cleaned = scrub_pii(sample)
    assert "9876543210" not in cleaned
    assert "ABCDE1234F" not in cleaned
    assert "SBIN0001234" not in cleaned
    assert "test@domain.in" not in cleaned
    assert "user@ybl" not in cleaned


def test_sample_statement_pii_scrub_and_ingest_regression(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    from backend.services.pii_guard import detect_pii_violations

    # 1. GET /api/v1/ingest/sample-statement returns 200 OK with zero unmasked PII
    sample_res = client.get("/api/v1/ingest/sample-statement")
    assert sample_res.status_code == 200
    sample_body = sample_res.json()
    assert len(sample_body["rows"]) >= 3
    for row in sample_body["rows"]:
        assert detect_pii_violations(row["desc"]) == []

    # 2. Sample statement lines containing dummy PAN, IFSC, and alpha-prefixed UTR (REF1234567890)
    #    must be scrubbed cleanly (including REF1234567890) and accepted by POST /api/v1/ingest/statement
    monkeypatch.setattr(sarvam_service, "_get_client", lambda: None)
    raw_rows = [
        {"date": "2026-12-25", "type": "DEBIT", "amount": 199.0, "desc": "UPI/SPOTIFY INDIA/ABCDE1234F/HDFC0001234/987654321012"},
        {"date": "2026-12-25", "type": "DEBIT", "amount": 340.0, "desc": "UPI/SWIGGY INSTAMART/PAN ABCDE1234F/UTR 445566778899"},
        {"date": "2026-12-25", "type": "CREDIT", "amount": 120.0, "desc": "UPI/ZOMATO REFUND/IFSC HDFC0001234/REF1234567890"},
    ]
    scrubbed_rows = [{**r, "desc": scrub_pii(r["desc"])} for r in raw_rows]
    for row in scrubbed_rows:
        assert "ABCDE1234F" not in row["desc"]
        assert "HDFC0001234" not in row["desc"]
        assert "1234567890" not in row["desc"]
        assert detect_pii_violations(row["desc"]) == []

    ingest_res = client.post(
        "/api/v1/ingest/statement",
        json={"source_label": "judge_sample_statement_redacted.csv", "rows": scrubbed_rows},
    )
    assert ingest_res.status_code == 201
    ingest_body = ingest_res.json()
    assert ingest_body["imported_count"] == 3
    assert len(ingest_body["transactions"]) == 3
    for txn in ingest_body["transactions"]:
        assert "ABCDE1234F" not in (txn.get("raw_description") or "")
        assert "HDFC0001234" not in (txn.get("raw_description") or "")
        assert "1234567890" not in (txn.get("raw_description") or "")
