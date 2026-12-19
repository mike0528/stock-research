import json
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from stock_research.data import SCHEMAS, TAIPEI, digest, read_snapshot
from stock_research.market import RiskState, market_days, raw_pressures, stress_labels


def test_foreign_close_is_joined_at_taipei_cutoff_instead_of_by_same_date():
    with duckdb.connect(config={"TimeZone": "UTC"}) as db:
        for table, schema in SCHEMAS.items():
            db.execute(f"CREATE TABLE {table} ({schema})")
        for day, close in (("2020-03-06", 100), ("2020-03-09", 90), ("2020-03-10", 1)):
            db.execute("INSERT INTO taiex VALUES (?, ?, ?, ?, ?)", [day, close, close, close, close])
            db.execute("INSERT INTO taiex_total_return VALUES (?, ?)", [day, close])
        for day, close in (("2020-03-05", 91), ("2020-03-06", 100),
                           ("2020-03-09", 80), ("2020-03-10", 1)):
            db.execute("INSERT INTO sox VALUES (?, ?)", [day, close])
        _, monday, tuesday = market_days(db)
    assert monday.sox_day == date(2020, 3, 6)
    assert monday.sox_available_at.astimezone(TAIPEI).hour == 5  # 美東標準時間
    assert tuesday.sox_day == date(2020, 3, 9)
    assert tuesday.sox_available_at.astimezone(TAIPEI).hour == 4  # 美東夏令時間
    assert tuesday.previous_close == 90
    assert tuesday.sox_close == 80


def test_cross_market_holidays_use_last_available_close_and_do_not_duplicate_return():
    # 2022-11-24 is US Thanksgiving; TW market remains open.
    with duckdb.connect(config={"TimeZone": "UTC"}) as db:
        for table, schema in SCHEMAS.items():
            db.execute(f"CREATE TABLE {table} ({schema})")
        for day in ("2022-11-23", "2022-11-24", "2022-11-25", "2022-11-28"):
            db.execute("INSERT INTO taiex VALUES (?, 100, 100, 100, 100)", [day])
            db.execute("INSERT INTO taiex_total_return VALUES (?, 100)", [day])
        for day, close in (("2022-11-22", 100), ("2022-11-23", 110),
                           ("2022-11-25", 121), ("2022-11-28", 999)):
            db.execute("INSERT INTO sox VALUES (?, ?)", [day, close])
        wednesday, thursday, friday, monday = market_days(db)
    assert wednesday.sox_day == date(2022, 11, 22)
    assert thursday.sox_day == date(2022, 11, 23)
    assert friday.sox_day == date(2022, 11, 23)
    assert friday.new_sox_return is None
    assert monday.sox_day == date(2022, 11, 25)
    assert monday.new_sox_return == pytest.approx(0.10)


def test_real_snapshot_excerpt_replays_us_holiday_through_snapshot_reader(tmp_path):
    path = Path(__file__).parent / "fixtures" / "holiday-market-2022.json"
    sample = json.loads(path.read_text())
    tables = {}
    with duckdb.connect() as db:
        for name, schema in SCHEMAS.items():
            db.execute(f"CREATE TABLE {name} ({schema})")
            for row in sample.get(name, []):
                db.execute(f"INSERT INTO {name} VALUES ({', '.join('?' for _ in row)})", row)
            file = tmp_path / f"{name}.parquet"
            db.table(name).write_parquet(str(file))
            tables[name] = {"sha256": digest(file.read_bytes())}
    (tmp_path / "manifest.json").write_text(json.dumps({"schema": 1, "tables": tables}))
    with duckdb.connect(config={"TimeZone": "UTC"}) as db:
        read_snapshot(tmp_path, db)
        by_day = {item.day: item for item in market_days(db)}
    friday = by_day[date(2022, 11, 25)]
    monday = by_day[date(2022, 11, 28)]
    assert friday.sox_day == date(2022, 11, 23)
    assert friday.sox_close == 2786.42
    assert friday.new_sox_return is None
    assert monday.sox_day == date(2022, 11, 25)
    assert monday.new_sox_return == pytest.approx(2751.27 / 2786.42 - 1)


def test_external_shock_only_escalates_with_local_confirmation():
    row = SimpleNamespace(
        market_drawdown=-0.05, market_below_ma=True, market_below_long_ma=True,
        fresh_sox=True, sox_five_day=-0.08, sox_drawdown=-0.31,
    )
    assert raw_pressures(row) == (0, 1, 2)
    row.market_drawdown = -0.07
    assert raw_pressures(row) == (1, 2, 2)
    row.market_drawdown = -0.02
    assert raw_pressures(row) == (0, 0, 2)
    row.market_drawdown = -0.16
    row.fresh_sox = False
    assert raw_pressures(row) == (2, None, None)


def test_severe_exit_has_separate_recovery_and_missing_data_resets_confirmation():
    risk = RiskState()
    inputs = [1, 2, 0, 0, None, 0, 0, 0, 1, 0, 0, 0]
    assert [risk.step(pressure) for pressure in inputs] == [
        "升溫", "最高風險", "最高風險", "最高風險", None,
        "最高風險", "最高風險", "修復", "修復", "修復", "修復", "常態",
    ]


def test_labels_exclude_the_window_after_the_evaluation_boundary():
    start = date(2020, 1, 1)
    rows = [SimpleNamespace(
        day=start + timedelta(days=index),
        total_return_close=90 if index == 10 else 100,
    ) for index in range(30)]
    assert stress_labels(rows, rows[19].day) == {}
    assert stress_labels(rows, rows[20].day) == {rows[1].day: rows[10].day}
