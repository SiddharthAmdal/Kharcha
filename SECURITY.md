# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability, credential leak, or PII redaction bypass in **Kharcha**, please do **not** open a public GitHub issue with exploit details. Instead, contact the maintainer directly via GitHub (`@SiddharthAmdal`) or open a private GitHub Security Advisory on `SiddharthAmdal/Kharcha`.

Please include:
- A clear description of the issue and affected endpoint/file.
- Steps to reproduce or a minimal proof-of-concept.
- Potential impact (e.g., cross-tenant access, PII leakage, secret exposure).

We aim to acknowledge reports within 48 hours.

---

## Security & Privacy Guarantees

1. **API Key Hygiene:**
   - `SARVAM_API_KEY`, `SARVAM_VOICE_AGENTS_API_KEY`, `JWT_SECRET_KEY`, `VOICE_AGENT_TOOLS_KEY`, and `COWORK_API_KEY` are loaded strictly from server-side environment variables and are never shipped in the frontend bundle.
   - The **Call Kharcha** voice widget routes runtime requests through our same-origin Level 1 FastAPI proxy (`/api/sarvam/{path:path}`), which injects `X-API-Key` server-side.
2. **Local-First Statement Privacy & PII Guard:**
   - `POST /api/v1/ingest/statement` strictly rejects raw file uploads (`400 RAW_STATEMENT_REJECTED`) and unmasked PAN, IFSC, 10+ digit account/UTR numbers, or raw email addresses (`422 PII_DETECTED`).
   - Uploaded receipts, PDFs, and audio clips are processed strictly in-memory (`BytesIO`) and never written to disk; all OCR text and voice transcripts pass through `backend/services/pii_guard.py:scrub_pii`.
3. **Multi-Tenant Isolation:**
   - Authenticated routes validate HS256 JWTs (`Authorization: Bearer <token>`) and scope every SQLite query and mutation strictly by `user_id` / `session_id`.
   - `POST /api/v1/demo/reset` never modifies registered users' data.

For full architectural details, see [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md).
