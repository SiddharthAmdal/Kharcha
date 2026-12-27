# Kharcha — Know How All Rupees Can Help

> **Don't just tell people where their money went. Help them decide where it should go next.**

[![Sarvam AI Year-End Hackathon](https://img.shields.io/badge/Sarvam%20AI%20Hackathon-Resolution%2003%3A%20Save%20More%20Money-0F766E?style=for-the-badge)](https://www.sarvam.ai/)
[![11 Sarvam AI Products](https://img.shields.io/badge/Sarvam%20AI%20Stack-11%2F11%20Live%20Products-2563EB?style=for-the-badge)](#how-kharcha-uses-11-sarvam-ai-products)
[![10 Indian Languages](https://img.shields.io/badge/Languages-English%20%2B%2010%20Indian%20Languages-D97706?style=for-the-badge)](#10-indian-languages-matrix)
[![Deterministic Math](https://img.shields.io/badge/Financial%20Math-100%25%20Deterministic%20Python%20%2B%20SQL-059669?style=for-the-badge)](#architecture)
[![Privacy First](https://img.shields.io/badge/Privacy-Local--First%20Redaction%20%2B%20PII%20Guard-7C3AED?style=for-the-badge)](#architecture)
[![Tests](https://img.shields.io/badge/Pytest-48%2F48%20Passing-16A34A?style=for-the-badge)](#quick-start)

**Kharcha** is an AI-powered Personal Financial Reality-Check Companion & Spending Coach built for Indian college students and young earners. Instead of showing passive pie charts *after* you overspend, Kharcha intervenes **before the swipe** using deterministic **Safe-to-Spend** math, calibrated `BUY / WAIT / AVOID` impulse probabilities, a **48-Hour Impulse Shield**, Hinglish voice cash & Udhaar tracking, and **all 11 live Sarvam AI products** across **10 Indian languages**.

*(Positioning: Kharcha is a personal spending coach and reality-check companion — NOT a SEBI-registered investment, credit, or tax advisor.)*

---

## The Problem & Resolution 03 Fit

Every January, millions of Indian students and young professionals resolve to **Save More Money** — and break it by week three because of three structural gaps:

1. **The "Fake Balance" Trap:** A student sees ₹7,450 in their bank + wallet and buys ₹2,500 headphones on a flash sale — forgetting ₹3,700 is already owed for PG rent & mess dues, ₹1,000 is their emergency reserve, and ₹500 is pledged to their Coding Laptop goal. Their true **Safe-to-Spend** is only ₹2,250.
2. **Untracked Cash, Late-Night Leaks & College Udhaar:** Small cash chai/auto spends, 1 AM Swiggy/Zomato orders, forgotten recurring subscriptions, and informal friend IOUs (*"Priya ko ₹300 dene hain"*) silently drain monthly allowances.
3. **LLM Math Hallucinations & Raw Statement Privacy Risks:** Asking an LLM to sum bank balances invents rupee amounts, while uploading raw bank PDFs/CSVs exposes PAN, IFSC, account numbers, and UTRs.

**Kharcha solves all three:** 100% deterministic Python + SQLite accounting (`backend/services/finance_engine.py`), zero raw bank statement uploads (browser-side redaction + secondary `pii_guard.py`), and proactive pre-purchase intervention powered by Sarvam AI.

---

## How Kharcha Uses 11 Sarvam AI Products

All external Sarvam SDK (`sarvamai==0.1.52`) calls are centralized in a single resilient gateway — [`backend/services/sarvam_service.py`](backend/services/sarvam_service.py) — with strict timeouts and deterministic fallbacks so live demos never crash, alongside the Level 1 Voice Agents passthrough in [`backend/routers/voice_agent.py`](backend/routers/voice_agent.py) and our scheduled Cowork skill in [`cowork/kharcha-weekly-spend-watch/SKILL.md`](cowork/kharcha-weekly-spend-watch/SKILL.md).

| # | Sarvam AI Product | Model / SDK Call | Product Feature in Kharcha | Repo File & Endpoint(s) |
| :-: | :--- | :--- | :--- | :--- |
| **1** | **Sarvam 105B** | `sarvam-105b-conversations` (`client.chat.completions`) | Merchant cleanup, receipt/product structuring, Hinglish cash & Udhaar NLU, grounded purchase verdicts, SQL-grounded assistant, and 30s weekly briefing script | [`sarvam_service.py`](backend/services/sarvam_service.py) → `/api/v1/ingest/*`, `/api/v1/cash/checkin/parse`, `/api/v1/splits/parse`, `/api/v1/purchase/*`, `/api/v1/assistant/*`, `/api/v1/briefing/weekly` |
| **2** | **Sarvam Prism** | `sarvam-prism` (`client.decisions.create`) | ~44ms calibrated transaction classification (`type` + `category`), impulse purchase `BUY` / `WAIT` / `AVOID` probabilities summing to `1.0`, and override excuse scoring | [`sarvam_service.py`](backend/services/sarvam_service.py) → `POST /api/v1/ingest/statement`, `POST /api/v1/purchase/assess`, `POST /api/v1/purchase/{assessment_id}/override` |
| **3** | **Document AI (Sarvam Vision)** | `client.doc_ai.parse` → `get_status` → `get_results` | In-memory OCR for UPI payment screenshots, printed shop receipts, PDF bank statements, and e-commerce product pages (e.g., Amazon/Flipkart headphones) | [`sarvam_service.py`](backend/services/sarvam_service.py) → `POST /api/v1/ingest/receipt`, `POST /api/v1/purchase/assess` (`multipart/form-data`) |
| **4** | **Saaras v4 (STT)** | `saaras:v4`, `mode="codemix"` (`client.speech_to_text.transcribe`) | Indian English + Hinglish voice transcription for Cash Check-In, Udhaar/Splits voice logging, and Assistant voice queries | [`sarvam_service.py`](backend/services/sarvam_service.py) → `POST /api/v1/cash/checkin/parse`, `POST /api/v1/splits/parse`, `POST /api/v1/assistant/voice` |
| **5** | **Bulbul v4 Flash (TTS)** | `bulbul:v4-flash` (`client.text_to_speech.convert`) | Low-latency spoken responses across all 10 Indian languages + English for Assistant replies, override warnings, roasts, and the 30s Weekly Briefing | [`sarvam_service.py`](backend/services/sarvam_service.py) → `/api/v1/assistant/voice`, `/api/v1/assistant/query`, `/api/v1/assistant/roast`, `/api/v1/purchase/*`, `/api/v1/briefing/weekly` |
| **6** | **Mayura (Translate)** | `mayura:v1`, `mode="modern-colloquial"` (`client.text.translate`) | On-the-fly colloquial translation of verdicts, assistant answers, roasts, and weekly briefings into 10 Indian languages while keeping all math deterministic | [`sarvam_service.py`](backend/services/sarvam_service.py) → `GET /api/v1/languages`, `PATCH /api/v1/profile/language`, wired across `/purchase/*`, `/assistant/*`, `/briefing/weekly` |
| **7** | **Sarvam Dictate** | `client.dictate.transcribe` (`vocabulary=[{"word": ...}]`) | Keyterm-aware voice transcription for the *"Convince Me First"* override gate, dynamically seeded from SQLite goal names, commitment titles, and top merchants | [`sarvam_service.py`](backend/services/sarvam_service.py) → `POST /api/v1/purchase/{assessment_id}/override` |
| **8** | **Token Factory** | `glm5.3-flash` (`client.chat.completions_v2`) | Second-opinion *"Strict CA / Desi Mom / Brutally Honest"* spending roast grounded strictly in live SQLite balances and detected silent leaks | [`sarvam_service.py`](backend/services/sarvam_service.py) → `POST /api/v1/assistant/roast` |
| **9** | **Content Studio (Voice Cloning)** | `client.voice_cloning.create_voice` / `convert` / `delete_voice` | *"Future-Self / Mom Mode"*: clone a 10–15s consent clip in-memory so Impulse Shield warnings speak in your own (or your mom's) voice, with seamless Bulbul fallback | [`voice_clone.py`](backend/routers/voice_clone.py), [`sarvam_service.py`](backend/services/sarvam_service.py) → `POST/DELETE /api/v1/voice/clone`, `/api/v1/purchase/*`, `/api/v1/briefing/weekly` |
| **10** | **Sarvam Voice Agents ("Call Kharcha")** | `@sarvam/voice-agents-embed@1.0.0` + Level 1 passthrough (`https://apps.sarvam.ai/api/app-runtime/*`) | Live hands-free *"Call Kharcha"* voice widget embedded in the web app with server-side `X-API-Key` session passthrough (zero client key exposure) | [`voice_agent.py`](backend/routers/voice_agent.py) (`/api/sarvam/{path:path}`), [`index.html`](frontend/index.html), [`SarvamVoiceWidget.tsx`](frontend/src/components/SarvamVoiceWidget.tsx) |
| **11** | **Sarvam Cowork (Weekly Spend Watch)** | Custom Cowork Skill (`kharcha-weekly-spend-watch`) + Indus Cowork API (`GET /api/v1/cowork/weekly-digest`) | Zero-hallucination Sunday-evening weekly financial digest, 48-Hour Impulse Shield scorecard, and savings-goal check-in with optional `X-Cowork-Key` auth | [`cowork.py`](backend/routers/cowork.py), [`cowork/kharcha-weekly-spend-watch/SKILL.md`](cowork/kharcha-weekly-spend-watch/SKILL.md), [`insights_briefing.py`](backend/routers/insights_briefing.py) |

---

## 10 Indian Languages Matrix

Kharcha supports Indian English plus **all 10 major Indian languages** via `GET /api/v1/languages`, persisted per session via `PATCH /api/v1/profile/language`, translated via **Mayura (`mayura:v1`)**, and spoken natively via **Bulbul v4 Flash (`bulbul:v4-flash`)**:

| Code | Language | Native Script | Mayura Translation | Native Bulbul v4 Flash Speaker |
| :--- | :--- | :--- | :---: | :--- |
| `en-IN` | English (India) | English | Source / Default | `shubh_enhi_companion` |
| `hi-IN` | Hindi | हिन्दी | Supported | `shubh_enhi_companion` |
| `ta-IN` | Tamil | தமிழ் | Supported | `gokul_ta_narration` |
| `te-IN` | Telugu | తెలుగు | Supported | `kavitha_te_conversation` |
| `kn-IN` | Kannada | ಕನ್ನಡ | Supported | `chaitra_kn_conversation` |
| `ml-IN` | Malayalam | മലയാളം | Supported | `anagha_ml_companion` |
| `mr-IN` | Marathi | मराठी | Supported | `ishita_mr_conversational` |
| `bn-IN` | Bengali | বাংলা | Supported | `arnab_bn_conversation` |
| `gu-IN` | Gujarati | ગુજરાતી | Supported | `bhavik_gu_conversation` |
| `pa-IN` | Punjabi | ਪੰਜਾਬੀ | Supported | `anand_pa_conversation` |
| `od-IN` | Odia | ଓଡ଼ିଆ | Supported | `debasish_or_narration` |

---

## Architecture

```mermaid
flowchart TD
    Client["Web Client or Judge Browser - Local Redaction, Voice and Images"]
    API["FastAPI Backend - api v1 with X-Demo-Session"]
    PII["pii_guard.py - Blocks PAN, IFSC, Account Numbers, Emails"]
    Engine["finance_engine.py - Deterministic SQLite Math, Leaks, Splits, What-If"]
    Sarvam["sarvam_service.py + voice_agent.py + Cowork Skill - 11 Sarvam AI Products"]

    Client -->|"Redacted JSON or In-Memory Media"| API
    API --> PII
    PII --> Engine
    Engine -->|"Exact Math Snapshot"| Sarvam
    Sarvam -->|"Verdicts, Translations and Audio"| API
    API -->|"Auditable Numbers and Grounded Coaching"| Client
```

### Canonical Safe-to-Spend Formula (Zero LLM Arithmetic)

$$
\text{Safe-to-Spend} = \max\Big(0,\; (\text{Bank Balance} + \text{Cash Balance}) - \text{Reserved Commitments} - \text{Emergency Reserve} - \text{Pending Goal Pledges}\Big)
$$

- All intermediate arithmetic in [`backend/services/finance_engine.py`](backend/services/finance_engine.py) stays unrounded and rounds to 2 decimals only at serialization.
- ATM withdrawals (`bank → cash`), cash deposits (`cash → bank`), and flagged duplicates are strictly excluded from income/spend totals.
- `true_safe_to_spend_after_splits = max(0, safe_to_spend - total_you_owe)` accounts for open friend Udhaar debts.

---

## Core Features Walkthrough

- **Pre-Loaded College Student Persona + 1-Click Reset:** Lands judges immediately on Aarav Sharma (Bengaluru engineering student, ₹10,000 monthly allowance, ₹6,600 bank, ₹850 cash, ₹3,700 unpaid PG/mess commitments, ₹1,000 emergency reserve, ₹500 pending Coding Laptop pledge → **₹2,250 Safe-to-Spend**, plus 2 college splits, late-night orders, recurring plans, and a flagged duplicate).
- **Local-First Redacted Statement & Receipt Ingestion:** `POST /api/v1/ingest/statement` rejects `multipart/form-data` with `400 RAW_STATEMENT_REJECTED` and unmasked PII with `422 PII_DETECTED`. `POST /api/v1/ingest/receipt` processes UPI/shop/product screenshots strictly in-memory via Sarvam Document AI.
- **Impulse Purchase Engine & 48-Hour Impulse Shield + Goal Boost:** Evaluates manual inputs or product screenshots with calibrated `BUY / WAIT / AVOID` probabilities. Park wants in the 48-Hour Shield, and when you resist an impulse (`POST /api/v1/impulse/{item_id}/resist`), atomically redirect the saved amount to boost a Savings Goal.
- **"Convince Me First" Dictate Override & Future-Self Cloned Voice:** Trying to bypass a `WAIT/AVOID` verdict triggers a voice override transcribed by **Sarvam Dictate** (seeded with your SQLite goal & merchant names) and answered in your own (or *"Mom Mode"*) cloned voice via **Content Studio**.
- **Silent Leak Detector + Token Factory Roast:** Deterministically flags late-night discretionary orders (23:00–03:00), recurring subscription leaks (annualized), and frequent food micro-spends (`GET /api/v1/insights/leaks`) and feeds exact rupee numbers into `glm5.3-flash` (`POST /api/v1/assistant/roast`).
- **Hinglish Cash Check-In & Udhaar / Split-the-Bill Ledger:** Speak or type in Hinglish (*"auto mein 120 gaya, wallet mein 600 bacha hai"* or *"Priya ko 300 dene hain"*), preview read-only, then confirm with explicit cash reconciliation (never silent resets) and open split tracking.
- **30-Second Spoken Weekly Kharcha Briefing (Cowork-Ready):** `GET /api/v1/briefing/weekly` returns a deterministic `digest_payload` plus a 30-second spoken briefing translated via Mayura and synthesized via Bulbul v4 Flash or your cloned voice.

---

## Quick Start

### 1. Local Setup
```bash
# Clone & enter repo
cd SarvamAIHackathon

# Create virtual environment and install dependencies
uv venv .venv
uv pip install --python .venv/bin/python -r backend/requirements.txt

# Configure environment (never commit .env)
cp .env.example .env
# Edit .env and set:
#   SARVAM_API_KEY=<your_sarvam_api_key>
#   DATABASE_URL=sqlite:///./kharcha.db
#   CORS_ORIGINS=http://localhost:5173,http://localhost:3000
```

### 2. Run the FastAPI Server
```bash
.venv/bin/uvicorn backend.main:app --reload --port 8000
# Interactive Swagger docs: http://localhost:8000/docs
```

### 3. Run the Full Automated Test Suite
```bash
.venv/bin/pytest -v
# 48 passed (Days 1–4, 11-Product Stack, Cowork API, and High-Impact Upgrades)
```

---

## Key API Endpoints (`/api/v1`)

All endpoints accept optional header `X-Demo-Session: <id>` (defaults to `"default_demo"`) and return `{ "error": "CODE", "message": "..." }` on errors. See [`API_CONTRACT.md`](API_CONTRACT.md) for full schemas.

| Domain | Endpoints |
| :--- | :--- |
| **Health, Demo & Profile** | `GET /health`, `POST /demo/reset`, `GET/PATCH /profile`, `GET /languages`, `PATCH /profile/language` |
| **Dashboard & Ledger** | `GET /dashboard`, `GET/POST /transactions`, `PATCH/DELETE /transactions/{id}` |
| **Local-First Ingestion** | `GET /ingest/sample-statement`, `POST /ingest/statement`, `POST /ingest/receipt` |
| **Cash & Udhaar Splits** | `POST /cash/checkin/parse`, `POST /cash/checkin/confirm`, `POST /splits/parse`, `POST /splits/confirm`, `GET /splits`, `PATCH /splits/{split_id}/settle` |
| **Impulse Engine & Shield** | `POST /purchase/assess`, `POST /purchase/{assessment_id}/override`, `GET/POST /shield`, `PATCH /shield/{id}`, `POST /impulse/{item_id}/resist` |
| **Goals, Leaks & Simulator** | `GET/POST /goals`, `PATCH/DELETE /goals/{id}`, `POST /simulate`, `GET /insights/leaks` |
| **Assistant, Voice & Briefing** | `POST /assistant/query`, `POST /assistant/voice`, `POST /assistant/roast`, `POST/DELETE /voice/clone`, `GET /briefing/weekly`, `GET /cowork/weekly-digest` |

### Live Unmocked Verification Notes
All 9 Sarvam AI integrations have been verified live against `https://api.sarvam.ai` (zero mocks, `fallback_used: false`):
- `sarvam-prism` calibrated `BUY / WAIT / AVOID` probabilities & transaction classification
- `sarvam-105b-conversations` (`reasoning_effort="low"`, `max_tokens=1024`) grounded explanations, NLU, and SQL assistant
- `saaras:v4` (`codemix`) + `bulbul:v4-flash` (`shubh_enhi_companion` + native regional speakers) voice round-trips
- `mayura:v1` Hindi (`hi-IN`) & Kannada (`kn-IN`) translations (`translation_fallback: false`)
- `client.dictate.transcribe` with SQLite `vocabulary=[{"word": ...}]` keyterms
- `glm5.3-flash` (`completions_v2`) CA spending roasts
- `client.voice_cloning.create_voice` → `convert` → `delete_voice` instant cloned-voice Impulse Shield warnings
