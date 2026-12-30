"""Read-only, request-correlated IBKR connection used by the application layer.

This module deliberately does not send orders. Strategy attribution, spread
funding, contract selection, and the permitted scan universe still need product
decisions before an execution path can be enabled.
"""

from __future__ import annotations

import importlib.util
import queue
import threading
from concurrent.futures import Future
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from math import isfinite
from pathlib import Path
from typing import Any, Callable

from ibapi.client import EClient
from ibapi.contract import Contract
from ibapi.execution import ExecutionFilter
from ibapi.wrapper import EWrapper


class IBKRClientError(RuntimeError):
    """Base exception for connection and protocol failures."""


class IBKRTimeout(IBKRClientError):
    """IBKR did not finish a required response before its deadline."""


class IBKRDisconnected(IBKRClientError):
    """The IBKR connection closed while a response or command was required."""


class IBKRRequestError(IBKRClientError):
    """IBKR rejected a correlated request."""


class IBKRIncompleteResponse(IBKRClientError):
    """A response completed but lacked required account or portfolio data."""


class IBKRAccountMismatch(IBKRClientError):
    """The configured paper account was not the connected account."""


@dataclass(frozen=True, slots=True)
class IBKRErrorEvent:
    request_id: int
    error_code: int
    message: str


@dataclass(frozen=True, slots=True)
class IBKRConfig:
    host: str
    port: int
    client_id: int
    paper_account: str
    request_timeout_seconds: float = 15.0

    def __post_init__(self) -> None:
        if not isinstance(self.host, str) or not self.host.strip():
            raise ValueError("IBKR host cannot be empty.")
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("IBKR port must be an integer in [1, 65535].")
        if type(self.client_id) is not int or self.client_id < 0:
            raise ValueError("IBKR client id must be a non-negative integer.")
        if (
            not isinstance(self.paper_account, str)
            or self.paper_account.strip() != self.paper_account
            or not self.paper_account.startswith("DU")
        ):
            raise ValueError("Configured paper account must use the IBKR DU account prefix.")
        if (
            isinstance(self.request_timeout_seconds, bool)
            or not isinstance(self.request_timeout_seconds, (int, float))
            or not isfinite(self.request_timeout_seconds)
            or self.request_timeout_seconds <= 0
        ):
            raise ValueError("IBKR request timeout must be a positive finite number.")

    @classmethod
    def from_credentials_file(cls, config_path: Path | None = None) -> IBKRConfig:
        """Load Python constants from the ignored local ``credentials.py``."""

        if config_path is None:
            config_path = Path(__file__).resolve().parents[2] / "credentials.py"
        if not config_path.is_file():
            raise ValueError(
                "Missing local credentials.py file "
                "(copy credentials.example.py and fill in your local values)."
            )
        spec = importlib.util.spec_from_file_location("_tradingbot_local_credentials", config_path)
        if spec is None or spec.loader is None:
            raise ValueError("Could not load local credentials.py file.")
        credentials = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(credentials)
        return cls(
            host=getattr(credentials, "HOST", ""),
            port=getattr(credentials, "PORT", 0),
            client_id=getattr(credentials, "CLIENT_ID", -1),
            paper_account=getattr(credentials, "PAPER_ACCOUNT", ""),
            request_timeout_seconds=getattr(credentials, "REQUEST_TIMEOUT_SECONDS", 15.0),
        )


@dataclass(frozen=True, slots=True)
class AccountCash:
    account: str
    cash_balance_usd: Decimal
    available_funds_usd: Decimal | None


@dataclass(frozen=True, slots=True)
class PositionRecord:
    account: str
    contract_id: int
    symbol: str
    security_type: str
    currency: str
    position: Decimal
    average_cost: Decimal
    right: str
    strike: Decimal
    expiration: str
    trading_class: str


@dataclass(frozen=True, slots=True)
class OpenOrderRecord:
    order_id: int
    permanent_id: int
    account: str
    order_ref: str
    action: str
    order_type: str
    total_quantity: Decimal
    status: str
    filled_quantity: Decimal | None
    remaining_quantity: Decimal | None
    average_fill_price: Decimal | None
    last_fill_price: Decimal | None
    contract_id: int
    symbol: str
    security_type: str
    currency: str
    right: str
    strike: Decimal
    expiration: str


