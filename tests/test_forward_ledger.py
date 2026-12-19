import copy
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from stock_research.costs import STOCK_STANDARD
from stock_research.forward_ledger import (
    append_decision,
    append_outcome,
    pending_entries,
    read_decisions,
    read_outcomes,
    settle_outcomes,
    summarize_ledger,
)


TAIPEI = ZoneInfo("Asia/Taipei")
SHA = "a" * 64


def decision_record(prediction_id="2022-10-12-market", *, mode="fixed",
                    scenario_id="base", cost_model="stock-standard",
                    horizons=(5, 20), entry_basis="decision_session_close",
                    predictions=None):
    if predictions is None:
        predictions = [
            {"subject": "MARKET", "metric": "state", "value": "最高風險"},
            {"subject": "MARKET", "metric": "target_exposure", "value": 0.0},
            {"subject": "1216", "metric": "observation", "value": "保留觀察"},
        ]
    evaluation = {
        "entry_basis": entry_basis,
        "return_basis": "price_only",
        "cost_model": cost_model,
    }
    if cost_model is not None:
        evaluation["simulation_notional_twd"] = 1_000_000
    return {
        "prediction_id": prediction_id,
        "mode": mode,
        "scenario_id": scenario_id,
        "rule_set": "market-risk-v1",
        "rule_version": "2026-12-17",
        "decision_at": "2022-10-12T08:30:00+08:00",
        "data_cutoff": "2022-10-11T13:30:00+08:00",
        "recorded_at": "2022-10-12T08:31:00+08:00",
        "market_snapshot_sha256": SHA,
        "company_snapshot_sha256": SHA,
        "code_sha256": SHA,
        "parameters": {"lookback": 20},
        "benchmark": {
            "id": "0050_buy_hold", "kind": "market_proxy",
            "description": "0050 同期買進持有（價格報酬，未計成本）",
        },
        "horizons": list(horizons),
        "predictions": predictions,
        "evaluation": evaluation,
    }


def sessions(count=25):
    return [date(2022, 10, 12) + timedelta(days=index) for index in range(count)]


def prices(days):
    values = {
        date(2022, 10, 12): 100.0,
        days[5]: 110.0,
        days[6]: 111.0,
    }
    if len(days) > 20:
        values[days[20]] = 120.0
    return values


def benchmark(days):
    values = {
        date(2022, 10, 12): 100.0,
        days[5]: 102.0,
        days[6]: 102.5,
    }
    if len(days) > 20:
        values[days[20]] = 105.0
    return values


def test_append_and_read_decision_preserves_record_and_rejects_duplicate(tmp_path):
    path = tmp_path / "decisions.jsonl"
    record = decision_record()
    append_decision(path, record)
    assert read_decisions(path) == [record]
    with pytest.raises(ValueError, match="prediction_id 重複"):
        append_decision(path, record)


@pytest.mark.parametrize("field,value,message", [
    ("decision_at", "2022-10-12T09:00:00+08:00", "開盤前"),
    ("recorded_at", "2022-10-12T08:29:00+08:00", "不可早於"),
    ("recorded_at", "2022-10-12T08:30:00", "時區"),
    ("data_cutoff", "2022-10-12T08:31:00+08:00", "不可晚於"),
    ("market_snapshot_sha256", "not-a-hash", "SHA-256"),
])
def test_decision_validation_rejects_bad_timing_and_hashes(tmp_path, field, value, message):
    record = decision_record()
    record[field] = value
    with pytest.raises(ValueError, match=message):
        append_decision(tmp_path / "decisions.jsonl", record)


