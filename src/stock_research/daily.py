"""D1 每日盤前運行：擷取當日新資料、檢查截止、產生展示頁與前瞻決策。

只使用決策日前的台股收盤與決策前可用的費半收盤；不改交易規則。
資料失敗、缺漏或過期時不沿用舊值；未通過檢查或不在盤前寫入窗時不寫入前瞻帳本。
"""

from __future__ import annotations

import json
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from math import isfinite
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import duckdb

from .company_data import (
    DATASETS,
    SCHEMA as COMPANY_SCHEMA,
    company_rows,
    read_companies,
    stock_code,
)
from .company_risk import company_cards, last_stress_entry, read_evidence
from .data import (
    FINMIND,
    SCHEMAS,
    TAIPEI,
    code_version,
    digest,
    download,
    finmind_rows,
    number,
    ohlc,
    publish,
    read_snapshot,
)
from .display import build_display, write_display
from .forward_ledger import append_decision, read_decisions
from .market import SOX_MAX_AGE, TARGETS, decisions, market_days


NEW_YORK = ZoneInfo("America/New_York")
TWSE_HOLIDAYS = "https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule"
SOX_SYMBOL = "^SOX"
DECISION_TIME = time(8, 30)
MARKET_OPEN = time(9, 0)
MARKET_CLOSE = time(13, 30)
SOX_CLOSE = time(16, 0)
DEFAULT_LOOKBACK_DAYS = 550
DEFAULT_STOCKS = ("1216", "2330")
RULE_SET = "market-risk-v1"
RULE_VERSION = "2026-12-19"
HORIZONS = (5, 20, 60)
DAILY_SCOPE = (
    "每日盤前運行（D1）：以決策日盤前擷取的新快照產生市場風險卡與個股觀察卡；"
    "非選股排名、非估值、非交易建議"
)
DAILY_LIMITATIONS = (
    "每日運行只使用決策日前已完成的台股收盤與決策前可用的費半收盤；失敗、缺漏或過期時不沿用舊值，當次不寫入前瞻帳本。",
    "市場狀態由台股及費半的固定規則重播；法人與信用因子尚未納入市場模型。",
    "個股評估供觀察，市場持股上限仍適用；跌後買價與復倉排序須另行重估。",
    "股價情境為固定敏感度試算，不是當日跌幅或崩盤機率預測；營運衝擊與財務承受力使用附來源的人工覆核，逾期列未知。",
    "修復期只顯示價格修復觀察；股價反彈不代表可復倉，未產出估值價帶或買進排名。",
    "前瞻帳本只追加盤前決策，事後結果另表結算；每日運行通過不等於策略有效。",
    "2024–2025 保留期未開啟；本頁不包含正式選股、估值或復倉回測結論。",
)


def _holiday_url(year):
    return TWSE_HOLIDAYS + "?" + urlencode({
        "date": f"{year}0101", "response": "json",
    })


def _read_dotenv_token(path):
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() != "FINMIND_TOKEN":
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        return value
    return None


def _finmind_token():
    """從環境或本機 .env 讀取選用 token；不寫入快照、帳本或錯誤訊息。"""
    token = os.environ.get("FINMIND_TOKEN")
    if token is None or not token.strip():
        paths = [Path.cwd() / ".env"]
        project_root = Path(__file__).resolve().parents[2]
        if project_root != Path.cwd():
            paths.append(project_root / ".env")
        for path in paths:
            token = _read_dotenv_token(path)
            if token is not None:
                break
    if token is None:
        return None
    token = token.strip()
    if not token:
        return None
    if any(ord(char) <= 32 or ord(char) == 127 for char in token):
        raise ValueError("FINMIND_TOKEN 格式無效")
    return token


def _with_finmind_token(url, token):
    if not token or not url.startswith(FINMIND + "?"):
        return url
    return url + "&" + urlencode({"token": token})