@dataclass(frozen=True, slots=True)
class ExecutionRecord:
    execution_id: str
    order_id: int
    permanent_id: int
    account: str
    time: str
    side: str
    shares: Decimal
    price: Decimal
    contract_id: int
    symbol: str
    security_type: str
    currency: str
    right: str
    strike: Decimal
    expiration: str


@dataclass(frozen=True, slots=True)
class HistoricalBar:
    date: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    def __post_init__(self) -> None:
        if not self.date:
            raise ValueError("Historical bar date cannot be empty.")
        values = (self.open, self.high, self.low, self.close, self.volume)
        if any(not isinstance(value, Decimal) or not value.is_finite() for value in values):
            raise ValueError("Historical bar prices and volume must be finite Decimals.")
        if self.high < max(self.open, self.low, self.close):
            raise ValueError("Historical bar high is below another OHLC value.")
        if self.low > min(self.open, self.high, self.close):
            raise ValueError("Historical bar low is above another OHLC value.")
        if self.volume < 0:
            raise ValueError("Historical bar volume cannot be negative.")


@dataclass(frozen=True, slots=True)
class PortfolioSnapshot:
    cash: AccountCash
    positions: tuple[PositionRecord, ...]
    open_orders: tuple[OpenOrderRecord, ...]
    executions_today: tuple[ExecutionRecord, ...]


@dataclass(slots=True)
class _Pending:
    kind: str
    values: list[Any]
    completed: threading.Event
    error: Exception | None = None


