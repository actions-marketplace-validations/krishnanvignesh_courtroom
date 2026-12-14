# Spec: Billing Cycle Subscription Proration

- `calculateProratedChargeCents(planMonthlyCents, remainingDays, daysInCycle, creditCents = 0)` returns integer cents (`Math.round`).
- Reject `planMonthlyCents < 0`, `remainingDays < 0`, `daysInCycle <= 0`, `remainingDays > daysInCycle`, or `creditCents < 0` with `RangeError`.
- Prorate linearly using the actual `daysInCycle` (e.g. 28, 30, or 31 days — NEVER hardcode 30).
- Subtract optional `creditCents` and clamp final charge at `0` minimum.
