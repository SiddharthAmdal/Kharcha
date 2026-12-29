# Kharcha — Security & Threat Model (`docs/THREAT_MODEL.md`)

This document details Kharcha's security boundaries, credential isolation, multi-tenant access controls, and local-first PII redaction guarantees — verified directly against `backend/` and `frontend/`.

---

## 1. Secret & API Key Isolation

| Secret | Where Stored | Never Exposed To | Enforcement |
| :--- | :--- | :--- | :--- |
| `SARVAM_API_KEY` | Server `.env` / Railway env | Browser, logs, git | Read only inside `backend/config.py` → `sarvam_service.py` |
| `SARVAM_VOICE_AGENTS_API_KEY` | Server `.env` / Railway env | Browser, logs, git | Injected server-side by `backend/routers/voice_agent.py` (`/api/sarvam/{path:path}`); `SarvamVoiceWidget.tsx` strips any placeholder `X-API-Key` header |
| `JWT_SECRET_KEY` | Server `.env` / Railway env | Browser, logs, git | Used server-side in `backend/deps.py` for HS256 signing & verification |
| `VOICE_AGENT_TOOLS_KEY` | Server `.env` / Railway env | Browser, logs, git | Verified via constant-time `hmac.compare_digest` on `X-Voice-Agent-Key` in `backend/routers/voice_tools.py` |
| `COWORK_API_KEY` | Server `.env` / Railway env | Browser, logs, git | Verified via constant-time `hmac.compare_digest` on `X-Cowork-Key` in `backend/routers/cowork.py` |

- `.env` is listed in `.gitignore` and `.dockerignore`.
- Upstream proxy headers in `voice_agent.py` forward **only** `X-API-Key` (server-injected), `Content-Type`, and `Accept` — never blindly forwarding browser cookies or authorization headers to external hosts.

---

## 2. Multi-Tenant Authentication & Demo Mode Isolation

- **Password Hashing (`backend/deps.py`):** Uses Python stdlib `hashlib.pbkdf2_hmac("sha256", ..., 120_000 iterations)` with a 16-byte random salt (`secrets.token_hex(16)`) and constant-time `hmac.compare_digest` verification. Passwords are never logged or returned in any response.
- **JWT Validation (`backend/deps.py`):** HS256 tokens expire after 7 days (`exp`). Invalid, malformed, or expired Bearer tokens return `401` across all endpoints.
- **Strict Tenant Scoping (`backend/dependencies.py`):**
  - When `Authorization: Bearer <jwt>` is present, `get_session_id` resolves strictly to `user.id` (verified against `users` table), taking precedence over any `X-Demo-Session` header.
  - Every query and mutation across transactions, goals, splits, shield items, regrets, leaks, forecasts, and voice tools filters by `session_id == <resolved_user_id>`. Cross-user mutations (e.g., User B toggling regret on User A's transaction) return `404 NOT_FOUND`.
- **Demo Mode Protection:**
  - Unauthenticated requests fall back cleanly to `kharcha_demo_user` (Aarav Sharma).
  - `POST /api/v1/demo/reset` checks `User` table membership and **never** resets a registered user's account.
- **Active-Caller Handoff Boundaries (`backend/routers/voice_tools.py`):**
  - `POST /api/v1/voice-tools/active-caller` requires a valid Bearer JWT to register a non-demo `user_id` and automatically expires after **15 minutes**.
  - Before resolving an active caller, `_resolve_user_id` verifies the `user_id` exists in the `users` table. Logging out (`POST /api/v1/auth/logout`) or resetting demo immediately clears the active caller back to `kharcha_demo_user`.
- **Voice Deletion Source Protection (`POST /api/v1/voice-tools/delete-expense`):** Voice deletion is strictly scoped to the active user and only allows removing `manual`, `voice`, `dictate`, or `app` entries. Any transaction imported from a bank statement, receipt, or UPI screenshot (`statement`, `receipt`, `receipt_ocr`, `upi_screenshot`, `document_ai`) is rejected with `403 PROTECTED_SOURCE`. `POST /api/v1/voice-tools/expense` also enforces a 15-second duplicate-log guard on identical merchant + amount.

---

## 3. Local-First Privacy & Defense-in-Depth PII Guard

### Browser-Side Redaction
- Statement uploads are parsed and redacted in the browser before transmission; the 1-click Sample Statement preset in `SpeakPage.tsx` masks PAN, IFSC, and 10+ digit IDs client-side prior to calling `POST /api/v1/ingest/statement`.
- Uploaded receipts, PDFs, and audio clips are processed **strictly in-memory (`BytesIO`)** and never written to server disk.

### Server-Side Enforcement (`backend/services/pii_guard.py`)
1. **Raw Statement Rejection:** `POST /api/v1/ingest/statement` inspects `Content-Type` and rejects any `multipart/form-data` or non-JSON file upload with `400 RAW_STATEMENT_REJECTED`.
2. **Regex PII Blocklist (`assert_no_pii_in_rows` → `422 PII_DETECTED`):**
   - **PAN:** `\b[A-Z]{5}[0-9]{4}[A-Z]\b`
   - **IFSC:** `\b[A-Z]{4}0[A-Z0-9]{6}\b`
   - **Account / Phone / UTR Numbers (10+ digits):** `(?<!\d)\d{10,}(?!\d)`
   - **Email Addresses:** `\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b`
   - Error messages report only the PII category name and row index — never echoing the sensitive value back.
3. **OCR & STT Scrubbing (`scrub_pii`):** Masks PAN (`[REDACTED_PAN]`), IFSC (`[REDACTED_IFSC]`), Email (`[REDACTED_EMAIL]`), UPI handles (`[REDACTED_UPI]`), and 10+ digit numbers (`[REDACTED_NUM]`) on all Document AI OCR outputs and Saaras/Dictate transcripts before downstream LLM structuring or persistence.

---

## 4. Residual Risks & Mitigations (Hackathon Scope)

| Risk | Current Mitigation | Production Next Step |
| :--- | :--- | :--- |
| Single-process in-memory Active-Caller store | Works cleanly on single-replica Railway container with 15m TTL + DB user verification | Move active-caller state to Redis or SQLite table for multi-replica horizontal scaling |
| Public Demo Mode (`kharcha_demo_user`) shared across unauthenticated judges | 1-click **Reset demo** button + optional `X-Demo-Session` tab isolation | Per-visitor ephemeral demo sessions with periodic TTL cleanup |
| SQLite concurrency under heavy write load | WAL-friendly single-node Railway volume (`/data/kharcha.db`) | Swap `DATABASE_URL` to managed PostgreSQL (SQLAlchemy 2.0 ORM already portable) |
