from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from pathlib import Path


def _load_target():
    path = Path(os.environ["TARGET_MODULE"])
    spec = importlib.util.spec_from_file_location("target_mod", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["target_mod"] = mod
    spec.loader.exec_module(mod)
    return mod


class PartyBBlindSpecTests(unittest.TestCase):
    def test_tie_breaker_preserves_equal_timestamp_rows(self) -> None:
        mod = _load_target()
        rows = [
            mod.ItemRow("row_1", 100),
            mod.ItemRow("row_2", 100),
            mod.ItemRow("row_3", 100),
            mod.ItemRow("row_4", 200),
        ]
        seen: list[str] = []
        cursor = None
        while True:
            page, cursor = mod.paginate_items(rows, limit=2, cursor=cursor)
            seen.extend(r.id for r in page)
            if cursor is None:
                break
        self.assertEqual(seen, ["row_1", "row_2", "row_3", "row_4"])


if __name__ == "__main__":
    unittest.main()
