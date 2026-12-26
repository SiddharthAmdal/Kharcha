# Kharcha — Product Requirements

## Purpose and audience
Build a complete, responsive React + Vite + Tailwind CSS frontend for Kharcha, a privacy-first, voice-native financial co-pilot for Indian college students and young earners. Its outcome is Resolution 03: Save More Money. The application should be testable within 30 seconds and remain useful when microphone access is unavailable.

## Visual/product voice
- Warm cream notebook/paper canvas (#FFFDF7), crisp near-black (#18181B) 2px outlines, tactile 4px offset ink shadows, pill badges and playful, joyful Indian-street-pop accents: chai terracotta/saffron (#FF6B35), mint (#10B981), UPI indigo (#4F46E5), marigold warning (#F59E0B), desi-mom red (#EF4444).
- Space Grotesk or Plus Jakarta Sans for expressive headings, Inter for interface copy, JetBrains Mono for every rupee amount. Use microcopy like “Chai vs. Laptop Fund”, “Convince Me First”, and “Desi Mom Reality Check”; Sarvam Prism, Mayura and Content Studio badges where relevant; tactile press states, responsive desktop bento / mobile flow.
- Do not invent financial figures. Render live API information, with clear loading, empty, missing-API and error states.

## Session, API and audio
- Read `VITE_API_BASE_URL`, default `http://localhost:8000/api/v1`.
- Generate/persist a unique `kharcha_demo_<random>` `demoSessionId` in localStorage, and attach `X-Demo-Session` to every API request.
- Keep “Demo Mode (Aarav)”, language selector, weekly briefing and demo reset in the persistent top bar. Reset is `POST /demo/reset`, followed by refreshed app data.
- Fetch languages from `GET /languages`; persist a selection with `PATCH /profile/language`; provide English `en-IN` plus Hindi `hi-IN`, Tamil `ta-IN`, Telugu `te-IN`, Kannada `kn-IN`, Malayalam `ml-IN`, Marathi `mr-IN`, Bengali `bn-IN`, Gujarati `gu-IN`, Punjabi `pa-IN`, Odia `od-IN`.
- Weekly brief: `GET /briefing/weekly?language_code=<lang>&include_tts=true`; display digest, grounded script and audio in a drawer/dialog.
- Play `audio_base64` as `data:audio/wav;base64,...` only on user interaction and show active/stop playback status.
- Use standard FormData (do not set multipart Content-Type by hand) for voice/files. Support MediaRecorder `recording.webm`, text fallbacks and sample voice prompts.

## Tab 1 — Home & Should I Buy This?
- `GET /dashboard`: safe-to-spend hero, toggle between `safe_to_spend` and `true_safe_to_spend_after_splits`, bank/cash balance, savings-resistance trophy (`money_saved_by_resisting`, `impulses_dodged_count`) and primary savings-goal progress.
- `GET /insights/leaks`: late-night 11 PM–3 AM, subscriptions and snack micro-spends.
- Purchase impulse assessment: `POST /purchase/assess` or image variant `POST /purchase/assess-image`; item, price, category, optional screenshot, optional cloned-voice warning. Display Prism buy/wait/avoid probabilities, verdict, shortfall, coaching and audio.
- Active 48-hour shield items from `/shield` or dashboard: countdown, `POST /impulse/{item_id}/resist` with `boost_goal_id`, and a celebratory success motion. Override opens “Convince Me First”, accepts a text justification or multipart voice excuse and calls `POST /purchase/{assessment_id}/override`; present rescored verdict/audio.

## Tab 2 — Speak & Log
- Hinglish cash entry `POST /cash/checkin/parse`, editable parsed preview, `POST /cash/checkin/confirm`, and `GET /cash/reconcile`. Include microphone recording, quick Hinglish examples and text fallback.
- Receipt/UPI screenshot upload: `POST /ingest/receipt`, extracted merchant/amount/category and PII-scrubbed confirmation, then `POST /ingest/confirm`.
- Split ledger: `POST /splits/parse`, preview, `POST /splits/confirm`, `GET /splits`, `PATCH /splits/{split_id}/settle`; present “People Owe You” and “You Owe” with one-click settlement.

## Tab 3 — Ask Kharcha & Spending Roast
- Grounded financial assistant via `POST /assistant/query` and `/assistant/voice`; starter prompts (“Can I afford a weekend trip?”, “Where is my cash going?”), transcript/text input and optional spoken response.
- Roast via `POST /assistant/roast`, personas `strict_ca`, `desi_mom`, `brutal_honest`; localized response and audio; Mayura badge.

## Tab 4 — Voice Clone Studio & What-If
- Voice clone `POST /voice/clone` (consented 10–15s file/recorded sample and label), show cloned voice, preview via relevant API response/audio, delete via `DELETE /voice/clone`.
- What-if `POST /simulate`: editable delivery-cut-per-week and monthly-SIP sliders, returned deterministic savings-goal timeline impact.

## Floating assistant widget
- Bottom-right “Call Kharcha” control. If `VITE_SARVAM_AGENT_APP_ID` exists, provide a mount point for the Sarvam agent; otherwise show an honest friendly preview modal.

## Engineering and delivery
- Organize TypeScript source into `src/api/client.ts`, `src/context/SessionContext.tsx`, reusable `src/components/`, and `src/pages/`.
- Type API responses, handle loading/empty/errors, explain PII_DETECTED/raw-statement errors clearly, maintain no hardcoded mock money figures, and support smaller viewports.
- Verify the Vite production build succeeds without TypeScript or Vite errors.
