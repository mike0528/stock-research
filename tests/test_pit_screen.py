import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import pytest

from stock_research.pit_cases import parse_events
from stock_research.pit_screen import read_listings, screen_cases, summarize_screen
from stock_research.universe import ListingRecord, listing_as_of


TAIPEI = ZoneInfo("Asia/Taipei")


@pytest.fixture
def db():
    with duckdb.connect() as connection:
        connection.execute("CREATE TABLE taiex(day DATE)")
        connection.execute("INSERT INTO taiex VALUES ('2022-08-08'), ('2022-08-09'), "
                           "('2022-08-10'), ('2022-08-11')")
        connection.execute("CREATE TABLE company_daily(stock_id VARCHAR, day DATE, turnover DOUBLE)")
        connection.execute("INSERT INTO company_daily VALUES "
                           "('1216','2022-08-08',100), ('1216','2022-08-09',200), "
                           "('1216','2022-08-10',300), ('1216','2022-08-11',999999), "
                           "('2330','2022-08-08',100)")
        yield connection


def test_named_screen_reasons_and_no_decision_day_data(db):
    known = datetime(2022, 8, 9, 17, 0, tzinfo=TAIPEI)
    listing = ListingRecord("1216", "上市", "普通股", "食品", False,
                            date(2022, 1, 1), None, known)
    sources = {("1216", date(2022, 1, 1), known): "https://example.test/source"}
    result = screen_cases(
        db, ["1216", "2330"], datetime(2022, 8, 11, 8, 30, tzinfo=TAIPEI),
        [listing], sources, lookback=3, min_turnover=150, min_ratio=1,
    )
    assert result[0]["screen_pass"]
    assert result[0]["median_turnover"] == 200
    assert result[0]["window_end"] == "2022-08-10"
    assert "未知" in result[0]["trade_status"]
    assert result[1]["reasons"] == ["決策時點缺少有效上市分類", "成交額資料缺漏"]
    assert result[1]["missing_sessions"] == ["2022-08-09", "2022-08-10"]
    summary = summarize_screen(result)
    assert summary["requested"] == 2
    assert summary["listing_known"] == 1
    assert summary["listing_eligible"] == 1
    assert summary["liquidity_complete"] == 1
    assert summary["liquidity_threshold_pass"] == 1
    assert summary["event_status_known"] == 0
    assert summary["known_stop"] == 0
    assert summary["screen_pass"] == 1
    assert summary["reason_counts"] == {
        "成交額資料缺漏": 1, "決策時點缺少有效上市分類": 1,
    }
    assert "不保證相加" in summary["note"]


def test_same_instant_in_utc_and_future_listing_is_unavailable(db):
    future = datetime(2022, 8, 11, 9, 0, tzinfo=TAIPEI)
    listing = ListingRecord("1216", "上市", "普通股", "食品", False,
                            date(2022, 1, 1), None, future)
    result = screen_cases(
        db, ["1216"], datetime.fromisoformat("2022-08-11T00:30:00+00:00"),
        [listing], {}, lookback=3, min_turnover=1, min_ratio=1,
    )
    assert result[0]["reasons"] == ["決策時點缺少有效上市分類"]


def test_reject_nonfinite_amount_and_wrong_decision_time(db):
    db.execute("UPDATE company_daily SET turnover = 'nan' WHERE day = '2022-08-10'")
    with pytest.raises(ValueError, match="成交額無效"):
        screen_cases(db, ["1216"], datetime(2022, 8, 11, 8, 30, tzinfo=TAIPEI),
                     [], {}, lookback=3, min_turnover=1, min_ratio=1)
    with pytest.raises(ValueError, match="08:30"):
        screen_cases(db, ["1216"], datetime(2022, 8, 11, 9, 0, tzinfo=TAIPEI),
                     [], {}, lookback=3, min_turnover=1, min_ratio=1)


def test_market_holiday_is_not_decision_day_and_window_skips_holidays(db):
    with pytest.raises(ValueError, match="交易日"):
        screen_cases(db, ["1216"], datetime(2022, 8, 7, 8, 30, tzinfo=TAIPEI),
                     [], {}, lookback=3, min_turnover=1, min_ratio=1)
    db.execute("INSERT INTO taiex VALUES ('2022-08-15')")
    result = screen_cases(db, ["1216"], datetime(2022, 8, 15, 8, 30, tzinfo=TAIPEI),
                          [], {}, lookback=3, min_turnover=1, min_ratio=1)
    assert result[0]["window_start"] == "2022-08-09"
    assert result[0]["window_end"] == "2022-08-11"


def test_filing_based_named_listings_are_limited_to_reviewed_decision_day():
    path = Path(__file__).resolve().parents[1] / "examples" / "pit-listings-20221012.csv"
    records, sources = read_listings(path)
    for day, expected in ((11, set()), (12, {"1216", "2330"}), (13, set())):
        active = listing_as_of(records, datetime(2022, 10, day, 8, 30, tzinfo=TAIPEI))
        assert set(active) == expected
    for listing in records:
        assert listing.available_at.date() < listing.valid_from
        assert "doc.twse.com.tw" in sources[
            (listing.stock_id, listing.valid_from, listing.available_at)
        ]


