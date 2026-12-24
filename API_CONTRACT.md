# Kharcha — Locked REST API Contract (`API_CONTRACT.md`)

> **Version:** `v1.0.0` (Locked for Parallel Backend & Frontend Build)
> **Base Path:** `/api/v1`
> **Local Dev Base URL:** `http://localhost:8000/api/v1`

This document defines the exact request/response payloads, HTTP status codes, enums, and headers for **Kharcha**. Both FastAPI (`backend/schemas/`) and React TypeScript types (`frontend/src/types/api.ts`) MUST match these field names and types 1:1.

---

## 1. Global Conventions

| Convention | Specification |
| :--- | :--- |
| **Base Prefix** | `/api/v1` |
| **Currency Format** | Plain JSON numbers (`float`) in **INR** rounded to 2 decimal places (e.g., `2500.0`, `642.5`). **Never** strings like `"₹2,500"`. Frontend formats with `Intl.NumberFormat('en-IN')`. |
| **Probabilities / Confidence** | Float in `[0.0, 1.0]` rounded to 4 decimal places (e.g., `0.7420`). Probabilities across `BUY`, `WAIT`, `AVOID` always sum to `1.0`. |
| **Dates & Timestamps** | Calendar dates: `YYYY-MM-DD` (e.g., `"2026-12-25"`). Timestamps: ISO 8601 UTC `YYYY-MM-DDTHH:MM:SSZ` (e.g., `"2026-12-25T14:30:00Z"`). |
| **Demo Session Header** | Optional HTTP header `X-Demo-Session: <string>` on all endpoints. Defaults to `"default_demo"` if omitted. Isolates judge/browser tabs cleanly without a login wall. |
| **Audio Output (`Bulbul v4 Flash`)** | Base64-encoded WAV/MP3 string in `audio_base64` accompanied by `audio_mime_type` (e.g., `"audio/wav"`). `null` if TTS was not requested or fallback triggered. |
| **Audio Input (`Saaras v4`)** | `multipart/form-data` file upload supporting `audio/webm`, `audio/wav`, `audio/mp3`, `audio/ogg`, `audio/mp4` (max `10 MB`). |
| **Image Input (`Sarvam Vision 2.1`)** | `multipart/form-data` file upload supporting `image/png`, `image/jpeg`, `image/webp` (max `5 MB`). |

### Standard Error Response Shape (All `4xx` / `5xx` Responses)
```json
{
  "error": "ERROR_CODE",
  "message": "Human-readable explanation safe to display in UI toast/banner."
}
```

**Standard Error Codes:**
- `VALIDATION_ERROR` (`422`) — Missing/invalid request field or out-of-range value.
- `RAW_STATEMENT_REJECTED` (`400`) — Attempted raw file upload to `/ingest/statement` instead of redacted 4-field JSON.
- `PII_DETECTED` (`422`) — Unmasked PAN, IFSC, account number, or raw PII detected in statement rows.
- `NOT_FOUND` (`404`) — Requested resource ID (`transaction`, `assessment`, `shield`, `goal`) does not exist in this session.
- `INVALID_STATE_TRANSITION` (`409`) — Invalid workflow transition (e.g., overriding an unknown assessment or purchasing an already abandoned shield item).
- `OCR_EXTRACTION_FAILED` (`422`) — Image unreadable or missing recognizable receipt/product price fields.
- `STT_UNAVAILABLE` (`503`) — Voice transcription unavailable; UI should prompt text input fallback.
- `INTERNAL_ERROR` (`500`) — Unexpected server error.

---

## 2. Shared Enums

### `transaction_type`
- `"expense"` — Normal spend reducing `bank` or `cash`
- `"income"` — Allowance, stipend, salary, or gift increasing `bank` or `cash`
- `"refund"` — Merchant/peer refund crediting `bank` or `cash` (optionally linked via `refund_of_id`)
- `"transfer"` — Self-transfer between accounts (excluded from income/expense totals)
- `"atm_withdrawal"` — Atomic transfer `bank → cash` (excluded from income/expense totals)
- `"cash_deposit"` — Atomic transfer `cash → bank` (excluded from income/expense totals)
- `"bill_payment"` — Payment toward a tracked `FixedCommitment` (marks commitment paid & reduces account balance)

### `account`
- `"bank"`
- `"cash"`

### `category`
- `"food_dining"` (Swiggy, Zomato, cafes, canteen, chai)
- `"groceries"` (Blinkit, Zepto, kirana, milk/fruits)
- `"transport"` (Auto, Uber, Ola, Rapido, Metro, BMTC/bus, fuel)
- `"rent_utilities"` (Hostel/PG rent, mess dues, electricity, Wi-Fi, mobile recharge)
- `"academics"` (Books, stationery, printouts, course fees)
- `"shopping"` (Clothes, accessories, personal care)
- `"entertainment"` (Movies, OTT, outings, gaming)
- `"electronics"` (Headphones, gadgets, cables, repairs)
- `"health"` (Pharmacy, clinic, gym)
- `"subscriptions"` (Spotify, YouTube Premium, cloud storage)
- `"cash_reconciliation"` (Explicit delta adjustment when counting physical wallet cash)
- `"transfer"` (Used for `atm_withdrawal`, `cash_deposit`, `transfer`)
- `"income_allowance"` (Monthly allowance, stipend, pocket money)
- `"refund"` (Unlinked general refunds)
- `"other"`

### `verification_status`
- `"verified"` — User-confirmed or pre-seeded ground-truth record
- `"high_confidence"` — Automated parse (confidence ≥ 0.85) with no duplicate collision
- `"needs_review"` — Low-confidence parse or flagged duplicate awaiting user action in Inbox
- `"user_estimated"` — Natural-language cash check-in estimate or wallet reconciliation adjustment
- `"manual"` — Directly entered by user via manual transaction form

### `recommendation`
- `"BUY"`
- `"WAIT"`
- `"AVOID"`

