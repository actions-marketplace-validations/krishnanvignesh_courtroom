import test from "node:test";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.env.TARGET_MODULE).href);

test("strict expiry rejects token at exact boundary nowSec === expSec", () => {
  assert.equal(mod.isTokenActive({ sub: "u1", expSec: 1000 }, 1000, 0), false);
});

test("negative or NaN clockSkewSec clamps safely to 0", () => {
  assert.equal(mod.isTokenActive({ sub: "u1", expSec: 1000 }, 995, -60), true);
  assert.equal(mod.isTokenActive({ sub: "u1", expSec: 1000 }, 995, Number.NaN), true);
});
