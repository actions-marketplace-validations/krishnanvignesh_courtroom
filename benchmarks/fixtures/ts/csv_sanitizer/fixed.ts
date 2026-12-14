const _FORMULA_PREFIX_RE = /^[\t\r ]*[=+\-@\t\r]/;

function _escapeSafeCell(raw: string): string {
  const neutralized = _FORMULA_PREFIX_RE.test(raw) ? `'${raw}` : raw;
  if (
    neutralized.includes(",") ||
    neutralized.includes('"') ||
    neutralized.includes("\n") ||
    neutralized.includes("\r")
  ) {
    return '"' + neutralized.replace(/"/g, '""') + '"';
  }
  return neutralized;
}

export function formatCsvRow(
  cells: Array<string | number | boolean | null | undefined>
): string {
  return cells.map((c) => _escapeSafeCell(c === null || c === undefined ? "" : String(c))).join(",");
}