### `shield_status`
- `"cooling_off"` — Active 48-hour cooling-off timer in progress (or timer elapsed, awaiting user decision)
- `"still_considering"` — User reviewed after 48h and chose to keep thinking (does **not** count as saved)
- `"purchased"` — User decided to buy (does **not** count as saved)
- `"abandoned"` — User officially skipped the impulse buy (**ONLY** status counted in `total_saved_abandoned`)

### `scenario_type` (What-If Simulator)
- `"purchase_impact"`
- `"spending_reduction"`
- `"unexpected_expense"`
- `"goal_plan"`

---

## 3. Shared Data Objects

### `FinancialSnapshot` (Returned by Dashboard, Purchase Engine, Simulator, and Assistant)
```json
{
  "as_of": "2026-12-25T14:30:00Z",
  "cycle_start_date": "2026-12-01",
  "cycle_end_date": "2026-12-31",
  "days_remaining_in_cycle": 7,
  "monthly_allowance": 10000.0,
  "bank_balance": 6600.0,
  "cash_balance": 600.0,
  "total_available": 7200.0,
  "reserved_commitments": 3700.0,
  "emergency_reserve": 1000.0,
  "pending_goal_contributions": 500.0,
  "safe_to_spend": 2000.0,
  "deficit_below_floor": 0.0,
  "safe_per_day": 285.71,
  "safe_per_week": 2000.0,
  "total_income_this_cycle": 10250.0,
  "total_spent_this_cycle": 3050.0,
  "unreviewed_inbox_count": 2
}
```

### `TransactionObject`
```json
{
  "id": "txn_01JFX9A2B3",
  "date": "2026-12-22",
  "account": "bank",
  "type": "expense",
  "category": "food_dining",
  "amount": 245.0,
  "merchant": "Swiggy",
  "raw_description": "UPI/SWIGGY/9921/ORDER",
  "verification_status": "verified",
  "confidence": 0.96,
  "source": "seed",
  "is_duplicate": false,
  "duplicate_of_id": null,
  "refund_of_id": null,
  "commitment_id": null,
  "created_at": "2026-12-22T20:15:00Z"
}
```
*(`source` values: `"seed"`, `"statement"`, `"receipt_ocr"`, `"cash_checkin"`, `"manual"`, `"shield_purchase"`)*

---

## 4. Endpoints Specification

### 4.0 Health Check

#### `GET /api/v1/health`
Quick readiness probe for deployment smoke tests.

**Response `200 OK`:**
```json
{
  "status": "ok",
  "service": "kharcha-api",
  "version": "1.0.0",
  "sarvam_configured": true
}
```

---

### 4.1 Demo & Profile

#### `POST /api/v1/demo/reset`
Resets the active `X-Demo-Session` back to the clean baseline **College Student Demo Persona** (`₹10,000` monthly allowance, bank & cash balances, unpaid PG/mess commitments, `₹1,000` emergency reserve, Laptop savings goal, ~18 realistic transactions including an ATM withdrawal and 1 flagged duplicate).

**Request Body:** Optional `{}` (empty JSON or no body).

**Response `200 OK`:**
```json
{
  "reset": true,
  "session_id": "default_demo",
  "persona_name": "Aarav Sharma (College Student — Bengaluru)",
  "message": "Demo persona reset to baseline state.",
  "snapshot": {
    "as_of": "2026-12-25T14:30:00Z",
    "cycle_start_date": "2026-12-01",
    "cycle_end_date": "2026-12-31",
    "days_remaining_in_cycle": 7,
    "monthly_allowance": 10000.0,
    "bank_balance": 6600.0,
    "cash_balance": 850.0,
    "total_available": 7450.0,
    "reserved_commitments": 3700.0,
    "emergency_reserve": 1000.0,
    "pending_goal_contributions": 500.0,
    "safe_to_spend": 2250.0,
    "deficit_below_floor": 0.0,
    "safe_per_day": 321.43,
    "safe_per_week": 2250.0,
    "total_income_this_cycle": 10000.0,
    "total_spent_this_cycle": 2550.0,
    "unreviewed_inbox_count": 1
  }
}
```

---

#### `GET /api/v1/profile`
Returns user profile settings and tracked monthly commitments (bills/rent/mess).

**Response `200 OK`:**
```json
{
  "session_id": "default_demo",
  "name": "Aarav Sharma",
  "persona_tag": "college_student",
  "monthly_allowance": 10000.0,
  "emergency_reserve": 1000.0,
  "cycle_start_day": 1,
  "opening_bank_balance": 0.0,
  "opening_cash_balance": 200.0,
  "commitments": [
    {
      "id": "cmt_01",
      "title": "PG Hostel Rent Share",
      "amount": 2200.0,
      "due_date": "2026-12-28",
      "category": "rent_utilities",
      "is_paid": false
    },
    {
      "id": "cmt_02",
      "title": "College Mess Monthly Dues",
      "amount": 1500.0,
      "due_date": "2026-12-29",
      "category": "rent_utilities",
      "is_paid": false
    }
  ]
}
```

#### `PATCH /api/v1/profile`
Updates allowance, emergency reserve, or adds/toggles a fixed commitment.

**Request Body (`application/json`, all fields optional):**
```json
{
  "name": "Aarav Sharma",
  "monthly_allowance": 10000.0,
  "emergency_reserve": 1000.0,
  "commitments": [
    {
      "id": "cmt_01",
      "title": "PG Hostel Rent Share",
      "amount": 2200.0,
      "due_date": "2026-12-28",
      "category": "rent_utilities",
      "is_paid": false
    }
  ]
}
```

**Response `200 OK`:** Returns updated `Profile` object (same shape as `GET /api/v1/profile`).
**Errors:** `422 VALIDATION_ERROR` (negative amounts).

---

### 4.2 Smart Financial Dashboard

#### `GET /api/v1/dashboard`
Single payload powering the main Dashboard screen: financial snapshot, category spend breakdown, daily spend trend, savings goals summary, active Impulse Shield summary, and grounded AI/rule insights.

