"""台股觀察室（R1 唯讀互動版）：把展示包轉成可點選個股、看走勢與就地查名詞的單一頁面。

沿用 display 的市場／個股卡與快照，不重算交易規則、不寫入前瞻帳本或私人資料。
頁面是自包含 HTML（無外部腳本、無網路請求），可直接用瀏覽器離線開啟。
"""

from __future__ import annotations

import csv
import html
import json
from datetime import date
from math import isfinite
from pathlib import Path

from .data import code_version, digest, publish
from .help_content import help_payload
from .observatory_ui import HTML_BODY, HTML_HEAD, SCRIPT


UI_VERSION = "observatory-r1.1-20261220"
OBSERVATORY_SCOPE = (
    "台股觀察室（R1.1 唯讀互動版）：以既有快照呈現市場風險卡、觀察清單、"
    "個股觀察卡、收盤走勢與名詞說明；非即時行情、非選股排名、非估值、非交易建議，且不寫入任何帳本"
)
KNOWN_NAMES = {"1216": "統一", "2330": "台積電"}
MA_WINDOWS = (5, 20, 60)
CHART_RANGES = {"1M": 22, "3M": 66, "6M": 132, "1Y": 252, "ALL": None}
WATCHLIST_COLUMNS = ("code", "name", "group", "segment", "my_watchlist")
TRUE_VALUES = {"1", "true", "yes", "y", "是", "v"}


def read_display_bundle(directory):
    """讀取並驗證既有的展示包；拒絕被改動或格式不符的檔案。"""
    directory = Path(directory)
    manifest_path = directory / "manifest.json"
    data_path = directory / "display.json"
    if not manifest_path.exists() or not data_path.exists():
        raise ValueError(f"展示包缺少 manifest.json 或 display.json：{directory}")
    manifest_bytes = manifest_path.read_bytes()
    data_bytes = data_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    payload = json.loads(data_bytes)
    files = manifest.get("files") or {}
    if manifest.get("schema") != 1 or payload.get("schema") != 1:
        raise ValueError("展示包版本不支援")
    if files.get("display.json") != digest(data_bytes):
        raise ValueError("展示包 display.json 雜湊不一致")
    index_path = directory / "index.html"
    if index_path.exists() and files.get("index.html") != digest(index_path.read_bytes()):
        raise ValueError("展示包 index.html 雜湊不一致")
    if not isinstance(payload.get("dates"), list) or not payload["dates"]:
        raise ValueError("展示包沒有決策日期")
    return payload, digest(manifest_bytes)


def read_watchlist(path):
    """讀取自選股清單 CSV；檔案本身即觀察範圍，my_watchlist 標記預設自選。

    必要欄位為 code；可選 name、group、segment、my_watchlist。
    """
    path = Path(path)
    content = path.read_bytes()
    reader = csv.DictReader(content.decode("utf-8-sig").splitlines(keepends=True))
    columns = reader.fieldnames or []
    if "code" not in columns or not set(columns) <= set(WATCHLIST_COLUMNS):
        raise ValueError(
            "自選股 CSV 欄位須包含 code，且只能使用："
            + "、".join(WATCHLIST_COLUMNS)
        )
    rows, seen = [], set()
    for line, row in enumerate(reader, start=2):
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"自選股 CSV 第 {line} 列欄位數不符")
        values = {key: (value or "").strip() for key, value in row.items()}
        code = values["code"]
        if not code:
            raise ValueError(f"自選股 CSV 第 {line} 列缺少股票代號")
        if code in seen:
            raise ValueError(f"自選股 CSV 第 {line} 列代號重複：{code}")
        seen.add(code)
        name = values.get("name", "")
        group = values.get("group", "")
        segment = values.get("segment", "")
        flag = values.get("my_watchlist", "").lower()
        rows.append({
            "code": code,
            "name": name,
            "group": group or "未分類",
            "segment": segment,
            "my_watchlist": flag in TRUE_VALUES,
        })
    if not rows:
        raise ValueError("自選股 CSV 沒有任何股票")
    return rows, digest(content)


def moving_average(values, window):
    """回傳與輸入等長的移動平均；暖機不足時留 None，不補零。"""
    result = []
    total = 0.0
    for index, value in enumerate(values):
        total += value
        if index >= window:
            total -= values[index - window]
        result.append(total / window if index + 1 >= window else None)
    return result


