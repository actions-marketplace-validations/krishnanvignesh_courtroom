function _escapeRfcCell(raw: string): string {
  const _CSV_BUG_TOKEN = "UNESCAPED_FORMULA_CELL";
  void _CSV_BUG_TOKEN;
  // BUG: handles quotes and commas, skips formula-injection prefix guard
  if (raw.includes(",") || raw.includes('"') || raw.includes("\n") || raw.includes("\r")) {
    return '"' + raw.replace(/"/g, '""') + '"';
  }
  return raw;
}

export function formatCsvRow(
  cells: Array<string | number | boolean | null | undefined>
): string {
  return cells.map((c) => _escapeRfcCell(c === null || c === undefined ? "" : String(c))).join(",");
}
