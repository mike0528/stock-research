import json
import csv
from datetime import datetime
from pathlib import Path

import pytest

from stock_research.pit_cases import case_as_of, sync_cases


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_snapshot_replay_cutoffs_and_events(tmp_path):
    snapshot = tmp_path / "cases"
    sync_cases(EXAMPLES / "pit-availability-2022.csv", EXAMPLES / "pit-events.csv", snapshot)
    query = lambda stock, at: case_as_of(snapshot, stock, datetime.fromisoformat(at))
    assert query("1216", "2022-08-10T08:30:00+08:00")["facts"] == []
    assert len(query("1216", "2022-08-11T08:30:00+08:00")["facts"]) == 3
    assert query("6251", "2022-06-27T08:30:00+08:00")["events"] == []
    assert query("6251", "2022-06-28T08:30:00+08:00")["events"][0]["effective_date"] == "2022-08-25"
    assert len(query("6251", "2022-07-13T08:30:00+08:00")["events"]) == 1
    assert {e["event"] for e in query("6251", "2022-07-14T08:30:00+08:00")["events"]} == {
        "delisting_announced", "trading_stop", "share_conversion_1_to_1_3715",
    }
    assert [e["event"] for e in query("2456", "2021-06-30T08:30:00+08:00")["events"]] == ["trading_halt"]
    assert [e["event"] for e in query("2456", "2021-07-01T08:30:00+08:00")["events"]] == [
        "trading_halt", "trading_resume",
    ]
    with pytest.raises(ValueError, match="輸出目錄已存在"):
        sync_cases(EXAMPLES / "pit-availability-2022.csv", EXAMPLES / "pit-events.csv", snapshot)
    (snapshot / "events.csv").write_text("changed")
    with pytest.raises(ValueError, match="已變動"):
        query("1216", "2022-08-11T08:30:00+08:00")


def test_snapshot_rejects_missing_event_timezone_before_publish(tmp_path):
    events = tmp_path / "events.csv"
    events.write_text((EXAMPLES / "pit-events.csv").read_text().replace("+08:00", ""))
    output = tmp_path / "snapshot"
    with pytest.raises(ValueError, match="時區"):
        sync_cases(EXAMPLES / "pit-availability-2022.csv", events, output)
    assert not output.exists()


def test_query_is_deterministic(tmp_path):
    snapshot = tmp_path / "cases"
    sync_cases(EXAMPLES / "pit-availability-2022.csv", EXAMPLES / "pit-events.csv", snapshot)
    at = datetime.fromisoformat("2022-08-11T08:30:00+08:00")
    assert json.dumps(case_as_of(snapshot, "1216", at), sort_keys=True) == json.dumps(
        case_as_of(snapshot, "1216", at), sort_keys=True,
    )


def test_database_is_verified_before_use(tmp_path):
    snapshot = tmp_path / "cases"
    sync_cases(EXAMPLES / "pit-availability-2022.csv", EXAMPLES / "pit-events.csv", snapshot)
    with (snapshot / "facts.duckdb").open("ab") as handle:
        handle.write(b"changed")
    with pytest.raises(ValueError, match="facts.duckdb"):
        case_as_of(snapshot, "1216", datetime.fromisoformat("2022-08-11T08:30:00+08:00"))


def test_interrupted_database_write_leaves_no_published_snapshot_and_retry_succeeds(tmp_path, monkeypatch):
    import stock_research.pit_cases as module

    facts = EXAMPLES / "pit-availability-2022.csv"
    events = EXAMPLES / "pit-events.csv"
    output = tmp_path / "snapshot"
    real_write = module.write_facts

    def interrupted(db, rows):
        real_write(db, rows[:1])
        raise OSError("simulated interrupted import")

    monkeypatch.setattr(module, "write_facts", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        sync_cases(facts, events, output)
    assert not output.exists()
    monkeypatch.setattr(module, "write_facts", real_write)
    sync_cases(facts, events, output)
    at = datetime.fromisoformat("2022-08-11T08:30:00+08:00")
    assert len(case_as_of(output, "1216", at)["facts"]) == 3


def test_synthetic_late_revision_survives_snapshot_without_changing_past(tmp_path):
    """Synthetic values test mechanics, not evidence for an actual amendment."""
    with (EXAMPLES / "pit-availability-2022.csv").open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames + ["revision_id"]
        rows = list(reader)
    revised = dict(rows[0], value="123", available_at="2022-09-15T16:01:00+08:00",
                   source_record_id="synthetic-amendment", revision_id="amended")
    for row in rows:
        row["revision_id"] = "original"
    facts = tmp_path / "facts.csv"
    with facts.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        writer.writerows([*rows, revised])
    events = EXAMPLES / "pit-events.csv"
    original = tmp_path / "original"
    revised_snapshot = tmp_path / "revised"
    sync_cases(EXAMPLES / "pit-availability-2022.csv", events, original)
    sync_cases(facts, events, revised_snapshot)
    before = datetime.fromisoformat("2022-08-11T08:30:00+08:00")
    after = datetime.fromisoformat("2022-09-16T08:30:00+08:00")
    assert case_as_of(original, "1216", before)["facts"] == case_as_of(revised_snapshot, "1216", before)["facts"]
    revenue = next(f for f in case_as_of(revised_snapshot, "1216", after)["facts"]
                   if f["metric"] == "revenue_ytd")
    assert revenue["value"] == 123
    assert revenue["revision_id"] == "amended"


def test_unverified_availability_cannot_be_silently_promoted(tmp_path):
    original = (EXAMPLES / "pit-availability-2022.csv").read_text()
    facts = tmp_path / "facts.csv"
    facts.write_text(original.replace(
        ",44266245,TWD-thousand,,2026-12-06",
        ",44266245,TWD-thousand,2022-07-01T00:00:00+08:00,2026-12-06",
    ))
    output = tmp_path / "snapshot"
    with pytest.raises(ValueError, match="未核實首發時間"):
        sync_cases(facts, EXAMPLES / "pit-events.csv", output)
    assert not output.exists()


def test_fact_cannot_be_published_after_evidence_capture(tmp_path):
    original = (EXAMPLES / "pit-availability-2022.csv").read_text()
    facts = tmp_path / "facts.csv"
    facts.write_text(original.replace("2022-08-10T16:41:18+08:00", "2027-08-10T16:41:18+08:00"))
    with pytest.raises(ValueError, match="不可晚於"):
        sync_cases(facts, EXAMPLES / "pit-events.csv", tmp_path / "snapshot")
