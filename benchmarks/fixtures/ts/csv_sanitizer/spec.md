# Spec: RFC-4180 CSV Row Formatting & Formula Neutralization

- `formatCsvRow(cells)` converts null/undefined to `""` and primitives to strings, joined by `,`.
- Neutralize spreadsheet formula injection: prefix any cell starting with `=`, `+`, `-`, `@`, `\t`, or `\r` (after optional leading spaces/tabs) with a leading single quote `'`.
- Any cell containing `,`, `"`, `\n`, or `\r` MUST be wrapped in double quotes `"..."` with internal quotes escaped as `""`.
