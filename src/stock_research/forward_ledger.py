"""Append-only forward prediction ledger; small-sample implementation.

Decisions are written before the Taipei market opens and are never rewritten.
Terminal outcomes are appended separately; pending horizons are derived from the
available trading sessions rather than stored as mutable rows. The hash chain
detects local edits, not backdating: timestamps remain self-declared evidence.
"""

import hashlib
import json
import re
from datetime import date, datetime, time
from math import isfinite
from pathlib import Path
from zoneinfo import ZoneInfo

from .account import Account
from .company_data import stock_code
from .costs import cost_model


TAIPEI = ZoneInfo("Asia/Taipei")
TAIPEI_OPEN = time(9, 0)
TAIPEI_CLOSE = time(13, 30)
GENESIS = "0" * 64
HORIZONS = (5, 20, 60)
MODES = ("fixed", "manual")
ENTRY_BASES = ("decision_session_close", "next_session_close")
RETURN_BASES = ("price_only", "total_return")
TERMINAL_STATUSES = ("settled", "unavailable")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _canonical(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")


def _entry_hash(payload, previous_sha256):
    return hashlib.sha256(_canonical({
        "payload": payload, "previous_sha256": previous_sha256,
    })).hexdigest()


def _read_entries(path):
    path = Path(path)
    if not path.exists():
        return [], GENESIS
    content = path.read_text(encoding="utf-8")
    if not content:
        return [], GENESIS
    if not content.endswith("\n"):
        raise ValueError("帳本結尾缺少換行，拒絕讀取不完整紀錄")
    payloads, previous = [], GENESIS
    for number, line in enumerate(content.splitlines(), 1):
        if not line.strip():
            raise ValueError(f"帳本第 {number} 行為空")
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"帳本第 {number} 行不是有效 JSON") from exc
        if not isinstance(entry, dict) or set(entry) != {
            "payload", "previous_sha256", "entry_sha256",
        }:
            raise ValueError(f"帳本第 {number} 行結構無效")
        if entry["previous_sha256"] != previous:
            raise ValueError(f"帳本第 {number} 行雜湊鏈中斷")
        if entry["entry_sha256"] != _entry_hash(entry["payload"], previous):
            raise ValueError(f"帳本第 {number} 行內容與雜湊不符")
        payloads.append(entry["payload"])
        previous = entry["entry_sha256"]
    return payloads, previous


def _append_entry(path, payload):
    path = Path(path)
    _, previous = _read_entries(path)
    entry = {
        "payload": payload,
        "previous_sha256": previous,
        "entry_sha256": _entry_hash(payload, previous),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(_canonical(entry).decode("utf-8") + "\n")
    return payload


def _aware(value):
    return isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None


def _parse_aware(value, field):
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"{field} 不是有效 ISO 時間") from exc
    else:
        raise ValueError(f"{field} 必須是含時區時間")
    if not _aware(parsed):
        raise ValueError(f"{field} 必須包含時區")
    return parsed


def _check_premarket(value, field):
    parsed = _parse_aware(value, field)
    if parsed.astimezone(TAIPEI).time() >= TAIPEI_OPEN:
        raise ValueError(f"{field} 必須在台股開盤前（09:00 前）")
    return parsed


def _sha(value, field, *, optional=False):
    if value is None and optional:
        return
    if not isinstance(value, str) or not SHA256_RE.fullmatch(value):
        raise ValueError(f"{field} 必須是 64 位小寫十六進位 SHA-256")


def _subject(value):
    if not isinstance(value, str) or not value:
        raise ValueError("主體不可為空")
    if value == "MARKET":
        return value
    return stock_code(value)


