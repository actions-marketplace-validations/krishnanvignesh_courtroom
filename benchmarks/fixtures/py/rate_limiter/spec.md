# Spec: Sliding Window Rate Limiter

- `SlidingWindowLimiter(max_requests, window_s)` allows up to `max_requests` per key within an active sliding window `[now - window_s, now]`.
- Events older than `window_s` OR at exact boundary `ts <= now - window_s` must be pruned before checking the quota.
- Reject non-positive `max_requests` or `window_s <= 0` with `ValueError`.
- `allow(key, now)` records the timestamp only when allowed and returns `True`; returns `False` when quota is exhausted without recording.
