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
    def test_discount_clamps_total_at_zero(self) -> None:
        mod = _load_target()
        promos = [
            mod.PromoCode("HALF", percent_off=50),
            mod.PromoCode("CREDIT2000", fixed_cents=2_000),
        ]
        total = mod.calculate_checkout_total(1_000, promos, allow_stack=True)
        self.assertEqual(total, 0)

    def test_stacking_disallowed_by_default(self) -> None:
        mod = _load_target()
        promos = [mod.PromoCode("A", percent_off=10), mod.PromoCode("B", fixed_cents=100)]
        with self.assertRaises(ValueError):
            mod.calculate_checkout_total(1_000, promos)

    def test_rejects_invalid_percent_or_negative_subtotal(self) -> None:
        mod = _load_target()
        with self.assertRaises(ValueError):
            mod.calculate_checkout_total(-1, [])
        with self.assertRaises(ValueError):
            mod.calculate_checkout_total(1_000, [mod.PromoCode("BAD", percent_off=120)])


if __name__ == "__main__":
    unittest.main()
