"""Keyset cursor pagination utility."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ItemRow:
    id: str
    created_at: int


def _filter_after_cursor(rows: list[ItemRow], cursor: tuple[int, str]) -> list[ItemRow]:
    return [r for r in rows if (r.created_at, r.id) > cursor]


def paginate_items(
    rows: list[ItemRow],
    limit: int,
    cursor: tuple[int, str] | None = None,
) -> tuple[list[ItemRow], tuple[int, str] | None]:
    """Return a deterministic page of ItemRow objects and optional next cursor."""
    if limit <= 0:
        raise ValueError("limit must be positive")
    ordered = sorted(rows, key=lambda r: (r.created_at, r.id))
    if cursor is not None:
        ordered = _filter_after_cursor(ordered, cursor)
    page = ordered[:limit]
    has_more = len(ordered) > limit
    next_cursor = (page[-1].created_at, page[-1].id) if (page and has_more) else None
    return page, next_cursor
