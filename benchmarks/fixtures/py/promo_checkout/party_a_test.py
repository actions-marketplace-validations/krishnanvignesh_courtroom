from __future__ import annotations

import importlib.util
import os
import unittest
from pathlib import Path


def _load_target():
    path = Path(os.environ["TARGET_MODULE"])
    spec = importlib.util.spec_from_file_location("target_mod", path)
    mod = importlib.util.module_from_spec(spec)
    import sys

    sys.modules["target_mod"] = mod
    spec.loader.exec_module(mod)
    return mod


class PartyASelfTests(unittest.TestCase):
    def test_single_percent_promo(self) -> None:
        mod = _load_target()
        total = mod.calculate_checkout_total(10_000, [mod.PromoCode("SAVE20", percent_off=20)])
        self.assertEqual(total, 8_000)

    def test_small_fixed_promo(self) -> None:
        mod = _load_target()
        total = mod.calculate_checkout_total(5_000, [mod.PromoCode("TENOFF", fixed_cents=1_000)])
        self.assertEqual(total, 4_000)


if __name__ == "__main__":
    unittest.main()
