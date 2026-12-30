"""Cash-based sizing for purchases with a caller-confirmed full structure cost."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


PURCHASE_BUDGET_RATE = Decimal("0.02")


@dataclass(frozen=True, slots=True)
class PurchaseSize:
    cash_balance_usd: Decimal
    reserved_cash_usd: Decimal
    available_cash_usd: Decimal
    budget_usd: Decimal
    cost_per_structure_usd: Decimal
    quantity: int


class PurchaseCannotBeSized(ValueError):
    """The required confirmed cash or structure-cost input is unavailable."""


def size_new_purchase(
    *,
    cash_balance_usd: Decimal,
    reserved_cash_usd: Decimal,
    cost_per_structure_usd: Decimal,
) -> PurchaseSize:
    """Return the largest whole quantity within 2% of unreserved USD cash.

    ``cost_per_structure_usd`` must already include the full structure and all
    cash charges used by the broker-side estimator. This function does not
    estimate spread financing, commissions, or maximum loss.
    """

    values = {
        "cash_balance_usd": cash_balance_usd,
        "reserved_cash_usd": reserved_cash_usd,
        "cost_per_structure_usd": cost_per_structure_usd,
    }
    for name, value in values.items():
        if not isinstance(value, Decimal) or not value.is_finite():
            raise PurchaseCannotBeSized(f"{name} must be a confirmed finite Decimal.")
    if cash_balance_usd < 0:
        raise PurchaseCannotBeSized("USD cash balance cannot be negative.")
    if reserved_cash_usd < 0:
        raise PurchaseCannotBeSized("Reserved USD cash cannot be negative.")
    if reserved_cash_usd > cash_balance_usd:
        raise PurchaseCannotBeSized("Reserved USD cash exceeds the confirmed cash balance.")
    if cost_per_structure_usd <= 0:
        raise PurchaseCannotBeSized(
            "A positive full-structure cash cost is required; credit-spread funding basis is not inferred."
        )

    available_cash = cash_balance_usd - reserved_cash_usd
    if available_cash <= 0:
        raise PurchaseCannotBeSized("No unreserved USD cash is available for a new purchase.")
    budget = available_cash * PURCHASE_BUDGET_RATE
    quantity = int(budget // cost_per_structure_usd)
    if quantity < 1:
        raise PurchaseCannotBeSized(
            f"The 2% budget ({budget} USD) does not cover one structure ({cost_per_structure_usd} USD)."
        )

    return PurchaseSize(
        cash_balance_usd=cash_balance_usd,
        reserved_cash_usd=reserved_cash_usd,
        available_cash_usd=available_cash,
        budget_usd=budget,
        cost_per_structure_usd=cost_per_structure_usd,
        quantity=quantity,
    )
