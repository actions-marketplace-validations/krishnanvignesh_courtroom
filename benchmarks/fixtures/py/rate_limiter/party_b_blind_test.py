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
    def test_prunes_exact_window_boundary(self) -> None:
        mod = _load_target()
        lim = mod.SlidingWindowLimiter(max_requests=2, window_s=10.0)
        self.assertTrue(lim.allow("u1", 100.0))
        self.assertTrue(lim.allow("u1", 105.0))
        # At t=110.0, t=100.0 is at exact boundary (now - window_s) and must expire
        self.assertTrue(lim.allow("u1", 110.0))

    def test_rejected_hit_does_not_extend_block(self) -> None:
        mod = _load_target()
        lim = mod.SlidingWindowLimiter(max_requests=1, window_s=10.0)
        self.assertTrue(lim.allow("u2", 0.0))
        self.assertFalse(lim.allow("u2", 5.0))
        self.assertTrue(lim.allow("u2", 10.0))


if __name__ == "__main__":
    unittest.main()
