from __future__ import annotations

import calendar
from datetime import date, datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import APIError, get_session_id
from backend.schemas.common import (
    AccountType,
    TransactionSource,
    TransactionType,
    VerificationStatus,
)
from backend.schemas.ingest import (
    ReceiptIngestResponse,
    RedactedStatementRow,
    RedactionSummary,
    SampleStatementResponse,
    StatementIngestRequest,
    StatementIngestResponse,
)
from backend.services.finance_engine import (
    compute_financial_snapshot,
    find_duplicate_transaction,
    record_transaction,
    serialize_transaction,
)
from backend.services.pii_guard import assert_no_pii_in_rows
from backend.services.sarvam_service import sarvam_service

router = APIRouter(prefix="/ingest", tags=["Ingestion"])

ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
ALLOWED_PDF_TYPES = {"application/pdf"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB (images + PDF bank statements)


def _sample_date(day_of_month: int) -> date:
    today = datetime.now(timezone.utc).date()
    max_day = calendar.monthrange(today.year, today.month)[1]
    capped = min(day_of_month, today.day, max_day)
    return date(today.year, today.month, max(1, capped))


@router.get("/sample-statement", response_model=SampleStatementResponse)
def get_sample_statement() -> SampleStatementResponse:
    """
    Returns realistic pre-redacted 4-field student bank statement rows for 1-click demo testing:
      - 1 Swiggy debit matching seeded Swiggy transaction (triggers duplicate flag)
      - 1 ATM withdrawal (bank -> cash transfer, excluded from spend)
      - 1 Zomato refund credit
      - 1 Spotify India subscription debit
    """
    rows = [
        RedactedStatementRow(
            date=_sample_date(23),
            type="DEBIT",
            amount=245.0,
            desc="UPI/SWIGGY/[MASKED_ID]/ORDER",
        ),
        RedactedStatementRow(
            date=_sample_date(23),
            type="DEBIT",
            amount=500.0,
            desc="ATM-CASH-WDL/BLR/[MASKED_CARD]",
        ),
        RedactedStatementRow(
            date=_sample_date(24),
            type="CREDIT",
            amount=120.0,
            desc="UPI/REFUND/ZOMATO/[MASKED_ID]",
        ),
        RedactedStatementRow(
            date=_sample_date(24),
            type="DEBIT",
            amount=199.0,
            desc="UPI/SPOTIFY INDIA/[MASKED_ID]",
        ),
    ]
    return SampleStatementResponse(
        source_label="Sample Student Savings A/C (Browser-Redacted Demo)",
        redaction_summary=RedactionSummary(
            stripped_fields=[
                "account_holder_name",
                "account_number",
                "ifsc",
                "utr_reference",
                "running_balance",
            ],
            masked_tokens_count=14,
        ),
        rows=rows,
    )


@router.post("/statement", response_model=StatementIngestResponse, status_code=status.HTTP_201_CREATED)
async def ingest_redacted_statement(
    request: Request,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> StatementIngestResponse:
    """
    Strictly accepts application/json containing browser-redacted 4-field rows ({date, type, amount, desc}).
    Rejects multipart/form-data or raw file uploads with 400 RAW_STATEMENT_REJECTED.
    Rejects unmasked PII with 422 PII_DETECTED.
    """
    content_type = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in content_type or "application/json" not in content_type:
        raise APIError(
            400,
            "RAW_STATEMENT_REJECTED",
            "Raw bank statement file uploads are rejected for privacy. "
            "Redact statements locally in the browser and send only anonymized 4-field JSON rows.",
        )

    try:
        raw_body = await request.json()
    except Exception as exc:
        raise APIError(422, "VALIDATION_ERROR", "Request body must be valid JSON.") from exc

    try:
        payload = StatementIngestRequest.model_validate(raw_body)
    except ValidationError as exc:
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(p) for p in first.get("loc", []))
        msg = f"Invalid field '{loc}': {first.get('msg', 'validation failed')}" if loc else "Invalid statement payload."
        raise APIError(422, "VALIDATION_ERROR", msg) from exc

    # Secondary defense-in-depth PII guard
    assert_no_pii_in_rows((idx, row.desc) for idx, row in enumerate(payload.rows))

    saved_txns = []
    duplicates_flagged = 0
    needs_review_count = 0
    atm_transfers_detected = 0
    any_fallback = False

    for row in payload.rows:
        classified = sarvam_service.classify_statement_row(row.model_dump())
        any_fallback = any_fallback or bool(classified["fallback_used"])
        txn_type: TransactionType = classified["type"]
        confidence = float(classified["confidence"])

        initial_status = (
            VerificationStatus.HIGH_CONFIDENCE.value
            if confidence >= 0.85
            else VerificationStatus.NEEDS_REVIEW.value
        )

        txn = record_transaction(
            db,
            session_id=session_id,
            txn_date=row.date,
            account=AccountType.BANK.value,
            txn_type=txn_type.value,
            category=classified["category"].value,
            amount=row.amount,
            merchant=classified["merchant"],
            raw_description=row.desc,
            verification_status=initial_status,
            confidence=confidence,
            source=TransactionSource.STATEMENT.value,
            check_duplicate=True,
        )
        saved_txns.append(txn)

        if txn.is_duplicate:
            duplicates_flagged += 1
        if txn.verification_status == VerificationStatus.NEEDS_REVIEW.value:
            needs_review_count += 1
        if txn.type == TransactionType.ATM_WITHDRAWAL.value and not txn.is_duplicate:
            atm_transfers_detected += 1

    snapshot = compute_financial_snapshot(db, session_id)
    return StatementIngestResponse(
        imported_count=len(saved_txns),
        duplicates_flagged_count=duplicates_flagged,
        needs_review_count=needs_review_count,
        atm_transfers_detected=atm_transfers_detected,
        fallback_used=any_fallback,
        transactions=[serialize_transaction(t) for t in saved_txns],
        snapshot=snapshot,
    )


@router.post("/receipt", response_model=ReceiptIngestResponse, status_code=status.HTTP_201_CREATED)
async def ingest_receipt_image(
    file: UploadFile = File(...),
    account: Optional[AccountType] = Form(default=None),
    auto_save: bool = Form(default=True),
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> ReceiptIngestResponse:
    """
    In-memory UPI screenshot, shop receipt, product screenshot, OR PDF bank statement extraction
    using Sarvam Document AI. File bytes are never persisted to disk.
    """
    mime = (file.content_type or "").lower()
    filename = file.filename or "upload"
    is_pdf = mime in ALLOWED_PDF_TYPES or filename.lower().endswith(".pdf")

    if not is_pdf and mime not in ALLOWED_IMAGE_TYPES:
        raise APIError(
            422,
            "VALIDATION_ERROR",
            f"Unsupported file type '{mime or 'unknown'}'. Allowed: PDF, PNG, JPEG, WEBP.",
        )

    file_bytes = await file.read()
    if not file_bytes:
        raise APIError(422, "VALIDATION_ERROR", "Uploaded file is empty.")
    if len(file_bytes) > MAX_IMAGE_BYTES:
        raise APIError(422, "VALIDATION_ERROR", "File exceeds maximum allowed size of 10 MB.")

    if is_pdf:
        extracted_items, fallback_used = sarvam_service.extract_pdf_bank_statement(
            file_bytes=file_bytes,
            filename=filename,
        )
        saved_txns = []
        any_dup = False
        first_dup_id: Optional[str] = None
        for item in extracted_items:
            dup_match = find_duplicate_transaction(
                db,
                session_id=session_id,
                txn_date=item.date,
                amount=item.amount,
                account=item.account.value,
                merchant=item.merchant,
                raw_description=item.raw_ocr_text_redacted,
            )
            if dup_match is not None:
                any_dup = True
                if first_dup_id is None:
                    first_dup_id = dup_match.id
            if auto_save:
                initial_status = (
                    VerificationStatus.HIGH_CONFIDENCE.value
                    if item.confidence >= 0.85
                    else VerificationStatus.NEEDS_REVIEW.value
                )
                saved = record_transaction(
                    db,
                    session_id=session_id,
                    txn_date=item.date,
                    account=item.account.value,
                    txn_type=item.type.value,
                    category=item.category.value,
                    amount=item.amount,
                    merchant=item.merchant,
                    raw_description=item.raw_ocr_text_redacted[:500],
                    verification_status=initial_status,
                    confidence=item.confidence,
                    source=TransactionSource.STATEMENT.value,
                    date_confirmed=item.date_confirmed,
                    check_duplicate=True,
                )
                saved_txns.append(serialize_transaction(saved))

        snapshot = compute_financial_snapshot(db, session_id)
        return ReceiptIngestResponse(
            extracted=extracted_items[0],
            extracted_items=extracted_items,
            is_pdf_statement=True,
            is_suspected_duplicate=any_dup,
            duplicate_of_id=first_dup_id,
            saved_transaction=saved_txns[0] if saved_txns else None,
            saved_transactions=saved_txns,
            snapshot=snapshot,
            fallback_used=fallback_used,
        )

    extracted, fallback_used = sarvam_service.extract_receipt_image(
        file_bytes=file_bytes,
        filename=filename,
        content_type=mime,
        account_override=account,
    )

    dup_match = find_duplicate_transaction(
        db,
        session_id=session_id,
        txn_date=extracted.date,
        amount=extracted.amount,
        account=extracted.account.value,
        merchant=extracted.merchant,
        raw_description=extracted.raw_ocr_text_redacted,
    )

    saved_txn_resp = None
    if auto_save:
        initial_status = (
            VerificationStatus.HIGH_CONFIDENCE.value
            if extracted.confidence >= 0.85
            else VerificationStatus.NEEDS_REVIEW.value
        )
        saved_txn = record_transaction(
            db,
            session_id=session_id,
            txn_date=extracted.date,
            account=extracted.account.value,
            txn_type=extracted.type.value,
            category=extracted.category.value,
            amount=extracted.amount,
            merchant=extracted.merchant,
            raw_description=extracted.raw_ocr_text_redacted[:500],
            verification_status=initial_status,
            confidence=extracted.confidence,
            source=TransactionSource.RECEIPT_OCR.value,
            date_confirmed=extracted.date_confirmed,
            check_duplicate=True,
        )
        saved_txn_resp = serialize_transaction(saved_txn)

    snapshot = compute_financial_snapshot(db, session_id)
    return ReceiptIngestResponse(
        extracted=extracted,
        extracted_items=[extracted],
        is_pdf_statement=False,
        is_suspected_duplicate=dup_match is not None,
        duplicate_of_id=dup_match.id if dup_match else None,
        saved_transaction=saved_txn_resp,
        saved_transactions=[saved_txn_resp] if saved_txn_resp else [],
        snapshot=snapshot,
        fallback_used=fallback_used,
    )
