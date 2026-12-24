# Kharcha — Engineering Guardrails & Architecture Rules (`RULES.md`)

> **Product:** **Kharcha** (**K**now **H**ow **A**ll **R**upees **C**an **H**elp)
> **Track:** Sarvam AI Year-End Hackathon — *Save More Money*
> **Positioning:** AI-Powered Personal Financial Reality-Check Companion & Spending Coach (India-focused). **NOT** a SEBI-registered investment, tax, or credit advisory product.

Every line of backend and frontend code generated in this repository MUST adhere to the rules below without exception.

---

## 1. Scope Boundaries & Guardrails

### In Scope (MVP Build: Dec 25–28, Deploy & Demo: Dec 29)
- **Web-First Responsive App:** Public live URL with zero login wall so hackathon judges can test immediately.
- **Pre-Loaded College Student Demo Persona + 1-Click Reset:** Instant populated state (`₹10,000` monthly allowance, separate bank & cash balances, unpaid commitments, emergency reserve, Laptop savings goal, ~18 realistic Indian transactions including a duplicate case and ATM withdrawal).
- **Local-First Redacted Statement Ingestion:** Browser-only CSV/PDF parsing & PII redaction; backend accepts **only** anonymized 4-field JSON rows (`date`, `type`, `amount`, `desc`).
- **Unified Expense Inbox & Receipt OCR:** UPI/receipt image extraction (`Sarvam Vision 2.1`), duplicate flagging, and human confirmation workflow.
- **Cash Wallet & Hinglish Check-In:** Separate cash ledger, multi-item English/Hinglish text & voice parsing (`Saaras v4` + `sarvam-105b`), preview-before-commit, and explicit cash-on-hand reconciliation.
- **Impulse Purchase Reasoning Engine:** Manual or product-screenshot input → deterministic affordability math + `sarvam-prism` calibrated `BUY` / `WAIT` / `AVOID` probabilities + `sarvam-105b` grounded explanation + *"Convince Me First"* voice/text override gate (`Bulbul v4 Flash` spoken warning).
- **48-Hour Impulse Shield:** Cooling-off wishlist with 48h countdown timer and strict savings accounting.
- **Deterministic What-If Simulator & Savings Goals:** Pure Python scenario math (`purchase_impact`, `spending_reduction`, `unexpected_expense`, `goal_plan`).
- **Grounded AI Financial Assistant:** Text and voice Q&A strictly grounded in deterministic SQL/Python snapshots.

### Explicitly Out of Scope (NEVER Build or Add)
- **NO Android APK or native SMS reading permissions.**
- **NO raw PDF or CSV bank statement file uploads to the backend.**
- **NO Vector DB / RAG embeddings over financial transactions.**
- **NO LLM arithmetic:** Never prompt an LLM to sum, subtract, project, or invent rupee balances.
- **NO blocking authentication walls** (OAuth/OTP/signup gates) that slow down demo judging. Use optional `X-Demo-Session` header isolation instead.
- **NO stock picking, mutual fund recommendations, crypto advice, or loan underwriting.**

---

## 2. Repository & Folder Structure Convention

Backend and frontend live cleanly separated in the monorepo:

