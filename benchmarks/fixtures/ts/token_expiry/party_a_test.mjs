import test from "node:test";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.env.TARGET_MODULE).href);

test("accepts active token and rejects clearly expired token", () => {
  const claims = { sub: "user_1", expSec: 1000 };
  assert.equal(mod.isTokenActive(claims, 900), true);
  assert.equal(mod.isTokenActive(claims, 1050), false);
});