def _fetch_holiday_schedules(years, fetch, fetched_at):
    schedules, raw, sources = {}, {}, {}
    for year in sorted(set(years)):
        url = _holiday_url(year)
        try:
            content = fetch(url)
        except OSError as exc:
            raise ValueError(f"下載失敗：台股開休市日程 {year}（{url}）") from exc
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError(f"台股開休市日程回應無效：{year}") from exc
        if payload.get("stat") != "ok" or not isinstance(payload.get("data"), list):
            raise ValueError(f"台股開休市日程無法取得：{year}")
        if not str(payload.get("date", "")).startswith(str(year)):
            raise ValueError(
                f"台股開休市日程年份不符：要求 {year}，取得 {payload.get('date')}"
            )
        rows = {}
        for row in payload["data"]:
            if not isinstance(row, list) or len(row) < 2:
                raise ValueError(f"台股開休市日程列無效：{row}")
            try:
                day = date.fromisoformat(row[0])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"台股開休市日程列無效：{row}") from exc
            if day.year != year:
                raise ValueError(f"台股開休市日程含非 {year} 年日期：{day}")
            if day in rows:
                raise ValueError(f"台股開休市日程重複日期：{day}")
            rows[day] = str(row[1])
        schedules[year] = rows
        key = f"holiday_{year}"
        raw[key] = (f"raw/holiday-{year}.json", content)
        sources[key] = {
            "url": url, "fetched_at": fetched_at, "file": f"raw/holiday-{year}.json",
            "sha256": digest(content),
        }
    return schedules, raw, sources


def is_trading_day(day, schedules):
    if day.weekday() >= 5:
        return False
    schedule = schedules.get(day.year)
    if schedule is None:
        raise ValueError(f"缺少 {day.year} 年台股開休市日程")
    name = schedule.get(day)
    return not (name is not None and not name.endswith("交易日"))


def previous_trading_day(day, schedules):
    cursor = day - timedelta(days=1)
    for _ in range(45):
        if is_trading_day(cursor, schedules):
            return cursor
        cursor -= timedelta(days=1)
    raise ValueError(f"找不到 {day} 之前的台股交易日")


def next_trading_day(day, schedules):
    cursor = day
    for _ in range(45):
        if is_trading_day(cursor, schedules):
            return cursor
        cursor += timedelta(days=1)
    raise ValueError(f"找不到 {day} 之後的台股交易日")


def _finmind_url(dataset, data_id, start, end):
    return FINMIND + "?" + urlencode({
        "dataset": dataset, "data_id": data_id,
        "start_date": str(start), "end_date": str(end),
    })


def daily_source_urls(start, end, codes):
    urls = {
        "taiex": _finmind_url("TaiwanStockPrice", "TAIEX", start, end),
        "taiex_total_return": _finmind_url(
            "TaiwanStockTotalReturnIndex", "TAIEX", start, end,
        ),
        "etf": _finmind_url("TaiwanStockPrice", "0050", start, end),
        "dividends": _finmind_url("TaiwanStockDividend", "0050", start, end),
        "dividend_dates": _finmind_url("TaiwanStockDividendResult", "0050", start, end),
        "splits": _finmind_url("TaiwanStockSplitPrice", "0050", start, end),
        "sox": _finmind_url("USStockPrice", SOX_SYMBOL, start, end),
    }
    for code in codes:
        for name, dataset in DATASETS.items():
            urls[f"company:{code}:{name}"] = _finmind_url(dataset, code, start, end)
    return urls


def _fetch_many(urls, fetch, token=None):
    def one(item):
        name, url = item
        try:
            return name, fetch(_with_finmind_token(url, token))
        except OSError as exc:
            raise ValueError(f"下載失敗：{name}（{url}）") from exc

    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(pool.map(one, urls.items()))


