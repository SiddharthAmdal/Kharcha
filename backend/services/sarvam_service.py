from __future__ import annotations

import io
import json
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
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
STT_TIMEOUT_SECONDS = 15
TTS_TIMEOUT_SECONDS = 12
TRANSLATE_TIMEOUT_SECONDS = 10
CLONE_TIMEOUT_SECONDS = 15
VISION_TOTAL_TIMEOUT_SECONDS = 15.0
VISION_POLL_INTERVAL_SECONDS = 0.5
DEFAULT_TTS_SPEAKER = "shubh_enhi_companion"
MAX_TTS_CHARS = 2500
MAX_TRANSLATE_CHUNK_CHARS = 950

SUPPORTED_LANGUAGES: Dict[str, Dict[str, str]] = {
    "en-IN": {"code": "en-IN", "name": "English (India)", "native_name": "English"},
    "hi-IN": {"code": "hi-IN", "name": "Hindi", "native_name": "हिन्दी"},
    "ta-IN": {"code": "ta-IN", "name": "Tamil", "native_name": "தமிழ்"},
    "te-IN": {"code": "te-IN", "name": "Telugu", "native_name": "తెలుగు"},
    "kn-IN": {"code": "kn-IN", "name": "Kannada", "native_name": "ಕನ್ನಡ"},
    "ml-IN": {"code": "ml-IN", "name": "Malayalam", "native_name": "മലയാളം"},
    "mr-IN": {"code": "mr-IN", "name": "Marathi", "native_name": "मराठी"},
    "bn-IN": {"code": "bn-IN", "name": "Bengali", "native_name": "বাংলা"},
    "gu-IN": {"code": "gu-IN", "name": "Gujarati", "native_name": "ગુજરાતી"},
    "pa-IN": {"code": "pa-IN", "name": "Punjabi", "native_name": "ਪੰਜਾਬੀ"},
    "od-IN": {"code": "od-IN", "name": "Odia", "native_name": "ଓଡ଼ିଆ"},
}

LANGUAGE_TTS_SPEAKER_MAP: Dict[str, str] = {
    "en-IN": "shubh_enhi_companion",
    "hi-IN": "shubh_enhi_companion",
    "bn-IN": "arnab_bn_conversation",
    "gu-IN": "bhavik_gu_conversation",
    "kn-IN": "chaitra_kn_conversation",
    "ml-IN": "anagha_ml_companion",
    "mr-IN": "ishita_mr_conversational",
    "od-IN": "debasish_or_narration",
    "pa-IN": "anand_pa_conversation",
    "ta-IN": "gokul_ta_narration",
    "te-IN": "kavitha_te_conversation",
}

