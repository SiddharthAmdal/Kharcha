# Contributing to Kharcha

Thank you for your interest in contributing to **Kharcha**! This guide covers the repository layout, local setup, testing commands, and PR conventions.

---

## Repository Layout

```text
.
├── backend/
│   ├── main.py                  # FastAPI entrypoint, SPA static serving, startup auto-seed
│   ├── config.py                # Pydantic settings (.env + Railway env vars)
│   ├── database.py              # SQLAlchemy engine + idempotent PRAGMA SQLite migrations
│   ├── deps.py                  # PBKDF2 password hashing, HS256 JWT, auth dependencies
│   ├── models/                  # SQLAlchemy ORM models (User, UserProfile, Transaction, etc.)
│   ├── schemas/                 # Pydantic v2 request/response schemas
│   ├── routers/                 # FastAPI routers (/api/v1/* + /api/sarvam/*)
│   ├── services/
│   │   ├── finance_engine.py    # 100% deterministic Python financial math (zero LLM arithmetic)
│   │   ├── pii_guard.py         # Defense-in-depth PAN/IFSC/UTR/email blocker & scrubber
│   │   └── sarvam_service.py    # Centralized Sarvam AI SDK gateway with timeouts & fallbacks
│   └── tests/                   # 59 deterministic pytest tests
├── frontend/
│   ├── index.html               # Loads @sarvam/voice-agents-embed@1.0.0 & Google Fonts
│   └── src/
│       ├── api/                 # Centralized fetch client + TypeScript API types
│       ├── context/             # SessionContext (JWT auth, demo fallback, 11 languages, focus sync)
│       ├── components/          # UI primitives, VoiceRecorder (WAV), AuthOnboardingModal, SarvamVoiceWidget
│       └── pages/               # HomePage, SpeakPage, AskPage, StudioPage
├── cowork/
│   └── kharcha-weekly-spend-watch/SKILL.md
├── docs/                        # Deep-dive engineering docs & UI screenshots
├── Dockerfile                   # 2-stage Node 20 -> Python 3.11 single-origin Railway build
└── API_CONTRACT.md              # Authoritative REST API contract
```

---

## Local Setup

```bash
# 1. Backend
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env   # add SARVAM_API_KEY & SARVAM_VOICE_AGENTS_API_KEY
.venv/bin/uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

# 2. Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

---

## Running Verification Checks

Before opening a Pull Request, ensure both checks pass with zero errors:

```bash
# Backend deterministic test suite (59 tests)
.venv/bin/pytest -q

# Frontend TypeScript check + production Vite bundle
cd frontend && npm run build
```

---

## Engineering Guardrails & PR Conventions

1. **Zero LLM Arithmetic:** All rupee totals, balances, Safe-to-Spend math, anomalies, and forecasts must live deterministically in `backend/services/finance_engine.py`.
2. **Centralized AI Calls:** All `sarvamai` SDK calls must stay inside `backend/services/sarvam_service.py` with explicit timeouts and graceful fallbacks.
3. **Privacy & Key Hygiene:** Never log or commit `.env` secrets, raw bank statements, or unmasked PII.
4. **Contract Alignment:** Keep `API_CONTRACT.md` and `backend/schemas/` in sync for any route or payload change.
5. **Small, Scoped PRs:** Use clear Conventional Commit prefixes (`feat:`, `fix:`, `docs:`, `test:`, `chore:`) and include test output in your PR description.