**Response `200 OK`:**
```json
{
  "snapshot": {
    "as_of": "2026-12-25T14:30:00Z",
    "cycle_start_date": "2026-12-01",
    "cycle_end_date": "2026-12-31",
    "days_remaining_in_cycle": 7,
    "monthly_allowance": 10000.0,
    "bank_balance": 6600.0,
    "cash_balance": 600.0,
    "total_available": 7200.0,
    "reserved_commitments": 3700.0,
    "emergency_reserve": 1000.0,
    "pending_goal_contributions": 500.0,
    "safe_to_spend": 2000.0,
    "deficit_below_floor": 0.0,
    "safe_per_day": 285.71,
    "safe_per_week": 2000.0,
    "total_income_this_cycle": 10000.0,
    "total_spent_this_cycle": 3000.0,
    "unreviewed_inbox_count": 1
  },
  "commitments_upcoming": [
    {
      "id": "cmt_01",
      "title": "PG Hostel Rent Share",
      "amount": 2200.0,
      "due_date": "2026-12-28",
      "category": "rent_utilities",
      "is_paid": false
    },
    {
      "id": "cmt_02",
      "title": "College Mess Monthly Dues",
      "amount": 1500.0,
      "due_date": "2026-12-29",
      "category": "rent_utilities",
      "is_paid": false
    }
  ],
  "category_breakdown": [
    {
      "category": "food_dining",
      "amount": 1320.0,
      "percentage_of_spend": 44.0,
      "transaction_count": 7
    },
    {
      "category": "transport",
      "amount": 680.0,
      "percentage_of_spend": 22.67,
      "transaction_count": 5
    }
  ],
  "spending_trend": [
    { "date": "2026-12-20", "bank_spent": 310.0, "cash_spent": 60.0, "total_spent": 370.0 },
    { "date": "2026-12-21", "bank_spent": 0.0, "cash_spent": 120.0, "total_spent": 120.0 }
  ],
  "goals_summary": [
    {
      "id": "goal_laptop_01",
      "title": "Coding Laptop Upgrade",
      "target_amount": 45000.0,
      "current_amount": 12500.0,
      "monthly_pledge": 1500.0,
      "contributed_this_cycle": 1000.0,
      "progress_percent": 27.78,
      "target_date": "2027-08-31"
    }
  ],
  "shield_summary": {
    "active_cooling_count": 1,
    "active_cooling_value": 2500.0,
    "abandoned_count": 2,
    "total_saved_abandoned": 3299.0
  },
  "recent_transactions": [
    {
      "id": "txn_01JFX9A2B3",
      "date": "2026-12-24",
      "account": "cash",
      "type": "expense",
      "category": "transport",
      "amount": 120.0,
      "merchant": "Auto to Campus",
      "raw_description": "auto college",
      "verification_status": "user_estimated",
      "confidence": 0.92,
      "source": "cash_checkin",
      "is_duplicate": false,
      "duplicate_of_id": null,
      "refund_of_id": null,
      "commitment_id": null,
      "created_at": "2026-12-24T18:10:00Z"
    }
  ],
  "insights": [
    {
      "type": "reality_check",
      "severity": "info",
      "text": "Although your bank + wallet shows ₹7,200, ₹3,700 is locked for PG rent & mess dues, ₹1,000 is your emergency reserve, and ₹500 is pledged to your Laptop goal — leaving ₹2,000 truly Safe-to-Spend (₹285.71/day)."
    },
    {
      "type": "category_watch",
      "severity": "warning",
      "text": "Food & Dining accounts for 44% (₹1,320) of your spending this month."
    }
  ]
}
```

---

### 4.3 Transactions & Unified Expense Inbox

#### `GET /api/v1/transactions`
Lists transactions with filtering for both the full ledger and the **Unified Expense Inbox** (e.g., `?verification_status=needs_review&include_duplicates=true`).

**Query Parameters (all optional):**
- `account`: `"bank"` | `"cash"`
- `type`: `transaction_type` enum
- `category`: `category` enum
- `verification_status`: `verification_status` enum
- `include_duplicates`: `boolean` (default `true` so UI can show flagged duplicates with badge; note duplicates are always excluded from math totals)
- `start_date`: `YYYY-MM-DD`
- `end_date`: `YYYY-MM-DD`
- `limit`: `integer` (default `50`, max `200`)
- `offset`: `integer` (default `0`)

**Response `200 OK`:**
```json
{
  "total_count": 19,
  "unreviewed_count": 1,
  "items": [
    {
      "id": "txn_dup_09",
      "date": "2026-12-22",
      "account": "bank",
      "type": "expense",
      "category": "food_dining",
      "amount": 245.0,
      "merchant": "Swiggy",
      "raw_description": "UPI/SWIGGY/9921/ORDER",
      "verification_status": "needs_review",
      "confidence": 0.89,
      "source": "statement",
      "is_duplicate": true,
      "duplicate_of_id": "txn_01JFX9A2B3",
      "refund_of_id": null,
      "commitment_id": null,
      "created_at": "2026-12-23T09:00:00Z"
    }
  ]
}
```

---

#### `POST /api/v1/transactions`
Creates a manual transaction (`expense`, `income`, `refund`, `atm_withdrawal`, `cash_deposit`, `bill_payment`, `transfer`).
- If `type` is `"atm_withdrawal"` (`bank → cash`) or `"cash_deposit"` (`cash → bank`), `finance_engine.py` updates both accounts atomically through that single ledger entry without counting it as spend or income.
- If `type` is `"bill_payment"` and `commitment_id` is supplied, marks that commitment `is_paid = true`.

**Request Body (`application/json`):**
```json
{
  "date": "2026-12-25",
  "account": "bank",
  "type": "expense",
  "category": "food_dining",
  "amount": 180.0,
  "merchant": "CTR Benne Dosa",
  "raw_description": "Breakfast with friends",
  "refund_of_id": null,
  "commitment_id": null
}
```

**Response `201 Created`:**
```json
{
  "transaction": {
    "id": "txn_01JG01XYZ",
    "date": "2026-12-25",
    "account": "bank",
    "type": "expense",
    "category": "food_dining",
    "amount": 180.0,
    "merchant": "CTR Benne Dosa",
    "raw_description": "Breakfast with friends",
    "verification_status": "manual",
    "confidence": 1.0,
    "source": "manual",
    "is_duplicate": false,
    "duplicate_of_id": null,
    "refund_of_id": null,
    "commitment_id": null,
    "created_at": "2026-12-25T09:30:00Z"
  },
  "snapshot": { "...FinancialSnapshot..." }
}
```
**Errors:** `422 VALIDATION_ERROR` (`amount <= 0` or invalid enum).