def _decimal(value: object, label: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise IBKRIncompleteResponse(f"IBKR returned an invalid {label} value.") from exc
    if not parsed.is_finite():
        raise IBKRIncompleteResponse(f"IBKR returned a non-finite {label} value.")
    return parsed


def _optional_nonnegative_decimal(value: object, label: str) -> Decimal | None:
    parsed = _decimal(value, label)
    return parsed if parsed >= 0 else None


class TradeApp(EWrapper, EClient):
    """IBKR callbacks only collect responses and release waiting requests."""

    _CONNECTION_FAILURE_CODES = {504, 1100, 1300}

    def __init__(self) -> None:
        EClient.__init__(self, self)
        self._lock = threading.RLock()
        self._requests: dict[int, _Pending] = {}
        self._global_requests: dict[str, _Pending] = {}
        self._next_request_id = 1
        self._network_ready = threading.Event()
        self._accounts_ready = threading.Event()
        self._disconnected = threading.Event()
        self._managed_accounts: tuple[str, ...] = ()
        self._next_order_id: int | None = None
        self._reported_errors: list[IBKRErrorEvent] = []

    def nextValidId(self, orderId: int) -> None:
        with self._lock:
            self._next_order_id = orderId
            self._network_ready.set()

    def managedAccounts(self, accountsList: str) -> None:
        with self._lock:
            self._managed_accounts = tuple(
                account.strip() for account in accountsList.split(",") if account.strip()
            )
            self._accounts_ready.set()

    def allocate_request(self, kind: str) -> int:
        with self._lock:
            request_id = self._next_request_id
            self._next_request_id += 1
            self._requests[request_id] = _Pending(kind, [], threading.Event())
            return request_id

    def allocate_global_request(self, kind: str) -> None:
        with self._lock:
            if kind in self._global_requests:
                raise IBKRClientError(f"A {kind} request is already in progress.")
            self._global_requests[kind] = _Pending(kind, [], threading.Event())

    def _append(self, request_id: int, kind: str, value: Any) -> None:
        with self._lock:
            pending = self._requests.get(request_id)
            if pending is not None and pending.kind == kind and not pending.completed.is_set():
                pending.values.append(value)

    def _append_global(self, kind: str, value: Any) -> None:
        with self._lock:
            pending = self._global_requests.get(kind)
            if pending is not None and not pending.completed.is_set():
                pending.values.append(value)

    def _complete(self, request_id: int, kind: str) -> None:
        with self._lock:
            pending = self._requests.get(request_id)
            if pending is not None and pending.kind == kind:
                pending.completed.set()

    def _complete_global(self, kind: str) -> None:
        with self._lock:
            pending = self._global_requests.get(kind)
            if pending is not None:
                pending.completed.set()

    def wait_request(self, request_id: int, timeout: float) -> tuple[Any, ...]:
        with self._lock:
            pending = self._requests.get(request_id)
        if pending is None:
            raise IBKRClientError(f"Unknown IBKR request id {request_id}.")
        self._wait(pending, timeout)
        with self._lock:
            self._requests.pop(request_id, None)
        return tuple(pending.values)

    def wait_global_request(self, kind: str, timeout: float) -> tuple[Any, ...]:
        with self._lock:
            pending = self._global_requests.get(kind)
        if pending is None:
            raise IBKRClientError(f"No {kind} request is in progress.")
        self._wait(pending, timeout)
        with self._lock:
            self._global_requests.pop(kind, None)
        return tuple(pending.values)

    def _wait(self, pending: _Pending, timeout: float) -> None:
        if not pending.completed.wait(timeout):
            raise IBKRTimeout(f"Timed out waiting for the end of IBKR {pending.kind} response.")
        if pending.error is not None:
            raise pending.error
        if self._disconnected.is_set():
            raise IBKRDisconnected("IBKR disconnected before the response could be used.")

    def fail_all(self, error: Exception) -> None:
        with self._lock:
            for pending in (*self._requests.values(), *self._global_requests.values()):
                pending.error = error
                pending.completed.set()

    def drain_reported_errors(self) -> tuple[IBKRErrorEvent, ...]:
        with self._lock:
            events = tuple(self._reported_errors)
            self._reported_errors.clear()
            return events

    def next_order_id(self) -> int:
        with self._lock:
            if self._next_order_id is None:
                raise IBKRIncompleteResponse("IBKR did not provide the initial order id.")
            order_id = self._next_order_id
            self._next_order_id += 1
            return order_id

    def accountSummary(self, reqId: int, account: str, tag: str, value: str, currency: str) -> None:
        self._append(reqId, "account_summary", (account, tag, value, currency))

    def accountSummaryEnd(self, reqId: int) -> None:
        self._complete(reqId, "account_summary")

    def position(self, account: str, contract: Contract, position: float, avgCost: float) -> None:
        self._append_global("positions", (account, contract, position, avgCost))

    def positionEnd(self) -> None:
        self._complete_global("positions")

    def openOrder(self, orderId: int, contract: Contract, order: Any, orderState: Any) -> None:
        self._append_global("open_orders", ("open_order", (orderId, contract, order, orderState)))

    def orderStatus(
        self,
        orderId: int,
        status: str,
        filled: float,
        remaining: float,
        avgFillPrice: float,
        permId: int,
        parentId: int,
        lastFillPrice: float,
        clientId: int,
        whyHeld: str,
        mktCapPrice: float,
    ) -> None:
        del parentId, clientId, whyHeld, mktCapPrice
        self._append_global(
            "open_orders",
            (
                "order_status",
                (orderId, status, filled, remaining, avgFillPrice, permId, lastFillPrice),
            ),
        )

    def openOrderEnd(self) -> None:
        self._complete_global("open_orders")

    def execDetails(self, reqId: int, contract: Contract, execution: Any) -> None:
        self._append(reqId, "executions", (contract, execution))

    def execDetailsEnd(self, reqId: int) -> None:
        self._complete(reqId, "executions")

    def historicalData(self, reqId: int, bar: Any) -> None:
        self._append(reqId, "historical_data", bar)

    def historicalDataEnd(self, reqId: int, start: str, end: str) -> None:
        self._complete(reqId, "historical_data")

    def contractDetails(self, reqId: int, contractDetails: Any) -> None:
        self._append(reqId, "contract_details", contractDetails)

    def contractDetailsEnd(self, reqId: int) -> None:
        self._complete(reqId, "contract_details")

    def error(
        self,
        reqId: int,
        errorCode: int,
        errorString: str,
        advancedOrderRejectJson: str = "",
    ) -> None:
        del advancedOrderRejectJson
        message = IBKRRequestError(f"IBKR error {errorCode} for request {reqId}: {errorString}")
        with self._lock:
            self._reported_errors.append(IBKRErrorEvent(reqId, errorCode, errorString))
            pending = self._requests.get(reqId)
            if pending is not None:
                pending.error = message
                pending.completed.set()
            if errorCode in self._CONNECTION_FAILURE_CODES:
                self._disconnected.set()
                self._network_ready.set()
                self._accounts_ready.set()
                disconnected = IBKRDisconnected(
                    f"IBKR connection failure {errorCode}: {errorString}"
                )
                for request in (*self._requests.values(), *self._global_requests.values()):
                    request.error = disconnected
                    request.completed.set()

    def connectionClosed(self) -> None:
        self._disconnected.set()
        self._network_ready.set()
        self._accounts_ready.set()
        self.fail_all(IBKRDisconnected("IBKR network connection closed."))


class IBKRSession:
    """Synchronous application facade over IBKR's asynchronous callback API."""

    _ACCOUNT_TAGS = "AccountType,NetLiquidation,TotalCashValue,CashBalance,AvailableFunds"

    def __init__(self, config: IBKRConfig, app_factory: Callable[[], TradeApp] = TradeApp) -> None:
        self.config = config
        self.app = app_factory()
        self._network_thread: threading.Thread | None = None
        self._command_thread: threading.Thread | None = None
        self._commands: queue.Queue[tuple[Callable[[], Any], Future[Any]] | None] = queue.Queue()
        self._started = False
        self._closing = threading.Event()

    def start(self) -> None:
        if self._started:
            raise IBKRClientError("IBKR session is already started.")
        if not self.app.connect(self.config.host, self.config.port, self.config.client_id):
            raise IBKRClientError("IBKR connect() did not establish a socket.")
        self._network_thread = threading.Thread(
            target=self.app.run,
            name="ibkr-network",
            daemon=True,
        )
        self._command_thread = threading.Thread(
            target=self._command_loop,
            name="ibkr-command-dispatch",
            daemon=True,
        )
        self._network_thread.start()
        self._command_thread.start()
        timeout = self.config.request_timeout_seconds
        if not self.app._network_ready.wait(timeout):
            self.close()
            raise IBKRTimeout("IBKR did not send nextValidId before the connection deadline.")
        if not self.app._accounts_ready.wait(timeout):
            self.close()
            raise IBKRTimeout("IBKR did not confirm managed accounts before the deadline.")
        if self.app._disconnected.is_set():
            self.close()
            raise IBKRDisconnected("IBKR disconnected during connection setup.")
        accounts = self.app._managed_accounts
        if self.config.paper_account not in accounts:
            self.close()
            raise IBKRAccountMismatch("Configured paper account is not managed by this IBKR session.")
        self._started = True

    def _command_loop(self) -> None:
        while not self._closing.is_set():
            item = self._commands.get()
            if item is None:
                return
            operation, future = item
            if not future.set_running_or_notify_cancel():
                continue
            try:
                if self.app._disconnected.is_set() or not self.app.isConnected():
                    raise IBKRDisconnected("IBKR is disconnected; request was not sent.")
                future.set_result(operation())
            except Exception as exc:  # propagate command failures to the waiting caller
                future.set_exception(exc)

    def _dispatch(self, operation: Callable[[], Any]) -> None:
        if not self._started and not (self._network_thread and self._network_thread.is_alive()):
            raise IBKRClientError("IBKR session is not running.")
        if self.app._disconnected.is_set():
            raise IBKRDisconnected("IBKR is disconnected; request was not sent.")
        future: Future[Any] = Future()
        self._commands.put((operation, future))
        try:
            future.result(timeout=self.config.request_timeout_seconds)
        except TimeoutError as exc:
            future.cancel()
            raise IBKRTimeout("IBKR command dispatcher did not send the request in time.") from exc

    def _request(
        self,
        kind: str,
        send: Callable[[int], Any],
        cancel: Callable[[int], Any] | None = None,
    ) -> tuple[Any, ...]:
        request_id = self.app.allocate_request(kind)
        try:
            self._dispatch(lambda: send(request_id))
            values = self.app.wait_request(request_id, self.config.request_timeout_seconds)
        except Exception:
            with self.app._lock:
                self.app._requests.pop(request_id, None)
            if cancel is not None and not self.app._disconnected.is_set():
                self._dispatch(lambda: cancel(request_id))
            raise
        if cancel is not None:
            self._dispatch(lambda: cancel(request_id))
        return values

    def _request_global(
        self,
        kind: str,
        send: Callable[[], Any],
        cancel: Callable[[], Any] | None = None,
    ) -> tuple[Any, ...]:
        self.app.allocate_global_request(kind)
        try:
            self._dispatch(send)
        except Exception:
            with self.app._lock:
                self.app._global_requests.pop(kind, None)
            raise
        # These callbacks have no request id. After a timeout, keep the pending
        # slot poisoned so a late response cannot be mixed into a later request.
        try:
            values = self.app.wait_global_request(kind, self.config.request_timeout_seconds)
        except Exception:
            if cancel is not None and not self.app._disconnected.is_set():
                self._dispatch(cancel)
            raise
        if cancel is not None:
            self._dispatch(cancel)
        return values

    def account_cash(self) -> AccountCash:
        values = self._request(
            "account_summary",
            lambda request_id: self.app.reqAccountSummary(request_id, "All", self._ACCOUNT_TAGS),
            self.app.cancelAccountSummary,
        )
        selected = tuple(
            (tag, value)
            for account, tag, value, currency in values
            if account == self.config.paper_account and currency == "USD"
        )
        balances = tuple(value for tag, value in selected if tag == "CashBalance")
        if len(balances) != 1:
            raise IBKRIncompleteResponse("IBKR did not confirm exactly one USD CashBalance for the paper account.")
        available_values = tuple(value for tag, value in selected if tag == "AvailableFunds")
        if len(available_values) > 1:
            raise IBKRIncompleteResponse("IBKR returned duplicate USD AvailableFunds values.")
        available = _decimal(available_values[0], "USD AvailableFunds") if available_values else None
        return AccountCash(
            account=self.config.paper_account,
            cash_balance_usd=_decimal(balances[0], "USD CashBalance"),
            available_funds_usd=available,
        )

    def positions(self) -> tuple[PositionRecord, ...]:
        values = self._request_global("positions", self.app.reqPositions, self.app.cancelPositions)
        records = []
        for account, contract, position, average_cost in values:
            if not account:
                raise IBKRIncompleteResponse("IBKR returned a position without an account.")
            if account != self.config.paper_account:
                continue
            records.append(
                PositionRecord(
                    account=account,
                    contract_id=int(contract.conId),
                    symbol=str(contract.symbol),
                    security_type=str(contract.secType),
                    currency=str(contract.currency),
                    position=_decimal(position, "position quantity"),
                    average_cost=_decimal(average_cost, "position average cost"),
                    right=str(contract.right),
                    strike=_decimal(contract.strike, "option strike"),
                    expiration=str(contract.lastTradeDateOrContractMonth),
                    trading_class=str(contract.tradingClass),
                )
            )
        return tuple(records)

    def open_orders(self) -> tuple[OpenOrderRecord, ...]:
        values = self._request_global("open_orders", self.app.reqAllOpenOrders)
        raw_orders: list[tuple[int, Any, Any, Any]] = []
        statuses: dict[
            int,
            tuple[str, Decimal | None, Decimal | None, Decimal | None, Decimal | None],
        ] = {}
        for item_kind, payload in values:
            if item_kind == "open_order":
                raw_orders.append(payload)
            elif item_kind == "order_status":
                order_id, status, filled, remaining, average_fill, _permanent_id, last_fill = payload
                statuses[int(order_id)] = (
                    str(status),
                    _optional_nonnegative_decimal(filled, "open order filled quantity"),
                    _optional_nonnegative_decimal(remaining, "open order remaining quantity"),
                    _optional_nonnegative_decimal(average_fill, "open order average fill price"),
                    _optional_nonnegative_decimal(last_fill, "open order last fill price"),
                )
            else:
                raise IBKRIncompleteResponse("IBKR returned an unknown open-order callback type.")
        records = []
        for order_id, contract, order, order_state in raw_orders:
            account = str(order.account)
            if not account:
                raise IBKRIncompleteResponse("IBKR returned an open order without an account.")
            if account != self.config.paper_account:
                continue
            order_status = statuses.get(int(order_id))
            filled = order_status[1] if order_status is not None else None
            remaining = order_status[2] if order_status is not None else None
            average_fill = order_status[3] if order_status is not None else None
            last_fill = order_status[4] if order_status is not None else None
            status = order_status[0] if order_status is not None else str(order_state.status)
            records.append(
                OpenOrderRecord(
                    order_id=int(order_id),
                    permanent_id=int(order.permId),
                    account=str(order.account),
                    order_ref=str(order.orderRef),
                    action=str(order.action),
                    order_type=str(order.orderType),
                    total_quantity=_decimal(order.totalQuantity, "open order quantity"),
                    status=status,
                    filled_quantity=filled,
                    remaining_quantity=remaining,
                    average_fill_price=average_fill,
                    last_fill_price=last_fill,
                    contract_id=int(contract.conId),
                    symbol=str(contract.symbol),
                    security_type=str(contract.secType),
                    currency=str(contract.currency),
                    right=str(contract.right),
                    strike=_decimal(contract.strike, "open order strike"),
                    expiration=str(contract.lastTradeDateOrContractMonth),
                )
            )
        return tuple(records)

    def executions(self) -> tuple[ExecutionRecord, ...]:
        """Return executions reported for the current day by the TWS API."""

        values = self._request(
            "executions",
            lambda request_id: self.app.reqExecutions(request_id, ExecutionFilter()),
        )
        records = []
        for contract, execution in values:
            if str(execution.acctNumber) != self.config.paper_account:
                continue
            records.append(
                ExecutionRecord(
                    execution_id=str(execution.execId),
                    order_id=int(execution.orderId),
                    permanent_id=int(execution.permId),
                    account=str(execution.acctNumber),
                    time=str(execution.time),
                    side=str(execution.side),
                    shares=_decimal(execution.shares, "execution quantity"),
                    price=_decimal(execution.price, "execution price"),
                    contract_id=int(contract.conId),
                    symbol=str(contract.symbol),
                    security_type=str(contract.secType),
                    currency=str(contract.currency),
                    right=str(contract.right),
                    strike=_decimal(contract.strike, "execution strike"),
                    expiration=str(contract.lastTradeDateOrContractMonth),
                )
            )
        return tuple(records)

    def historical_underlying_bars(
        self,
        contract: Contract,
        *,
        end_datetime: str,
        duration: str,
        bar_size: str,
        what_to_show: str,
        use_regular_trading_hours: bool,
    ) -> tuple[HistoricalBar, ...]:
        """Request historical underlying data; this never requests a snapshot."""

        if contract.secType != "STK" or contract.currency != "USD":
            raise ValueError("Underlying history is limited to USD stock/ETF contracts (IBKR secType STK).")
        if type(use_regular_trading_hours) is not bool:
            raise ValueError("use_regular_trading_hours must be bool.")
        bars = self._request(
            "historical_data",
            lambda request_id: self.app.reqHistoricalData(
                request_id,
                contract,
                end_datetime,
                duration,
                bar_size,
                what_to_show,
                int(use_regular_trading_hours),
                1,
                False,
                [],
            ),
        )
        return tuple(
            HistoricalBar(
                date=str(bar.date),
                open=_decimal(bar.open, "historical bar open"),
                high=_decimal(bar.high, "historical bar high"),
                low=_decimal(bar.low, "historical bar low"),
                close=_decimal(bar.close, "historical bar close"),
                volume=_decimal(bar.volume, "historical bar volume"),
            )
            for bar in bars
        )

    def portfolio_snapshot(self) -> PortfolioSnapshot:
        """Wait for all state responses; execution records are current-day only."""

        cash = self.account_cash()
        positions = self.positions()
        orders = self.open_orders()
        executions = self.executions()
        return PortfolioSnapshot(cash, positions, orders, executions)

    def close(self) -> None:
        self._closing.set()
        if self.app.isConnected():
            self.app.disconnect()
        self._commands.put(None)
        if self._command_thread is not None:
            self._command_thread.join(timeout=2)
        if self._network_thread is not None:
            self._network_thread.join(timeout=2)
        self._started = False

    def __enter__(self) -> IBKRSession:
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()