def _finite(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{field} 必須是有限數")
    return float(value)


def validate_decision(record):
    if not isinstance(record, dict):
        raise ValueError("決策紀錄必須是物件")
    required = {
        "prediction_id", "mode", "scenario_id", "rule_set", "rule_version",
        "decision_at", "data_cutoff", "recorded_at", "market_snapshot_sha256",
        "company_snapshot_sha256", "code_sha256", "parameters", "benchmark",
        "horizons", "predictions", "evaluation",
    }
    missing = required - set(record)
    if missing:
        raise ValueError(f"決策紀錄缺少欄位：{sorted(missing)}")
    if not isinstance(record["prediction_id"], str) or not record["prediction_id"].strip():
        raise ValueError("prediction_id 不可為空")
    if record["mode"] not in MODES:
        raise ValueError("mode 須為 fixed 或 manual")
    scenario = record["scenario_id"]
    if not isinstance(scenario, str) or not scenario.strip():
        raise ValueError("scenario_id 不可為空")
    if record["mode"] == "fixed" and scenario != "base":
        raise ValueError("固定規則的 scenario_id 必須是 base")
    if record["mode"] == "manual" and scenario == "base":
        raise ValueError("手動情境須使用非 base 的 scenario_id，不可混入固定規則")
    for field in ("rule_set", "rule_version"):
        if not isinstance(record[field], str) or not record[field].strip():
            raise ValueError(f"{field} 不可為空")
    decision_at = _check_premarket(record["decision_at"], "decision_at")
    cutoff = _parse_aware(record["data_cutoff"], "data_cutoff")
    recorded = _check_premarket(record["recorded_at"], "recorded_at")
    if cutoff > decision_at:
        raise ValueError("data_cutoff 不可晚於 decision_at")
    if recorded < decision_at:
        raise ValueError("recorded_at 不可早於 decision_at")
    if recorded.astimezone(TAIPEI).date() != decision_at.astimezone(TAIPEI).date():
        raise ValueError("recorded_at 必須與 decision_at 同一台北日")
    _sha(record["market_snapshot_sha256"], "market_snapshot_sha256")
    _sha(record["company_snapshot_sha256"], "company_snapshot_sha256", optional=True)
    _sha(record["code_sha256"], "code_sha256")
    if not isinstance(record["parameters"], dict):
        raise ValueError("parameters 必須是物件")
    benchmark = record["benchmark"]
    if not isinstance(benchmark, dict):
        raise ValueError("benchmark 必須是物件")
    for field in ("id", "kind", "description"):
        if not isinstance(benchmark.get(field), str) or not benchmark[field].strip():
            raise ValueError(f"benchmark.{field} 不可為空")
    horizons = record["horizons"]
    if (not isinstance(horizons, list) or not horizons
            or any(isinstance(item, bool) or not isinstance(item, int) for item in horizons)
            or any(item not in HORIZONS for item in horizons)
            or horizons != sorted(set(horizons))):
        raise ValueError("horizons 必須是 5／20／60 的遞增不重複清單")
    predictions = record["predictions"]
    if not isinstance(predictions, list) or not predictions:
        raise ValueError("predictions 不可為空")
    seen = set()
    for prediction in predictions:
        if not isinstance(prediction, dict):
            raise ValueError("prediction 必須是物件")
        for field in ("subject", "metric"):
            if not isinstance(prediction.get(field), str) or not prediction[field].strip():
                raise ValueError(f"prediction.{field} 不可為空")
        if "value" not in prediction:
            raise ValueError("prediction 缺少 value")
        subject = _subject(prediction["subject"])
        key = (subject, prediction["metric"])
        if key in seen:
            raise ValueError(f"同一決策的重複預測：{key}")
        seen.add(key)
        if prediction.get("score") is not None:
            _finite(prediction["score"], "prediction.score")
        if prediction.get("rank") is not None:
            rank = prediction["rank"]
            if isinstance(rank, bool) or not isinstance(rank, int) or rank < 1:
                raise ValueError("prediction.rank 必須是正整數")
    evaluation = record["evaluation"]
    if not isinstance(evaluation, dict):
        raise ValueError("evaluation 必須是物件")
    if evaluation.get("entry_basis") not in ENTRY_BASES:
        raise ValueError("entry_basis 無效")
    if evaluation.get("return_basis") not in RETURN_BASES:
        raise ValueError("return_basis 無效")
    if "cost_model" not in evaluation:
        raise ValueError("evaluation 缺少 cost_model")
    if evaluation["cost_model"] is not None:
        if not isinstance(evaluation["cost_model"], str):
            raise ValueError("evaluation.cost_model 必須是模型名稱或 null")
        cost_model(evaluation["cost_model"])
        notional = evaluation.get("simulation_notional_twd")
        if notional is None:
            raise ValueError("有 cost_model 時須提供 simulation_notional_twd")
        if _finite(notional, "simulation_notional_twd") <= 0:
            raise ValueError("simulation_notional_twd 必須大於零")
    return record


def read_decisions(path):
    payloads, _ = _read_entries(path)
    seen = set()
    for record in payloads:
        validate_decision(record)
        if record["prediction_id"] in seen:
            raise ValueError(f"prediction_id 重複：{record['prediction_id']}")
        seen.add(record["prediction_id"])
    return payloads


def append_decision(path, record):
    validate_decision(record)
    existing = read_decisions(path)
    if any(item["prediction_id"] == record["prediction_id"] for item in existing):
        raise ValueError(f"prediction_id 重複：{record['prediction_id']}")
    return _append_entry(path, record)


def _optional_date(value, field):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} 必須是日期字串或 null")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} 不是有效日期") from exc
    return value


