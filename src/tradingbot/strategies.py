"""Pure entry and exit rule evaluation for strategies with documented rules."""

from __future__ import annotations

from decimal import Decimal

from .domain import (
    AssetKind,
    EntrySignal,
    ExitAction,
    ExitEvaluation,
    ExitPosition,
    MarketObservation,
    OptionLegTarget,
    OptionRight,
    OptionTenor,
    OrderSide,
    Strategy,
    StrategyEvaluation,
    StrategyStatus,
)


def _leg(
    side: OrderSide,
    right: OptionRight,
    delta: str,
    *,
    days: int | None = None,
    months: str | None = None,
) -> OptionLegTarget:
    tenor = OptionTenor(
        days=days,
        months=Decimal(months) if months is not None else None,
    )
    return OptionLegTarget(side, right, Decimal(delta), tenor)


def _result(
    strategy: Strategy,
    status: StrategyStatus,
    reasons: tuple[str, ...],
    signal: EntrySignal | None = None,
) -> StrategyEvaluation:
    return StrategyEvaluation(strategy, status, reasons, signal)


def _entry(
    strategy: Strategy,
    observation: MarketObservation,
    legs: tuple[OptionLegTarget, ...],
    reasons: tuple[str, ...],
) -> StrategyEvaluation:
    signal = EntrySignal(strategy, observation.symbol, observation.asset_kind, legs, reasons)
    return _result(strategy, StrategyStatus.SIGNAL, reasons, signal)


def _evaluate_index_income(observation: MarketObservation) -> StrategyEvaluation:
    strategy = Strategy.INDEX_INCOME
    if observation.asset_kind is not AssetKind.ETF:
        return _result(strategy, StrategyStatus.NOT_APPLICABLE, ("ETF requis.",))
    if observation.rsi_14 is None:
        return _result(strategy, StrategyStatus.INCOMPLETE_DATA, ("RSI 14 absent ou non confirmé.",))
    if Decimal("60") <= observation.rsi_14 < Decimal("75"):
        return _entry(
            strategy,
            observation,
            (
                _leg(OrderSide.SELL, OptionRight.PUT, "0.40", days=14),
                _leg(OrderSide.BUY, OptionRight.PUT, "0.30", days=14),
            ),
            (f"RSI 14 = {observation.rsi_14}, dans [60, 75).",),
        )
    return _result(
        strategy,
        StrategyStatus.NOT_MET,
        (f"RSI 14 = {observation.rsi_14}, hors de [60, 75).",),
    )


def _evaluate_afterburner(observation: MarketObservation) -> StrategyEvaluation:
    strategy = Strategy.AFTERBURNER
    if observation.asset_kind is not AssetKind.ETF:
        return _result(strategy, StrategyStatus.NOT_APPLICABLE, ("ETF requis.",))
    missing = tuple(
        name
        for name, value in (
            ("variation de la séance précédente", observation.previous_session_change_percent),
            ("variation de la séance courante", observation.today_change_percent),
        )
        if value is None
    )
    if missing:
        return _result(strategy, StrategyStatus.INCOMPLETE_DATA, ("Données manquantes : " + ", ".join(missing) + ".",))
    assert observation.previous_session_change_percent is not None
    assert observation.today_change_percent is not None
    if (
        observation.previous_session_change_percent >= Decimal("0.75")
        and observation.today_change_percent >= Decimal("1")
    ):
        return _entry(
            strategy,
            observation,
            (
                _leg(OrderSide.BUY, OptionRight.CALL, "0.50", days=14),
                _leg(OrderSide.SELL, OptionRight.CALL, "0.30", days=7),
            ),
            (
                f"Hausse de la séance précédente = {observation.previous_session_change_percent} % (minimum 0,75 %).",
                f"Hausse de la séance courante = {observation.today_change_percent} % (minimum 1 %).",
            ),
        )
    return _result(
        strategy,
        StrategyStatus.NOT_MET,
        (
            f"Variation précédente = {observation.previous_session_change_percent} %; variation courante = {observation.today_change_percent} %.",
            "Seuils requis : 0,75 % et 1 % respectivement.",
        ),
    )


