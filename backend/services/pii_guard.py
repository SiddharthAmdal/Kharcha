from __future__ import annotations

import re
from typing import Iterable, List, Tuple

from backend.dependencies import APIError

# Strict Indian banking & personal PII patterns
PAN_REGEX = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
IFSC_REGEX = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
LONG_DIGITS_REGEX = re.compile(r"(?<!\d)\d{10,}(?!\d)")
EMAIL_REGEX = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
UPI_HANDLE_REGEX = re.compile(
    r"\b[A-Za-z0-9._-]{2,}@(?:ok[a-z]+|ybl|ibl|axl|paytm|upi|icici|hdfcbank|sbi|axisbank|kotak|apl|fbl|jupiteraxis)\b",
    re.IGNORECASE,
)


def detect_pii_violations(text: str) -> List[str]:
    """Return list of PII categories detected in a statement description."""
    if not text:
        return []
    violations: List[str] = []
    if PAN_REGEX.search(text):
        violations.append("PAN")
    if IFSC_REGEX.search(text):
        violations.append("IFSC")
    if EMAIL_REGEX.search(text):
        violations.append("EMAIL")
    if LONG_DIGITS_REGEX.search(text):
        violations.append("ACCOUNT_PHONE_OR_UTR_NUMBER")
    return violations


def assert_no_pii_in_rows(rows: Iterable[Tuple[int, str]]) -> None:
    """
    Defense-in-depth guard for POST /api/v1/ingest/statement.
    Accepts an iterable of (row_index, desc_text) and raises 422 PII_DETECTED
    without echoing the sensitive value back in logs or error responses.
    """
    for idx, desc in rows:
        violations = detect_pii_violations(desc)
        if violations:
            kinds = ", ".join(sorted(set(violations)))
            raise APIError(
                422,
                "PII_DETECTED",
                f"Unmasked sensitive identifier ({kinds}) detected in row {idx + 1}. "
                "Please redact PII in the browser Privacy Preview before submitting.",
            )


def scrub_pii(text: str) -> str:
    """
    Mask accidental PII from OCR text before returning raw_ocr_text_redacted.
    """
    if not text:
        return ""
    redacted = PAN_REGEX.sub("[REDACTED_PAN]", text)
    redacted = IFSC_REGEX.sub("[REDACTED_IFSC]", redacted)
    redacted = EMAIL_REGEX.sub("[REDACTED_EMAIL]", redacted)
    redacted = UPI_HANDLE_REGEX.sub("[REDACTED_UPI]", redacted)
    redacted = LONG_DIGITS_REGEX.sub("[REDACTED_NUM]", redacted)
    return redacted
