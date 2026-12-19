import json
import re
from datetime import date, datetime
from math import isfinite
from urllib.parse import urlencode

import duckdb

from .data import FINMIND, TAIPEI, code_version, digest, download, finmind_rows, number, publish


DATASETS = {
    "prices": "TaiwanStockPrice",
    "dividends": "TaiwanStockDividendResult",
    "splits": "TaiwanStockSplitPrice",
    "reductions": "TaiwanStockCapitalReductionReferencePrice",
}
# FinMind labels cash-only distributions both ways depending on the stock.
CASH_DIVIDENDS = ("息", "除息")
SCHEMA = """
    stock_id VARCHAR, day DATE, close DOUBLE, turnover BIGINT, session_return DOUBLE,
    return_basis VARCHAR, PRIMARY KEY (stock_id, day)
"""


def stock_code(value):
    if not re.fullmatch(r"[1-9][0-9]{3}", value):
        raise ValueError(f"請指定四位普通股代號：{value}")
    return value


def dated_rows(raw, dataset, code, start, end):
    result = {}
    for row in finmind_rows(raw[dataset], dataset):
        day = date.fromisoformat(row["date"])
        if row["stock_id"] != code:
            raise ValueError(f"{dataset} 回傳不同個股：{code}、{row['stock_id']}")
        if not start <= day <= end or day in result:
            raise ValueError(f"{code} {dataset} 回傳重複或超出範圍的日期：{day}")
        result[day] = row
    return result


def map_event_days(rows, sessions):
    """Map corporate-action dates that fall on a market closure to the next session.

    FinMind keeps the announced ex-date even when the exchange is closed (for
    example the 2023-08-03 typhoon closure). The first tradable session is the
    effective date for price and share accounting.
    """
    days = set(sessions)
    mapped = {}
    for day, row in rows.items():
        target = day
        if target not in days:
            target = next((value for value in sessions if value > day), None)
            if target is None:
                raise ValueError(f"公司行動日期超出交易日曆：{day}")
        if target in mapped:
            raise ValueError(f"多個公司行動映射到同一交易日：{target}")
        mapped[target] = row
    return mapped


def company_rows(raw, code, sessions):
    start, end = sessions[0], sessions[-1]
    data = {name: dated_rows(raw, name, code, start, end) for name in DATASETS}
    for name in ("dividends", "splits", "reductions"):
        data[name] = map_event_days(data[name], sessions)
    days = set(sessions)
    if not set().union(*data.values()) <= days:
        raise ValueError(f"{code} 有不在台股交易日曆內的行情或事件")
    if not data["prices"]:
        raise ValueError(f"{code} 在指定區間沒有行情")
    results = []
    previous_close = None
    for day in sessions:
        row = data["prices"].get(day)
        volume = int(row["Trading_Volume"]) if row is not None else 0
        if volume == 0:
            previous_close = None
            continue
        close = number(row["close"])
        turnover = int(row["Trading_money"])
        if not isfinite(close) or close <= 0 or turnover <= 0 or volume < 0:
            raise ValueError(f"{code} {day} 收盤價、成交量或金額不合理")

        actions = [name for name in ("dividends", "splits", "reductions") if day in data[name]]
        reference, basis = None, "前一交易日無成交或資料不足"
        if len(actions) > 1 or "reductions" in actions:
            basis = "複合公司行動或減資，未估計日報酬"
        elif actions == ["dividends"]:
            if data["dividends"][day]["stock_or_cache_dividend"] in CASH_DIVIDENDS:
                reference = number(data["dividends"][day]["reference_price"])
                basis = "除息參考價"
            else:
                basis = "含股票股利或減資，未估計日報酬"
        elif actions == ["splits"]:
            reference, basis = number(data["splits"][day]["after_price"]), "分割參考價"
        elif previous_close is not None:
            if abs(close - previous_close - number(row["spread"])) <= 0.011:
                reference, basis = previous_close, "前收與官方報價價差一致"
            else:
                basis = "原價與價差不符，未估計日報酬"

        if reference is not None and (not isfinite(reference) or reference <= 0):
            raise ValueError(f"{code} {day} 公司行動參考價不合理")
        change = close / reference - 1 if reference is not None else None
        results.append((code, day, close, turnover, change, basis))
        previous_close = close
    if not results:
        raise ValueError(f"{code} 在指定區間沒有有效成交日")
    return results


def cached_download(url, cache=None):
    """Reuse a previously downloaded response so rate limits do not lose work."""
    if cache is None:
        return download(url)
    path = cache / f"{digest(url.encode())}.json"
    if path.exists():
        return path.read_bytes()
    content = download(url)
    cache.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return content


