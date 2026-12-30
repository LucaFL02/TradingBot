import threading
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from ibapi.contract import Contract
from ibapi.order import Order
from ibapi.order_state import OrderState

from tradingbot.ibkr import (
    IBKRAccountMismatch,
    IBKRClientError,
    IBKRConfig,
    IBKRDisconnected,
    IBKRIncompleteResponse,
    IBKRSession,
    IBKRRequestError,
    IBKRTimeout,
    TradeApp,
    _decimal,
)


class SimulatedTradeApp(TradeApp):
    """Minimal callback double; it does not open a socket or contact IBKR."""

    def __init__(self, managed_account: str = "DU12345", include_cash: bool = True) -> None:
        super().__init__()
        self.managed_account = managed_account
        self.include_cash = include_cash
        self.connected = False
        self.stop_network = threading.Event()

    def connect(self, host: str, port: int, clientId: int) -> bool:
        del host, port, clientId
        self.connected = True
        return True

    def run(self) -> None:
        self.nextValidId(1)
        self.managedAccounts(self.managed_account)
        self.stop_network.wait()

    def isConnected(self) -> bool:
        return self.connected

    def disconnect(self) -> None:
        self.connected = False
        self.stop_network.set()

    def reqAccountSummary(self, reqId: int, groupName: str, tags: str) -> None:
        del groupName, tags
        if self.include_cash:
            self.accountSummary(reqId, "DU12345", "CashBalance", "100000.00", "USD")
            self.accountSummary(reqId, "DU12345", "AvailableFunds", "95000.00", "USD")
        self.accountSummaryEnd(reqId)

    def cancelAccountSummary(self, reqId: int) -> None:
        del reqId

    def reqPositions(self) -> None:
        self.positionEnd()

    def cancelPositions(self) -> None:
        return None

    def reqAllOpenOrders(self) -> None:
        contract = Contract()
        contract.conId = 77
        contract.symbol = "ABC"
        contract.secType = "OPT"
        contract.currency = "USD"
        contract.right = "C"
        contract.strike = 100
        contract.lastTradeDateOrContractMonth = "20270115"
        contract.tradingClass = "ABC"
        order = Order()
        order.account = "DU12345"
        order.permId = 88
        order.orderRef = "oversold_bounce"
        order.action = "BUY"
        order.orderType = "LMT"
        order.totalQuantity = 4
        state = OrderState()
        state.status = "Submitted"
        self.orderStatus(9, "Submitted", 1, 3, 2.5, 88, 0, 2.5, 1, "", 0)
        self.openOrder(9, contract, order, state)
        second_contract = Contract()
        second_contract.conId = 78
        second_contract.symbol = "XYZ"
        second_contract.secType = "OPT"
        second_contract.currency = "USD"
        second_contract.right = "P"
        second_contract.strike = 90
        second_contract.lastTradeDateOrContractMonth = "20270115"
        second_contract.tradingClass = "XYZ"
        second_order = Order()
        second_order.account = "DU12345"
        second_order.permId = 89
        second_order.orderRef = "index_income"
        second_order.action = "SELL"
        second_order.orderType = "LMT"
        second_order.totalQuantity = 1
        second_state = OrderState()
        second_state.status = "Submitted"
        self.openOrder(10, second_contract, second_order, second_state)
        self.openOrderEnd()

    def reqExecutions(self, reqId: int, execFilter: object) -> None:
        del execFilter
        self.execDetailsEnd(reqId)

    def reqHistoricalData(
        self,
        reqId: int,
        contract: Contract,
        endDateTime: str,
        durationStr: str,
        barSizeSetting: str,
        whatToShow: str,
        useRTH: int,
        formatDate: int,
        keepUpToDate: bool,
        chartOptions: list,
    ) -> None:
        del contract, endDateTime, durationStr, barSizeSetting, whatToShow
        del useRTH, formatDate, keepUpToDate, chartOptions
        self.historicalData(
            reqId,
            SimpleNamespace(
                date="20261228",
                open=100.0,
                high=105.0,
                low=99.0,
                close=104.0,
                volume=1234.0,
            ),
        )
        self.historicalDataEnd(reqId, "", "")


class IBKRConfigTests(unittest.TestCase):
    def test_requires_paper_account(self) -> None:
        with self.assertRaises(ValueError):
            IBKRConfig("localhost", 4002, 1, "U12345")

    def test_rejects_nonfinite_timeout(self) -> None:
        with self.assertRaises(ValueError):
            IBKRConfig("localhost", 4002, 1, "DU12345", float("nan"))

    def test_loads_connection_values_from_python_credentials_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            credentials_path = Path(directory) / "credentials.py"
            credentials_path.write_text(
                'HOST = "127.0.0.1"\n'
                "PORT = 4002\n"
                "CLIENT_ID = 7\n"
                'PAPER_ACCOUNT = "DU12345"\n',
                encoding="utf-8",
            )

            config = IBKRConfig.from_credentials_file(credentials_path)

        self.assertEqual(config.host, "127.0.0.1")
        self.assertEqual(config.client_id, 7)
        self.assertEqual(config.paper_account, "DU12345")


