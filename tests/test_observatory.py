import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import duckdb
import pytest

from stock_research import cli
from stock_research.data import digest
from stock_research.display import render_display
from stock_research.help_content import help_payload
from stock_research.observatory import (
    KNOWN_NAMES,
    OBSERVATORY_SCOPE,
    UI_VERSION,
    build_observatory,
    derive_industry_stats,
    derive_stock_metrics,
    load_market_series,
    load_series,
    moving_average,
    read_display_bundle,
    read_watchlist,
    render_observatory,
    write_observatory,
)


ROOT = Path(__file__).resolve().parents[1]
DISPLAY_TRIAL = ROOT / "reports" / "display-2022-trial"
WATCHLIST = ROOT / "config" / "watchlist.csv"


def _small_payload():
    return {
        "schema": 1,
        "scope": "展示版",
        "provenance": {
            "market_snapshot_sha256": "b" * 64,
            "market_coverage": {"start": "2022-01-01", "end": "2022-12-31"},
            "market_code_sha256": "m" * 64,
            "market_sources": [],
            "twse_audit": [],
            "company_snapshot_sha256": "c" * 64,
            "company_coverage": {"start": "2022-04-01", "end": "2022-12-31", "codes": {}},
            "company_code_sha256": "n" * 64,
            "company_sources": [],
            "evidence": None,
            "code_sha256": "p" * 64,
            "inputs": {},
            "limitations": ["限制一"],
        },
        "dates": [{
            "date": "2022-10-12",
            "market": {
                "state": "最高風險",
                "target_label": "0%",
                "taiex": {"previous_session": "2022-10-11"},
            },
            "stocks": [{"code": "1216", "price": {"rating": "低"}}],
            "recovery": {"active": False, "stress_entry": None, "note": "", "rows": []},
        }],
    }


def test_moving_average_keeps_warmup_unknown():
    values = [1, 2, 3, 4, 5, 6]
    assert moving_average(values, 3) == [None, None, 2.0, 3.0, 4.0, 5.0]
    assert moving_average([], 5) == []


def test_load_series_uses_only_days_up_to_cutoff_and_computes_ma():
    db = duckdb.connect()
    db.execute(
        "CREATE TABLE company_daily (stock_id VARCHAR, day DATE, close DOUBLE, turnover BIGINT)"
    )
    rows = [
        ("1216", date(2022, 10, 3), 10.0, 100),
        ("1216", date(2022, 10, 4), 11.0, 110),
        ("1216", date(2022, 10, 5), 12.0, 120),
        ("1216", date(2022, 10, 6), 13.0, 130),
        ("1216", date(2022, 10, 7), 14.0, 140),
        ("1216", date(2022, 10, 11), 15.0, 150),
        ("1216", date(2022, 10, 12), 999.0, 999),
    ]
    db.executemany("INSERT INTO company_daily VALUES (?, ?, ?, ?)", rows)
    payload = {
        "dates": [{
            "date": "2022-10-12",
            "market": {"taiex": {"previous_session": "2022-10-11"}},
            "stocks": [{"code": "1216"}],
        }],
    }
    series = load_series(db, payload)
    item = series["2022-10-12"]["stocks"]["1216"]
    assert series["2022-10-12"]["cutoff"] == "2022-10-11"
    assert item["days"][-1] == "2022-10-11"
    assert item["close"][-1] == 15.0
    assert "2022-10-12" not in item["days"]
    assert item["ma5"][-1] == pytest.approx(13.0)
    assert item["ma20"][-1] is None
    assert item["ma60"][-1] is None
    assert item["turnover"][-1] == 150


def test_load_series_rejects_cutoff_not_before_decision_and_invalid_close():
    db = duckdb.connect()
    db.execute(
        "CREATE TABLE company_daily (stock_id VARCHAR, day DATE, close DOUBLE, turnover BIGINT)"
    )
    payload = {
        "dates": [{
            "date": "2022-10-12",
            "market": {"taiex": {"previous_session": "2022-10-12"}},
            "stocks": [{"code": "1216"}],
        }],
    }
    with pytest.raises(ValueError, match="不得晚於或等於決策日"):
        load_series(db, payload)

    db.execute("INSERT INTO company_daily VALUES ('1216', DATE '2022-10-11', 0, 100)")
    payload["dates"][0]["market"]["taiex"]["previous_session"] = "2022-10-11"
    with pytest.raises(ValueError, match="收盤價無效"):
        load_series(db, payload)


