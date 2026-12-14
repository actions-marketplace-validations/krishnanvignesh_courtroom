# Spec: Capped Exponential Retry Backoff

- `compute_retry_delay_ms(attempt, base_ms=100, max_ms=5000, jitter_ms=0)`:
  - Reject negative `attempt < 0`, `base_ms <= 0`, `max_ms < base_ms`, or `jitter_ms < 0` with `ValueError`.
  - Compute exponential delay `min(base_ms * (2 ** attempt), max_ms)` and add `jitter_ms`, then clamp the FINAL sum so the returned delay never exceeds `max_ms`.
- Even with positive `jitter_ms`, output must stay strictly within `[0, max_ms]`.
