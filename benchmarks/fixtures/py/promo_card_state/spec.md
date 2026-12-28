# Checkout with a promotional discount

- A checkout starts at its subtotal in integer cents. Subtotals below zero raise `ValueError`.
- The selected saved card is an opaque ID or `None`. The payment selection is independent of pricing and stays the same throughout checkout.
- Applying `SAVE10` deducts 10% of the original subtotal, rounding the discount down to whole cents. Reapplying it has no additional effect.
- An unknown code raises `ValueError` and leaves the checkout unchanged.
- Removing a promo restores the original price. With no active promo, removal has no effect.
