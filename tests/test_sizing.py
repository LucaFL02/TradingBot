import unittest
from decimal import Decimal

from tradingbot.sizing import PurchaseCannotBeSized, size_new_purchase


class PurchaseSizingTests(unittest.TestCase):
    def test_uses_two_percent_of_cash_after_reservations(self) -> None:
        result = size_new_purchase(
            cash_balance_usd=Decimal("100000"),
            reserved_cash_usd=Decimal("20000"),
            cost_per_structure_usd=Decimal("400"),
        )

        self.assertEqual(result.available_cash_usd, Decimal("80000"))
        self.assertEqual(result.budget_usd, Decimal("1600.00"))
        self.assertEqual(result.quantity, 4)

    def test_does_not_round_up_over_budget(self) -> None:
        result = size_new_purchase(
            cash_balance_usd=Decimal("10000"),
            reserved_cash_usd=Decimal("0"),
            cost_per_structure_usd=Decimal("67"),
        )

        self.assertEqual(result.quantity, 2)
        self.assertLessEqual(result.quantity * result.cost_per_structure_usd, result.budget_usd)

    def test_rejects_structure_over_budget(self) -> None:
        with self.assertRaises(PurchaseCannotBeSized):
            size_new_purchase(
                cash_balance_usd=Decimal("10000"),
                reserved_cash_usd=Decimal("0"),
                cost_per_structure_usd=Decimal("201"),
            )

    def test_rejects_unconfirmed_nonpositive_structure_cost(self) -> None:
        with self.assertRaises(PurchaseCannotBeSized):
            size_new_purchase(
                cash_balance_usd=Decimal("100000"),
                reserved_cash_usd=Decimal("0"),
                cost_per_structure_usd=Decimal("0"),
            )

    def test_rejects_reservations_above_cash(self) -> None:
        with self.assertRaises(PurchaseCannotBeSized):
            size_new_purchase(
                cash_balance_usd=Decimal("100"),
                reserved_cash_usd=Decimal("101"),
                cost_per_structure_usd=Decimal("1"),
            )


if __name__ == "__main__":
    unittest.main()
