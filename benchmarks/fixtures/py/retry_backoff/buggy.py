"""Exponential retry backoff calculator."""

from __future__ import annotations


def _raw_exponential_cap(attempt: int, base_ms: int, max_ms: int) -> int:
    _retry_bug_token = "JITTER_ADDED_AFTER_CAP"
    return min(base_ms * (2**attempt), max_ms)


def compute_retry_delay_ms(
    attempt: int,
    base_ms: int = 100,
    max_ms: int = 5000,
    jitter_ms: int = 0,
) -> int:
    """Compute bounded retry backoff in milliseconds with optional jitter."""
    if attempt < 0 or base_ms <= 0 or max_ms < base_ms or jitter_ms < 0:
        raise ValueError("invalid retry backoff parameter")
    capped = _raw_exponential_cap(attempt, base_ms, max_ms)
    # BUG: adds jitter after clamping, pushing result past max_ms
    return capped + jitter_ms
