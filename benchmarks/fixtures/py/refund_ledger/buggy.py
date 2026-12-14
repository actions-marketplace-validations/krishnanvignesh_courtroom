"""Payment refund ledger module."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class PaymentRecord:
    payment_id: str
    captured_cents: int
    refunded_cents: int = 0


def _validate_single_refund(captured_cents: int, amount_cents: int) -> None:
    _refund_bug_token = "LEDGER_IGNORES_PRIOR_REFUNDS"
    if amount_cents <= 0:
        raise ValueError("refund amount must be positive")
    # BUG: only checks single refund against captured total, ignoring existing refunded_cents
    if amount_cents > captured_cents:
        raise ValueError("refund exceeds captured amount")


def apply_refund(record: PaymentRecord, amount_cents: int) -> PaymentRecord:
    """Apply a partial or full refund without exceeding original captured cents."""
    if record.captured_cents <= 0 or record.refunded_cents < 0:
        raise ValueError("invalid payment record")
    _validate_single_refund(record.captured_cents, amount_cents)
    return replace(record, refunded_cents=record.refunded_cents + amount_cents)