def validate_outcome(record):
    if not isinstance(record, dict):
        raise ValueError("結果紀錄必須是物件")
    required = {
        "prediction_id", "subject", "horizon_sessions", "status", "settled_at",
        "entry_basis", "return_basis", "cost_basis", "start_session", "end_session",
        "signal_return", "benchmark_return", "excess_return", "simulated_return",
        "reason", "price_snapshot_sha256", "metadata",
    }
    missing = required - set(record)
    if missing:
        raise ValueError(f"結果紀錄缺少欄位：{sorted(missing)}")
    if not isinstance(record["prediction_id"], str) or not record["prediction_id"].strip():
        raise ValueError("prediction_id 不可為空")
    _subject(record["subject"])
    horizon = record["horizon_sessions"]
    if isinstance(horizon, bool) or horizon not in HORIZONS:
        raise ValueError("horizon_sessions 須為 5、20 或 60")
    if record["status"] not in TERMINAL_STATUSES:
        raise ValueError("結果表只追加 terminal 狀態（settled 或 unavailable）")
    settled_at = _parse_aware(record["settled_at"], "settled_at")
    if record["entry_basis"] not in ENTRY_BASES:
        raise ValueError("entry_basis 無效")
    if record["return_basis"] not in RETURN_BASES:
        raise ValueError("return_basis 無效")
    if record["cost_basis"] is not None:
        if not isinstance(record["cost_basis"], dict):
            raise ValueError("cost_basis 必須是成本模型紀錄或 null")
        for field in ("name", "commission_rate", "min_fee", "sell_tax_rate", "slippage_rate"):
            if field not in record["cost_basis"]:
                raise ValueError(f"cost_basis 缺少 {field}")
    start = _optional_date(record["start_session"], "start_session")
    end = _optional_date(record["end_session"], "end_session")
    if start and end and start > end:
        raise ValueError("start_session 不可晚於 end_session")
    if end and settled_at.astimezone(TAIPEI).date().isoformat() < end:
        raise ValueError("settled_at 不可早於 end_session")
    returns = ("signal_return", "benchmark_return", "excess_return", "simulated_return")
    if record["status"] == "settled":
        if not start or not end:
            raise ValueError("settled 結果須有 start_session 與 end_session")
        for field in ("signal_return", "benchmark_return", "excess_return"):
            _finite(record[field], field)
        if record["simulated_return"] is not None:
            _finite(record["simulated_return"], "simulated_return")
        if record["reason"] is not None and not isinstance(record["reason"], str):
            raise ValueError("reason 必須是字串或 null")
    else:
        if any(record[field] is not None for field in returns):
            raise ValueError("unavailable 結果不可填報酬")
        if not isinstance(record["reason"], str) or not record["reason"].strip():
            raise ValueError("unavailable 結果須說明原因")
    _sha(record["price_snapshot_sha256"], "price_snapshot_sha256", optional=True)
    if not isinstance(record["metadata"], dict):
        raise ValueError("metadata 必須是物件")
    return record


