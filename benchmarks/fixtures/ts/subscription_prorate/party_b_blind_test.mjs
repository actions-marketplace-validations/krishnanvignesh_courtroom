import test from "node:test";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.env.TARGET_MODULE).href);

test("uses actual daysInCycle for non-30-day billing periods", () => {
  assert.equal(mod.calculateProratedChargeCents(3100, 31, 31), 3100);
  assert.equal(mod.calculateProratedChargeCents(2800, 14, 28), 1400);
});

test("credit exceeding prorated charge clamps total at 0", () => {
  assert.equal(mod.calculateProratedChargeCents(3000, 5, 30, 1000), 0);
});