```text
SarvamAIHackathon/
├── RULES.md                          # Architectural & financial integrity rules (this file)
├── API_CONTRACT.md                   # Locked REST API contract between Backend & Frontend
├── .env.example                      # Required env variable keys (never commit .env)
├── backend/
│   ├── main.py                       # FastAPI app entry, CORS, exception handlers, router mount (/api/v1)
│   ├── config.py                     # Pydantic Settings (.env loader: SARVAM_API_KEY, DATABASE_URL, CORS_ORIGINS)
│   ├── database.py                   # SQLAlchemy engine, SessionLocal, Base (SQLite kharcha.db -> Postgres ready)
│   ├── seed.py                       # Pre-loaded college student persona & POST /demo/reset seeder
│   ├── models/                       # SQLAlchemy ORM tables
│   │   ├── __init__.py
│   │   ├── profile.py                # UserProfile, FixedCommitment
│   │   ├── transaction.py            # Transaction (bank & cash ledger, duplicate & refund links)
│   │   ├── goal.py                   # SavingsGoal
│   │   └── impulse.py                # PurchaseAssessment, ImpulseShieldItem
│   ├── schemas/                      # Pydantic v2 request/response models matching API_CONTRACT.md
│   │   ├── __init__.py
│   │   ├── common.py                 # Shared enums & standard error response schema
│   │   ├── profile.py
│   │   ├── dashboard.py
│   │   ├── transaction.py
│   │   ├── ingest.py
│   │   ├── cash.py
│   │   ├── purchase.py
│   │   ├── shield.py
│   │   ├── goal_simulate.py
│   │   └── assistant.py
│   ├── services/
│   │   ├── finance_engine.py         # SINGLE SOURCE OF TRUTH for all balances, Safe-to-Spend & What-If math
│   │   ├── sarvam_service.py         # SINGLE GATEWAY for all Sarvam AI APIs + timeouts + deterministic fallbacks
│   │   └── pii_guard.py              # Secondary backend regex guard rejecting accidental PII in statement rows
│   ├── routers/                      # Thin FastAPI route controllers (no raw math or direct httpx calls here)
│   │   ├── demo_profile.py           # /demo/reset, /profile
│   │   ├── dashboard.py              # /dashboard
│   │   ├── transactions.py           # /transactions
│   │   ├── ingest.py                 # /ingest/sample-statement, /ingest/statement, /ingest/receipt
│   │   ├── cash.py                   # /cash/checkin/parse, /cash/checkin/confirm
│   │   ├── purchase.py               # /purchase/assess, /purchase/{assessment_id}/override
│   │   ├── shield.py                 # /shield
│   │   ├── goals_simulate.py         # /goals, /simulate
│   │   └── assistant.py              # /assistant/query, /assistant/voice
│   └── tests/                        # Pytest unit tests for finance_engine.py & endpoint contract checks
└── frontend/                         # Kirrthanaa's React + TypeScript + Tailwind + Recharts web client
```

**Separation of Concerns Rule:**
- `routers/` validate HTTP inputs and return Pydantic schemas.
- `services/finance_engine.py` executes 100% of SQL aggregations, balance mutations, duplicate detection, Safe-to-Spend calculations, and What-If simulations.
- `services/sarvam_service.py` is the **only** module permitted to import HTTP clients or SDKs to call Sarvam endpoints.

---

## 3. Single-Source-of-Truth Deterministic Safe-to-Spend Formula

Every module (`GET /dashboard`, `POST /purchase/assess`, `POST /simulate`, and `POST /assistant/*`) MUST call `finance_engine.compute_financial_snapshot(db, session_id)` so numbers never diverge across screens.

### Definitions
1. **`bank_balance` (float):**
   $$\text{bank\_balance} = \text{opening\_bank\_balance} + \sum \text{bank\_inflows} - \sum \text{bank\_outflows}$$
   *(Excludes `is_duplicate == True` transactions. Includes `atm_withdrawal` as a bank outflow and `cash_deposit` as a bank inflow.)*

2. **`cash_balance` (float):**
   $$\text{cash\_balance} = \text{opening\_cash\_balance} + \sum \text{cash\_inflows} - \sum \text{cash\_outflows}$$
   *(Excludes `is_duplicate == True` transactions. Includes `atm_withdrawal` as a cash inflow, `cash_deposit` as a cash outflow, and explicit `cash_reconciliation` adjustments.)*

3. **`total_available` (float):**
   $$\text{total\_available} = \text{bank\_balance} + \text{cash\_balance}$$

4. **`reserved_commitments` (float):**
   Sum of all **unpaid** fixed commitments (`is_paid == False`) due on or before `cycle_end_date` (e.g., upcoming hostel/PG rent share, mess bill, mobile/electricity bill). Once a matching `bill_payment` marks a commitment paid, it reduces `bank_balance`/`cash_balance` and is removed from `reserved_commitments` so it is never double-counted.

5. **`emergency_reserve` (float):**
   User-configured protected safety buffer stored on `UserProfile` (default for college student persona: `1000.0`, i.e., 10% of `₹10,000` monthly allowance).

6. **`pending_goal_contributions` (float):**
   Sum across active `SavingsGoal` records of remaining pledged contribution for the current cycle:
   $$\text{pending\_goal\_contributions} = \sum_{g \in \text{active\_goals}} \max(0.0,\; g.\text{monthly\_pledge} - g.\text{contributed\_this\_cycle})$$

### Canonical Safe-to-Spend Formula
```python
raw_discretionary = (
    total_available
    - reserved_commitments
    - emergency_reserve
    - pending_goal_contributions
)
safe_to_spend = round(max(0.0, raw_discretionary), 2)
deficit_below_floor = round(max(0.0, -raw_discretionary), 2)
```

### Derived Allowance Pacing Metrics (Included in Every Snapshot)
- `days_remaining_in_cycle = max(1, (cycle_end_date - today).days + 1)`
- `safe_per_day = round(safe_to_spend / days_remaining_in_cycle, 2)`
- `safe_per_week = round(min(safe_to_spend, safe_per_day * min(7, days_remaining_in_cycle)), 2)`

