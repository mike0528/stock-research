import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

import duckdb
import pytest

from stock_research.company_data import read_liquidity_observations
from stock_research.data import digest
from stock_research.pit_screen import screen_cases


def setup_snapshot(tmp_path, raw_rows, db):
    raw_path = tmp_path / "raw" / "2456-prices.json"
    raw_path.parent.mkdir()
    raw_path.write_text(json.dumps({"status": 200, "data": raw_rows}))
    db.execute("CREATE TABLE company_daily(stock_id VARCHAR, day DATE, turnover BIGINT)")
    db.execute("CREATE TABLE taiex(day DATE)")
    db.execute("INSERT INTO company_daily VALUES ('2456','2021-06-29',100)")
    db.execute("INSERT INTO taiex VALUES ('2021-06-29'), ('2021-06-30'), "
               "('2021-07-01'), ('2021-07-02')")
    return {
        "start": "2021-06-29", "end": "2021-07-02",
        "sources": {"raw/2456-prices.json": {"sha256": digest(raw_path.read_bytes())}},
    }


def price(day, volume, amount):
    return {"stock_id": "2456", "date": day, "Trading_Volume": volume, "Trading_money": amount}


def test_zero_volume_and_absent_row_remain_distinct(tmp_path):
    with duckdb.connect() as db:
        manifest = setup_snapshot(tmp_path, [
            price("2021-06-29", 1, 100), price("2021-06-30", 0, 0),
        ], db)
        turnovers = read_liquidity_observations(tmp_path, manifest, ["2456"], db)
        assert turnovers == {"2456": {date(2021, 6, 29): 100, date(2021, 6, 30): 0}}
        result = screen_cases(
            db, ["2456"], datetime(2021, 7, 2, 8, 30, tzinfo=ZoneInfo("Asia/Taipei")),
            [], {}, lookback=3, min_turnover=1, min_ratio=0.5, turnovers_by_stock=turnovers,
        )[0]
        assert result["zero_turnover_sessions"] == ["2021-06-30"]
        assert result["missing_sessions"] == ["2021-07-01"]
        assert result["traded_session_ratio"] is None
        assert "成交額資料缺漏" in result["reasons"]


def test_complete_window_counts_zero_as_nontraded(tmp_path):
    with duckdb.connect() as db:
        manifest = setup_snapshot(tmp_path, [
            price("2021-06-29", 1, 100), price("2021-06-30", 0, 0),
        ], db)
        turnovers = read_liquidity_observations(tmp_path, manifest, ["2456"], db)
        result = screen_cases(
            db, ["2456"], datetime(2021, 7, 1, 8, 30, tzinfo=ZoneInfo("Asia/Taipei")),
            [], {}, lookback=2, min_turnover=1, min_ratio=0.75, turnovers_by_stock=turnovers,
        )[0]
        assert result["missing_sessions"] == []
        assert result["traded_session_ratio"] == 0.5
        assert result["median_turnover"] == 50
        assert "有成交日比例不足" in result["reasons"]


def test_decision_day_and_future_zero_observations_are_not_used(tmp_path):
    with duckdb.connect() as db:
        manifest = setup_snapshot(tmp_path, [
            price("2021-06-29", 1, 100), price("2021-06-30", 0, 0),
            price("2021-07-01", 0, 0), price("2021-07-02", 0, 0),
        ], db)
        turnovers = read_liquidity_observations(tmp_path, manifest, ["2456"], db)
        before = screen_cases(
            db, ["2456"], datetime(2021, 7, 1, 8, 30, tzinfo=ZoneInfo("Asia/Taipei")),
            [], {}, lookback=2, min_turnover=1, min_ratio=0.5, turnovers_by_stock=turnovers,
        )
        restricted = {"2456": {day: value for day, value in turnovers["2456"].items()
                                if day < date(2021, 7, 1)}}
        assert before == screen_cases(
            db, ["2456"], datetime(2021, 7, 1, 8, 30, tzinfo=ZoneInfo("Asia/Taipei")),
            [], {}, lookback=2, min_turnover=1, min_ratio=0.5, turnovers_by_stock=restricted,
        )


@pytest.mark.parametrize("volume,amount", [(0, 1), (1, 0), (-1, 0)])
def test_inconsistent_zero_rows_rejected(tmp_path, volume, amount):
    with duckdb.connect() as db:
        manifest = setup_snapshot(tmp_path, [
            price("2021-06-29", 1, 100), price("2021-06-30", volume, amount),
        ], db)
        with pytest.raises(ValueError, match="不一致"):
            read_liquidity_observations(tmp_path, manifest, ["2456"], db)


def test_tampered_raw_file_or_normalized_disagreement_is_rejected(tmp_path):
    with duckdb.connect() as db:
        manifest = setup_snapshot(tmp_path, [price("2021-06-29", 1, 101)], db)
        with pytest.raises(ValueError, match="與快照不一致"):
            read_liquidity_observations(tmp_path, manifest, ["2456"], db)
        (tmp_path / "raw" / "2456-prices.json").write_text("{}")
        with pytest.raises(ValueError, match="原始檔已變動"):
            read_liquidity_observations(tmp_path, manifest, ["2456"], db)
