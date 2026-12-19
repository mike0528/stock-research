import pytest

from stock_research.account import Account
from stock_research.backtest import COMMISSION, LOT, MIN_FEE, SELL_TAX, SLIPPAGE


def test_buy_costs_and_equity_use_explicit_execution_price():
    account = Account(1_000_000)
    fill = account.trade("2022-08-11", "1216", "BUY", 1000, 65.8, 10_000_000)
    gross = 65_800
    cost = max(MIN_FEE, gross * COMMISSION) + gross * SLIPPAGE
    assert fill.shares == 1000 and fill.status == "成交"
    assert fill.gross == pytest.approx(gross)
    assert fill.cost == pytest.approx(cost)
    assert account.cash == pytest.approx(1_000_000 - gross - cost)
    assert account.positions == {"1216": 1000}
    assert account.equity({"1216": 65.8}) == pytest.approx(account.cash + gross)


def test_sell_includes_tax_and_clears_position():
    account = Account(1_000_000)
    account.trade("2022-08-11", "1216", "BUY", 1000, 65.8, 10_000_000)
    after_buy = account.cash
    fill = account.trade("2022-08-12", "1216", "SELL", 1000, 66.0, 10_000_000)
    gross = 66_000
    cost = max(MIN_FEE, gross * COMMISSION) + gross * SLIPPAGE + gross * SELL_TAX
    assert fill.cost == pytest.approx(cost)
    assert account.cash == pytest.approx(after_buy + gross - cost)
    assert account.positions == {}
    assert account.equity({}) == pytest.approx(account.cash)


def test_liquidity_limit_causes_partial_fill():
    account = Account(1_000_000)
    fill = account.trade("2022-08-11", "1216", "BUY", 3000, 65.8, 150_000)
    assert fill.shares == 2000
    assert fill.status == "部分成交"
    assert account.positions == {"1216": 2000}


def test_cash_limit_rejects_sub_lot_purchase():
    account = Account(60_000)
    fill = account.trade("2022-08-11", "1216", "BUY", 1000, 65.8, 10_000_000)
    assert fill.shares == 0
    assert fill.status == "資金或成交額上限不足一張"
    assert account.positions == {}
    assert account.cash == 60_000


def test_sell_is_capped_by_held_shares():
    account = Account(1_000_000)
    account.trade("2022-08-11", "1216", "BUY", 2000, 65.8, 10_000_000)
    fill = account.trade("2022-08-12", "1216", "SELL", 3000, 66.0, 10_000_000)
    assert fill.requested_shares == 3000
    assert fill.shares == 2000
    assert fill.status == "部分成交"
    assert account.positions == {}


def test_blocked_order_changes_nothing():
    account = Account(1_000_000)
    fill = account.trade("2022-08-15", "6251", "BUY", 1000, 20.3, 10_000_000,
                         blocked="已知停止買賣或暫停交易")
    assert fill.shares == 0 and fill.status == "已知停止買賣或暫停交易"
    assert account.cash == 1_000_000 and account.positions == {}


def test_cash_dividend_is_receivable_not_immediate_cash():
    account = Account(1000)
    account.positions = {"1216": 1000}
    record = account.apply_dividend("2022-08-04", "1216", 2.7)
    assert record["amount"] == 2700
    assert account.cash == 1000
    assert account.equity({"1216": 65.8}) == 1000 + 2700 + 1000 * 65.8
    assert account.receivables == [record]


def test_split_adjusts_shares_without_cash():
    account = Account(1000)
    account.positions = {"1216": 1000}
    record = account.apply_split("2022-09-01", "1216", 2)
    assert record["to_shares"] == 2000
    assert account.positions == {"1216": 2000}
    assert account.cash == 1000
    assert account.equity({"1216": 32.9}) == 1000 + 2000 * 32.9


def test_equity_requires_valid_price_for_each_position():
    account = Account(1_000_000)
    account.trade("2022-08-11", "1216", "BUY", 1000, 65.8, 10_000_000)
    with pytest.raises(ValueError, match="缺少持股收盤價"):
        account.equity({})
    with pytest.raises(ValueError, match="收盤價無效"):
        account.equity({"1216": 0})


@pytest.mark.parametrize("kwargs", [
    {"side": "HOLD"}, {"shares": 1}, {"shares": 1001}, {"price": 0},
])
def test_invalid_orders_are_rejected(kwargs):
    account = Account(1_000_000)
    order = {"code": "1216", "side": "BUY", "shares": LOT, "price": 65.8,
             "liquidity_limit": 10_000_000}
    order.update(kwargs)
    with pytest.raises(ValueError):
        account.trade("2022-08-11", **order)
