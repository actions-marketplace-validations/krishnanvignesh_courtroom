# Spec: Promo Checkout Discount Calculation

- Given `subtotal_cents >= 0`, apply optional `percent_off` (0–100) then optional `fixed_cents` (>= 0) promo discount.
- Reject invalid negative `subtotal_cents`, negative `fixed_cents`, or out-of-range `percent_off` (< 0 or > 100) with `ValueError`.
- Stacking both percent and fixed discounts must clamp the payable total at `0` cents minimum (never return a negative charge).
- Only one promo code may be applied per order unless `allow_stack=True`.
