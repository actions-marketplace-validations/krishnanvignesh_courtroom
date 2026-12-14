import test from "node:test";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.env.TARGET_MODULE).href);

test("neutralizes Excel/Sheets formula-injection prefixes", () => {
  const row = mod.formatCsvRow(["=CMD('calc')", "+1+1", "-2+3", "@SUM(A1:A2)"]);
  const parts = row.split(",");
  assert.ok(parts[0].startsWith("'="));
  assert.ok(parts[1].startsWith("'+"));
  assert.ok(parts[2].startsWith("'-"));
  assert.ok(parts[3].startsWith("'@"));
});

test("escapes quotes after neutralizing formulas containing commas", () => {
  const row = mod.formatCsvRow(['=HYPERLINK("a","b")']);
  assert.equal(row, "\"'=HYPERLINK(\"\"a\"\",\"\"b\"\")\"");
});