def test_real_delisting_case_and_truncated_input_preserve_prior_result():
    root = Path(__file__).resolve().parents[1]
    sample = json.loads((root / "tests" / "fixtures" / "6251-delisting-2022.json").read_text())
    records, sources = read_listings(root / "examples" / "pit-listings-6251-2022.csv")
    with duckdb.connect() as full, duckdb.connect() as truncated:
        for db in (full, truncated):
            db.execute("CREATE TABLE taiex(day DATE)")
            db.execute("CREATE TABLE company_daily(stock_id VARCHAR, day DATE, turnover DOUBLE)")
            sessions = sample["sessions"]
            observations = sample["turnover"]
            if db is truncated:
                sessions = [day for day in sessions if day <= "2022-08-12"]
                observations = [row for row in observations if row[0] < "2022-08-12"]
            db.executemany("INSERT INTO taiex VALUES (?)", [[day] for day in sessions])
            db.executemany("INSERT INTO company_daily VALUES ('6251', ?, ?)", observations)
        args = dict(lookback=20, min_turnover=10_000_000, min_ratio=0.8)
        before = datetime(2022, 8, 12, 8, 30, tzinfo=TAIPEI)
        original = screen_cases(full, ["6251"], before, records, sources, **args)
        assert original == screen_cases(truncated, ["6251"], before, records, sources, **args)
        assert original[0]["screen_pass"] and original[0]["median_turnover"] == 62_197_777
        assert "未知" in original[0]["trade_status"]
        after = screen_cases(full, ["6251"], datetime(2022, 8, 25, 8, 30, tzinfo=TAIPEI),
                             records, sources, **args)
        assert after[0]["reasons"] == ["決策時點缺少有效上市分類", "成交額資料缺漏"]
        assert len(after[0]["missing_sessions"]) == 8


def test_known_stop_excludes_even_with_sufficient_prior_liquidity():
    root = Path(__file__).resolve().parents[1]
    sample = json.loads((root / "tests" / "fixtures" / "6251-delisting-2022.json").read_text())
    records, sources = read_listings(root / "examples" / "pit-listings-6251-2022.csv")
    events = parse_events((root / "examples" / "pit-events.csv").read_bytes())
    with duckdb.connect() as db:
        db.execute("CREATE TABLE taiex(day DATE)")
        db.execute("CREATE TABLE company_daily(stock_id VARCHAR, day DATE, turnover DOUBLE)")
        db.executemany("INSERT INTO taiex VALUES (?)", [[day] for day in sample["sessions"]])
        db.executemany("INSERT INTO company_daily VALUES ('6251', ?, ?)", sample["turnover"])
        kwargs = dict(lookback=20, min_turnover=10_000_000, min_ratio=0.8,
                      events_by_stock={"6251": [event for event in events if event["stock_id"] == "6251"]},
                      facts_by_stock={"6251": [{
                          "dataset": "quarterly_financial_report", "metric": "revenue_ytd",
                          "period_end": "2022-06-30", "value": 1.0, "unit": "TWD-thousand",
                          "available_at": "2022-08-04T16:21:31+08:00",
                          "source_url": "https://example.test/filing.pdf",
                          "source_record_id": "filing", "revision_id": "original",
                      }]})
        before = screen_cases(db, ["6251"], datetime(2022, 8, 12, 8, 30, tzinfo=TAIPEI),
                              records, sources, **kwargs)[0]
        after = screen_cases(db, ["6251"], datetime(2022, 8, 15, 8, 30, tzinfo=TAIPEI),
                             records, sources, **kwargs)[0]
    assert before["screen_pass"] and "未知" in before["trade_status"]
    assert not after["screen_pass"]
    assert after["reasons"] == ["已知停止買賣或暫停交易"]
    assert after["median_turnover"] is not None
    assert after["status_evidence"]["available_at"] == "2022-07-13T09:15:00+08:00"
    summary = summarize_screen([after])
    assert summary["event_status_known"] == 1
    assert summary["known_stop"] == 1
    assert summary["screen_pass"] == 0
    assert summary["facts_known"] == 1
    assert after["facts"][0]["revision_id"] == "original"
    assert after["facts"][0]["available_at"] == "2022-08-04T16:21:31+08:00"


def test_future_announcement_does_not_exclude_earlier_decision(db):
    event = {
        "stock_id": "1216", "event": "trading_stop",
        "available_at": "2022-08-11T09:00:00+08:00",
        "effective_date": "2022-08-11",
    }
    result = screen_cases(db, ["1216"], datetime(2022, 8, 11, 8, 30, tzinfo=TAIPEI),
                          [], {}, lookback=3, min_turnover=1, min_ratio=0,
                          events_by_stock={"1216": [event]})[0]
    assert result["status_evidence"] is None
    assert "已知停止買賣或暫停交易" not in result["reasons"]