def test_build_observatory_keeps_display_payload_and_marks_readonly():
    payload = _small_payload()
    series = {"2022-10-12": {"cutoff": "2022-10-11", "stocks": {}}}
    bundle = build_observatory(payload, series)
    assert bundle["schema"] == 1
    assert bundle["scope"] == OBSERVATORY_SCOPE
    assert bundle["ui"]["readonly"] is True
    assert bundle["ui"]["writes"] == []
    assert bundle["ui"]["has_ohlc"] is False
    assert bundle["ui"]["version"] == UI_VERSION
    assert bundle["ui"]["layout"] == "dashboard-tabs-sidebar"
    assert bundle["display"] is payload
    assert bundle["series"] is series
    assert bundle["names"] == {"1216": KNOWN_NAMES["1216"]}
    assert bundle["provenance"]["observatory_code_sha256"]
    assert bundle["help"]["schema"] == 1
    assert bundle["universe"] == [{
        "code": "1216", "name": "統一", "group": "未分類", "segment": "", "my_watchlist": True,
    }]
    assert bundle["watchlist"]["default"] == ["1216"]
    assert bundle["watchlist"]["universe_count"] == 1
    assert bundle["market_series"] == {}
    assert bundle["metrics"]["2022-10-12"]["1216"] == {
        "r20": None, "r60": None, "above_ma20": None, "above_ma60": None,
    }
    assert bundle["industry"]["2022-10-12"][0]["group"] == "未分類"


def test_observatory_html_is_self_contained_and_escapes_embedded_data():
    payload = _small_payload()
    bundle = build_observatory(
        payload,
        {"2022-10-12": {"cutoff": "2022-10-11", "stocks": {}}},
        names={"1216": "</script><script>alert(1)</script>"},
    )
    html = render_observatory(bundle)
    assert html.count("<script") == 2
    assert "<script src=" not in html
    assert "<link" not in html
    assert "</script><script>alert(1)" not in html
    assert "\\u003c/script\\u003e" in html
    for marker in (
        "sidebar", "date-tabs", "capital-input", "lab-summary", "watchlist-stat",
        "export-watchlist", "reset-watchlist", "quick-search-select",
        "tab-btn-market", "tab-btn-industry", "tab-btn-selection",
        "tab-btn-xray", "tab-btn-verification", "panel-market", "panel-industry",
        "panel-selection", "panel-xray", "panel-verification",
        "market-chart-wrap", "selection-table-wrap", "xray-detail", "data-status",
        "search-input", "page-help-btn", "help-center-btn", "guide-open-btn",
        "help-drawer", "help-center-modal", "guide-modal",
        "observatory-data", "資料與版本",
    ):
        assert marker in html
    assert "http://" not in html.split('<script type="application/json"')[0]
    assert "https://" not in html.split('<script type="application/json"')[0]


def test_help_payload_covers_visible_terms_aliases_pages_and_sources():
    help_data = help_payload()
    terms = help_data["terms"]
    expected = {
        "exposure", "state", "drawdown", "sox", "sox_five", "sox_new",
        "pressure", "market_impact", "sox_impact", "pairs", "liquidity",
        "turnover", "relative", "evidence", "stale", "recovery", "close",
        "ma5", "ma20", "ma60", "chart", "ledger", "historical",
        "watchlist", "r20", "r60", "breadth", "industry",
    }
    assert expected <= set(terms)
    assert help_data["schema"] == 1
    assert help_data["meta"]["content_version"] == "help-r1.1-20261220"
    assert help_data["meta"]["reviewed_on"] == "2026-12-20"
    assert set(help_data["pages"]) == {
        "market", "industry", "selection", "xray", "verification", "help",
    }
    assert len(help_data["guide"]) == 4
    for term in terms.values():
        assert term["title"] and term["short"] and term["example"]
        assert term["misconception"] and term["detail"]
        assert isinstance(term["aliases"], list)
    assert "月線" in terms["ma20"]["aliases"]
    assert "MDD" in terms["exposure"]["aliases"] or "回撤" in terms["drawdown"]["aliases"]
    assert "自選" in terms["watchlist"]["aliases"]
    for source in help_data["sources"].values():
        assert source["url"].startswith("https://")
        assert source["label"] and source["note"]


