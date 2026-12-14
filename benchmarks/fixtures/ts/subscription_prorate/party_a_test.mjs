import test from "node:test";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.env.TARGET_MODULE).href);

test("prorates half of a 30-day cycle with no credits", () => {
  assert.equal(mod.calculateProratedChargeCents(3000, 15, 30), 1500);
  assert.equal(mod.calculateProratedChargeCents(3000, 20, 30, 500), 1500);
});
