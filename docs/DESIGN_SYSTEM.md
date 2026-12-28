# Kharcha — Design System (`docs/DESIGN_SYSTEM.md`)

Kharcha uses a warm, editorial **paper-and-ink** visual language designed to feel like a candid notebook companion rather than an intimidating banking dashboard. All tokens and component rules below are pulled directly from [`frontend/src/index.css`](../frontend/src/index.css), [`frontend/index.html`](../frontend/index.html), and [`frontend/src/components/ui.tsx`](../frontend/src/components/ui.tsx).

---

## 1. Color Tokens (`:root` in `frontend/src/index.css`)

| Token | Hex | Usage |
| :--- | :--- | :--- |
| `--paper` | `#fffdf7` | Primary warm cream canvas & card surfaces (subtle dot-grid background `radial-gradient(#d7d0c1 0.65px, transparent 0.65px)` at `18px` pitch) |
| `--ink` | `#18181b` | Primary typography, `2px` card borders, hard editorial offset shadows (`4px 4px 0 #18181b`) |
| `--muted` | `#77746d` | Secondary captions, eyebrows, metadata timestamps |
| `--line` | `#e9e3d7` | Subtle internal dividers and hairline borders |
| `--orange` | `#ff6b35` | Primary accent, brand period, CTA shadow (`3px 3px 0 var(--orange)`), active nav icon |
| `--mint` | `#10b981` | Positive / safe states, live status dot, Goal Boost buttons, PII-scrubbed badges (`#dcfce7` / `#d1fae5`) |
| `--indigo` | `#4f46e5` | Focus rings (`3px solid #4f46e5`), Bank/UPI badges (`#e9e8ff`), voice badges |
| `--yellow` | `#f59e0b` | Caution / `WAIT` verdict, saffron badges (`#fff1c5`), Primary Goal card |
| `--red` | `#ef4444` | `AVOID` verdict, Silent Leak alerts, Regret Memory highlights (`#ffe1df` / `#feeceb`) |

---

## 2. Typography (`frontend/index.html`)

Loaded from Google Fonts with crisp system fallbacks:
- **Display & Headings:** `Space Grotesk` (`400`, `500`, `600`, `700`) — brand lockup, card headings, rupee hero figures, pill tabs, buttons.
- **Body & UI Copy:** `Inter` (`400`, `500`, `600`, `700`) — readable explanations, chat bubbles, form labels.
- **Micro-Labels & Badges:** `JetBrains Mono` (`400`, `500`, `600`) — uppercase `9px` eyebrows, model attribution pills (`SARVAM PRISM`, `TOKEN FACTORY`, `MAYURA · hi-IN`), risk scores, session IDs.

---

## 3. Core UI Primitives (`frontend/src/components/ui.tsx`)

| Component | Purpose |
| :--- | :--- |
| `Card` | `.paper-card` container with `2px solid var(--ink)` border and hard offset shadow |
| `Eyebrow` | Monospace uppercase category kicker paired with a `13–14px` Lucide icon |
| `Badge` | Pill tag (`mint`, `saffron`, `sun`, `indigo`, `red`, `lavender`, `cream`, `ink`) used for Sarvam model attribution and statuses |
| `Money` | Deterministic INR formatter (`Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })`) |
| `ProbabilityMeter` | CSS conic-gradient donut gauge displaying calibrated `BUY` / `WAIT` / `AVOID` probabilities |
| `ProgressBar` | Rounded goal completion bar with percentage readout |
| `Countdown` | Live 48-hour Impulse Shield timer updating every 30s |
| `Modal` | Accessible backdrop dialog (`Escape` to close, `role="dialog"`, `aria-modal="true"`) used for Weekly Brief, Convince Me First, and 3-Step Onboarding |
| `AudioButton` | Inline WAV base64 player with Play/Stop toggle for Bulbul v4 Flash and Content Studio cloned voice |
| `Spinner` & `LoadingRows` | Non-blocking inline loading states for every Sarvam AI action |

---

## 4. Layout, Navigation & Responsive Breakpoints

- **Desktop (`> 780px`):** Sticky `78px` `.topbar` (brand, Account Switcher / Demo badge, 11-language picker, Weekly Brief, Sync, Reset Demo) + `240px` sticky `.sidebar` with 4 primary routes (`/`, `/speak`, `/ask`, `/studio`) + live `<SarvamVoiceWidget />` anchored bottom-right.
- **Mobile (`<= 780px` / `<= 640px`):** Sidebar collapses into a compact `.mobile-tabbar` (`Home`, `Log`, `Ask`, `Studio`), multi-column grids (`personality-traits`, `forecast-grid`, `field-grid-2`) reflow cleanly to 1–2 columns, and topbar action labels collapse to icon-first controls.

---

## 5. 10-Language Localization Conventions

- Language selection in the topbar persists to `PATCH /api/v1/profile/language` and `localStorage` (`kharcha.language`).
- Every dropdown option displays both English and native script (`Hindi · हिन्दी`, `Kannada · ಕನ್ನಡ`, `Tamil · தமிழ்`, etc.).
- AI responses display explicit model + language provenance badges (e.g., `SARVAM 105B · MAYURA · hi-IN · BULBUL V4`) while keeping all rupee figures formatted consistently in INR (`₹`).