def load_series(db, payload):
    """從已驗證的個股快照讀取截至各決策日前一交易日的收盤與成交金額序列。"""
    series = {}
    for day in payload["dates"]:
        decision_day = date.fromisoformat(day["date"])
        cutoff_text = day["market"]["taiex"].get("previous_session")
        if not cutoff_text:
            series[day["date"]] = {"cutoff": None, "stocks": {}}
            continue
        cutoff = date.fromisoformat(cutoff_text)
        if cutoff >= decision_day:
            raise ValueError(f"個股序列截止日不得晚於或等於決策日：{day['date']}")
        stocks = {}
        for stock in day.get("stocks", []):
            code = stock["code"]
            rows = db.execute(
                """
                SELECT day, close, turnover
                FROM company_daily
                WHERE stock_id = ? AND day <= ?
                ORDER BY day
                """,
                [code, cutoff],
            ).fetchall()
            days, closes, turnovers = [], [], []
            for observed_day, close, turnover in rows:
                if close is None or not isfinite(float(close)) or float(close) <= 0:
                    raise ValueError(f"{code} 在 {observed_day} 的收盤價無效")
                if turnover is not None and (not isfinite(float(turnover)) or float(turnover) < 0):
                    raise ValueError(f"{code} 在 {observed_day} 的成交金額無效")
                days.append(observed_day.isoformat())
                closes.append(float(close))
                turnovers.append(None if turnover is None else int(turnover))
            if days and days[-1] > cutoff.isoformat():
                raise ValueError(f"{code} 序列超出截止日")
            stocks[code] = {
                "days": days,
                "close": closes,
                "turnover": turnovers,
                "ma5": moving_average(closes, 5),
                "ma20": moving_average(closes, 20),
                "ma60": moving_average(closes, 60),
            }
        series[day["date"]] = {"cutoff": cutoff.isoformat(), "stocks": stocks}
    return series


def load_market_series(db, payload):
    """讀取截至各決策日前一交易日的台股大盤收盤與均線，供總覽頁走勢圖使用。"""
    result = {}
    for day in payload["dates"]:
        cutoff_text = day["market"]["taiex"].get("previous_session")
        if not cutoff_text:
            result[day["date"]] = {"cutoff": None, "days": [], "close": [], "ma20": [], "ma60": []}
            continue
        cutoff = date.fromisoformat(cutoff_text)
        rows = db.execute(
            "SELECT day, close FROM taiex WHERE day <= ? ORDER BY day",
            [cutoff],
        ).fetchall()
        days, closes = [], []
        for observed_day, close in rows:
            if close is None or not isfinite(float(close)) or float(close) <= 0:
                raise ValueError(f"台股大盤 {observed_day} 收盤價無效")
            days.append(observed_day.isoformat())
            closes.append(float(close))
        result[day["date"]] = {
            "cutoff": cutoff.isoformat(),
            "days": days,
            "close": closes,
            "ma20": moving_average(closes, 20),
            "ma60": moving_average(closes, 60),
        }
    return result


def _pct_change(values, lookback):
    """以序列最後一點對 lookback 個交易日前計算報酬；資料不足回 None。"""
    if lookback <= 0 or len(values) <= lookback:
        return None
    base, last = values[-1 - lookback], values[-1]
    if base is None or last is None or not isfinite(base) or not isfinite(last) or base <= 0:
        return None
    return last / base - 1.0


def _median(values):
    clean = sorted(float(value) for value in values if value is not None)
    if not clean:
        return None
    middle = len(clean) // 2
    if len(clean) % 2:
        return clean[middle]
    return (clean[middle - 1] + clean[middle]) / 2.0


def derive_stock_metrics(series, universe):
    """由已裁切到截止日的收盤序列計算 20／60 日報酬與均線位置，供清單與產業頁使用。"""
    by_code = {}
    for row in universe:
        code = row["code"]
        item = (series.get("stocks") or {}).get(code)
        if not item or len(item.get("close") or []) < 2:
            by_code[code] = {"r20": None, "r60": None, "above_ma20": None, "above_ma60": None}
            continue
        closes = item["close"]
        last = closes[-1]
        ma20 = (item.get("ma20") or [None])[-1]
        ma60 = (item.get("ma60") or [None])[-1]
        by_code[code] = {
            "r20": _pct_change(closes, 20),
            "r60": _pct_change(closes, 60),
            "above_ma20": None if ma20 is None else last > ma20,
            "above_ma60": None if ma60 is None else last > ma60,
        }
    return by_code


def derive_industry_stats(metrics, universe):
    """依觀察池的產業分類彙總中位數報酬與站上均線比例；不足時留 None。"""
    groups = {}
    for row in universe:
        groups.setdefault(row["group"] or "未分類", []).append(row["code"])
    stats = []
    for group, codes in groups.items():
        rows = [metrics[code] for code in codes if code in metrics]
        r20 = [item["r20"] for item in rows if item["r20"] is not None]
        r60 = [item["r60"] for item in rows if item["r60"] is not None]
        above = [item["above_ma20"] for item in rows if item["above_ma20"] is not None]
        stats.append({
            "group": group,
            "count": len(codes),
            "with_series": sum(1 for code in codes if code in metrics),
            "r20": _median(r20),
            "r60": _median(r60),
            "above_ma20_pct": (sum(1 for flag in above if flag) / len(above)) if above else None,
        })
    stats.sort(key=lambda item: (item["r20"] is None, -(item["r20"] or 0.0), item["group"]))
    return stats


