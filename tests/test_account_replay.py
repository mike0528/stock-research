import json
from datetime import date
from pathlib import Path

import duckdb

from stock_research.account_replay import read_orders, replay_orders
from stock_research.company_data import read_company_actions
from stock_research.data import digest
from stock_research.pit_cases import sync_cases


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def test_read_orders_validates_rows(tmp_path):
    path = tmp_path / "orders.csv"
    path.write_text(
        "day,stock_id,side,shares,price\n"
        "2022-10-12,1216,BUY,1000,65.8\n"
        "2022-10-13,1216,SELL,1000,66.0\n",
        encoding="utf-8",
    )
    orders = read_orders(path)
    assert orders[0] == {
        "day": date(2022, 10, 12), "stock_id": "1216", "side": "BUY",
        "shares": 1000, "price": 65.8,
    }
    path.write_text("day,stock_id,side,shares,price\n2022-10-12,1216,HOLD,1000,65.8\n",
                    encoding="utf-8")
    try:
        read_orders(path)
    except ValueError:
        pass
    else:
        raise AssertionError("無效方向應被拒絕")


def test_replay_uses_prior_turnover_and_known_stop_event():
    with duckdb.connect() as db:
        db.execute("CREATE TABLE taiex(day DATE)")
        db.execute("CREATE TABLE company_daily(stock_id VARCHAR, day DATE, close DOUBLE)")
        db.executemany("INSERT INTO taiex VALUES (?)", [
            ["2022-08-08"], ["2022-08-09"], ["2022-08-10"],
        ])
        db.executemany("INSERT INTO company_daily VALUES ('1216', ?, 100)", [
            ["2022-08-08"], ["2022-08-09"], ["2022-08-10"],
        ])
        orders = [
            {"day": date(2022, 8, 9), "stock_id": "1216", "side": "BUY",
             "shares": 2000, "price": 100.0},
            {"day": date(2022, 8, 10), "stock_id": "1216", "side": "BUY",
             "shares": 1000, "price": 100.0},
        ]
        turnovers = {"1216": {date(2022, 8, 8): 100_000_000}}
        events = {(date(2022, 8, 10), "1216"): [{
            "stock_id": "1216", "event": "trading_stop", "effective_date": "2022-08-10",
            "available_at": "2022-08-09T18:00:00+08:00",
        }]}
        account, daily = replay_orders(
            db, orders, [date(2022, 8, 8), date(2022, 8, 9), date(2022, 8, 10)],
            turnovers, initial_cash=1_000_000, lookback=1, fraction=0.01,
            events_by_order=events,
        )
    assert account.fills[0].shares == 2000
    assert account.fills[0].status == "成交"
    assert account.fills[1].shares == 0
    assert account.fills[1].status == "已知停止買賣或暫停交易"
    assert account.positions == {"1216": 2000}
    assert daily[-1]["equity"] == account.cash + 2000 * 100


def test_reviewed_conversion_updates_positions_without_cash_or_trade(tmp_path):
    cases = tmp_path / "cases"
    sync_cases(EXAMPLES / "pit-availability-2022.csv", EXAMPLES / "pit-events.csv", cases)
    with duckdb.connect() as db:
        db.execute("CREATE TABLE taiex(day DATE)")
        db.execute("CREATE TABLE company_daily(stock_id VARCHAR, day DATE, close DOUBLE)")
        days = [date(2022, 8, 25), date(2022, 8, 26)]
        db.executemany("INSERT INTO taiex VALUES (?)", [[day] for day in days])
        db.executemany("INSERT INTO company_daily VALUES ('3715', ?, 30)", [[day] for day in days])
        account, daily = replay_orders(
            db, [], days, {}, initial_cash=1000, lookback=1, fraction=0.01,
            cases=cases, initial_positions={"6251": 1000},
        )
    assert account.cash == 1000
    assert account.positions == {"3715": 1000}
    assert account.fills == []
    assert len(account.actions) == 1
    assert account.actions[0]["to_stock_id"] == "3715"
    assert account.actions[0]["source_record_id"] == "6251-moneydj-20220713-conversion"
    assert daily[0]["positions"] == {"3715": 1000}
    assert daily[1]["actions"] == []


