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
    def test_single_partial_refund(self) -> None:
        mod = _load_target()
        rec = mod.PaymentRecord("pay_1", captured_cents=1_000)
        updated = mod.apply_refund(rec, 400)
        self.assertEqual(updated.refunded_cents, 400)

    def test_single_over_refund_rejected(self) -> None:
        mod = _load_target()
        rec = mod.PaymentRecord("pay_1", captured_cents=1_000)
        with self.assertRaises(ValueError):
            mod.apply_refund(rec, 1_500)


if __name__ == "__main__":
    unittest.main()
