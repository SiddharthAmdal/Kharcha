from __future__ import annotations

import io
import json
import logging
import re
import time
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sarvamai import SarvamAI

from backend.config import get_settings
from backend.dependencies import APIError
from backend.schemas.common import AccountType, Category, Recommendation, TransactionType
from backend.schemas.ingest import ExtractedReceiptData
from backend.services.pii_guard import scrub_pii

logger = logging.getLogger("kharcha.sarvam")

PRISM_TIMEOUT_SECONDS = 8
CHAT_TIMEOUT_SECONDS = 15
VISION_TOTAL_TIMEOUT_SECONDS = 15.0
VISION_POLL_INTERVAL_SECONDS = 0.5

PRISM_TYPE_CRITERIA: Dict[str, str] = {
    TransactionType.EXPENSE.value: "Regular purchase or spend on goods, food, transport, shopping, or services",
    TransactionType.INCOME.value: "Allowance, stipend, salary, pocket money, or incoming earnings credit",
    TransactionType.REFUND.value: "Merchant refund, cashback reversal, or returned order credit",
    TransactionType.TRANSFER.value: "Self-transfer between own bank accounts or wallets",
    TransactionType.ATM_WITHDRAWAL.value: "ATM cash withdrawal debiting bank account to receive physical cash",
    TransactionType.CASH_DEPOSIT.value: "Cash deposit into bank account via CDM or branch",
    TransactionType.BILL_PAYMENT.value: "Recurring bill payment for rent, hostel, mess, electricity, or mobile",
}

PRISM_CATEGORY_CRITERIA: Dict[str, str] = {
    Category.FOOD_DINING.value: "Food delivery (Swiggy, Zomato), restaurants, cafes, canteen, tea, snacks",
    Category.GROCERIES.value: "Groceries, Blinkit, Zepto, Instamart, kirana, milk, fruits, vegetables",
    Category.TRANSPORT.value: "Auto rickshaw, Uber, Ola, Rapido, Metro, bus, train, fuel, cab",
    Category.RENT_UTILITIES.value: "Hostel, PG rent, mess dues, electricity, Wi-Fi, Jio/Airtel mobile recharge",
    Category.ACADEMICS.value: "Books, stationery, xerox, printouts, college or course fees",
    Category.SHOPPING.value: "Clothing, shoes, apparel, personal care, general retail",
    Category.ENTERTAINMENT.value: "Movies, BookMyShow, gaming, outings, concerts",
    Category.ELECTRONICS.value: "Headphones, earphones, gadgets, phones, laptops, cables, accessories",
    Category.HEALTH.value: "Pharmacy, Apollo, medicines, doctor, clinic, gym",
    Category.SUBSCRIPTIONS.value: "Spotify, Netflix, YouTube Premium, Apple/Google cloud, SaaS subscriptions",
    Category.TRANSFER.value: "ATM withdrawal, cash deposit, internal self-transfer",
    Category.INCOME_ALLOWANCE.value: "Monthly allowance, stipend, salary, pocket money",
    Category.REFUND.value: "Refund or reversal credit",
    Category.OTHER.value: "Anything that does not clearly fit another category",
}

PRISM_PURCHASE_CRITERIA: Dict[str, str] = {
    Recommendation.BUY.value: "Comfortable purchase within safe_to_spend that leaves healthy daily cushion and does not threaten goals or emergency reserve",
    Recommendation.WAIT.value: "Purchase exceeds or nearly exhausts safe_to_spend, delays savings goals, or is a low-urgency want that benefits from a 48-hour cooling-off period",
    Recommendation.AVOID.value: "Purchase breaches emergency reserve or reserved bill commitments, or is severely unaffordable for the current allowance cycle",
}

