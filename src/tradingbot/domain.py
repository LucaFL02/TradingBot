"""Typed, IBKR-independent objects used by the strategy layer."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class AssetKind(StrEnum):
    STOCK = "stock"
    ETF = "etf"


class Strategy(StrEnum):
    INDEX_INCOME = "index_income"
    AFTERBURNER = "afterburner"
    OVERSOLD_BOUNCE = "oversold_bounce"
    RECLAIM_200 = "reclaim_200"
    DIP_COLLECTOR = "dip_collector"


class OptionRight(StrEnum):
    CALL = "call"
    PUT = "put"


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class StrategyStatus(StrEnum):
    SIGNAL = "signal"
    NOT_MET = "not_met"
    NOT_APPLICABLE = "not_applicable"
    INCOMPLETE_DATA = "incomplete_data"
    DISABLED = "disabled"


class ExitAction(StrEnum):
    CLOSE = "close"
    HOLD = "hold"
    INCOMPLETE_DATA = "incomplete_data"
    DISABLED = "disabled"


@dataclass(frozen=True, slots=True)
class OptionTenor:
    """An exact day target or a calendar-month target, as stated by Product."""

    days: int | None = None
    months: Decimal | None = None

    def __post_init__(self) -> None:
        if (self.days is None) == (self.months is None):
            raise ValueError("Specify exactly one of days or months for an option tenor.")
        if self.days is not None and (type(self.days) is not int or self.days <= 0):
            raise ValueError("Option tenor in days must be a positive integer.")
        if self.months is not None and (
            not isinstance(self.months, Decimal)
            or not self.months.is_finite()
            or self.months <= 0
        ):
            raise ValueError("Option tenor in months must be a positive finite Decimal.")


@dataclass(frozen=True, slots=True)
class OptionLegTarget:
    side: OrderSide
    right: OptionRight
    target_delta: Decimal
    tenor: OptionTenor

    def __post_init__(self) -> None:
        if (
            not isinstance(self.target_delta, Decimal)
            or not self.target_delta.is_finite()
            or not Decimal("0") < self.target_delta <= Decimal("1")
        ):
            raise ValueError("Target delta must be a finite value in (0, 1].")


@dataclass(frozen=True, slots=True)
class MarketObservation:
    """Normalized underlying data; percentages use percentage points (1 means 1%).

    ``None`` means IBKR or an upstream normalizer did not confirm the value. It
    never means zero, no earnings, or an empty portfolio.
    """

    symbol: str
    asset_kind: AssetKind
    today_change_percent: Decimal | None = None
    previous_session_change_percent: Decimal | None = None
    rsi_14: Decimal | None = None
    previous_close_below_sma_200: bool | None = None
    sma_200_rising: bool | None = None
    earnings_within_two_days: bool | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.asset_kind, AssetKind):
            raise ValueError("asset_kind must be an AssetKind value.")
        if not self.symbol or self.symbol.strip() != self.symbol:
            raise ValueError("Symbol must be non-empty and have no surrounding whitespace.")
        for field_name in ("today_change_percent", "previous_session_change_percent", "rsi_14"):
            value = getattr(self, field_name)
            if value is not None and (
                not isinstance(value, Decimal) or not value.is_finite()
            ):
                raise ValueError(f"{field_name} must be a finite Decimal when present.")
        if self.rsi_14 is not None and not Decimal("0") <= self.rsi_14 <= Decimal("100"):
            raise ValueError("RSI must be between 0 and 100.")
        for field_name in (
            "previous_close_below_sma_200",
            "sma_200_rising",
            "earnings_within_two_days",
        ):
            if getattr(self, field_name) is not None and type(getattr(self, field_name)) is not bool:
                raise ValueError(f"{field_name} must be bool or None.")


@dataclass(frozen=True, slots=True)
class EntrySignal:
    strategy: Strategy
    symbol: str
    asset_kind: AssetKind
    legs: tuple[OptionLegTarget, ...]
    reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.legs:
            raise ValueError("An entry signal must contain at least one option leg.")
        if not self.reasons:
            raise ValueError("An entry signal must explain why it was produced.")


@dataclass(frozen=True, slots=True)
class StrategyEvaluation:
    strategy: Strategy
    status: StrategyStatus
    reasons: tuple[str, ...]
    signal: EntrySignal | None = None

    def __post_init__(self) -> None:
        if (self.status is StrategyStatus.SIGNAL) != (self.signal is not None):
            raise ValueError("Only a signal evaluation may contain an entry signal.")


@dataclass(frozen=True, slots=True)
class ExitPosition:
    """Exit inputs for a position already attributed to one strategy.

    Attribution must come from trusted current IBKR/order metadata. This model
    does not infer a strategy from the option contract.
    """

    strategy: Strategy
    symbol: str
    rsi_14: Decimal | None = None
    long_leg_unrealized_pnl_percent: Decimal | None = None
    earnings_within_two_days: bool | None = None
    expiration_due: bool | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.strategy, Strategy):
            raise ValueError("strategy must be a Strategy value.")
        if not self.symbol or self.symbol.strip() != self.symbol:
            raise ValueError("Symbol must be non-empty and have no surrounding whitespace.")
        for field_name in ("rsi_14", "long_leg_unrealized_pnl_percent"):
            value = getattr(self, field_name)
            if value is not None and (
                not isinstance(value, Decimal) or not value.is_finite()
            ):
                raise ValueError(f"{field_name} must be a finite Decimal when present.")
        if self.rsi_14 is not None and not Decimal("0") <= self.rsi_14 <= Decimal("100"):
            raise ValueError("RSI must be between 0 and 100.")
        for field_name in ("earnings_within_two_days", "expiration_due"):
            if getattr(self, field_name) is not None and type(getattr(self, field_name)) is not bool:
                raise ValueError(f"{field_name} must be bool or None.")


@dataclass(frozen=True, slots=True)
class ExitEvaluation:
    strategy: Strategy
    symbol: str
    action: ExitAction
    reasons: tuple[str, ...]
