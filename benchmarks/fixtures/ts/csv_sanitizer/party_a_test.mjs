import test from "node:test";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.env.TARGET_MODULE).href);

test("escapes commas, embedded quotes, and nullish values", () => {
  const row = mod.formatCsvRow(["Acme, Inc.", 'say "hi"', 42, null]);
  assert.equal(row, '"Acme, Inc.","say ""hi""",42,');
});