def _outcome_key(record):
    return (
        record["prediction_id"], record["subject"], record["horizon_sessions"],
    )


def read_outcomes(path):
    payloads, _ = _read_entries(path)
    seen = set()
    for record in payloads:
        validate_outcome(record)
        key = _outcome_key(record)
        if key in seen:
            raise ValueError(f"結果重複：{key}")
        seen.add(key)
    return payloads


def append_outcome(decisions_path, outcomes_path, record):
    validate_outcome(record)
    decisions = {item["prediction_id"]: item for item in read_decisions(decisions_path)}
    decision = decisions.get(record["prediction_id"])
    if decision is None:
        raise ValueError(f"找不到對應決策：{record['prediction_id']}")
    subjects = {item["subject"] for item in decision["predictions"]}
    if record["subject"] not in subjects:
        raise ValueError("結果主體不在該決策的預測清單中")
    if record["horizon_sessions"] not in decision["horizons"]:
        raise ValueError("結果期限不在該決策登記的 horizons 中")
    evaluation = decision["evaluation"]
    if record["entry_basis"] != evaluation["entry_basis"]:
        raise ValueError("entry_basis 與決策登記不一致")
    if record["return_basis"] != evaluation["return_basis"]:
        raise ValueError("return_basis 與決策登記不一致")
    expected_cost = (
        cost_model(evaluation["cost_model"]).record
        if evaluation["cost_model"] is not None else None
    )
    if record["cost_basis"] != expected_cost:
        raise ValueError("cost_basis 與決策登記不一致")
    recorded_at = _parse_aware(decision["recorded_at"], "recorded_at")
    if _parse_aware(record["settled_at"], "settled_at") < recorded_at:
        raise ValueError("結果時間不可早於決策紀錄時間")
    existing = read_outcomes(outcomes_path)
    if any(_outcome_key(item) == _outcome_key(record) for item in existing):
        raise ValueError(f"結果重複：{_outcome_key(record)}")
    return _append_entry(outcomes_path, record)


def _validated_sessions(sessions, as_of):
    parsed = []
    for day in sessions:
        if isinstance(day, datetime) or not isinstance(day, date):
            raise ValueError("sessions 必須是 date 清單")
        parsed.append(day)
    if parsed != sorted(set(parsed)):
        raise ValueError("sessions 必須遞增且不重複")
    local_as_of = as_of.astimezone(TAIPEI)
    for day in parsed:
        if day > local_as_of.date():
            raise ValueError("sessions 含 as_of 之後的交易日")
        if day == local_as_of.date() and local_as_of.time() < TAIPEI_CLOSE:
            raise ValueError("as_of 尚未到台股收盤，當日收盤價不可用")
    return parsed


def _price(series, day):
    if not series:
        return None
    value = series.get(day)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not isfinite(value) or value <= 0:
        return None
    return float(value)


def _start_index(decision, sessions):
    decision_day = _parse_aware(
        decision["decision_at"], "decision_at",
    ).astimezone(TAIPEI).date()
    entry_basis = decision["evaluation"]["entry_basis"]
    if entry_basis == "decision_session_close":
        return next((index for index, day in enumerate(sessions) if day >= decision_day), None)
    return next((index for index, day in enumerate(sessions) if day > decision_day), None)


