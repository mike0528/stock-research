import csv
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import pytest

from stock_research.point_in_time import (
    FundamentalFact,
    facts_as_of,
    read_facts,
    write_facts,
)


TAIPEI = ZoneInfo("Asia/Taipei")


def fact(
    value, available_at, revision="original",
    dataset="quarterly_financial_report", metric="operating_cash_flow",
):
    return FundamentalFact(
        "1216", dataset, metric, date(2022, 6, 30), value, "TWD-thousand",
        available_at, datetime(2026, 12, 6, 12, 0, tzinfo=TAIPEI),
        "https://example.com/filing.pdf", f"filing-{revision}", revision,
    )


def test_period_end_is_not_a_publication_time_and_unknown_facts_are_excluded():
    unknown = fact(100, None)
    cutoff = datetime(2022, 7, 1, 8, 30, tzinfo=TAIPEI)
    assert facts_as_of([unknown], "1216", cutoff) == ()


def test_after_close_filing_is_not_known_at_that_morning_cutoff():
    sample = Path(__file__).resolve().parents[1] / "examples" / "pit-availability-2022.csv"
    with sample.open(encoding="utf-8", newline="") as source:
        audited = [
            row for row in csv.DictReader(source)
            if row["stock_id"] == "1216" and row["value"]
        ]
    records = [
        FundamentalFact(
            stock_id=row["stock_id"], dataset=row["dataset"], metric=row["metric"],
            period_end=date.fromisoformat(row["period_end"]), value=int(row["value"]),
            unit=row["unit"], available_at=(
                datetime.fromisoformat(row["available_at"]) if row["available_at"] else None
            ),
            captured_at=datetime.fromisoformat(row["captured_at"]),
            source_url=row["source_url"], source_record_id=row["source_record_id"],
        )
        for row in audited
    ]
    before_upload = datetime(2022, 8, 10, 8, 30, tzinfo=TAIPEI)
    next_morning = datetime(2022, 8, 11, 8, 30, tzinfo=TAIPEI)
    assert facts_as_of(records, "1216", before_upload) == ()
    assert {item.metric: item.value for item in facts_as_of(records, "1216", next_morning)} == {
        "revenue_ytd": 254_735_335,
        "net_operating_cash_flow_ytd": 23_189_357,
        "property_plant_equipment_cash_paid_ytd": 7_979_594,
    }
    assert {item.dataset for item in facts_as_of(records, "1216", next_morning)} == {
        "quarterly_financial_report",
    }


def test_as_of_selects_the_revision_known_at_the_cutoff():
    original = fact(100, datetime(2022, 8, 10, 16, 41, 18, tzinfo=TAIPEI))
    amended = fact(90, datetime(2022, 9, 15, 16, 1, 54, tzinfo=TAIPEI), "amended")
    before_amendment = datetime(2022, 9, 1, 8, 30, tzinfo=TAIPEI)
    after_amendment = datetime(2022, 9, 16, 8, 30, tzinfo=TAIPEI)
    assert facts_as_of([original, amended], "1216", before_amendment) == (original,)
    assert facts_as_of([original, amended], "1216", after_amendment) == (amended,)


def test_as_of_keeps_distinct_datasets_separate_for_the_same_metric_and_period():
    report = fact(
        254_735_335, datetime(2022, 8, 10, 16, 41, 18, tzinfo=TAIPEI),
        dataset="quarterly_financial_report", metric="revenue_ytd",
    )
    monthly = fact(
        254_734_228, datetime(2022, 8, 9, 16, 0, tzinfo=TAIPEI),
        dataset="monthly_revenue", metric="revenue_ytd",
    )
    cutoff = datetime(2022, 8, 11, 8, 30, tzinfo=TAIPEI)
    result = facts_as_of([report, monthly], "1216", cutoff)
    assert {(item.dataset, item.value) for item in result} == {
        ("quarterly_financial_report", 254_735_335),
        ("monthly_revenue", 254_734_228),
    }


def test_fact_table_round_trips_known_and_unknown_availability_without_overwriting():
    known = fact(100, datetime(2022, 8, 10, 16, 41, 18, tzinfo=TAIPEI))
    unknown_time = fact(110, None, revision="unverified")
    with duckdb.connect() as db:
        write_facts(db, [known, unknown_time])
        loaded = read_facts(db, "1216")
        assert len(loaded) == 2
        assert {item.available_at for item in loaded} == {known.available_at, None}
        assert facts_as_of(
            loaded, "1216", datetime(2022, 8, 11, 8, 30, tzinfo=TAIPEI),
        ) == (known,)


def test_fact_table_rejects_reinserting_the_same_source_revision():
    record = fact(100, datetime(2022, 8, 10, 16, 41, 18, tzinfo=TAIPEI))
    with duckdb.connect() as db:
        write_facts(db, [record])
        with pytest.raises(duckdb.ConstraintException):
            write_facts(db, [record])


def test_timezone_naive_publication_or_cutoff_is_rejected():
    with pytest.raises(ValueError, match="時區"):
        fact(100, datetime(2022, 8, 10, 16, 41, 18))
    with pytest.raises(ValueError, match="時區"):
        facts_as_of([], "1216", datetime(2022, 8, 10, 8, 30))
    with pytest.raises(ValueError, match="captured_at"):
        FundamentalFact(
            "1216", "quarterly_financial_report", "revenue_ytd", date(2022, 6, 30), 1,
            "TWD-thousand", None, datetime(2026, 12, 6, 12, 0),
            "https://example.com/filing.pdf", "filing", "original",
        )


def test_conflicting_records_at_the_same_publication_time_are_rejected():
    published = datetime(2022, 8, 10, 16, 41, 18, tzinfo=TAIPEI)
    with pytest.raises(ValueError, match="重複版本"):
        facts_as_of([fact(100, published), fact(90, published, "other")],
                    "1216", datetime(2022, 8, 11, 8, 30, tzinfo=TAIPEI))


def test_future_revision_conflict_does_not_change_an_earlier_replay():
    original = fact(100, datetime(2022, 8, 10, 16, 41, 18, tzinfo=TAIPEI))
    amended_at = datetime(2022, 9, 15, 16, 0, tzinfo=TAIPEI)
    records = [original, fact(90, amended_at, "amended"), fact(95, amended_at, "conflict")]
    cutoff = datetime(2022, 8, 11, 8, 30, tzinfo=TAIPEI)
    assert facts_as_of(records, "1216", cutoff) == (original,)
