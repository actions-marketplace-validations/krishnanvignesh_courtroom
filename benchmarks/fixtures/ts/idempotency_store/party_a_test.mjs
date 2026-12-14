import test from "node:test";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.env.TARGET_MODULE).href);

test("replays cached response for identical payload", () => {
  const store = new mod.IdempotencyStore();
  const first = store.beginOrReplay("k1", "hash_a");
  assert.equal(first.status, "started");
  store.complete("k1", '{"chargeId":"ch_1"}');

  const second = store.beginOrReplay("k1", "hash_a");
  assert.equal(second.status, "replayed");
  assert.equal(second.cachedResponse, '{"chargeId":"ch_1"}');
});