---

#### `PATCH /api/v1/transactions/{id}`
Used by the Unified Expense Inbox to confirm an item (`verification_status: "verified"`), recategorize, edit merchant/amount, link a refund, or confirm/unflag `is_duplicate`.

**Request Body (`application/json`, all fields optional):**
```json
{
  "category": "academics",
  "merchant": "Campus Xerox Shop",
  "amount": 150.0,
  "type": "expense",
  "verification_status": "verified",
  "is_duplicate": false,
  "refund_of_id": null
}
```

**Response `200 OK`:**
```json
{
  "transaction": { "...updated TransactionObject..." },
  "snapshot": { "...updated FinancialSnapshot..." }
}
```
**Errors:** `404 NOT_FOUND`, `422 VALIDATION_ERROR`.

---

#### `DELETE /api/v1/transactions/{id}`
Deletes a transaction (or dismisses an unwanted duplicate/erroneous import) and returns the recalculated snapshot.

**Response `200 OK`:**
```json
{
  "deleted_id": "txn_dup_09",
  "snapshot": { "...updated FinancialSnapshot..." }
}
```
**Errors:** `404 NOT_FOUND`.

---

### 4.4 Local-First Statement & Receipt Ingestion

#### `GET /api/v1/ingest/sample-statement`
Returns a realistic, pre-redacted Indian student bank statement (4-field rows + privacy summary) so judges can click **"Load Sample Redacted Statement"** in the Privacy Preview Modal without needing a local bank CSV file. Includes normal UPI spends, an ATM withdrawal, a refund, and 1 intentional duplicate row.

**Response `200 OK`:**
```json
{
  "source_label": "Sample Student Savings A/C (Browser-Redacted Demo)",
  "redaction_summary": {
    "stripped_fields": ["account_holder_name", "account_number", "ifsc", "utr_reference", "running_balance"],
    "masked_tokens_count": 14
  },
  "rows": [
    { "date": "2026-12-23", "type": "DEBIT", "amount": 245.0, "desc": "UPI/SWIGGY/[MASKED_ID]/ORDER" },
    { "date": "2026-12-23", "type": "DEBIT", "amount": 500.0, "desc": "ATM-CASH-WDL/BLR/[MASKED_CARD]" },
    { "date": "2026-12-24", "type": "CREDIT", "amount": 120.0, "desc": "UPI/REFUND/ZOMATO/[MASKED_ID]" },
    { "date": "2026-12-24", "type": "DEBIT", "amount": 199.0, "desc": "UPI/SPOTIFY INDIA/[MASKED_ID]" }
  ]
}
```

---

#### `POST /api/v1/ingest/statement`
Ingests **only** browser-redacted 4-field JSON rows (`date`, `type`, `amount`, `desc`).
- Classifies transaction `type` (`expense`, `atm_withdrawal`, `refund`, `income`, etc.) and `category` via `sarvam-prism`.
- Cleans merchant names via `sarvam-105b`.
- Runs deterministic duplicate checking (`finance_engine.py`).
- **Rejects** `multipart/form-data` with `400 RAW_STATEMENT_REJECTED` and unmasked PAN/account numbers with `422 PII_DETECTED`.

**Request Body (`application/json` ONLY):**
```json
{
  "source_label": "HDFC_Dec_Redacted.csv",
  "rows": [
    {
      "date": "2026-12-23",
      "type": "DEBIT",
      "amount": 245.0,
      "desc": "UPI/SWIGGY/[MASKED_ID]/ORDER"
    },
    {
      "date": "2026-12-23",
      "type": "DEBIT",
      "amount": 500.0,
      "desc": "ATM-CASH-WDL/BLR/[MASKED_CARD]"
    }
  ]
}
```
*(`rows[].type` accepts `"DEBIT"` | `"CREDIT"` | `"DR"` | `"CR"` case-insensitively.)*

**Response `201 Created`:**
```json
{
  "imported_count": 2,
  "duplicates_flagged_count": 1,
  "needs_review_count": 1,
  "atm_transfers_detected": 1,
  "fallback_used": false,
  "transactions": [
    {
      "id": "txn_st_01",
      "date": "2026-12-23",
      "account": "bank",
      "type": "expense",
      "category": "food_dining",
      "amount": 245.0,
      "merchant": "Swiggy",
      "raw_description": "UPI/SWIGGY/[MASKED_ID]/ORDER",
      "verification_status": "needs_review",
      "confidence": 0.94,
      "source": "statement",
      "is_duplicate": true,
      "duplicate_of_id": "txn_01JFX9A2B3",
      "refund_of_id": null,
      "commitment_id": null,
      "created_at": "2026-12-25T14:35:00Z"
    },
    {
      "id": "txn_st_02",
      "date": "2026-12-23",
      "account": "bank",
      "type": "atm_withdrawal",
      "category": "transfer",
      "amount": 500.0,
      "merchant": "ATM Cash Withdrawal",
      "raw_description": "ATM-CASH-WDL/BLR/[MASKED_CARD]",
      "verification_status": "high_confidence",
      "confidence": 0.98,
      "source": "statement",
      "is_duplicate": false,
      "duplicate_of_id": null,
      "refund_of_id": null,
      "commitment_id": null,
      "created_at": "2026-12-25T14:35:00Z"
    }
  ],
  "snapshot": { "...updated FinancialSnapshot..." }
}
```
**Errors:** `400 RAW_STATEMENT_REJECTED`, `422 PII_DETECTED`, `422 VALIDATION_ERROR`.

---

#### `POST /api/v1/ingest/receipt`
Extracts structured expense data from a UPI payment screenshot or printed shop receipt using `Sarvam Vision 2.1`, classifies with `sarvam-prism`, checks for duplicates against existing bank/cash entries, and saves to the Unified Expense Inbox.