def test_read_display_bundle_verifies_hashes_and_old_display_render_is_stable(tmp_path):
    payload, manifest_id = read_display_bundle(DISPLAY_TRIAL)
    assert manifest_id == digest((DISPLAY_TRIAL / "manifest.json").read_bytes())
    assert payload["schema"] == 1
    # R0 基線：用舊 payload 重繪必須與已提交的 D0 頁面逐位元一致。
    assert render_display(payload) == (DISPLAY_TRIAL / "index.html").read_text(encoding="utf-8")

    broken = tmp_path / "display"
    shutil.copytree(DISPLAY_TRIAL, broken)
    data = json.loads((broken / "display.json").read_text(encoding="utf-8"))
    data["dates"][0]["market"]["state"] = "常態"
    (broken / "display.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="display.json 雜湊不一致"):
        read_display_bundle(broken)

    (broken / "display.json").unlink()
    with pytest.raises(ValueError, match="缺少 manifest.json 或 display.json"):
        read_display_bundle(broken)


def test_write_observatory_is_reproducible_readonly_and_refuses_overwrite(tmp_path):
    payload = _small_payload()
    series = {"2022-10-12": {"cutoff": "2022-10-11", "stocks": {}}}
    bundle = build_observatory(payload, series)
    first, second = tmp_path / "first", tmp_path / "second"
    write_observatory(first, bundle)
    write_observatory(second, bundle)
    assert sorted(path.name for path in first.iterdir()) == [
        "index.html", "manifest.json", "observatory.json",
    ]
    assert (first / "index.html").read_bytes() == (second / "index.html").read_bytes()
    assert (first / "observatory.json").read_bytes() == (second / "observatory.json").read_bytes()
    manifest = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["readonly"] is True
    assert manifest["ui_version"] == UI_VERSION
    assert manifest["dates"] == ["2022-10-12"]
    assert manifest["help_terms"] == len(help_payload()["terms"])
    assert manifest["files"]["index.html"] == digest((first / "index.html").read_bytes())
    assert manifest["files"]["observatory.json"] == digest((first / "observatory.json").read_bytes())
    assert not list(first.rglob("*.jsonl"))
    with pytest.raises(ValueError, match="輸出目錄已存在"):
        write_observatory(first, bundle)


def test_observe_cli_replays_fixed_cases_and_does_not_touch_ledger(tmp_path, monkeypatch):
    base_args = [
        "stock-research", "observe",
        "--snapshot", str(ROOT / "data" / "market-2011-2023"),
        "--companies", str(ROOT / "data" / "companies-2022"),
        "--evidence", str(ROOT / "examples" / "company-evidence-2022.csv"),
        "--date", "2022-10-12", "--date", "2022-11-16",
    ]
    first, second = tmp_path / "first", tmp_path / "second"
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    for output in (first, second):
        monkeypatch.setattr(sys, "argv", base_args + ["--output", str(output)])
        cli.main()

    assert (first / "index.html").read_bytes() == (second / "index.html").read_bytes()
    assert (first / "observatory.json").read_bytes() == (second / "observatory.json").read_bytes()
    manifest = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["readonly"] is True
    assert manifest["market_snapshot_sha256"].startswith("b827cef3687b57e4")
    assert manifest["company_snapshot_sha256"].startswith("852fdc0e2f68b86e")
    assert manifest["evidence_sha256"].startswith("57812a4e9c68f107")
    assert manifest["files"]["index.html"] == digest((first / "index.html").read_bytes())
    assert not (workdir / "data").exists()

    bundle = json.loads((first / "observatory.json").read_text(encoding="utf-8"))
    assert bundle["ui"]["readonly"] is True
    assert bundle["names"] == {"1216": "統一", "2330": "台積電"}
    day1, day2 = bundle["display"]["dates"]
    assert day1["market"]["state"] == "最高風險"
    assert day1["market"]["target_label"] == "0%"
    assert [stock["price"]["rating"] for stock in day1["stocks"]] == ["低", "中"]
    assert day2["market"]["state"] == "修復"
    assert day2["market"]["target_label"] == "50%"
    assert [stock["price"]["rating"] for stock in day2["stocks"]] == ["低", "高"]
    assert bundle["series"]["2022-10-12"]["cutoff"] == "2022-10-11"
    assert bundle["series"]["2022-11-16"]["cutoff"] == "2022-11-15"
    for day in ("2022-10-12", "2022-11-16"):
        for code in ("1216", "2330"):
            series = bundle["series"][day]["stocks"][code]
            assert series["days"][-1] <= bundle["series"][day]["cutoff"]
            assert len(series["days"]) == len(series["close"]) == len(series["ma20"])
            assert series["ma5"][-1] is not None and series["ma60"][-1] is not None
    html = (first / "index.html").read_text(encoding="utf-8")
    assert "2024–2025 保留期未開啟" in html
    assert "不是 K 線圖" in html
    assert re.search(r'"readonly":\s*true', html)

    with pytest.raises(ValueError, match="輸出目錄已存在"):
        write_observatory(first, bundle)


def test_observe_cli_rejects_malformed_name(tmp_path, monkeypatch, capsys):
    output = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", [
        "stock-research", "observe",
        "--snapshot", str(ROOT / "data" / "market-2011-2023"),
        "--companies", str(ROOT / "data" / "companies-2022"),
        "--date", "2022-10-12",
        "--name", "2330",
        "--output", str(output),
    ])
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 1
    assert "--name 格式" in capsys.readouterr().err
    assert not output.exists()


