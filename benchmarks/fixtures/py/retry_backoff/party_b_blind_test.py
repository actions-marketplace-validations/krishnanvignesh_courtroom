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
    def test_final_delay_with_jitter_never_exceeds_max_ms(self) -> None:
        mod = _load_target()
        delay = mod.compute_retry_delay_ms(10, base_ms=100, max_ms=1000, jitter_ms=250)
        self.assertLessEqual(delay, 1000)

    def test_rejects_negative_attempt_and_jitter(self) -> None:
        mod = _load_target()
        with self.assertRaises(ValueError):
            mod.compute_retry_delay_ms(-1)
        with self.assertRaises(ValueError):
            mod.compute_retry_delay_ms(1, jitter_ms=-5)


if __name__ == "__main__":
    unittest.main()
