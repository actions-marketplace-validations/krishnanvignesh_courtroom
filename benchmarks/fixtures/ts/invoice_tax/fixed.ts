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

function _parseOptionalNonNegative(raw: number | string | null | undefined): number {
  if (raw === null || raw === undefined) {
    return 0;
  }
  if (typeof raw === "string" && raw.trim() === "") {
    return 0;
  }
  const num = Number(raw);
  if (!Number.isFinite(num) || num <= 0) {
    return 0;
  }
  return Math.round(num);
}

export function computeInvoiceTotals(
  lines: InvoiceLine[],
  options?: InvoiceOptions
): InvoiceSummary {
  let subtotal = 0;
  let taxable = 0;
  for (const line of lines) {
    const lineTotal = Math.round(line.unitCents * line.quantity);
    subtotal += lineTotal;
    if (!line.taxExempt) {
      taxable += lineTotal;
    }
  }
  const rawDiscount = _parseOptionalNonNegative(options?.discountCents);
  const discountCents = Math.min(subtotal, rawDiscount);
  const afterDiscount = subtotal - discountCents;
  const taxableAfterDiscount =
    subtotal > 0 && taxable > 0 ? Math.round(taxable * (afterDiscount / subtotal)) : 0;
  const rate = Math.max(0, Number(options?.taxRatePct ?? 0) || 0);
  const taxCents = Math.round(taxableAfterDiscount * (rate / 100));
  const totalCents = afterDiscount + taxCents;
  return { subtotalCents: subtotal, discountCents, taxCents, totalCents };
}