def test_manual_scenarios_are_separated_from_fixed_base(tmp_path):
    path = tmp_path / "decisions.jsonl"
    with pytest.raises(ValueError, match="scenario_id"):
        append_decision(path, decision_record(mode="fixed", scenario_id="stress"))
    with pytest.raises(ValueError, match="手動情境"):
        append_decision(path, decision_record(mode="manual", scenario_id="base"))
    manual = decision_record(
        prediction_id="manual-stress", mode="manual", scenario_id="stress-2022",
        horizons=(5,), predictions=[
            {"subject": "1216", "metric": "observation", "value": "壓力情境"},
        ],
    )
    append_decision(path, manual)
    assert len(read_decisions(path)) == 1


def test_hash_chain_detects_local_tampering(tmp_path):
    path = tmp_path / "decisions.jsonl"
    append_decision(path, decision_record())
    lines = path.read_text(encoding="utf-8").splitlines()
    entry = json.loads(lines[0])
    entry["payload"]["rule_version"] = "tampered"
    path.write_text(json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="雜湊不符"):
        read_decisions(path)


def test_settlement_lists_pending_then_appends_settled_and_unavailable(tmp_path):
    decisions = tmp_path / "decisions.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    record = decision_record(predictions=[
        {"subject": "MARKET", "metric": "state", "value": "最高風險"},
        {"subject": "1216", "metric": "observation", "value": "保留觀察"},
        {"subject": "2330", "metric": "observation", "value": "資料不足"},
    ])
    append_decision(decisions, record)
    short = sessions(10)
    as_of_short = datetime(2022, 10, 21, 18, 0, tzinfo=TAIPEI)
    appended = settle_outcomes(
        decisions, outcomes, short, {"1216": prices(short)}, benchmark(short),
        as_of_short, price_snapshot_sha256=SHA,
    )
    assert {(item["subject"], item["horizon_sessions"], item["status"])
            for item in appended} == {
        ("MARKET", 5, "settled"),
        ("1216", 5, "settled"),
        ("2330", 5, "unavailable"),
    }
    assert pending_entries(decisions, outcomes, short, as_of_short) == [
        {
            "prediction_id": record["prediction_id"], "subject": subject,
            "horizon_sessions": 20, "status": "pending",
            "start_session": "2022-10-12", "reason": "尚未累積足夠交易日",
        }
        for subject in ("MARKET", "1216", "2330")
    ]
    by_key = {
        (item["subject"], item["horizon_sessions"]): item
        for item in read_outcomes(outcomes)
    }
    market_5 = by_key[("MARKET", 5)]
    stock_5 = by_key[("1216", 5)]
    missing_5 = by_key[("2330", 5)]
    assert market_5["signal_return"] == pytest.approx(0.02)
    assert market_5["excess_return"] == pytest.approx(0.0)
    assert market_5["simulated_return"] is None
    assert stock_5["signal_return"] == pytest.approx(0.10)
    assert stock_5["benchmark_return"] == pytest.approx(0.02)
    assert stock_5["excess_return"] == pytest.approx(0.08)
    assert stock_5["simulated_return"] is not None
    assert stock_5["simulated_return"] < stock_5["signal_return"]
    assert stock_5["metadata"]["simulation_shares"] == 9000
    assert missing_5["signal_return"] is None
    assert "缺少" in missing_5["reason"]

    # Re-running before maturity is idempotent.
    assert settle_outcomes(
        decisions, outcomes, short, {"1216": prices(short)}, benchmark(short),
        as_of_short, price_snapshot_sha256=SHA,
    ) == []

    long = sessions(25)
    as_of_long = datetime(2022, 11, 5, 18, 0, tzinfo=TAIPEI)
    later = settle_outcomes(
        decisions, outcomes, long, {"1216": prices(long)}, benchmark(long),
        as_of_long, price_snapshot_sha256=SHA,
    )
    assert {(item["subject"], item["horizon_sessions"]) for item in later} == {
        ("MARKET", 20), ("1216", 20), ("2330", 20),
    }
    assert pending_entries(decisions, outcomes, long, as_of_long) == []
    summary = summarize_ledger(decisions, outcomes)
    assert summary["decisions"] == 1
    assert summary["predictions"] == 3
    assert summary["settled"] == 4
    assert summary["unavailable"] == 2