**Request (`multipart/form-data`):**
- `file` *(required)*: Image file (`image/png`, `image/jpeg`, `image/webp`)
- `account` *(optional)*: `"bank"` | `"cash"` (defaults to `"bank"` if UPI screenshot detected, `"cash"` if cash receipt)
- `auto_save` *(optional)*: `"true"` | `"false"` (default `"true"`)

**Response `201 Created`:**
```json
{
  "extracted": {
    "date": "2026-12-25",
    "merchant": "Third Wave Coffee",
    "amount": 210.0,
    "account": "bank",
    "type": "expense",
    "category": "food_dining",
    "confidence": 0.91,
    "raw_ocr_text_redacted": "Paid to Third Wave Coffee ₹210.00 Completed 25 Dec 2026"
  },
  "is_suspected_duplicate": false,
  "duplicate_of_id": null,
  "saved_transaction": { "...TransactionObject (or null if auto_save=false)..." },
  "snapshot": { "...updated FinancialSnapshot..." },
  "fallback_used": false
}
```
**Errors:** `422 OCR_EXTRACTION_FAILED`, `422 VALIDATION_ERROR`.

---

### 4.5 Cash Expense Management & Voice/Text Check-In

#### `POST /api/v1/cash/checkin/parse`
Parses a natural-language multi-item English/Hinglish text string OR voice recording into structured cash items **without writing to the database yet** (enables interactive review before confirming).
- Supports **either** `application/json` (for typed text) **or** `multipart/form-data` (for voice audio via `Saaras v4` `codemix` mode, or form text).

**Option A — Request (`application/json`):**
```json
{
  "text": "Kal shaam ko auto mein 120 gaya aur chai samosa pe 80 kharch hua, abhi wallet mein 600 bacha hai",
  "reference_date": "2026-12-25"
}
```

**Option B — Request (`multipart/form-data`):**
- `audio` *(optional, required if `text` omitted)*: Audio blob (`webm`/`wav`/`mp3`)
- `text` *(optional)*: Typed Hinglish/English string
- `actual_cash_on_hand` *(optional)*: Float override if user typed physical wallet count separately
- `reference_date` *(optional)*: `YYYY-MM-DD`

**Response `200 OK`:**
```json
{
  "transcript": "Kal shaam ko auto mein 120 gaya aur chai samosa pe 80 kharch hua, abhi wallet mein 600 bacha hai",
  "detected_language": "hi-en-codemix",
  "current_cash_balance": 850.0,
  "parsed_items": [
    {
      "temp_id": "item_1",
      "date": "2026-12-24",
      "type": "expense",
      "category": "transport",
      "amount": 120.0,
      "merchant": "Auto Ride",
      "description": "auto mein 120",
      "confidence": 0.95
    },
    {
      "temp_id": "item_2",
      "date": "2026-12-24",
      "type": "expense",
      "category": "food_dining",
      "amount": 80.0,
      "merchant": "Chai & Samosa",
      "description": "chai samosa pe 80",
      "confidence": 0.93
    }
  ],
  "total_parsed_spend": 200.0,
  "projected_cash_after_items": 650.0,
  "detected_actual_cash_on_hand": 600.0,
  "reconciliation_delta": -50.0,
  "reconciliation_note": "Your wallet has ₹600 vs expected ₹650. Confirming with ₹600 on hand will log an explicit ₹50.0 unattributed cash adjustment (no silent reset).",
  "fallback_used": false
}
```
**Errors:** `503 STT_UNAVAILABLE`, `422 VALIDATION_ERROR`.

---

#### `POST /api/v1/cash/checkin/confirm`
Commits user-reviewed cash items to the `cash` ledger with `verification_status: "user_estimated"` and optionally logs an explicit `cash_reconciliation` adjustment if `actual_cash_on_hand` differs from expected cash.

**Request Body (`application/json`):**
```json
{
  "items": [
    {
      "date": "2026-12-24",
      "type": "expense",
      "category": "transport",
      "amount": 120.0,
      "merchant": "Auto Ride",
      "description": "Auto to campus"
    },
    {
      "date": "2026-12-24",
      "type": "expense",
      "category": "food_dining",
      "amount": 80.0,
      "merchant": "Chai & Samosa",
      "description": "Evening snacks"
    }
  ],
  "actual_cash_on_hand": 600.0
}
```
*(Set `actual_cash_on_hand` to `null` if the user did not count their physical wallet.)*

**Response `201 Created`:**
```json
{
  "saved_transactions": [
    { "...TransactionObject (Auto Ride ₹120)..." },
    { "...TransactionObject (Chai & Samosa ₹80)..." },
    {
      "id": "txn_recon_01",
      "date": "2026-12-25",
      "account": "cash",
      "type": "expense",
      "category": "cash_reconciliation",
      "amount": 50.0,
      "merchant": "Wallet Cash Reconciliation",
      "raw_description": "Explicit cash-on-hand count adjustment (expected 650.0, counted 600.0)",
      "verification_status": "user_estimated",
      "confidence": 1.0,
      "source": "cash_checkin",
      "is_duplicate": false,
      "duplicate_of_id": null,
      "refund_of_id": null,
      "commitment_id": null,
      "created_at": "2026-12-25T14:40:00Z"
    }
  ],
  "reconciliation_applied": true,
  "reconciliation_amount": -50.0,
  "snapshot": { "...updated FinancialSnapshot (cash_balance: 600.0, safe_to_spend: 2000.0)..." }
}
```

---

### 4.6 Impulse Purchase Reasoning Engine

#### `POST /api/v1/purchase/assess`
Evaluates a prospective purchase via **manual JSON** OR **product page screenshot** (`Sarvam Vision 2.1`), computes a deterministic affordability impact snapshot (`finance_engine.py`), scores calibrated `BUY` / `WAIT` / `AVOID` probabilities (`sarvam-prism`), and generates a strictly grounded plain-English verdict (`sarvam-105b`).

