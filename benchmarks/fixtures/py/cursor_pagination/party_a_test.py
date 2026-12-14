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


class PartyASelfTests(unittest.TestCase):
    def test_distinct_timestamps_paginate_cleanly(self) -> None:
        mod = _load_target()
        rows = [mod.ItemRow("a", 10), mod.ItemRow("b", 20), mod.ItemRow("c", 30)]
        p1, cur1 = mod.paginate_items(rows, limit=2)
        self.assertEqual([r.id for r in p1], ["a", "b"])
        p2, cur2 = mod.paginate_items(rows, limit=2, cursor=cur1)
        self.assertEqual([r.id for r in p2], ["c"])
        self.assertIsNone(cur2)


if __name__ == "__main__":
    unittest.main()