def parse_daily_market(raw, start, end, decision_day):
    """解析 FinMind 回應；任何決策日或之後的價格資料都拒絕，避免前視。"""
    taiex = [
        (date.fromisoformat(row["date"]), *ohlc(row))
        for row in finmind_rows(raw["taiex"], "taiex")
    ]
    total_return = [
        (date.fromisoformat(row["date"]), number(row["price"]))
        for row in finmind_rows(raw["taiex_total_return"], "taiex_total_return")
    ]
    etf = [
        (date.fromisoformat(row["date"]), *ohlc(row), int(row["Trading_money"]))
        for row in finmind_rows(raw["etf"], "etf")
    ]
    for name, rows in (
        ("taiex", taiex), ("taiex_total_return", total_return), ("etf", etf),
    ):
        for row in rows:
            if row[0] >= decision_day:
                raise ValueError(
                    f"{name} 含決策日或之後的資料：{row[0]}（盤前不可使用）"
                )
            if not start <= row[0] <= end:
                raise ValueError(f"{name} 日期超出範圍：{row[0]}")
    for row in total_return:
        if not isfinite(row[1]) or row[1] <= 0:
            raise ValueError(f"加權報酬指數數值不合理：{row}")
    for row in etf:
        if row[4] <= 0:
            raise ValueError(f"0050 成交金額不合理：{row}")

    sox = []
    for row in finmind_rows(raw["sox"], "sox"):
        if row.get("stock_id") != SOX_SYMBOL:
            raise ValueError(f"費半回傳不同代號：{row.get('stock_id')}")
        day = date.fromisoformat(row["date"])
        close = number(row["Close"])
        if day >= decision_day:
            raise ValueError(f"sox 含決策日或之後的資料：{day}（盤前不可使用）")
        if not start <= day <= end:
            raise ValueError(f"sox 日期超出範圍：{day}")
        if not isfinite(close) or close <= 0:
            raise ValueError(f"費半收盤價不合理：{row}")
        sox.append((day, close))

    dividends_by_date = {}
    for row in finmind_rows(raw["dividends"], "dividends"):
        ex_day = date.fromisoformat(row["CashExDividendTradingDate"])
        payment_day = date.fromisoformat(row["CashDividendPaymentDate"])
        amount = number(row["CashEarningsDistribution"]) + number(
            row["CashStatutorySurplus"]
        )
        if (
            ex_day in dividends_by_date or payment_day < ex_day
            or not isfinite(amount) or amount <= 0
        ):
            raise ValueError(f"0050 配息資料有誤：{row}")
        dividends_by_date[ex_day] = payment_day, amount

    dividends = []
    for row in finmind_rows(raw["dividend_dates"], "dividend_dates"):
        ex_day = date.fromisoformat(row["date"])
        if ex_day not in dividends_by_date:
            raise ValueError(f"0050 除息結果無對應發放資訊：{row}")
        payment_day, amount = dividends_by_date[ex_day]
        if row["stock_or_cache_dividend"] != "息" or abs(
            amount - number(row["stock_and_cache_dividend"])
        ) > 1e-6:
            raise ValueError(f"0050 除息金額或類型無法核對：{row}")
        reference = number(row["reference_price"])
        if not isfinite(reference) or reference <= 0:
            raise ValueError(f"0050 除息參考價不合理：{row}")
        dividends.append((ex_day, payment_day, amount, reference))
    unmatched = set(dividends_by_date) - {row[0] for row in dividends}
    if any(start <= day <= end for day in unmatched):
        raise ValueError(f"0050 具發放資訊卻無除息結果：{sorted(unmatched)}")

    splits = []
    for row in finmind_rows(raw["splits"], "splits"):
        before, after = number(row["before_price"]), number(row["after_price"])
        if (
            not isfinite(before) or not isfinite(after)
            or before <= 0 or after <= 0
        ):
            raise ValueError(f"0050 分割價格不合理：{row}")
        ratio = round(before / after)
        if row["type"] != "分割" or ratio < 2 or abs(before / ratio - after) > 0.011:
            raise ValueError(f"0050 分割比率無法核對：{row}")
        splits.append((date.fromisoformat(row["date"]), ratio, after))

    tables = {
        "taiex": taiex, "taiex_total_return": total_return, "etf": etf,
        "sox": sox, "dividends": dividends, "splits": splits,
    }
    for name, rows in tables.items():
        rows[:] = sorted(row for row in rows if start <= row[0] <= end)
        if len({row[0] for row in rows}) != len(rows):
            raise ValueError(f"{name} 有重複的交易或事件日期")
    for name in ("taiex", "taiex_total_return", "etf"):
        if not tables[name]:
            raise ValueError(f"{name} 沒有資料")
    sessions = {row[0] for row in tables["taiex"]}
    if {row[0] for row in tables["taiex_total_return"]} != sessions:
        raise ValueError("加權價格與報酬指數交易日不一致")
    if not {row[0] for row in tables["etf"]} <= sessions:
        raise ValueError("0050 含沒有台股指數的交易日")
    if not {row[0] for row in (*tables["dividends"], *tables["splits"])} <= (
        sessions | {decision_day}
    ):
        raise ValueError("0050 公司行動發生在缺少市場資料的日期")
    return tables