# Verified expressive female bulbul:v4-flash speaker for the Desi Mom roast persona
DESI_MOM_TTS_SPEAKER = "ishita_enhi_customer_expressive"
DESI_MOM_SPEAKER_BY_LANG: Dict[str, str] = {
    "en-IN": DESI_MOM_TTS_SPEAKER,
    "hi-IN": DESI_MOM_TTS_SPEAKER,
    "bn-IN": "roopa_bn_conversational",
    "gu-IN": "pooja_gu_conversational",
    "kn-IN": "chaitra_kn_conversation",
    "ml-IN": "anagha_ml_companion",
    "mr-IN": "ishita_mr_conversational",
    "te-IN": "kavitha_te_conversation",
}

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
        date_confirmed = False
        try:
            if raw_date and str(raw_date).strip():
                parsed_date = date.fromisoformat(str(raw_date)[:10])
                # Confirm date if OCR text contained any recognizable date cue
                date_confirmed = bool(
                    re.search(r"\b(\d{1,2}[-/ ]\w{3,9}|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})\b", redacted_text, re.IGNORECASE)
                    or structured.get("date_explicit", True)
                )
            else:
                parsed_date = today
        except ValueError:
            parsed_date = today
            date_confirmed = False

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
            date_confirmed=date_confirmed,
            raw_ocr_text_redacted=redacted_text[:1000],
        )
        return extracted, fallback_used

    _PDF_META_NOISE_RE = re.compile(
        r"\b(Length|Width|Height|BitsPerComponent|FlateDecode|ColorSpace|DeviceRGB|DeviceGray|"
        r"MediaBox|CropBox|Resources|XObject|ExtGState|FontDescriptor|Subtype|Catalog|"
        r"Type|Pages|Parent|Kids|Count|Filter|DecodeParms|Predictor|Columns|Colors|"
        r"endobj|endstream|stream|startxref|xref|trailer|ObjStm|Producer|Creator|CreationDate|"
        r"ModDate|Linearized|ImageB|ImageC|ImageI|ProcSet|ASCIIHexDecode|DCTDecode)\b",
        re.IGNORECASE,
    )

    @staticmethod
    def _fallback_parse_pdf_statement_text(raw_text: str, today: date) -> List[ExtractedReceiptData]:
        """Pure-Python fallback parser for PDF bank statement text/table lines (hardened against PDF metadata)."""
        redacted = scrub_pii(raw_text)
        items: List[ExtractedReceiptData] = []
        line_pattern = re.compile(
            r"(?P<date>\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})?\s*"
            r"(?P<desc>[A-Za-z][A-Za-z0-9 &/.,_-]{2,80}?)\s+"
            r"(?:₹|Rs\.?|INR)?\s*(?P<amount>[0-9][0-9,]*(?:\.[0-9]{1,2})?)\b"
        )
        for line in redacted.splitlines():
            ln = line.strip()
            if not ln or len(ln) < 5:
                continue
            # Reject raw PDF object syntax / metadata noise (e.g., /Length 4096, /BitsPerComponent 8)
            if ln.startswith(("%PDF-", "<<", ">>", "/")) or SarvamService._PDF_META_NOISE_RE.search(ln):
                continue
            if re.search(r"\b\d+\s+\d+\s+(obj|R)\b", ln):
                continue
            m = line_pattern.search(ln)
            if not m:
                continue
            desc = m.group("desc").strip()
            if SarvamService._PDF_META_NOISE_RE.search(desc) or len(re.sub(r"[^A-Za-z]", "", desc)) < 3:
                continue
            try:
                amt = float(m.group("amount").replace(",", ""))
            except ValueError:
                continue
            if amt <= 0 or amt > 10_000_000:
                continue

            raw_d = m.group("date")
            parsed_d = today
            d_conf = False
            if raw_d:
                for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%m-%y", "%d/%m/%y"):
                    try:
                        parsed_d = datetime.strptime(raw_d, fmt).date()
                        d_conf = True
                        break
                    except ValueError:
                        continue

            fb_class = SarvamService._fallback_classify_row("DEBIT", amt, desc)
            items.append(
                ExtractedReceiptData(
                    date=parsed_d,
                    merchant=fb_class["merchant"],
                    amount=round(amt, 2),
                    account=AccountType.BANK,
                    type=fb_class["type"],
                    category=fb_class["category"],
                    confidence=0.78,
                    date_confirmed=d_conf,
                    raw_ocr_text_redacted=ln[:300],
                )
            )
            if len(items) >= 50:
                break
        return items

    def extract_pdf_bank_statement(
        self,
        file_bytes: bytes,
        filename: str = "statement.pdf",
    ) -> Tuple[List[ExtractedReceiptData], bool]:
        """
        Extract multiple bank transactions from a PDF bank statement via Sarvam Document AI
        strictly in-memory (BytesIO), scrub PII, and structure rows via sarvam-105b-conversations.
        Falls back cleanly to text/table regex parsing if Document AI times out or is unavailable.
        """
        if not file_bytes:
            raise APIError(422, "OCR_EXTRACTION_FAILED", "Uploaded PDF file is empty.")

        today = datetime.now(timezone.utc).date()
        client = self._get_client()
        raw_text = ""
        fallback_used = False

        if client is not None:
            try:
                raw_text = self._run_doc_ai_ocr(client, file_bytes, filename or "statement.pdf", "application/pdf")
            except APIError:
                fallback_used = True
        else:
            fallback_used = True

        # Fallback: extract readable UTF-8/latin text streams directly from PDF bytes (skipping PDF metadata lines)
        if not raw_text:
            decoded = file_bytes.decode("latin-1", errors="ignore")
            candidate_lines = [
                ln.strip()
                for ln in re.findall(r"[A-Za-z0-9₹.,:/@\- ]{8,}", decoded)
                if not SarvamService._PDF_META_NOISE_RE.search(ln)
                and not ln.strip().startswith(("%PDF-", "/"))
                and not re.search(r"\b\d+\s+\d+\s+(obj|R)\b", ln)
            ]
            raw_text = "\n".join(candidate_lines)[:8000]

        redacted_text = scrub_pii(raw_text)
        if not redacted_text.strip():
            raise APIError(
                422,
                "OCR_EXTRACTION_FAILED",
                "We couldn't read clear transactions from this PDF (it may be scanned, encrypted, or corrupted). Try a clearer bank statement PDF, a UPI screenshot, or the 1-click Sample Statement.",
            )

        if client is not None and not fallback_used:
            allowed_categories = ", ".join(c.value for c in Category)
            system_prompt = (
                "You extract a list of bank statement transactions from OCR text of an Indian bank statement PDF.\n"
                "- Return STRICTLY JSON:\n"
                '{"transactions": [{"date": "YYYY-MM-DD" or null, "merchant": "<clean 2-4 words>", '
                '"amount": <float>, "type": "expense"|"income"|"refund"|"atm_withdrawal"|"cash_deposit"|"bill_payment", '
                f'"category": "<one of {allowed_categories}>", "confidence": <0.0-1.0>}}]}}.\n'
                "- Ignore headers, account numbers, opening/closing balance summary lines, and running balance columns.\n"
                "- Keep all merchant names in clean Roman English."
            )
            try:
                resp = client.chat.completions(
                    model="sarvam-105b-conversations",
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": f"Today: {today.isoformat()}\n\nPDF OCR text:\n{redacted_text[:6000]}"},
                    ],
                    reasoning_effort="low",
                    max_tokens=1024,
                    temperature=0.0,
                    request_options={"timeout_in_seconds": CHAT_TIMEOUT_SECONDS},
                )
                parsed = self._extract_json_object(resp.choices[0].message.content or "")
                if parsed and isinstance(parsed.get("transactions"), list):
                    extracted_rows: List[ExtractedReceiptData] = []
                    for row in parsed["transactions"][:50]:
                        if not isinstance(row, dict):
                            continue
                        try:
                            amt = float(str(row.get("amount", 0)).replace(",", ""))
                        except ValueError:
                            continue
                        if amt <= 0:
                            continue
                        raw_d = row.get("date")
                        d_conf = False
                        parsed_d = today
                        if raw_d:
                            try:
                                parsed_d = date.fromisoformat(str(raw_d)[:10])
                                d_conf = True
                            except ValueError:
                                parsed_d = today
                        try:
                            t_val = TransactionType(str(row.get("type") or "expense").lower())
                        except ValueError:
                            t_val = TransactionType.EXPENSE
                        try:
                            c_val = Category(str(row.get("category") or "other").lower())
                        except ValueError:
                            c_val = Category.OTHER
                        extracted_rows.append(
                            ExtractedReceiptData(
                                date=parsed_d,
                                merchant=scrub_pii(str(row.get("merchant") or "Bank Transaction")).strip()[:160],
                                amount=round(amt, 2),
                                account=AccountType.BANK,
                                type=t_val,
                                category=c_val,
                                confidence=round(max(0.0, min(1.0, float(row.get("confidence", 0.9)))), 4),
                                date_confirmed=d_conf,
                                raw_ocr_text_redacted=redacted_text[:400],
                            )
                        )
                    if extracted_rows:
                        return extracted_rows, False
            except Exception as exc:
                logger.warning("sarvam-105b-conversations PDF structuring failed; using regex fallback (%s)", type(exc).__name__)
                fallback_used = True

        fb_rows = self._fallback_parse_pdf_statement_text(redacted_text, today)
        if not fb_rows:
            raise APIError(
                422,
                "OCR_EXTRACTION_FAILED",
                "Could not identify transaction rows in this PDF statement.",
            )
        return fb_rows, True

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

    # ------------------------------------------------------------------
    # Day 4: Voice (Saaras v4 STT, Bulbul v4 Flash TTS) & Conversational
    # ------------------------------------------------------------------

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        filename: str = "voice.webm",
        content_type: str = "audio/webm",
        language_code: Optional[str] = None,
        mode: str = "codemix",
    ) -> Dict[str, Any]:
        """
        Transcribe in-memory audio bytes using Saaras v4 (codemix mode for Hinglish/Indian English).
        Always scrubs PII from transcript before returning. Raises 503 STT_UNAVAILABLE cleanly on failure.
        """
        if not audio_bytes:
            raise APIError(422, "VALIDATION_ERROR", "Uploaded audio file is empty.")

        client = self._get_client()
        if client is None:
            raise APIError(
                503,
                "STT_UNAVAILABLE",
                "Voice transcription is currently unavailable. Please type your message instead.",
            )

        safe_name = filename or "voice.webm"
        safe_mime = content_type or "audio/webm"
        try:
            resp = client.speech_to_text.transcribe(
                file=(safe_name, io.BytesIO(audio_bytes), safe_mime),
                model="saaras:v4",
                mode=mode,
                language_code=language_code or "unknown",
                request_options={"timeout_in_seconds": STT_TIMEOUT_SECONDS},
            )
            raw_transcript = (getattr(resp, "transcript", None) or "").strip()
            detected_lang = getattr(resp, "language_code", None) or "hi-en-codemix"
        except Exception as exc:
            logger.warning("Saaras v4 STT failed (%s)", type(exc).__name__)
            raise APIError(
                503,
                "STT_UNAVAILABLE",
                "Voice transcription service timed out or failed. Please type your message instead.",
            ) from exc

        cleaned_transcript = scrub_pii(raw_transcript).strip()
        if not cleaned_transcript:
            raise APIError(
                422,
                "VALIDATION_ERROR",
                "Could not detect speech in the audio clip. Please speak clearly or type your message.",
            )

        return {
            "transcript": cleaned_transcript,
            "detected_language": detected_lang,
        }

    @staticmethod
    def _humanize_for_tts(text: str) -> str:
        """
        Convert raw snake_case identifiers (e.g. safe_to_spend, total_available) into
        plain words with spaces so Bulbul / cloned TTS never reads 'underscore' aloud.
        """
        cleaned = (text or "").strip()
        if not cleaned:
            return ""
        cleaned = re.sub(
            r"\b([a-zA-Z0-9]+(?:_[a-zA-Z0-9]+)+)\b",
            lambda m: m.group(1).replace("_", " "),
            cleaned,
        )
        cleaned = cleaned.replace("`", "")
        return cleaned

    def synthesize_speech(
        self,
        text: str,
        language_code: str = "en-IN",
        speaker: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Synthesize concise spoken response using Bulbul v4 Flash (12s timeout).
        Degrades gracefully to audio_base64=None, tts_available=False on any failure (never 500s).
        """
        clean_text = self._humanize_for_tts(text)
        if not clean_text:
            return {
                "audio_base64": None,
                "audio_mime_type": None,
                "tts_available": False,
                "fallback_used": True,
            }

        client = self._get_client()
        if client is None:
            return {
                "audio_base64": None,
                "audio_mime_type": None,
                "tts_available": False,
                "fallback_used": True,
            }

        lang = language_code if language_code in SUPPORTED_LANGUAGES else "en-IN"
        chosen_speaker = speaker or LANGUAGE_TTS_SPEAKER_MAP.get(lang, DEFAULT_TTS_SPEAKER)
        spoken_text = clean_text[:MAX_TTS_CHARS]

        try:
            resp = client.text_to_speech.convert(
                text=spoken_text,
                language_code=lang,
                speaker=chosen_speaker,
                model="bulbul:v4-flash",
                output_audio_codec="wav",
                request_options={"timeout_in_seconds": TTS_TIMEOUT_SECONDS},
            )
            audios = getattr(resp, "audios", None) or []
            if audios and isinstance(audios[0], str) and audios[0].strip():
                return {
                    "audio_base64": audios[0].strip(),
                    "audio_mime_type": "audio/wav",
                    "tts_available": True,
                    "fallback_used": False,
                }
        except Exception as exc:
            logger.warning("Bulbul v4 Flash TTS failed; returning text-only response (%s)", type(exc).__name__)

        return {
            "audio_base64": None,
            "audio_mime_type": None,
            "tts_available": False,
            "fallback_used": True,
        }

    @staticmethod
    def _fallback_parse_cash_checkin(text: str, ref_date: date) -> Dict[str, Any]:
        """Deterministic Hinglish/English regex parser for multi-item cash check-in."""
        lower = text.lower()
        item_date = ref_date - timedelta(days=1) if ("kal" in lower or "yesterday" in lower) else ref_date

        # Detect physical cash-on-hand count (e.g. "wallet mein 600 bacha hai" / "have 600 left")
        actual_cash: Optional[float] = None
        wallet_patterns = [
            r"(?:wallet|pocket|purse|haath|hand|cash)\s+(?:mein|me|m|has|have|is)?\s*(?:abhi\s*)?(?:₹|rs\.?\s*)?([0-9]+(?:\.[0-9]{1,2})?)\s*(?:bacha|bache|left|remaining|hai|h)?",
            r"(?:abhi|currently|left with)\s*(?:₹|rs\.?\s*)?([0-9]+(?:\.[0-9]{1,2})?)\s*(?:bacha|bache|left|remaining|in wallet|in pocket)",
        ]
        scrubbed_for_items = text
        for pat in wallet_patterns:
            m = re.search(pat, text, flags=re.IGNORECASE)
            if m:
                try:
                    actual_cash = float(m.group(1))
                    scrubbed_for_items = text[: m.start()] + " " + text[m.end() :]
                    break
                except ValueError:
                    pass

        # Split clauses by 'aur', 'and', ',', ';'
        clauses = re.split(r"\b(?:aur|and|plus)\b|[,;]", scrubbed_for_items, flags=re.IGNORECASE)
        items: List[Dict[str, Any]] = []
        idx = 1
        for clause in clauses:
            c = clause.strip()
            if not c:
                continue
            num_match = re.search(r"(?:₹|rs\.?\s*)?([0-9]+(?:\.[0-9]{1,2})?)", c, flags=re.IGNORECASE)
            if not num_match:
                continue
            try:
                amt = float(num_match.group(1))
            except ValueError:
                continue
            if amt <= 0:
                continue

            c_lower = c.lower()
            bank_tokens = (
                "upi", "gpay", "google pay", "phonepe", "paytm", "bank",
                "card", "debit", "credit", "online", "netbanking",
            )
            item_account = "bank" if any(tok in c_lower for tok in bank_tokens) else "cash"

            category = Category.OTHER
            for keywords, cat, _canonical in _MERCHANT_CATEGORY_KEYWORDS:
                if any(k in c_lower for k in keywords):
                    category = cat
                    break
            if any(k in c_lower for k in ("samosa", "chai", "coffee", "snack", "lunch", "dinner", "breakfast", "juice")):
                category = Category.FOOD_DINING
            elif any(k in c_lower for k in ("auto", "rickshaw", "cab", "bus", "metro", "rapido")):
                category = Category.TRANSPORT

            merchant_words = re.sub(
                r"\b(kal|aaj|shaam|subah|ko|mein|me|pe|par|gaya|gaye|hua|kharch|spent|paid|for|on|from|via|in|by|rs|inr|rupees|rupaye|upi|gpay|phonepe|paytm|bank|card|debit|credit|online|netbanking|cash|pocket|wallet)\b",
                " ",
                c,
                flags=re.IGNORECASE,
            )
            merchant_words = re.sub(r"[₹0-9.,]+", " ", merchant_words)
            merchant_words = re.sub(r"\s+", " ", merchant_words).strip()
            merchant = " ".join(w.capitalize() for w in merchant_words.split()[:4]) or (
                "UPI Payment" if item_account == "bank" else "Cash Expense"
            )

            items.append(
                {
                    "temp_id": f"item_{idx}",
                    "date": item_date.isoformat(),
                    "account": item_account,
                    "type": TransactionType.EXPENSE.value,
                    "category": category.value,
                    "amount": round(amt, 2),
                    "merchant": merchant,
                    "description": c[:200],
                    "confidence": 0.80,
                }
            )
            idx += 1

        return {
            "parsed_items": items,
            "detected_actual_cash_on_hand": round(actual_cash, 2) if actual_cash is not None else None,
            "fallback_used": True,
        }

    def parse_cash_checkin(
        self,
        text: str,
        reference_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Parse multi-item English/Hinglish cash check-in text into structured cash items
        plus optional physical wallet cash count using sarvam-105b-conversations (with regex fallback).
        """
        ref_date = reference_date or datetime.now(timezone.utc).date()
        cleaned_text = scrub_pii(text).strip()
        client = self._get_client()
        if client is None:
            return self._fallback_parse_cash_checkin(cleaned_text, ref_date)

        allowed_categories = ", ".join(c.value for c in Category)
        system_prompt = (
            "You extract expenses (cash OR bank/UPI) and optional remaining physical wallet cash from Indian English "
            "or Roman-script Hinglish text.\n"
            f"- Today's reference_date is {ref_date.isoformat()}. If user says 'kal'/'yesterday', use "
            f"{(ref_date - timedelta(days=1)).isoformat()}.\n"
            "- Set `account` per item:\n"
            "  - 'bank' if paid via UPI, GPay, Google Pay, PhonePe, Paytm, bank, card, debit, credit, online, or netbanking.\n"
            "  - 'cash' if paid via cash, pocket, notes, wallet, or unspecified.\n"
            f"- Choose `category` strictly from: [{allowed_categories}].\n"
            "- Keep all merchant/description strings in clean Roman English.\n"
            "- If the user mentions how much cash is currently left in their wallet/pocket "
            "(e.g., 'wallet mein 600 bacha hai'), put that number in `detected_actual_cash_on_hand` "
            "and do NOT include it as an expense item.\n"
            "- Return STRICTLY JSON:\n"
            '{"items": [{"date": "YYYY-MM-DD", "account": "bank"|"cash", "type": "expense", "category": "<enum>", '
            '"amount": <float>, "merchant": "<2-4 words>", "description": "<short note>", '
            '"confidence": <0.0-1.0>}], "detected_actual_cash_on_hand": <float or null>}.'
        )

        try:
            resp = client.chat.completions(
                model="sarvam-105b-conversations",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": cleaned_text[:2000]},
                ],
                reasoning_effort="low",
                max_tokens=1024,
                temperature=0.0,
                request_options={"timeout_in_seconds": CHAT_TIMEOUT_SECONDS},
            )
            content = resp.choices[0].message.content or ""
            parsed = self._extract_json_object(content)
            if parsed and isinstance(parsed.get("items"), list):
                normalized_items: List[Dict[str, Any]] = []
                for idx, raw_item in enumerate(parsed["items"], start=1):
                    if not isinstance(raw_item, dict):
                        continue
                    try:
                        amt = float(raw_item.get("amount") or 0.0)
                    except (TypeError, ValueError):
                        continue
                    if amt <= 0:
                        continue
                    raw_d = str(raw_item.get("date") or ref_date.isoformat())[:10]
                    try:
                        valid_date = date.fromisoformat(raw_d).isoformat()
                    except ValueError:
                        valid_date = ref_date.isoformat()
                    try:
                        cat_val = Category(str(raw_item.get("category") or "other").lower()).value
                    except ValueError:
                        cat_val = Category.OTHER.value
                    try:
                        t_val = TransactionType(str(raw_item.get("type") or "expense").lower()).value
                    except ValueError:
                        t_val = TransactionType.EXPENSE.value
                    raw_acc = str(raw_item.get("account") or "").strip().lower()
                    item_desc_low = f"{raw_item.get('merchant', '')} {raw_item.get('description', '')}".lower()
                    if raw_acc in ("bank", "upi", "gpay", "phonepe", "paytm", "card", "online", "netbanking"):
                        acc_val = "bank"
                    elif raw_acc in ("cash", "wallet", "pocket"):
                        acc_val = "cash"
                    elif any(k in item_desc_low for k in ("upi", "gpay", "phonepe", "paytm", "card", "bank", "online")):
                        acc_val = "bank"
                    else:
                        acc_val = "cash"
                    conf = max(0.0, min(1.0, float(raw_item.get("confidence", 0.9))))
                    normalized_items.append(
                        {
                            "temp_id": f"item_{idx}",
                            "date": valid_date,
                            "account": acc_val,
                            "type": t_val,
                            "category": cat_val,
                            "amount": round(amt, 2),
                            "merchant": str(raw_item.get("merchant") or "Cash Expense").strip()[:120],
                            "description": str(raw_item.get("description") or "").strip()[:250] or None,
                            "confidence": round(conf, 4),
                        }
                    )

                raw_actual = parsed.get("detected_actual_cash_on_hand")
                actual_cash: Optional[float] = None
                if raw_actual is not None:
                    try:
                        val = float(raw_actual)
                        if val >= 0:
                            actual_cash = round(val, 2)
                    except (TypeError, ValueError):
                        actual_cash = None

                if normalized_items or actual_cash is not None:
                    return {
                        "parsed_items": normalized_items,
                        "detected_actual_cash_on_hand": actual_cash,
                        "fallback_used": False,
                    }
        except Exception as exc:
            logger.warning("sarvam-105b-conversations cash parse failed; using regex fallback (%s)", type(exc).__name__)

        return self._fallback_parse_cash_checkin(cleaned_text, ref_date)

    @staticmethod
    def _fallback_evaluate_override(
        assessment_context: Dict[str, Any],
        justification_text: str,
    ) -> Dict[str, Any]:
        lower = justification_text.lower()
        math = assessment_context["affordability_math"]
        amount = float(assessment_context["item"]["amount"])
        safe_before = float(math["safe_to_spend_before"])
        shortfall = float(math["shortfall_beyond_safe"])
        touches_emergency = bool(math["touches_emergency_reserve"])
        days_left = int(math["days_remaining_in_cycle"])

        triggers: List[str] = []
        if any(k in lower for k in ("sale", "offer", "discount", "khatam", "tonight", "deal", "flash")):
            triggers.append("fomo_sale_urgency")
        if any(k in lower for k in ("broken", "stopped", "kharab", "not working", "replace")):
            triggers.append("partial_replacement_need")
        if any(k in lower for k in ("medical", "emergency", "exam", "urgent", "hospital", "medicine")):
            triggers.append("urgent_necessity")
        if not triggers:
            triggers.append("discretionary_justification")

        if "urgent_necessity" in triggers and not touches_emergency:
            score = 0.78
            probs = {"BUY": 0.62, "WAIT": 0.28, "AVOID": 0.10}
            rec = Recommendation.BUY
            outcome = "OVERRIDE_GRANTED"
            coach = (
                f"This sounds like a genuine necessity. Spending ₹{amount:,.2f} leaves ₹{math['safe_to_spend_after']:,.2f} "
                f"Safe-to-Spend for the next {days_left} days, so proceed carefully and trim discretionary spends."
            )
        elif touches_emergency:
            score = 0.22
            probs = {"BUY": 0.08, "WAIT": 0.30, "AVOID": 0.62}
            rec = Recommendation.AVOID
            outcome = "HARD_WARNING"
            coach = (
                f"Hold on — spending ₹{amount:,.2f} exceeds your ₹{safe_before:,.2f} Safe-to-Spend by ₹{shortfall:,.2f} "
                f"and dips into your emergency reserve. Park it in the 48-Hour Impulse Shield instead."
            )
        else:
            score = 0.42
            probs = {"BUY": 0.215, "WAIT": 0.635, "AVOID": 0.150}
            rec = Recommendation.WAIT
            outcome = "COOLDOWN_RECOMMENDED"
            coach = (
                f"I hear you, and sales create real pressure — but spending ₹{amount:,.2f} right now still leaves "
                f"₹{math['safe_to_spend_after']:,.2f} Safe-to-Spend for the next {days_left} days "
                f"(shortfall of ₹{shortfall:,.2f}). Lock it in your 48-Hour Impulse Shield before deciding."
            )

        return {
            "justification_score": round(score, 4),
            "detected_triggers": triggers,
            "updated_recommendation": rec,
            "updated_probabilities": SarvamService._normalize_verdict_probabilities(probs),
            "gate_outcome": outcome,
            "coach_response": coach,
            "fallback_used": True,
        }

    def evaluate_purchase_override(
        self,
        assessment_context: Dict[str, Any],
        justification_text: str,
    ) -> Dict[str, Any]:
        """
        'Convince Me First' override gate:
          - sarvam-prism (8s timeout) -> re-scores verdict & justification strength
          - sarvam-105b-conversations (15s timeout) -> grounded Roman English/Hinglish coach response
          - Deterministic fallback on any error/timeout.
        """
        cleaned_reason = scrub_pii(justification_text).strip()
        client = self._get_client()
        if client is None:
            return self._fallback_evaluate_override(assessment_context, cleaned_reason)

        fallback_used = False
        math = assessment_context["affordability_math"]
        touches_emergency = bool(math["touches_emergency_reserve"])

        # 1. Re-score via sarvam-prism
        try:
            prism_resp = client.decisions.create(
                model="sarvam-prism",
                state={
                    "item": assessment_context["item"],
                    "affordability_math": math,
                    "initial_recommendation": assessment_context["initial_recommendation"],
                    "user_justification": cleaned_reason,
                },
                questions={
                    "updated_verdict": {
                        "type": "choice",
                        "criteria": PRISM_PURCHASE_CRITERIA,
                    },
                    "justification_strength": {
                        "type": "score",
                        "criteria": [
                            "pure_impulse_fomo",
                            "weak_rationalization",
                            "mixed_need_and_want",
                            "strong_practical_need",
                            "true_urgent_necessity",
                        ],
                    },
                },
                request_options={"timeout_in_seconds": PRISM_TIMEOUT_SECONDS},
            )
            verdict_ans = prism_resp.answers.get("updated_verdict")
            strength_ans = prism_resp.answers.get("justification_strength")
            raw_probs = getattr(verdict_ans, "probabilities", None) if verdict_ans else None
            if isinstance(raw_probs, dict) and raw_probs:
                updated_probs = self._normalize_verdict_probabilities(raw_probs)
                choice_str = getattr(verdict_ans, "choice", None)
                updated_rec = (
                    Recommendation(choice_str)
                    if choice_str in ("BUY", "WAIT", "AVOID")
                    else Recommendation(max(updated_probs, key=lambda k: updated_probs[k]))
                )
            else:
                return self._fallback_evaluate_override(assessment_context, cleaned_reason)

            raw_score = getattr(strength_ans, "score", 2.0) if strength_ans else 2.0
            # Map 0..4 or 1..5 score cleanly into [0.0, 1.0]
            justification_score = max(0.0, min(1.0, float(raw_score) / 4.0 if float(raw_score) <= 4.0 else float(raw_score) / 5.0))
        except Exception as exc:
            logger.warning("sarvam-prism override evaluation failed; using fallback (%s)", type(exc).__name__)
            return self._fallback_evaluate_override(assessment_context, cleaned_reason)

        if touches_emergency and updated_rec != Recommendation.BUY:
            gate_outcome = "HARD_WARNING"
        elif updated_rec == Recommendation.BUY and not touches_emergency:
            gate_outcome = "OVERRIDE_GRANTED"
        else:
            gate_outcome = "COOLDOWN_RECOMMENDED"

        # 2. Grounded coach rebuttal + trigger tags via sarvam-105b-conversations
        coach_response: Optional[str] = None
        detected_triggers: List[str] = []
        try:
            resp = client.chat.completions(
                model="sarvam-105b-conversations",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are Kharcha's 'Convince Me First' spending coach responding to a student trying to "
                            "override a WAIT/AVOID purchase verdict. Write in empathetic, direct Roman English "
                            "(no Devanagari script).\n"
                            "STRICT RULES:\n"
                            "- Use ONLY the exact rupee amounts in `affordability_math` and `item`. Never invent numbers.\n"
                            "- Keep `coach_response` concise (2-3 sentences, ideal for TTS speech).\n"
                            "- Return STRICTLY JSON:\n"
                            '{"detected_triggers": ["<snake_case_tag>"], "coach_response": "<2-3 concise sentences>"}.'
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "item": assessment_context["item"],
                                "affordability_math": math,
                                "user_justification": cleaned_reason,
                                "updated_recommendation": updated_rec.value,
                                "gate_outcome": gate_outcome,
                            },
                            ensure_ascii=False,
                        ),
                    },
                ],
                reasoning_effort="low",
                max_tokens=1024,
                temperature=0.2,
                request_options={"timeout_in_seconds": CHAT_TIMEOUT_SECONDS},
            )
            content = resp.choices[0].message.content or ""
            parsed = self._extract_json_object(content)
            if parsed and isinstance(parsed.get("coach_response"), str) and parsed["coach_response"].strip():
                coach_response = parsed["coach_response"].strip()
                raw_triggers = parsed.get("detected_triggers")
                if isinstance(raw_triggers, list):
                    detected_triggers = [str(t).strip()[:48] for t in raw_triggers if str(t).strip()][:5]
            else:
                fallback_used = True
        except Exception as exc:
            logger.warning("sarvam-105b-conversations override reply failed; using fallback (%s)", type(exc).__name__)
            fallback_used = True

        if not coach_response:
            fb = self._fallback_evaluate_override(assessment_context, cleaned_reason)
            coach_response = fb["coach_response"]
            if not detected_triggers:
                detected_triggers = fb["detected_triggers"]

        return {
            "justification_score": round(justification_score, 4),
            "detected_triggers": detected_triggers or ["impulse_override_attempt"],
            "updated_recommendation": updated_rec,
            "updated_probabilities": updated_probs,
            "gate_outcome": gate_outcome,
            "coach_response": coach_response,
            "fallback_used": fallback_used,
        }

    @staticmethod
    def _fallback_assistant_reply(user_message: str, sql_context: Dict[str, Any]) -> Dict[str, Any]:
        snap = sql_context["snapshot"]
        cats = sql_context.get("category_breakdown") or []
        shield = sql_context.get("shield_summary") or {}
        lower = user_message.lower()

        if any(k in lower for k in ("shield", "saved", "abandon", "impulse")):
            answer = (
                f"You have saved ₹{shield.get('total_saved_abandoned', 0.0):,.2f} across "
                f"{shield.get('abandoned_count', 0)} abandoned items in your 48-Hour Impulse Shield, "
                f"and currently have {shield.get('active_cooling_count', 0)} item(s) cooling off."
            )
        elif any(k in lower for k in ("category", "most", "where", "spent", "kharcha")) and cats:
            top = cats[0]
            cat_name = str(top["category"]).replace("_", " ").title()
            answer = (
                f"Your top spending category this cycle is {cat_name} at ₹{top['amount']:,.2f} "
                f"({top['percentage_of_spend']:.1f}% of your ₹{snap['total_spent_this_cycle']:,.2f} net spend). "
                f"Your remaining Safe-to-Spend is ₹{snap['safe_to_spend']:,.2f}."
            )
        else:
            answer = (
                f"You can safely spend ₹{snap['safe_per_week']:,.2f} this week "
                f"(about ₹{snap['safe_per_day']:,.2f}/day across the remaining {snap['days_remaining_in_cycle']} days). "
                f"While your bank and cash total ₹{snap['total_available']:,.2f}, "
                f"₹{snap['reserved_commitments']:,.2f} is reserved for upcoming commitments, "
                f"₹{snap['emergency_reserve']:,.2f} protects your emergency reserve, and "
                f"₹{snap['pending_goal_contributions']:,.2f} is pledged toward your active goals."
            )

        return {
            "answer": answer,
            "suggested_followups": [
                "Where did most of my money go this month?",
                "How much have I saved in my 48-Hour Impulse Shield?",
                "Can I afford a ₹2,500 purchase right now?",
            ],
            "fallback_used": True,
        }

    def generate_assistant_reply(
        self,
        user_message: str,
        sql_context: Dict[str, Any],
        recent_history: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        """
        SQL-grounded AI Financial Assistant using sarvam-105b-conversations (15s timeout).
        Zero LLM arithmetic: every rupee figure MUST come from `sql_context`.
        Always replies in Roman script (English or Roman Hinglish, never Devanagari).
        """
        cleaned_query = scrub_pii(user_message).strip()
        client = self._get_client()
        if client is None:
            return self._fallback_assistant_reply(cleaned_query, sql_context)

        system_prompt = (
            "You are Kharcha, a helpful, concise personal financial reality-check companion for Indian students "
            "and young professionals. You are NOT a SEBI investment advisor.\n"
            "STRICT GROUNDING RULES:\n"
            "1. Use ONLY the exact rupee numbers, categories, goals, commitments, and transactions present in "
            "`sql_context`. NEVER calculate new totals or invent transactions.\n"
            "2. Always distinguish total_available (bank + cash) from safe_to_spend when answering affordability questions.\n"
            "3. Match the user's language (English or Roman-script Hinglish). NEVER output Devanagari script.\n"
            "4. Keep `answer` crisp (2-4 sentences, friendly for voice playback).\n"
            "5. Return STRICTLY JSON:\n"
            '{"answer": "<grounded response>", "suggested_followups": ["<q1>", "<q2>", "<q3>"]}.'
        )

        messages: List[Dict[str, str]] = [
            {"role": "system", "content": system_prompt},
            {
                "role": "system",
                "content": f"Authoritative SQL Financial Context:\n{json.dumps(sql_context, ensure_ascii=False)}",
            },
        ]
        for turn in (recent_history or [])[-6:]:
            role = turn.get("role")
            content = (turn.get("content") or "").strip()
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": scrub_pii(content)[:600]})

        messages.append({"role": "user", "content": cleaned_query[:1000]})

        try:
            resp = client.chat.completions(
                model="sarvam-105b-conversations",
                messages=messages,
                reasoning_effort="low",
                max_tokens=1024,
                temperature=0.2,
                request_options={"timeout_in_seconds": CHAT_TIMEOUT_SECONDS},
            )
            content = resp.choices[0].message.content or ""
            parsed = self._extract_json_object(content)
            if parsed and isinstance(parsed.get("answer"), str) and parsed["answer"].strip():
                raw_followups = parsed.get("suggested_followups")
                followups = (
                    [str(q).strip()[:140] for q in raw_followups if str(q).strip()][:3]
                    if isinstance(raw_followups, list)
                    else []
                )
                return {
                    "answer": parsed["answer"].strip(),
                    "suggested_followups": followups
                    or [
                        "Where did most of my money go this month?",
                        "How much have I saved in my 48-Hour Impulse Shield?",
                    ],
                    "fallback_used": False,
                }
        except Exception as exc:
            logger.warning("sarvam-105b-conversations assistant reply failed; using grounded fallback (%s)", type(exc).__name__)

        return self._fallback_assistant_reply(cleaned_query, sql_context)

    # ------------------------------------------------------------------
    # Multi-Model Expansion: Mayura Translate, Dictate, Token Factory, Voice Cloning
    # ------------------------------------------------------------------

    @staticmethod
    def _chunk_text(text: str, limit: int = MAX_TRANSLATE_CHUNK_CHARS) -> List[str]:
        if len(text) <= limit:
            return [text]
        chunks: List[str] = []
        remaining = text
        while remaining:
            if len(remaining) <= limit:
                chunks.append(remaining)
                break
            split_at = remaining.rfind(". ", 0, limit)
            if split_at <= 0:
                split_at = remaining.rfind(" ", 0, limit)
            if split_at <= 0:
                split_at = limit
            else:
                split_at += 1
            chunks.append(remaining[:split_at].strip())
            remaining = remaining[split_at:].strip()
        return [c for c in chunks if c]

    def translate_text(
        self,
        text: str,
        target_language_code: str,
        source_language_code: str = "en-IN",
    ) -> Dict[str, Any]:
        """
        Translate text into any of the 10 supported Indian languages via Mayura (10s timeout).
        Chunks under 1,000 chars and degrades gracefully to original text on failure.
        """
        clean_text = (text or "").strip()
        if not clean_text or target_language_code == source_language_code:
            return {"translated_text": clean_text, "translation_fallback": False}

        if target_language_code not in SUPPORTED_LANGUAGES:
            return {"translated_text": clean_text, "translation_fallback": True}

        client = self._get_client()
        if client is None:
            return {"translated_text": clean_text, "translation_fallback": True}

        try:
            translated_parts: List[str] = []
            for chunk in self._chunk_text(clean_text, MAX_TRANSLATE_CHUNK_CHARS):
                resp = client.text.translate(
                    input=chunk,
                    source_language_code=source_language_code,
                    target_language_code=target_language_code,
                    model="mayura:v1",
                    mode="modern-colloquial",
                    request_options={"timeout_in_seconds": TRANSLATE_TIMEOUT_SECONDS},
                )
                part = (getattr(resp, "translated_text", None) or "").strip()
                if not part:
                    raise ValueError("Empty translation returned")
                translated_parts.append(part)
            return {
                "translated_text": " ".join(translated_parts).strip(),
                "translation_fallback": False,
            }
        except Exception as exc:
            logger.warning(
                "Mayura translation to %s failed; returning source text (%s)",
                target_language_code,
                type(exc).__name__,
            )
            return {"translated_text": clean_text, "translation_fallback": True}

    def dictate_justification(
        self,
        audio_bytes: bytes,
        filename: str = "override.webm",
        content_type: str = "audio/webm",
        vocabulary_terms: Optional[List[str]] = None,
        language_code: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Keyterm-aware voice transcription for 'Convince Me First' using Sarvam Dictate (15s timeout).
        Processes audio strictly in-memory, scrubs PII, and falls back to Saaras v4 transcribe_audio on failure.
        """
        if not audio_bytes:
            raise APIError(422, "VALIDATION_ERROR", "Uploaded audio file is empty.")

        client = self._get_client()
        if client is None:
            raise APIError(
                503,
                "STT_UNAVAILABLE",
                "Voice transcription is currently unavailable. Please type your justification instead.",
            )

        safe_name = filename or "override.webm"
        safe_mime = content_type or "audio/webm"
        clean_vocab = [
            {"word": v.strip()[:80]}
            for v in (vocabulary_terms or [])
            if v and v.strip()
        ][:25]

        try:
            kwargs: Dict[str, Any] = {
                "file": (safe_name, io.BytesIO(audio_bytes), safe_mime),
                "mode": "codemix",
                "request_options": {"timeout_in_seconds": STT_TIMEOUT_SECONDS},
            }
            if language_code and language_code in SUPPORTED_LANGUAGES:
                kwargs["language_code"] = language_code
            if clean_vocab:
                kwargs["vocabulary"] = clean_vocab

            resp = client.dictate.transcribe(**kwargs)
            raw_transcript = (
                getattr(resp, "transcript", None)
                or getattr(resp, "text", None)
                or ""
            ).strip()
            detected_lang = getattr(resp, "language_code", None) or language_code or "en-IN"
            cleaned = scrub_pii(raw_transcript).strip()
            if cleaned:
                return {
                    "transcript": cleaned,
                    "detected_language": detected_lang,
                    "dictate_fallback": False,
                }
        except Exception as exc:
            logger.warning("Sarvam Dictate failed; falling back to Saaras v4 (%s)", type(exc).__name__)

        stt = self.transcribe_audio(
            audio_bytes=audio_bytes,
            filename=safe_name,
            content_type=safe_mime,
            language_code=language_code,
            mode="codemix",
        )
        return {
            "transcript": stt["transcript"],
            "detected_language": stt["detected_language"],
            "dictate_fallback": True,
        }

    @staticmethod
    def _fallback_spending_roast(sql_context: Dict[str, Any], tone: str) -> Dict[str, Any]:
        snap = sql_context["snapshot"]
        cats = sql_context.get("category_breakdown") or []
        top = cats[0] if cats else None
        safe_amt = float(snap["safe_to_spend"])
        total_avail = float(snap["total_available"])
        spent = float(snap["total_spent_this_cycle"])

        top_line = (
            f"{str(top['category']).replace('_', ' ').title()} alone ate ₹{float(top['amount']):,.2f} "
            f"({float(top['percentage_of_spend']):.1f}% of your ₹{spent:,.2f} spend)."
            if top
            else f"You have already spent ₹{spent:,.2f} this cycle."
        )

        if tone == "desi_mom":
            roast = (
                f"Beta, bank aur wallet mein ₹{total_avail:,.2f} dekh kar ameer mat samjho — "
                f"bills aur goals ke baad sirf ₹{safe_amt:,.2f} Safe-to-Spend bacha hai! {top_line}"
            )
            cut = "Cook or eat mess meals for the next 5 days and pause all food delivery apps."
        elif tone == "brutal_honest":
            roast = (
                f"Reality check: ₹{total_avail:,.2f} in the account is an illusion when ₹{snap['reserved_commitments']:,.2f} "
                f"is already owed. Your real Safe-to-Spend is ₹{safe_amt:,.2f}. {top_line}"
            )
            cut = "Freeze all discretionary buys above ₹200 until your next allowance lands."
        else:
            roast = (
                f"CA Audit Memo: Out of ₹{total_avail:,.2f} total available, ₹{snap['reserved_commitments']:,.2f} "
                f"is committed liability and ₹{snap['emergency_reserve']:,.2f} is statutory reserve, leaving "
                f"₹{safe_amt:,.2f} discretionary. {top_line}"
            )
            cut = "Cap daily discretionary spend at ₹{:.2f}/day and redirect savings to your Laptop goal.".format(
                float(snap["safe_per_day"])
            )

        return {
            "model_used": "deterministic-fallback",
            "roast": roast,
            "actionable_cut": cut,
            "fallback_used": True,
        }

    @staticmethod
    def build_roast_system_prompt(tone: str = "strict_ca") -> str:
        """
        Build strictly separated persona prompts for the Spending Roast Arena so ONLY Desi Mom
        uses 'beta' / parental phrasing while Strict CA stays strictly in dry Indian CA audit tone.
        """
        if tone == "desi_mom":
            persona_block = (
                "You are a caring but sharp Indian mom in Roman Hinglish calling out unnecessary spends. "
                "You may affectionately use 'beta' and classic warm-scolding Indian mom reality-checks."
            )
        elif tone == "brutal_honest":
            persona_block = (
                "You are a brutally honest best friend and spending coach giving zero-sugarcoated financial truth "
                "in casual peer tone. "
                "STRICTLY FORBIDDEN: NEVER use 'beta', 'bache', 'baccha', or any parental/maternal endearments."
            )
        else:
            persona_block = (
                "You are a strict, dry, no-nonsense Indian Chartered Accountant (CA) auditing a client's monthly ledger. "
                "Address the user by their first name or 'client' and use crisp CA audit language (receipts, cash-flow "
                "leakage, statutory reserve, discretionary variance, fiscal discipline). "
                "STRICTLY FORBIDDEN: NEVER use 'beta', 'bache', 'baccha', or any parental/maternal endearments."
            )

        return (
            f"{persona_block}\n"
            "Deliver a witty, memorable 2-3 sentence financial reality-check roast and 1 concrete cutback.\n"
            "STRICT RULES:\n"
            "- Use ONLY exact rupee numbers from `sql_context`. NEVER invent or recalculate numbers.\n"
            "- Write strictly in Roman script (English or Roman Hinglish, never Devanagari).\n"
            '- Return STRICTLY JSON: {"roast": "<2-3 sentences>", "actionable_cut": "<1 concrete action>"}.'
        )

    def generate_spending_roast(
        self,
        sql_context: Dict[str, Any],
        tone: str = "strict_ca",
        model: str = "glm5.3-flash",
    ) -> Dict[str, Any]:
        """
        Token Factory ('completions_v2') second-opinion spending roast grounded strictly in SQL snapshot.
        """
        client = self._get_client()
        if client is None:
            return self._fallback_spending_roast(sql_context, tone)

        system_prompt = self.build_roast_system_prompt(tone)
        try:
            resp = client.chat.completions_v2(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(sql_context, ensure_ascii=False)},
                ],
                max_tokens=1024,
                temperature=0.4,
                request_options={"timeout_in_seconds": CHAT_TIMEOUT_SECONDS},
            )
            content = resp.choices[0].message.content or ""
            parsed = self._extract_json_object(content)
            if (
                parsed
                and isinstance(parsed.get("roast"), str)
                and isinstance(parsed.get("actionable_cut"), str)
                and parsed["roast"].strip()
            ):
                return {
                    "model_used": model,
                    "roast": parsed["roast"].strip(),
                    "actionable_cut": parsed["actionable_cut"].strip(),
                    "fallback_used": False,
                }
        except Exception as exc:
            logger.warning("Token Factory (%s) roast failed; using deterministic fallback (%s)", model, type(exc).__name__)

        return self._fallback_spending_roast(sql_context, tone)

    def create_cloned_voice(
        self,
        audio_bytes: bytes,
        filename: str,
        name: str,
        language_code: str = "en-IN",
        content_type: str = "audio/wav",
    ) -> Dict[str, Any]:
        """
        Create an instant cloned voice via Content Studio (voice_cloning.create_voice) strictly in-memory.
        """
        if not audio_bytes:
            raise APIError(422, "VALIDATION_ERROR", "Uploaded reference audio clip is empty.")

        client = self._get_client()
        if client is None:
            raise APIError(
                503,
                "VOICE_CLONE_UNAVAILABLE",
                "Sarvam Content Studio voice cloning is not configured on this server.",
            )

        lang = language_code if language_code in SUPPORTED_LANGUAGES else "en-IN"
        safe_mime = (content_type or "audio/wav").split(";")[0].strip().lower()
        safe_name = filename or "voice_sample.wav"
        if safe_mime == "audio/wav" and not safe_name.lower().endswith(".wav"):
            safe_name = f"{safe_name.rsplit('.', 1)[0]}.wav"

        try:
            resp = client.voice_cloning.create_voice(
                file=(safe_name, io.BytesIO(audio_bytes), safe_mime),
                name=name.strip()[:80],
                language=lang,
                style="conversational",
                remove_background_noise=True,
                request_options={"timeout_in_seconds": CLONE_TIMEOUT_SECONDS},
            )
            data = getattr(resp, "data", None) or {}
            voice_id = (
                data.get("voice_id") or data.get("id")
                if isinstance(data, dict)
                else getattr(data, "voice_id", None) or getattr(data, "id", None)
            )
            if not voice_id:
                raise ValueError("Missing voice_id in create_voice response")
            return {
                "voice_id": str(voice_id),
                "voice_name": name.strip()[:80],
                "language_code": lang,
            }
        except APIError:
            raise
        except Exception as exc:
            body = getattr(exc, "body", None)
            detail = ""
            if isinstance(body, dict):
                err_obj = body.get("error")
                if isinstance(err_obj, dict) and err_obj.get("message"):
                    detail = f" ({err_obj['message']})"
                elif body.get("message"):
                    detail = f" ({body['message']})"
            logger.warning("voice_cloning.create_voice failed (%s)%s", type(exc).__name__, detail)
            raise APIError(
                422,
                "VOICE_CLONE_FAILED",
                f"Could not create cloned voice from this audio clip{detail}. Please use a clear 10-15s WAV or MP3 recording.",
            ) from exc

    def delete_cloned_voice(self, voice_id: str) -> None:
        client = self._get_client()
        if client is None or not voice_id:
            return
        try:
            client.voice_cloning.delete_voice(
                voice_id,
                request_options={"timeout_in_seconds": CLONE_TIMEOUT_SECONDS},
            )
        except Exception as exc:
            logger.warning("voice_cloning.delete_voice failed cleanly (%s)", type(exc).__name__)

    def synthesize_cloned_speech(
        self,
        text: str,
        voice_id: str,
        language_code: str = "en-IN",
    ) -> Dict[str, Any]:
        """
        Synthesize speech using a saved cloned voice_id (15s timeout).
        Falls back seamlessly to bulbul:v4-flash synthesize_speech if cloning synthesis fails.
        """
        clean_text = self._humanize_for_tts(text)
        lang = language_code if language_code in SUPPORTED_LANGUAGES else "en-IN"
        client = self._get_client()

        if client is not None and voice_id and clean_text:
            try:
                resp = client.voice_cloning.convert(
                    text=clean_text[:MAX_TTS_CHARS],
                    voice_id=voice_id,
                    language_code=lang,
                    output_audio_codec="wav",
                    request_options={"timeout_in_seconds": CLONE_TIMEOUT_SECONDS},
                )
                audio_b64 = getattr(resp, "audio_b64", None) or getattr(resp, "audio", None)
                if isinstance(audio_b64, str) and audio_b64.strip():
                    return {
                        "audio_base64": audio_b64.strip(),
                        "audio_mime_type": "audio/wav",
                        "tts_available": True,
                        "voice_source": "cloned_voice",
                        "fallback_used": False,
                    }
            except Exception as exc:
                logger.warning("Cloned voice synthesis failed; falling back to bulbul:v4-flash (%s)", type(exc).__name__)

        bulbul = self.synthesize_speech(clean_text, language_code=lang)
        return {
            **bulbul,
            "voice_source": "bulbul" if bulbul["tts_available"] else None,
        }

    # ------------------------------------------------------------------
    # High-Impact Upgrades: Hinglish Udhaar/Splits Parser & Weekly Briefing
    # ------------------------------------------------------------------

    @staticmethod
    def _fallback_parse_splits(text: str) -> Dict[str, Any]:
        """Deterministic Hinglish/English regex parser for Udhaar / Split-the-Bill entries."""
        clauses = re.split(r"\b(?:aur|and)\b|[,;]", text, flags=re.IGNORECASE)
        items: List[Dict[str, Any]] = []
        for idx, raw_clause in enumerate(clauses, start=1):
            c = raw_clause.strip()
            if not c:
                continue
            num_match = re.search(r"(?:₹|rs\.?\s*)?([0-9]+(?:\.[0-9]{1,2})?)", c, flags=re.IGNORECASE)
            if not num_match:
                continue
            try:
                amt = float(num_match.group(1))
            except ValueError:
                continue
            if amt <= 0:
                continue

            lower = c.lower()
            # Determine direction: you_owe vs owed_to_you
            you_owe_hints = ("ko dene", "ko dena", "owe ", "i owe", "dena hai", "dene hain", "borrowed from", "udhaar liya", "pay back")
            direction = "you_owe" if any(h in lower for h in you_owe_hints) else "owed_to_you"

            # Extract first capitalized word or first token as person_name
            name_match = re.search(r"\b([A-Z][a-z]{1,25})\b", c)
            if name_match and name_match.group(1).lower() not in {"rs", "inr", "kal", "aaj", "maine", "mujhe"}:
                person = name_match.group(1)
            else:
                first_word = re.sub(r"[^A-Za-z]", "", c.split()[0]) if c.split() else "Friend"
                person = first_word.capitalize() if first_word else "Friend"

            items.append(
                {
                    "temp_id": f"split_{idx}",
                    "person_name": person[:80],
                    "amount": round(amt, 2),
                    "direction": direction,
                    "description": c[:200],
                    "confidence": 0.78,
                }
            )
        return {"parsed_splits": items, "fallback_used": True}

    def parse_splits_text(self, text: str) -> Dict[str, Any]:
        """
        Parse Hinglish/English Udhaar & split-the-bill entries using sarvam-105b-conversations
        with deterministic regex fallback. Always scrubs PII first.
        """
        cleaned = scrub_pii(text).strip()
        client = self._get_client()
        if client is None:
            return self._fallback_parse_splits(cleaned)

        system_prompt = (
            "You extract friend IOUs / Udhaar / Split-the-Bill entries from Indian English or Roman Hinglish.\n"
            "- `direction` MUST be either:\n"
            "  - 'owed_to_you': friend owes the user money (e.g., 'Rohan ko 450 dena hai mujhe', 'Rohan owes me 450', 'I paid for Rohan 450').\n"
            "  - 'you_owe': user owes the friend money (e.g., 'Priya ko 300 dene hain', 'I owe Priya 300', 'borrowed 300 from Priya').\n"
            "- Keep all strings in clean Roman script.\n"
            "- Return STRICTLY JSON:\n"
            '{"splits": [{"person_name": "<Name>", "amount": <float>, "direction": "owed_to_you"|"you_owe", '
            '"description": "<short note>", "confidence": <0.0-1.0>}]}.'
        )
        try:
            resp = client.chat.completions(
                model="sarvam-105b-conversations",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": cleaned[:1500]},
                ],
                reasoning_effort="low",
                max_tokens=1024,
                temperature=0.0,
                request_options={"timeout_in_seconds": CHAT_TIMEOUT_SECONDS},
            )
            content = resp.choices[0].message.content or ""
            parsed = self._extract_json_object(content)
            if parsed and isinstance(parsed.get("splits"), list):
                out: List[Dict[str, Any]] = []
                for idx, item in enumerate(parsed["splits"], start=1):
                    if not isinstance(item, dict):
                        continue
                    try:
                        amt = float(item.get("amount") or 0.0)
                    except (TypeError, ValueError):
                        continue
                    if amt <= 0:
                        continue
                    direction = str(item.get("direction") or "owed_to_you").strip().lower()
                    if direction not in ("owed_to_you", "you_owe"):
                        direction = "owed_to_you"
                    person = str(item.get("person_name") or "Friend").strip()[:120] or "Friend"
                    conf = max(0.0, min(1.0, float(item.get("confidence", 0.9))))
                    out.append(
                        {
                            "temp_id": f"split_{idx}",
                            "person_name": person,
                            "amount": round(amt, 2),
                            "direction": direction,
                            "description": str(item.get("description") or "").strip()[:250] or None,
                            "confidence": round(conf, 4),
                        }
                    )
                if out:
                    return {"parsed_splits": out, "fallback_used": False}
        except Exception as exc:
            logger.warning("sarvam-105b-conversations splits parse failed; using regex fallback (%s)", type(exc).__name__)

        return self._fallback_parse_splits(cleaned)

    @staticmethod
    def _fallback_weekly_briefing_script(digest: Dict[str, Any]) -> Dict[str, Any]:
        goal_part = (
            f"Your {digest['primary_goal_title']} goal is at {digest['primary_goal_progress_percent']:.1f}%. "
            if digest.get("primary_goal_title")
            else ""
        )
        leak = digest.get("top_silent_leak") or {}
        leak_part = (
            f"Watch out for your top silent leak: {leak.get('label', 'discretionary orders')} at ₹{float(leak.get('amount', 0.0)):,.2f}. "
            if float(leak.get("amount", 0.0)) > 0
            else ""
        )
        script = (
            f"Here is your weekly Kharcha briefing. Over the last 7 days, you spent ₹{digest['weekly_total_spent']:,.2f}, "
            f"with {str(digest['top_category']).replace('_', ' ')} leading at ₹{digest['top_category_amount']:,.2f}. "
            f"Your Safe-to-Spend is ₹{digest['safe_to_spend']:,.2f} "
            f"(₹{digest['true_safe_to_spend_after_splits']:,.2f} after open friend splits of ₹{digest['total_you_owe']:,.2f} you owe). "
            f"You dodged {digest['impulses_dodged_count']} impulses and saved ₹{digest['money_saved_by_resisting']:,.2f}. "
            f"{leak_part}{goal_part}Keep protecting your safe limit this week!"
        )
        return {"script": script.strip(), "fallback_used": True}

    def generate_weekly_briefing_script(self, digest_payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Generate a crisp 30-second (~60-85 words) spoken Weekly Kharcha Briefing grounded
        strictly in `digest_payload` using sarvam-105b-conversations (with deterministic template fallback).
        """
        client = self._get_client()
        if client is None:
            return self._fallback_weekly_briefing_script(digest_payload)

        system_prompt = (
            "You are Kharcha delivering a warm, crisp 30-second spoken 'Weekly Kharcha Briefing' "
            "(60-85 words max, natural for voice playback, strictly in Roman English).\n"
            "STRICT RULES:\n"
            "- Use ONLY the exact rupee figures, percentages, and counts from `digest_payload`. "
            "NEVER invent or recalculate any number.\n"
            "- Mention weekly spend, Safe-to-Spend, impulses dodged savings, top silent leak, splits balance, and goal progress.\n"
            '- Return STRICTLY JSON: {"script": "<30-second spoken summary>"}.'
        )
        try:
            resp = client.chat.completions(
                model="sarvam-105b-conversations",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(digest_payload, ensure_ascii=False)},
                ],
                reasoning_effort="low",
                max_tokens=1024,
                temperature=0.2,
                request_options={"timeout_in_seconds": CHAT_TIMEOUT_SECONDS},
            )
            content = resp.choices[0].message.content or ""
            parsed = self._extract_json_object(content)
            if parsed and isinstance(parsed.get("script"), str) and parsed["script"].strip():
                return {"script": parsed["script"].strip(), "fallback_used": False}
        except Exception as exc:
            logger.warning("sarvam-105b-conversations weekly briefing failed; using template fallback (%s)", type(exc).__name__)

        return self._fallback_weekly_briefing_script(digest_payload)

    def generate_personality_roast(
        self,
        personality_summary: Dict[str, Any],
    ) -> Tuple[str, bool]:
        """
        Generate a crisp, witty 1-line Indian financial personality roast using sarvam-105b-conversations
        strictly grounded in deterministic `personality_summary` stats, with deterministic fallback.
        """
        fallback_line = str(
            personality_summary.get("fallback_roast_one_liner")
            or "Your wallet has main-character energy—now let's give your savings goal a plot twist."
        )
        client = self._get_client()
        if client is None:
            return fallback_line, True

        system_prompt = (
            "You are Kharcha writing ONE witty, warm, data-grounded 1-line roast (max 25 words) "
            "for an Indian user's Financial Personality card in Roman English.\n"
            "STRICT RULES:\n"
            "- Quote ONLY numbers present in the input JSON. NEVER invent any rupee amount.\n"
            '- Return STRICTLY JSON: {"roast_one_liner": "<single witty sentence>"}.'
        )
        try:
            resp = client.chat.completions(
                model="sarvam-105b-conversations",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(personality_summary, ensure_ascii=False)},
                ],
                reasoning_effort="low",
                max_tokens=512,
                temperature=0.4,
                request_options={"timeout_in_seconds": 10.0},
            )
            content = resp.choices[0].message.content or ""
            parsed = self._extract_json_object(content)
            if parsed and isinstance(parsed.get("roast_one_liner"), str) and parsed["roast_one_liner"].strip():
                return parsed["roast_one_liner"].strip(), False
        except Exception as exc:
            logger.warning("Personality roast via 105B failed; using fallback (%s)", type(exc).__name__)

        return fallback_line, True


sarvam_service = SarvamService()
