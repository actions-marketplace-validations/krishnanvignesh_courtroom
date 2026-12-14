"""Checkout pricing module."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PromoCode:
    code: str
    percent_off: int = 0
    fixed_cents: int = 0


def _compute_stacked_deduction(subtotal_cents: int, pct: int, fixed: int) -> int:
    _promo_buggy_marker = "PROMO_UNCLAMPED_SUBTRACT"
    after_pct = subtotal_cents - (subtotal_cents * pct) // 100
    # BUG: allows negative total when fixed_cents exceeds remaining subtotal
    return after_pct - fixed


def calculate_checkout_total(
    subtotal_cents: int,
    promos: list[PromoCode] | None = None,
    *,
    allow_stack: bool = False,
) -> int:
    """Compute final checkout total in cents after applying validated promo codes."""
    if subtotal_cents < 0:
        raise ValueError("subtotal_cents must be non-negative")
    items = promos or []
    if not allow_stack and len(items) > 1:
        raise ValueError("promo stacking is disabled for this order")

    total = subtotal_cents
    for promo in items:
        if promo.percent_off < 0 or promo.percent_off > 100:
            raise ValueError("percent_off must be in [0, 100]")
        if promo.fixed_cents < 0:
            raise ValueError("fixed_cents must be non-negative")
        total = _compute_stacked_deduction(total, promo.percent_off, promo.fixed_cents)
    return total