def build_observatory(
    payload, series, *, names=None, universe=None, default_watchlist=None,
    watchlist_source=None, watchlist_sha256=None, market_series=None,
    display_bundle_sha256=None,
):
    """組合互動頁資料包；市場與個股卡原樣沿用，僅附加序列、名單與說明文案。"""
    if payload.get("schema") != 1 or not payload.get("dates"):
        raise ValueError("展示資料版本不支援或沒有日期")
    merged_names = dict(KNOWN_NAMES)
    if names:
        merged_names.update({str(code): str(name) for code, name in names.items()})
    present = sorted({
        stock["code"]
        for day in payload["dates"]
        for stock in day.get("stocks", [])
    })
    present_set = set(present)

    rows_by_code = {}
    if universe:
        for row in universe:
            code = str(row["code"])
            if code in present_set and code not in rows_by_code:
                rows_by_code[code] = {
                    "code": code,
                    "name": str(row.get("name") or merged_names.get(code) or ""),
                    "group": str(row.get("group") or "未分類"),
                    "segment": str(row.get("segment") or ""),
                    "my_watchlist": bool(row.get("my_watchlist")),
                }
    for code in present:
        if code not in rows_by_code:
            rows_by_code[code] = {
                "code": code,
                "name": merged_names.get(code, ""),
                "group": "未分類",
                "segment": "",
                "my_watchlist": False,
            }
    universe_rows = [rows_by_code[code] for code in present]
    for row in universe_rows:
        if row["name"]:
            merged_names[row["code"]] = row["name"]

    if default_watchlist is None:
        if universe:
            selected = [row["code"] for row in universe_rows if row["my_watchlist"]]
        else:
            selected = list(present)
    else:
        selected = [str(code) for code in default_watchlist if str(code) in present_set]
    for row in universe_rows:
        row["my_watchlist"] = row["code"] in set(selected)

    metrics, industry = {}, {}
    for date_key, date_series in series.items():
        stock_metrics = derive_stock_metrics(date_series, universe_rows)
        metrics[date_key] = stock_metrics
        industry[date_key] = derive_industry_stats(stock_metrics, universe_rows)

    return {
        "schema": 1,
        "scope": OBSERVATORY_SCOPE,
        "ui": {
            "version": UI_VERSION,
            "layout": "dashboard-tabs-sidebar",
            "readonly": True,
            "writes": [],
            "chart": "close_line_with_moving_averages",
            "has_ohlc": False,
            "ranges": CHART_RANGES,
        },
        "provenance": {
            **payload["provenance"],
            "display_bundle_sha256": display_bundle_sha256,
            "observatory_code_sha256": code_version(),
            "watchlist_source": watchlist_source,
            "watchlist_sha256": watchlist_sha256,
        },
        "display": payload,
        "series": series,
        "market_series": market_series or {},
        "metrics": metrics,
        "industry": industry,
        "names": {code: name for code, name in merged_names.items() if code in present_set},
        "universe": universe_rows,
        "watchlist": {
            "source": watchlist_source,
            "default": selected,
            "universe_count": len(universe_rows),
            "default_count": len(selected),
        },
        "help": help_payload(),
    }


def _embedded_json(value):
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return (
        text.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def render_observatory(bundle):
    """產生自包含 HTML；不引用任何外部腳本、樣式或字型。"""
    data = _embedded_json(bundle)
    return (
        HTML_HEAD
        + HTML_BODY.replace("__OBSERVATORY_DATA__", data)
        + "<script>\n"
        + SCRIPT
        + "\n</script>\n</body>\n</html>\n"
    )


def write_observatory(output, bundle):
    """以不可覆寫的 publish 契約寫出互動頁、資料與 manifest。"""
    output = Path(output)
    html_text = render_observatory(bundle)
    data_text = json.dumps(bundle, ensure_ascii=False, indent=2) + "\n"
    display = bundle["display"]

    def write(stage):
        (stage / "index.html").write_text(html_text, encoding="utf-8")
        (stage / "observatory.json").write_text(data_text, encoding="utf-8")
        manifest = {
            "schema": 1,
            "scope": bundle["scope"],
            "ui_version": UI_VERSION,
            "readonly": True,
            "dates": [item["date"] for item in display["dates"]],
            "market_snapshot_sha256": display["provenance"]["market_snapshot_sha256"],
            "company_snapshot_sha256": display["provenance"]["company_snapshot_sha256"],
            "evidence_sha256": (display["provenance"]["evidence"] or {}).get("sha256"),
            "code_sha256": bundle["provenance"]["observatory_code_sha256"],
            "display_code_sha256": display["provenance"]["code_sha256"],
            "watchlist_source": bundle["watchlist"]["source"],
            "watchlist_sha256": bundle["provenance"].get("watchlist_sha256"),
            "universe_count": bundle["watchlist"]["universe_count"],
            "default_watchlist_count": bundle["watchlist"]["default_count"],
            "help_terms": len(bundle["help"]["terms"]),
            "files": {
                "index.html": digest(html_text.encode("utf-8")),
                "observatory.json": digest(data_text.encode("utf-8")),
            },
        }
        (stage / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    publish(output, write)
