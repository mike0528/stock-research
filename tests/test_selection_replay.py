from datetime import date

import duckdb
import pytest

from stock_research.costs import LEGACY, STOCK_STANDARD
from stock_research.selection_replay import (
    _scale_buys, calendar_performance, etf_baseline, momentum_scores, performance,
    rebalance_schedule, replay_baseline,
)


def test_rebalance_schedule_picks_first_session_and_new_months():
    sessions = [
        date(2022, 7, 29), date(2022, 8, 1), date(2022, 8, 2),
        date(2022, 9, 1), date(2022, 9, 2), date(2022, 10, 3),
    ]
    assert rebalance_schedule(sessions, date(2022, 8, 1), date(2022, 10, 3)) == [
        date(2022, 8, 1), date(2022, 9, 1), date(2022, 10, 3),
    ]
    assert rebalance_schedule(sessions, date(2022, 8, 1), date(2022, 10, 3), "none") == [
        date(2022, 8, 1),
    ]
    with pytest.raises(ValueError):
        rebalance_schedule(sessions, date(2022, 8, 1), date(2022, 10, 3), "weekly")


def test_momentum_scores_uses_only_prior_sessions():
    closes = {
        "1216": {date(2022, 7, 28): 50, date(2022, 7, 29): 60, date(2022, 8, 1): 99},
        "2330": {date(2022, 7, 28): 100, date(2022, 7, 29): 90, date(2022, 8, 1): 1},
    }
    sessions = [date(2022, 7, 28), date(2022, 7, 29), date(2022, 8, 1)]
    scores = momentum_scores(closes, sessions, date(2022, 8, 1), 1)
    assert scores == pytest.approx({"1216": 0.2, "2330": -0.1})
    assert momentum_scores(closes, sessions, date(2022, 7, 29), 1) == {}


def _database(sessions, closes, turnovers=None):
    db = duckdb.connect()
    db.execute("CREATE TABLE taiex(day DATE)")
    db.execute("CREATE TABLE company_daily(stock_id VARCHAR, day DATE, close DOUBLE, turnover BIGINT)")
    db.executemany("INSERT INTO taiex VALUES (?)", [[day] for day in sessions])
    for code, by_day in closes.items():
        for day, close in by_day.items():
            turnover = (turnovers or {}).get(code, {}).get(day, 1_000_000_000)
            db.execute(
                "INSERT INTO company_daily VALUES (?, ?, ?, ?)", [code, day, close, turnover],
            )
    return db


def test_equal_weight_buys_both_stocks_and_matches_hand_calculation():
    sessions = [date(2022, 7, 29), date(2022, 8, 1), date(2022, 8, 2)]
    closes = {
        "1216": {day: 50 for day in sessions},
        "2330": {day: 100 for day in sessions},
    }
    with _database(sessions, closes) as db:
        account, daily = replay_baseline(
            db, ["1216", "2330"], sessions, start=date(2022, 8, 1),
            end=date(2022, 8, 2), initial_cash=10_000_000, weight="equal",
            liquidity_lookback=1, momentum_lookback=1,
        )
    assert account.positions == {"1216": 99_000, "2330": 49_000}
    assert account.fills[0].shares == 99_000
    assert account.fills[1].shares == 49_000
    assert daily[0]["equity"] == pytest.approx(10_000_000)
    assert daily[1]["equity"] == pytest.approx(9_976_113.75)
    assert daily[2]["equity"] == pytest.approx(9_976_113.75)


def test_momentum_holds_only_the_stronger_stock():
    sessions = [date(2022, 7, 28), date(2022, 7, 29), date(2022, 8, 1)]
    closes = {
        "1216": {date(2022, 7, 28): 50, date(2022, 7, 29): 60, date(2022, 8, 1): 60},
        "2330": {date(2022, 7, 28): 100, date(2022, 7, 29): 90, date(2022, 8, 1): 90},
    }
    with _database(sessions, closes) as db:
        account, _ = replay_baseline(
            db, ["1216", "2330"], sessions, start=date(2022, 8, 1),
            end=date(2022, 8, 1), initial_cash=10_000_000, weight="momentum",
            top=1, momentum_lookback=1, liquidity_lookback=1,
        )
    assert account.positions == {"1216": 166_000}
    assert all(fill.stock_id == "1216" for fill in account.fills)


def test_missing_turnover_blocks_that_stock_only():
    sessions = [date(2022, 7, 29), date(2022, 8, 1)]
    closes = {
        "1216": {day: 50 for day in sessions},
        "2330": {day: 100 for day in sessions},
    }
    turnovers = {"1216": {date(2022, 7, 29): 1_000_000_000}, "2330": {date(2022, 7, 29): None}}
    with _database(sessions, closes, turnovers) as db:
        account, _ = replay_baseline(
            db, ["1216", "2330"], sessions, start=date(2022, 8, 1),
            end=date(2022, 8, 1), initial_cash=10_000_000, weight="equal",
            liquidity_lookback=1, momentum_lookback=1,
        )
    statuses = {fill.stock_id: fill.status for fill in account.fills}
    assert statuses == {"1216": "成交", "2330": "成交額資料缺漏"}
    assert account.positions == {"1216": 99_000}


