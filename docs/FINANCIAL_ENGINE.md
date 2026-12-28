# Kharcha — Deterministic Financial Engine (`docs/FINANCIAL_ENGINE.md`)

Every balance, ratio, anomaly, regret total, and forecast in Kharcha is computed deterministically in [`backend/services/finance_engine.py`](../backend/services/finance_engine.py). Intermediate arithmetic stays unrounded in Python floats and rounds to 2 decimal places (1 decimal for months/percentages) only at JSON serialization.

---

## 1. Canonical Safe-to-Spend Formula

```text
total_available = bank_balance + cash_balance
safe_to_spend   = max(0, total_available - reserved_commitments - emergency_reserve - pending_goal_contributions)
deficit_below_floor = max(0, (reserved_commitments + emergency_reserve + pending_goal_contributions) - total_available)
safe_per_day    = safe_to_spend / days_remaining_in_cycle
safe_per_week   = min(safe_to_spend, safe_per_day * 7)
```

### Accounting Integrity Rules (Enforced in `_compute_raw_metrics` & `record_transaction`)
1. **ATM Withdrawals (`atm_withdrawal`):** Atomic transfer `bank → cash` (`bank_balance -= amount`, `cash_balance += amount`). Excluded from `total_spent_this_cycle` and `total_income_this_cycle`.
2. **Cash Deposits (`cash_deposit`):** Atomic transfer `cash → bank` (`cash_balance -= amount`, `bank_balance += amount`). Excluded from income/spend totals.
3. **Internal Transfers (`transfer`):** Excluded from income/spend totals.
4. **Bill Payments (`bill_payment`):** Reduces account balance AND flips any linked `FixedCommitment.is_paid = True` so paid bills are never double-counted in `reserved_commitments`.
5. **Refunds (`refund`):** Credits the account balance and nets against the linked original purchase's category (`refund_of_id`) in `compute_category_breakdown`.
6. **Duplicates (`is_duplicate == True`):** Detected by `find_duplicate_transaction` (`date ± 1 day`, exact `amount`, same `account`, normalized merchant similarity `>= 0.72` via `difflib.SequenceMatcher`) and strictly excluded from all balance and spend totals.
7. **Cash Reconciliation (`apply_cash_reconciliation`):** Never silently overwrites `cash_balance`; writes an explicit `cash_reconciliation` transaction for the delta between tracked cash and `actual_cash_on_hand`.

---

## 2. Purchase Affordability & Emergency Reserve Rule (`compute_purchase_affordability`)

When evaluating a prospective purchase of `amount`:
- `safe_to_spend_after = max(0, safe_to_spend_before - amount)`
- `shortfall_beyond_safe = max(0, amount - safe_to_spend_before)`
- `delays_goal_pledge_by = min(shortfall_beyond_safe, pending_goal_contributions)`
- `touches_emergency_reserve = amount > (safe_to_spend_before + pending_goal_contributions)` *(shortfalls absorb pending goal pledges first, then the emergency reserve)*.

---

## 3. Weaponized Regret Memory (`compute_regret_summary`)

- Scans non-duplicate transactions where `is_regretted == True`.
- Computes:
  - `regret_count` = count of flagged items
  - `regret_total` = sum of flagged rupee amounts
  - `regret_rate_pct` = `(regret_total / max(total_expense_spend, regret_total)) * 100`
  - `top_regret_category` = category with highest regretted rupee sum
  - `recent_regrets` = top 3 most recent flagged items (`transaction_id`, `merchant`, `amount`, `category`, `date`, `note`)
- **Cross-App Injection:** Injected into `POST /api/v1/purchase/assess` (`/evaluate`), `GET /api/v1/voice-tools/context`, `POST /api/v1/voice-tools/evaluate`, `GET /api/v1/briefing/weekly`, and `POST /api/v1/assistant/roast` + `/query`. On `WAIT`/`AVOID` verdicts where `regret_total > 0`, Kharcha explicitly cites matching-category or recent regretted items.

---

## 4. 48-Hour Impulse Shield & Goal Boost

- **Statuses:** `cooling_off`, `still_considering`, `purchased`, `abandoned`, `resisted`.
- **Cooling Window:** `cooling_off_until = created_at + 48 hours`.
- **Saved Money Accounting:**
  - `total_saved_abandoned` (`compute_shield_summary`) sums **only** `status == "abandoned"`.
  - `money_saved_by_resisting` (`compute_resisted_savings`) sums items in `("abandoned", "resisted")`.
