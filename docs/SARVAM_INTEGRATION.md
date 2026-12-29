# Kharcha — Sarvam AI Integration Audit (`docs/SARVAM_INTEGRATION.md`)

Kharcha integrates **all 11/11 Sarvam AI products** live end-to-end. Every SDK call (`sarvamai>=0.1.52`) is centralized in [`backend/services/sarvam_service.py`](../backend/services/sarvam_service.py) with explicit timeouts, zero LLM arithmetic, and deterministic fallbacks (`fallback_used: true`).

---

## 1. Complete 11-Product Integration Matrix

| # | Sarvam Product | Model / SDK / Embed | Feature in Kharcha | Backend File(s) & Endpoint(s) | Timeout & Fallback |
| :-: | :--- | :--- | :--- | :--- | :--- |
| **1** | **Sarvam 105B** | `sarvam-105b-conversations` (`client.chat.completions`, `reasoning_effort="low"`, `max_tokens=1024`) | Merchant cleanup, receipt/PDF structuring, Hinglish cash & *udhaar* NLU, grounded purchase verdicts, personality 1-liner, SQL-grounded assistant, 30s weekly briefing | `sarvam_service.py` → `/api/v1/ingest/*`, `/cash/checkin/parse`, `/splits/parse`, `/purchase/*`, `/assistant/*`, `/insights/personality`, `/briefing/weekly` | `15s` (`10s` personality) → deterministic regex / template fallback |
| **2** | **Sarvam Prism** | `sarvam-prism` (`client.decisions.create`) | Calibrated transaction `type` + `category` classification, `BUY / WAIT / AVOID` purchase probabilities summing to `1.0`, and override excuse scoring | `sarvam_service.py` → `POST /api/v1/ingest/statement`, `POST /api/v1/purchase/assess` (`/evaluate`), `POST /api/v1/purchase/{id}/override` | `8s` → deterministic keyword & affordability rule fallback |
| **3** | **Document AI (Sarvam Vision)** | `client.doc_ai.parse` → `get_status` → `get_results` | In-memory OCR for UPI payment screenshots, printed receipts, e-commerce product pages, and multi-row PDF bank statements | `sarvam_service.py` → `POST /api/v1/ingest/receipt`, `POST /api/v1/purchase/assess` (`multipart/form-data`) | `15s` → hardened PDF text fallback or clean `422 OCR_EXTRACTION_FAILED` |
| **4** | **Saaras v4 (STT)** | `saaras:v4`, `mode="codemix"` (`client.speech_to_text.transcribe`) | Indian English + Hinglish voice transcription for Cash Check-In, Udhaar Splits, and Ask Kharcha voice queries (16kHz mono PCM WAV) | `sarvam_service.py`, `VoiceRecorder.tsx` → `POST /api/v1/cash/checkin/parse`, `/splits/parse`, `/assistant/voice` | `15s` → `pii_guard.scrub_pii` on transcript; clean error if unavailable |
| **5** | **Bulbul v4 Flash (TTS)** | `bulbul:v4-flash` (`client.text_to_speech.convert`, `output_audio_codec="wav"`) | Spoken responses across English + 10 Indian languages with native regional speakers, dedicated expressive female voice for **Desi Mom** roasts, and `_humanize_for_tts` sanitization | `sarvam_service.py` → `/assistant/query`, `/assistant/voice`, `/assistant/roast`, `/purchase/*`, `/briefing/weekly` | `12s` → graceful `audio_base64: null`, `tts_available: false` (never `500`) |
| **6** | **Mayura (Translate)** | `mayura:v1`, `mode="modern-colloquial"` (`client.text.translate`) | On-the-fly colloquial translation across 10 Indian languages while preserving deterministic rupee math | `sarvam_service.py`, `demo_profile.py` → `GET /api/v1/languages`, `PATCH /api/v1/profile/language`, wired across `/purchase/*`, `/assistant/*`, `/insights/personality`, `/briefing/weekly`, `/cowork/weekly-digest` | `10s` (chunked `< 1000` chars) → returns English original with `translation_fallback: true` |
| **7** | **Sarvam Dictate** | `client.dictate.transcribe` (`vocabulary=[{"word": ...}]`) | Keyterm-aware voice transcription for *"Convince Me First"* override gate, dynamically seeded from SQLite goals, commitments, and merchants | `sarvam_service.py`, `purchase.py` → `POST /api/v1/purchase/{assessment_id}/override` | `15s` → falls back to `saaras:v4` `transcribe_audio` + `pii_guard.scrub_pii` |
| **8** | **Token Factory** | `glm5.3-flash` (`client.chat.completions_v2`) | Leak- & regret-aware *"Strict CA / Desi Mom / Brutally Honest"* spending roasts grounded strictly in live SQLite numbers | `sarvam_service.py`, `assistant.py` → `POST /api/v1/assistant/roast` | `15s` → deterministic rule-based roast citing exact leaks |
| **9** | **Content Studio (Voice Cloning)** | `client.voice_cloning.create_voice` / `convert` / `delete_voice` | *"Future-Self / Mom Mode"*: clones a 10–15s in-memory consent WAV clip for Impulse Shield warnings & weekly briefs | `sarvam_service.py`, `voice_clone.py` → `POST/DELETE /api/v1/voice/clone`, `/purchase/*`, `/briefing/weekly` | `15s` → seamless fallback to `bulbul:v4-flash` |
| **10** | **Sarvam Voice Agents ("Call Kharcha")** | `@sarvam/voice-agents-embed@1.0.0` + Level 1 passthrough + 7 DB tools | Embedded live voice agent widget in Spotlight Mode with server-side `X-API-Key` proxy, 15-minute JWT Active-Caller Handoff, 3s live auto-sync, and 7 real SQLite read/write tools | `voice_agent.py` (`/api/sarvam/{path:path}`), `voice_tools.py` (`/api/v1/voice-tools/*`), `SarvamVoiceWidget.tsx` | `30s` proxy timeout; `kharcha_demo_user` fallback on expiry/logout |
| **11** | **Indus Cowork ("Kharcha Spend Watch")** | Custom Cowork Skill + Custom API endpoint | Zero-hallucination Sunday-evening weekly financial digest, Impulse Shield scorecard, and goal check-in with Gmail connector | `cowork/kharcha-weekly-spend-watch/SKILL.md`, `backend/routers/cowork.py` (`GET /api/v1/cowork/weekly-digest`) | Optional `X-Cowork-Key` auth; deterministic `digest_payload` always returned |

