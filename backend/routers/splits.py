from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, Request, status
from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile as StarletteUploadFile

from backend.database import get_db
from backend.dependencies import APIError, get_session_id
from backend.models import SplitEntry
from backend.schemas.splits import (
    ParsedSplitItem,
    SplitConfirmRequest,
    SplitConfirmResponse,
    SplitEntryResponse,
    SplitListResponse,
    SplitParseRequest,
    SplitParseResponse,
    SplitSettleResponse,
)
from backend.services.finance_engine import (
    compute_financial_snapshot,
    compute_splits_summary,
    compute_true_safe_after_splits,
    format_iso_utc,
)
from backend.services.pii_guard import scrub_pii
from backend.services.sarvam_service import sarvam_service

router = APIRouter(prefix="/splits", tags=["Udhaar & Splits"])

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB


def _serialize_split(entry: SplitEntry) -> SplitEntryResponse:
    return SplitEntryResponse(
        id=entry.id,
        person_name=entry.person_name,
        amount=round(float(entry.amount), 2),
        direction=entry.direction,  # type: ignore[arg-type]
        description=entry.description,
        settled=entry.settled,
        created_at=format_iso_utc(entry.created_at),
    )


@router.post("/parse", response_model=SplitParseResponse)
async def parse_splits(
    request: Request,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> SplitParseResponse:
    """
    Read-only Hinglish/English Udhaar & Split-the-Bill parser:
      - Accepts application/json ({text}) OR multipart/form-data (audio via Saaras v4 codemix in-memory, or text).
      - Scrubs PII via pii_guard.scrub_pii and extracts structured split entries without mutating SQLite.
    """
    _ = (session_id, db)
    content_type = (request.headers.get("content-type") or "").lower()
    transcript = ""
    detected_language = "hi-en-codemix"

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
                filename=audio_field.filename or "split.webm",
                content_type=audio_field.content_type or "audio/webm",
                mode="codemix",
            )
            transcript = stt["transcript"]
            detected_language = stt["detected_language"]
        elif isinstance(text_field, str) and text_field.strip():
            transcript = scrub_pii(text_field.strip())
        else:
            raise APIError(422, "VALIDATION_ERROR", "Provide either an 'audio' recording or 'text'.")
    else:
        try:
            body = await request.json()
        except Exception as exc:
            raise APIError(422, "VALIDATION_ERROR", "Request body must be valid JSON or multipart/form-data.") from exc

        try:
            payload = SplitParseRequest.model_validate(body)
        except ValidationError as exc:
            first = exc.errors()[0] if exc.errors() else {}
            loc = ".".join(str(p) for p in first.get("loc", []))
            msg = f"Invalid field '{loc}': {first.get('msg', 'validation failed')}" if loc else "Validation error."
            raise APIError(422, "VALIDATION_ERROR", msg) from exc

        transcript = scrub_pii(payload.text.strip())

    parsed = sarvam_service.parse_splits_text(transcript)
    return SplitParseResponse(
        transcript=transcript,
        detected_language=detected_language,
        parsed_splits=[ParsedSplitItem(**item) for item in parsed["parsed_splits"]],
        fallback_used=bool(parsed["fallback_used"]),
    )


@router.post("/confirm", response_model=SplitConfirmResponse, status_code=status.HTTP_201_CREATED)
def confirm_splits(
    payload: SplitConfirmRequest,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> SplitConfirmResponse:
    now = datetime.now(timezone.utc)
    saved: List[SplitEntry] = []
    for item in payload.items:
        row = SplitEntry(
            id=f"split_{uuid.uuid4().hex[:10]}",
            session_id=session_id,
            person_name=item.person_name.strip(),
            amount=float(item.amount),
            direction=item.direction,
            description=item.description.strip() if item.description else None,
            settled=False,
            created_at=now,
        )
        db.add(row)
        saved.append(row)
    db.commit()
    for row in saved:
        db.refresh(row)

    summary = compute_splits_summary(db, session_id)
    snap = compute_financial_snapshot(db, session_id)
    true_safe = round(compute_true_safe_after_splits(snap.safe_to_spend, summary), 2)

    return SplitConfirmResponse(
        saved_splits=[_serialize_split(r) for r in saved],
        total_owed_to_you=round(summary["total_owed_to_you"], 2),
        total_you_owe=round(summary["total_you_owe"], 2),
        net_split_balance=round(summary["net_split_balance"], 2),
        true_safe_to_spend_after_splits=true_safe,
        snapshot=snap,
    )


@router.get("", response_model=SplitListResponse)
def list_splits(
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> SplitListResponse:
    rows = (
        db.query(SplitEntry)
        .filter(SplitEntry.session_id == session_id)
        .order_by(SplitEntry.created_at.desc())
        .all()
    )
    open_rows = [_serialize_split(r) for r in rows if not r.settled]
    settled_rows = [_serialize_split(r) for r in rows if r.settled]
    summary = compute_splits_summary(db, session_id)
    snap = compute_financial_snapshot(db, session_id)
    true_safe = round(compute_true_safe_after_splits(snap.safe_to_spend, summary), 2)

    return SplitListResponse(
        total_owed_to_you=round(summary["total_owed_to_you"], 2),
        total_you_owe=round(summary["total_you_owe"], 2),
        net_split_balance=round(summary["net_split_balance"], 2),
        true_safe_to_spend_after_splits=true_safe,
        open_splits=open_rows,
        settled_splits=settled_rows,
    )


@router.patch("/{split_id}/settle", response_model=SplitSettleResponse)
def settle_split(
    split_id: str,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> SplitSettleResponse:
    row = (
        db.query(SplitEntry)
        .filter(SplitEntry.id == split_id, SplitEntry.session_id == session_id)
        .first()
    )
    if row is None:
        raise APIError(404, "NOT_FOUND", f"Split entry '{split_id}' not found.")

    row.settled = True
    db.commit()
    db.refresh(row)

    summary = compute_splits_summary(db, session_id)
    snap = compute_financial_snapshot(db, session_id)
    true_safe = round(compute_true_safe_after_splits(snap.safe_to_spend, summary), 2)

    return SplitSettleResponse(
        split=_serialize_split(row),
        total_owed_to_you=round(summary["total_owed_to_you"], 2),
        total_you_owe=round(summary["total_you_owe"], 2),
        net_split_balance=round(summary["net_split_balance"], 2),
        true_safe_to_spend_after_splits=true_safe,
        snapshot=snap,
    )
