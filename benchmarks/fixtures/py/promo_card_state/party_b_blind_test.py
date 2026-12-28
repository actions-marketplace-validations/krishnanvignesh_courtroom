import os
import runpy
import unittest

Checkout = runpy.run_path(os.environ["TARGET_MODULE"])["Checkout"]


class PartyBBlindSpecTests(unittest.TestCase):
    def test_pricing_preserves_the_payment_selection(self):
        checkout = Checkout(1_005, "saved-b")
        self.assertEqual(checkout.selected_card, "saved-b")
        checkout.apply_promo("SAVE10")
        self.assertEqual(checkout.total_cents, 905)
        self.assertEqual(checkout.selected_card, "saved-b")
        checkout.remove_promo()
        self.assertEqual(checkout.total_cents, 1_005)
        self.assertEqual(checkout.selected_card, "saved-b")

    def test_rejected_code_does_not_change_checkout(self):
        checkout = Checkout(500, "saved-a")
        with self.assertRaises(ValueError):
            checkout.apply_promo("UNKNOWN")
        self.assertEqual((checkout.total_cents, checkout.selected_card), (500, "saved-a"))


if __name__ == "__main__":
    unittest.main()