> **UI & AI Distinction Rule:** Always report both `total_available` (*"What's in your bank + wallet"*) and `safe_to_spend` (*"What you can actually spend guilt-free after bills, emergency buffer, and goal pledges"*).

---

## 4. Mandatory Financial Integrity Rules

1. **ATM Withdrawals (`atm_withdrawal`):** Recorded as an atomic internal transfer (`bank → cash`). Decreases `bank_balance` and increases `cash_balance` by the exact same rupee amount. **Excluded** from `total_spent_this_cycle` and `total_income_this_cycle`.
2. **Cash Deposits (`cash_deposit`):** Recorded as an atomic internal transfer (`cash → bank`). Decreases `cash_balance` and increases `bank_balance`. **Excluded** from income and expense totals.
3. **Internal Transfers (`transfer`):** Self-transfers between user's own accounts are excluded from total income and total spending analytics.
4. **Refund Accounting (`refund`):** Credits the target `account` (`bank` or `cash`). When linked via `refund_of_id` to an original `expense` transaction, category analytics net the refund against that original expense category rather than inflating `total_income_this_cycle`.
5. **Duplicate Detection & Exclusion:** Any transaction flagged `is_duplicate = True` (matched via same `date` ± 1 day, exact `amount`, same `account`, and normalized merchant/description similarity) is persisted for inbox review (`needs_review`) or dismissal, and is **strictly excluded** from all balance, category, and Safe-to-Spend calculations.
6. **Non-Resetting Cash Ledger:** `cash_balance` persists across days and missed check-ins. It NEVER silently resets to `0`. If a user counts physical notes during Cash Check-In and passes `actual_cash_on_hand`, `finance_engine.py` creates an explicit, auditable `cash_reconciliation` transaction (`verification_status = "user_estimated"`) for the exact delta (`actual_cash_on_hand - expected_cash_balance`).
7. **Provenance via `verification_status`:** Every transaction must carry one of:
   - `verified`: Confirmed by user or seeded ground-truth transaction.
   - `high_confidence`: Clean statement/OCR parse with high confidence score (≥ 0.85) and no duplicate collision.
   - `needs_review`: Ambiguous OCR/statement/voice parse or suspected duplicate awaiting user confirmation in Inbox.
   - `user_estimated`: Cash check-in estimate or cash-on-hand reconciliation delta.
   - `manual`: Directly typed by the user via manual add form.
8. **Strict Impulse Shield Savings Metric:** In the 48-Hour Impulse Shield, **ONLY** items explicitly transitioned to `status == "abandoned"` count toward `total_saved_abandoned`. Items in `cooling_off`, `still_considering`, or `purchased` contribute `0.0` to money saved.
9. **Zero Hallucinated Numbers:** Every rupee figure cited in an AI explanation (`purchase/assess`, `override`, `dashboard` insights, `assistant/query`, `assistant/voice`) MUST come from the structured JSON snapshot passed by `finance_engine.py`. Post-validate or template-anchor key amounts if needed.
10. **Numeric Precision:** Store monetary amounts in SQLite as integer paise (`BIGINT`) or `Numeric(12, 2)` rounded cleanly to 2 decimal places (`round(val, 2)`), and serialize over JSON strictly as plain JSON numbers (`2500.0`, never formatted strings like `"₹2,500"`).

---

## 5. Local-First Privacy & Security Rules

1. **Zero Raw Statement Uploads:**
   - The frontend parses bank CSVs/PDFs locally in the browser (`PapaParse` / `pdfjs-dist`), strips account headers/footers, masks 10+ digit numbers, UPI handles (`@okaxis`, `@ybl`, etc.), PAN (`[A-Z]{5}[0-9]{4}[A-Z]`), IFSC (`[A-Z]{4}0[A-Z0-9]{6}`), and UTR/Ref IDs, and displays a **Privacy Preview Modal** before submission.
   - `POST /api/v1/ingest/statement` accepts **only** `application/json` containing `{date, type, amount, desc}` rows. Any `multipart/form-data` upload to `/ingest/statement` MUST return `400 RAW_STATEMENT_REJECTED`.
   - `pii_guard.py` runs a secondary defense-in-depth regex pass on incoming `desc` strings; if raw PAN, unmasked 12-digit account numbers, or raw email/phone PII are detected, it masks or rejects with `422 PII_DETECTED`.
2. **Ephemeral Image & Audio Processing:**
   - Receipt/product images and voice audio blobs are processed in-memory (`BytesIO`), forwarded to `sarvam_service.py`, and discarded after structured extraction. Never write user audio or personal receipt images to public static folders or git-tracked directories.