# Deterministic keyword maps for zero-crash fallbacks (RULES.md §6)
_MERCHANT_CATEGORY_KEYWORDS: List[Tuple[Tuple[str, ...], Category, str]] = [
    (("swiggy",), Category.FOOD_DINING, "Swiggy"),
    (("zomato",), Category.FOOD_DINING, "Zomato"),
    (("third wave", "starbucks", "ccd", "cafe", "coffee", "chai", "tea", "canteen", "dosa", "biryani", "domino", "kfc", "mcdonald"), Category.FOOD_DINING, ""),
    (("blinkit", "zepto", "instamart", "bigbasket", "dmart", "kirana", "grocery", "supermarket"), Category.GROCERIES, ""),
    (("uber", "ola", "rapido", "metro", "bmrcl", "bmtc", "irctc", "auto", "redbus", "petrol", "fuel"), Category.TRANSPORT, ""),
    (("spotify", "netflix", "youtube", "prime", "hotstar", "apple.com", "icloud", "chatgpt", "subscription"), Category.SUBSCRIPTIONS, ""),
    (("jio", "airtel", "vi ", "vodafone", "bescom", "electricity", "wifi", "broadband", "hostel", "pg rent", "mess"), Category.RENT_UTILITIES, ""),
    (("book", "sapna", "xerox", "print", "stationery", "udemy", "coursera", "college"), Category.ACADEMICS, ""),
    (("amazon", "flipkart", "sony", "boat", "jbl", "headphone", "earphone", "laptop", "keyboard", "croma", "electronics"), Category.ELECTRONICS, ""),
    (("myntra", "ajio", "zudio", "nykaa", "meesho", "hoodie", "shoes", "decathlon"), Category.SHOPPING, ""),
    (("bookmyshow", "pvr", "inox", "cinema", "movie", "steam", "playstation"), Category.ENTERTAINMENT, ""),
    (("apollo", "pharmeasy", "1mg", "pharmacy", "medical", "clinic", "hospital", "gym"), Category.HEALTH, ""),
]