class IBKRCallbackCorrelationTests(unittest.TestCase):
    def test_account_summary_is_incomplete_until_end_callback(self) -> None:
        app = TradeApp()
        request_id = app.allocate_request("account_summary")
        app.accountSummary(request_id, "DU12345", "CashBalance", "1000", "USD")

        with self.assertRaises(IBKRTimeout):
            app.wait_request(request_id, 0.001)

        app.accountSummaryEnd(request_id)
        values = app.wait_request(request_id, 0.1)
        self.assertEqual(values, (("DU12345", "CashBalance", "1000", "USD"),))

    def test_correlated_request_error_is_not_an_empty_response(self) -> None:
        app = TradeApp()
        request_id = app.allocate_request("executions")
        app.error(request_id, 162, "request rejected")

        with self.assertRaises(IBKRRequestError):
            app.wait_request(request_id, 0.1)
        self.assertEqual(app.drain_reported_errors()[0].error_code, 162)

    def test_unrelated_ibkr_errors_are_preserved_for_the_cycle_logger(self) -> None:
        app = TradeApp()
        app.error(-1, 2104, "market data farm connection is OK")

        errors = app.drain_reported_errors()
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0].request_id, -1)
        self.assertEqual(app.drain_reported_errors(), ())

    def test_disconnect_fails_pending_requests(self) -> None:
        app = TradeApp()
        request_id = app.allocate_request("historical_data")
        app.connectionClosed()

        with self.assertRaises(IBKRDisconnected):
            app.wait_request(request_id, 0.1)

    def test_ibkr_connectivity_loss_error_fails_pending_requests(self) -> None:
        app = TradeApp()
        request_id = app.allocate_request("account_summary")
        app.error(-1, 1100, "connectivity between IB and TWS lost")

        with self.assertRaises(IBKRDisconnected):
            app.wait_request(request_id, 0.1)

    def test_unidentified_global_request_cannot_be_reused_after_timeout(self) -> None:
        app = TradeApp()
        app.allocate_global_request("positions")
        with self.assertRaises(IBKRTimeout):
            app.wait_global_request("positions", 0.001)
        with self.assertRaises(IBKRClientError):
            app.allocate_global_request("positions")

    def test_explicit_decimal_conversion_rejects_nonfinite_values(self) -> None:
        with self.assertRaises(IBKRIncompleteResponse):
            _decimal("NaN", "test value")


class IBKRSessionTests(unittest.TestCase):
    def test_reads_a_complete_empty_portfolio_without_network_access(self) -> None:
        config = IBKRConfig("localhost", 4002, 1, "DU12345", 0.1)
        session = IBKRSession(config, SimulatedTradeApp)

        with session:
            snapshot = session.portfolio_snapshot()

        self.assertEqual(snapshot.cash.cash_balance_usd, _decimal("100000.00", "cash"))
        self.assertEqual(snapshot.cash.available_funds_usd, _decimal("95000.00", "available cash"))
        self.assertEqual(snapshot.positions, ())
        self.assertEqual(len(snapshot.open_orders), 2)
        self.assertEqual(snapshot.open_orders[0].filled_quantity, _decimal("1", "filled"))
        self.assertEqual(snapshot.open_orders[0].remaining_quantity, _decimal("3", "remaining"))
        self.assertEqual(snapshot.open_orders[0].order_ref, "oversold_bounce")
        self.assertIsNone(snapshot.open_orders[1].filled_quantity)
        self.assertEqual(snapshot.executions_today, ())

    def test_rejects_connected_account_mismatch_before_queries(self) -> None:
        config = IBKRConfig("localhost", 4002, 1, "DU12345", 0.1)
        session = IBKRSession(config, lambda: SimulatedTradeApp("DU99999"))

        with self.assertRaises(IBKRAccountMismatch):
            session.start()

    def test_missing_cash_value_is_not_returned_as_zero(self) -> None:
        config = IBKRConfig("localhost", 4002, 1, "DU12345", 0.1)
        session = IBKRSession(config, lambda: SimulatedTradeApp(include_cash=False))

        with session:
            with self.assertRaises(IBKRIncompleteResponse):
                session.account_cash()

    def test_historical_underlying_bars_are_normalized_without_snapshot_calls(self) -> None:
        config = IBKRConfig("localhost", 4002, 1, "DU12345", 0.1)
        session = IBKRSession(config, SimulatedTradeApp)
        contract = Contract()
        contract.secType = "STK"
        contract.currency = "USD"

        with session:
            bars = session.historical_underlying_bars(
                contract,
                end_datetime="",
                duration="1 M",
                bar_size="1 day",
                what_to_show="TRADES",
                use_regular_trading_hours=True,
            )

        self.assertEqual(len(bars), 1)
        self.assertEqual(str(bars[0].close), "104.0")
        self.assertEqual(str(bars[0].volume), "1234.0")


if __name__ == "__main__":
    unittest.main()