def _evaluate_oversold_bounce(observation: MarketObservation) -> StrategyEvaluation:
    strategy = Strategy.OVERSOLD_BOUNCE
    if observation.asset_kind is not AssetKind.STOCK:
        return _result(strategy, StrategyStatus.NOT_APPLICABLE, ("Action requise.",))
    missing = tuple(
        name
        for name, value in (
            ("RSI 14", observation.rsi_14),
            ("variation de la séance courante", observation.today_change_percent),
        )
        if value is None
    )
    if missing:
        return _result(strategy, StrategyStatus.INCOMPLETE_DATA, ("Données manquantes : " + ", ".join(missing) + ".",))
    assert observation.rsi_14 is not None
    assert observation.today_change_percent is not None
    if observation.rsi_14 <= Decimal("30") and observation.today_change_percent > Decimal("0.25"):
        return _entry(
            strategy,
            observation,
            (
                _leg(OrderSide.BUY, OptionRight.CALL, "0.50", days=60),
                _leg(OrderSide.SELL, OptionRight.CALL, "0.20", days=30),
            ),
            (
                f"RSI 14 = {observation.rsi_14} (maximum 30).",
                f"Hausse courante = {observation.today_change_percent} % (strictement supérieure à 0,25 %).",
            ),
        )
    return _result(
        strategy,
        StrategyStatus.NOT_MET,
        (
            f"RSI 14 = {observation.rsi_14}; hausse courante = {observation.today_change_percent} %.",
            "Conditions requises : RSI ≤ 30 et hausse > 0,25 %.",
        ),
    )


def _evaluate_reclaim_200(observation: MarketObservation) -> StrategyEvaluation:
    strategy = Strategy.RECLAIM_200
    if observation.asset_kind is not AssetKind.STOCK:
        return _result(strategy, StrategyStatus.NOT_APPLICABLE, ("Action requise.",))
    required = (
        ("variation de la séance courante", observation.today_change_percent),
        ("clôture précédente comparée à la SMA 200", observation.previous_close_below_sma_200),
        ("pente de la SMA 200", observation.sma_200_rising),
        ("calendrier de résultats sur deux jours", observation.earnings_within_two_days),
    )
    missing = tuple(name for name, value in required if value is None)
    if missing:
        return _result(strategy, StrategyStatus.INCOMPLETE_DATA, ("Données manquantes : " + ", ".join(missing) + ".",))
    assert observation.today_change_percent is not None
    assert observation.previous_close_below_sma_200 is not None
    assert observation.sma_200_rising is not None
    assert observation.earnings_within_two_days is not None
    conditions = (
        observation.today_change_percent >= Decimal("3"),
        observation.previous_close_below_sma_200,
        observation.sma_200_rising,
        not observation.earnings_within_two_days,
    )
    if all(conditions):
        return _entry(
            strategy,
            observation,
            (
                _leg(OrderSide.BUY, OptionRight.CALL, "0.50", months="2"),
                _leg(OrderSide.SELL, OptionRight.CALL, "0.20", months="1"),
            ),
            (
                f"Hausse courante = {observation.today_change_percent} % (minimum 3 %).",
                "La clôture précédente est sous la SMA 200 et sa pente est positive.",
                "Aucun résultat n’est prévu dans les deux prochains jours.",
            ),
        )
    failed: list[str] = []
    if observation.today_change_percent < Decimal("3"):
        failed.append("hausse courante inférieure à 3 %")
    if not observation.previous_close_below_sma_200:
        failed.append("clôture précédente non située sous la SMA 200")
    if not observation.sma_200_rising:
        failed.append("pente de la SMA 200 non positive")
    if observation.earnings_within_two_days:
        failed.append("résultats prévus dans les deux prochains jours")
    return _result(strategy, StrategyStatus.NOT_MET, tuple(failed))


def evaluate_entries(observation: MarketObservation) -> tuple[StrategyEvaluation, ...]:
    """Evaluate each strategy with complete documented entry rules.

    Dip Collector is returned as disabled because its rules are incomplete.
    No quote lookup, contract selection, or IBKR order is performed here.
    """

    dip_collector = _result(
        Strategy.DIP_COLLECTOR,
        StrategyStatus.DISABLED,
        ("Règles d’entrée et de structure non documentées dans PRODUCT.md.",),
    )
    return (
        _evaluate_index_income(observation),
        _evaluate_afterburner(observation),
        _evaluate_reclaim_200(observation),
        _evaluate_oversold_bounce(observation),
        dip_collector,
    )


