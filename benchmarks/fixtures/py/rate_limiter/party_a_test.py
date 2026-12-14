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
    def test_blocks_excess_burst_and_allows_far_later(self) -> None:
        mod = _load_target()
        lim = mod.SlidingWindowLimiter(max_requests=2, window_s=10.0)
        self.assertTrue(lim.allow("u1", 100.0))
        self.assertTrue(lim.allow("u1", 101.0))
        self.assertFalse(lim.allow("u1", 102.0))
        self.assertTrue(lim.allow("u1", 120.0))


if __name__ == "__main__":
    unittest.main()