def test_read_watchlist_parses_flags_and_rejects_bad_files(tmp_path):
    rows, checksum = read_watchlist(WATCHLIST)
    assert len(rows) == 59
    assert len(checksum) == 64
    selected = [row["code"] for row in rows if row["my_watchlist"]]
    assert len(selected) == 10
    assert set(selected) == {
        "2330", "2317", "2454", "2303", "2412", "2609", "1301", "2002", "1216", "3037",
    }
    by_code = {row["code"]: row for row in rows}
    assert by_code["2330"]["name"] == "台積電"
    assert by_code["2330"]["group"] == "半導體"
    assert by_code["2317"]["my_watchlist"] is True

    minimal = tmp_path / "minimal.csv"
    minimal.write_text("\ufeffcode,name,my_watchlist\n2330,台積電,是\n1216,統一,0\n", encoding="utf-8")
    rows, _ = read_watchlist(minimal)
    assert [(row["code"], row["group"], row["my_watchlist"]) for row in rows] == [
        ("2330", "未分類", True), ("1216", "未分類", False),
    ]

    cases = {
        "missing_code.csv": "name,my_watchlist\n台積電,1\n",
        "unknown_col.csv": "code,foo\n2330,x\n",
        "duplicate.csv": "code\n2330\n2330\n",
        "empty.csv": "code,name,group,segment,my_watchlist\n",
        "ragged.csv": "code,name\n2330,台積電,extra\n",
    }
    for filename, content in cases.items():
        path = tmp_path / filename
        path.write_text(content, encoding="utf-8")
        with pytest.raises(ValueError):
            read_watchlist(path)


def test_load_market_series_respects_cutoff_and_validates_close():
    db = duckdb.connect()
    db.execute("CREATE TABLE taiex (day DATE, close DOUBLE)")
    db.executemany("INSERT INTO taiex VALUES (?, ?)", [
        (date(2022, 10, 3), 13000.0),
        (date(2022, 10, 4), 13100.0),
        (date(2022, 10, 5), 13200.0),
        (date(2022, 10, 11), 13300.0),
        (date(2022, 10, 12), 99999.0),
    ])
    payload = {"dates": [{
        "date": "2022-10-12",
        "market": {"taiex": {"previous_session": "2022-10-11"}},
    }]}
    result = load_market_series(db, payload)["2022-10-12"]
    assert result["cutoff"] == "2022-10-11"
    assert result["days"] == ["2022-10-03", "2022-10-04", "2022-10-05", "2022-10-11"]
    assert result["close"][-1] == 13300.0
    assert result["ma20"] == [None, None, None, None]
    assert "2022-10-12" not in result["days"]

    db.execute("UPDATE taiex SET close = 0 WHERE day = DATE '2022-10-11'")
    with pytest.raises(ValueError, match="台股大盤"):
        load_market_series(db, payload)

    payload["dates"][0]["market"]["taiex"]["previous_session"] = None
    empty = load_market_series(db, payload)["2022-10-12"]
    assert empty == {"cutoff": None, "days": [], "close": [], "ma20": [], "ma60": []}


def test_derive_stock_metrics_and_industry_stats_handle_missing_data():
    def series_of(closes):
        return {
            "days": [f"2022-01-{i + 1:02d}" for i in range(len(closes))],
            "close": closes,
            "ma20": moving_average(closes, 20),
            "ma60": moving_average(closes, 60),
        }

    up = [float(i + 1) for i in range(70)]           # 第 70 天收盤 70，r20=20/50-1，站上 MA20/60
    down = [float(70 - i) for i in range(70)]        # 第 70 天收盤 1，r20=1/21-1，跌破均線
    series = {"stocks": {"A": series_of(up), "B": series_of(down), "C": series_of([10.0, 11.0])}}
    universe = [
        {"code": "A", "group": "半導體"},
        {"code": "B", "group": "半導體"},
        {"code": "C", "group": "傳產"},
        {"code": "D", "group": "傳產"},
    ]
    metrics = derive_stock_metrics(series, universe)
    assert metrics["A"]["r20"] == pytest.approx(70 / 50 - 1)
    assert metrics["A"]["r60"] == pytest.approx(70 / 10 - 1)
    assert metrics["A"]["above_ma20"] is True and metrics["A"]["above_ma60"] is True
    assert metrics["B"]["above_ma20"] is False and metrics["B"]["above_ma60"] is False
    assert metrics["C"] == {"r20": None, "r60": None, "above_ma20": None, "above_ma60": None}
    assert metrics["D"] == {"r20": None, "r60": None, "above_ma20": None, "above_ma60": None}

    stats = derive_industry_stats(metrics, universe)
    assert [item["group"] for item in stats] == ["半導體", "傳產"]
    semi, trad = stats
    assert semi["count"] == 2 and semi["with_series"] == 2
    assert semi["r20"] == pytest.approx(((70 / 50 - 1) + (1 / 21 - 1)) / 2)
    assert semi["above_ma20_pct"] == pytest.approx(0.5)
    assert trad["count"] == 2 and trad["with_series"] == 2
    assert trad["r20"] is None and trad["above_ma20_pct"] is None


