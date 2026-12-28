import os
import runpy
import unittest

Checkout = runpy.run_path(os.environ["TARGET_MODULE"])["Checkout"]


class PartyASelfTests(unittest.TestCase):
    def test_discount_rounds_down_and_does_not_stack(self):
        checkout = Checkout(1_005, "saved-b")
        checkout.apply_promo("SAVE10")
        self.assertEqual(checkout.total_cents, 905)
        checkout.apply_promo("SAVE10")
        self.assertEqual(checkout.total_cents, 905)
        checkout.remove_promo()
        self.assertEqual(checkout.total_cents, 1_005)


if __name__ == "__main__":
    unittest.main()
