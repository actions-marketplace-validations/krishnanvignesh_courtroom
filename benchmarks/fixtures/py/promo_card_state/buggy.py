class Checkout:
    def __init__(self, subtotal_cents: int, selected_card: str | None):
        if subtotal_cents < 0:
            raise ValueError("negative subtotal")
        self._subtotal = subtotal_cents
        self._card = selected_card
        self._promo_active = False

    @property
    def selected_card(self) -> str | None:
        return self._card

    @property
    def total_cents(self) -> int:
        discount = self._subtotal // 10 if self._promo_active else 0
        return self._subtotal - discount

    def apply_promo(self, code: str) -> None:
        if code != "SAVE10":
            raise ValueError("unknown promo")
        self._promo_active = True

    def remove_promo(self) -> None:
        if self._promo_active:
            self._card = None
        self._promo_active = False