def test_observe_cli_with_watchlist_builds_59_stock_universe(tmp_path, monkeypatch):
    output = tmp_path / "obs59"
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    monkeypatch.setattr(sys, "argv", [
        "stock-research", "observe",
        "--snapshot", str(ROOT / "data" / "market-2011-2023"),
        "--companies", str(ROOT / "data" / "companies-panel-expanded-2022"),
        "--evidence", str(ROOT / "examples" / "company-evidence-2022.csv"),
        "--watchlist", str(WATCHLIST),
        "--date", "2022-10-12", "--date", "2022-11-16",
        "--output", str(output),
    ])
    cli.main()

    bundle = json.loads((output / "observatory.json").read_text(encoding="utf-8"))
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert bundle["ui"]["readonly"] is True
    assert len(bundle["universe"]) == 59
    assert len(bundle["names"]) == 59
    assert bundle["names"]["2330"] == "台積電"
    assert bundle["watchlist"]["source"] == str(WATCHLIST)
    assert bundle["watchlist"]["universe_count"] == 59
    assert bundle["watchlist"]["default_count"] == 10
    assert len(bundle["watchlist"]["default"]) == 10
    assert bundle["provenance"]["watchlist_sha256"] == manifest["watchlist_sha256"]
    assert manifest["universe_count"] == 59
    assert manifest["default_watchlist_count"] == 10
    assert manifest["files"]["index.html"] == digest((output / "index.html").read_bytes())
    assert manifest["files"]["observatory.json"] == digest((output / "observatory.json").read_bytes())
    assert not list(output.rglob("*.jsonl"))
    assert not (workdir / "data").exists()

    day1, day2 = bundle["display"]["dates"]
    assert day1["market"]["state"] == "最高風險" and day1["market"]["target_label"] == "0%"
    assert day2["market"]["state"] == "修復" and day2["market"]["target_label"] == "50%"
    assert len(day1["stocks"]) == 59 and len(day2["stocks"]) == 59
    for date_key in ("2022-10-12", "2022-11-16"):
        ms = bundle["market_series"][date_key]
        assert ms["days"][-1] <= bundle["series"][date_key]["cutoff"]
        assert len(ms["days"]) == len(ms["close"]) == len(ms["ma20"]) == len(ms["ma60"])
        metrics = bundle["metrics"][date_key]
        assert len(metrics) == 59
        assert all(set(item) == {"r20", "r60", "above_ma20", "above_ma60"} for item in metrics.values())
        assert metrics["2330"]["r20"] is not None
        stats = bundle["industry"][date_key]
        assert sum(item["count"] for item in stats) == 59
        assert all(set(item) == {
            "group", "count", "with_series", "r20", "r60", "above_ma20_pct",
        } for item in stats)
        for item in stats:
            assert item["group"] != "未分類"
    assert bundle["metrics"]["2022-10-12"]["2330"]["above_ma20"] is False

    html = (output / "index.html").read_text(encoding="utf-8")
    assert "2024–2025 保留期未開啟" in html
    assert "尚未接入" in html
    assert "不是 K 線圖" in html
    assert "config/watchlist.csv" in html
    assert "stock-research-watchlist-observatory-r1.1" in html
    assert re.search(r'"readonly":\s*true', html)


def test_observe_cli_rejects_watchlist_without_companies(tmp_path, monkeypatch, capsys):
    output = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", [
        "stock-research", "observe",
        "--snapshot", str(ROOT / "data" / "market-2011-2023"),
        "--watchlist", str(WATCHLIST),
        "--date", "2022-10-12",
        "--output", str(output),
    ])
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 1
    assert "--watchlist 須搭配 --companies" in capsys.readouterr().err
    assert not output.exists()
