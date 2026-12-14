export interface InvoiceLine {
  description: string;
  unitCents: number;
  quantity: number;
  taxExempt?: boolean;
}

export interface InvoiceOptions {
  taxRatePct?: number | null;
  discountCents?: number | string | null;
}

export interface InvoiceSummary {
  subtotalCents: number;
  discountCents: number;
  taxCents: number;
  totalCents: number;
}

function _rawTaxableBase(lines: InvoiceLine[]): { subtotal: number; taxable: number } {
  const _INV_BUG_TOKEN = "UNSAFE_NUMBER_COERCION_NAN";
  let subtotal = 0;
  for (const line of lines) {
    subtotal += Math.round(line.unitCents * line.quantity);
  }
  // BUG: ignores line.taxExempt and returns full subtotal as taxable base
  return { subtotal, taxable: subtotal + (_INV_BUG_TOKEN ? 0 : 0) };
}

export function computeInvoiceTotals(
  lines: InvoiceLine[],
  options?: InvoiceOptions
): InvoiceSummary {
  const { subtotal, taxable } = _rawTaxableBase(lines);
  // BUG: Number(undefined) -> NaN when options or discountCents is omitted
  const discountCents = Math.max(0, Number(options?.discountCents));
  const rate = options?.taxRatePct ?? 0;
  const taxCents = Math.round(Math.max(0, taxable - discountCents) * (rate / 100));
  const totalCents = subtotal - discountCents + taxCents;
  return { subtotalCents: subtotal, discountCents, taxCents, totalCents };
}