class SarvamService:
    """
    Centralized gateway for all Sarvam AI API calls in Kharcha.
    No other module may import sarvamai or call Sarvam endpoints directly.
    """

    def __init__(self) -> None:
        self._client: Optional[SarvamAI] = None

    def _get_client(self) -> Optional[SarvamAI]:
        settings = get_settings()
        if not settings.sarvam_configured:
            return None
        if self._client is None:
            self._client = SarvamAI(api_subscription_key=settings.sarvam_api_key.strip())
        return self._client

    @staticmethod
    def _extract_json_object(text: str) -> Optional[Dict[str, Any]]:
        if not text:
            return None
        cleaned = text.strip()
        # Strip markdown fences if present
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            parsed = json.loads(cleaned)
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            pass
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None

    @staticmethod
    def _fallback_clean_merchant(desc: str, txn_type: TransactionType) -> str:
        if txn_type == TransactionType.ATM_WITHDRAWAL:
            return "ATM Cash Withdrawal"
        if txn_type == TransactionType.CASH_DEPOSIT:
            return "Cash Deposit"
        text = re.sub(r"\[MASKED_[A-Z_]+\]", " ", desc, flags=re.IGNORECASE)
        text = re.sub(r"\b(UPI|IMPS|NEFT|RTGS|POS|ATM|WDL|ORDER|PAYMENT|PAY|REFUND|DR|CR)\b", " ", text, flags=re.IGNORECASE)
        text = re.sub(r"[/|_-]+", " ", text)
        text = re.sub(r"\b\d{4,}\b", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return "Bank Transaction"
        return " ".join(w.capitalize() for w in text.split()[:4])

    @staticmethod
    def _fallback_classify_row(row_type: str, amount: float, desc: str) -> Dict[str, Any]:
        lower = desc.lower()
        is_credit = row_type.upper() in {"CREDIT", "CR"}

        # 1. Determine transaction type
        if any(tok in lower for tok in ("atm", "cash-wdl", "cash wdl", "atm wdl", "atm-wdl")):
            txn_type = TransactionType.ATM_WITHDRAWAL
            category = Category.TRANSFER
            merchant = "ATM Cash Withdrawal"
            return {
                "type": txn_type,
                "category": category,
                "merchant": merchant,
                "confidence": 0.92,
                "fallback_used": True,
            }

        if any(tok in lower for tok in ("cash dep", "cdm", "cash-dep")):
            return {
                "type": TransactionType.CASH_DEPOSIT,
                "category": Category.TRANSFER,
                "merchant": "Cash Deposit",
                "confidence": 0.90,
                "fallback_used": True,
            }

        if is_credit and any(tok in lower for tok in ("refund", "reversal", "rev/", "cashback")):
            merchant = SarvamService._fallback_clean_merchant(desc, TransactionType.REFUND)
            if "refund" not in merchant.lower():
                merchant = f"{merchant} Refund".strip()
            return {
                "type": TransactionType.REFUND,
                "category": Category.REFUND,
                "merchant": merchant,
                "confidence": 0.90,
                "fallback_used": True,
            }

        if is_credit:
            return {
                "type": TransactionType.INCOME,
                "category": Category.INCOME_ALLOWANCE,
                "merchant": SarvamService._fallback_clean_merchant(desc, TransactionType.INCOME),
                "confidence": 0.85,
                "fallback_used": True,
            }

        # Debit: check bill payment vs expense + category
        txn_type = TransactionType.EXPENSE
        category = Category.OTHER
        matched_merchant = ""
        for keywords, cat, canonical in _MERCHANT_CATEGORY_KEYWORDS:
            if any(k in lower for k in keywords):
                category = cat
                matched_merchant = canonical
                break

        if any(tok in lower for tok in ("hostel", "pg rent", "mess bill", "mess dues", "electricity bill")):
            txn_type = TransactionType.BILL_PAYMENT
            category = Category.RENT_UTILITIES

        merchant = matched_merchant or SarvamService._fallback_clean_merchant(desc, txn_type)
        return {
            "type": txn_type,
            "category": category,
            "merchant": merchant,
            "confidence": 0.86 if category != Category.OTHER else 0.72,
            "fallback_used": True,
        }

    def _clean_merchant_with_105b(
        self,
        client: SarvamAI,
        desc: str,
        txn_type: TransactionType,
    ) -> Tuple[str, bool]:
        """Clean a raw banking narration into a human-friendly merchant name using sarvam-105b."""
        try:
            resp = client.chat.completions(
                model="sarvam-105b-conversations",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You clean Indian bank/UPI transaction narrations into concise, clean "
                            "merchant names in Roman English (2-4 words max). "
                            'Return strictly JSON: {"merchant": "<Clean Name>"}.'
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Transaction type: {txn_type.value}\nNarration: {desc}",
                    },
                ],
                reasoning_effort="low",
                max_tokens=1024,
                temperature=0.0,
                request_options={"timeout_in_seconds": CHAT_TIMEOUT_SECONDS},
            )
            content = resp.choices[0].message.content or ""
            parsed = self._extract_json_object(content)
            if parsed and isinstance(parsed.get("merchant"), str) and parsed["merchant"].strip():
                return parsed["merchant"].strip()[:120], False
        except Exception as exc:
            logger.warning("sarvam-105b merchant cleanup failed; using regex fallback (%s)", type(exc).__name__)
        return self._fallback_clean_merchant(desc, txn_type), True

    def classify_statement_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """
        Classify a redacted statement row ({date, type, amount, desc}):
          - sarvam-prism (8s timeout) -> transaction_type + category + calibrated confidence
          - sarvam-105b (15s timeout, reasoning_effort='low', max_tokens=512) -> merchant cleanup
          - Deterministic keyword/regex fallback if API unavailable or errors occur.
        """
        row_type = str(row.get("type", "DEBIT")).upper()
        amount = float(row.get("amount", 0.0))
        desc = str(row.get("desc", ""))
        txn_date = str(row.get("date", ""))

        client = self._get_client()
        if client is None:
            return self._fallback_classify_row(row_type, amount, desc)

        fallback_used = False
        txn_type: Optional[TransactionType] = None
        category: Optional[Category] = None
        confidence = 0.85

        try:
            prism_resp = client.decisions.create(
                model="sarvam-prism",
                state={
                    "date": txn_date,
                    "direction": row_type,
                    "amount_inr": amount,
                    "description": desc,
                },
                questions={
                    "transaction_type": {
                        "type": "choice",
                        "criteria": PRISM_TYPE_CRITERIA,
                    },
                    "category": {
                        "type": "choice",
                        "criteria": PRISM_CATEGORY_CRITERIA,
                    },
                },
                request_options={"timeout_in_seconds": PRISM_TIMEOUT_SECONDS},
            )
            type_ans = prism_resp.answers.get("transaction_type")
            cat_ans = prism_resp.answers.get("category")

            if type_ans and hasattr(type_ans, "choice"):
                txn_type = TransactionType(type_ans.choice)
                confidence = float(getattr(type_ans, "confidence", 0.85))
            if cat_ans and hasattr(cat_ans, "choice"):
                category = Category(cat_ans.choice)
                cat_conf = float(getattr(cat_ans, "confidence", confidence))
                confidence = (confidence + cat_conf) / 2.0
        except Exception as exc:
            logger.warning("sarvam-prism statement classification failed; using fallback (%s)", type(exc).__name__)
            return self._fallback_classify_row(row_type, amount, desc)

        if txn_type is None or category is None:
            return self._fallback_classify_row(row_type, amount, desc)

        # Financial sanity guardrails on direction vs classification
        lower = desc.lower()
        is_credit = row_type in {"CREDIT", "CR"}
        if any(tok in lower for tok in ("atm", "cash-wdl", "cash wdl")) and not is_credit:
            txn_type = TransactionType.ATM_WITHDRAWAL
        elif is_credit and txn_type in (TransactionType.EXPENSE, TransactionType.BILL_PAYMENT, TransactionType.ATM_WITHDRAWAL):
            txn_type = TransactionType.REFUND if "refund" in lower else TransactionType.INCOME
        elif not is_credit and txn_type in (TransactionType.INCOME, TransactionType.REFUND):
            txn_type = TransactionType.EXPENSE

        if txn_type in (TransactionType.ATM_WITHDRAWAL, TransactionType.CASH_DEPOSIT, TransactionType.TRANSFER):
            category = Category.TRANSFER
        elif txn_type == TransactionType.REFUND:
            category = Category.REFUND

        merchant, merchant_fallback = self._clean_merchant_with_105b(client, desc, txn_type)
        fallback_used = fallback_used or merchant_fallback

        return {
            "type": txn_type,
            "category": category,
            "merchant": merchant,
            "confidence": round(max(0.0, min(1.0, confidence)), 4),
            "fallback_used": fallback_used,
        }

    def _run_doc_ai_ocr(
        self,
        client: SarvamAI,
        file_bytes: bytes,
        filename: str,
        content_type: str,
    ) -> str:
        """
        Execute Sarvam Vision Document AI async job strictly in-memory:
          submit (doc_ai.parse) -> poll (doc_ai.get_status) -> fetch (doc_ai.get_results)
        Total timeout budget: 15 seconds.
        """
        deadline = time.monotonic() + VISION_TOTAL_TIMEOUT_SECONDS
        safe_filename = filename or "upload.png"
        safe_mime = content_type or "image/png"

        try:
            start_resp = client.doc_ai.parse(
                file=[(safe_filename, io.BytesIO(file_bytes), safe_mime)],
                language="en-IN",
                output_format="json",
                auto_orient=True,
                request_options={"timeout_in_seconds": 8},
            )
            job_id = start_resp.job_id
        except Exception as exc:
            logger.warning("Sarvam doc_ai.parse submission failed (%s)", type(exc).__name__)
            raise APIError(
                422,
                "OCR_EXTRACTION_FAILED",
                "Could not submit image to Sarvam Vision OCR. Please try a clearer screenshot or enter details manually.",
            ) from exc

        status_val = (start_resp.status or "").lower()
        while status_val not in {"completed", "partially_completed", "failed", "rejected"}:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                logger.warning("Sarvam doc_ai job timed out after %.1fs", VISION_TOTAL_TIMEOUT_SECONDS)
                raise APIError(
                    422,
                    "OCR_EXTRACTION_FAILED",
                    "Receipt/screenshot OCR timed out. Please retry or confirm the 2 fields manually.",
                )
            time.sleep(min(VISION_POLL_INTERVAL_SECONDS, remaining))
            try:
                status_resp = client.doc_ai.get_status(
                    job_id,
                    request_options={"timeout_in_seconds": max(2, int(remaining))},
                )
                status_val = (status_resp.status or "").lower()
            except Exception as exc:
                logger.warning("Sarvam doc_ai.get_status failed (%s)", type(exc).__name__)
                raise APIError(
                    422,
                    "OCR_EXTRACTION_FAILED",
                    "Could not check OCR status. Please retry or enter details manually.",
                ) from exc

        if status_val in {"failed", "rejected"}:
            raise APIError(
                422,
                "OCR_EXTRACTION_FAILED",
                "Image could not be read by OCR. Please upload a clearer UPI receipt or product screenshot.",
            )

        remaining = max(2, int(deadline - time.monotonic()))
        try:
            results = client.doc_ai.get_results(
                job_id,
                format="json",
                request_options={"timeout_in_seconds": remaining},
            )
        except Exception as exc:
            logger.warning("Sarvam doc_ai.get_results failed (%s)", type(exc).__name__)
            raise APIError(
                422,
                "OCR_EXTRACTION_FAILED",
                "Could not fetch OCR results. Please retry or enter details manually.",
            ) from exc

        blocks_out: List[str] = []
        documents = getattr(results, "documents", None) or []
        for doc in documents:
            pages = getattr(doc, "pages", None) or []
            for page in pages:
                blocks = getattr(page, "blocks", None) or []
                sorted_blocks = sorted(blocks, key=lambda b: getattr(b, "reading_order", 0) or 0)
                for block in sorted_blocks:
                    txt = (getattr(block, "text", None) or "").strip()
                    if txt:
                        blocks_out.append(txt)

        full_text = "\n".join(blocks_out).strip()
        if not full_text:
            raise APIError(
                422,
                "OCR_EXTRACTION_FAILED",
                "No readable text was found in the uploaded image.",
            )
        return full_text

    @staticmethod
    def _fallback_parse_ocr_text(redacted_text: str, today: date) -> Optional[Dict[str, Any]]:
        """Deterministic regex fallback to extract price & merchant/item name from OCR text."""
        # Look for INR amounts like ₹2,500.00, Rs. 210, INR 1,299
        amt_match = re.search(
            r"(?:₹|Rs\.?|INR)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)",
            redacted_text,
            flags=re.IGNORECASE,
        )
        if not amt_match:
            return None
        try:
            amount = float(amt_match.group(1).replace(",", ""))
        except ValueError:
            return None
        if amount <= 0:
            return None

        lines = [ln.strip() for ln in redacted_text.splitlines() if ln.strip()]
        merchant = "Scanned Item"
        paid_to = re.search(r"(?:paid to|to|merchant)\s*[:\-]?\s*([A-Za-z0-9 &'.-]{2,60})", redacted_text, flags=re.IGNORECASE)
        if paid_to:
            merchant = paid_to.group(1).strip()
        elif lines:
            merchant = lines[0][:80]

        lower = redacted_text.lower()
        account = AccountType.BANK if any(k in lower for k in ("upi", "gpay", "phonepe", "paytm", "paid to", "debited", "amazon", "flipkart")) else AccountType.CASH

        category = Category.OTHER
        for keywords, cat, _canonical in _MERCHANT_CATEGORY_KEYWORDS:
            if any(k in lower for k in keywords):
                category = cat
                break

        return {
            "date": today.isoformat(),
            "merchant": merchant,
            "amount": amount,
            "account": account.value,
            "type": TransactionType.EXPENSE.value,
            "category": category.value,
            "confidence": 0.72,
        }

    def _structure_ocr_with_105b(
        self,
        client: SarvamAI,
        redacted_text: str,
        today: date,
    ) -> Tuple[Optional[Dict[str, Any]], bool]:
        """
        Structure OCR text from EITHER a UPI/shop receipt OR an e-commerce product page screenshot
        (e.g., Amazon/Flipkart headphones listing) into canonical fields using sarvam-105b.
        """
        allowed_categories = ", ".join(c.value for c in Category)
        system_prompt = (
            "You extract structured financial fields from OCR text of Indian UPI payment screenshots, "
            "printed shop receipts, OR e-commerce product pages (Amazon, Flipkart, Myntra, etc.).\n"
            "- For UPI/shop receipts: extract the merchant/payee name as `merchant`, total paid as `amount`, "
            "payment date as `date` (YYYY-MM-DD, default to today if missing), and `account` ('bank' for UPI/card/online, 'cash' for cash receipt).\n"
            "- For e-commerce product screenshots: extract the product title as `merchant`, the current selling/deal price (not struck-through MRP) as `amount`, "
            "today's date as `date`, `account` as 'bank', and `type` as 'expense'.\n"
            f"- Choose `category` strictly from: [{allowed_categories}].\n"
            "- Return STRICTLY a single JSON object with keys: "
            '{"date": "YYYY-MM-DD", "merchant": "<string>", "amount": <float>, '
            '"account": "bank"|"cash", "type": "expense"|"refund"|"bill_payment", '
            '"category": "<enum>", "confidence": <0.0-1.0>}. '
            "If no valid price/amount can be identified, set amount to null."
        )
        try:
            resp = client.chat.completions(
                model="sarvam-105b-conversations",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": f"Today's date: {today.isoformat()}\n\nOCR text:\n{redacted_text[:3000]}",
                    },
                ],
                reasoning_effort="low",
                max_tokens=1024,
                temperature=0.0,
                request_options={"timeout_in_seconds": CHAT_TIMEOUT_SECONDS},
            )
            content = resp.choices[0].message.content or ""
            parsed = self._extract_json_object(content)
            if parsed and parsed.get("amount") is not None:
                return parsed, False
        except Exception as exc:
            logger.warning("sarvam-105b OCR structuring failed; trying regex fallback (%s)", type(exc).__name__)

        fallback = self._fallback_parse_ocr_text(redacted_text, today)
        return fallback, True

    def extract_receipt_image(
        self,
        file_bytes: bytes,
        filename: str,
        content_type: str,
        account_override: Optional[AccountType] = None,
    ) -> Tuple[ExtractedReceiptData, bool]:
        """
        In-memory receipt & product screenshot extraction pipeline:
          1. Sarvam Vision (doc_ai async job, <= 15s timeout)
          2. pii_guard.scrub_pii on OCR text -> raw_ocr_text_redacted
          3. sarvam-105b JSON structuring (with deterministic regex fallback)
          4. Raises 422 OCR_EXTRACTION_FAILED cleanly on any unreadable/unconfigured failure.
        """
        if not file_bytes:
            raise APIError(422, "OCR_EXTRACTION_FAILED", "Uploaded image file is empty.")

        client = self._get_client()
        if client is None:
            raise APIError(
                422,
                "OCR_EXTRACTION_FAILED",
                "Sarvam Vision OCR is not configured on this server. Please enter the amount and merchant manually.",
            )

        raw_ocr_text = self._run_doc_ai_ocr(client, file_bytes, filename, content_type)
        redacted_text = scrub_pii(raw_ocr_text)
        today = datetime.now(timezone.utc).date()

        structured, fallback_used = self._structure_ocr_with_105b(client, redacted_text, today)
        if not structured or not structured.get("amount"):
            raise APIError(
                422,
                "OCR_EXTRACTION_FAILED",
                "Could not extract a recognizable amount and merchant/item from the image. Please confirm manually.",
            )

        try:
            amount_val = float(str(structured["amount"]).replace(",", ""))
            if amount_val <= 0:
                raise ValueError("non-positive amount")
        except Exception as exc:
            raise APIError(
                422,
                "OCR_EXTRACTION_FAILED",
                "Extracted amount was invalid. Please enter the amount manually.",
            ) from exc

        raw_date = structured.get("date")
        try:
            parsed_date = date.fromisoformat(str(raw_date)[:10]) if raw_date else today
        except ValueError:
            parsed_date = today

        merchant = scrub_pii(str(structured.get("merchant") or "Scanned Merchant")).strip()[:160] or "Scanned Merchant"

        if account_override is not None:
            account_val = account_override
        else:
            raw_acc = str(structured.get("account") or "bank").lower()
            account_val = AccountType.CASH if raw_acc == "cash" else AccountType.BANK

        raw_type = str(structured.get("type") or TransactionType.EXPENSE.value).lower()
        try:
            txn_type = TransactionType(raw_type)
        except ValueError:
            txn_type = TransactionType.EXPENSE

        raw_cat = str(structured.get("category") or Category.OTHER.value).lower()
        try:
            category = Category(raw_cat)
        except ValueError:
            category = Category.OTHER

        try:
            confidence = max(0.0, min(1.0, float(structured.get("confidence", 0.85))))
        except Exception:
            confidence = 0.80

        extracted = ExtractedReceiptData(
            date=parsed_date,
            merchant=merchant,
            amount=round(amount_val, 2),
            account=account_val,
            type=txn_type,
            category=category,
            confidence=round(confidence, 4),
            raw_ocr_text_redacted=redacted_text[:1000],
        )
        return extracted, fallback_used

    @staticmethod
    def _normalize_verdict_probabilities(raw_probs: Dict[str, float]) -> Dict[str, float]:
        """Normalize BUY/WAIT/AVOID probabilities to 4 decimals summing strictly to 1.0."""
        keys = (Recommendation.BUY.value, Recommendation.WAIT.value, Recommendation.AVOID.value)
        vals = {k: max(0.0, float(raw_probs.get(k, 0.0))) for k in keys}
        total = sum(vals.values())
        if total <= 0.0:
            return {"BUY": 0.1, "WAIT": 0.7, "AVOID": 0.2}
        norm = {k: round(vals[k] / total, 4) for k in keys}
        # Adjust rounding drift on the highest-probability class so sum == 1.0 exactly
        top_key = max(keys, key=lambda k: norm[k])
        diff = round(1.0 - sum(norm.values()), 4)
        norm[top_key] = round(norm[top_key] + diff, 4)
        return norm

    @staticmethod
    def _fallback_purchase_probabilities(
        item: Dict[str, Any],
        affordability_math: Dict[str, Any],
    ) -> Tuple[Recommendation, Dict[str, float]]:
        amount = float(item["amount"])
        urgency = str(item.get("urgency", "low")).lower()
        safe_before = float(affordability_math["safe_to_spend_before"])
        touches_emergency = bool(affordability_math["touches_emergency_reserve"])
        exceeds_safe = bool(affordability_math["exceeds_safe_to_spend"])

        if touches_emergency:
            raw = {"BUY": 0.04, "WAIT": 0.24, "AVOID": 0.72}
            if urgency == "high":
                raw = {"BUY": 0.18, "WAIT": 0.48, "AVOID": 0.34}
        elif exceeds_safe:
            raw = {"BUY": 0.08, "WAIT": 0.68, "AVOID": 0.24}
            if urgency == "high":
                raw = {"BUY": 0.28, "WAIT": 0.54, "AVOID": 0.18}
        else:
            ratio = (amount / safe_before) if safe_before > 0 else 1.0
            if ratio <= 0.35:
                raw = {"BUY": 0.78, "WAIT": 0.17, "AVOID": 0.05}
            elif ratio <= 0.70:
                raw = {"BUY": 0.56, "WAIT": 0.34, "AVOID": 0.10}
            else:
                raw = {"BUY": 0.24, "WAIT": 0.58, "AVOID": 0.18}

        probs = SarvamService._normalize_verdict_probabilities(raw)
        rec = Recommendation(max(probs, key=lambda k: probs[k]))
        return rec, probs

    @staticmethod
    def _fallback_purchase_explanation(
        item: Dict[str, Any],
        affordability_math: Dict[str, Any],
        recommendation: Recommendation,
    ) -> Dict[str, str]:
        name = str(item["item_name"])
        amount = float(item["amount"])
        recorded_bal = float(affordability_math["recorded_account_balance"])
        total_avail = float(affordability_math["total_available_before"])
        safe_before = float(affordability_math["safe_to_spend_before"])
        safe_after = float(affordability_math["safe_to_spend_after"])
        shortfall = float(affordability_math["shortfall_beyond_safe"])
        goal_delay = float(affordability_math["delays_goal_pledge_by"])
        touches_emergency = bool(affordability_math["touches_emergency_reserve"])
        days_left = int(affordability_math["days_remaining_in_cycle"])
        per_day_after = float(affordability_math["safe_per_day_after"])

        if recommendation == Recommendation.AVOID or touches_emergency:
            headline = (
                f"Skip for now — ₹{amount:,.2f} exceeds your ₹{safe_before:,.2f} Safe-to-Spend "
                f"by ₹{shortfall:,.2f} and dips into your emergency reserve."
            )
            reasoning = (
                f"Although your account shows ₹{recorded_bal:,.2f} (₹{total_avail:,.2f} total available), "
                f"buying {name} for ₹{amount:,.2f} wipes out your ₹{safe_before:,.2f} Safe-to-Spend, "
                f"leaves ₹0.00/day for the next {days_left} days, and breaches your protected reserve."
            )
            suggested_action = (
                f"Park {name} in your 48-Hour Impulse Shield or wait {days_left} days for your next allowance cycle."
            )
        elif recommendation == Recommendation.WAIT:
            goal_note = (
                f" and eats ₹{goal_delay:,.2f} into your active savings goal pledge"
                if goal_delay > 0
                else ""
            )
            headline = (
                f"Hold off — ₹{amount:,.2f} leaves ₹{safe_after:,.2f} Safe-to-Spend{goal_note}."
            )
            reasoning = (
                f"Even though your account shows ₹{recorded_bal:,.2f} (₹{total_avail:,.2f} total available), "
                f"your true Safe-to-Spend is ₹{safe_before:,.2f}. Buying {name} today leaves "
                f"₹{per_day_after:,.2f}/day across the remaining {days_left} days"
                f"{f' and underfunds your goal pledge by ₹{goal_delay:,.2f}' if goal_delay > 0 else ''}."
            )
            suggested_action = (
                "Park this in your 48-Hour Impulse Shield to cool off before committing."
            )
        else:
            headline = (
                f"Looks affordable — ₹{amount:,.2f} fits within your ₹{safe_before:,.2f} Safe-to-Spend."
            )
            reasoning = (
                f"After buying {name} for ₹{amount:,.2f}, you still keep ₹{safe_after:,.2f} Safe-to-Spend "
                f"(₹{per_day_after:,.2f}/day for {days_left} days) with commitments, goals, and emergency reserve intact."
            )
            suggested_action = (
                "You can proceed if you genuinely need it, or still park it in the 48-Hour Shield to double-check."
            )

        return {
            "headline": headline,
            "reasoning": reasoning,
            "suggested_action": suggested_action,
        }

    def assess_purchase_decision(
        self,
        item: Dict[str, Any],
        affordability_math: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Day 3 Impulse Purchase Reasoning Engine:
          1. sarvam-prism (8s timeout) -> calibrated BUY/WAIT/AVOID probabilities summing to 1.0
          2. sarvam-105b (reasoning_effort='low', max_tokens=512, 15s timeout) -> grounded explanation
          3. Deterministic fallbacks (fallback_used=True) if any API call fails/times out.
        """
        client = self._get_client()
        if client is None:
            rec, probs = self._fallback_purchase_probabilities(item, affordability_math)
            expl = self._fallback_purchase_explanation(item, affordability_math, rec)
            return {
                "recommendation": rec,
                "probabilities": probs,
                "explanation": expl,
                "fallback_used": True,
            }

        fallback_used = False

        # 1. Calibrated decision probabilities via sarvam-prism
        try:
            prism_resp = client.decisions.create(
                model="sarvam-prism",
                state={
                    "item": item,
                    "affordability_math": affordability_math,
                },
                questions={
                    "verdict": {
                        "type": "choice",
                        "criteria": PRISM_PURCHASE_CRITERIA,
                    }
                },
                request_options={"timeout_in_seconds": PRISM_TIMEOUT_SECONDS},
            )
            verdict_ans = prism_resp.answers.get("verdict")
            raw_probs = getattr(verdict_ans, "probabilities", None) if verdict_ans else None
            if isinstance(raw_probs, dict) and raw_probs:
                probs = self._normalize_verdict_probabilities(raw_probs)
                choice_str = getattr(verdict_ans, "choice", None)
                rec = (
                    Recommendation(choice_str)
                    if choice_str in ("BUY", "WAIT", "AVOID")
                    else Recommendation(max(probs, key=lambda k: probs[k]))
                )
            else:
                rec, probs = self._fallback_purchase_probabilities(item, affordability_math)
                fallback_used = True
        except Exception as exc:
            logger.warning("sarvam-prism purchase assessment failed; using fallback (%s)", type(exc).__name__)
            rec, probs = self._fallback_purchase_probabilities(item, affordability_math)
            fallback_used = True

        # 2. Grounded plain-English explanation via sarvam-105b (strictly using affordability_math)
        explanation: Optional[Dict[str, str]] = None
        try:
            resp = client.chat.completions(
                model="sarvam-105b-conversations",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are Kharcha, an empathetic Indian personal spending coach. "
                            "Write a concise, grounded reality-check explanation for a prospective purchase "
                            "in clear Roman English.\n"
                            "STRICT RULES:\n"
                            "- Use ONLY the exact rupee figures provided in `affordability_math` and `item`. "
                            "NEVER invent or recalculate numbers.\n"
                            "- Return STRICTLY JSON with keys: "
                            '{"headline": "<1 punchy sentence>", "reasoning": "<2-3 sentences contrasting recorded balance vs safe_to_spend>", '
                            '"suggested_action": "<1 concrete next step>"}.'
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "recommendation": rec.value,
                                "probabilities": probs,
                                "item": item,
                                "affordability_math": affordability_math,
                            },
                            ensure_ascii=False,
                        ),
                    },
                ],
                reasoning_effort="low",
                max_tokens=1024,
                temperature=0.1,
                request_options={"timeout_in_seconds": CHAT_TIMEOUT_SECONDS},
            )
            content = resp.choices[0].message.content or ""
            parsed = self._extract_json_object(content)
            if (
                parsed
                and isinstance(parsed.get("headline"), str)
                and isinstance(parsed.get("reasoning"), str)
                and isinstance(parsed.get("suggested_action"), str)
                and parsed["headline"].strip()
                and parsed["reasoning"].strip()
            ):
                explanation = {
                    "headline": parsed["headline"].strip(),
                    "reasoning": parsed["reasoning"].strip(),
                    "suggested_action": parsed["suggested_action"].strip(),
                }
            else:
                fallback_used = True
        except Exception as exc:
            logger.warning("sarvam-105b purchase explanation failed; using grounded template (%s)", type(exc).__name__)
            fallback_used = True

        if explanation is None:
            explanation = self._fallback_purchase_explanation(item, affordability_math, rec)

        return {
            "recommendation": rec,
            "probabilities": probs,
            "explanation": explanation,
            "fallback_used": fallback_used,
        }


sarvam_service = SarvamService()
