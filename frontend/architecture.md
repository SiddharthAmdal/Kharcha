# Kharcha — Architecture & Design

## Product architecture
A single-page React + TypeScript + Vite app, styled with Tailwind CSS and a small set of reusable custom CSS tokens. The FastAPI service is external and configurable via `VITE_API_BASE_URL`; the client module adds the persisted `X-Demo-Session` header to all API requests, parses response/error bodies, and provides typed endpoint helpers. Local UI state and language preference are managed by `SessionContext`. Core views live in `src/pages/`; shared app shell, cards, toasts, loaders, audio, recording, uploads and modal/drawer primitives live in `src/components/`.

No local mock financial figures or backend database are introduced. When API data is unavailable, components show honest connection/empty states and allow non-financial UI flows to be explored without implying sample values are real. All primary feature screens are reachable through tabs within one SPA. Preview serves on the existing managed port 3000.

## Design — Indian student pocket-diary / neo-pop

### Design movement
Neo-brutalist notebook meets Indian street-pop stickers: cheerful and personal without losing financial clarity.

### Core principles
1. Make money status legible first; use high-contrast type and explicit labels.
2. Let every action feel tactile: ink outlines, offset shadows, confident pressed states.
3. Give the product a human, culturally grounded voice through small Hindi/Hinglish flourishes, chai and savings-goal motifs.
4. Never substitute decorative examples for a user's actual financial data.

### Color philosophy
Use paper cream (#FFFDF7) to feel like a pocket diary rather than a bank portal. Near-black ink (#18181B) makes card edges and controls feel printed and direct. Chai terracotta (#FF6B35) adds energetic emphasis; mint paisa (#10B981) signals progress/resistance; UPI indigo (#4F46E5) is reserved for trusted utility; marigold (#F59E0B) highlights caution; desi-mom red (#EF4444) signals avoid/error. Maintain AA-ish contrast for text and never communicate verdict through color alone.

### Layout paradigm
A narrow sticky header over a spacious, asymmetrical desktop bento canvas that collapses into an orderly, single-column mobile feed. On desktop the safe-to-spend hero owns the first row, alongside savings and leak summaries; action and transaction cards sit nearby. Persistent tab navigation stays close to the content and becomes horizontally scrollable on small screens. Keep a fixed compact assistant launcher in the lower-right.

### Signature elements
- Ink-outline cards with a 4px offset shadow and one small rotation or sticker detail used sparingly.
- Rupee amounts set in JetBrains Mono, paired with pill-shaped label badges.
- Chai/cup/piggy-bank icon mark with tiny “AI”/model stickers and purposeful celebratory confetti.

### Interaction philosophy
Show one obvious next action at a time, provide keyboard-operable native controls and text fallbacks for audio, and show parse/extract previews before any confirm action. Buttons visibly depress. Failure never loses entered text. Uploads preserve multipart boundaries, and users explicitly trigger audio playback.

### Animation
Use short 140–220ms transitions for press, hover and tab changes; gently animate the assessment meter only when real results arrive; honor `prefers-reduced-motion`. Confetti is brief, local to a successful resisted purchase, and never blocks interaction. A discreet pulse denotes actual audio playback, not a simulated process.

### Typography system
Space Grotesk for expressive headings, Inter for compact controls and body copy, JetBrains Mono for all `₹` financial figures and probability values. Fallback to system sans/monospace when remote font loading is unavailable.

### Brand essence
A friendly pocket co-pilot for Indian students and young earners that helps save more without shaming every chai. Personality: cheeky, candid, protective.

### Brand voice
Headlines and buttons should sound like a smart friend; short, warm and direct. Examples: “Should I buy this?” and “Chai vs. Laptop Fund”. Errors explain what happened and the next step without blame.

### Wordmark & logo
Use a custom drawn compact chai-cup/piggy-bank mark (CSS/SVG line art) next to a bold Kharcha wordmark; do not rely on a generic pig emoji as the only identity.

### Signature brand color
Chai terracotta `#FF6B35`, balanced by cream paper and ink black.
