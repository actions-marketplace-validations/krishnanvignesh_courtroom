# Spec: Partial Refund Ledger

- `PaymentRecord` tracks `captured_cents > 0` and cumulative `refunded_cents >= 0`.
- `apply_refund(record, amount_cents)` validates `amount_cents > 0` (else raises `ValueError`).
- Reject any refund that causes cumulative `refunded_cents + amount_cents > captured_cents` with `ValueError` ("exceeds captured amount").
- Multiple sequential partial refunds summing up to exact `captured_cents` must succeed and return a new `PaymentRecord` leaving the original immutable.