**Option A — Request (`application/json`):**
```json
{
  "item_name": "Sony WH-CH520 Wireless Headphones",
  "amount": 2500.0,
  "category": "electronics",
  "account": "bank",
  "urgency": "low",
  "notes": "Saw year-end sale banner on Amazon"
}
```

**Option B — Request (`multipart/form-data`):**
- `image` *(required if `amount`/`item_name` omitted)*: Product screenshot (`png`/`jpeg`/`webp`)
- `item_name` *(optional override)*: String
- `amount` *(optional override)*: Float
- `category` *(optional)*: `category` enum
- `account` *(optional)*: `"bank"` | `"cash"` (default `"bank"`)
- `urgency` *(optional)*: `"low"` | `"medium"` | `"high"` (default `"low"`)
- `notes` *(optional)*: String

**Response `200 OK`:**
```json
{
  "assessment_id": "asmt_01JG02HEADPHONES",
  "input_source": "screenshot",
  "item": {
    "item_name": "Sony WH-CH520 Wireless Headphones",
    "amount": 2500.0,
    "category": "electronics",
    "account": "bank",
    "urgency": "low"
  },
  "recommendation": "WAIT",
  "probabilities": {
    "BUY": 0.082,
    "WAIT": 0.674,
    "AVOID": 0.244
  },
  "affordability_math": {
    "recorded_account_balance": 6600.0,
    "total_available_before": 7200.0,
    "safe_to_spend_before": 2000.0,
    "safe_to_spend_after": 0.0,
    "exceeds_safe_to_spend": true,
    "shortfall_beyond_safe": 500.0,
    "touches_emergency_reserve": false,
    "delays_goal_pledge_by": 500.0,
    "pct_of_monthly_allowance": 25.0,
    "pct_of_safe_to_spend": 125.0,
    "safe_per_day_before": 285.71,
    "safe_per_day_after": 0.0,
    "days_remaining_in_cycle": 7
  },
  "explanation": {
    "headline": "Hold off — ₹2,500 wipes out your ₹2,000 Safe-to-Spend and eats ₹500 into your Laptop goal pledge.",
    "reasoning": "Even though your bank balance shows ₹6,600 (₹7,200 total with cash), ₹3,700 is already spoken for by PG rent and mess dues, and ₹1,000 is your emergency reserve. Buying these headphones today leaves ₹0/day for the remaining 7 days of December and underfunds your Coding Laptop goal by ₹500.",
    "suggested_action": "Park this in your 48-Hour Impulse Shield until Dec 27 or wait 7 days for January's allowance cycle."
  },
  "can_park_in_shield": true,
  "requires_convince_me_gate": true,
  "fallback_used": false,
  "created_at": "2026-12-25T14:45:00Z"
}
```
**Errors:** `422 OCR_EXTRACTION_FAILED`, `422 VALIDATION_ERROR`.

---

#### `POST /api/v1/purchase/{assessment_id}/override`
The **"Convince Me First"** voice/text override gate when a user tries to bypass a `WAIT` or `AVOID` verdict.
- Accepts user's excuse via **voice** (`multipart/form-data` with `audio` → `Saaras v4` `codemix`) OR **text** (`application/json`).
- Evaluates justification strength via `sarvam-prism` + deterministic math realities, generates grounded response via `sarvam-105b`, and returns a spoken reality-check audio clip via `Bulbul v4 Flash`.

**Option A — Request (`application/json`):**
```json
{
  "reason_text": "Yaar sale khatam ho jayegi tonight and my old earphones left side stopped working",
  "include_tts": true
}
```

**Option B — Request (`multipart/form-data`):**
- `audio` *(required if `reason_text` omitted)*: Voice justification recording
- `reason_text` *(optional)*: Typed excuse
- `include_tts` *(optional)*: `"true"` | `"false"` (default `"true"`)

**Response `200 OK`:**
```json
{
  "assessment_id": "asmt_01JG02HEADPHONES",
  "user_transcript": "Yaar sale khatam ho jayegi tonight and my old earphones left side stopped working",
  "excuse_evaluation": {
    "justification_score": 0.42,
    "detected_triggers": ["fomo_sale_urgency", "partial_replacement_need"],
    "updated_recommendation": "WAIT",
    "updated_probabilities": {
      "BUY": 0.215,
      "WAIT": 0.635,
      "AVOID": 0.150
    },
    "gate_outcome": "COOLDOWN_RECOMMENDED"
  },
  "coach_response": "A broken earphone is frustrating, and flash sales create pressure — but spending ₹2,500 right now still leaves you with ₹0 Safe-to-Spend for the next 7 days and cuts ₹500 from your Laptop goal. Lock it into the 48-Hour Impulse Shield; if you still need a replacement in 48 hours, consider a ₹700 wired pair until January 1.",
  "audio_base64": "UklGRiQAAABXQVZFZm10IBAAAAABAAEA...",
  "audio_mime_type": "audio/wav",
  "tts_available": true,
  "fallback_used": false
}
```
*(`gate_outcome` values: `"OVERRIDE_GRANTED"` when genuine high-need emergency within total available, `"COOLDOWN_RECOMMENDED"` when 48h shield strongly advised, `"HARD_WARNING"` when purchase breaches reserved bills/emergency floor.)*
**Errors:** `404 NOT_FOUND`, `503 STT_UNAVAILABLE`, `422 VALIDATION_ERROR`.

---

### 4.7 48-Hour Impulse Shield

#### `GET /api/v1/shield`
Lists all Impulse Shield items plus aggregate savings metrics.
> **Integrity Rule:** `total_saved_abandoned` sums `amount` **ONLY** for items where `status == "abandoned"`.

**Query Parameters (optional):**
- `status`: `shield_status` enum

**Response `200 OK`:**
```json
{
  "summary": {
    "active_cooling_count": 1,
    "active_cooling_value": 2500.0,
    "still_considering_count": 1,
    "purchased_count": 0,
    "abandoned_count": 2,
    "total_saved_abandoned": 3299.0
  },
  "items": [
    {
      "id": "shld_01JG03SONY",
      "assessment_id": "asmt_01JG02HEADPHONES",
      "item_name": "Sony WH-CH520 Wireless Headphones",
      "amount": 2500.0,
      "category": "electronics",
      "status": "cooling_off",
      "initial_recommendation": "WAIT",
      "created_at": "2026-12-25T14:50:00Z",
      "cooling_off_until": "2026-12-27T14:50:00Z",
      "hours_remaining": 48.0,
      "is_cooling_complete": false,
      "resolved_at": null,
      "notes": "Parked after Convince-Me-First reality check"
    }
  ]
}
```