def _simulate_stock_return(subject, start_day, end_day, start_price, end_price,
                           schedule, notional):
    account = Account(notional, costs=schedule)
    # Request more than cash can buy; Account caps to affordable whole lots.
    buy = account.trade(str(start_day), subject, "BUY", 1_000_000_000, start_price, 1e18)
    if buy.shares <= 0:
        return None, {
            "simulation_notional_twd": notional,
            "simulation_note": "notional 不足一張，未計算模擬成交",
        }
    sell = account.trade(str(end_day), subject, "SELL", buy.shares, end_price, 1e18)
    if sell.shares != buy.shares:
        return None, {
            "simulation_notional_twd": notional,
            "simulation_note": "模擬賣出未全數成交",
        }
    return account.cash / notional - 1, {
        "simulation_notional_twd": notional,
        "simulation_shares": buy.shares,
        "simulation_buy_cost": buy.cost,
        "simulation_sell_cost": sell.cost,
        "simulation_liquidity": "unlimited_assumption",
    }


def settle_outcomes(decisions_path, outcomes_path, sessions, price_series,
                    benchmark_series, as_of, *, price_snapshot_sha256=None, mode="fixed"):
    """Append settled/unavailable outcomes; insufficient horizons stay pending."""
    if mode not in MODES:
        raise ValueError("mode 須為 fixed 或 manual")
    as_of_at = _parse_aware(as_of, "as_of")
    sessions = _validated_sessions(sessions, as_of_at)
    decisions = [
        item for item in read_decisions(decisions_path)
        if item["mode"] == mode
    ]
    existing = {_outcome_key(item) for item in read_outcomes(outcomes_path)}
    appended = []
    for decision in decisions:
        if _parse_aware(decision["recorded_at"], "recorded_at") > as_of_at:
            continue
        start_index = _start_index(decision, sessions)
        if start_index is None:
            continue
        evaluation = decision["evaluation"]
        cost_name = evaluation["cost_model"]
        schedule = cost_model(cost_name) if cost_name is not None else None
        cost_basis = schedule.record if schedule is not None else None
        for prediction in decision["predictions"]:
            subject = prediction["subject"]
            for horizon in decision["horizons"]:
                key = (decision["prediction_id"], subject, horizon)
                if key in existing:
                    continue
                end_index = start_index + horizon
                if end_index >= len(sessions):
                    continue
                start_day, end_day = sessions[start_index], sessions[end_index]
                subject_series = benchmark_series if subject == "MARKET" else price_series.get(subject)
                start_price = _price(subject_series, start_day)
                end_price = _price(subject_series, end_day)
                benchmark_start = _price(benchmark_series, start_day)
                benchmark_end = _price(benchmark_series, end_day)
                if any(value is None for value in (
                    start_price, end_price, benchmark_start, benchmark_end,
                )):
                    record = {
                        "prediction_id": decision["prediction_id"],
                        "subject": subject,
                        "horizon_sessions": horizon,
                        "status": "unavailable",
                        "settled_at": as_of_at.isoformat(),
                        "entry_basis": evaluation["entry_basis"],
                        "return_basis": evaluation["return_basis"],
                        "cost_basis": cost_basis,
                        "start_session": str(start_day),
                        "end_session": str(end_day),
                        "signal_return": None,
                        "benchmark_return": None,
                        "excess_return": None,
                        "simulated_return": None,
                        "reason": "缺少標的或基準收盤價（可能停牌、退出或資料缺漏）",
                        "price_snapshot_sha256": price_snapshot_sha256,
                        "metadata": {},
                    }
                    append_outcome(decisions_path, outcomes_path, record)
                    existing.add(key)
                    appended.append(record)
                    continue
                signal_return = end_price / start_price - 1
                benchmark_return = benchmark_end / benchmark_start - 1
                simulated_return, metadata = None, {}
                if schedule is not None and subject != "MARKET":
                    simulated_return, metadata = _simulate_stock_return(
                        subject, start_day, end_day, start_price, end_price,
                        schedule, float(evaluation["simulation_notional_twd"]),
                    )
                record = {
                    "prediction_id": decision["prediction_id"],
                    "subject": subject,
                    "horizon_sessions": horizon,
                    "status": "settled",
                    "settled_at": as_of_at.isoformat(),
                    "entry_basis": evaluation["entry_basis"],
                    "return_basis": evaluation["return_basis"],
                    "cost_basis": cost_basis,
                    "start_session": str(start_day),
                    "end_session": str(end_day),
                    "signal_return": signal_return,
                    "benchmark_return": benchmark_return,
                    "excess_return": signal_return - benchmark_return,
                    "simulated_return": simulated_return,
                    "reason": None,
                    "price_snapshot_sha256": price_snapshot_sha256,
                    "metadata": metadata,
                }
                append_outcome(decisions_path, outcomes_path, record)
                existing.add(key)
                appended.append(record)
    return appended