def test_baseline_records_dividend_as_receivable_not_cash():
    sessions = [date(2022, 7, 28), date(2022, 7, 29), date(2022, 8, 1)]
    closes = {"1216": {day: 50 for day in sessions}}
    actions = {"1216": {"dividends": {date(2022, 8, 1): 2.0}, "splits": {}}}
    with _database(sessions, closes) as db:
        account, daily = replay_baseline(
            db, ["1216"], sessions, start=date(2022, 7, 29), end=date(2022, 8, 1),
            initial_cash=1_000_000, weight="equal", liquidity_lookback=1,
            momentum_lookback=1, schedule="none", company_actions=actions,
        )
    assert account.cash == pytest.approx(47_696.25)
    assert account.positions == {"1216": 19_000}
    assert account.receivables[0]["amount"] == pytest.approx(38_000)
    assert account.receivables[0]["payment_day"] is None
    assert daily[-1]["equity"] == pytest.approx(1_035_696.25)
    assert daily[-1]["receivables"][0]["amount"] == pytest.approx(38_000)


def test_performance_reports_drawdown_and_costs():
    daily = [
        {"equity": 1_000_000, "cash": 1_000_000, "receivables": [], "turnover": 0.0, "fills": []},
        {"equity": 1_100_000, "cash": 100_000, "receivables": [], "turnover": 0.5,
         "fills": [{"shares": 1000, "cost": 20.0}]},
        {"equity": 900_000, "cash": 100_000, "receivables": [], "turnover": 0.0, "fills": []},
    ]
    result = performance(daily, 1_000_000)
    assert result["return"] == pytest.approx(-0.1)
    assert result["max_drawdown"] == pytest.approx(-0.1818181818)
    assert result["trades"] == 1
    assert result["cost"] == 20.0
    assert result["average_exposure"] == pytest.approx((0 + 1_000_000 / 1_100_000 + 800_000 / 900_000) / 3)


def test_scale_buys_shrinks_proportionally_when_cash_is_short():
    buys = {"1216": 2_000, "2330": 2_000}
    scaled = _scale_buys(buys, {"1216": 100.0, "2330": 100.0}, 300_000)
    assert scaled == {"1216": 1_000, "2330": 1_000}
    assert _scale_buys(buys, {"1216": 100.0, "2330": 100.0}, 1_000_000) == buys
    assert _scale_buys(buys, {"1216": 0.0, "2330": 100.0}, 300_000)["1216"] == 2_000


def test_calendar_performance_chains_year_end_equity():
    daily = [
        {"day": "2022-12-29", "equity": 1_000_000},
        {"day": "2022-12-30", "equity": 1_100_000},
        {"day": "2023-01-03", "equity": 990_000},
        {"day": "2023-12-29", "equity": 1_210_000},
    ]
    result = calendar_performance(daily, 1_000_000)
    assert result["2022"]["return"] == pytest.approx(0.1)
    assert result["2023"]["return"] == pytest.approx(0.1)
    assert result["2023"]["max_drawdown"] == pytest.approx(-0.1)


def test_etf_baseline_uses_same_costs_and_marks_to_market():
    with duckdb.connect() as db:
        db.execute("CREATE TABLE etf(day DATE, close DOUBLE)")
        db.execute("CREATE TABLE dividends(day DATE, payment_day DATE, amount DOUBLE)")
        db.executemany("INSERT INTO etf VALUES (?, ?)", [
            [date(2022, 8, 1), 100], [date(2022, 12, 30), 110],
        ])
        result = etf_baseline(db, date(2022, 8, 1), date(2022, 12, 30), 10_000_000)
    assert result["shares"] == 99_000
    assert result["cost"] == pytest.approx(24_007.5)
    assert result["equity"] == pytest.approx(10_965_992.5)
    assert result["return"] == pytest.approx(0.09659925)


def test_stock_cost_schedule_changes_sell_cost_but_not_buy_cost():
    sessions = [
        date(2022, 12, 30), date(2023, 1, 3), date(2023, 2, 1),
    ]
    closes = {
        "1216": {date(2022, 12, 30): 50, date(2023, 1, 3): 60, date(2023, 2, 1): 60},
        "2330": {date(2022, 12, 30): 100, date(2023, 1, 3): 90, date(2023, 2, 1): 90},
    }
    with _database(sessions, closes) as db:
        legacy, legacy_daily = replay_baseline(
            db, ["1216", "2330"], sessions, start=date(2023, 1, 3),
            end=date(2023, 2, 1), initial_cash=10_000_000, weight="momentum",
            top=1, momentum_lookback=1, liquidity_lookback=1,
        )
        standard, standard_daily = replay_baseline(
            db, ["1216", "2330"], sessions, start=date(2023, 1, 3),
            end=date(2023, 2, 1), initial_cash=10_000_000, weight="momentum",
            top=1, momentum_lookback=1, liquidity_lookback=1,
            costs=STOCK_STANDARD,
        )
    assert legacy.costs is LEGACY and standard.costs is STOCK_STANDARD
    legacy_sell = next(fill for fill in legacy.fills if fill.side == "SELL")
    standard_sell = next(fill for fill in standard.fills if fill.side == "SELL")
    assert legacy_sell.gross == pytest.approx(standard_sell.gross)
    assert standard_sell.cost - legacy_sell.cost == pytest.approx(
        legacy_sell.gross * 0.002
    )
    assert standard_daily[-1]["equity"] < legacy_daily[-1]["equity"]


def test_etf_baseline_uses_etf_tax_and_commission_schedule():
    with duckdb.connect() as db:
        db.execute("CREATE TABLE etf(day DATE, close DOUBLE)")
        db.execute("CREATE TABLE dividends(day DATE, payment_day DATE, amount DOUBLE)")
        db.executemany("INSERT INTO etf VALUES (?, ?)", [
            [date(2022, 8, 1), 100], [date(2022, 12, 30), 110],
        ])
        result = etf_baseline(
            db, date(2022, 8, 1), date(2022, 12, 30), 10_000_000, STOCK_STANDARD,
        )
    assert result["shares"] == 99_000
    assert result["cost"] == pytest.approx(24_007.5)