3. **Zero PII Logging & Secret Hygiene:**
   - Never log transaction descriptions, audio transcripts, or API keys to stdout in production.
   - All secrets (`SARVAM_API_KEY`, `DATABASE_URL`, `CORS_ORIGINS`) load exclusively from `.env` via `config.py`. `.env` and `*.db` MUST remain in `.gitignore`.

---

## 6. Sarvam AI Integration & Resilient Fallback Rules

All external AI calls live inside `backend/services/sarvam_service.py` with explicit HTTP timeouts (`8s` for `sarvam-prism`, `15s` for `sarvam-105b` / Vision / STT / TTS) and structured try/except fallbacks so **a live judge demo NEVER 500-crashes** even if network latency spikes.

| Capability | Primary Sarvam Model | Deterministic Fallback (`fallback_used: true`) |
| :--- | :--- | :--- |
| Transaction type & category classification | `sarvam-prism` | Keyword/merchant dictionary mapper (`SWIGGY`/`ZOMATO` → `food_dining`, `ATM`/`CASH WDL` → `atm_withdrawal`, `UBER`/`AUTO`/`METRO` → `transport`, etc.) |
| Impulse Purchase `BUY` / `WAIT` / `AVOID` probabilities | `sarvam-prism` | Rule-calibrated probability heuristic derived from `amount / safe_to_spend` ratio, urgency, and deficit impact |
| *"Convince Me First"* override excuse scoring | `sarvam-prism` | Deterministic threshold check comparing purchase shortfall against emergency reserve & urgency |
| Merchant string cleaning, verdict explanation, Cash Check-In NLU, Assistant response | `sarvam-105b` / `sarvam-105b-conversations` | Regex merchant cleaner; template-grounded plain-English explanation interpolated directly from `finance_engine` snapshot; rule-based Hinglish amount/item regex parser |
| Receipt & product screenshot extraction | `Sarvam Vision 2.1` | Graceful `422 OCR_EXTRACTION_FAILED` with clear message prompting quick 2-field manual confirmation (never an unhandled 500) |
| Hinglish/English voice input | `Saaras v4` (`codemix` mode) | Graceful `503 STT_UNAVAILABLE` instructing frontend to fall back to text input box |
| Spoken AI & Impulse Gate audio output | `Bulbul v4 Flash` | Return `audio_base64: null` with `tts_available: false` while still returning full text response (`200 OK`) |

---

## 7. Session Isolation & Demo Persona Rules

- **Optional Header:** Every endpoint accepts optional header `X-Demo-Session: <session_id>`. If omitted, default to `"default_demo"`.
- **Auto-Seeding:** On first request for any unseen `session_id` (or on startup for `"default_demo"`), automatically seed the **College Student Persona** (`Aarav Sharma — Engineering Student, Bengaluru`, `₹10,000` monthly allowance) so judges always see realistic live numbers immediately.
- **Instant Reset:** `POST /api/v1/demo/reset` wipes and re-seeds only the caller's `session_id` back to the exact baseline state needed for the live demo walkthrough.

---

## 8. Git & 5-Day Hackathon Workflow Hygiene

1. **Contract-First Freeze:** `API_CONTRACT.md` is the binding agreement between Siddharth (Backend) and Kirrthanaa (Frontend). Neither side renames a JSON field, enum value, or endpoint path without updating `API_CONTRACT.md` first and notifying the teammate.
2. **Branch & Commit Discipline:**
   - Use concise conventional commits: `feat(backend): ...`, `feat(frontend): ...`, `fix(engine): ...`, `docs(contract): ...`.
   - Never commit `.env`, `kharcha.db`, `__pycache__/`, `.venv/`, or `node_modules/`.
3. **Daily Milestones:**
   - **Dec 25 (Day 1):** DB models, `seed.py`, `finance_engine.py` + unit tests, `/demo/reset`, `/profile`, `/dashboard`, `/transactions`.
   - **Dec 26 (Day 2):** `sarvam_service.py` wrapper, `/ingest/*`, `/cash/checkin/*`.
   - **Dec 27 (Day 3):** `/purchase/assess`, `/purchase/{id}/override`, `/shield/*`.
   - **Dec 28 (Day 4):** `/goals/*`, `/simulate`, `/assistant/*`, end-to-end integration with React frontend.
   - **Dec 29 (Day 5 — Code Freeze):** Production deploy (Backend + Vercel Frontend), CORS verification, public live-link smoke test of the 8-step demo script, and demo video recording.