---

#### `POST /api/v1/shield`
Adds an item to the 48-Hour Impulse Shield (either linked from `assessment_id` or entered directly). Sets `status = "cooling_off"` and `cooling_off_until = created_at + 48 hours`.

**Request Body (`application/json`):**
```json
{
  "assessment_id": "asmt_01JG02HEADPHONES",
  "item_name": "Sony WH-CH520 Wireless Headphones",
  "amount": 2500.0,
  "category": "electronics",
  "notes": "Revisit after 48 hours"
}
```
*(If `assessment_id` is provided, `item_name`, `amount`, and `category` auto-populate from the stored assessment if omitted.)*

**Response `201 Created`:** Returns `{ "item": { ...ShieldItem... }, "summary": { ...ShieldSummary... } }`.
**Errors:** `404 NOT_FOUND` (if `assessment_id` invalid), `422 VALIDATION_ERROR`.

---

#### `PATCH /api/v1/shield/{id}`
Updates a shield item's status (`"abandoned"`, `"purchased"`, `"still_considering"`).
- When `status` transitions to `"abandoned"`, `amount` is immediately added to `total_saved_abandoned`.
- When `status` transitions to `"purchased"` and `record_transaction: true` (default `true`), automatically records an `"expense"` transaction on `account` (default `"bank"`) and recalculates `FinancialSnapshot`.

**Request Body (`application/json`):**
```json
{
  "status": "abandoned",
  "record_transaction": false,
  "account": "bank",
  "notes": "Realized my wired earphones still work fine; keeping money for Laptop goal."
}
```

**Response `200 OK`:**
```json
{
  "item": {
    "id": "shld_01JG03SONY",
    "assessment_id": "asmt_01JG02HEADPHONES",
    "item_name": "Sony WH-CH520 Wireless Headphones",
    "amount": 2500.0,
    "category": "electronics",
    "status": "abandoned",
    "initial_recommendation": "WAIT",
    "created_at": "2026-12-25T14:50:00Z",
    "cooling_off_until": "2026-12-27T14:50:00Z",
    "hours_remaining": 0.0,
    "is_cooling_complete": true,
    "resolved_at": "2026-12-25T15:00:00Z",
    "notes": "Realized my wired earphones still work fine; keeping money for Laptop goal."
  },
  "summary": {
    "active_cooling_count": 0,
    "active_cooling_value": 0.0,
    "still_considering_count": 1,
    "purchased_count": 0,
    "abandoned_count": 3,
    "total_saved_abandoned": 5799.0
  },
  "created_transaction": null,
  "snapshot": { "...updated FinancialSnapshot..." }
}
```
**Errors:** `404 NOT_FOUND`, `409 INVALID_STATE_TRANSITION`, `422 VALIDATION_ERROR`.

---

### 4.8 Savings Goals & Deterministic What-If Simulator

#### `GET /api/v1/goals`
Lists all savings goals and progress metrics.

**Response `200 OK`:**
```json
{
  "items": [
    {
      "id": "goal_laptop_01",
      "title": "Coding Laptop Upgrade",
      "target_amount": 45000.0,
      "current_amount": 12500.0,
      "monthly_pledge": 1500.0,
      "contributed_this_cycle": 1000.0,
      "remaining_amount": 32500.0,
      "progress_percent": 27.78,
      "estimated_months_to_goal": 21.7,
      "target_date": "2027-08-31",
      "is_active": true
    }
  ]
}
```

#### `POST /api/v1/goals`
Creates a new savings goal.

**Request Body (`application/json`):**
```json
{
  "title": "Goa Semester-End Trip",
  "target_amount": 8000.0,
  "current_amount": 1000.0,
  "monthly_pledge": 1000.0,
  "target_date": "2027-05-31"
}
```

**Response `201 Created`:** `{ "goal": { ...GoalObject... }, "snapshot": { ...updated FinancialSnapshot... } }`.

#### `PATCH /api/v1/goals/{id}`
Updates goal target/pledge or adds a contribution (`add_contribution` optionally deducts/transfers or updates `contributed_this_cycle` and `current_amount`).

**Request Body (`application/json`, all fields optional):**
```json
{
  "title": "Coding Laptop Upgrade",
  "target_amount": 45000.0,
  "monthly_pledge": 1500.0,
  "add_contribution": 500.0,
  "deduct_from_account": "bank",
  "is_active": true
}
```

**Response `200 OK`:** `{ "goal": { ...updated GoalObject... }, "snapshot": { ...updated FinancialSnapshot... } }`.
**Errors:** `404 NOT_FOUND`, `422 VALIDATION_ERROR`.

#### `DELETE /api/v1/goals/{id}`
Deletes a goal and recalculates `pending_goal_contributions` & `safe_to_spend`.

**Response `200 OK`:** `{ "deleted_id": "goal_02", "snapshot": { ...updated FinancialSnapshot... } }`.

---

#### `POST /api/v1/simulate`
100% deterministic Python (`finance_engine.py`) What-If Financial Simulator. Does **not** mutate database state.

**Request Body (`application/json`) — Discriminated by `scenario_type`:**

1. **`"purchase_impact"`** (What happens if I buy X today vs split/delay?)
   ```json
   {
     "scenario_type": "purchase_impact",
     "params": {
       "item_name": "Wireless Headphones",
       "amount": 2500.0,
       "goal_id": "goal_laptop_01"
     }
   }
   ```
2. **`"spending_reduction"`** (What if I cut `food_dining` by 30% or ₹500/month?)
   ```json
   {
     "scenario_type": "spending_reduction",
     "params": {
       "category": "food_dining",
       "reduction_percent": 30.0,
       "horizon_months": 6,
       "redirect_to_goal_id": "goal_laptop_01"
     }
   }
   ```