def test_company_actions_map_closed_ex_date_to_next_session(tmp_path):
    snapshot = tmp_path / "companies"
    (snapshot / "raw").mkdir(parents=True)
    payloads = {
        "prices": {"status": 200, "data": []},
        "dividends": {"status": 200, "data": [{
            "date": "2023-08-03", "stock_id": "1216", "stock_or_cache_dividend": "除息",
            "stock_and_cache_dividend": 3.15, "reference_price": 73.05,
        }]},
        "splits": {"status": 200, "data": []},
        "reductions": {"status": 200, "data": []},
    }
    sources = {}
    for name, payload in payloads.items():
        path = snapshot / "raw" / f"1216-{name}.json"
        content = json.dumps(payload).encode()
        path.write_bytes(content)
        sources[path.relative_to(snapshot).as_posix()] = {"sha256": digest(content)}
    (snapshot / "manifest.json").write_text(json.dumps({
        "schema": 1, "start": "2023-08-01", "end": "2023-08-07", "sources": sources,
    }))
    manifest = json.loads((snapshot / "manifest.json").read_text())
    sessions = [date(2023, 8, 2), date(2023, 8, 4), date(2023, 8, 7)]
    actions = read_company_actions(snapshot, manifest, ["1216"], sessions)
    assert actions["1216"]["dividends"] == {date(2023, 8, 4): 3.15}


def test_company_actions_from_snapshot_become_receivables(tmp_path):
    snapshot = tmp_path / "companies"
    (snapshot / "raw").mkdir(parents=True)
    payloads = {
        "prices": {"status": 200, "data": []},
        "dividends": {"status": 200, "data": [{
            "date": "2022-08-04", "stock_id": "1216", "stock_or_cache_dividend": "息",
            "stock_and_cache_dividend": 2.7, "reference_price": 65.8,
        }]},
        "splits": {"status": 200, "data": []},
        "reductions": {"status": 200, "data": []},
    }
    sources = {}
    for name, payload in payloads.items():
        path = snapshot / "raw" / f"1216-{name}.json"
        content = json.dumps(payload).encode()
        path.write_bytes(content)
        sources[path.relative_to(snapshot).as_posix()] = {"sha256": digest(content)}
    (snapshot / "manifest.json").write_text(json.dumps({
        "schema": 1, "start": "2022-08-01", "end": "2022-08-05", "sources": sources,
    }))
    manifest = json.loads((snapshot / "manifest.json").read_text())
    actions = read_company_actions(snapshot, manifest, ["1216"])
    assert actions["1216"]["dividends"] == {date(2022, 8, 4): 2.7}
    with duckdb.connect() as db:
        db.execute("CREATE TABLE taiex(day DATE)")
        db.execute("CREATE TABLE company_daily(stock_id VARCHAR, day DATE, close DOUBLE)")
        days = [date(2022, 8, 4), date(2022, 8, 5)]
        db.executemany("INSERT INTO taiex VALUES (?)", [[day] for day in days])
        db.executemany("INSERT INTO company_daily VALUES ('1216', ?, 65.8)", [[day] for day in days])
        account, daily = replay_orders(
            db, [], days, {}, initial_cash=1000, lookback=1, fraction=0.01,
            initial_positions={"1216": 1000}, company_actions=actions,
        )
    assert account.cash == 1000
    assert account.receivables[0]["amount"] == 2700
    assert daily[0]["equity"] == 1000 + 2700 + 1000 * 65.8
    assert len(daily[0]["receivables"]) == 1
    assert len(daily[1]["receivables"]) == 1


def test_delisted_holding_uses_last_known_close_for_valuation(tmp_path):
    cases = tmp_path / "cases"
    sync_cases(EXAMPLES / "pit-availability-2022.csv", EXAMPLES / "pit-events.csv", cases)
    with duckdb.connect() as db:
        db.execute("CREATE TABLE taiex(day DATE)")
        db.execute("CREATE TABLE company_daily(stock_id VARCHAR, day DATE, close DOUBLE)")
        days = [date(2022, 8, 24), date(2022, 8, 25), date(2022, 8, 26)]
        db.executemany("INSERT INTO taiex VALUES (?)", [[day] for day in days])
        db.execute("INSERT INTO company_daily VALUES ('6251','2022-08-12',20.3)")
        db.executemany("INSERT INTO company_daily VALUES ('3715', ?, 30)", [
            ["2022-08-25"], ["2022-08-26"],
        ])
        account, daily = replay_orders(
            db, [], days, {}, initial_cash=1000, lookback=1, fraction=0.01,
            cases=cases, initial_positions={"6251": 1000},
        )
    assert daily[0]["stale_price_positions"] == ["6251"]
    assert daily[0]["equity"] == 1000 + 1000 * 20.3
    assert daily[0]["actions"] == []
    assert daily[1]["positions"] == {"3715": 1000}


