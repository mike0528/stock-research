from datetime import date
from types import SimpleNamespace

import pytest

from stock_research.backtest import INITIAL_CASH, Portfolio, simulate


def day(number, price=100, dividend=0, paid=None, split=1, suspended=False):
    return SimpleNamespace(
        day=date(2020, 1, number), etf_open=None if suspended else price,
        etf_high=price + 1, etf_low=price - 1, etf_close=None if suspended else price,
        etf_reference=price, etf_turnover_limit=100_000_000, split_ratio=split,
        dividend=dividend, dividend_payment=paid,
    )


def test_exit_signal_leaves_residual_shares_through_suspend_and_locked_limit():
    portfolio = Portfolio()
    first = portfolio.step(day(2), "常態", 1.0)
    assert first.shares == 99_000
    assert first.equity == pytest.approx(INITIAL_CASH - first.trade.cost)
    assert portfolio.step(day(3, suspended=True), "最高風險", 0.0).shares == first.shares

    locked = day(4, price=90)
    locked.etf_reference = 100
    assert portfolio.step(locked, "最高風險", 0.0).shares == first.shares

    sold = portfolio.step(day(5, price=96), "最高風險", 0.0)
    assert sold.trade.shares == -first.shares
    assert sold.shares == 0
    assert sold.trade.cost > 0


def test_ex_dividend_and_split_do_not_distort_shares_or_equity():
    portfolio = Portfolio()
    first = portfolio.step(day(2), "常態", 1.0)
    split = portfolio.step(day(3, price=25, split=4), None, None)
    assert split.shares == first.shares * 4
    assert split.equity == pytest.approx(first.equity)

    paid = date(2020, 1, 7)
    ex = portfolio.step(day(6, price=24, dividend=1, paid=paid), "最高風險", 0.0)
    assert ex.shares == 0
    assert ex.receivable == split.shares
    assert ex.equity == pytest.approx(split.equity - ex.trade.cost)
    assert portfolio.step(day(7, price=24), None, None).cash == pytest.approx(ex.cash)
    assert portfolio.step(day(8, price=24), None, None).cash == pytest.approx(ex.equity)


def test_opening_order_size_does_not_use_the_yet_unknown_opening_price():
    portfolio = Portfolio()
    opened_higher = day(2, price=105)
    opened_higher.etf_reference = 100
    result = portfolio.step(opened_higher, "升溫", 0.5)
    assert result.trade.shares == 50_000  # 以盤前的 100 元決定；105 元只拿來成交
    assert result.trade.gross == 5_250_000


def test_delayed_variant_uses_previous_decision_and_passive_remains_comparable():
    days = [day(2), day(3), day(6)]
    states = {
        days[0].day: ("常態", "常態", "常態"),
        days[1].day: ("升溫", "最高風險", "常態"),
        days[2].day: ("升溫", "最高風險", "常態"),
    }
    normal = simulate(days, states, days[0].day, days[-1].day)
    delayed = simulate(days, states, days[0].day, days[-1].day, delay=1)
    assert normal["sox"][1].shares == 0
    assert delayed["sox"][1].shares > 0
    assert delayed["sox"][2].shares == 0
    assert normal["passive"] == delayed["passive"]
