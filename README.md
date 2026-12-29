# Kharcha — AI Financial Co-Pilot & Impulse-Pause Voice Agent

**Kharcha** (*Know How All Rupees Can Help*) is an Indian personal spending co-pilot built for the **Sarvam AI Year-End Hackathon** (*Resolution 03: Save More Money*). Instead of showing passive expense charts *after* you overspend, Kharcha intervenes **before the swipe** using 100% deterministic Python + SQLite financial math (zero LLM arithmetic), **Regret Memory**, a **48-Hour Impulse Shield**, **30/60/90-day forecasting**, and all **11/11 Sarvam AI products** wired live end-to-end — including a hands-free **Call Kharcha** voice agent with real database read/write tools and **Indus Cowork** weekly digests.

[![Live Demo](https://img.shields.io/badge/Live%20App-HTTPS%20on%20Railway-0F766E?style=for-the-badge)](https://kharcha-production-8d031281.up.railway.app)
[![Demo Video](https://img.shields.io/badge/Demo%20Video-YouTube%20Walkthrough-DC2626?style=for-the-badge)](https://www.youtube.com/watch?v=2Dei2Sb5wC4)
[![CI](https://img.shields.io/github/actions/workflow/status/SiddharthAmdal/Kharcha/ci.yml?branch=main&style=for-the-badge&label=CI)](https://github.com/SiddharthAmdal/Kharcha/actions/workflows/ci.yml)
[![11/11 Sarvam Products](https://img.shields.io/badge/Sarvam%20AI%20Stack-11%2F11%20Live%20Products-2563EB?style=for-the-badge)](#sarvam-ai-integration-1111-products-live)
[![10 Indian Languages](https://img.shields.io/badge/Languages-English%20%2B%2010%20Indian%20Languages-D97706?style=for-the-badge)](docs/SARVAM_INTEGRATION.md#2-10-indian-languages-matrix-supported_languages)
[![Tests](https://img.shields.io/badge/Pytest-64%2F64%20Passing-16A34A?style=for-the-badge)](#local-setup-environment-variables--verification)
[![License: MIT](https://img.shields.io/badge/License-MIT-6D28D9?style=for-the-badge)](LICENSE)

[**Live Demo**](https://kharcha-production-8d031281.up.railway.app) · [**Demo Video**](https://www.youtube.com/watch?v=2Dei2Sb5wC4) · [**Quick Start**](#local-setup-environment-variables--verification) · [**What it cannot do yet**](#what-it-cannot-do-yet) · [**System Design**](docs/SYSTEM_DESIGN.md)

| Resource | Link |
| :--- | :--- |
| **Live Production App (HTTPS)** | https://kharcha-production-8d031281.up.railway.app |
| **Health Check** | https://kharcha-production-8d031281.up.railway.app/health |
| **Interactive Swagger Docs** | https://kharcha-production-8d031281.up.railway.app/docs |
| **Demo Video (YouTube)** | https://www.youtube.com/watch?v=2Dei2Sb5wC4 |

*(Kharcha is a personal spending coach and reality-check companion, not a SEBI-registered investment or tax advisor.)*

![Kharcha Safe-to-Spend Dashboard in Demo Mode](docs/images/hero-dashboard.png)

---

## A Look Inside

| | |
| :---: | :---: |
| ![Sarvam Prism Purchase Check](docs/images/prism-purchase-check.png)<br>**Impulse Purchase Check (Sarvam Prism + Regret Memory)**<br>Calibrated `BUY / WAIT / AVOID` probabilities paired with exact past regretted buys. | ![Regret Memory & 48-Hour Impulse Shield](docs/images/regret-memory-impulse-shield.png)<br>**48-Hour Impulse Shield, Personality & Regret Ledger**<br>Lock wants for 48 hours, boost goals on resistance, and flag regretted expenses inline. |
| ![Call Kharcha Live Voice Agent](docs/images/call-kharcha-voice.png)<br>**Call Kharcha (Sarvam Samvaad Voice Agent)**<br>Hands-free voice co-pilot in Spotlight Mode routed through our same-origin proxy with 7 live DB tools & 3s auto-sync. | ![Speak & Log + Udhaar Splits](docs/images/speak-log-udhar.png)<br>**Speak & Log (Saaras v4) + Udhaar Splits**<br>Hinglish voice/text logging splitting `Bank / UPI` vs `Cash` with explicit cash reconciliation. |
| ![Statement PII Guard Redaction](docs/images/statement-pii-guard.png)<br>**Local-First Statement Import & PII Guard**<br>1-click sample statement demonstrating browser-side PAN, IFSC & UTR masking before upload. | ![30/60/90-Day Forecast & Voice Clone Studio](docs/images/insights-forecast.png)<br>**Voice Clone Studio & 30/60/90-Day Forecast**<br>Future-Self/Mom voice warnings and 3-scenario deterministic goal-runway projections. |
| ![Multilingual Ask Kharcha in Hindi](docs/images/multilingual-ui.png)<br>**10 Indian Languages (Mayura + Bulbul v4 Flash)**<br>Colloquial Hindi/regional translation and spoken audio grounded strictly in SQLite numbers. | ![Hero Dashboard Overview](docs/images/hero-dashboard.png)<br>**Safe-to-Spend Dashboard & Unusual Spikes**<br>Live Bank/UPI & Cash split, Primary Goal progress, Silent Leaks, and Anomaly Detection. |

---

## Try It in 60 Seconds

Open **https://kharcha-production-8d031281.up.railway.app** — no login wall required:

1. **Instant Demo Mode (Aarav Sharma):** Land immediately on Aarav's auto-seeded Bengaluru student ledger (`₹6,600` Bank/UPI, `₹850` Cash, `₹3,700` unpaid PG/mess commitments, `₹1,000` emergency reserve, `₹500` Coding Laptop pledge → **`₹2,250` Safe-to-Spend**, plus 3 flagged regrets totaling `₹777`, open *udhaar* splits, and late-night orders). Click **Reset demo** anytime to restore the baseline.
2. **Create Your Own Account (3-Step Onboarding):** Click **My Account / Sign Up** in the top bar → **1. Balances** (name, email, budget, Bank/UPI & Cash) → **2. Goals & Tags** (custom savings goals + category chips) → **3. Import (Optional)** (PII-scrubbed PDF/UPI screenshot). Click **Log out** anytime to switch back to Aarav's Demo Mode.
3. **Weaponize Regret Memory & Impulse Shield:** On **Home**, flag any expense with **Regret** + a note, then test **"Should I buy this?"** (`₹2,500` headphones) — Kharcha cites your exact past regrets, lets you park it in the **48-Hour Impulse Shield**, or click **I resisted → Boost Goal**.
4. **Speak & Log + 1-Click Sample Statement:** Open **Speak & Log** (`/speak`) to log mixed Hinglish voice spends (*"spent 2000 via UPI on groceries and 80 in cash on auto"*), track friend *udhaar* splits, or click **Try Sample Statement (with dummy PAN/IFSC)** to see browser-side PII masking + live ingestion.
5. **Ask Kharcha, Roast Arena & 30/60/90 Forecast:** Open **Ask Kharcha** (`/ask`) and click a 1-click preset (*"Can I afford ₹3,500 sneakers?"*, *"Roast my Swiggy spends"*, *"What have I regretted?"*), or open **Voice & What-if** (`/studio`) to inspect the **30/60/90-Day Forecast** and clone a voice warning.
6. **Call Kharcha Live:** Click **Call Kharcha** (bottom-right) to speak with our live Sarvam Samvaad voice agent — it automatically reads your real balances/regrets and writes expenses, splits, and 48-hour shield locks straight to SQLite.

---

## How Kharcha Works

**Core Engineering Principle: Numbers come from deterministic backend code, not AI.**

Every rupee total in Kharcha is calculated in pure Python + SQLite ([`backend/services/finance_engine.py`](backend/services/finance_engine.py)) using unrounded intermediate floats (`Safe-to-Spend = Bank + Cash − Reserved Commitments − Emergency Reserve − Pending Goal Pledges`). Sarvam AI models receive that exact math snapshot to classify, coach, translate, and speak — they **never** compute balances.

### 1. Purchase Check Flow (Deterministic Math + Regret Memory + Sarvam Prism / 105B)

```mermaid
flowchart LR
    Input["User Item or Product Screenshot"]
    OCR["Sarvam Document AI + pii_guard.scrub_pii"]
    Math["finance_engine.py\nSafe-to-Spend + Shortfall + Goal Delay"]
    Regret["Regret Memory Query\nMatching-Category Past Regrets"]
    Prism["Sarvam Prism\nCalibrated BUY / WAIT / AVOID"]
    Coach["Sarvam 105B + Mayura + Bulbul / Cloned Voice\nGrounded Explanation & Audio"]
    Shield["48-Hour Impulse Shield\nor Resist -> Boost Goal"]

    Input -->|"Optional Image"| OCR --> Math
    Input -->|"Manual JSON"| Math
    Math --> Prism
    Regret --> Coach
    Prism --> Coach --> Shield
```

### 2. Call Kharcha Flow (Same-Origin Proxy + Active-Caller Handoff + 7 Live Voice Tools)

```mermaid
flowchart LR
    Browser["Browser SPA\n(Logged-In JWT or Demo Mode)"]
    Handoff["POST /api/v1/voice-tools/active-caller\n15-Min TTL Active-Caller Store"]
    Proxy["FastAPI Level 1 Proxy\n/api/sarvam/{path:path}\nServer-Side X-API-Key"]
    Samvaad["Sarvam Samvaad\nVoice Agent Runtime"]
    Tools["7 Live Voice Tools\n/api/v1/voice-tools/*\n(context, evaluate, shield, expense, delete-expense, split, expenses)"]
    DB[("SQLite Ledger\nMulti-Tenant user_id")]

    Browser -->|"Register JWT user_id"| Handoff
    Browser -->|"WSS Session Request"| Proxy -->|"Signed WSS URL"| Samvaad
    Samvaad -->|"X-Voice-Agent-Key"| Tools
    Handoff -.->|"Resolves active user_id"| Tools
    Tools <--> DB
```

---

## Core Features & Push 2 Intelligence (Deterministic Backend)

Every rupee calculation lives in [`backend/services/finance_engine.py`](backend/services/finance_engine.py) — LLMs only coach, never calculate.

- **Safe-to-Spend Engine:** Computes real spendable money (`max(0, (bank_balance + cash_balance) - reserved_commitments - emergency_reserve - pending_goal_contributions)`) plus `true_safe_to_spend_after_splits` (`max(0, safe_to_spend + total_owed_to_you - total_you_owe)`). ATM transfers and flagged duplicates are excluded from spend/income totals.
- **Weaponized Regret Memory & Live Inline Regret Radar:** Flag any transaction via `PATCH /api/v1/transactions/{id}/regret` with a personal note (`GET /api/v1/insights/regrets`). Both **Ask Kharcha** (`POST /api/v1/purchase/evaluate`), **Roast Arena**, and **Call Kharcha** (`GET /api/v1/voice-tools/context`, `POST /api/v1/voice-tools/evaluate`) cite your exact past regretted spend when warning you about new impulse buys. Plus, a zero-API-call **Inline Regret Radar** ([`frontend/src/utils/regretRadar.ts`](frontend/src/utils/regretRadar.ts)) fires non-blocking warning pills *as you type* in **Ask Kharcha** or **Speak & Log** whenever an input matches past flagged regrets.
- **48-Hour Impulse Shield & Dynamic Goal Cards:** Locks non-essential wants for 48 hours (`POST /api/v1/shield` or mid-call via voice) and lets users click **I resisted → Boost Goal** (`POST /api/v1/impulse/{id}/resist`) to redirect saved rupees directly into their top savings goal. Primary Goal cards automatically adapt their **icons and subtitles** to match the user's actual savings goal title (e.g., laptop, trip, phone, bike, emergency fund).
- **Financial Personality & Silent Leak + Anomaly Alerts:** Deterministically classifies users into relatable Indian archetypes (*Midnight Swiggy Bandit*, *Impulse Collector*, *The Group Banker*, *Weekend Splurger*, *Silent Strategist*, *Balanced Builder*) via `GET /api/v1/insights/personality`, and flags late-night spends, recurring subscriptions, micro-spend leaks, and **Unusual Spikes & Anomalies** (`>= 2.2x` leave-one-out category median or `> 25%` of monthly budget) via `GET /api/v1/insights/leaks`.
- **30/60/90-Day Forecast, Voice Clone Teleprompter & Roast Arena Polish (Studio):** `GET /api/v1/insights/forecast` compares **Current Pace**, **Cut Leaks**, and **Impulse Shield + Zero Regret** across 30, 60, and 90 days with runway days, monthly savings delta, and exact `days_saved_on_goal`. **Voice Clone Studio** includes a built-in **"Read This Card" Teleprompter** (10–15 second **Future Me** & **Desi Mom** sample scripts with Shuffle & Copy) to guide clean consented voice recording. **Spend Roast Arena** pairs **Desi Mom** with a dedicated expressive female **Bulbul v4 Flash** voice while strictly separating persona prompts so **Strict CA** and **Brutally Honest Friend** stay cleanly in character without parental phrasing.
- **Privacy-First Statement & Receipt Ingestion:** `POST /api/v1/ingest/statement` rejects raw file uploads (`400 RAW_STATEMENT_REJECTED`) and unmasked PAN/IFSC/UTR/emails (`422 PII_DETECTED`), while `POST /api/v1/ingest/receipt` processes UPI screenshots and PDF statements strictly in-memory with hardened PDF metadata filtering. The one-click **"Try Sample Statement (with dummy PAN/IFSC)"** preset runs in-memory PII scrubbing (masking PAN, IFSC, UTR, and account numbers) before Document AI extraction so judges can verify zero-PII ingestion safely.

---

## Sarvam AI Integration (11/11 Products Live)

### 1. Call Kharcha — Live Samvaad Voice Agent (`@sarvam/voice-agents-embed@1.0.0`)
Embedded via [`frontend/index.html`](frontend/index.html) and [`frontend/src/components/SarvamVoiceWidget.tsx`](frontend/src/components/SarvamVoiceWidget.tsx), routed through our same-origin Level 1 FastAPI passthrough [`backend/routers/voice_agent.py`](backend/routers/voice_agent.py) (`/api/sarvam/{path:path}`) so `SARVAM_VOICE_AGENTS_API_KEY` never reaches the browser.

- **Spotlight Mode & Live Auto-Sync:** The floating widget is styled in Kharcha's neo-brutalist theme (`2px solid #18181b` border + `#ff6b35` offset shadow). During an active call, Kharcha presents a centered blurred **Live Call Active · Listening & Syncing** spotlight overlay and polls `GET /api/v1/dashboard` every **3 seconds**, automatically updating balances, transactions, Impulse Shield items, and *udhaar* splits in real time with a live sync toast.

#### 7 Live Voice Agent Database Tools (`backend/routers/voice_tools.py`)
All 7 read/write tools are protected by constant-time `X-Voice-Agent-Key` authentication (open in local dev when `VOICE_AGENT_TOOLS_KEY` is unset) and operate strictly on deterministic SQLite records:

| Samvaad Tool Name | Endpoint | Reads / Writes |
| :--- | :--- | :--- |
| `get_user_financial_context` | `GET /api/v1/voice-tools/context` | **Reads** `user_name`, `safe_to_spend`, `bank_balance`, `cash_balance`, `monthly_spent`, `top_goal_name/remaining`, pending *udhaar* totals, `active_shield_count`, `regret_total/count`, and a 1-sentence `briefing_summary` (`on_start` hook). |
| `evaluate_purchase` | `POST /api/v1/voice-tools/evaluate` | **Reads** deterministic affordability math + Regret Memory; returns `verdict` (`BUY`/`WAIT`/`AVOID`), `safe_to_spend_after`, `goal_delay_days`, and receipt-backed `spoken_advice`. |
| `add_to_impulse_shield` | `POST /api/v1/voice-tools/shield` | **Writes** a real 48-hour `ImpulseShieldItem` (`cooling_off`) to SQLite and returns `shield_id`, `status: "locked"`, `unlock_at`, and `spoken_confirmation`. |
| `log_expense` | `POST /api/v1/voice-tools/expense` | **Writes** a real `Transaction` (`bank` UPI or `cash`) with a **15-second duplicate-log guard** (prevents accidental double-logging of identical merchant + amount), recalculates `safe_to_spend` immediately, and returns `transaction_id`, `new_safe_to_spend`, and `spoken_confirmation`. |
| `delete_expense` | `POST /api/v1/voice-tools/delete-expense` | **Deletes** a single manual or voice-logged expense (e.g., accidental duplicates) and immediately recalculates `safe_to_spend`, while strictly refusing deletion of bank-statement, receipt, or UPI-screenshot imported rows (`403 PROTECTED_SOURCE`). |
| `log_friend_split` | `POST /api/v1/voice-tools/split` | **Writes** a real `SplitEntry` (`owed_to_me` / `i_owe`) to the user's *udhaar* ledger and returns `split_id` and `spoken_confirmation`. |
| `query_expenses` | `POST /api/v1/voice-tools/expenses` | **Reads** the user's expense ledger with optional filters (`merchant`, `category`, `days`, `only_regrets`, `limit` clamped 1–25) and returns **100% deterministic Python-computed totals**, `category_breakdown`, `top_merchants`, flat text summaries (`categories_text`, `top_merchants_text`, `transactions_text`), and a natural `spoken_summary`. |

#### Active-Caller Handoff
When a user signs in, finishes onboarding, loads their authenticated dashboard, or clicks the **Call Kharcha** widget, the frontend calls `POST /api/v1/voice-tools/active-caller` with their JWT, registering `current_user.id` in an in-memory active-caller store with a **15-minute TTL** (while `<sarvam-widget>` also passes `user-id={currentUser.id}`). Any Samvaad tool call arriving with omitted, `"auto"`, or `"kharcha_demo_user"` `user_id` automatically resolves to that logged-in user's ledger. Clicking **Log out** (`POST /api/v1/auth/logout`) or **Reset demo** clears the active caller immediately so Demo Mode and Samvaad's Test Agent fall back cleanly to `kharcha_demo_user` (Aarav).

### 2. Indus Cowork (`cowork/kharcha-weekly-spend-watch`)
- **Skill:** [`cowork/kharcha-weekly-spend-watch/SKILL.md`](cowork/kharcha-weekly-spend-watch/SKILL.md) enforces zero LLM arithmetic and formats Kharcha's deterministic `digest_payload` into a structured Sunday-evening spend watch digest ready for Cowork & Gmail delivery.
- **Custom API:** [`backend/routers/cowork.py`](backend/routers/cowork.py) exposes `GET /api/v1/cowork/weekly-digest` with optional constant-time `X-Cowork-Key` header auth (`COWORK_API_KEY`).

### 3. Complete 11/11 Sarvam Stack Summary
Centralized in [`backend/services/sarvam_service.py`](backend/services/sarvam_service.py) (`sarvamai>=0.1.52`) with strict timeouts, `_humanize_for_tts` sanitization, and deterministic fallbacks (see full audit in [`docs/SARVAM_INTEGRATION.md`](docs/SARVAM_INTEGRATION.md)):
1. **Sarvam 105B** (`sarvam-105b-conversations`) — merchant cleanup, Hinglish NLU, grounded purchase explanations, personality 1-liners, SQL assistant, 30s weekly briefing.
2. **Sarvam Prism** (`sarvam-prism`) — calibrated `BUY / WAIT / AVOID` probabilities & transaction classification.
3. **Document AI (Sarvam Vision)** — in-memory OCR for UPI receipts, product pages, and PDF bank statements.
4. **Saaras v4** (`saaras:v4`, `codemix`) — Hinglish + Indian English voice check-in, splits, and assistant STT.
5. **Bulbul v4 Flash** (`bulbul:v4-flash`) — low-latency TTS across English + 10 Indian languages.
6. **Mayura** (`mayura:v1`, `modern-colloquial`) — colloquial translation across `hi-IN`, `ta-IN`, `te-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `bn-IN`, `gu-IN`, `pa-IN`, `od-IN`.
7. **Sarvam Dictate** — keyterm-aware *"Convince Me First"* override STT seeded from SQLite goals & merchants.
8. **Token Factory** (`glm5.3-flash`) — leak- & regret-aware Strict CA / Desi Mom / Brutally Honest spending roasts.
9. **Content Studio (Voice Cloning)** — *"Future-Self / Mom Mode"* instant voice cloning for Impulse Shield warnings.
10. **Sarvam Voice Agents** — live **Call Kharcha** Spotlight widget + 7 read/write DB tools + Active-Caller Handoff + 3s live auto-sync.
11. **Indus Cowork** — `kharcha-weekly-spend-watch` skill + `GET /api/v1/cowork/weekly-digest`.

---

## What It Cannot Do Yet

We intentionally keep scope honest and transparent:
- **No live bank / UPI Account Aggregator auto-sync yet:** Kharcha relies on local-first PII-masked statement import, UPI/receipt OCR, and 2-second Hinglish voice/manual logging rather than direct banking credentials or Android SMS reading.
- **Single-node SQLite on Railway:** Production currently runs on a persistent Railway volume (`/data/kharcha.db`) with an in-memory Active-Caller Handoff store; horizontal multi-replica scaling will move both to PostgreSQL + Redis (SQLAlchemy 2.0 models are already portable).
- **Behavioral spending coach, not regulated financial advice:** Kharcha does not provide SEBI-registered investment recommendations, tax filing, credit underwriting, or automated bank transfers.
- **Scanned / password-protected bank PDFs:** Encrypted or heavily degraded image-only PDFs are rejected cleanly (`422 OCR_EXTRACTION_FAILED`) with a prompt to upload a clearer receipt/statement or use the 1-click Sample Statement.

---

## Architecture & Tech Stack

- **Backend:** Python 3.11, FastAPI, SQLAlchemy 2.0, SQLite (idempotent `PRAGMA table_info` migrations for Railway persistent volumes), HS256 JWT auth (`PyJWT` + stdlib `pbkdf2_sha256`), `httpx`, `sarvamai`.
- **Frontend:** React 18, TypeScript 5.8, Vite 6, Tailwind CSS, Lucide icons, Web Audio API 16kHz PCM WAV recorder.
- **Deployment:** 2-stage [`Dockerfile`](Dockerfile) (`node:20-slim` → `python:3.11-slim`) serving both `frontend/dist` and `/api/*` from a single HTTPS origin on **Railway** with a `/data` volume (`DATABASE_PATH=/data/kharcha.db`).

```text
+-------------------------------------------------------------------+
|  Browser SPA (React + TypeScript + Vite)                          |
|  - Local PII Masker (PAN / IFSC / UTR)                            |
|  - JWT Auth + 3-Step Onboarding + Demo Mode                       |
|  - <sarvam-widget> ("Call Kharcha" -> same-origin /api/sarvam/)   |
+-------------------------------+-----------------------------------+
                                | HTTPS (/api/v1/*, /api/sarvam/*)
                                v
+-------------------------------------------------------------------+
|  Single-Origin FastAPI Container on Railway (backend/main.py)     |
|  - Serves frontend/dist SPA + GET /health                         |
|  - JWT Auth (backend/deps.py, backend/routers/auth.py)            |
|  - Deterministic Finance Engine (finance_engine.py)               |
|  - Active-Caller Handoff + 7 Voice Tools (voice_tools.py)         |
|  - Level 1 Voice Agents Proxy (/api/sarvam/* -> X-API-Key)        |
|  - Indus Cowork Custom API (/api/v1/cowork/weekly-digest)         |
+---------------+-----------------------------------+---------------+
                |                                   |
                v                                   v
+-------------------------------+   +-------------------------------+
|  SQLite Volume (/data/*.db)   |   |  Sarvam AI & Samvaad Platform |
|  - Multi-tenant user_id rows  |   |  - 9 SDK Models (105B, Prism, |
|  - Auto-seeds kharcha_demo    |   |    Doc AI, Saaras, Bulbul,    |
|  - Idempotent startup migrate |   |    Mayura, Dictate, Token     |
+-------------------------------+   |    Factory, Voice Cloning)    |
                                    |  - Samvaad Voice Agent ---->  |
                                    |    calls /api/v1/voice-tools/*|
                                    |  - Indus Cowork ------------> |
                                    |    calls /api/v1/cowork/*     |
                                    +-------------------------------+
```

---

## Local Setup, Environment Variables & Verification

### 1. Run Locally (Backend + Frontend)
```bash
# Backend (port 8000)
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env   # set SARVAM_API_KEY & SARVAM_VOICE_AGENTS_API_KEY
.venv/bin/uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

# Frontend (port 3000; proxies /api/sarvam -> http://127.0.0.1:8000)
cd frontend
npm install
npm run dev
```

### 2. Run Locally with Docker (Single-Origin)
```bash
docker build -t kharcha:latest .
docker run --rm -p 8000:8000 \
  --env-file .env \
  -v "$(pwd)/data:/data" \
  -e DATABASE_PATH=/data/kharcha.db \
  kharcha:latest
# Open http://localhost:8000
```

### 3. Environment Variables (`backend/config.py`)
| Variable | Required | Default | Purpose |
| :--- | :---: | :--- | :--- |
| `SARVAM_API_KEY` | **Yes** | `""` | Core Sarvam SDK key (`backend/services/sarvam_service.py`) |
| `SARVAM_VOICE_AGENTS_API_KEY` | **Yes** *(for Call Kharcha)* | `""` | Server-side `X-API-Key` injected by `/api/sarvam/{path:path}` |
| `JWT_SECRET_KEY` | Recommended in prod | Dev fallback string | Signing key for HS256 7-day user JWTs (`backend/deps.py`) |
| `VOICE_AGENT_TOOLS_KEY` | Recommended in prod | `""` *(open locally)* | Shared secret verified via `X-Voice-Agent-Key` on `/api/v1/voice-tools/*` |
| `COWORK_API_KEY` | Optional | `""` *(open locally)* | Shared secret verified via `X-Cowork-Key` on `/api/v1/cowork/weekly-digest` |
| `DATABASE_PATH` | Recommended on Railway | `""` | SQLite path on persistent volume (e.g. `/data/kharcha.db`) |
| `DATABASE_URL` | Optional | `sqlite:///./kharcha.db` | Fallback SQLAlchemy DB URL when `DATABASE_PATH` is unset |
| `CORS_ORIGINS` | Optional | Localhost dev ports | Comma-separated allowed origins for split-origin dev |
| `PORT` | Optional | `8000` | Runtime port injected by Railway |

### 4. Automated Test & Build Verification
```bash
# Backend test suite (configured via pyproject.toml -> testpaths = ["backend/tests"])
.venv/bin/pytest -q
# 64 passed (finance engine, PII guard, all 11 Sarvam integrations, JWT multi-user isolation,
#            7 voice tools, Active-Caller Handoff, regret memory, personality, anomalies, 30/60/90 forecast)

# Frontend TypeScript check + production Vite bundle
cd frontend && npm run build
# tsc -b && vite build -> 0 errors
```

---

## Documents

[System design](docs/SYSTEM_DESIGN.md) · [Financial engine](docs/FINANCIAL_ENGINE.md) · [Sarvam integration](docs/SARVAM_INTEGRATION.md) · [Threat model](docs/THREAT_MODEL.md) · [Design system](docs/DESIGN_SYSTEM.md) · [API contract](API_CONTRACT.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

---

## Licences & Attribution

- **Project License:** Released under the [MIT License](LICENSE) (© 2026 Siddharth Amdal).
- **AI Platform:** Powered by [Sarvam AI](https://www.sarvam.ai/) (`sarvamai` Python SDK, Sarvam 105B, Prism, Document AI, Saaras v4, Bulbul v4 Flash, Mayura, Dictate, Token Factory, Content Studio, Voice Agents `@sarvam/voice-agents-embed`, and Indus Cowork).
- **Open-Source Libraries:** FastAPI, Uvicorn, SQLAlchemy, Pydantic, PyJWT, HTTPX, Pytest (`backend/requirements.txt`), React, React Router, TypeScript, Vite, Tailwind CSS, and Lucide React icons (`frontend/package.json`).
- **Typography:** Space Grotesk, Inter, and JetBrains Mono via Google Fonts.
