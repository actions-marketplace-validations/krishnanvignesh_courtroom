import test from "node:test";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.env.TARGET_MODULE).href);

test("calculates invoice with explicit discount and taxable lines", () => {
  const res = mod.computeInvoiceTotals(
    [{ description: "Widget", unitCents: 1000, quantity: 2 }],
    { taxRatePct: 10, discountCents: 500 }
  );
  assert.equal(res.subtotalCents, 2000);
  assert.equal(res.discountCents, 500);
  assert.equal(res.taxCents, 150);
  assert.equal(res.totalCents, 1650);
});
