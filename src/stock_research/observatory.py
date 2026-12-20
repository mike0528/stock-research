"""台股觀察室（R1 唯讀互動版）：把展示包轉成可點選個股、看走勢與就地查名詞的單一頁面。

沿用 display 的市場／個股卡與快照，不重算交易規則、不寫入前瞻帳本或私人資料。
頁面是自包含 HTML（無外部腳本、無網路請求），可直接用瀏覽器離線開啟。
"""

from __future__ import annotations

import html
import json
from datetime import date
from math import isfinite
from pathlib import Path

from .data import code_version, digest, publish
from .help_content import help_payload


UI_VERSION = "observatory-r1-20261220"
OBSERVATORY_SCOPE = (
    "台股觀察室（R1 唯讀互動版）：以既有快照呈現市場風險卡、個股觀察卡、"
    "收盤走勢與名詞說明；非即時行情、非選股排名、非估值、非交易建議，且不寫入任何帳本"
)
KNOWN_NAMES = {"1216": "統一", "2330": "台積電"}
MA_WINDOWS = (5, 20, 60)
CHART_RANGES = {"1M": 22, "3M": 66, "6M": 132, "1Y": 252, "ALL": None}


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


def build_observatory(payload, series, *, names=None, display_bundle_sha256=None):
    """組合互動頁資料包；市場與個股卡原樣沿用，僅附加序列、名稱與說明文案。"""
    if payload.get("schema") != 1 or not payload.get("dates"):
        raise ValueError("展示資料版本不支援或沒有日期")
    merged_names = dict(KNOWN_NAMES)
    if names:
        merged_names.update({str(code): str(name) for code, name in names.items()})
    present = {
        stock["code"]
        for day in payload["dates"]
        for stock in day.get("stocks", [])
    }
    return {
        "schema": 1,
        "scope": OBSERVATORY_SCOPE,
        "ui": {
            "version": UI_VERSION,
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
        },
        "display": payload,
        "series": series,
        "names": {code: name for code, name in merged_names.items() if code in present},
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


HTML_HEAD = """<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>台股觀察室｜互動觀察</title>
<style>
:root {
  --bg: #f2efe7;
  --panel: #fffdf8;
  --panel-2: #f8f4ea;
  --ink: #1f2a30;
  --muted: #5e6a70;
  --line: #ddd5c6;
  --teal: #0f5c5c;
  --teal-dark: #0a4242;
  --gold: #d7a64b;
  --danger: #a32119;
  --danger-bg: #fbe7e3;
  --warn: #8a5106;
  --warn-bg: #fdf0d8;
  --recovery: #1c5d86;
  --recovery-bg: #e5f0f7;
  --normal: #24633c;
  --normal-bg: #e3f1e7;
  --unknown: #5d666d;
  --unknown-bg: #eceff1;
  --shadow: 0 10px 28px rgba(31, 42, 48, 0.08);
  --radius: 16px;
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC",
    "PingFang TC", "Microsoft JhengHei", sans-serif;
  line-height: 1.65;
  font-size: 15px;
}
body.modal-open { overflow: hidden; }
a { color: var(--teal); text-underline-offset: 3px; }
a:hover { color: var(--teal-dark); }
button, input { font: inherit; }
button { color: inherit; }
code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.9em;
  background: rgba(15, 92, 92, 0.08);
  padding: 0.1em 0.36em;
  border-radius: 5px;
  overflow-wrap: anywhere;
}
.sr-only {
  position: absolute !important;
  width: 1px; height: 1px;
  padding: 0; margin: -1px;
  overflow: hidden; clip: rect(0, 0, 0, 0);
  white-space: nowrap; border: 0;
}
.skip-link {
  position: absolute; left: 12px; top: -60px; z-index: 200;
  background: #fff; color: var(--teal-dark); padding: 8px 12px;
  border-radius: 8px; border: 2px solid var(--teal);
}
.skip-link:focus { top: 10px; }
:focus-visible { outline: 3px solid rgba(215, 166, 75, 0.78); outline-offset: 2px; }
.wrap { max-width: 1160px; margin: 0 auto; padding: 0 24px; }
.topbar {
  background:
    radial-gradient(circle at 88% 8%, rgba(255, 255, 255, 0.16), transparent 30%),
    linear-gradient(135deg, #0a4242 0%, #0f5c5c 58%, #1b6f65 100%);
  color: #f7fbf8;
  padding: 30px 0 24px;
  border-bottom: 4px solid var(--gold);
}
.topbar .brand-row { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; flex-wrap: wrap; }
.topbar .eyebrow { color: #bfe3d8; }
.topbar h1 { margin: 2px 0 6px; font-size: clamp(1.65rem, 3vw, 2.3rem); letter-spacing: 0.02em; }
.topbar .lede { max-width: 760px; margin: 0 0 14px; color: #e2f1ec; font-size: 0.98rem; }
.eyebrow, .section-kicker {
  margin: 0; font-size: 0.75rem; font-weight: 750;
  letter-spacing: 0.13em; text-transform: uppercase; color: var(--teal);
}
.meta-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 4px 10px; border: 1px solid rgba(255, 255, 255, 0.28);
  border-radius: 999px; background: rgba(0, 0, 0, 0.15);
  color: #f2fbf8; font-size: 0.8rem;
}
.chip code { background: rgba(255, 255, 255, 0.14); color: #f2fbf8; }
.toolbar {
  position: sticky; top: 0; z-index: 30;
  background: rgba(242, 239, 231, 0.96);
  border-bottom: 1px solid var(--line);
  backdrop-filter: blur(8px);
}
.toolbar-inner { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; padding: 10px 0; }
.date-tabs { display: flex; flex-wrap: wrap; gap: 6px; }
.tab-button, .ghost-button, .primary-button, .range-button {
  appearance: none; border: 1px solid var(--line); background: var(--panel);
  border-radius: 999px; padding: 7px 13px; font-weight: 650; cursor: pointer;
  transition: background 0.15s, border-color 0.15s, color 0.15s, transform 0.15s;
}
.tab-button:hover, .ghost-button:hover, .primary-button:hover, .range-button:hover {
  border-color: var(--teal); color: var(--teal-dark);
}
.tab-button[aria-pressed="true"] {
  background: var(--teal); border-color: var(--teal); color: #fff;
}
.primary-button { background: var(--teal); border-color: var(--teal); color: #fff; }
.primary-button:hover { background: var(--teal-dark); color: #fff; }
.search-box { display: flex; align-items: center; gap: 4px; margin-left: auto; min-width: 230px; flex: 1 1 240px; max-width: 360px; }
.search-box input {
  width: 100%; border: 1px solid var(--line); background: var(--panel);
  border-radius: 999px; padding: 8px 13px; color: var(--ink);
}
.search-clear {
  appearance: none; border: 0; background: transparent; color: var(--muted);
  cursor: pointer; padding: 6px 8px; border-radius: 999px; font-weight: 700;
}
.search-clear:hover { background: var(--panel-2); color: var(--teal-dark); }
.toolbar-links { display: flex; gap: 6px; flex-wrap: wrap; }
main { padding: 22px 0 46px; }
.panel {
  background: var(--panel); border: 1px solid var(--line);
  border-radius: var(--radius); padding: 22px; margin-bottom: 18px;
  box-shadow: var(--shadow);
}
.section-head {
  display: flex; justify-content: space-between; align-items: flex-start;
  gap: 14px; flex-wrap: wrap; margin-bottom: 12px;
}
.section-head h2, .section-head h3 { margin: 2px 0 0; }
.section-head h2 { font-size: 1.35rem; }
.section-head h3 { font-size: 1.08rem; }
.section-note { max-width: 700px; color: var(--muted); font-size: 0.88rem; margin: 0; }
.muted { color: var(--muted); }
.fineprint { color: var(--muted); font-size: 0.84rem; margin: 12px 0 0; }
.market-head { display: flex; justify-content: space-between; gap: 20px; align-items: flex-start; margin-bottom: 16px; }
.market-head h2 { margin: 2px 0 4px; font-size: clamp(1.35rem, 2.2vw, 1.8rem); }
.target-card {
  min-width: 250px; max-width: 330px; padding: 15px 18px;
  border-radius: 14px; border: 1px solid var(--line); background: var(--panel-2);
  display: flex; flex-direction: column; gap: 2px;
}
.target-card.tone-danger { background: var(--danger-bg); border-color: #efb7ae; }
.target-card.tone-warn { background: var(--warn-bg); border-color: #e8ca90; }
.target-card.tone-normal { background: var(--normal-bg); border-color: #b9d9c2; }
.target-card.tone-unknown { background: var(--unknown-bg); border-color: #cdd4d8; }
.target-label { font-size: 0.8rem; font-weight: 700; color: var(--muted); }
.target-value { font-size: 2.45rem; line-height: 1.1; letter-spacing: -0.02em; }
.target-note { font-size: 0.84rem; color: var(--muted); }
.badge {
  display: inline-flex; align-items: center; border-radius: 999px;
  padding: 2px 9px; font-size: 0.78rem; font-weight: 750;
  white-space: nowrap; border: 1px solid transparent; vertical-align: middle;
}
.badge-danger { background: var(--danger-bg); color: var(--danger); border-color: #e8ada3; }
.badge-warn { background: var(--warn-bg); color: var(--warn); border-color: #e5c78f; }
.badge-recovery { background: var(--recovery-bg); color: var(--recovery); border-color: #a9cbe0; }
.badge-normal { background: var(--normal-bg); color: var(--normal); border-color: #acd3b9; }
.badge-high { background: var(--danger-bg); color: var(--danger); border-color: #e8ada3; }
.badge-medium { background: var(--warn-bg); color: var(--warn); border-color: #e5c78f; }
.badge-low { background: var(--normal-bg); color: var(--normal); border-color: #acd3b9; }
.badge-unknown { background: var(--unknown-bg); color: var(--unknown); border-color: #cdd4d8; }
.metric-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin: 14px 0; }
.metric {
  background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 11px;
  padding: 11px 12px; min-width: 0;
}
.metric-label { display: block; color: var(--muted); font-size: 0.78rem; }
.metric strong { display: block; font-size: 1.22rem; line-height: 1.3; margin: 2px 0; overflow-wrap: anywhere; }
.metric strong.metric-text { font-size: 0.98rem; }
.metric small { display: block; color: var(--muted); font-size: 0.78rem; line-height: 1.45; }
.cutoff-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin: 12px 0; }
.cutoff { border-left: 3px solid var(--gold); padding: 2px 0 2px 11px; }
.cutoff span { display: block; color: var(--muted); font-size: 0.76rem; }
.cutoff strong { display: block; font-size: 0.95rem; overflow-wrap: anywhere; }
.cutoff small { display: block; color: var(--muted); font-size: 0.78rem; line-height: 1.45; }
.reason-box {
  background: #f5f9fc; border: 1px solid #b9d3e3; border-radius: 12px;
  padding: 12px 14px; margin: 12px 0; font-size: 0.92rem;
}
.reason-box p { margin: 4px 0; }
.table-wrap { overflow-x: auto; margin: 12px 0 4px; border: 1px solid var(--line); border-radius: 11px; }
table { border-collapse: collapse; width: 100%; font-size: 0.9rem; background: #fff; }
th, td { padding: 10px 12px; text-align: left; border-bottom: 1px solid #ece6da; vertical-align: top; }
th { background: var(--panel-2); color: var(--muted); font-size: 0.78rem; letter-spacing: 0.03em; white-space: nowrap; }
tr:last-child td { border-bottom: 0; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.stock-table tbody tr { cursor: pointer; }
.stock-table tbody tr:hover { background: #f6faf8; }
.stock-table tbody tr:focus-within { background: #f6faf8; }
.stock-open {
  appearance: none; border: 0; background: transparent; padding: 2px 4px;
  color: var(--teal-dark); font-weight: 800; cursor: pointer; text-align: left;
  text-decoration: underline; text-underline-offset: 3px;
}
.stock-open .stock-name { display: block; color: var(--muted); font-weight: 600; font-size: 0.82rem; text-decoration: none; }
.detail-link {
  appearance: none; border: 1px solid var(--line); background: var(--panel);
  border-radius: 999px; padding: 5px 11px; font-weight: 700; color: var(--teal-dark); cursor: pointer;
}
.detail-link:hover { border-color: var(--teal); background: var(--panel-2); }
.mini-factor { display: flex; align-items: center; gap: 6px; margin: 2px 0; flex-wrap: wrap; }
.mini-factor span:first-child { font-size: 0.84rem; }
.empty-note { color: var(--muted); padding: 12px 0; }
.recovery-card { background: #f5f9fc; border: 1px solid #b9d3e3; border-radius: 14px; padding: 16px 18px; margin: 16px 0; }
.recovery-card h3 { margin: 0 0 4px; font-size: 1.05rem; }
.recovery-card p { margin: 0 0 8px; color: var(--muted); font-size: 0.88rem; }
.term-link {
  appearance: none; border: 0; background: transparent; padding: 0 1px;
  color: var(--teal-dark); font-weight: 700; cursor: pointer;
  text-decoration: underline; text-decoration-style: dotted; text-underline-offset: 3px;
}
.term-link:hover { text-decoration-style: solid; }
.term-help {
  display: inline-flex; align-items: center; justify-content: center;
  width: 1.25em; height: 1.25em; border-radius: 50%; border: 1px solid #9bb9b3;
  background: #f2faf7; color: var(--teal-dark); font-size: 0.78em; font-weight: 800;
  cursor: pointer; vertical-align: middle; padding: 0;
}
.overlay {
  position: fixed; inset: 0; z-index: 60;
  background: rgba(16, 28, 31, 0.55);
  display: flex; align-items: flex-start; justify-content: center;
  padding: 28px 16px; overflow-y: auto;
}
.overlay-top { z-index: 90; }
.modal {
  background: var(--panel); border-radius: 18px; border: 1px solid var(--line);
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.24);
  width: min(980px, 100%); max-height: calc(100vh - 56px);
  display: flex; flex-direction: column; overflow: hidden;
}
.modal-sm { width: min(680px, 100%); }
.modal-bar {
  display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
  padding: 12px 16px; border-bottom: 1px solid var(--line); background: var(--panel-2);
}
.modal-bar .spacer { flex: 1; }
.modal-body { padding: 18px 20px 24px; overflow-y: auto; }
.modal-body h2 { margin: 0 0 4px; font-size: 1.35rem; }
.modal-body h3 { margin: 22px 0 8px; font-size: 1.08rem; }
.modal-body h4 { margin: 0 0 6px; font-size: 0.95rem; }
.modal-close {
  appearance: none; border: 1px solid var(--line); background: #fff;
  border-radius: 999px; padding: 6px 12px; font-weight: 750; cursor: pointer;
}
.modal-close:hover { border-color: var(--teal); color: var(--teal-dark); }
.icon-button {
  appearance: none; border: 1px solid var(--line); background: #fff;
  border-radius: 999px; padding: 6px 11px; font-weight: 700; cursor: pointer;
}
.icon-button:hover:not(:disabled) { border-color: var(--teal); color: var(--teal-dark); }
.icon-button:disabled { opacity: 0.45; cursor: not-allowed; }
.detail-top { display: flex; justify-content: space-between; gap: 14px; flex-wrap: wrap; align-items: flex-start; }
.detail-identity { display: flex; align-items: center; gap: 9px; flex-wrap: wrap; }
.detail-identity h2 { margin: 0; }
.detail-identity .company-name { font-size: 1.1rem; font-weight: 650; color: var(--muted); }
.chart-controls { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin: 8px 0; }
.range-button { padding: 5px 11px; font-size: 0.84rem; }
.range-button[aria-pressed="true"] { background: var(--teal); border-color: var(--teal); color: #fff; }
.check-label { display: inline-flex; align-items: center; gap: 5px; font-size: 0.84rem; color: var(--muted); margin-left: 4px; }
.chart-stage {
  position: relative; border: 1px solid var(--line); border-radius: 12px;
  background: #fff; padding: 8px 8px 4px; overflow: hidden;
}
.chart-stage svg { display: block; width: 100%; height: auto; }
.chart-tooltip {
  position: absolute; z-index: 3; pointer-events: none;
  background: rgba(20, 32, 36, 0.94); color: #f7fbf8; border-radius: 9px;
  padding: 8px 10px; font-size: 0.78rem; line-height: 1.5; min-width: 168px;
  box-shadow: 0 8px 20px rgba(0, 0, 0, 0.2);
}
.chart-legend { display: flex; gap: 12px; flex-wrap: wrap; font-size: 0.8rem; color: var(--muted); margin: 6px 2px 0; }
.legend-item { display: inline-flex; align-items: center; gap: 5px; }
.legend-swatch { width: 18px; height: 3px; border-radius: 2px; display: inline-block; }
.axis-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-top: 12px; }
.axis-block { background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 12px; padding: 13px 14px; }
.evidence-item { background: #fff; border: 1px solid #ece6da; border-radius: 10px; padding: 10px 11px; margin-top: 8px; }
.evidence-head { display: flex; justify-content: space-between; gap: 8px; align-items: flex-start; flex-wrap: wrap; }
.evidence-head strong { font-size: 0.9rem; }
.evidence-item p { margin: 6px 0; font-size: 0.86rem; }
.evidence-meta { color: var(--muted); font-size: 0.78rem; line-height: 1.55; }
.why-bars { margin: 10px 0; display: grid; gap: 8px; }
.why-row { display: grid; grid-template-columns: 124px minmax(0, 1fr) 86px; gap: 9px; align-items: center; font-size: 0.86rem; }
.why-track { background: #f1ede4; border-radius: 6px; height: 18px; overflow: hidden; }
.why-fill { height: 100%; border-radius: 6px; background: #c98d7f; }
.why-fill.market { background: #6d9fbf; }
.why-fill.sox { background: #d7a64b; }
.why-row .num { text-align: right; font-variant-numeric: tabular-nums; font-weight: 700; }
.formula-box { background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 11px; padding: 10px 12px; font-size: 0.86rem; margin: 8px 0; }
.help-drawer {
  position: fixed; z-index: 110; top: 0; right: 0; bottom: 0;
  width: min(430px, 100vw); background: var(--panel);
  border-left: 1px solid var(--line); box-shadow: -18px 0 50px rgba(0, 0, 0, 0.22);
  display: flex; flex-direction: column;
}
.help-drawer-head {
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  padding: 14px 16px; border-bottom: 1px solid var(--line); background: var(--panel-2);
}
.help-drawer-head strong { font-size: 0.95rem; }
.help-drawer-body { padding: 16px 18px 26px; overflow-y: auto; }
.help-card-title { margin: 4px 0 2px; font-size: 1.28rem; }
.help-card-cat { display: inline-block; font-size: 0.75rem; font-weight: 750; color: var(--teal-dark); background: #e7f3ef; border-radius: 999px; padding: 2px 9px; margin-bottom: 8px; }
.help-block { margin: 12px 0; }
.help-block h4 { margin: 0 0 3px; font-size: 0.82rem; color: var(--muted); letter-spacing: 0.04em; }
.help-block p { margin: 0; }
.help-block.lead p { font-size: 1.03rem; font-weight: 600; }
.help-block.warn { background: #fff6e6; border: 1px solid #ecd29f; border-radius: 10px; padding: 10px 12px; }
.help-block.warn h4 { color: var(--warn); }
.help-details { margin-top: 12px; }
.help-details summary { cursor: pointer; font-weight: 700; color: var(--teal-dark); padding: 4px 0; }
.help-details p { margin: 6px 0; font-size: 0.9rem; }
.help-sources { margin: 8px 0 0; padding-left: 18px; font-size: 0.86rem; }
.help-sources li { margin: 5px 0; }
.help-footer { margin-top: 18px; padding-top: 12px; border-top: 1px dashed var(--line); font-size: 0.82rem; color: var(--muted); }
.hc-layout { display: grid; grid-template-columns: 290px minmax(0, 1fr); gap: 16px; margin-top: 12px; }
.hc-side { min-width: 0; }
.hc-side input[type="search"] {
  width: 100%; border: 1px solid var(--line); border-radius: 10px; padding: 8px 11px; background: #fff;
}
.hc-categories { display: flex; flex-wrap: wrap; gap: 5px; margin: 8px 0; }
.hc-cat { appearance: none; border: 1px solid var(--line); background: #fff; border-radius: 999px; padding: 4px 9px; font-size: 0.78rem; cursor: pointer; }
.hc-cat[aria-pressed="true"] { background: var(--teal); border-color: var(--teal); color: #fff; }
.hc-list { display: grid; gap: 5px; max-height: 360px; overflow-y: auto; padding-right: 2px; }
.hc-term {
  appearance: none; text-align: left; border: 1px solid var(--line); background: #fff;
  border-radius: 9px; padding: 7px 10px; cursor: pointer;
}
.hc-term:hover, .hc-term[aria-pressed="true"] { border-color: var(--teal); background: #f3faf7; }
.hc-term strong { display: block; font-size: 0.9rem; }
.hc-term small { color: var(--muted); font-size: 0.75rem; }
.hc-detail { background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 12px; padding: 14px 16px; min-height: 220px; }
.guide-card { background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 12px; padding: 16px; margin: 12px 0; }
.guide-card p { margin: 0; }
.guide-progress { font-size: 0.8rem; color: var(--muted); font-weight: 700; }
.guide-actions { display: flex; justify-content: space-between; gap: 8px; margin-top: 12px; }
.provenance-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin: 12px 0 16px; }
.provenance-grid > div { background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 11px; padding: 11px 12px; }
.provenance-grid span { display: block; color: var(--muted); font-size: 0.76rem; }
.provenance-grid strong, .provenance-grid code { display: block; margin: 2px 0; overflow-wrap: anywhere; }
.provenance-grid small { display: block; color: var(--muted); font-size: 0.78rem; }
details { border: 1px solid var(--line); border-radius: 11px; padding: 9px 12px; margin: 8px 0; background: #fff; }
summary { cursor: pointer; font-weight: 700; color: var(--teal-dark); }
.source-table { margin-top: 8px; font-size: 0.8rem; }
.source-table td, .source-table th { padding: 7px 8px; }
.source-table .url { max-width: 430px; overflow-wrap: anywhere; }
.limitations-list { margin: 8px 0 0; padding-left: 20px; color: var(--muted); font-size: 0.88rem; }
.limitations-list li { margin: 4px 0; }
footer { color: var(--muted); font-size: 0.8rem; padding: 0 0 28px; text-align: center; }
@media (max-width: 880px) {
  .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .cutoff-grid, .provenance-grid { grid-template-columns: 1fr; }
  .axis-grid { grid-template-columns: 1fr; }
  .market-head { flex-direction: column; }
  .target-card { max-width: none; width: 100%; }
  .hc-layout { grid-template-columns: 1fr; }
  .hc-list { max-height: 220px; }
  .search-box { margin-left: 0; max-width: none; }
}
@media (max-width: 600px) {
  .wrap { padding: 0 14px; }
  .panel { padding: 16px; }
  .metric-grid { grid-template-columns: 1fr; }
  .overlay { padding: 0; }
  .modal { max-height: 100vh; min-height: 100vh; border-radius: 0; width: 100%; }
  .modal-body { padding: 14px 15px 24px; }
  .why-row { grid-template-columns: 100px minmax(0, 1fr) 76px; font-size: 0.8rem; }
  .toolbar { position: static; }
}
@media print {
  body { background: #fff; }
  .topbar { background: #fff; color: #000; border-bottom: 1px solid #000; }
  .topbar .eyebrow, .lede, .chip { color: #333; }
  .toolbar, .overlay, .help-drawer, .detail-link, .stock-open { display: none !important; }
  .panel { box-shadow: none; break-inside: avoid; }
}
</style>
</head>
<body>
<a class="skip-link" href="#main-content">跳到主要內容</a>
"""

HTML_BODY = """<header class="topbar">
  <div class="wrap">
    <div class="brand-row">
      <div>
        <p class="eyebrow">台股觀察室・R1 唯讀互動版</p>
        <h1>先看今天能承擔多少風險，再點開一檔公司</h1>
        <p class="lede">沿用固定規則與既有快照：市場上限、個股壓力、人工證據與收盤走勢放在同一頁。所有名詞都可以點開白話說明。</p>
      </div>
    </div>
    <div class="meta-chips" id="top-meta" aria-label="目前模式與資料版本"></div>
  </div>
</header>
<div class="toolbar" role="region" aria-label="日期與工具列">
  <div class="wrap toolbar-inner">
    <div class="date-tabs" id="date-tabs" role="group" aria-label="切換決策日期"></div>
    <div class="search-box">
      <label class="sr-only" for="search-input">搜尋股票代號或公司名稱</label>
      <input id="search-input" type="search" placeholder="搜尋代號或公司，例如 2330" autocomplete="off">
      <button type="button" class="search-clear" id="search-clear" aria-label="清除搜尋" hidden>✕</button>
    </div>
    <div class="toolbar-links">
      <button type="button" class="ghost-button" id="page-help-btn">？本頁說明</button>
      <button type="button" class="ghost-button" id="help-center-btn">說明中心</button>
      <a class="ghost-button" href="#data-status" id="data-status-link" style="text-decoration:none">資料狀態</a>
    </div>
  </div>
</div>
<div id="page-status" class="sr-only" role="status" aria-live="polite"></div>
<main class="wrap" id="main-content">
  <div id="overview-panel"></div>
  <div id="watchlist-panel"></div>
  <div id="recovery-panel"></div>
  <section class="panel" id="data-status" aria-label="資料與版本">
    <div class="section-head">
      <div>
        <p class="section-kicker">資料與版本</p>
        <h2>來源、快照與資料截止</h2>
      </div>
      <p class="section-note">本頁只讀取既有快照；開啟、切換日期或點名詞都不會同步資料或寫入帳本。</p>
    </div>
    <div id="provenance-body"></div>
  </section>
</main>
<footer class="wrap">台股觀察室 R1・唯讀歷史重播／快照展示・非投資建議・2024–2025 保留期未開啟</footer>

<div class="overlay" id="stock-modal" hidden>
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="stock-modal-title" tabindex="-1">
    <div class="modal-bar">
      <button type="button" class="icon-button" id="stock-prev">← 上一檔</button>
      <button type="button" class="icon-button" id="stock-next">下一檔 →</button>
      <span class="spacer"></span>
      <button type="button" class="ghost-button" id="stock-page-help">？本頁說明</button>
      <button type="button" class="modal-close" id="stock-close">關閉（Esc）</button>
    </div>
    <div class="modal-body" id="stock-modal-body"></div>
  </div>
</div>

<aside class="help-drawer" id="help-drawer" role="dialog" aria-labelledby="help-drawer-title" hidden>
  <div class="help-drawer-head">
    <strong id="help-drawer-title">名詞白話說明</strong>
    <button type="button" class="modal-close" id="help-drawer-close">關閉（Esc）</button>
  </div>
  <div class="help-drawer-body" id="help-drawer-body"></div>
</aside>

<div class="overlay overlay-top" id="help-center-modal" hidden>
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="hc-title" tabindex="-1">
    <div class="modal-bar">
      <strong id="hc-title">說明中心</strong>
      <span class="spacer"></span>
      <button type="button" class="ghost-button" id="guide-start">▶ 三步新手導覽</button>
      <button type="button" class="modal-close" id="help-center-close">關閉（Esc）</button>
    </div>
    <div class="modal-body">
      <p class="muted" style="margin-top:0">用白話查名詞、頁面操作與第一次使用。可搜尋中文、英文縮寫或別稱，例如「月線」「MDD」「壓力」。</p>
      <div class="hc-layout">
        <div class="hc-side">
          <label class="sr-only" for="hc-search">搜尋名詞</label>
          <input id="hc-search" type="search" placeholder="搜尋名詞、別稱或英文縮寫" autocomplete="off">
          <div class="hc-categories" id="hc-categories" role="group" aria-label="依分類篩選"></div>
          <div class="hc-list" id="hc-list"></div>
        </div>
        <div class="hc-detail" id="hc-detail" aria-live="polite"></div>
      </div>
    </div>
  </div>
</div>

<div class="overlay overlay-top" id="guide-modal" hidden>
  <div class="modal modal-sm" role="dialog" aria-modal="true" aria-labelledby="guide-title" tabindex="-1">
    <div class="modal-bar">
      <strong>三步新手導覽</strong>
      <span class="spacer"></span>
      <button type="button" class="modal-close" id="guide-close">結束導覽（Esc）</button>
    </div>
    <div class="modal-body">
      <p class="guide-progress" id="guide-progress"></p>
      <div class="guide-card">
        <h2 id="guide-title" style="font-size:1.15rem"></h2>
        <p id="guide-body" style="margin-top:8px"></p>
      </div>
      <p class="fineprint">導覽只使用這份展示資料，不會登入、同步或寫入任何帳戶。</p>
      <div class="guide-actions">
        <button type="button" class="ghost-button" id="guide-prev">← 上一步</button>
        <button type="button" class="primary-button" id="guide-next">下一步 →</button>
      </div>
    </div>
  </div>
</div>

<noscript>
  <div class="wrap"><div class="panel"><h2>需要啟用 JavaScript</h2><p>本頁是離線互動頁，需以瀏覽器啟用 JavaScript 才能切換日期、點開個股與名詞說明。資料仍完整保存在同目錄的 observatory.json。</p></div></div>
</noscript>
<script type="application/json" id="observatory-data">__OBSERVATORY_DATA__</script>
"""

SCRIPT = r"""
(function () {
  "use strict";
  var DATA = JSON.parse(document.getElementById("observatory-data").textContent);
  var state = {
    activeDate: DATA.display.dates[0].date,
    search: "",
    activeStock: null,
    chartRange: "6M",
    showMA5: false,
    lastStockFocus: null,
    helpReturnFocus: null,
    hcQuery: "",
    hcCategory: "全部",
    hcSelected: null,
    guideStep: 0
  };
  var RANGES = { "1M": 22, "3M": 66, "6M": 132, "1Y": 252, "ALL": null };
  var CHART = { W: 760, H: 362, PL: 58, PR: 18, PT: 16, PB: 222, VT: 268, VB: 342 };

  function $(id) { return document.getElementById(id); }
  function esc(value) {
    return String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function isNum(v) { return typeof v === "number" && isFinite(v); }
  function fmtPct(v) {
    if (!isNum(v)) return "資料不足";
    var n = v * 100;
    return (n > 0 ? "+" : "") + n.toFixed(2) + "%";
  }
  function fmtPrice(v) { return isNum(v) ? v.toFixed(2) : "資料不足"; }
  function fmtMoney(v) {
    if (!isNum(v)) return "資料不足";
    return "NT$" + Math.round(v).toLocaleString("en-US");
  }
  function fmtRatio(v) { return isNum(v) ? v.toFixed(2) + " 倍" : "資料不足"; }
  function fmtInt(v) { return isNum(v) ? Math.round(v).toLocaleString("en-US") : "資料不足"; }
  function tone(text) {
    if (text === null || text === undefined) return "unknown";
    var s = String(text);
    if (s.indexOf("最高風險") === 0) return "danger";
    if (s.indexOf("升溫") === 0) return "warn";
    if (s.indexOf("修復") === 0) return "recovery";
    if (s.indexOf("常態") === 0) return "normal";
    if (s.indexOf("高") >= 0) return "high";
    if (s.indexOf("中") >= 0) return "medium";
    if (s.indexOf("低") >= 0) return "low";
    return "unknown";
  }
  function badge(text, forcedTone) {
    return '<span class="badge badge-' + esc(forcedTone || tone(text)) + '">' + esc(text) + "</span>";
  }
  function term(termId, label) {
    return '<button type="button" class="term-link" data-term="' + esc(termId) +
      '" aria-label="查看名詞說明：' + esc(label) + '">' + esc(label) + "</button>";
  }
  function info(termId, label) {
    return '<button type="button" class="term-help" data-term="' + esc(termId) +
      '" aria-label="查看名詞說明：' + esc(label || termId) + '" title="' + esc(label || termId) + '">i</button>';
  }
  function currentDay() {
    var found = null;
    DATA.display.dates.forEach(function (day) { if (day.date === state.activeDate) found = day; });
    return found || DATA.display.dates[0];
  }
  function currentStock() {
    var day = currentDay();
    var found = null;
    (day.stocks || []).forEach(function (stock) { if (stock.code === state.activeStock) found = stock; });
    return found;
  }
  function stockName(code) { return DATA.names[code] || ("代號 " + code); }
  function dayStocks(day) { return day.stocks || []; }
  function filteredStocks(day) {
    var q = state.search.trim().toLowerCase();
    if (!q) return dayStocks(day);
    return dayStocks(day).filter(function (stock) {
      return (stock.code + " " + stockName(stock.code)).toLowerCase().indexOf(q) >= 0;
    });
  }
  function announce(text) {
    var node = $("page-status");
    node.textContent = "";
    window.setTimeout(function () { node.textContent = text; }, 20);
  }
  function anyOverlayOpen() {
    return !$("stock-modal").hidden || !$("help-center-modal").hidden ||
      !$("guide-modal").hidden || !$("help-drawer").hidden;
  }
  function syncBodyLock() {
    document.body.classList.toggle("modal-open", anyOverlayOpen());
  }
  function focusable(container) {
    return Array.prototype.slice.call(container.querySelectorAll(
      'button:not([disabled]), a[href], input:not([disabled]), select, textarea, summary, [tabindex]:not([tabindex="-1"])'
    )).filter(function (el) { return !el.hidden && el.offsetParent !== null; });
  }
  function trapFocus(container, event) {
    if (event.key !== "Tab") return;
    var nodes = focusable(container);
    if (!nodes.length) { event.preventDefault(); container.focus(); return; }
    var first = nodes[0], last = nodes[nodes.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }

  function nextCondition(stateName) {
    if (stateName === "最高風險") return "原始壓力需連續 3 個交易日回到常態（0）才進修復；之後再連續 3 個交易日才回常態。期間若再遇最高風險，天數重新計算。";
    if (stateName === "修復") return "再連續 3 個交易日原始壓力為常態（0）才回常態；期間壓力再升高會重新計算。";
    if (stateName === "升溫") return "原始壓力回到常態（0）才解除升溫。";
    if (stateName === "常態") return "原始壓力維持常態（0）；若升到 1 或 2，市場狀態會跟著改變。";
    return "等待資料補齊並通過檢查後，才重新計算狀態。";
  }

  function renderTopMeta() {
    var day = currentDay();
    var m = day.market;
    var p = DATA.display.provenance;
    $("top-meta").innerHTML =
      '<span class="chip">唯讀・歷史重播</span>' +
      '<span class="chip">決策時點 ' + esc(m.decision_at_label) + '</span>' +
      '<span class="chip">資料截止 ' + esc(m.taiex.cutoff_label) + '</span>' +
      '<span class="chip">快照 <code>' + esc(m.snapshot_short) + '…</code></span>' +
      '<span class="chip">' + esc(DATA.ui.readonly ? "不寫入帳本" : "") + '</span>' +
      '<span class="chip">說明詞條 ' + Object.keys(DATA.help.terms).length + ' 則</span>';
  }

  function renderDateTabs() {
    var html = "";
    DATA.display.dates.forEach(function (day) {
      var active = day.date === state.activeDate;
      html += '<button type="button" class="tab-button" data-date="' + esc(day.date) +
        '" aria-pressed="' + (active ? "true" : "false") + '">' +
        esc(day.date) + "・" + esc(day.market.state) + "</button>";
    });
    $("date-tabs").innerHTML = html;
  }

  function renderOverview(day) {
    var m = day.market, taiex = m.taiex, sox = m.sox;
    var soxAvail = sox.fresh
      ? "收盤 " + esc(sox.close_day) + "；可用時點：台北 " + esc(sox.available_at_label_taipei) +
        "（來源時區 " + esc(sox.available_at_label_source) + "）"
      : "無近期可用的費半收盤資料（不沿用舊值）";
    var html =
      '<section class="panel market-card" aria-label="市場風險卡">' +
        '<div class="market-head">' +
          '<div>' +
            '<p class="section-kicker">今日總覽・市場風險卡</p>' +
            '<h2>' + esc(day.date) + " " + badge(m.state) + "</h2>" +
            '<p class="muted">決策時點：' + esc(m.decision_at_label) + "・下次覆核：" + esc(m.next_review) + "</p>" +
          "</div>" +
          '<div class="target-card tone-' + esc(m.target_tone) + '">' +
            '<span class="target-label">' + term("exposure", "股票目標部位上限") + "</span>" +
            '<strong class="target-value">' + esc(m.target_label) + "</strong>" +
            '<span class="target-note">' + esc(m.target_note) + "</span>" +
          "</div>" +
        "</div>" +
        '<div class="metric-grid">' +
          '<div class="metric"><span class="metric-label">台股前收距近 60 日高點 ' + info("drawdown", "距近 60 日高點跌幅") + "</span>" +
            "<strong>" + esc(fmtPct(taiex.drawdown_60d)) + "</strong>" +
            "<small>前收 " + esc(fmtPrice(taiex.previous_close)) + "・在 " + term("ma60", "60 日均線") + "下：" + (taiex.below_ma60 === null ? "資料不足" : (taiex.below_ma60 ? "是" : "否")) + "</small></div>" +
          '<div class="metric"><span class="metric-label">' + term("sox", "費半最近可用收盤") + " " + info("sox", "費半") + "</span>" +
            "<strong>" + esc(sox.close_day || "無近期資料") + "</strong>" +
            "<small>近五日 " + esc(fmtPct(sox.five_day_return)) + " " + info("sox_five", "費半近五日") + "</small></div>" +
          '<div class="metric"><span class="metric-label">' + term("sox_new", "較前一台股決策新增的美股報酬") + "</span>" +
            "<strong>" + esc(sox.new_return === null ? "無新觀察或資料不足" : fmtPct(sox.new_return)) + "</strong>" +
            "<small>費半對原始訊號：" + esc(m.sox_contribution) + "</small></div>" +
          '<div class="metric"><span class="metric-label">對照規則</span>' +
            '<strong class="metric-text">只看台股：' + esc(m.local_state) + "</strong>" +
            "<small>費半深跌規則：" + esc(m.google_state) + "</small></div>" +
        "</div>" +
        '<div class="cutoff-grid">' +
          '<div class="cutoff"><span>台股資料截止</span><strong>' + esc(taiex.cutoff_label) + "</strong><small>決策使用決策日前最後一個台股收盤</small></div>" +
          '<div class="cutoff"><span>費半資料截止</span><strong>' + esc(sox.cutoff_label) + "</strong><small>" + soxAvail + "</small></div>" +
          '<div class="cutoff"><span>市場快照</span><strong><code>' + esc(m.snapshot_short) + "…</code></strong><small>" + esc(m.snapshot_coverage) + "</small></div>" +
        "</div>" +
        '<div class="reason-box">' +
          "<p><strong>今天的研究規則結論：</strong>" + esc(m.decision_summary) + "。這是規則輸出，不是個人化投資建議，也不代表已成交。</p>" +
          "<p><strong>規則上的下一個觀察條件：</strong>" + esc(nextCondition(m.state)) + "</p>" +
          "<p><strong>即使上限為 0%：</strong>仍保留觀察清單與個股風險，不會把觀察名單清空。</p>" +
        "</div>" +
        '<p class="fineprint">' + esc(m.model_note) + " 市場狀態由固定規則重播；法人與信用因子尚未納入市場模型。</p>" +
      "</section>";
    $("overview-panel").innerHTML = html;
  }

  function renderWatchlist(day) {
    var stocks = dayStocks(day);
    var shown = filteredStocks(day);
    var rows = "";
    shown.forEach(function (stock) {
      var axes = {};
      (stock.evidence.axes || []).forEach(function (axis) { axes[axis.axis] = axis; });
      var cells = "";
      ["營運衝擊", "財務承受力"].forEach(function (axisName) {
        var axis = axes[axisName];
        if (!axis || axis.missing) { cells += '<td><span class="badge badge-unknown">未知</span></td>'; return; }
        var inner = "";
        axis.items.forEach(function (item) {
          inner += '<div class="mini-factor"><span>' + esc(item.factor) + "</span>" +
            badge(item.rating_short, item.stale ? "unknown" : undefined) + "</div>";
        });
        cells += "<td>" + inner + "</td>";
      });
      rows += '<tr data-row-code="' + esc(stock.code) + '">' +
        '<td><button type="button" class="stock-open" data-open-stock="' + esc(stock.code) + '">' +
          esc(stock.code) + '<span class="stock-name">' + esc(stockName(stock.code)) + "</span></button></td>" +
        "<td>" + badge(stock.price.rating) + "</td>" + cells +
        '<td><button type="button" class="detail-link" data-open-stock="' + esc(stock.code) + '">查看詳情 ›</button></td></tr>';
    });
    var countText = stocks.length
      ? "顯示 " + shown.length + " / " + stocks.length + " 檔"
      : "此快照沒有個股觀察資料";
    var body = rows || ('<tr><td colspan="5" class="empty-note">' +
      (stocks.length ? "找不到符合「" + esc(state.search) + "」的股票。可清除搜尋或改輸入代號。" :
        "未提供個股快照；本頁僅顯示市場風險卡。") + "</td></tr>");
    var html =
      '<section class="panel" aria-label="觀察清單">' +
        '<div class="section-head"><div><p class="section-kicker">觀察清單</p><h2>我追蹤的公司</h2></div>' +
          '<p class="section-note">點代號、公司列或「查看詳情」開啟個股詳情。清單依代號排序，不是預期報酬排名；個股評估供觀察，市場持股上限仍適用。</p></div>' +
        '<p class="fineprint">股價情境：台股 −3%、費半 −5%，用盤前已知的近 60 個台股交易日估計兩項敏感度。' +
          term("pressure", "股價／流動性壓力") + "分項是控制另一指數後的歷史關聯；" +
          term("evidence", "人工覆核證據") + "逾期時列未知。</p>" +
        '<div class="table-wrap"><table class="stock-table"><thead><tr>' +
          '<th>代號／公司</th><th>股價／流動性壓力 ' + info("pressure", "股價／流動性壓力") + "</th>" +
          "<th>營運衝擊 " + info("evidence", "營運衝擊") + "</th>" +
          "<th>財務承受力 " + info("evidence", "財務承受力") + "</th><th>詳情</th></tr></thead>" +
          "<tbody>" + body + "</tbody></table></div>" +
        '<p class="fineprint" id="search-count"></p>' +
      "</section>";
    $("watchlist-panel").innerHTML = html;
    $("search-count").textContent = countText;
  }

  function renderRecovery(day) {
    var recovery = day.recovery;
    if (!recovery || !recovery.active) { $("recovery-panel").innerHTML = ""; return; }
    var rows = "";
    (recovery.rows || []).forEach(function (row) {
      rows += "<tr><td><strong>" + esc(row.code) + "</strong> " + esc(stockName(row.code)) + "</td>" +
        '<td class="num">' + esc(fmtPct(row.stress_return)) + "</td>" +
        '<td class="num">' + (row.worst_from_start === null ? "—" : esc(fmtPct(row.worst_from_start))) + "</td>" +
        '<td class="num">' + (row.rebound === null ? "—" : esc(fmtPct(row.rebound))) + "</td>" +
        '<td class="num">' + (row.relative_return === null ? "—" : esc(fmtPct(row.relative_return))) + "</td></tr>";
    });
    $("recovery-panel").innerHTML =
      '<section class="recovery-card" aria-label="修復觀察">' +
        "<h3>修復觀察｜最近一次最高風險起日 " + esc(recovery.stress_entry) + "</h3>" +
        "<p>" + esc(recovery.note) + " " + term("recovery", "什麼是價格修復觀察？") + "</p>" +
        '<div class="table-wrap"><table><thead><tr><th>代號</th><th class="num">至前收累計</th>' +
        '<th class="num">最低點相對起點</th><th class="num">從低點反彈</th><th class="num">同期相對台股</th></tr></thead>' +
        "<tbody>" + (rows || '<tr><td colspan="5" class="empty-note">此快照沒有可列出的修復觀察。</td></tr>') + "</tbody></table></div>" +
      "</section>";
  }

  function sourceTable(sources) {
    if (!sources || !sources.length) return '<p class="muted">無來源紀錄。</p>';
    var rows = "";
    sources.forEach(function (source) {
      var link = source.url
        ? '<a href="' + esc(source.url) + '" target="_blank" rel="noopener noreferrer">' + esc(source.url) + "</a>"
        : "—";
      rows += "<tr><td><code>" + esc(source.name) + "</code></td><td class=\"url\">" + link + "</td><td>" +
        esc(source.fetched_at || "—") + '</td><td><code title="' + esc(source.sha256) + '">' +
        esc(source.sha256 ? source.sha256.slice(0, 16) + "…" : "—") + "</code></td></tr>";
    });
    return '<div class="table-wrap"><table class="source-table"><thead><tr><th>來源</th><th>網址</th><th>擷取時間</th><th>SHA-256</th></tr></thead><tbody>' +
      rows + "</tbody></table></div>";
  }

  function renderProvenance() {
    var p = DATA.provenance;
    var coverage = p.company_coverage || {};
    var codes = coverage.codes || {};
    var evidence = p.evidence;
    var evidenceText = evidence
      ? esc(evidence.path || "—") + "（" + evidence.records + " 筆，SHA-256 <code>" + esc(evidence.sha256) + "</code>）"
      : "未提供覆核證據檔";
    var audit = p.twse_audit || [];
    var auditMonths = [];
    audit.forEach(function (item) { if (item.month && auditMonths.indexOf(item.month) < 0) auditMonths.push(item.month); });
    auditMonths.sort();
    var auditText = auditMonths.length
      ? "證交所抽樣核對月份：" + auditMonths.join("、") + "（共 " + audit.length + " 個表×月核對）"
      : "無證交所抽樣核對紀錄";
    var coverageRows = "";
    Object.keys(codes).sort().forEach(function (code) {
      var c = codes[code];
      coverageRows += "<tr><td><strong>" + esc(code) + "</strong> " + esc(stockName(code)) + "</td><td>" + esc(c.first) +
        "</td><td>" + esc(c.last) + '</td><td class="num">' + esc(c.trades) + '</td><td class="num">' + esc(c.returns) + "</td></tr>";
    });
    var coverageTable = coverageRows
      ? '<details><summary>個股快照覆蓋（' + Object.keys(codes).length + " 檔）</summary>" +
        '<div class="table-wrap"><table class="source-table"><thead><tr><th>代號</th><th>首日</th><th>末日</th>' +
        '<th class="num">成交日</th><th class="num">可估報酬日</th></tr></thead><tbody>' + coverageRows + "</tbody></table></div></details>"
      : "";
    var limitations = (p.limitations || []).map(function (item) { return "<li>" + esc(item) + "</li>"; }).join("");
    var displayBundle = p.display_bundle_sha256
      ? "<small>來源展示包 manifest：<code>" + esc(p.display_bundle_sha256.slice(0, 16)) + "…</code></small>" : "";
    $("provenance-body").innerHTML =
      '<div class="provenance-grid">' +
        '<div><span>市場快照</span><code title="' + esc(p.market_snapshot_sha256) + '">' + esc(p.market_snapshot_sha256.slice(0, 16)) + "…</code>" +
          "<small>覆蓋 " + esc(p.market_coverage.start) + " 至 " + esc(p.market_coverage.end) + "；" + esc(auditText) + "</small></div>" +
        '<div><span>個股快照</span><code title="' + esc(p.company_snapshot_sha256 || "") + '">' +
          esc((p.company_snapshot_sha256 || "未提供").slice(0, 16)) + ((p.company_snapshot_sha256 || "").length > 16 ? "…" : "") + "</code>" +
          "<small>覆蓋 " + esc(coverage.start || "—") + " 至 " + esc(coverage.end || "—") + "</small></div>" +
        '<div><span>覆核證據</span><small>' + evidenceText + "</small></div>" +
        '<div><span>互動頁程式雜湊</span><code title="' + esc(p.observatory_code_sha256) + '">' + esc(p.observatory_code_sha256.slice(0, 16)) + "…</code>" +
          "<small>展示核心程式：<code>" + esc(p.code_sha256.slice(0, 16)) + "…</code></small>" + displayBundle + "</div>" +
        '<div><span>本頁性質</span><strong>唯讀互動展示</strong><small>不連網、不更新資料、不寫入前瞻帳本或帳戶。</small></div>' +
        '<div><span>圖表資料口徑</span><strong>收盤價與成交金額</strong><small>快照沒有完整開高低與成交股數，因此是收盤折線圖，不是 K 線圖；指標僅供觀察。</small></div>' +
      "</div>" + coverageTable +
      "<details><summary>市場快照來源（" + (p.market_sources || []).length + " 筆）</summary>" + sourceTable(p.market_sources) + "</details>" +
      "<details><summary>個股快照來源（" + (p.company_sources || []).length + " 筆）</summary>" + sourceTable(p.company_sources) + "</details>" +
      "<details><summary>本頁界線與已知限制</summary><ul class=\"limitations-list\">" + limitations + "</ul></details>" +
      '<p class="fineprint">同目錄另存 observatory.json（完整頁面資料）與 manifest.json（檔案雜湊）。</p>';
  }

  function renderMain() {
    var day = currentDay();
    renderTopMeta();
    renderDateTabs();
    renderOverview(day);
    renderWatchlist(day);
    renderRecovery(day);
    renderProvenance();
    $("search-input").value = state.search;
    $("search-clear").hidden = !state.search;
  }

  function chartRangeData(series, rangeKey) {
    var n = RANGES[rangeKey];
    var len = series.days.length;
    var start = n === null ? 0 : Math.max(0, len - n);
    return { start: start, end: len, count: len - start };
  }

  function linePath(values, start, end, xOf, yOf) {
    var d = "", pen = false;
    for (var i = start; i < end; i++) {
      var v = values[i];
      if (!isNum(v)) { pen = false; continue; }
      d += (pen ? "L" : "M") + xOf(i).toFixed(1) + " " + yOf(v).toFixed(1) + " ";
      pen = true;
    }
    return d.trim();
  }

  function renderChart(code) {
    var wrap = $("chart-wrap");
    if (!wrap) return;
    var day = currentDay();
    var stock = currentStock();
    var dateSeries = DATA.series[state.activeDate] || {};
    var series = (dateSeries.stocks || {})[code];
    if (!series || !series.days || series.days.length < 2) {
      wrap.innerHTML = '<p class="empty-note">此快照在此日期前沒有足夠的收盤序列，暫無法畫圖；上方文字卡仍可使用。</p>';
      return;
    }
    var range = chartRangeData(series, state.chartRange);
    var start = range.start, end = range.end, count = range.count;
    if (count < 2) {
      wrap.innerHTML = '<p class="empty-note">此區間少於 2 個交易日，請改選較長期間。</p>';
      return;
    }
    var values = [];
    for (var i = start; i < end; i++) values.push(series.close[i]);
    [series.ma20, series.ma60].forEach(function (arr) {
      for (var j = start; j < end; j++) if (isNum(arr[j])) values.push(arr[j]);
    });
    if (state.showMA5) {
      for (var k = start; k < end; k++) if (isNum(series.ma5[k])) values.push(series.ma5[k]);
    }
    var minV = Math.min.apply(null, values), maxV = Math.max.apply(null, values);
    if (minV === maxV) { minV -= 1; maxV += 1; }
    var pad = (maxV - minV) * 0.06;
    minV -= pad; maxV += pad;
    var PW = CHART.W - CHART.PL - CHART.PR;
    var xOf = function (idx) {
      return count === 1 ? CHART.PL + PW / 2 : CHART.PL + (idx - start) / (count - 1) * PW;
    };
    var yOf = function (v) {
      return CHART.PT + (maxV - v) / (maxV - minV) * (CHART.PB - CHART.PT);
    };
    var svg = "";
    for (var g = 0; g < 4; g++) {
      var gv = maxV - g * (maxV - minV) / 3;
      var gy = yOf(gv);
      svg += '<line x1="' + CHART.PL + '" y1="' + gy.toFixed(1) + '" x2="' + (CHART.W - CHART.PR) + '" y2="' + gy.toFixed(1) + '" stroke="#e8e1d4" stroke-width="1"/>';
      svg += '<text x="' + (CHART.PL - 7) + '" y="' + (gy + 4).toFixed(1) + '" text-anchor="end" font-size="11" fill="#5e6a70">' + gv.toFixed(1) + "</text>";
    }
    var ticks = [];
    [0, 0.25, 0.5, 0.75, 1].forEach(function (f) {
      var idx = start + Math.round(f * (count - 1));
      if (ticks.indexOf(idx) < 0) ticks.push(idx);
    });
    ticks.forEach(function (idx) {
      svg += '<text x="' + xOf(idx).toFixed(1) + '" y="' + (CHART.PB + 17) + '" text-anchor="middle" font-size="11" fill="#5e6a70">' + esc(series.days[idx].slice(5)) + "</text>";
    });
    var stressEntry = day.recovery && day.recovery.active ? day.recovery.stress_entry : null;
    if (stressEntry) {
      var sIdx = series.days.indexOf(stressEntry);
      if (sIdx >= start && sIdx < end) {
        var sx = xOf(sIdx);
        svg += '<line x1="' + sx.toFixed(1) + '" y1="' + CHART.PT + '" x2="' + sx.toFixed(1) + '" y2="' + CHART.VB + '" stroke="#1c5d86" stroke-width="1.4" stroke-dasharray="4 4"/>';
        svg += '<text x="' + (sx + 4).toFixed(1) + '" y="' + (CHART.PT + 10) + '" font-size="10.5" fill="#1c5d86">風險事件起日</text>';
      }
    }
    var ma60Path = linePath(series.ma60, start, end, xOf, yOf);
    var ma20Path = linePath(series.ma20, start, end, xOf, yOf);
    var ma5Path = linePath(series.ma5, start, end, xOf, yOf);
    var closePath = linePath(series.close, start, end, xOf, yOf);
    if (state.showMA5 && ma5Path) svg += '<path d="' + ma5Path + '" fill="none" stroke="#2f7f78" stroke-width="1.4" stroke-dasharray="4 3"/>';
    if (ma60Path) svg += '<path d="' + ma60Path + '" fill="none" stroke="#1c5d86" stroke-width="1.7"/>';
    if (ma20Path) svg += '<path d="' + ma20Path + '" fill="none" stroke="#c07a1a" stroke-width="1.7"/>';
    svg += '<path d="' + closePath + '" fill="none" stroke="#1f2a30" stroke-width="2.1"/>';

    svg += '<text x="' + CHART.PL + '" y="' + (CHART.VT - 8) + '" font-size="11" fill="#5e6a70">成交金額（新台幣）</text>';
    var maxTurn = 0;
    for (var t = start; t < end; t++) if (isNum(series.turnover[t]) && series.turnover[t] > maxTurn) maxTurn = series.turnover[t];
    if (maxTurn <= 0) maxTurn = 1;
    var barW = Math.max(1.4, Math.min(9, PW / Math.max(count, 1) * 0.72));
    for (var b = start; b < end; b++) {
      var tv = series.turnover[b];
      if (!isNum(tv)) continue;
      var bh = tv / maxTurn * (CHART.VB - CHART.VT);
      svg += '<rect x="' + (xOf(b) - barW / 2).toFixed(1) + '" y="' + (CHART.VB - bh).toFixed(1) + '" width="' + barW.toFixed(1) +
        '" height="' + Math.max(0, bh).toFixed(1) + '" fill="#2f7f78" opacity="0.5"/>';
    }
    svg += '<line x1="' + CHART.PL + '" y1="' + CHART.VB + '" x2="' + (CHART.W - CHART.PR) + '" y2="' + CHART.VB + '" stroke="#cfc6b4" stroke-width="1"/>';
    svg += '<line id="chart-crosshair" x1="0" y1="' + CHART.PT + '" x2="0" y2="' + CHART.VB + '" stroke="#1f2a30" stroke-width="1" stroke-dasharray="3 3" hidden/>';
    svg += '<rect class="chart-overlay" x="' + CHART.PL + '" y="' + CHART.PT + '" width="' + PW + '" height="' + (CHART.VB - CHART.PT) + '" fill="transparent" style="cursor:crosshair"/>';
    var svgHtml = '<svg viewBox="0 0 ' + CHART.W + " " + CHART.H + '" role="img" aria-label="' +
      esc(code + " " + stockName(code) + " 收盤價與均線、成交金額走勢圖") + '">' + svg + "</svg>";
    var firstClose = series.close[start], lastClose = series.close[end - 1];
    var change = firstClose > 0 ? lastClose / firstClose - 1 : null;
    function lastNum(arr) {
      for (var z = end - 1; z >= 0; z--) if (isNum(arr[z])) return arr[z];
      return null;
    }
    var summary = "顯示 " + series.days[start] + " 至 " + series.days[end - 1] + "，共 " + count +
      " 個交易日；收盤由 " + fmtPrice(firstClose) + " 到 " + fmtPrice(lastClose) +
      "（" + fmtPct(change) + "）。最新 MA20 " + fmtPrice(lastNum(series.ma20)) +
      "、MA60 " + fmtPrice(lastNum(series.ma60)) + "。";
    var tableRows = "";
    for (var r = start; r < end; r++) {
      tableRows += "<tr><td>" + esc(series.days[r]) + '</td><td class="num">' + esc(fmtPrice(series.close[r])) +
        '</td><td class="num">' + (isNum(series.ma5[r]) ? esc(fmtPrice(series.ma5[r])) : "—") +
        '</td><td class="num">' + (isNum(series.ma20[r]) ? esc(fmtPrice(series.ma20[r])) : "—") +
        '</td><td class="num">' + (isNum(series.ma60[r]) ? esc(fmtPrice(series.ma60[r])) : "—") +
        '</td><td class="num">' + (isNum(series.turnover[r]) ? esc(fmtMoney(series.turnover[r])) : "—") + "</td></tr>";
    }
    wrap.innerHTML =
      '<div class="chart-stage" id="chart-stage">' + svgHtml + '<div class="chart-tooltip" id="chart-tooltip" hidden></div></div>' +
      '<div class="chart-legend">' +
        '<span class="legend-item"><span class="legend-swatch" style="background:#1f2a30"></span>收盤價</span>' +
        '<span class="legend-item"><span class="legend-swatch" style="background:#c07a1a"></span>MA20 月線</span>' +
        '<span class="legend-item"><span class="legend-swatch" style="background:#1c5d86"></span>MA60 季線</span>' +
        (state.showMA5 ? '<span class="legend-item"><span class="legend-swatch" style="background:#2f7f78"></span>MA5 週線</span>' : "") +
        '<span class="legend-item">下方柱狀為成交金額</span>' +
      "</div>" +
      '<p class="chart-summary" id="chart-summary">' + esc(summary) + "</p>" +
      '<p class="fineprint">圖表只畫到 ' + esc(dateSeries.cutoff || stock.price.cutoff_label) +
        '；本快照只有收盤與成交金額，沒有完整開高低與成交股數，因此是收盤折線圖，不是 K 線圖。' +
        " 指標先在完整可用序列計算，再裁切顯示區間；切換期間不會改變任何規則或數字。</p>" +
      '<details class="chart-data"><summary>查看圖表數據表（' + count + " 個交易日）</summary>" +
        '<div class="table-wrap" style="max-height:300px;overflow:auto"><table><thead><tr><th>日期</th><th class="num">收盤</th>' +
        '<th class="num">MA5</th><th class="num">MA20</th><th class="num">MA60</th><th class="num">成交金額</th></tr></thead><tbody>' +
        tableRows + "</tbody></table></div></details>";

    var stage = $("chart-stage");
    var svgEl = stage.querySelector("svg");
    var overlay = stage.querySelector(".chart-overlay");
    var cross = stage.querySelector("#chart-crosshair");
    var tip = $("chart-tooltip");
    function hideTip() { tip.hidden = true; cross.setAttribute("hidden", ""); }
    overlay.addEventListener("pointermove", function (event) {
      var rect = svgEl.getBoundingClientRect();
      var px = (event.clientX - rect.left) / rect.width * CHART.W;
      var ratio = (px - CHART.PL) / PW;
      var idx = start + Math.round(Math.max(0, Math.min(1, ratio)) * (count - 1));
      var cx = xOf(idx);
      cross.setAttribute("x1", cx.toFixed(1));
      cross.setAttribute("x2", cx.toFixed(1));
      cross.removeAttribute("hidden");
      tip.innerHTML =
        "<strong>" + esc(series.days[idx]) + "</strong><br>收盤 " + esc(fmtPrice(series.close[idx])) +
        "<br>MA5 " + esc(isNum(series.ma5[idx]) ? fmtPrice(series.ma5[idx]) : "—") +
        "・MA20 " + esc(isNum(series.ma20[idx]) ? fmtPrice(series.ma20[idx]) : "—") +
        "<br>MA60 " + esc(isNum(series.ma60[idx]) ? fmtPrice(series.ma60[idx]) : "—") +
        "<br>成交金額 " + esc(isNum(series.turnover[idx]) ? fmtMoney(series.turnover[idx]) : "—");
      tip.hidden = false;
      var stageRect = stage.getBoundingClientRect();
      var left = (cx / CHART.W) * rect.width + 12;
      if (left + 190 > stageRect.width) left = (cx / CHART.W) * rect.width - 196;
      tip.style.left = Math.max(6, left) + "px";
      tip.style.top = "14px";
    });
    overlay.addEventListener("pointerleave", hideTip);
    overlay.addEventListener("pointerdown", function (event) {
      if (event.pointerType === "touch") return;
    });
  }

  function helpCardHtml(termId, options) {
    var termData = DATA.help.terms[termId];
    if (!termData) return '<p class="empty-note">找不到這個名詞說明，請回報或改查說明中心。</p>';
    var sources = (termData.sources || []).map(function (id) {
      var source = DATA.help.sources[id];
      if (!source) return "";
      return '<li><a href="' + esc(source.url) + '" target="_blank" rel="noopener noreferrer">' +
        esc(source.label) + "</a> — " + esc(source.note) + "</li>";
    }).join("");
    var sourceBlock = sources
      ? '<h4>官方或外部參考</h4><ul class="help-sources">' + sources + "</ul>"
      : '<p class="muted">本詞條是系統自訂規則，沒有外部官方頁面；公式與限制以本頁說明為準。</p>';
    var opts = options || {};
    return '<span class="help-card-cat">' + esc(termData.category) + "</span>" +
      '<h3 class="help-card-title">' + esc(termData.title) + "</h3>" +
      '<div class="help-block lead"><h4>一句話白話</h4><p>' + esc(termData.short) + "</p></div>" +
      '<div class="help-block"><h4>跟這個畫面的關係（例子）</h4><p>' + esc(termData.example) + "</p></div>" +
      '<div class="help-block warn"><h4>最容易誤解的地方</h4><p>' + esc(termData.misconception) + "</p></div>" +
      '<details class="help-details"><summary>看算法、限制與官方說明</summary>' +
        "<p>" + esc(termData.detail) + "</p>" + sourceBlock + "</details>" +
      (opts.drawer ? '<div class="help-footer">這裡只說明名詞，不會改變任何數字或規則。需要其他詞條可開「說明中心」。</div>' : "");
  }

  function pageHelpHtml(pageId) {
    var page = DATA.help.pages[pageId] || DATA.help.pages.overview;
    return '<span class="help-card-cat">頁面說明</span>' +
      '<h3 class="help-card-title">' + esc(page.title) + "</h3>" +
      '<div class="help-block lead"><h4>這頁可以做什麼</h4><p>' + esc(page.purpose) + "</p></div>" +
      '<div class="help-block"><h4>第一步按哪裡</h4><p>' + esc(page.first_step) + "</p></div>" +
      '<div class="help-block"><h4>結果怎麼看</h4><p>' + esc(page.how_to_read) + "</p></div>" +
      '<div class="help-block warn"><h4>資料為什麼空白</h4><p>' + esc(page.empty) + "</p></div>" +
      '<div class="help-footer">想看名詞解釋？關閉這張卡後點畫面有底線的詞，或開「說明中心」。</div>';
  }

  function openHelpDrawer(title, html, trigger) {
    state.helpReturnFocus = trigger || document.activeElement;
    $("help-drawer-title").textContent = title;
    $("help-drawer-body").innerHTML = html;
    $("help-drawer").hidden = false;
    syncBodyLock();
    $("help-drawer-close").focus();
  }
  function closeHelpDrawer() {
    if ($("help-drawer").hidden) return;
    $("help-drawer").hidden = true;
    syncBodyLock();
    var target = state.helpReturnFocus;
    state.helpReturnFocus = null;
    if (target && document.contains(target)) target.focus();
  }
  function openTerm(termId, trigger) {
    var termData = DATA.help.terms[termId];
    openHelpDrawer(termData ? termData.title : "名詞說明", helpCardHtml(termId, { drawer: true }), trigger);
  }

  function renderStockModal() {
    var day = currentDay();
    var stock = currentStock();
    if (!stock) return;
    var code = stock.code;
    var price = stock.price;
    var axes = stock.evidence.axes || [];
    var stocks = dayStocks(day);
    var index = stocks.findIndex(function (item) { return item.code === code; });
    $("stock-prev").disabled = index <= 0;
    $("stock-next").disabled = index < 0 || index >= stocks.length - 1;

    var staleCount = 0, itemCount = 0;
    axes.forEach(function (axis) {
      (axis.items || []).forEach(function (item) { itemCount += 1; if (item.stale) staleCount += 1; });
    });
    var evidenceStatus = itemCount === 0 ? "無覆核紀錄" : (staleCount > 0 ? staleCount + " 項逾期" : "全部在期限內");
    var evidenceTone = itemCount === 0 || staleCount > 0 ? "unknown" : "normal";

    var html = '<div class="detail-top"><div>' +
      '<div class="detail-identity"><h2 id="stock-modal-title">' + esc(code) + " " + esc(stockName(code)) + "</h2>" +
        badge("股價／流動性壓力：" + price.rating) + "</div>" +
      '<p class="muted" style="margin:4px 0">行情截止：' + esc(price.cutoff_label) +
        "・決策日 " + esc(day.date) + "・市場股票部位上限 " + esc(day.market.target_label) +
        "・第 " + (index + 1) + " / " + stocks.length + " 檔</p>" +
      "</div></div>" +
      '<div class="reason-box"><p><strong>先看結論：</strong>' + esc(day.market.decision_summary) +
        "。本檔壓力等級為「" + esc(price.rating) + "」，這是固定情境的敏感度試算，不是明天跌幅預測，也不是買賣建議。</p></div>" +
      '<div class="metric-grid">' +
        '<div class="metric"><span class="metric-label">' + term("pressure", "固定情境變動") + "</span>" +
          "<strong>" + esc(fmtPct(price.shock_return)) + "</strong><small>台股 " + esc(fmtPct(price.market_impact)) +
          "・費半 " + esc(fmtPct(price.sox_impact)) + "</small></div>" +
        '<div class="metric"><span class="metric-label">' + term("relative", "近 20 日相對台股表現") + "</span>" +
          "<strong>" + esc(fmtPct(price.relative_return_20d)) + "</strong><small>盤前已知的最近 20 個台股交易日</small></div>" +
        '<div class="metric"><span class="metric-label">' + term("liquidity", "成交金額比") + "</span>" +
          "<strong>" + esc(fmtRatio(price.liquidity_ratio)) + "</strong><small>近 5 日成交額中位數 " + esc(fmtMoney(price.turnover_5d)) + "</small></div>" +
        '<div class="metric"><span class="metric-label">' + term("stale", "證據時效") + "</span>" +
          "<strong>" + badge(evidenceStatus, evidenceTone) + "</strong><small>逾期項目會退出目前判斷，原評等仍保留在下方</small></div>" +
      "</div>" +
      '<h3>C・收盤走勢與均線</h3>' +
      '<div class="chart-controls" role="group" aria-label="圖表期間">' +
        ["1M", "3M", "6M", "1Y", "ALL"].map(function (key) {
          var label = { "1M": "1 個月", "3M": "3 個月", "6M": "6 個月", "1Y": "1 年", "ALL": "全部" }[key];
          return '<button type="button" class="range-button" data-range="' + key + '" aria-pressed="' +
            (state.chartRange === key ? "true" : "false") + '">' + label + "</button>";
        }).join("") +
        '<label class="check-label"><input type="checkbox" id="toggle-ma5"' + (state.showMA5 ? " checked" : "") + "> 顯示 MA5</label>" +
        info("chart", "互動走勢圖") +
      "</div>" +
      '<div id="chart-wrap"></div>' +
      '<h3>D・為什麼是這個壓力等級</h3>' +
      '<p class="fineprint">' + esc(price.method_note) + "</p>";

    if (!isNum(price.shock_return) || !isNum(price.market_impact) || !isNum(price.sox_impact)) {
      html += '<p class="empty-note">有效配對不足或估計不穩定，無法拆解壓力；不把缺少的分項當成 0。</p>';
    } else {
      var maxAbs = Math.max(Math.abs(price.shock_return), Math.abs(price.market_impact), Math.abs(price.sox_impact), 0.0001);
      function bar(label, value, cls) {
        var width = Math.min(100, Math.abs(value) / maxAbs * 100);
        return '<div class="why-row"><span>' + esc(label) + '</span><div class="why-track"><div class="why-fill ' + cls +
          '" style="width:' + width.toFixed(1) + '%"></div></div><span class="num">' + esc(fmtPct(value)) + "</span></div>";
      }
      html += '<div class="why-bars" role="img" aria-label="壓力來源拆解：總情境變動 ' + esc(fmtPct(price.shock_return)) +
        "，台股情境影響 " + esc(fmtPct(price.market_impact)) + "，費半情境影響 " + esc(fmtPct(price.sox_impact)) + '">' +
        bar("總情境變動", price.shock_return, "") +
        bar("台股情境影響", price.market_impact, "market") +
        bar("費半情境影響", price.sox_impact, "sox") + "</div>" +
        '<div class="formula-box"><strong>公式：</strong>情境變動 = 台股情境影響 + 費半情境影響 = ' +
          esc(fmtPct(price.market_impact)) + " + " + esc(fmtPct(price.sox_impact)) + " = <strong>" +
          esc(fmtPct(price.shock_return)) + "</strong>。<br>" +
          "台股情境假設 −3%、費半情境假設 −5%；有效配對 " + esc(price.pairs) + " 筆（少於 40 筆不估計）。<br>" +
          "等級規則：總變動 ≤ −5% 為高、≤ −2% 為中、其餘為低；若成交金額比 &lt; 0.60，等級再升一級。<br>" +
          "本檔成交金額比 " + esc(fmtRatio(price.liquidity_ratio)) +
          (isNum(price.liquidity_ratio) && price.liquidity_ratio < 0.60
            ? "，<strong>低於 0.60，已觸發流動性升級</strong>。" : "，未觸發流動性升級。") +
        "</div>";
    }

    html += '<h3>E・公司證據（人工覆核）</h3>' +
      '<p class="fineprint">' + term("evidence", "人工覆核證據") + "只採用決策日前已公告的項目；" +
      term("stale", "證據逾期") + "時退出目前判斷，原評等仍顯示在卡片中。</p>" +
      '<div class="axis-grid">';
    if (!axes.length) {
      html += '<p class="empty-note">沒有提供公司證據。</p>';
    }
    axes.forEach(function (axis) {
      html += '<div class="axis-block"><h4>' + esc(axis.axis) + "</h4>";
      if (axis.missing || !(axis.items || []).length) {
        html += '<p class="muted">沒有在決策前可用的覆核紀錄。</p>';
      } else {
        axis.items.forEach(function (item) {
          var meta = "公告 " + esc(item.published_on) + "・距決策 " + esc(item.age_days) + " 天（期限 " +
            esc(item.expires_after_days) + " 天）" + (item.stale ? "・原評等：" + esc(item.reviewed_rating) : "");
          html += '<article class="evidence-item"><div class="evidence-head"><strong>' + esc(item.factor) + "</strong>" +
            badge(item.rating, item.stale ? "unknown" : undefined) + "</div><p>" + esc(item.note) + "</p>" +
            '<div class="evidence-meta">' + meta + '・<a href="' + esc(item.source) +
            '" target="_blank" rel="noopener noreferrer">查看來源文件</a></div></article>';
        });
      }
      html += "</div>";
    });
    html += "</div>";

    if (stock.recovery) {
      var r = stock.recovery;
      html += '<h3>F・價格修復觀察</h3><div class="metric-grid">' +
        '<div class="metric"><span class="metric-label">至前收累計</span><strong>' + esc(fmtPct(r.stress_return)) + "</strong></div>" +
        '<div class="metric"><span class="metric-label">最低點相對起點</span><strong>' + esc(fmtPct(r.worst_from_start)) + "</strong></div>" +
        '<div class="metric"><span class="metric-label">從低點反彈</span><strong>' + esc(fmtPct(r.rebound)) + "</strong></div>" +
        '<div class="metric"><span class="metric-label">同期相對台股</span><strong>' + esc(fmtPct(r.relative_return)) + "</strong></div>" +
        '</div><p class="fineprint">' + term("recovery", "價格修復觀察") +
        "：價格反彈只代表價格修復，不是復倉訊號；跌後買價與復倉排序仍須另行重估。</p>";
    }

    html += '<h3>G・資料截止與限制</h3>' +
      '<p class="fineprint">個股行情截止：' + esc(price.cutoff_label) + "；決策日 " + esc(day.date) +
      "。本頁只重播既有快照，不自動更新、不寫入前瞻帳本或個人帳戶。所有數字與卡片沿用展示包；走勢圖僅使用截止日（含）以前的收盤與成交金額。</p>";
    $("stock-modal-body").innerHTML = html;
    try { renderChart(code); } catch (err) {
      var chartWrap = $("chart-wrap");
      if (chartWrap) chartWrap.innerHTML = '<p class="empty-note">圖表暫時無法顯示，上方文字卡仍可使用。</p>';
    }
  }

  function openStock(code, trigger) {
    state.activeStock = code;
    state.lastStockFocus = trigger || document.activeElement;
    state.chartRange = "6M";
    state.showMA5 = false;
    renderStockModal();
    $("stock-modal").hidden = false;
    syncBodyLock();
    $("stock-close").focus();
    announce("已開啟 " + code + " " + stockName(code) + " 個股詳情");
  }
  function closeStock() {
    if ($("stock-modal").hidden) return;
    $("stock-modal").hidden = true;
    state.activeStock = null;
    syncBodyLock();
    var target = state.lastStockFocus;
    state.lastStockFocus = null;
    if (target && document.contains(target)) target.focus();
    else { var first = document.querySelector("[data-open-stock]"); if (first) first.focus(); }
  }
  function moveStock(delta) {
    var stocks = dayStocks(currentDay());
    var index = stocks.findIndex(function (item) { return item.code === state.activeStock; });
    var next = index + delta;
    if (index < 0 || next < 0 || next >= stocks.length) return;
    state.activeStock = stocks[next].code;
    state.chartRange = "6M";
    state.showMA5 = false;
    renderStockModal();
    var body = $("stock-modal-body");
    if (body) body.scrollTop = 0;
    announce("已切換至 " + state.activeStock + " " + stockName(state.activeStock));
  }

  function helpCategories() {
    var cats = ["全部"];
    Object.keys(DATA.help.terms).forEach(function (id) {
      var cat = DATA.help.terms[id].category;
      if (cats.indexOf(cat) < 0) cats.push(cat);
    });
    return cats;
  }
  function matchesHelp(termId) {
    var t = DATA.help.terms[termId];
    if (state.hcCategory !== "全部" && t.category !== state.hcCategory) return false;
    var q = state.hcQuery.trim().toLowerCase();
    if (!q) return true;
    var hay = [t.title, t.category, t.short, t.detail, t.example, t.misconception]
      .concat(t.aliases || []).join(" ").toLowerCase();
    return hay.indexOf(q) >= 0;
  }
  function renderHelpCenterList() {
    var ids = Object.keys(DATA.help.terms).filter(matchesHelp);
    var html = "";
    ids.forEach(function (id) {
      var t = DATA.help.terms[id];
      html += '<button type="button" class="hc-term" data-hc-term="' + esc(id) + '" aria-pressed="' +
        (state.hcSelected === id ? "true" : "false") + '"><strong>' + esc(t.title) + "</strong><small>" +
        esc(t.category) + (t.aliases && t.aliases.length ? "・" + esc(t.aliases.slice(0, 2).join("、")) : "") + "</small></button>";
    });
    $("hc-list").innerHTML = html || '<p class="empty-note">找不到符合的名詞。可改搜尋英文縮寫、別稱，或選「全部」分類。</p>';
  }
  function renderHelpCenterDetail() {
    if (state.hcSelected && DATA.help.terms[state.hcSelected]) {
      $("hc-detail").innerHTML = helpCardHtml(state.hcSelected, { drawer: false });
    } else {
      $("hc-detail").innerHTML = '<p class="muted" style="margin-top:0">從左邊選一個名詞，這裡會顯示白話解釋、同頁例子、常見誤解與算法。</p>' +
        '<p class="fineprint">也可以直接關閉說明中心，點畫面上任何有底線的名詞或 i 圖示。</p>';
    }
  }
  function renderHelpCenter() {
    var cats = helpCategories();
    $("hc-categories").innerHTML = cats.map(function (cat) {
      return '<button type="button" class="hc-cat" data-hc-cat="' + esc(cat) + '" aria-pressed="' +
        (state.hcCategory === cat ? "true" : "false") + '">' + esc(cat) + "</button>";
    }).join("");
    renderHelpCenterList();
    renderHelpCenterDetail();
    $("hc-search").value = state.hcQuery;
  }
  function openHelpCenter(trigger) {
    state.helpReturnFocus = trigger || document.activeElement;
    state.hcQuery = "";
    state.hcCategory = "全部";
    state.hcSelected = null;
    renderHelpCenter();
    $("help-center-modal").hidden = false;
    syncBodyLock();
    $("hc-search").focus();
  }
  function closeHelpCenter() {
    if ($("help-center-modal").hidden) return;
    $("help-center-modal").hidden = true;
    syncBodyLock();
    var target = state.helpReturnFocus;
    state.helpReturnFocus = null;
    if (target && document.contains(target)) target.focus();
  }

  function renderGuide() {
    var steps = DATA.help.guide || [];
    if (!steps.length) return;
    var step = Math.max(0, Math.min(state.guideStep, steps.length - 1));
    $("guide-progress").textContent = "第 " + (step + 1) + " / " + steps.length + " 步";
    $("guide-title").textContent = steps[step].title;
    $("guide-body").textContent = steps[step].body;
    $("guide-prev").disabled = step === 0;
    $("guide-next").textContent = step === steps.length - 1 ? "完成導覽" : "下一步 →";
  }
  function openGuide(trigger) {
    state.guideReturnFocus = trigger || document.activeElement;
    state.guideStep = 0;
    renderGuide();
    $("guide-modal").hidden = false;
    syncBodyLock();
    $("guide-next").focus();
  }
  function closeGuide() {
    if ($("guide-modal").hidden) return;
    $("guide-modal").hidden = true;
    syncBodyLock();
    var target = state.guideReturnFocus;
    state.guideReturnFocus = null;
    if (target && document.contains(target)) target.focus();
  }

  function currentPageId() {
    return $("stock-modal").hidden ? "overview" : "detail";
  }

  document.addEventListener("click", function (event) {
    var el = event.target.closest ? event.target.closest("button, a, tr[data-row-code]") : null;
    if (!el) return;
    if (el.matches("[data-term]")) { event.preventDefault(); openTerm(el.getAttribute("data-term"), el); return; }
    if (el.matches("[data-date]")) {
      var nextDate = el.getAttribute("data-date");
      if (nextDate !== state.activeDate) {
        if (!$("stock-modal").hidden) closeStock();
        state.activeDate = nextDate;
        state.search = "";
        renderMain();
        announce("已切換決策日 " + nextDate + "，" + currentDay().market.state + "，股票部位上限 " + currentDay().market.target_label);
      }
      return;
    }
    if (el.matches("[data-open-stock]")) { event.preventDefault(); openStock(el.getAttribute("data-open-stock"), el); return; }
    if (el.matches("tr[data-row-code]")) {
      var rowCode = el.getAttribute("data-row-code");
      var button = el.querySelector("[data-open-stock]");
      openStock(rowCode, button || el);
      return;
    }
    if (el.matches("[data-range]")) {
      state.chartRange = el.getAttribute("data-range");
      Array.prototype.forEach.call(document.querySelectorAll("[data-range]"), function (btn) {
        btn.setAttribute("aria-pressed", btn.getAttribute("data-range") === state.chartRange ? "true" : "false");
      });
      try { renderChart(state.activeStock); } catch (err) {
        var cw = $("chart-wrap"); if (cw) cw.innerHTML = '<p class="empty-note">圖表暫時無法顯示，文字卡仍可使用。</p>';
      }
      return;
    }
    if (el.matches("[data-hc-term]")) {
      state.hcSelected = el.getAttribute("data-hc-term");
      renderHelpCenterList(); renderHelpCenterDetail();
      var active = document.querySelector('[data-hc-term="' + state.hcSelected + '"]');
      if (active) active.focus();
      return;
    }
    if (el.matches("[data-hc-cat]")) {
      state.hcCategory = el.getAttribute("data-hc-cat");
      renderHelpCenter();
      return;
    }
    if (el.id === "search-clear") { state.search = ""; $("search-input").value = ""; $("search-clear").hidden = true; renderWatchlist(currentDay()); $("search-input").focus(); return; }
  });

  $("search-input").addEventListener("input", function (event) {
    state.search = event.target.value;
    $("search-clear").hidden = !state.search;
    renderWatchlist(currentDay());
  });

  $("stock-modal-body").addEventListener("change", function (event) {
    if (event.target && event.target.id === "toggle-ma5") {
      state.showMA5 = !!event.target.checked;
      try { renderChart(state.activeStock); } catch (err) {
        var cw = $("chart-wrap"); if (cw) cw.innerHTML = '<p class="empty-note">圖表暫時無法顯示，文字卡仍可使用。</p>';
      }
    }
  });

  $("stock-close").addEventListener("click", closeStock);
  $("stock-prev").addEventListener("click", function () { moveStock(-1); });
  $("stock-next").addEventListener("click", function () { moveStock(1); });
  $("stock-modal").addEventListener("click", function (event) { if (event.target === $("stock-modal")) closeStock(); });
  $("help-drawer-close").addEventListener("click", closeHelpDrawer);
  $("help-center-close").addEventListener("click", closeHelpCenter);
  $("help-center-modal").addEventListener("click", function (event) { if (event.target === $("help-center-modal")) closeHelpCenter(); });
  $("guide-close").addEventListener("click", closeGuide);
  $("guide-modal").addEventListener("click", function (event) { if (event.target === $("guide-modal")) closeGuide(); });
  $("page-help-btn").addEventListener("click", function () {
    openHelpDrawer("本頁說明：今日總覽與觀察清單", pageHelpHtml("overview"), $("page-help-btn"));
  });
  $("stock-page-help").addEventListener("click", function () {
    openHelpDrawer("本頁說明：個股詳情", pageHelpHtml("detail"), $("stock-page-help"));
  });
  $("help-center-btn").addEventListener("click", function () { openHelpCenter($("help-center-btn")); });
  $("guide-start").addEventListener("click", function () { openGuide($("guide-start")); });
  $("guide-prev").addEventListener("click", function () { state.guideStep = Math.max(0, state.guideStep - 1); renderGuide(); });
  $("guide-next").addEventListener("click", function () {
    var steps = DATA.help.guide || [];
    if (state.guideStep >= steps.length - 1) closeGuide();
    else { state.guideStep += 1; renderGuide(); }
  });
  $("hc-search").addEventListener("input", function (event) {
    state.hcQuery = event.target.value;
    renderHelpCenterList();
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      if (!$("help-drawer").hidden) { event.preventDefault(); closeHelpDrawer(); return; }
      if (!$("guide-modal").hidden) { event.preventDefault(); closeGuide(); return; }
      if (!$("help-center-modal").hidden) { event.preventDefault(); closeHelpCenter(); return; }
      if (!$("stock-modal").hidden) { event.preventDefault(); closeStock(); return; }
      if (document.activeElement === $("search-input") && state.search) {
        event.preventDefault(); state.search = ""; $("search-input").value = ""; $("search-clear").hidden = true; renderWatchlist(currentDay());
      }
      return;
    }
    if (event.key === "Tab") {
      if (!$("help-drawer").hidden) { trapFocus($("help-drawer"), event); return; }
      if (!$("guide-modal").hidden) { trapFocus($("guide-modal").querySelector(".modal"), event); return; }
      if (!$("help-center-modal").hidden) { trapFocus($("help-center-modal").querySelector(".modal"), event); return; }
      if (!$("stock-modal").hidden) { trapFocus($("stock-modal").querySelector(".modal"), event); return; }
    }
  });

  renderMain();
})();
"""
