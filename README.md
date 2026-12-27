# Kharcha — Know How All Rupees Can Help

> **An Indian pocket money co-pilot that intervenes *before* you swipe — built on 100% deterministic Python + SQLite math (zero LLM hallucination) with all 11/11 Sarvam AI products wired live end-to-end.**

[![Live App](https://img.shields.io/badge/Live%20App-HTTPS%20on%20Railway-0F766E?style=for-the-badge)](https://kharcha-production-8d031281.up.railway.app)
[![Demo Video](https://img.shields.io/badge/Demo%20Video-Watch%20Walkthrough-DC2626?style=for-the-badge)](https://drive.google.com/file/d/1RCRCGMkpJfDHHlu5F-2GQIFttzfP6WGB/view?usp=drive_link)
[![11/11 Sarvam Products](https://img.shields.io/badge/Sarvam%20AI%20Stack-11%2F11%20Products%20Live-2563EB?style=for-the-badge)](#all-1111-sarvam-ai-products-integration-matrix)
[![10 Indian Languages](https://img.shields.io/badge/Languages-English%20%2B%2010%20Indian%20Languages-D97706?style=for-the-badge)](#60-second-judge-walkthrough-try-it-live)
[![Deterministic Math](https://img.shields.io/badge/Financial%20Math-100%25%20Deterministic%20Python%20%2B%20SQLite-059669?style=for-the-badge)](#engineering-privacy--polish-highlights)
[![Tests](https://img.shields.io/badge/Pytest-48%2F48%20Passing-16A34A?style=for-the-badge)](#automated-testing--verification)

### Instant Judge Links
| Resource | Link |
| :--- | :--- |
| **Live App (HTTPS)** | https://kharcha-production-8d031281.up.railway.app |
| **Health Check** | https://kharcha-production-8d031281.up.railway.app/health |
| **Interactive API Docs** | https://kharcha-production-8d031281.up.railway.app/docs |
| **Demo Video** | https://drive.google.com/file/d/1RCRCGMkpJfDHHlu5F-2GQIFttzfP6WGB/view?usp=drive_link |
| **Status** | **Shipped** · 11/11 Sarvam Products Live · Auto-Seeded Demo Ledger (No Login Required) |

*(Positioning: Kharcha is built for the Sarvam AI Year-End Hackathon — **Resolution 03: Save More Money**. It is a personal spending coach and reality-check companion, not a SEBI-registered investment or tax advisor.)*

---

## 60-Second Judge Walkthrough (Try It Live)

Open **https://kharcha-production-8d031281.up.railway.app** — no signup or setup required. Every visitor gets an isolated `X-Demo-Session` pre-seeded with **Aarav Sharma's** Bengaluru college ledger (`₹6,600` Bank/UPI, `₹850` Cash, `₹3,700` unpaid PG/mess commitments, `₹1,000` emergency reserve, `₹500` Coding Laptop pledge → **`₹2,250` Safe-to-Spend**, plus 2 college *udhaar* splits, late-night orders, and a flagged duplicate).

1. **Switch Indian Languages (Mayura + Bulbul v4 Flash):** Use the language picker in the top bar to switch between English and **10 Indian languages** (`hi-IN`, `ta-IN`, `te-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `bn-IN`, `gu-IN`, `pa-IN`, `od-IN`), then click **Play weekly brief** to hear a grounded, translated 30-second briefing.
2. **2-Second Hinglish Voice Expense Logging + Date Backlog (Saaras v4):** Open **Speak & Log** (`/speak`), record or type *"spent 2000 via UPI on groceries and 80 in cash on auto"*, preview the automatic `Bank / UPI` vs `Cash` split, confirm, and watch **Home** balances and the **Date Backlog** update live.
3. **Bank Statement / UPI Screenshot Extraction (Document AI + PII Guard):** In **Speak & Log**, upload a UPI payment screenshot or PDF bank statement — sensitive identifiers (PAN, IFSC, UTR, account numbers, emails) are scrubbed before ingestion and extracted rows flow directly into Safe-to-Spend and Silent Leaks.
4. **Udhaar / Friend Splits + SQL-Grounded Ask Kharcha (Sarvam 105B + Bulbul v4 Flash):** Toggle **After Splits** on **Home** to see net `true_safe_to_spend_after_splits` (both *owed to you* and *you owe*), then open **Ask Kharcha** (`/ask`) to ask *"What is my safe to spend right now?"* by text or voice and play the spoken response.
5. **Roast Arena + Instant Voice Cloning + 48-Hour Impulse Shield (Token Factory + Content Studio + Prism + Dictate):** Run a leak-aware **Strict CA / Desi Mom / Brutally Honest** roast in **Ask Kharcha**, then open **Voice & What-if** (`/studio`) to clone a 10–15s voice clip, evaluate a `₹2,500` purchase with calibrated `BUY / WAIT / AVOID` probabilities, test the **"Convince Me First"** voice override, or park it in the **48-Hour Impulse Shield** and click **I Resisted → Boost Goal** on **Home**.
6. **Live "Call Kharcha" Voice Agent + Indus Cowork Weekly Digest (Voice Agents + Cowork):** Click the **Call Kharcha** button in the bottom-right corner for a live hands-free voice call over same-origin `/api/sarvam/`, and inspect `GET /api/v1/cowork/weekly-digest` — the deterministic Custom API powering our deployed **Kharcha Spend Watch** Indus Cowork agent with Gmail weekly digest delivery.

---

## All 11/11 Sarvam AI Products Integration Matrix

All core Sarvam SDK (`sarvamai==0.1.52`) calls are centralized in [`backend/services/sarvam_service.py`](backend/services/sarvam_service.py) with strict timeouts and deterministic fallbacks, complemented by dedicated server passthrough and Cowork routers.

| # | Sarvam Product | Feature in Kharcha | Verified Code & Endpoint(s) | Live Verification |
| :-: | :--- | :--- | :--- | :--- |
| **1** | **Sarvam 105B** (`sarvam-105b-conversations`) | Merchant cleanup, receipt/statement structuring, Hinglish cash & *udhaar* NLU, grounded purchase explanations, SQL-grounded assistant, and 30s weekly briefing script (`reasoning_effort="low"`, `max_tokens=1024`) | [`backend/services/sarvam_service.py`](backend/services/sarvam_service.py) (`client.chat.completions`) · `POST /api/v1/ingest/*`, `/api/v1/cash/checkin/parse`, `/api/v1/splits/parse`, `/api/v1/purchase/*`, `/api/v1/assistant/*`, `GET /api/v1/briefing/weekly` | Verified live (`fallback_used: false`, zero hallucinated rupees) |
| **2** | **Sarvam Prism** (`sarvam-prism`) | ~44ms calibrated transaction classification (`type` + `category`), impulse purchase `BUY / WAIT / AVOID` probabilities summing to `1.0`, and override excuse scoring | [`backend/services/sarvam_service.py`](backend/services/sarvam_service.py) (`client.decisions.create`) · `POST /api/v1/ingest/statement`, `POST /api/v1/purchase/assess`, `POST /api/v1/purchase/{assessment_id}/override` | Verified live (`fallback_used: false`, calibrated probabilities sum to `1.0`) |
| **3** | **Document AI / Sarvam Vision** | In-memory OCR for UPI payment screenshots, shop receipts, e-commerce product pages, and multi-row PDF bank statements (never written to disk) | [`backend/services/sarvam_service.py`](backend/services/sarvam_service.py) (`client.doc_ai.parse` → `get_status` → `get_results`) · `POST /api/v1/ingest/receipt`, `POST /api/v1/purchase/assess` (`multipart/form-data`) | Verified live + covered by multi-row PDF & receipt tests |
| **4** | **Saaras v4 (STT)** (`saaras:v4`, `mode="codemix"`) | Hinglish + Indian English voice transcription for Cash Check-In, Udhaar/Splits voice logging, and Ask Kharcha voice queries (16kHz mono PCM WAV from browser) | [`backend/services/sarvam_service.py`](backend/services/sarvam_service.py) (`client.speech_to_text.transcribe`), [`frontend/src/components/VoiceRecorder.tsx`](frontend/src/components/VoiceRecorder.tsx) · `POST /api/v1/cash/checkin/parse`, `POST /api/v1/splits/parse`, `POST /api/v1/assistant/voice` | Verified live round-trip (WAV → Hinglish transcript → structured items) |
| **5** | **Bulbul v4 Flash (TTS)** (`bulbul:v4-flash`) | Low-latency spoken responses across English + 10 Indian languages with native regional speakers and `_humanize_for_tts` sanitization | [`backend/services/sarvam_service.py`](backend/services/sarvam_service.py) (`client.text_to_speech.convert`) · `/api/v1/assistant/voice`, `/api/v1/assistant/query`, `/api/v1/assistant/roast`, `/api/v1/purchase/*`, `/api/v1/briefing/weekly` | Verified live (`tts_available: true`, non-empty WAV base64) |
| **6** | **Mayura (Translate)** (`mayura:v1`, `mode="modern-colloquial"`) | On-the-fly colloquial translation of verdicts, assistant answers, roasts, and weekly briefings across 10 Indian languages (`hi-IN`, `ta-IN`, `te-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `bn-IN`, `gu-IN`, `pa-IN`, `od-IN`) | [`backend/services/sarvam_service.py`](backend/services/sarvam_service.py) (`client.text.translate`), [`backend/routers/demo_profile.py`](backend/routers/demo_profile.py) · `GET /api/v1/languages`, `PATCH /api/v1/profile/language` | Verified live in Hindi (`hi-IN`) & Kannada (`kn-IN`) (`translation_fallback: false`) |
| **7** | **Sarvam Dictate** | Keyterm-aware voice transcription for the *"Convince Me First"* override gate, dynamically seeded from SQLite goal names, commitments, and top merchants (`vocabulary=[{"word": ...}]`) | [`backend/services/sarvam_service.py`](backend/services/sarvam_service.py) (`client.dictate.transcribe`), [`backend/routers/purchase.py`](backend/routers/purchase.py) · `POST /api/v1/purchase/{assessment_id}/override` | Verified live with SQLite keyterms (`fallback_used: false`) |
| **8** | **Token Factory** (`glm5.3-flash`) | Second-opinion *"Strict CA / Desi Mom / Brutally Honest"* spending roasts grounded strictly in live SQLite balances and deterministic silent leaks | [`backend/services/sarvam_service.py`](backend/services/sarvam_service.py) (`client.chat.completions_v2`), [`backend/routers/assistant.py`](backend/routers/assistant.py) · `POST /api/v1/assistant/roast` | Verified live (`fallback_used: false`, exact SQLite leak figures) |
| **9** | **Content Studio (Instant Voice Cloning)** | *"Future-Self / Mom Mode"*: clones a 10–15s in-memory consent WAV clip so Impulse Shield warnings & weekly briefs speak in your own (or parent's) voice, with Bulbul fallback | [`backend/services/sarvam_service.py`](backend/services/sarvam_service.py) (`client.voice_cloning.create_voice` / `convert` / `delete_voice`), [`backend/routers/voice_clone.py`](backend/routers/voice_clone.py) · `POST/DELETE /api/v1/voice/clone`, `/api/v1/purchase/*` | Verified live (`create_voice` → `convert` → `delete_voice` round-trip) |
| **10** | **Sarvam Voice Agents ("Call Kharcha")** | Embedded live voice agent widget (`@sarvam/voice-agents-embed@1.0.0`) with Level 1 same-origin server passthrough injecting `X-API-Key` server-side | [`backend/routers/voice_agent.py`](backend/routers/voice_agent.py) (`/api/sarvam/{path:path}`), [`frontend/index.html`](frontend/index.html), [`frontend/src/components/SarvamVoiceWidget.tsx`](frontend/src/components/SarvamVoiceWidget.tsx) | Verified live (`200 OK` signed `wss://apps.sarvam.ai/...` over HTTPS) |
| **11** | **Indus Cowork ("Kharcha Spend Watch")** | Deterministic Custom API endpoint with optional `X-Cowork-Key` header auth + Cowork Skill powering the deployed `Kharcha Spend Watch` agent with Gmail connector for weekly digests | [`backend/routers/cowork.py`](backend/routers/cowork.py) (`GET /api/v1/cowork/weekly-digest`), [`cowork/kharcha-weekly-spend-watch/SKILL.md`](cowork/kharcha-weekly-spend-watch/SKILL.md) | Verified live + `X-Cowork-Key` auth & payload covered in pytest |

---

## System Architecture

```mermaid
flowchart TD
    Browser["Browser SPA - React + TypeScript + Browser PII Guard + SarvamVoiceWidget"]
    Railway["Single-Origin FastAPI Container on Railway - HTTPS"]
    Static["Static SPA Assets - frontend/dist"]
    PII["pii_guard.py - Defense-in-Depth PAN, IFSC, UTR, Email Scrubber"]
    Engine["finance_engine.py - 100% Deterministic Safe-to-Spend, Leaks, Splits, What-If"]
    DB[("Persistent SQLite Volume - /data/kharcha.db with Auto-Seed")]
    Proxy["voice_agent.py - /api/sarvam/* Server-Side X-API-Key Passthrough"]
    Sarvam["Sarvam AI Platform - 105B, Prism, Doc AI, Saaras, Bulbul, Mayura, Dictate, Token Factory, Voice Cloning, Voice Agents"]
    Cowork["Indus Cowork - Kharcha Spend Watch Skill + Gmail Weekly Digest"]

    Browser -->|"HTTPS SPA + /api/v1/* + /api/sarvam/*"| Railway
    Railway --> Static
    Railway --> PII
    PII --> Engine
    Engine <--> DB
    Engine -->|"Exact Math Snapshot"| Sarvam
    Railway --> Proxy
    Proxy -->|"X-API-Key Server-Side"| Sarvam
    Cowork -->|"GET /api/v1/cowork/weekly-digest + X-Cowork-Key"| Railway
```

---

## Engineering, Privacy & Polish Highlights

- **Zero-Hallucination Finance Engine ([`backend/services/finance_engine.py`](backend/services/finance_engine.py)):**
  - Canonical formula: `safe_to_spend = max(0, (bank_balance + cash_balance) - reserved_commitments - emergency_reserve - pending_goal_contributions)`
  - Net splits formula: `true_safe_to_spend_after_splits = max(0, safe_to_spend + total_owed_to_you - total_you_owe)`
  - All intermediate arithmetic stays unrounded in Python floats and rounds to 2 decimals only at JSON serialization. ATM withdrawals (`bank → cash`), cash deposits (`cash → bank`), and flagged duplicates are excluded from spend/income totals. LLMs **never** calculate rupee amounts.
- **Browser-Side & Server-Side PII Redaction ([`backend/services/pii_guard.py`](backend/services/pii_guard.py)):**
  - `POST /api/v1/ingest/statement` strictly rejects raw file uploads (`400 RAW_STATEMENT_REJECTED`) and unmasked PAN, IFSC, 10+ digit account/UTR numbers, or raw emails (`422 PII_DETECTED`).
  - All OCR outputs (`raw_ocr_text_redacted`) and STT voice transcripts are scrubbed via `pii_guard.scrub_pii` in-memory; uploaded media is never written to disk.
- **Same-Origin Voice Agent Security ([`frontend/src/components/SarvamVoiceWidget.tsx`](frontend/src/components/SarvamVoiceWidget.tsx), [`backend/routers/voice_agent.py`](backend/routers/voice_agent.py)):**
  - `@sarvam/voice-agents-embed@1.0.0` has an upstream quirk where it falls back to fetching `https://apps.sarvam.ai/api/app-runtime/*` directly. `SarvamVoiceWidget.tsx` intercepts only those runtime URLs, rewrites them to same-origin `/api/sarvam/`, and strips any placeholder key header so `SARVAM_VOICE_AGENTS_API_KEY` stays strictly server-side on HTTPS.
- **Production TTS Polish ([`backend/services/sarvam_service.py`](backend/services/sarvam_service.py)):**
  - `_humanize_for_tts` automatically converts raw `snake_case` tokens (e.g., `safe_to_spend`, `total_available`, `net_split_balance`) into plain space-separated words and strips markdown backticks before Bulbul v4 Flash or cloned-voice synthesis so TTS never reads *"underscore"* aloud.
- **Zero-Cold-Start / Persistent Demo State ([`Dockerfile`](Dockerfile), [`backend/database.py`](backend/database.py), [`backend/main.py`](backend/main.py)):**
  - Multi-stage Docker build compiles `frontend/dist` and serves both the SPA and API from a single FastAPI origin on Railway.
  - Mounting a Railway volume at `/data` with `DATABASE_PATH=/data/kharcha.db` persists SQLite across deploys; on first boot (0 transactions), FastAPI auto-seeds Aarav's full student ledger immediately.

---

## Key API Endpoints

All `/api/v1/*` endpoints accept optional header `X-Demo-Session: <id>` (defaults to `"default_demo"`) and return `{ "error": "CODE", "message": "..." }` on errors.

| Domain | Endpoints |
| :--- | :--- |
| **Health & Platform** | `GET /health`, `GET /api/v1/health`, `GET /docs`, `ANY /api/sarvam/{path:path}` |
| **Indus Cowork** | `GET /api/v1/cowork/weekly-digest` *(optional `X-Cowork-Key` auth)* |
| **Demo, Profile & Languages** | `POST /api/v1/demo/reset`, `GET/PATCH /api/v1/profile`, `GET /api/v1/languages`, `PATCH /api/v1/profile/language` |
| **Dashboard & Ledger** | `GET /api/v1/dashboard`, `GET/POST /api/v1/transactions`, `PATCH/DELETE /api/v1/transactions/{id}`, `PATCH /api/v1/transactions/{id}/date` |
| **Ingestion (Redacted & OCR)** | `GET /api/v1/ingest/sample-statement`, `POST /api/v1/ingest/statement`, `POST /api/v1/ingest/receipt` |
| **Cash & Udhaar Splits** | `POST /api/v1/cash/checkin/parse`, `POST /api/v1/cash/checkin/confirm`, `POST /api/v1/splits/parse`, `POST /api/v1/splits/confirm`, `GET /api/v1/splits`, `PATCH /api/v1/splits/{split_id}/settle` |
| **Impulse Engine & 48h Shield** | `POST /api/v1/purchase/assess`, `POST /api/v1/purchase/{assessment_id}/override`, `GET/POST /api/v1/shield`, `PATCH /api/v1/shield/{shield_id}`, `POST /api/v1/impulse/{item_id}/resist` |
| **Goals, Leaks & What-If** | `GET/POST /api/v1/goals`, `PATCH/DELETE /api/v1/goals/{goal_id}`, `POST /api/v1/simulate`, `GET /api/v1/insights/leaks` |
| **Assistant, Roast & Voice** | `POST /api/v1/assistant/query`, `POST /api/v1/assistant/voice`, `POST /api/v1/assistant/roast`, `POST/DELETE /api/v1/voice/clone`, `GET /api/v1/briefing/weekly` |

---

## Local Development, Docker & Railway Deployment

### 1. Run Locally (Backend + Frontend)
```bash
# Backend (port 8000)
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env   # add SARVAM_API_KEY & SARVAM_VOICE_AGENTS_API_KEY
.venv/bin/uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

# Frontend (port 3000, proxies /api/sarvam -> 127.0.0.1:8000)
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

### 3. Deploy on Railway
1. Connect this GitHub repository to a new Railway service (Railway auto-detects [`Dockerfile`](Dockerfile)).
2. Attach a persistent Volume mounted at `/data`.
3. Configure the environment variables below (set `DATABASE_PATH=/data/kharcha.db`).
4. Set Healthcheck Path to `/health` — Railway serves the React SPA, `/api/v1/*`, and `/api/sarvam/*` from one HTTPS origin.

### Environment Variables
| Variable | Required | Default | Purpose |
| :--- | :---: | :--- | :--- |
| `SARVAM_API_KEY` | **Yes** | `""` | Powers 9 core Sarvam AI products via `sarvamai` SDK (`backend/services/sarvam_service.py`) |
| `SARVAM_VOICE_AGENTS_API_KEY` | **Yes** *(for Call Kharcha)* | `""` | Server-side `X-API-Key` for `/api/sarvam/{path:path}` (`backend/routers/voice_agent.py`) |
| `DATABASE_PATH` | Optional *(recommended on Railway)* | `""` | SQLite file path (e.g., `/data/kharcha.db`); parent dir auto-created on boot |
| `DATABASE_URL` | Optional | `sqlite:///./kharcha.db` | Fallback SQLAlchemy DB URL when `DATABASE_PATH` is unset |
| `COWORK_API_KEY` | Optional | `""` | When set, requires matching `X-Cowork-Key` header on `GET /api/v1/cowork/weekly-digest` |
| `CORS_ORIGINS` | Optional | Localhost ports (`3000`, `4173`, `5173`) | Comma-separated allowed CORS origins for split-origin dev |
| `PORT` | Optional | `8000` | Injected automatically by Railway for `uvicorn` |

---

## Automated Testing & Verification

```bash
# Backend deterministic test suite (finance engine, PII guard, all 11 Sarvam integrations, Cowork auth, TTS polish)
.venv/bin/pytest -q
# Result: 48 passed

# Frontend TypeScript check + production Vite bundle
cd frontend && npm run build
# Result: tsc -b && vite build succeeded (0 errors)
```
