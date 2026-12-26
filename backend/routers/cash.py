from __future__ import annotations

from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, Request, status
from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile as StarletteUploadFile

from backend.database import get_db
from backend.dependencies import APIError, get_session_id
from backend.schemas.cash import (
    CashCheckInConfirmRequest,
    CashCheckInConfirmResponse,
    CashCheckInParseRequest,
    CashCheckInParseResponse,
    ParsedCashItem,
)
from backend.schemas.common import (
    AccountType,
    TransactionSource,
    TransactionType,
    VerificationStatus,
)
from backend.services.finance_engine import (
    apply_cash_reconciliation,
    compute_financial_snapshot,
    record_transaction,
    serialize_transaction,
)
from backend.services.pii_guard import scrub_pii
from backend.services.sarvam_service import sarvam_service

router = APIRouter(prefix="/cash/checkin", tags=["Cash Check-In"])

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB


@router.post("/parse", response_model=CashCheckInParseResponse)
async def parse_cash_checkin(
    request: Request,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> CashCheckInParseResponse:
    """
    Read-only preview endpoint for Cash Check-In:
      - Accepts application/json (text) OR multipart/form-data (audio via Saaras v4 codemix in-memory, or text).
      - Parses cash expenses + optional actual_cash_on_hand / counted_cash_balance.
      - Computes projected cash balance & reconciliation delta WITHOUT mutating the database.
    """
    content_type = (request.headers.get("content-type") or "").lower()
    transcript = ""
    detected_language = "en-IN"
    ref_date: Optional[date] = None
    explicit_actual_cash: Optional[float] = None

    if "multipart/form-data" in content_type:
        form = await request.form()
        audio_field = form.get("audio") or form.get("file")
        text_field = form.get("text")

        if isinstance(audio_field, StarletteUploadFile):
            audio_bytes = await audio_field.read()
            if not audio_bytes:
                raise APIError(422, "VALIDATION_ERROR", "Uploaded audio file is empty.")
            if len(audio_bytes) > MAX_AUDIO_BYTES:
                raise APIError(422, "VALIDATION_ERROR", "Audio file exceeds maximum allowed size of 10 MB.")
            stt = sarvam_service.transcribe_audio(
                audio_bytes=audio_bytes,
                filename=audio_field.filename or "checkin.webm",
                content_type=audio_field.content_type or "audio/webm",
                mode="codemix",
            )
            transcript = stt["transcript"]
            detected_language = stt["detected_language"]
        elif isinstance(text_field, str) and text_field.strip():
            transcript = scrub_pii(text_field.strip())
            detected_language = "hi-en-codemix"
        else:
            raise APIError(422, "VALIDATION_ERROR", "Provide either an 'audio' file or 'text' in multipart form.")

        raw_ref = form.get("reference_date")
        if isinstance(raw_ref, str) and raw_ref.strip():
            try:
                ref_date = date.fromisoformat(raw_ref.strip()[:10])
            except ValueError as exc:
                raise APIError(422, "VALIDATION_ERROR", "Invalid reference_date; expected YYYY-MM-DD.") from exc

        raw_actual = form.get("actual_cash_on_hand") or form.get("counted_cash_balance")
        if isinstance(raw_actual, str) and raw_actual.strip():
            try:
                val = float(raw_actual.strip())
                if val < 0:
                    raise ValueError("negative")
                explicit_actual_cash = val
            except ValueError as exc:
                raise APIError(
                    422, "VALIDATION_ERROR", "actual_cash_on_hand must be a non-negative number."
                ) from exc
    else:
        try:
            body = await request.json()
        except Exception as exc:
            raise APIError(422, "VALIDATION_ERROR", "Request body must be valid JSON or multipart/form-data.") from exc

        try:
            payload = CashCheckInParseRequest.model_validate(body)
        except ValidationError as exc:
            first = exc.errors()[0] if exc.errors() else {}
            loc = ".".join(str(p) for p in first.get("loc", []))
            msg = f"Invalid field '{loc}': {first.get('msg', 'validation failed')}" if loc else "Validation error."
            raise APIError(422, "VALIDATION_ERROR", msg) from exc

        transcript = scrub_pii(payload.text.strip())
        detected_language = "hi-en-codemix"
        ref_date = payload.reference_date
        explicit_actual_cash = payload.actual_cash_on_hand

    snapshot = compute_financial_snapshot(db, session_id)
    current_cash = float(snapshot.cash_balance)

    parsed = sarvam_service.parse_cash_checkin(transcript, reference_date=ref_date)
    lower_tr = transcript.lower()
    explicit_date_cue = any(
        tok in lower_tr
        for tok in ("aaj", "today", "kal", "yesterday", "202", "dec", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov")
    )
    parsed_items = [
        ParsedCashItem(**{**item, "date_confirmed": bool(item.get("date_confirmed", explicit_date_cue))})
        for item in parsed["parsed_items"]
    ]

    total_spend_unrounded = sum(
        float(i.amount)
        for i in parsed_items
        if i.type in (TransactionType.EXPENSE, TransactionType.BILL_PAYMENT)
    )
    cash_spend_unrounded = sum(
        float(i.amount)
        for i in parsed_items
        if i.account == "cash" and i.type in (TransactionType.EXPENSE, TransactionType.BILL_PAYMENT)
    )
    cash_inflow_unrounded = sum(
        float(i.amount)
        for i in parsed_items
        if i.account == "cash" and i.type in (TransactionType.INCOME, TransactionType.REFUND)
    )
    projected_cash_unrounded = current_cash - cash_spend_unrounded + cash_inflow_unrounded

    actual_cash = (
        explicit_actual_cash
        if explicit_actual_cash is not None
        else parsed.get("detected_actual_cash_on_hand")
    )

    reconciliation_delta: Optional[float] = None
    reconciliation_note: Optional[str] = None
    if actual_cash is not None:
        delta = float(actual_cash) - projected_cash_unrounded
        reconciliation_delta = round(delta, 2)
        if abs(delta) >= 0.01:
            direction = "unattributed cash spend" if delta < 0 else "unlogged cash inflow"
            reconciliation_note = (
                f"Your wallet has ₹{actual_cash:,.2f} vs expected ₹{projected_cash_unrounded:,.2f}. "
                f"Confirming with ₹{actual_cash:,.2f} on hand will log an explicit ₹{abs(delta):,.2f} "
                f"{direction} adjustment (no silent reset)."
            )
        else:
            reconciliation_note = "Your physical wallet count matches the expected cash balance exactly."

    return CashCheckInParseResponse(
        transcript=transcript,
        detected_language=detected_language,
        current_cash_balance=round(current_cash, 2),
        parsed_items=parsed_items,
        total_parsed_spend=round(total_spend_unrounded, 2),
        projected_cash_after_items=round(projected_cash_unrounded, 2),
        detected_actual_cash_on_hand=round(float(actual_cash), 2) if actual_cash is not None else None,
        reconciliation_delta=reconciliation_delta,
        reconciliation_note=reconciliation_note,
        fallback_used=bool(parsed.get("fallback_used", False)),
    )


@router.post("/confirm", response_model=CashCheckInConfirmResponse, status_code=status.HTTP_201_CREATED)
def confirm_cash_checkin(
    payload: CashCheckInConfirmRequest,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> CashCheckInConfirmResponse:
    """
    Commit confirmed cash check-in items to the cash ledger (verification_status='user_estimated')
    and optionally write an explicit cash_reconciliation delta transaction (never silently resets cash_balance).
    """
    if not payload.items and payload.actual_cash_on_hand is None:
        raise APIError(
            422,
            "VALIDATION_ERROR",
            "Provide at least one cash item or an actual_cash_on_hand count to confirm.",
        )

    saved: List = []
    for item in payload.items:
        txn = record_transaction(
            db,
            session_id=session_id,
            txn_date=item.date,
            account=item.account,
            txn_type=item.type.value,
            category=item.category.value,
            amount=item.amount,
            merchant=item.merchant,
            raw_description=item.description,
            verification_status=VerificationStatus.USER_ESTIMATED.value,
            confidence=0.95,
            source=TransactionSource.CASH_CHECKIN.value,
            date_confirmed=item.date_confirmed,
            check_duplicate=False,
        )
        saved.append(txn)

    reconciliation_applied = False
    reconciliation_amount = 0.0
    if payload.actual_cash_on_hand is not None:
        recon_txn, delta = apply_cash_reconciliation(
            db,
            session_id=session_id,
            actual_cash_on_hand=payload.actual_cash_on_hand,
        )
        if recon_txn is not None:
            saved.append(recon_txn)
            reconciliation_applied = True
            reconciliation_amount = delta

    snapshot = compute_financial_snapshot(db, session_id)
    return CashCheckInConfirmResponse(
        saved_transactions=[serialize_transaction(t) for t in saved],
        reconciliation_applied=reconciliation_applied,
        reconciliation_amount=reconciliation_amount,
        snapshot=snapshot,
    )
