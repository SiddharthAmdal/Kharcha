---
name: kharcha-weekly-spend-watch
description: Generates and delivers a zero-hallucination weekly financial digest, impulse-shield scorecard, and savings-goal check-in from Kharcha's deterministic weekly briefing payload. Use every Sunday evening or whenever the user asks for their Kharcha weekly spend watch, budget digest, or resolution check-in.
---

# Kharcha Weekly Spend Watch

## Purpose
Transform Kharcha's deterministic `digest_payload` (from `GET /api/v1/briefing/weekly`) into a crisp, empathetic, zero-hallucination weekly financial briefing for Indian college students and young earners—ready to read in Cowork or send via Gmail on a weekly schedule.

## Strict Grounding Rules
1. **Zero LLM Arithmetic:** Never recalculate, estimate, or invent any rupee (`₹`) balance, Safe-to-Spend number, split amount, or percentage. Quote only the exact numbers returned in `digest_payload`.
2. **Missing Data Handling:** If `digest_payload` is not provided or the Kharcha endpoint is unreachable, state clearly that live ledger data is unavailable and ask the user to paste the JSON output of `GET /api/v1/briefing/weekly` (or connect the public Kharcha API URL) rather than guessing numbers.
3. **Tone:** Warm, grounded, witty, and concise—like a sharp friend who wants you to hit your savings goal without shaming you.
4. **Language:** Default to clear Indian English (with light Hinglish if the user writes in Hinglish), or match `language_code` when present in `digest_payload`.

## Step-by-Step Workflow
1. **Ingest `digest_payload`** from Kharcha's `GET /api/v1/briefing/weekly` endpoint (or pasted JSON / attached weekly summary).
2. **Verify Core Deterministic Metrics** (only include fields present in the payload):
   - **Safe-to-Spend Remaining** (`safe_to_spend` / `true_safe_to_spend`)
   - **Wallet Split:** Bank / UPI balance vs. Cash on hand
   - **Friend Splits (*Udhaar*):** Owed to you vs. You owe
   - **Weekly Spend Breakdown:** Total spent this week + top spending category
   - **48-Hour Impulse Shield Wins:** Number of resisted purchases and total `₹` saved
   - **Active Savings Goal Progress:** Target goal, saved so far, and remaining gap
3. **Generate the Structured Weekly Digest** using the exact output template below.
4. **Suggest 1 Concrete Action for Next Week** grounded strictly in the top spend category or impulse-shield pattern.

## Output Template

### Kharcha Weekly Spend Watch — [Week Date Range]

**1. Your Snapshot (100% Deterministic)**
- **Safe-to-Spend:** ₹[amount]
- **Bank / UPI:** ₹[amount] | **Cash:** ₹[amount]
- **Friend Splits:** Owed to you ₹[amount] | You owe ₹[amount]

**2. This Week's Spending & Impulse Shield**
- **Spent This Week:** ₹[amount] (Top category: [category])
- **Impulse Shield Wins:** [count] purchases resisted → **₹[amount] saved**

**3. Savings Goal Check-In**
- **[Goal Name]:** ₹[saved] / ₹[target] ([percent]%) — ₹[remaining] to go.

**4. One Move for Next Week**
> [1–2 sentence specific, encouraging action tied to their actual top category or resisted impulse.]

**5. Quick Reality Check**
- Close with one short, friendly question asking whether they want to park any upcoming wants in the 48-Hour Impulse Shield or adjust a category cap in Kharcha.