---

## 2. 10 Indian Languages Matrix (`SUPPORTED_LANGUAGES`)

Defined in [`backend/services/sarvam_service.py`](../backend/services/sarvam_service.py) and exposed via `GET /api/v1/languages`:

| Code | Language | Native Script | Mayura Translate | Bulbul v4 Flash Speaker |
| :--- | :--- | :--- | :---: | :--- |
| `en-IN` | English (India) | English | Default / Source | `shubh_enhi_companion` |
| `hi-IN` | Hindi | हिन्दी | `mayura:v1` | `shubh_enhi_companion` |
| `ta-IN` | Tamil | தமிழ் | `mayura:v1` | `gokul_ta_narration` |
| `te-IN` | Telugu | తెలుగు | `mayura:v1` | `kavitha_te_conversation` |
| `kn-IN` | Kannada | ಕನ್ನಡ | `mayura:v1` | `chaitra_kn_conversation` |
| `ml-IN` | Malayalam | മലയാളം | `mayura:v1` | `anagha_ml_companion` |
| `mr-IN` | Marathi | मराठी | `mayura:v1` | `ishita_mr_conversational` |
| `bn-IN` | Bengali | বাংলা | `mayura:v1` | `arnab_bn_conversation` |
| `gu-IN` | Gujarati | ગુજરાતી | `mayura:v1` | `bhavik_gu_conversation` |
| `pa-IN` | Punjabi | ਪੰਜਾਬੀ | `mayura:v1` | `anand_pa_conversation` |
| `od-IN` | Odia | ଓଡ଼ିଆ | `mayura:v1` | `debasish_or_narration` |

---

## 3. Production Speech & Audio Polish

- **Browser WAV Encoding ([`frontend/src/components/VoiceRecorder.tsx`](../frontend/src/components/VoiceRecorder.tsx)):** Browser `MediaRecorder` outputs WebM, which is incompatible with Content Studio Voice Cloning. `VoiceRecorder.tsx` decodes recorded audio in-browser via Web Audio API and encodes clean **16kHz mono 16-bit PCM WAV** (`recording.wav`) with zero external npm dependencies.
- **TTS Sanitization (`_humanize_for_tts`):** Before sending text to Bulbul v4 Flash or Content Studio cloned voice, `sarvam_service.py` converts `snake_case` tokens (e.g., `safe_to_spend` → `safe to spend`) and strips markdown backticks so TTS never reads `"underscore"` aloud.

---

## 4. Test Coverage

All 11 integrations and their fallback paths are covered in the 64-test pytest suite:
- `backend/tests/test_ingest.py` (Document AI, Prism classification, PII Guard, Sample Statement PII scrubbing)
- `backend/tests/test_day3.py` & `test_day4.py` (Prism verdicts, 105B, Saaras v4, Bulbul v4 Flash, Dictate override)
- `backend/tests/test_expansion_9_products.py` (Mayura 10 languages, Dictate keyterms, Token Factory roast, Content Studio voice cloning)
- `backend/tests/test_day3_upgrades.py` (Voice Agents Level 1 proxy, Indus Cowork `X-Cowork-Key` auth, `_humanize_for_tts`)
- `backend/tests/test_push1_auth_voice_tools.py` & `test_push2_intelligence.py` (7 Voice Agent DB tools including `delete_expense` protection & `query_expenses`, Active-Caller Handoff, Regret Memory injection, Roast persona separation, Personality fallback)
