import unittest
from decimal import Decimal

from tradingbot.domain import (
    AssetKind,
    ExitAction,
    ExitPosition,
    MarketObservation,
    Strategy,
    StrategyStatus,
)
from tradingbot.strategies import evaluate_entries, evaluate_exit


def result_for(observation: MarketObservation, strategy: Strategy):
    return next(item for item in evaluate_entries(observation) if item.strategy is strategy)


class EntryStrategyTests(unittest.TestCase):
    def test_index_income_includes_lower_rsi_boundary_and_excludes_upper(self) -> None:
        at_lower = result_for(
            MarketObservation("SPY", AssetKind.ETF, rsi_14=Decimal("60")),
            Strategy.INDEX_INCOME,
        )
        at_upper = result_for(
            MarketObservation("SPY", AssetKind.ETF, rsi_14=Decimal("75")),
            Strategy.INDEX_INCOME,
        )

        self.assertEqual(at_lower.status, StrategyStatus.SIGNAL)
        self.assertEqual(at_upper.status, StrategyStatus.NOT_MET)
        self.assertEqual(len(at_lower.signal.legs), 2)

    def test_afterburner_requires_both_minimum_moves(self) -> None:
        observation = MarketObservation(
            "QQQ",
            AssetKind.ETF,
            previous_session_change_percent=Decimal("0.75"),
            today_change_percent=Decimal("1"),
        )
        result = result_for(observation, Strategy.AFTERBURNER)

        self.assertEqual(result.status, StrategyStatus.SIGNAL)

    def test_oversold_bounce_daily_change_is_strictly_above_quarter_percent(self) -> None:
        boundary = result_for(
            MarketObservation(
                "ABC",
                AssetKind.STOCK,
                today_change_percent=Decimal("0.25"),
                rsi_14=Decimal("30"),
            ),
            Strategy.OVERSOLD_BOUNCE,
        )
        above = result_for(
            MarketObservation(
                "ABC",
                AssetKind.STOCK,
                today_change_percent=Decimal("0.2501"),
                rsi_14=Decimal("30"),
            ),
            Strategy.OVERSOLD_BOUNCE,
        )

        self.assertEqual(boundary.status, StrategyStatus.NOT_MET)
        self.assertEqual(above.status, StrategyStatus.SIGNAL)

    def test_200_reclaim_requires_confirmed_earnings_calendar(self) -> None:
        base = dict(
            symbol="ABC",
            asset_kind=AssetKind.STOCK,
            today_change_percent=Decimal("3"),
            previous_close_below_sma_200=True,
            sma_200_rising=True,
        )
        unknown = result_for(MarketObservation(**base), Strategy.RECLAIM_200)
        eligible = result_for(
            MarketObservation(**base, earnings_within_two_days=False),
            Strategy.RECLAIM_200,
        )

        self.assertEqual(unknown.status, StrategyStatus.INCOMPLETE_DATA)
        self.assertEqual(eligible.status, StrategyStatus.SIGNAL)
        self.assertEqual(eligible.signal.legs[0].tenor.months, Decimal("2"))

    def test_dip_collector_stays_disabled(self) -> None:
        results = evaluate_entries(MarketObservation("ABC", AssetKind.STOCK))

        self.assertEqual(results[0].strategy, Strategy.INDEX_INCOME)
        dip = next(item for item in results if item.strategy is Strategy.DIP_COLLECTOR)
        self.assertEqual(dip.status, StrategyStatus.DISABLED)


class ExitStrategyTests(unittest.TestCase):
    def test_oversold_bounce_conditions_are_independent(self) -> None:
        result = evaluate_exit(
            ExitPosition(
                strategy=Strategy.OVERSOLD_BOUNCE,
                symbol="ABC",
                rsi_14=Decimal("46"),
                long_leg_unrealized_pnl_percent=None,
                earnings_within_two_days=None,
                expiration_due=None,
            )
        )

        self.assertEqual(result.action, ExitAction.CLOSE)
        self.assertIn("RSI", result.reasons[0])

    def test_index_income_uses_ibkr_long_leg_pnl_threshold(self) -> None:
        result = evaluate_exit(
            ExitPosition(
                strategy=Strategy.INDEX_INCOME,
                symbol="SPY",
                long_leg_unrealized_pnl_percent=Decimal("70"),
            )
        )

        self.assertEqual(result.action, ExitAction.CLOSE)

    def test_missing_exit_data_never_becomes_a_hold_decision(self) -> None:
        result = evaluate_exit(ExitPosition(Strategy.RECLAIM_200, "ABC"))

        self.assertEqual(result.action, ExitAction.INCOMPLETE_DATA)


if __name__ == "__main__":
    unittest.main()
