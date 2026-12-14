import test from "node:test";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.env.TARGET_MODULE).href);

test("blank or omitted optional discount defaults to 0 without NaN", () => {
  const lines = [{ description: "Seat", unitCents: 1000, quantity: 1 }];
  const omitted = mod.computeInvoiceTotals(lines, { taxRatePct: 10 });
  assert.equal(omitted.discountCents, 0);
  assert.equal(omitted.totalCents, 1100);

  const blank = mod.computeInvoiceTotals(lines, { taxRatePct: 10, discountCents: "" });
  assert.equal(blank.discountCents, 0);
  assert.equal(blank.totalCents, 1100);
});

test("taxExempt items incur zero tax", () => {
  const res = mod.computeInvoiceTotals(
    [{ description: "Gift Card", unitCents: 2500, quantity: 1, taxExempt: true }],
    { taxRatePct: 10 }
  );
  assert.equal(res.taxCents, 0);
  assert.equal(res.totalCents, 2500);
});
