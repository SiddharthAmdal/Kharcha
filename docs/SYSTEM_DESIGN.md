# Kharcha — System Design (`docs/SYSTEM_DESIGN.md`)

This document describes Kharcha's production architecture, single-origin Railway container topology, multi-tenant SQLite persistence, server-side Sarvam proxy, Active-Caller Handoff lifecycle, and Indus Cowork integration.

---

## 1. Architectural Principles

1. **SQL for Math, AI for Context:** All balances, Safe-to-Spend calculations, duplicate checks, ATM transfers, leak detection, anomaly thresholds, and 30/60/90-day forecasts execute deterministically in [`backend/services/finance_engine.py`](../backend/services/finance_engine.py) backed by SQLite. LLMs never calculate rupee amounts.
2. **Centralized Sarvam AI Gateway:** Every SDK call to `sarvamai>=0.1.52` goes through [`backend/services/sarvam_service.py`](../backend/services/sarvam_service.py) with explicit timeouts (`8s` Prism, `10s` Mayura, `12s` Bulbul, `15s` 105B/Vision/Saaras/Dictate/Cloning) and deterministic fallbacks (`fallback_used: true`) so live demos never return unhandled `500` errors.
3. **Single-Origin HTTPS Deployment:** One multi-stage [`Dockerfile`](../Dockerfile) builds `frontend/dist` (`node:20-slim`) and serves both the React SPA and FastAPI routes (`/api/v1/*`, `/api/sarvam/*`, `/health`, `/docs`) from the same HTTPS origin on Railway (`python:3.11-slim`).
4. **Zero-Friction Demo + True Multi-Tenancy:** Unauthenticated visitors land immediately on Aarav Sharma's pre-seeded college ledger (`kharcha_demo_user`). Registering or signing in issues an HS256 JWT (`Authorization: Bearer <token>`) that scopes all 12+ routers strictly to `user.id`.

---

## 2. High-Level Topology

```mermaid
flowchart TB
    subgraph Client["Browser SPA (React 18 + TypeScript + Vite 6)"]
        UI["Pages: Home, Speak & Log, Ask Kharcha, Voice & What-if"]
        PII_FE["Local Browser PII Masker (PAN, IFSC, UTR)"]
        WAV["Web Audio API 16kHz Mono PCM WAV Recorder"]
        WIDGET["@sarvam/voice-agents-embed@1.0.0 (SarvamVoiceWidget.tsx)"]
    end

    subgraph Railway["Single-Origin FastAPI Container on Railway (HTTPS)"]
        SPA["Static Assets & SPA Fallback (frontend/dist)"]
        AUTH["JWT Auth & Onboarding (backend/deps.py, routers/auth.py)"]
        PII_BE["Defense-in-Depth PII Guard (services/pii_guard.py)"]
        ENGINE["Deterministic Finance Engine (services/finance_engine.py)"]
        SARVAM_GW["Centralized Sarvam Gateway (services/sarvam_service.py)"]
        V_PROXY["Level 1 Voice Proxy (/api/sarvam/{path:path})"]
        V_TOOLS["7 Voice Agent Tools + Active-Caller Store (/api/v1/voice-tools/*)"]
        COWORK_API["Indus Cowork Custom API (/api/v1/cowork/weekly-digest)"]
    end

    subgraph Storage["Railway Persistent Volume (/data)"]
        DB[("SQLite (/data/kharcha.db)\nIdempotent PRAGMA Migrations\nMulti-tenant user_id Isolation")]
    end

    subgraph Sarvam["Sarvam AI Platform"]
        SDK_MODELS["9 SDK Products (105B, Prism, Doc AI, Saaras, Bulbul, Mayura, Dictate, Token Factory, Voice Cloning)"]
        SAMVAAD["Sarvam Samvaad Voice Agent Runtime (apps.sarvam.ai)"]
        COWORK["Indus Cowork (Kharcha Spend Watch Skill + Gmail)"]
    end

    UI -->|"HTTPS /api/v1/*"| AUTH
    PII_FE -->|"Redacted JSON"| PII_BE
    WAV -->|"In-Memory WAV"| SARVAM_GW
    WIDGET -->|"Rewritten to /api/sarvam/*"| V_PROXY
    AUTH --> ENGINE
    PII_BE --> ENGINE
    ENGINE <--> DB
    ENGINE -->|"Exact Math Snapshot"| SARVAM_GW
    SARVAM_GW --> SDK_MODELS
    V_PROXY -->|"Server-side X-API-Key"| SAMVAAD
    SAMVAAD -->|"X-Voice-Agent-Key Tool Callbacks"| V_TOOLS
    V_TOOLS <--> ENGINE
    COWORK -->|"X-Cowork-Key Weekly Poll"| COWORK_API
    COWORK_API --> ENGINE
```

---

## 3. Multi-Tenant Persistence & Zero-Downtime SQLite Migrations

