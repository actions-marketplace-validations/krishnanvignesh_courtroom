# Spec: Keyset Cursor Pagination

- `ItemRow(id, created_at)` sorted ascending by `(created_at, id)`.
- `paginate_items(rows, limit, cursor=None)` returns `(page_rows, next_cursor)` where `next_cursor` is `(last.created_at, last.id)` if more rows remain, else `None`.
- When consecutive rows share the exact same `created_at`, pagination must use the `(created_at, id)` tie-breaker so zero rows are skipped or duplicated across pages.
- Reject `limit <= 0` with `ValueError`.
