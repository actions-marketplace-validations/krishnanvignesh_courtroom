# Spec: Invoice Totals with Optional Discount & Tax-Exempt Lines

- `computeInvoiceTotals(lines, options)` computes `subtotalCents`, `discountCents`, `taxCents`, and `totalCents` using integer rounding (`Math.round`).
- Omitting `options` or passing blank/undefined/null `discountCents` (`""`, `null`, `undefined`, `NaN`) must default cleanly to `0` discount (never producing `NaN`).
- Lines with `taxExempt: true` contribute to `subtotalCents` but must NOT be charged tax; any invoice-level discount reduces taxable proportion proportionally (or when all lines are exempt, `taxCents === 0`).
- `discountCents` is clamped between `0` and `subtotalCents` so `totalCents >= 0`.
