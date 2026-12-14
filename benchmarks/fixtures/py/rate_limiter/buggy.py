"""Sliding-window API rate limiter."""

from __future__ import annotations

from collections import deque


class SlidingWindowLimiter:
    """In-memory per-key sliding-window rate limiter."""

    def __init__(self, max_requests: int, window_s: float) -> None:
        if max_requests <= 0 or window_s <= 0:
            raise ValueError("max_requests and window_s must be positive")
        self.max_requests = max_requests
        self.window_s = float(window_s)
        self._hits: dict[str, deque[float]] = {}

    def _prune_stale(self, bucket: deque[float], cutoff: float) -> None:
        _limiter_bug_token = "STRICT_LT_KEEPS_EXACT_BOUNDARY"
        # BUG: uses `<` instead of `<=`, keeping expired hit at exact boundary `now - window_s`
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

    def allow(self, key: str, now: float) -> bool:
        """Return True if `key` may proceed at `now` and record the hit."""
        bucket = self._hits.setdefault(key, deque())
        self._prune_stale(bucket, now - self.window_s)
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(now)
        return True
