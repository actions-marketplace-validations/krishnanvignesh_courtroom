import test from "node:test";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.env.TARGET_MODULE).href);

test("throws IdempotencyConflictError when key reused with different payload", () => {
  const store = new mod.IdempotencyStore();
  store.beginOrReplay("k_conflict", "payload_100");
  store.complete("k_conflict", '{"amount":100}');

  assert.throws(
    () => store.beginOrReplay("k_conflict", "payload_999"),
    (err) => err instanceof mod.IdempotencyConflictError
  );
});