def sync_companies(codes, sessions, market_id, output, cache=None):
    codes = sorted({stock_code(code) for code in codes})
    if not codes or not sessions:
        raise ValueError("個股快照須指定代號及至少一個台股交易日")

    def fetch(url):
        return cached_download(url, cache)

    def write(stage):
        (stage / "raw").mkdir()
        sources, coverage, rows = {}, {}, []
        for code in codes:
            raw = {}
            for name, dataset in DATASETS.items():
                url = FINMIND + "?" + urlencode({
                    "dataset": dataset, "data_id": code,
                    "start_date": sessions[0], "end_date": sessions[-1],
                })
                content = fetch(url)
                path = f"raw/{code}-{name}.json"
                (stage / path).write_bytes(content)
                sources[path] = {
                    "url": url, "sha256": digest(content), "fetched_at": datetime.now(TAIPEI).isoformat(),
                }
                raw[name] = content
            observed = company_rows(raw, code, sessions)
            coverage[code] = {
                "first": str(observed[0][1]), "last": str(observed[-1][1]),
                "trades": len(observed), "returns": sum(row[4] is not None for row in observed),
            }
            rows.extend(observed)
        file = stage / "company_daily.parquet"
        with duckdb.connect() as db:
            db.execute(f"CREATE TABLE company_daily ({SCHEMA})")
            db.executemany("INSERT INTO company_daily VALUES (?, ?, ?, ?, ?, ?)", rows)
            db.table("company_daily").order("stock_id, day").write_parquet(str(file))
        manifest = {
            "schema": 1, "market_manifest_sha256": market_id, "code_sha256": code_version(),
            "start": str(sessions[0]), "end": str(sessions[-1]), "sources": sources,
            "coverage": coverage, "table_sha256": digest(file.read_bytes()),
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    publish(output, write)


def read_companies(snapshot, market_id, db):
    content = (snapshot / "manifest.json").read_bytes()
    manifest = json.loads(content)
    if manifest["schema"] != 1 or manifest["market_manifest_sha256"] != market_id:
        raise ValueError("個股快照版本不支援，或與市場快照不相符")
    file = snapshot / "company_daily.parquet"
    if digest(file.read_bytes()) != manifest["table_sha256"]:
        raise ValueError(f"個股快照內容已變動：{file}")
    db.read_parquet(str(file)).create_view("company_daily")
    return manifest, digest(content)


def read_liquidity_observations(snapshot, manifest, codes, db):
    """Read verified raw turnover, preserving explicitly reported zero-volume days.

    Absent rows are not evidence of a halt or a zero-volume trading day.
    Every positive raw turnover must match the normalized snapshot.
    """
    start, end = date.fromisoformat(manifest["start"]), date.fromisoformat(manifest["end"])
    result = {}
    for code in sorted({stock_code(value) for value in codes}):
        name = f"raw/{code}-prices.json"
        source = manifest["sources"][name]
        content = (snapshot / name).read_bytes()
        if digest(content) != source["sha256"]:
            raise ValueError(f"個股行情原始檔已變動：{name}")
        raw_rows = dated_rows({"prices": content}, "prices", code, start, end)
        normalized = dict(db.execute(
            "SELECT day, turnover FROM company_daily WHERE stock_id = ?", [code],
        ).fetchall())
        observed = {}
        for day, row in raw_rows.items():
            try:
                volume, turnover = int(str(row["Trading_Volume"])), int(str(row["Trading_money"]))
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{code} {day} 成交量或金額無效") from exc
            if volume < 0 or turnover < 0 or (volume == 0) != (turnover == 0):
                raise ValueError(f"{code} {day} 成交量與金額不一致")
            if volume > 0 and normalized.get(day) != turnover:
                raise ValueError(f"{code} {day} 原始成交額與快照不一致")
            if volume == 0 and day in normalized:
                raise ValueError(f"{code} {day} 零成交卻存在有效價格")
            observed[day] = turnover
        if set(normalized) != {day for day, amount in observed.items() if amount > 0}:
            raise ValueError(f"{code} 原始成交日與標準化快照不一致")
        result[code] = observed
    return result


def read_company_actions(snapshot, manifest, codes, sessions=None):
    """Read verified cash-dividend and split facts from the named-case snapshot.

    Dividend payment dates are not present in this vendor table, so amounts are
    receivables rather than cash. Capital reductions are not yet supported.
    When `sessions` is given, events dated on a market closure move to the next
    session, matching how the exchange applies an ex-date after a typhoon day.
    """
    start, end = date.fromisoformat(manifest["start"]), date.fromisoformat(manifest["end"])
    result = {}
    for code in sorted({stock_code(value) for value in codes}):
        actions = {"dividends": {}, "splits": {}}
        for name in ("dividends", "splits", "reductions"):
            path_name = f"raw/{code}-{name}.json"
            source = manifest["sources"][path_name]
            content = (snapshot / path_name).read_bytes()
            if digest(content) != source["sha256"]:
                raise ValueError(f"公司行動原始檔已變動：{path_name}")
            rows = dated_rows({name: content}, name, code, start, end)
            if name == "reductions":
                if rows:
                    raise ValueError(f"{code} 減資尚未支援，請人工覆核")
                continue
            if sessions is not None:
                rows = map_event_days(rows, sessions)
            for day, row in rows.items():
                if name == "dividends":
                    if row["stock_or_cache_dividend"] not in CASH_DIVIDENDS:
                        raise ValueError(
                            f"{code} {day} 非現金股利（{row['stock_or_cache_dividend']}）尚未支援"
                        )
                    amount = number(row["stock_and_cache_dividend"])
                    if not isfinite(amount) or amount <= 0:
                        raise ValueError(f"{code} {day} 現金股利無效")
                    actions["dividends"][day] = amount
                else:
                    before, after = number(row["before_price"]), number(row["after_price"])
                    ratio = round(before / after)
                    if ratio < 2 or abs(before / ratio - after) > 0.011:
                        raise ValueError(f"{code} {day} 分割資料無法核對")
                    actions["splits"][day] = ratio
        result[code] = actions
    return result