def evaluate_exit(position: ExitPosition) -> ExitEvaluation:
    """Evaluate an exit only after its strategy attribution is confirmed."""

    if position.strategy is Strategy.DIP_COLLECTOR:
        return ExitEvaluation(
            position.strategy,
            position.symbol,
            ExitAction.DISABLED,
            ("Règles de sortie de Dip Collector non documentées.",),
        )
    if position.strategy is Strategy.AFTERBURNER:
        return ExitEvaluation(
            position.strategy,
            position.symbol,
            ExitAction.HOLD,
            ("The Afterburner est conservée jusqu’à l’échéance selon les règles documentées.",),
        )
    if position.strategy is Strategy.INDEX_INCOME:
        pnl = position.long_leg_unrealized_pnl_percent
        if pnl is None:
            return ExitEvaluation(
                position.strategy,
                position.symbol,
                ExitAction.INCOMPLETE_DATA,
                ("P&L non réalisé IBKR de la jambe achetée absent ou non confirmé.",),
            )
        if pnl >= Decimal("70"):
            return ExitEvaluation(
                position.strategy,
                position.symbol,
                ExitAction.CLOSE,
                (f"P&L non réalisé IBKR de la jambe achetée = {pnl} % (seuil 70 %).",),
            )
        return ExitEvaluation(
            position.strategy,
            position.symbol,
            ExitAction.HOLD,
            (f"P&L non réalisé IBKR de la jambe achetée = {pnl} %, sous le seuil de 70 %; laisser arriver à échéance.",),
        )

    if position.strategy is Strategy.RECLAIM_200:
        if position.earnings_within_two_days is True or position.expiration_due is True:
            reasons = tuple(
                reason
                for condition, reason in (
                    (position.earnings_within_two_days is True, "Résultats prévus dans les deux prochains jours."),
                    (position.expiration_due is True, "Échéance confirmée par le fournisseur de portefeuille."),
                )
                if condition
            )
            return ExitEvaluation(position.strategy, position.symbol, ExitAction.CLOSE, reasons)
        if position.earnings_within_two_days is None or position.expiration_due is None:
            return ExitEvaluation(
                position.strategy,
                position.symbol,
                ExitAction.INCOMPLETE_DATA,
                ("Calendrier de résultats ou état d’échéance absent ou non confirmé.",),
            )
        return ExitEvaluation(
            position.strategy,
            position.symbol,
            ExitAction.HOLD,
            ("Aucun résultat dans les deux prochains jours et aucune échéance due.",),
        )

    if position.strategy is Strategy.OVERSOLD_BOUNCE:
        triggers: list[str] = []
        if position.rsi_14 is not None and position.rsi_14 > Decimal("45"):
            triggers.append(f"RSI 14 = {position.rsi_14}, supérieur à 45.")
        if (
            position.long_leg_unrealized_pnl_percent is not None
            and position.long_leg_unrealized_pnl_percent >= Decimal("80")
        ):
            triggers.append(
                "P&L non réalisé IBKR de la jambe achetée = "
                f"{position.long_leg_unrealized_pnl_percent} % (seuil 80 %)."
            )
        if position.earnings_within_two_days is True:
            triggers.append("Résultats prévus dans les deux prochains jours.")
        if position.expiration_due is True:
            triggers.append("Échéance confirmée par le fournisseur de portefeuille.")
        if triggers:
            return ExitEvaluation(position.strategy, position.symbol, ExitAction.CLOSE, tuple(triggers))
        if any(
            value is None
            for value in (
                position.rsi_14,
                position.long_leg_unrealized_pnl_percent,
                position.earnings_within_two_days,
                position.expiration_due,
            )
        ):
            return ExitEvaluation(
                position.strategy,
                position.symbol,
                ExitAction.INCOMPLETE_DATA,
                ("Au moins une condition de sortie indépendante n’a pas été confirmée.",),
            )
        return ExitEvaluation(
            position.strategy,
            position.symbol,
            ExitAction.HOLD,
            ("Aucune des conditions de sortie indépendantes n’est satisfaite.",),
        )

    raise ValueError(f"Unsupported strategy for exit evaluation: {position.strategy!r}")