- **Resist → Goal Boost (`POST /api/v1/impulse/{item_id}/resist`):** Atomically marks an active item `"resisted"` and, when `boost_goal_id` is supplied, increments that goal's `current_amount` by `item.amount`.

---

## 5. Udhaar / Friend Splits Ledger (`compute_splits_summary`)

- Tracks open (`settled == False`) `SplitEntry` rows with `direction` in `{"owed_to_you", "you_owe"}`.
- `net_split_balance = total_owed_to_you - total_you_owe`
- `true_safe_to_spend_after_splits = max(0.0, safe_to_spend + net_split_balance)`

---

## 6. Silent Leak Detection & Unusual Spikes / Anomaly Detection (`detect_silent_leaks`)

1. **Late-Night Discretionary Spends:** Expenses/bill payments between `23:00` and `03:00` in discretionary categories (`food_dining`, `shopping`, `entertainment`, `electronics`, `other`).
2. **Recurring / Subscription Leaks:** Same normalized merchant appearing `2+` times across distinct dates with amounts within `±25%` of average (or in `subscriptions` / `rent_utilities`), annualized (`avg * 12`).
3. **Micro-Spend Frequency Leaks:** Food/groceries/entertainment expenses `<= ₹250`.
4. **Anomaly Detection (`detect_transaction_anomalies`):**
   - Groups non-duplicate debits and credits by `(direction, category)`.
   - For any category with `>= 3` transactions, computes **leave-one-out** `median`, `mean`, and population `std` (so a single massive spike does not inflate its own baseline).
   - Flags an outlier if `amount >= 2.2 * median` OR `(std > 0 and amount > mean + 1.8 * std and amount >= 1.5 * mean)`.
   - Also flags single discretionary `expense` debits `> 25%` of `monthly_allowance`.
   - Returns top 8 anomalies sorted by `(multiplier, amount)` descending.

---

## 7. Financial Personality Archetype Engine (`compute_financial_personality`)

Classifies users into one of 6 deterministic Indian archetypes using actual ledger signals:

| Archetype | Badge | Trigger Condition |
| :--- | :-: | :--- |
| **Midnight Swiggy Bandit** | 🌙 | `late_night_count >= 2` OR (`late_night_total >= ₹400` and `food_pct >= 25%`) |
| **Impulse Collector** | 🛍️ | `regret_count >= 3` and (`regret_pct >= 25%` OR `regret_total >= ₹1,000`) |
| **The Group Banker** | 🤝 | `owed_to_you >= ₹800` OR (`owed_to_you >= ₹400` and `owed_to_you >= 25%` of total spend) |
| **Weekend Splurger** | 🎉 | `weekend_spend_pct >= 45%` (Sat/Sun spend share) |
| **Silent Strategist** | ♟️ | `regret_count == 0`, `late_night_count == 0`, and `spend_ratio <= 45%` |
| **Balanced Builder** | 🧱 | Default when spending signals are steady |

**Risk Score (`0–100`):** `clamp(round(22 + min(30, regret_pct * 0.85) + min(22, late_night_count * 8) + min(18, spend_ratio * 22) + (8 if weekend_pct >= 45 else 0)), 8, 96)`.

---

## 8. 30 / 60 / 90-Day Financial Forecasting (`compute_financial_forecast`)

Projects 3 deterministic scenarios from `starting_balance = bank_balance + cash_balance`:
1. **`current_pace`:** Extrapolates `monthly_burn_current = (cycle_spent / elapsed_days) * 30`.
2. **`cut_leaks`:** Reduces monthly burn by `recurring_monthly + late_night_total + 0.5 * micro_spend_total` (capped at `monthly_burn_current`).
3. **`impulse_shield_zero_regret`:** Reduces monthly burn by `max(regret_monthly_pace, leak_monthly_saving * 1.15)` (capped at `monthly_burn_current`).

For each scenario:
- `net_monthly = monthly_allowance - unpaid_commitments - scenario_monthly_burn`
- `day_30 / day_60 / day_90 = starting_balance + net_monthly * {1, 2, 3}`
- `runway_days = min(999, round(starting_balance / daily_burn))`
- `top_goal_eta_days = round((top_goal_remaining / (base_goal_pledge + monthly_savings_delta)) * 30)`
- `days_saved_on_goal = max(0, baseline_eta_days - scenario_eta_days)`