def pending_entries(decisions_path, outcomes_path, sessions, as_of, *, mode="fixed"):
    """List horizons that do not yet have enough sessions to be terminal."""
    if mode not in MODES:
        raise ValueError("mode 須為 fixed 或 manual")
    as_of_at = _parse_aware(as_of, "as_of")
    sessions = _validated_sessions(sessions, as_of_at)
    decisions = [item for item in read_decisions(decisions_path) if item["mode"] == mode]
    existing = {_outcome_key(item) for item in read_outcomes(outcomes_path)}
    pending = []
    for decision in decisions:
        if _parse_aware(decision["recorded_at"], "recorded_at") > as_of_at:
            continue
        start_index = _start_index(decision, sessions)
        for prediction in decision["predictions"]:
            subject = prediction["subject"]
            for horizon in decision["horizons"]:
                key = (decision["prediction_id"], subject, horizon)
                if key in existing:
                    continue
                end_index = None if start_index is None else start_index + horizon
                if start_index is not None and end_index < len(sessions):
                    # Enough sessions exist; missing prices are appended as unavailable by
                    # settle_outcomes, not silently reported as pending.
                    continue
                pending.append({
                    "prediction_id": decision["prediction_id"],
                    "subject": subject,
                    "horizon_sessions": horizon,
                    "status": "pending",
                    "start_session": (
                        str(sessions[start_index]) if start_index is not None else None
                    ),
                    "reason": "尚未有可執行交易日" if start_index is None else "尚未累積足夠交易日",
                })
    return pending


def summarize_ledger(decisions_path, outcomes_path, *, mode="fixed"):
    if mode not in MODES:
        raise ValueError("mode 須為 fixed 或 manual")
    decisions = [item for item in read_decisions(decisions_path) if item["mode"] == mode]
    ids = {item["prediction_id"] for item in decisions}
    outcomes = [item for item in read_outcomes(outcomes_path) if item["prediction_id"] in ids]
    scenarios = {}
    for decision in decisions:
        bucket = scenarios.setdefault(decision["scenario_id"], {
            "decisions": 0, "predictions": 0, "settled": 0, "unavailable": 0,
        })
        bucket["decisions"] += 1
        bucket["predictions"] += len(decision["predictions"])
    for outcome in outcomes:
        decision = next(item for item in decisions if item["prediction_id"] == outcome["prediction_id"])
        scenarios[decision["scenario_id"]][outcome["status"]] += 1
    return {
        "mode": mode,
        "decisions": len(decisions),
        "predictions": sum(len(item["predictions"]) for item in decisions),
        "settled": sum(item["status"] == "settled" for item in outcomes),
        "unavailable": sum(item["status"] == "unavailable" for item in outcomes),
        "scenarios": scenarios,
    }
