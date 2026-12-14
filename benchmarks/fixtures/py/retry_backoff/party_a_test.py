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
    def test_exponential_growth_without_jitter(self) -> None:
        mod = _load_target()
        self.assertEqual(mod.compute_retry_delay_ms(0, base_ms=100, max_ms=1000), 100)
        self.assertEqual(mod.compute_retry_delay_ms(2, base_ms=100, max_ms=1000), 400)
        self.assertEqual(mod.compute_retry_delay_ms(10, base_ms=100, max_ms=1000), 1000)


if __name__ == "__main__":
    unittest.main()
