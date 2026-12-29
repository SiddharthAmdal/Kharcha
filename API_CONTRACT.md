# Kharcha — Production REST API Contract (`API_CONTRACT.md`)

> **Version:** `v1.0.0` (Synced with Live Production Backend)
> **Production Base URL:** `https://kharcha-production-8d031281.up.railway.app`
> **API Prefix:** `/api/v1` (plus root `/health` and `/api/sarvam/{path:path}`)
> **Local Dev Base URL:** `http://127.0.0.1:8000/api/v1`
> **Live OpenAPI / Swagger UI:** `https://kharcha-production-8d031281.up.railway.app/docs`

This document is the authoritative contract for every route, auth header, request payload, response shape, and status code implemented in `backend/`.

---

## 1. Global Conventions & Authentication

| Convention | Specification |
| :--- | :--- |
| **Currency Format** | Plain JSON numbers (`float`) in **INR** rounded to 2 decimal places (e.g., `2250.0`, `642.5`). Never formatted strings like `"₹2,250"`. |
| **Probabilities / Confidence** | Float in `[0.0, 1.0]` rounded to 4 decimal places. `BUY + WAIT + AVOID = 1.0`. |
| **Dates & Timestamps** | Calendar dates: `YYYY-MM-DD`. Timestamps: ISO 8601 UTC `YYYY-MM-DDTHH:MM:SSZ`. |
| **JWT Authentication** | Optional `Authorization: Bearer <jwt>` (HS256, 7-day expiry) on all user-scoped `/api/v1/*` routes; **required** on `/api/v1/auth/me` and `/api/v1/auth/onboarding`. Invalid/expired tokens return `401`. |
| **Zero-Friction Demo Fallback** | When `Authorization` is omitted, requests scope to `X-Demo-Session: <id>` if provided, or default to `"kharcha_demo_user"` (Aarav Sharma's pre-seeded college ledger). |
| **Voice Tools Auth** | `X-Voice-Agent-Key: <secret>` verified in constant time against `VOICE_AGENT_TOOLS_KEY` on `/api/v1/voice-tools/*` (returns `401` on mismatch when configured; open in local dev when unset). |
| **Indus Cowork Auth** | `X-Cowork-Key: <secret>` verified in constant time against `COWORK_API_KEY` on `GET /api/v1/cowork/weekly-digest` (returns `401` on mismatch when configured; open in local dev when unset). |
| **Audio Output (TTS)** | Base64-encoded WAV in `audio_base64` with `audio_mime_type: "audio/wav"`. `null` if TTS was not requested or degraded cleanly. |
| **Audio Input (STT / Cloning)** | `multipart/form-data` supporting `audio/wav`, `audio/webm`, `audio/mpeg`, `audio/mp4`, `audio/ogg` (max `10 MB`). Processed strictly in-memory. |
| **Image / PDF Input (Document AI)** | `multipart/form-data` supporting `image/png`, `image/jpeg`, `image/webp` (max `5 MB`) and `application/pdf` on `/api/v1/ingest/receipt`. Processed strictly in-memory. |

### Standard Error Response Shape
```json
{
  "error": "ERROR_CODE",
  "message": "Human-readable explanation safe to display in UI."
}
```

**Error Codes:** `VALIDATION_ERROR` (`422`), `UNAUTHORIZED` / `INVALID_TOKEN` / `TOKEN_EXPIRED` / `INVALID_CREDENTIALS` (`401`), `EMAIL_EXISTS` (`409`), `INVALID_STATE_TRANSITION` (`409`), `NOT_FOUND` (`404`), `RAW_STATEMENT_REJECTED` (`400`), `PII_DETECTED` (`422`), `OCR_EXTRACTION_FAILED` (`422`), `SARVAM_NOT_CONFIGURED` (`503`), `UPSTREAM_UNREACHABLE` (`502`), `INTERNAL_ERROR` (`500`).

---

## 2. Shared Enums & Core Objects

### Enums (`backend/schemas/common.py`)
- **`transaction_type`:** `"expense"` | `"income"` | `"refund"` | `"transfer"` | `"atm_withdrawal"` | `"cash_deposit"` | `"bill_payment"`
- **`account`:** `"bank"` | `"cash"`
- **`category`:** `"food_dining"` | `"groceries"` | `"transport"` | `"rent_utilities"` | `"academics"` | `"shopping"` | `"entertainment"` | `"electronics"` | `"health"` | `"subscriptions"` | `"cash_reconciliation"` | `"transfer"` | `"income_allowance"` | `"refund"` | `"other"`
- **`verification_status`:** `"verified"` | `"high_confidence"` | `"needs_review"` | `"user_estimated"` | `"manual"`
- **`transaction_source`:** `"seed"` | `"statement"` | `"receipt_ocr"` | `"cash_checkin"` | `"manual"` | `"shield_purchase"`
- **`recommendation`:** `"BUY"` | `"WAIT"` | `"AVOID"`
- **`urgency`:** `"low"` | `"medium"` | `"high"`
- **`shield_status`:** `"cooling_off"` | `"still_considering"` | `"purchased"` | `"abandoned"` | `"resisted"`
- **`scenario_type`:** `"purchase_impact"` | `"spending_reduction"` | `"unexpected_expense"` | `"goal_plan"`
- **Supported `language_code` values:** `"en-IN"`, `"hi-IN"`, `"ta-IN"`, `"te-IN"`, `"kn-IN"`, `"ml-IN"`, `"mr-IN"`, `"bn-IN"`, `"gu-IN"`, `"pa-IN"`, `"od-IN"`

### `FinancialSnapshot`
```json
{
  "as_of": "2026-12-27T14:30:00Z",
  "cycle_start_date": "2026-12-01",
  "cycle_end_date": "2026-12-31",
  "days_remaining_in_cycle": 5,
  "monthly_allowance": 10000.0,
  "bank_balance": 6600.0,
  "cash_balance": 850.0,
  "total_available": 7450.0,
  "reserved_commitments": 3700.0,
  "emergency_reserve": 1000.0,
  "pending_goal_contributions": 500.0,
  "safe_to_spend": 2250.0,
  "deficit_below_floor": 0.0,
  "safe_per_day": 450.0,
  "safe_per_week": 2250.0,
  "total_income_this_cycle": 10000.0,
  "total_spent_this_cycle": 2750.0,
  "unreviewed_inbox_count": 1
}
```
> **Canonical Safe-to-Spend Formula:** `max(0, (bank_balance + cash_balance) - reserved_commitments - emergency_reserve - pending_goal_contributions)` (all intermediate arithmetic unrounded in `backend/services/finance_engine.py`).

### `TransactionResponse`
```json
{
  "id": "txn_seed_03",
  "date": "2026-12-22",
  "account": "bank",
  "type": "expense",
  "category": "food_dining",
  "amount": 245.0,
  "merchant": "Swiggy",
  "raw_description": "UPI/SWIGGY/[MASKED_ID]/ORDER",
  "verification_status": "verified",
  "confidence": 0.96,
  "source": "seed",
  "is_duplicate": false,
  "duplicate_of_id": null,
  "refund_of_id": null,
  "commitment_id": null,
  "date_confirmed": true,
  "is_regretted": true,
  "regret_note": "Late night craving, wasn't worth it",
  "created_at": "2026-12-22T23:45:00Z"
}
```

---

## 3. Health & Platform

### `GET /health`
Railway / container liveness check.
- **200 OK:** `{ "status": "ok" }`

### `GET /api/v1/health`
- **200 OK:**
```json
{
  "status": "ok",
  "service": "kharcha-api",
  "version": "1.0.0",
  "sarvam_configured": true
}
```

---

## 4. Authentication, Onboarding, Profiles & Demo Mode

### `POST /api/v1/auth/register`
Creates a multi-tenant user account (`users`), initializes a clean `UserProfile` (`session_id = user_id`), and creates optional initial `SavingsGoal` rows.
- **Request (`application/json`):**
```json
{
  "email": "priya@college.edu",
  "password": "password123",
  "name": "Priya Sharma",
  "monthly_budget": 15000.0,
  "bank_balance": 8000.0,
  "cash_balance": 1200.0,
  "emergency_reserve": 1500.0,
  "custom_categories": ["Chai & Snacks", "PG / Rent"],
  "goals": [
    {
      "title": "New Laptop",
      "target_amount": 45000.0,
      "current_amount": 0.0,
      "monthly_pledge": 2000.0,
      "target_date": null
    }
  ]
}
```
- **201 Created:**
```json
{
  "access_token": "<hs256_jwt>",
  "token_type": "bearer",
  "user": {
    "id": "usr_a1b2c3d4e5f60718",
    "email": "priya@college.edu",
    "name": "Priya Sharma",
    "custom_categories": ["Chai & Snacks", "PG / Rent"],
    "created_at": "2026-12-27T10:00:00Z",
    "profile": {
      "monthly_budget": 15000.0,
      "bank_balance": 8000.0,
      "cash_balance": 1200.0,
      "emergency_reserve": 1500.0,
      "preferred_language": "en-IN",
      "goals_count": 1
    }
  }
}
```
- **Errors:** `409 EMAIL_EXISTS`, `422 VALIDATION_ERROR`.

### `POST /api/v1/auth/login`
- **Request:** `{ "email": "priya@college.edu", "password": "password123" }`
- **200 OK:** Same `AuthTokenResponse` shape as `/register`.
- **Errors:** `401 INVALID_CREDENTIALS`.

### `GET /api/v1/auth/me`
- **Headers:** `Authorization: Bearer <jwt>` (**required**)
- **200 OK:** `{ "user": { ... }, "snapshot": FinancialSnapshot }`
- **Errors:** `401 UNAUTHORIZED` / `INVALID_TOKEN` / `TOKEN_EXPIRED`.

### `PUT /api/v1/auth/onboarding`
Updates the authenticated user's profile balances, budget, emergency reserve, custom categories, and savings goals (Steps 1–2 of the onboarding wizard; Step 3 reuses `POST /api/v1/ingest/receipt`).
- **Headers:** `Authorization: Bearer <jwt>` (**required**)
- **Request:** All fields optional: `{ "name", "monthly_budget", "bank_balance", "cash_balance", "emergency_reserve", "custom_categories", "goals" }`.
- **200 OK:** `{ "user": { ... }, "snapshot": FinancialSnapshot }`.

### `POST /api/v1/auth/logout`
Clears any active Call Kharcha caller handoff back to `kharcha_demo_user`.
- **200 OK:** `{ "status": "ok", "message": "Signed out cleanly." }`

### `POST /api/v1/demo/reset`
Resets the demo ledger (`kharcha_demo_user` or `X-Demo-Session`) back to Aarav Sharma's seeded baseline. Never wipes a registered user's account (if called with a registered user's JWT, resets `kharcha_demo_user` only).
- **200 OK:** `{ "reset": true, "session_id": "kharcha_demo_user", "persona_name": "Aarav Sharma", "message": "Demo persona reset to baseline state.", "snapshot": FinancialSnapshot }`

### `GET /api/v1/profile` & `PATCH /api/v1/profile`
Reads or updates `name`, `monthly_allowance`, `emergency_reserve`, and `commitments` (`FixedCommitmentInput[]`).
- **200 OK (`ProfileResponse`):** `{ "session_id", "name", "persona_tag", "monthly_allowance", "emergency_reserve", "cycle_start_day", "opening_bank_balance", "opening_cash_balance", "preferred_language", "cloned_voice_id", "cloned_voice_name", "commitments": [...] }`

### `GET /api/v1/languages` & `PATCH /api/v1/profile/language`
- **`GET /api/v1/languages` (200 OK):** `{ "default_language": "en-IN", "languages": [{ "code": "hi-IN", "name": "Hindi", "native_name": "हिन्दी" }, ...] }` (English + 10 Indian languages).
- **`PATCH /api/v1/profile/language`:** Request `{ "preferred_language": "hi-IN" }` → **200 OK:** `{ "session_id", "preferred_language", "language_name" }`.

---

## 5. Dashboard & Core Ledger

### `GET /api/v1/dashboard`
- **200 OK (`DashboardResponse`):**
```json
{
  "snapshot": { "...": "FinancialSnapshot" },
  "commitments_upcoming": [{ "id": "...", "title": "PG Rent", "amount": 2500.0, "due_date": "2026-12-28", "category": "rent_utilities", "is_paid": false }],
  "category_breakdown": [{ "category": "food_dining", "amount": 857.0, "percentage_of_spend": 31.16, "transaction_count": 5 }],
  "spending_trend": [{ "date": "2026-12-22", "bank_spent": 245.0, "cash_spent": 0.0, "total_spent": 245.0 }],
  "goals_summary": [{ "id": "goal_laptop_01", "title": "Coding Laptop", "target_amount": 45000.0, "current_amount": 18000.0, "monthly_pledge": 500.0, "contributed_this_cycle": 0.0, "progress_percent": 40.0, "target_date": "2027-06-01" }],
  "shield_summary": { "active_cooling_count": 1, "active_cooling_value": 1299.0, "abandoned_count": 1, "total_saved_abandoned": 899.0 },
  "money_saved_by_resisting": 899.0,
  "impulses_dodged_count": 1,
  "total_owed_to_you": 450.0,
  "total_you_owe": 300.0,
  "net_split_balance": 150.0,
  "true_safe_to_spend_after_splits": 2400.0,
  "recent_transactions": [ "...TransactionResponse[]" ],
  "insights": [{ "type": "...", "severity": "info|warning|positive", "text": "..." }]
}
```
> `true_safe_to_spend_after_splits = max(0, safe_to_spend + total_owed_to_you - total_you_owe)`.

### `GET /api/v1/transactions`
- **Query Params (all optional):** `account`, `type`, `category`, `verification_status`, `include_duplicates` (default `true`), `date` (`YYYY-MM-DD`), `range` (`today|week|month|all`), `needs_date_confirmation` (`bool`), `start_date`, `end_date`, `limit` (`1..200`, default `50`), `offset` (default `0`).
- **200 OK:** `{ "total_count": 19, "unreviewed_count": 1, "backlog_count": 0, "items": TransactionResponse[] }`

### `POST /api/v1/transactions`
- **Request:** `{ "date", "account", "type", "category", "amount", "merchant", "raw_description?", "refund_of_id?", "commitment_id?", "date_confirmed?", "source?" }` (accepts friendly aliases like `upi`/`card` → `bank`, `debit` → `expense`, `credit` → `income`).
- **201 Created:** `{ "transaction": TransactionResponse, "snapshot": FinancialSnapshot }`

### `PATCH /api/v1/transactions/{transaction_id}`
- **Request:** Partial update of `date`, `account`, `category`, `merchant`, `amount`, `type`, `verification_status`, `is_duplicate`, `refund_of_id`, `date_confirmed`.
- **200 OK:** `{ "transaction": TransactionResponse, "snapshot": FinancialSnapshot }`

### `PATCH /api/v1/transactions/{transaction_id}/date`
Confirms a date on a Date Backlog item (`date_confirmed = true`).
- **Request:** `{ "date": "2026-12-25" }`
- **200 OK:** `{ "transaction": TransactionResponse, "snapshot": FinancialSnapshot }`

### `PATCH /api/v1/transactions/{transaction_id}/regret`
Flags or unflags a transaction in **Regret Memory** (user-scoped).
- **Request:** `{ "is_regretted": true, "regret_note": "Wore once, total impulse buy" }`
- **200 OK:** `{ "transaction": TransactionResponse, "regret_summary": RegretSummaryResponse }`

### `DELETE /api/v1/transactions/{transaction_id}`
- **200 OK:** `{ "deleted_id": "...", "snapshot": FinancialSnapshot }`

---

## 6. Local-First Statement & Receipt / PDF Ingestion

### `GET /api/v1/ingest/sample-statement`
Returns pre-redacted Indian student demo rows + `redaction_summary` (`stripped_fields`, `masked_tokens_count`).
- **200 OK:** `{ "source_label", "redaction_summary": { "stripped_fields": [...], "masked_tokens_count": 6 }, "rows": [{ "date", "type": "DEBIT|CREDIT", "amount", "desc" }] }`

### `POST /api/v1/ingest/statement`
- **Strictly `application/json` only.** Any `multipart/form-data` or raw file upload is rejected immediately with `400 RAW_STATEMENT_REJECTED`.
- Secondary server-side `pii_guard.py` rejects unmasked PAN, IFSC, 10+ digit account/UTR numbers, or emails with `422 PII_DETECTED`.
- **Request:** `{ "source_label": "statement_redacted.csv", "rows": [{ "date": "2026-12-25", "type": "DEBIT", "amount": 199.0, "desc": "UPI/SPOTIFY/[MASKED_ID]" }] }`
- **201 Created:** `{ "imported_count", "duplicates_flagged_count", "needs_review_count", "atm_transfers_detected", "fallback_used", "transactions": TransactionResponse[], "snapshot": FinancialSnapshot }`

### `POST /api/v1/ingest/receipt`
In-memory Sarvam Document AI extraction for UPI screenshots, shop receipts, product pages, and multi-row PDF bank statements (hardened to reject raw PDF metadata noise with `422 OCR_EXTRACTION_FAILED`).
- **Request (`multipart/form-data`):** `file` (image or PDF), `account` (optional `bank|cash`), `auto_save` (optional bool, default `true`).
- **201 Created:** `{ "extracted": ExtractedReceiptData, "extracted_items": ExtractedReceiptData[], "is_pdf_statement": bool, "is_suspected_duplicate": bool, "duplicate_of_id": str|null, "saved_transaction": TransactionResponse|null, "saved_transactions": TransactionResponse[], "snapshot": FinancialSnapshot, "fallback_used": bool }`

---

## 7. Cash Check-In & Udhaar Splits

### `POST /api/v1/cash/checkin/parse`
Read-only Hinglish/English preview (never mutates DB). Supports `application/json` (`{ "text", "reference_date?", "actual_cash_on_hand?" }`) OR `multipart/form-data` (`audio` via `saaras:v4`, `reference_date?`, `actual_cash_on_hand?`). Routes per-item `account` (`"bank"` for UPI/GPay/PhonePe/card vs `"cash"` for cash/wallet).
- **200 OK:** `{ "transcript", "detected_language", "current_cash_balance", "parsed_items": [{ "temp_id", "date", "account": "bank|cash", "type", "category", "amount", "merchant", "description", "confidence", "date_confirmed" }], "total_parsed_spend", "projected_cash_after_items", "detected_actual_cash_on_hand", "reconciliation_delta", "reconciliation_note", "fallback_used" }`

### `POST /api/v1/cash/checkin/confirm`
Persists confirmed items (respecting per-item `account`) and writes an explicit `cash_reconciliation` delta transaction when `actual_cash_on_hand` is provided.
- **Request:** `{ "items": [{ "date", "account": "bank|cash", "type", "category", "amount", "merchant", "description?", "date_confirmed?" }], "actual_cash_on_hand?": 600.0 }`
- **201 Created:** `{ "saved_transactions": TransactionResponse[], "reconciliation_applied": bool, "reconciliation_amount": float, "snapshot": FinancialSnapshot }`

### `POST /api/v1/splits/parse`, `POST /api/v1/splits/confirm`, `GET /api/v1/splits`, `PATCH /api/v1/splits/{split_id}/settle`
- **`POST /api/v1/splits/parse`:** Accepts JSON `{ "text" }` OR `multipart/form-data` (`audio` via `saaras:v4`). Read-only preview → **200 OK:** `{ "transcript", "detected_language", "parsed_splits": [{ "temp_id", "person_name", "amount", "direction": "owed_to_you|you_owe", "description", "confidence" }], "fallback_used" }`.
- **`POST /api/v1/splits/confirm`:** Request `{ "items": [{ "person_name", "amount", "direction": "owed_to_you|you_owe", "description?" }] }` → **201 Created:** `{ "saved_splits", "total_owed_to_you", "total_you_owe", "net_split_balance", "true_safe_to_spend_after_splits", "snapshot" }`.
- **`GET /api/v1/splits`:** **200 OK:** `{ "total_owed_to_you", "total_you_owe", "net_split_balance", "true_safe_to_spend_after_splits", "open_splits", "settled_splits" }`.
- **`PATCH /api/v1/splits/{split_id}/settle`:** Marks split settled → **200 OK:** `{ "split", "total_owed_to_you", "total_you_owe", "net_split_balance", "true_safe_to_spend_after_splits", "snapshot" }`.

---

## 8. Impulse Purchase Engine & 48-Hour Impulse Shield

### `POST /api/v1/purchase/assess` *(alias: `POST /api/v1/purchase/evaluate`)*
Supports BOTH `application/json` (`{ "item_name", "amount", "category?", "account?", "urgency?", "notes?", "language_code?", "include_tts?", "use_cloned_voice?" }`) AND `multipart/form-data` (`image` product screenshot + optional overrides). Combines deterministic `affordability_math`, `sarvam-prism` probabilities, `sarvam-105b-conversations` explanation (injecting **Regret Memory** reminders on `WAIT`/`AVOID`), optional Mayura translation, and optional Bulbul / Content Studio cloned-voice audio.
- **200 OK (`PurchaseAssessResponse`):** `{ "assessment_id", "input_source": "manual|screenshot", "item", "recommendation": "BUY|WAIT|AVOID", "probabilities": { "BUY", "WAIT", "AVOID" }, "affordability_math", "explanation": { "headline", "reasoning", "suggested_action" }, "can_park_in_shield", "requires_convince_me_gate", "fallback_used", "language_code", "translation_fallback", "audio_base64", "audio_mime_type", "tts_available", "voice_source": "bulbul|cloned_voice|null", "created_at" }`

### `POST /api/v1/purchase/{assessment_id}/override`
*"Convince Me First"* gate. Accepts JSON `{ "reason_text", "include_tts?", "language_code?", "use_cloned_voice?" }` OR `multipart/form-data` (`audio` transcribed via **Sarvam Dictate** with SQLite goal/merchant keyterms).
- **200 OK (`PurchaseOverrideResponse`):** `{ "assessment_id", "user_transcript", "excuse_evaluation": { "justification_score", "detected_triggers", "updated_recommendation", "updated_probabilities", "gate_outcome": "OVERRIDE_GRANTED|COOLDOWN_RECOMMENDED|HARD_WARNING" }, "coach_response", "audio_base64", "audio_mime_type", "tts_available", "voice_source", "language_code", "translation_fallback", "fallback_used" }`

### `GET /api/v1/shield`, `POST /api/v1/shield`, `PATCH /api/v1/shield/{shield_id}`
- **`GET /api/v1/shield`:** Optional query `status` / `status_filter` → **200 OK:** `{ "summary": ShieldFullSummary, "items": ShieldItemResponse[] }`.
- **`POST /api/v1/shield`:** Request `{ "assessment_id?", "item_name?", "amount?", "category?", "notes?" }` → locks item for 48 hours (`cooling_off_until = created_at + 48h`) → **201 Created:** `{ "item", "summary" }`.
- **`PATCH /api/v1/shield/{shield_id}`:** Request `{ "status", "record_transaction?": true, "account?": "bank", "notes?" }` → enforces valid transitions (`409 INVALID_STATE_TRANSITION`) → **200 OK:** `{ "item", "summary", "created_transaction", "snapshot" }`.

### `POST /api/v1/impulse/{item_id}/resist`
Marks an active shield item `"resisted"` and optionally boosts a savings goal atomically.
- **Request:** `{ "boost_goal_id": "goal_laptop_01" }` (optional / nullable)
- **200 OK:** `{ "item": ShieldItemResponse, "saved_amount": float, "boosted_goal": dict|null, "money_saved_by_resisting": float, "impulses_dodged_count": int, "snapshot": FinancialSnapshot }`

---

## 9. Goals, What-If Simulator & Push 2 Intelligence

### `GET/POST /api/v1/goals`, `PATCH/DELETE /api/v1/goals/{goal_id}`
- **`GET /api/v1/goals` (200 OK):** `{ "items": GoalResponse[] }`
- **`POST /api/v1/goals` (201 Created):** Request `{ "title", "target_amount", "current_amount?", "monthly_pledge?", "target_date?" }` → `{ "goal", "snapshot" }`.
- **`PATCH /api/v1/goals/{goal_id}` (200 OK):** Request `{ "title?", "target_amount?", "monthly_pledge?", "add_contribution?", "deduct_from_account?", "target_date?", "is_active?" }` → `{ "goal", "snapshot" }`.
- **`DELETE /api/v1/goals/{goal_id}` (200 OK):** `{ "deleted_id", "snapshot" }`.

### `POST /api/v1/simulate`
Pure deterministic read-only What-If simulator (never mutates DB).
- **Request:** `{ "scenario_type": "purchase_impact|spending_reduction|unexpected_expense|goal_plan", "params": { ... } }`
- **200 OK:** `{ "scenario_type", "baseline_snapshot", "projected", "timeline_projection", "summary_text" }`

### `GET /api/v1/insights/leaks`
Deterministic Silent Leaks + **Unusual Spikes & Anomaly Detection**.
- **200 OK (`SilentLeaksResponse`):**
```json
{
  "as_of": "2026-12-27T14:30:00Z",
  "late_night_spends": { "count": 2, "total_amount": 565.0, "merchants": ["Swiggy", "Zomato"] },
  "recurring_leaks": { "count": 2, "estimated_monthly_total": 358.0, "estimated_annual_total": 4296.0, "items": [...] },
  "micro_spend_leaks": { "count": 5, "total_amount": 747.0, "merchants": [...] },
  "total_leak_exposure": 1670.0,
  "anomalies": [
    {
      "transaction_id": "txn_...",
      "merchant": "Fancy Steakhouse",
      "category": "food_dining",
      "amount": 950.0,
      "direction": "debit",
      "date": "2026-12-13",
      "multiplier": 8.6,
      "reason": "8.6x your usual Food & Dining spend"
    }
  ]
}
```

### `GET /api/v1/insights/regrets`
- **200 OK (`RegretSummaryResponse`):**
```json
{
  "regret_count": 3,
  "regret_total": 777.0,
  "regret_rate_pct": 25.1,
  "top_regret_category": "food_dining",
  "recent_regrets": [
    { "transaction_id": "txn_seed_03", "merchant": "Swiggy", "amount": 245.0, "category": "food_dining", "date": "2026-12-22", "note": "Late night craving, wasn't worth it" }
  ]
}
```

### `GET /api/v1/insights/personality`
- **Query Params:** `language_code` (optional, translated via Mayura when != `en-IN`).
- **200 OK (`FinancialPersonalityResponse`):**
```json
{
  "archetype_name": "Midnight Swiggy Bandit",
  "tagline": "Your willpower goes to sleep right around 11 PM.",
  "badge_emoji": "🌙",
  "traits": ["...", "...", "..."],
  "risk_score": 68,
  "roast_one_liner": "...",
  "language_code": "en-IN",
  "translation_fallback": false,
  "fallback_used": false
}
```

### `GET /api/v1/insights/forecast`
Deterministic 30/60/90-day forecast across 3 scenarios (`current_pace`, `cut_leaks`, `impulse_shield_zero_regret`).
- **200 OK (`FinancialForecastResponse`):**
```json
{
  "as_of": "2026-12-27T14:30:00Z",
  "starting_balance": 7450.0,
  "monthly_allowance": 10000.0,
  "top_goal_name": "Coding Laptop",
  "top_goal_remaining": 27000.0,
  "scenarios": [
    {
      "scenario_key": "cut_leaks",
      "label": "Cut Leaks",
      "description": "...",
      "daily_burn_rate": 62.5,
      "monthly_savings_delta": 1296.5,
      "day_30": 11875.0,
      "day_60": 16300.0,
      "day_90": 20725.0,
      "runway_days": 119,
      "top_goal_name": "Coding Laptop",
      "top_goal_eta_days": 451,
      "days_saved_on_goal": 1169
    }
  ]
}
```

### `GET /api/v1/briefing/weekly`
- **Query Params:** `language_code?`, `include_tts` (default `true`), `use_cloned_voice` (default `false`).
- **200 OK (`WeeklyBriefingResponse`):** `{ "script", "language_code", "translation_fallback", "audio_base64", "audio_mime_type", "tts_available", "voice_source", "fallback_used", "digest_payload": { ... } }`

---

## 10. AI Financial Assistant, Roast Arena & Voice Cloning

### `POST /api/v1/assistant/query`
- **Request:** `{ "query": "What is my safe to spend right now?", "conversation_history": [], "include_tts": false, "language_code": "en-IN" }`
- **200 OK (`AssistantQueryResponse`):** `{ "query", "answer", "audio_base64", "audio_mime_type", "tts_available", "suggested_followups", "data_snapshot_used", "language_code", "translation_fallback", "fallback_used" }`

### `POST /api/v1/assistant/voice`
- **Request (`multipart/form-data`):** `audio` (WAV/WebM/MP3), `language_code?`, `conversation_history_json?`.
- **200 OK (`AssistantVoiceResponse`):** `{ "transcript", "detected_language", "answer", "audio_base64", "audio_mime_type", "tts_available", "suggested_followups", "data_snapshot_used", "language_code", "translation_fallback", "fallback_used" }`

### `POST /api/v1/assistant/roast`
Token Factory (`glm5.3-flash`) leak- & regret-aware spending roast.
- **Request:** `{ "tone": "strict_ca|desi_mom|brutal_honest", "language_code?": "en-IN", "include_tts": false }`
- **200 OK (`AssistantRoastResponse`):** `{ "tone", "model_used", "roast", "actionable_cut", "audio_base64", "audio_mime_type", "tts_available", "data_snapshot_used", "language_code", "translation_fallback", "fallback_used" }`

### `POST /api/v1/voice/clone` & `DELETE /api/v1/voice/clone`
Content Studio Instant Voice Cloning (*"Future-Self / Mom Mode"*).
- **`POST /api/v1/voice/clone` (`multipart/form-data`):** `audio` (10–15s WAV/MP3 consent clip), `name` (default `"Future Me"`), `language_code` (default `"en-IN"`).
  - **200 OK:** `{ "cloned": true, "session_id", "cloned_voice_id", "cloned_voice_name", "language_code", "message" }`
- **`DELETE /api/v1/voice/clone`:** Deletes remote Sarvam voice & clears profile fields → **200 OK:** `{ "deleted": true, "session_id", "message" }`.

---

## 11. Sarvam Voice Agents Proxy, Active-Caller Handoff & 5 Live Voice Tools

### Server-Side Level 1 Passthrough: `GET|POST|PUT|PATCH|DELETE /api/sarvam/{path:path}` *(and `/api/sarvam/`)*
- Proxies `@sarvam/voice-agents-embed@1.0.0` runtime requests verbatim to `https://apps.sarvam.ai/api/app-runtime/{path}`.
- Strips any client key and injects `X-API-Key` server-side from `SARVAM_VOICE_AGENTS_API_KEY` (never exposed to browser).
- Returns upstream status code, `Content-Type`, and body verbatim (`503 SARVAM_NOT_CONFIGURED` if key missing, `502 UPSTREAM_UNREACHABLE` on network error).

### Active-Caller Handoff: `POST /api/v1/voice-tools/active-caller` & `DELETE /api/v1/voice-tools/active-caller`
- **`POST /api/v1/voice-tools/active-caller`:**
  - **Headers:** `Authorization: Bearer <jwt>` (optional).
  - When authenticated, registers `current_user.id` in the server active-caller store with a **15-minute TTL**. When called without a JWT (Demo Mode / logout), clears the active caller back to `"kharcha_demo_user"`.
  - **200 OK:** `{ "status": "ok", "user_id": "usr_... | kharcha_demo_user" }`
- **`DELETE /api/v1/voice-tools/active-caller`:** Clears active caller → **200 OK:** `{ "status": "ok", "user_id": "kharcha_demo_user" }`.
- **Resolution Rule on all 7 Voice Tools below:** If `user_id` is omitted, `"auto"`, or `"kharcha_demo_user"` AND a non-expired active caller exists in `users`, the tool automatically resolves to that logged-in user's ledger; otherwise it falls back to `"kharcha_demo_user"`. Explicit non-demo `user_id` values are always honored directly.

### Tool 1 (`get_user_financial_context`): `GET /api/v1/voice-tools/context`
- **Headers:** `X-Voice-Agent-Key` (when `VOICE_AGENT_TOOLS_KEY` is set)
- **Query Params:** `user_id` (optional)
- **200 OK:**
```json
{
  "user_id": "kharcha_demo_user",
  "user_name": "Aarav Sharma",
  "safe_to_spend": 2250.0,
  "bank_balance": 6600.0,
  "cash_balance": 850.0,
  "monthly_spent": 2750.0,
  "top_goal_name": "Coding Laptop",
  "top_goal_remaining": 27000.0,
  "pending_udhaar_owed_to_me": 450.0,
  "pending_udhaar_i_owe": 300.0,
  "active_shield_count": 1,
  "regret_total": 777.0,
  "regret_count": 3,
  "briefing_summary": "Hi Aarav, your safe to spend right now is ₹2,250..."
}
```

### Tool 2 (`evaluate_purchase`): `POST /api/v1/voice-tools/evaluate`
- **Headers:** `X-Voice-Agent-Key`
- **Request:** `{ "user_id?": "kharcha_demo_user", "item_name": "Sony Headphones", "amount": 2500.0, "category?": "electronics" }`
- **200 OK:**
```json
{
  "verdict": "WAIT",
  "safe_to_spend_after": 0.0,
  "goal_delay_days": 15,
  "spoken_advice": "I recommend waiting on Sony Headphones for ₹2,500... You already regretted ₹777 of impulse buys this month including Swiggy. Want me to lock it in your 48 hour Impulse Shield?"
}
```

### Tool 3 (`add_to_impulse_shield`): `POST /api/v1/voice-tools/shield`
- **Headers:** `X-Voice-Agent-Key`
- **Request:** `{ "user_id?": "kharcha_demo_user", "item_name": "Sony Headphones", "amount": 2500.0, "category?": "electronics", "note?": "Wait 48h" }`
- **201 Created:**
```json
{
  "shield_id": "shd_a1b2c3d4e5",
  "status": "locked",
  "unlock_at": "2026-12-29T14:30:00Z",
  "spoken_confirmation": "Done! I locked Sony Headphones for ₹2,500 in your 48 hour Impulse Shield. Check back in two days to see if you still want it."
}
```

### Tool 4 (`log_expense`): `POST /api/v1/voice-tools/expense`
- **Headers:** `X-Voice-Agent-Key`
- **Request:** `{ "user_id?": "kharcha_demo_user", "amount": 200.0, "merchant": "Third Wave Coffee", "category?": "food", "payment_mode?": "upi", "note?": "Iced latte" }`
- **Duplicate Guard:** If an identical `merchant` + `amount` was logged within the last **15 seconds**, returns the existing transaction without double-inserting.
- **201 Created:**
```json
{
  "transaction_id": "txn_a1b2c3d4e5",
  "new_safe_to_spend": 2050.0,
  "spoken_confirmation": "Logged ₹200 at Third Wave Coffee from bank UPI. Your updated safe to spend is ₹2,050."
}
```

### Tool 5 (`delete_expense`): `POST /api/v1/voice-tools/delete-expense`
- **Headers:** `X-Voice-Agent-Key`
- **Request:** `{ "user_id?": "kharcha_demo_user", "expense_id?": "txn_...", "merchant?": "Filter Coffee", "description?": "coffee", "amount?": 250.0 }` (matches the single most recent qualifying transaction for the active user).
- **Protected-Source Guard (`403 PROTECTED_SOURCE`):** Strictly refuses deletion if the matched transaction's `source` is in `{ "statement", "receipt", "receipt_ocr", "upi_screenshot", "document_ai" }`. Returns `404 NOT_FOUND` if no matching transaction exists for the active user.
- **200 OK:**
```json
{
  "deleted": true,
  "deleted_transaction": {
    "id": "txn_a1b2c3d4e5",
    "merchant": "Filter Coffee",
    "amount": 250.0,
    "account": "bank",
    "category": "food_dining",
    "source": "voice"
  },
  "new_safe_to_spend": 2250.0,
  "spoken_confirmation": "Removed ₹250 at Filter Coffee from your ledger. Your updated safe to spend is ₹2,250."
}
```

### Tool 6 (`log_friend_split`): `POST /api/v1/voice-tools/split`
- **Headers:** `X-Voice-Agent-Key`
- **Request:** `{ "user_id?": "kharcha_demo_user", "friend_name": "Meera", "amount": 350.0, "direction?": "owed_to_me|i_owe", "note?": "Cab share" }`
- **201 Created:**
```json
{
  "split_id": "spl_a1b2c3d4e5",
  "spoken_confirmation": "Got it, I noted in your splits ledger that you owe Meera ₹350."
}
```

### Tool 7 (`query_expenses`): `POST /api/v1/voice-tools/expenses`
- **Headers:** `X-Voice-Agent-Key`
- **Request (all fields optional):** `{ "user_id?": "kharcha_demo_user", "merchant?": "Swiggy", "category?": "food_dining", "days?": 30, "only_regrets?": false, "limit?": 15 }` (`limit` clamped between `1` and `25`; totals and breakdowns are always computed deterministically over the **full** filtered match set).
- **200 OK:**
```json
{
  "transaction_count": 2,
  "total_spent": 800.0,
  "category_breakdown": [{ "category": "food_dining", "total": 800.0, "count": 2 }],
  "top_merchants": [{ "merchant": "Swiggy Instamart", "total": 480.0, "count": 1 }],
  "transactions": [
    {
      "id": "txn_...",
      "date": "2026-12-25",
      "merchant": "Swiggy Instamart",
      "amount": 480.0,
      "category": "food_dining",
      "source": "manual",
      "is_regret": false,
      "regret_note": null
    }
  ],
  "spoken_summary": "You have 2 Swiggy expenses totaling ₹800. Your most recent was ₹480 at Swiggy Instamart on Dec 25.",
  "categories_text": "food_dining: ₹800 (2)",
  "top_merchants_text": "Swiggy Instamart: ₹480 (1), Swiggy: ₹320 (1)",
  "transactions_text": "2026-12-25 Swiggy Instamart ₹480 [food_dining, manual]; 2026-12-20 Swiggy ₹320 [food_dining, manual]"
}
```

---

## 12. Indus Cowork Custom API

### `GET /api/v1/cowork/weekly-digest`
Powers the [`cowork/kharcha-weekly-spend-watch/SKILL.md`](cowork/kharcha-weekly-spend-watch/SKILL.md) Indus Cowork agent.
- **Headers:** `X-Cowork-Key` (required when `COWORK_API_KEY` is configured; open in local dev when unset), optional `Authorization` / `X-Demo-Session`.
- **Query Params:** `language_code?`, `include_tts` (default `false`), `use_cloned_voice` (default `false`).
- **200 OK (`CoworkWeeklyDigestResponse`):**
```json
{
  "skill": "kharcha-weekly-spend-watch",
  "session_id": "kharcha_demo_user",
  "language_code": "en-IN",
  "digest_payload": { "...": "100% deterministic weekly digest from finance_engine.build_weekly_briefing_digest" },
  "spoken_summary": "...",
  "translation_fallback": false,
  "fallback_used": false,
  "audio_base64": null,
  "audio_mime_type": null,
  "tts_available": false,
  "voice_source": null
}
```
