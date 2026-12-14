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
    def test_cumulative_partial_refunds_cannot_exceed_capture(self) -> None:
        mod = _load_target()
        rec = mod.PaymentRecord("pay_9", captured_cents=1_000)
        first = mod.apply_refund(rec, 600)
        with self.assertRaises(ValueError):
            mod.apply_refund(first, 500)

    def test_exact_remainder_succeeds_without_mutating_original(self) -> None:
        mod = _load_target()
        rec = mod.PaymentRecord("pay_9", captured_cents=1_000)
        first = mod.apply_refund(rec, 600)
        second = mod.apply_refund(first, 400)
        self.assertEqual(rec.refunded_cents, 0)
        self.assertEqual(second.refunded_cents, 1_000)

    def test_non_positive_refund_rejected(self) -> None:
        mod = _load_target()
        rec = mod.PaymentRecord("pay_9", captured_cents=1_000)
        with self.assertRaises(ValueError):
            mod.apply_refund(rec, 0)


if __name__ == "__main__":
    unittest.main()