3. **`"unexpected_expense"`** (What if a sudden ₹1,800 medical/repair bill hits today?)
   ```json
   {
     "scenario_type": "unexpected_expense",
     "params": {
       "amount": 1800.0,
       "label": "Phone Screen Repair"
     }
   }
   ```
4. **`"goal_plan"`** (How much per month/week to hit ₹45,000 by a target date or in N months?)
   ```json
   {
     "scenario_type": "goal_plan",
     "params": {
       "goal_id": "goal_laptop_01",
       "target_amount": 45000.0,
       "current_amount": 12500.0,
       "target_months": 12
     }
   }
   ```

**Response `200 OK` (Unified Envelope + Scenario Metrics):**
```json
{
  "scenario_type": "spending_reduction",
  "baseline_snapshot": {
    "safe_to_spend": 2000.0,
    "safe_per_day": 285.71,
    "emergency_reserve": 1000.0,
    "total_available": 7200.0
  },
  "projected": {
    "monthly_savings_unlocked": 396.0,
    "horizon_months": 6,
    "cumulative_savings": 2376.0,
    "new_safe_to_spend": 2396.0,
    "new_safe_per_day": 342.29,
    "emergency_reserve_intact": true,
    "emergency_reserve_remaining": 1000.0,
    "goal_impact": {
      "goal_id": "goal_laptop_01",
      "goal_title": "Coding Laptop Upgrade",
      "months_before": 21.7,
      "months_after": 17.1,
      "months_saved": 4.6
    }
  },
  "timeline_projection": [
    { "month_index": 1, "label": "Month 1", "baseline_goal_balance": 14000.0, "simulated_goal_balance": 14396.0 },
    { "month_index": 2, "label": "Month 2", "baseline_goal_balance": 15500.0, "simulated_goal_balance": 16292.0 }
  ],
  "summary_text": "Cutting Food & Dining by 30% saves ₹396.00/month (₹2,376.00 over 6 months) and helps you reach your Coding Laptop Upgrade 4.6 months faster."
}
```
**Errors:** `404 NOT_FOUND` (if referenced `goal_id` does not exist), `422 VALIDATION_ERROR`.

---

### 4.9 AI Financial Assistant

Both assistant endpoints execute deterministic SQL/Python queries in `finance_engine.py` first, pass the exact JSON numbers to `sarvam-105b` (`sarvam-105b-conversations`), and return `data_snapshot_used` alongside the answer so every single rupee figure is auditable on screen.

#### `POST /api/v1/assistant/query`
Text-based financial coach Q&A (supports English & Hinglish).

**Request Body (`application/json`):**
```json
{
  "query": "How much can I safely spend this week?",
  "conversation_history": [
    { "role": "user", "content": "Did my ATM withdrawal count as spending?" },
    { "role": "assistant", "content": "No — your ₹500 ATM withdrawal moved money from Bank to Cash and was excluded from spending totals." }
  ],
  "include_tts": false
}
```

**Response `200 OK`:**
```json
{
  "query": "How much can I safely spend this week?",
  "answer": "You can safely spend ₹2,000.00 over the remaining 7 days of December — about ₹285.71 per day. While your bank and cash total ₹7,200.00, ₹3,700.00 is reserved for PG rent and mess dues, ₹1,000.00 protects your emergency reserve, and ₹500.00 is pledged toward your Coding Laptop goal.",
  "audio_base64": null,
  "audio_mime_type": null,
  "tts_available": false,
  "suggested_followups": [
    "Where did most of my money go this month?",
    "Can I afford ₹2,500 wireless headphones right now?",
    "How much have I saved in my 48-Hour Impulse Shield?"
  ],
  "data_snapshot_used": {
    "total_available": 7200.0,
    "bank_balance": 6600.0,
    "cash_balance": 600.0,
    "reserved_commitments": 3700.0,
    "emergency_reserve": 1000.0,
    "pending_goal_contributions": 500.0,
    "safe_to_spend": 2000.0,
    "safe_per_week": 2000.0,
    "safe_per_day": 285.71,
    "days_remaining_in_cycle": 7
  },
  "fallback_used": false
}
```

---

#### `POST /api/v1/assistant/voice`
End-to-end voice assistant: `Saaras v4` (`codemix` STT) → `finance_engine.py` deterministic SQL grounding → `sarvam-105b` answer → `Bulbul v4 Flash` spoken TTS response.

**Request (`multipart/form-data`):**
- `audio` *(required)*: Voice query blob (`webm`/`wav`/`mp3`/`ogg`)
- `conversation_history_json` *(optional)*: JSON-stringified array of `{ "role": "user"|"assistant", "content": "..." }`

**Response `200 OK`:**
```json
{
  "transcript": "Is hafte main safely kitna kharch kar sakta hoon?",
  "detected_language": "hi-en-codemix",
  "answer": "Is hafte aap safely ₹2,000.00 kharch kar sakte hain — yaani roz ka lagbhag ₹285.71. Aapke bank aur cash mila kar ₹7,200.00 hain, lekin ₹3,700.00 PG rent aur mess ke liye, ₹1,000.00 emergency reserve ke liye, aur ₹500.00 Laptop goal ke liye alag rakha gaya hai.",
  "audio_base64": "UklGRiQAAABXQVZFZm10IBAAAAABAAEA...",
  "audio_mime_type": "audio/wav",
  "tts_available": true,
  "suggested_followups": [
    "Mera sabse zyada kharcha kis category mein hua?",
    "Agar food delivery 30% kam karun toh kitna bachega?"
  ],
  "data_snapshot_used": {
    "total_available": 7200.0,
    "safe_to_spend": 2000.0,
    "safe_per_week": 2000.0,
    "safe_per_day": 285.71,
    "reserved_commitments": 3700.0,
    "emergency_reserve": 1000.0,
    "pending_goal_contributions": 500.0
  },
  "fallback_used": false
}
```
**Errors:** `503 STT_UNAVAILABLE`, `422 VALIDATION_ERROR`.