def test_settlement_next_session_basis_and_manual_isolation(tmp_path):
    decisions = tmp_path / "decisions.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    fixed = decision_record(entry_basis="next_session_close", horizons=(5,))
    manual = decision_record(
        prediction_id="manual-stress", mode="manual", scenario_id="stress-2022",
        horizons=(5,), predictions=[
            {"subject": "1216", "metric": "observation", "value": "壓力情境"},
        ],
    )
    append_decision(decisions, fixed)
    append_decision(decisions, manual)
    days = sessions(10)
    as_of = datetime(2022, 10, 21, 18, 0, tzinfo=TAIPEI)
    fixed_appended = settle_outcomes(
        decisions, outcomes, days, {"1216": prices(days)}, benchmark(days),
        as_of, price_snapshot_sha256=SHA, mode="fixed",
    )
    assert fixed_appended
    assert all(item["prediction_id"] == fixed["prediction_id"] for item in fixed_appended)
    assert {item["start_session"] for item in fixed_appended} == {"2022-10-13"}
    assert read_outcomes(outcomes) == fixed_appended
    assert summarize_ledger(decisions, outcomes, mode="fixed")["decisions"] == 1
    assert summarize_ledger(decisions, outcomes, mode="manual")["decisions"] == 1
    assert summarize_ledger(decisions, outcomes, mode="manual")["settled"] == 0

    manual_appended = settle_outcomes(
        decisions, outcomes, days, {"1216": prices(days)}, benchmark(days),
        as_of, price_snapshot_sha256=SHA, mode="manual",
    )
    assert [item["prediction_id"] for item in manual_appended] == [manual["prediction_id"]]
    assert summarize_ledger(decisions, outcomes, mode="manual")["settled"] == 1


def test_outcome_must_match_registered_basis_and_horizon(tmp_path):
    decisions = tmp_path / "decisions.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    append_decision(decisions, decision_record(horizons=(5,)))
    days = sessions(10)
    as_of = datetime(2022, 10, 21, 18, 0, tzinfo=TAIPEI)
    appended = settle_outcomes(
        decisions, outcomes, days, {"1216": prices(days)}, benchmark(days),
        as_of, price_snapshot_sha256=SHA,
    )
    record = copy.deepcopy(appended[0])
    with pytest.raises(ValueError, match="結果重複"):
        append_outcome(decisions, outcomes, record)
    wrong_basis = copy.deepcopy(record)
    wrong_basis["entry_basis"] = "next_session_close"
    with pytest.raises(ValueError, match="entry_basis"):
        append_outcome(decisions, outcomes, wrong_basis)
    wrong_horizon = copy.deepcopy(record)
    wrong_horizon["horizon_sessions"] = 20
    with pytest.raises(ValueError, match="horizons"):
        append_outcome(decisions, outcomes, wrong_horizon)
    wrong_cost = copy.deepcopy(record)
    wrong_cost["cost_basis"] = None
    with pytest.raises(ValueError, match="cost_basis"):
        append_outcome(decisions, outcomes, wrong_cost)


def test_as_of_before_close_or_future_sessions_is_rejected(tmp_path):
    decisions = tmp_path / "decisions.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    append_decision(decisions, decision_record())
    days = sessions(10)
    with pytest.raises(ValueError, match="尚未到台股收盤"):
        settle_outcomes(
            decisions, outcomes, days, {"1216": prices(days)}, benchmark(days),
            datetime(2022, 10, 21, 13, 0, tzinfo=TAIPEI),
        )
    with pytest.raises(ValueError, match="as_of 之後"):
        settle_outcomes(
            decisions, outcomes, days, {"1216": prices(days)}, benchmark(days),
            datetime(2022, 10, 20, 18, 0, tzinfo=TAIPEI),
        )