def _write_market_snapshot(
    output, *, start, expected_last, decision_day, tables, raw, sources,
    run_at, checks,
):
    def write(stage):
        (stage / "raw").mkdir()
        for _name, (relative, content) in raw.items():
            (stage / relative).write_bytes(content)
        normalized = {}
        with duckdb.connect() as db:
            for name, schema in SCHEMAS.items():
                db.execute(f"CREATE TABLE {name} ({schema})")
                rows = tables[name]
                if rows:
                    placeholders = ", ".join("?" for _ in rows[0])
                    db.executemany(f"INSERT INTO {name} VALUES ({placeholders})", rows)
                file = stage / f"{name}.parquet"
                db.table(name).order("day").write_parquet(str(file))
                normalized[name] = {
                    "file": file.name, "sha256": digest(file.read_bytes()),
                    "rows": len(rows),
                    "first": str(rows[0][0]) if rows else None,
                    "last": str(rows[-1][0]) if rows else None,
                }
        manifest = {
            "schema": 1, "start": str(start), "end": str(expected_last),
            "decision_day": str(decision_day), "code_sha256": code_version(),
            "sources": sources, "tables": normalized, "twse_audit": [],
            "daily": {
                "decision_day": str(decision_day),
                "data_through": str(expected_last),
                "run_at": run_at.isoformat(),
                "checks": checks,
                "decision_marker": (
                    "taiex 與 taiex_total_return 含決策日盤前列；當日 OHLC／收盤為空，"
                    "僅供既有規則產生盤前決策。"
                ),
            },
        }
        (stage / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    publish(output, write)


def _write_company_snapshot(
    output, *, market_id, sessions, raw, sources, rows, coverage, run_at,
):
    def write(stage):
        (stage / "raw").mkdir()
        for relative, content in raw.items():
            (stage / relative).write_bytes(content)
        file = stage / "company_daily.parquet"
        with duckdb.connect() as db:
            db.execute(f"CREATE TABLE company_daily ({COMPANY_SCHEMA})")
            db.executemany(
                "INSERT INTO company_daily VALUES (?, ?, ?, ?, ?, ?)", rows,
            )
            db.table("company_daily").order("stock_id, day").write_parquet(str(file))
        manifest = {
            "schema": 1, "market_manifest_sha256": market_id,
            "code_sha256": code_version(),
            "start": str(sessions[0]), "end": str(sessions[-1]),
            "sources": sources, "coverage": coverage,
            "table_sha256": digest(file.read_bytes()),
            "daily": {"run_at": run_at.isoformat()},
        }
        (stage / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    publish(output, write)


def _ledger_window(decision_day, now):
    local = now.astimezone(TAIPEI)
    if local.date() != decision_day:
        return False, (
            f"執行日 {local.date()} 與決策日 {decision_day} 不同；"
            "僅決策日 08:30–09:00（台北）可寫入前瞻帳本"
        )
    if local.time() < DECISION_TIME:
        return False, (
            f"執行時間 {local:%H:%M} 早於決策時點 08:30；本次僅預覽，不寫入前瞻帳本"
        )
    if local.time() >= MARKET_OPEN:
        return False, (
            f"執行時間 {local:%H:%M} 已過 09:00 開盤；拒絕盤後補寫前瞻帳本"
        )
    return True, None


def _decision_record(
    *, decision_day, decision_at, data_cutoff, recorded_at, snapshot_id,
    company_id, codes, state_tuple, cards, evidence_id, run_at, expected_last,
    lookback_days, sox_day, sox_available_at,
):
    state = state_tuple[1] or "資料不足"
    target = TARGETS.get(state_tuple[1])
    predictions = [{
        "subject": "MARKET",
        "metric": "market_state_and_target",
        "value": {
            "state": state,
            "target_exposure": target,
            "local_state": state_tuple[0] or "資料不足",
            "google_state": state_tuple[2] or "資料不足",
        },
    }]
    for card in cards:
        predictions.append({
            "subject": card.code,
            "metric": "observation",
            "value": "保留觀察",
        })
    return {
        "prediction_id": f"daily-fixed-base-{decision_day.isoformat()}",
        "mode": "fixed",
        "scenario_id": "base",
        "rule_set": RULE_SET,
        "rule_version": RULE_VERSION,
        "decision_at": decision_at.isoformat(),
        "data_cutoff": data_cutoff.isoformat(),
        "recorded_at": recorded_at.isoformat(),
        "market_snapshot_sha256": snapshot_id,
        "company_snapshot_sha256": company_id,
        "code_sha256": code_version(),
        "parameters": {
            "decision_time": "08:30",
            "timezone": "Asia/Taipei",
            "lookback_calendar_days": lookback_days,
            "watch_stocks": codes,
            "sox_source": "FinMind USStockPrice ^SOX",
            "evidence_sha256": evidence_id,
            "fetched_at": run_at.isoformat(),
            "market_data_through": str(expected_last),
            "sox_latest_day": str(sox_day) if sox_day is not None else None,
            "sox_available_at": (
                sox_available_at.isoformat() if sox_available_at is not None else None
            ),
        },
        "benchmark": {
            "id": "0050_buy_hold",
            "kind": "market_proxy",
            "description": "0050 同期買進持有（價格報酬，未計成本）",
        },
        "horizons": list(HORIZONS),
        "predictions": predictions,
        "evaluation": {
            "entry_basis": "decision_session_close",
            "return_basis": "price_only",
            "cost_model": None,
        },
    }


def daily_run(
    *, output, snapshot_root, ledger_dir, decision_day=None, stocks=None,
    evidence=None, now=None, fetch=download, lookback_days=DEFAULT_LOOKBACK_DAYS,
):
    """執行一次每日盤前流程；失敗時移除本次新建且未被帳本引用的快照。"""
    run_state = {"created": [], "keep": False}
    try:
        return _daily_run(
            output=output, snapshot_root=snapshot_root, ledger_dir=ledger_dir,
            decision_day=decision_day, stocks=stocks, evidence=evidence,
            now=now, fetch=fetch, lookback_days=lookback_days, state=run_state,
        )
    except Exception:
        if not run_state["keep"]:
            for path in run_state["created"]:
                shutil.rmtree(path, ignore_errors=True)
        raise


def _daily_run(
    *, output, snapshot_root, ledger_dir, decision_day=None, stocks=None,
    evidence=None, now=None, fetch=download, lookback_days=DEFAULT_LOOKBACK_DAYS,
    state,
):
    """執行一次每日盤前流程；回傳摘要，失敗時在發布前拋出錯誤。"""
    run_state = state
    output = Path(output)
    snapshot_root = Path(snapshot_root)
    ledger_dir = Path(ledger_dir)
    if output.exists():
        raise ValueError(f"輸出目錄已存在：{output}")
    if lookback_days < 400:
        raise ValueError("回看日數至少需 400 個日曆日，才能暖機 240 日台股與 252 日費半窗")
    codes = sorted({stock_code(code) for code in (stocks or DEFAULT_STOCKS)})
    run_at = (now or datetime.now(TAIPEI)).astimezone(TAIPEI)
    today = run_at.date()

    token = _finmind_token()
    pre_years = {today.year}
    if today.month == 12 and today.day >= 25:
        pre_years.add(today.year + 1)
    if decision_day is not None:
        pre_years.add(decision_day.year)
    schedules, holiday_raw, holiday_sources = _fetch_holiday_schedules(
        pre_years, fetch, run_at.isoformat(),
    )
    if decision_day is None:
        if is_trading_day(today, schedules) and run_at.time() < MARKET_OPEN:
            decision_day = today
        else:
            decision_day = next_trading_day(today + timedelta(days=1), schedules)
    if decision_day < today:
        raise ValueError(f"決策日 {decision_day} 早於今天 {today}，不可補寫盤前紀錄")
    if decision_day == today and run_at.time() >= MARKET_OPEN:
        raise ValueError("今日已開盤（09:00 後），不可產生今日盤前決策；請指定下一個交易日")

    start = decision_day - timedelta(days=lookback_days)
    needed_years = set(range(start.year, decision_day.year + 1))
    missing_years = needed_years - set(schedules)
    if missing_years:
        extra, extra_raw, extra_sources = _fetch_holiday_schedules(
            missing_years, fetch, run_at.isoformat(),
        )
        schedules.update(extra)
        holiday_raw.update(extra_raw)
        holiday_sources.update(extra_sources)
    if not is_trading_day(decision_day, schedules):
        raise ValueError(f"決策日不是台股交易日：{decision_day}")
    expected_last = previous_trading_day(decision_day, schedules)
    decision_at = datetime.combine(decision_day, DECISION_TIME, tzinfo=TAIPEI)

    urls = daily_source_urls(start, decision_day, codes)
    fetched = _fetch_many(urls, fetch, token=token)
    market_names = (
        "taiex", "taiex_total_return", "etf", "dividends",
        "dividend_dates", "splits", "sox",
    )
    market_raw = {name: fetched[name] for name in market_names}
    tables = parse_daily_market(market_raw, start, decision_day, decision_day)
    last_taiex = tables["taiex"][-1][0]
    last_total_return = tables["taiex_total_return"][-1][0]
    last_etf = tables["etf"][-1][0]
    for label, observed in (
        ("台股行情", last_taiex),
        ("加權報酬指數", last_total_return),
        ("0050 行情", last_etf),
    ):
        if observed != expected_last:
            raise ValueError(
                f"{label}截止 {observed} 與預期前一交易日 {expected_last} 不符，"
                "拒絕使用過期資料"
            )

    sox_day = tables["sox"][-1][0] if tables["sox"] else None
    sox_available_at = (
        datetime.combine(sox_day, SOX_CLOSE, tzinfo=NEW_YORK)
        if sox_day is not None else None
    )
    sox_fresh = bool(
        sox_day is not None
        and sox_available_at <= decision_at
        and decision_at - sox_available_at <= SOX_MAX_AGE
    )
    warnings = []
    if sox_day is None:
        warnings.append("費半無可用資料，市場狀態列為資料不足")
    elif not sox_fresh:
        warnings.append(
            f"費半最近收盤 {sox_day} 距決策時點超過 7 天或尚未可用，"
            "市場狀態列為資料不足"
        )
    sox_available_local = (
        sox_available_at.astimezone(TAIPEI) if sox_available_at is not None else None
    )
    data_cutoff = datetime.combine(last_taiex, MARKET_CLOSE, tzinfo=TAIPEI)
    if sox_available_local is not None and sox_available_local > data_cutoff:
        data_cutoff = sox_available_local
    data_cutoff = data_cutoff.astimezone(TAIPEI)
    if data_cutoff > run_at:
        raise ValueError(
            f"資料截止時間 {data_cutoff.isoformat()} 晚於執行時間，時鐘或資料時區異常"
        )

    sessions = [row[0] for row in tables["taiex"]]
    company_urls = {
        f"company:{code}:{name}": _finmind_url(dataset, code, sessions[0], decision_day)
        for code in codes for name, dataset in DATASETS.items()
    }
    company_fetched = _fetch_many(company_urls, fetch, token=token)
    company_sources, company_files = {}, {}
    company_rows_all, coverage = [], {}
    sessions_with_decision = sessions + [decision_day]
    for code in codes:
        raw = {}
        for name in DATASETS:
            content = company_fetched[f"company:{code}:{name}"]
            raw[name] = content
            relative = f"raw/{code}-{name}.json"
            company_files[relative] = content
            url = company_urls[f"company:{code}:{name}"]
            company_sources[relative] = {
                "url": url, "sha256": digest(content), "fetched_at": run_at.isoformat(),
            }
        for row in finmind_rows(raw["prices"], "prices"):
            day = date.fromisoformat(row["date"])
            if day >= decision_day:
                raise ValueError(
                    f"{code} 個股行情含決策日或之後的資料：{day}（盤前不可使用）"
                )
        observed = company_rows(raw, code, sessions_with_decision)
        coverage[code] = {
            "first": str(observed[0][1]), "last": str(observed[-1][1]),
            "trades": len(observed), "returns": sum(row[4] is not None for row in observed),
        }
        if observed[-1][1] != expected_last:
            raise ValueError(
                f"{code} 個股行情截止 {observed[-1][1]} 與預期前一交易日 "
                f"{expected_last} 不符，拒絕使用過期資料"
            )
        company_rows_all.extend(observed)

    checks = {
        "ok": not warnings,
        "decision_day": str(decision_day),
        "decision_at": decision_at.isoformat(),
        "is_trading_day": True,
        "expected_last_session": str(expected_last),
        "market_last_session": str(last_taiex),
        "taiex_total_return_last": str(last_total_return),
        "etf_last_session": str(last_etf),
        "sox_latest_day": str(sox_day) if sox_day is not None else None,
        "sox_available_at": (
            sox_available_local.isoformat() if sox_available_local is not None else None
        ),
        "sox_fresh": sox_fresh,
        "sox_age_hours": (
            round((decision_at - sox_available_at).total_seconds() / 3600, 2)
            if sox_available_at is not None else None
        ),
        "watch_stocks": {
            code: {
                "last_session": coverage[code]["last"],
                "trades": coverage[code]["trades"],
                "ok": coverage[code]["last"] == str(expected_last),
            }
            for code in codes
        },
        "warnings": warnings,
        "failures": [],
    }

    snapshot_root.mkdir(parents=True, exist_ok=True)
    stamp = run_at.strftime("%Y%m%dT%H%M%S")
    market_path = snapshot_root / f"{decision_day}-{stamp}-market"
    company_path = snapshot_root / f"{decision_day}-{stamp}-companies"
    if market_path.exists() or company_path.exists():
        raise ValueError(f"快照目錄已存在：{market_path} 或 {company_path}")

    market_files = {
        name: (f"raw/{name}.json", market_raw[name]) for name in market_names
    }
    market_files.update(holiday_raw)
    market_sources = {
        name: {
            "url": urls[name], "fetched_at": run_at.isoformat(),
            "file": f"raw/{name}.json", "sha256": digest(market_raw[name]),
        }
        for name in market_names
    }
    market_sources.update(holiday_sources)
    snapshot_tables = dict(tables)
    snapshot_tables["taiex"] = [*tables["taiex"], (decision_day, None, None, None, None)]
    snapshot_tables["taiex_total_return"] = [
        *tables["taiex_total_return"], (decision_day, None),
    ]
    _write_market_snapshot(
        market_path, start=start, expected_last=expected_last,
        decision_day=decision_day, tables=snapshot_tables, raw=market_files,
        sources=market_sources, run_at=run_at, checks=checks,
    )
    run_state["created"].append(market_path)
    snapshot_id = digest((market_path / "manifest.json").read_bytes())
    _write_company_snapshot(
        company_path, market_id=snapshot_id, sessions=sessions_with_decision,
        raw=company_files, sources=company_sources, rows=company_rows_all,
        coverage=coverage, run_at=run_at,
    )
    run_state["created"].append(company_path)

    evidence_items, evidence_id = read_evidence(evidence)
    with duckdb.connect(config={"TimeZone": "UTC"}) as db:
        manifest, read_snapshot_id = read_snapshot(market_path, db)
        if read_snapshot_id != snapshot_id:
            raise ValueError("市場快照雜湊不一致")
        company_manifest, company_id = read_companies(company_path, snapshot_id, db)
        days = market_days(db)
        states = decisions(days)
        if decision_day not in states:
            raise ValueError(f"快照無法產生決策日 {decision_day} 的市場狀態")
        stress_entry = (
            last_stress_entry(days, states, decision_day)
            if states[decision_day][1] == "修復" else None
        )
        cards = company_cards(
            db, days, decision_day, codes, evidence_items, stress_entry=stress_entry,
        )

    state_tuple = states[decision_day]
    state = state_tuple[1] or "資料不足"
    target = TARGETS.get(state_tuple[1])
    prediction_id = f"daily-fixed-base-{decision_day.isoformat()}"
    decisions_path = ledger_dir / "decisions.jsonl"
    existing = read_decisions(decisions_path)
    existing_by_id = {item["prediction_id"]: item for item in existing}
    append_now = (
        now.astimezone(TAIPEI) if now is not None else datetime.now(TAIPEI)
    )
    window_ok, window_reason = _ledger_window(decision_day, append_now)
    if prediction_id in existing_by_id:
        old = existing_by_id[prediction_id]
        ledger = {
            "status": "already_recorded",
            "reason": "同一決策日已有前瞻紀錄；本次不重複寫入",
            "prediction_id": prediction_id,
            "decisions_path": str(decisions_path),
            "existing_market_snapshot_sha256": old["market_snapshot_sha256"],
        }
        if old["market_snapshot_sha256"] != snapshot_id:
            ledger["note"] = "本次快照與既有紀錄不同；保留原紀錄，不覆寫"
    elif not checks["ok"]:
        ledger = {
            "status": "skipped",
            "reason": "資料檢查未全部通過：" + "；".join(warnings),
            "prediction_id": prediction_id,
            "decisions_path": str(decisions_path),
        }
    elif not window_ok:
        ledger = {
            "status": "skipped",
            "reason": window_reason,
            "prediction_id": prediction_id,
            "decisions_path": str(decisions_path),
        }
    else:
        record = _decision_record(
            decision_day=decision_day, decision_at=decision_at,
            data_cutoff=data_cutoff, recorded_at=append_now,
            snapshot_id=snapshot_id, company_id=company_id, codes=codes,
            state_tuple=state_tuple, cards=cards, evidence_id=evidence_id,
            run_at=run_at, expected_last=expected_last, lookback_days=lookback_days,
            sox_day=sox_day, sox_available_at=sox_available_local,
        )
        append_decision(decisions_path, record)
        run_state["keep"] = True
        ledger = {
            "status": "recorded",
            "reason": None,
            "prediction_id": prediction_id,
            "decisions_path": str(decisions_path),
            "recorded_at": record["recorded_at"],
        }

    payload = build_display(
        days, states, [decision_day], snapshot_id,
        market_manifest=manifest,
        cards_by_date={decision_day: cards},
        company_id=company_id, company_manifest=company_manifest,
        evidence_id=evidence_id, evidence_count=len(evidence_items),
        evidence_source=str(evidence) if evidence else None,
        stress_by_date={decision_day: stress_entry},
        inputs={
            "market_snapshot": str(market_path),
            "company_snapshot": str(company_path),
            "evidence": str(evidence) if evidence else None,
            "ledger_decisions": str(decisions_path),
            "snapshot_root": str(snapshot_root),
        },
    )
    payload["scope"] = DAILY_SCOPE
    payload["provenance"]["limitations"] = list(DAILY_LIMITATIONS)
    payload["daily"] = {
        "decision_day": str(decision_day),
        "decision_at": decision_at.isoformat(),
        "run_at": run_at.isoformat(),
        "data_cutoff": data_cutoff.isoformat(),
        "checks": checks,
        "ledger": ledger,
        "snapshots": {
            "market_path": str(market_path), "market_sha256": snapshot_id,
            "company_path": str(company_path), "company_sha256": company_id,
        },
        "rule_set": RULE_SET,
        "rule_version": RULE_VERSION,
    }
    write_display(output, payload)
    return {
        "decision_day": str(decision_day),
        "state": state,
        "target_exposure": target,
        "checks_ok": checks["ok"],
        "warnings": warnings,
        "data_cutoff": data_cutoff.isoformat(),
        "market_snapshot": str(market_path),
        "market_snapshot_sha256": snapshot_id,
        "company_snapshot": str(company_path),
        "company_snapshot_sha256": company_id,
        "display": str(output / "index.html"),
        "ledger": ledger,
    }