- **Configurable Volume Path:** [`backend/config.py`](../backend/config.py) resolves `DATABASE_PATH` (e.g., `/data/kharcha.db` → `sqlite:////data/kharcha.db`) with fallback to `DATABASE_URL` (`sqlite:///./kharcha.db`). [`backend/database.py`](../backend/database.py) creates parent directories automatically via `os.makedirs(..., exist_ok=True)`.
- **Idempotent Startup Migrations:** On every boot, `init_db()` runs `Base.metadata.create_all(bind=engine)` followed by `run_idempotent_sqlite_migrations(engine)` which inspects `PRAGMA table_info(<table>)` across all 8 user-scoped tables (`user_profiles`, `fixed_commitments`, `transactions`, `savings_goals`, `purchase_assessments`, `impulse_shield_items`, `purchase_overrides`, `split_entries`) and safely issues `ALTER TABLE ... ADD COLUMN` only when columns (`user_id`, `preferred_language`, `cloned_voice_id`, `cloned_voice_name`, `boosted_goal_id`, `date_confirmed`, `is_regretted`, `regret_note`, `source`) are missing.
- **Session / User Alignment:** A SQLAlchemy `before_flush` event hook (`_sync_session_and_user_ids`) keeps `session_id` and `user_id` strictly aligned on every new ORM row.
- **Safe Auto-Seeding:** FastAPI's `lifespan` in [`backend/main.py`](../backend/main.py) seeds `kharcha_demo_user` **only** when `kharcha_demo_user` has `0` transactions. Registered users in the `users` table are never seeded with Aarav's demo transactions and are protected from `POST /api/v1/demo/reset`.

---

## 4. Call Kharcha: Same-Origin Proxy & Active-Caller Handoff

### Server-Side Level 1 Proxy (`backend/routers/voice_agent.py`)
1. `@sarvam/voice-agents-embed@1.0.0` has an upstream quirk where it falls back to `https://apps.sarvam.ai/api/app-runtime/*`.
2. [`frontend/src/components/SarvamVoiceWidget.tsx`](../frontend/src/components/SarvamVoiceWidget.tsx) intercepts only `window.fetch` calls starting with `https://apps.sarvam.ai/api/app-runtime/`, rewrites them to same-origin `/api/sarvam/...`, and strips any placeholder key header.
3. `backend/routers/voice_agent.py` forwards method, query params, body, `Content-Type`, and `Accept` to `https://apps.sarvam.ai/api/app-runtime/{path}` with `X-API-Key` injected strictly server-side from `SARVAM_VOICE_AGENTS_API_KEY`, returning the signed `wss://` session URL verbatim.

### Active-Caller Handoff (`backend/routers/voice_tools.py`)
Because the Samvaad agent's `on_start` hook may pass an omitted, `"auto"`, or `"kharcha_demo_user"` `user_id`, Kharcha implements a thread-safe 15-minute Active-Caller Handoff:

```mermaid
sequenceDiagram
    participant Browser as Browser SPA
    participant FastAPI as FastAPI (/api/v1/voice-tools)
    participant Samvaad as Sarvam Samvaad Agent
    participant SQLite as SQLite DB

    Browser->>FastAPI: POST /voice-tools/active-caller (Bearer JWT)
    FastAPI-->>Browser: 200 { status: "ok", user_id: "usr_..." } (15m TTL)
    Browser->>Samvaad: Click "Call Kharcha" (WSS via /api/sarvam/)
    Samvaad->>FastAPI: GET /voice-tools/context (X-Voice-Agent-Key)
    FastAPI->>SQLite: Resolve active caller -> query usr_... balances & regrets
    FastAPI-->>Samvaad: Compact JSON context + briefing_summary
    Samvaad->>FastAPI: POST /voice-tools/shield, /expense, /delete-expense, /split, or /expenses
    FastAPI->>SQLite: Query or persist record strictly under usr_... (blocks delete on imported rows)
    FastAPI-->>Samvaad: Deterministic summary / confirmation + updated safe_to_spend
    Browser->>FastAPI: 3s Active-Call Poll / Sync -> GET /dashboard (Bearer JWT)
    Note over Browser,FastAPI: Logout or 15m TTL expiry reverts active caller to kharcha_demo_user
```

---

## 5. Indus Cowork Architecture (`backend/routers/cowork.py`)

- [`cowork/kharcha-weekly-spend-watch/SKILL.md`](../cowork/kharcha-weekly-spend-watch/SKILL.md) defines the `kharcha-weekly-spend-watch` skill with strict zero-arithmetic grounding rules.
- [`backend/routers/cowork.py`](../backend/routers/cowork.py) exposes `GET /api/v1/cowork/weekly-digest` protected by optional constant-time `X-Cowork-Key` header verification (`COWORK_API_KEY`), returning `digest_payload` from `finance_engine.build_weekly_briefing_digest` + grounded `spoken_summary` for scheduled Sunday-evening Gmail digests.
