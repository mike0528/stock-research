import json
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import duckdb
import pytest

from stock_research import cli, daily
from stock_research.company_data import read_companies
from stock_research.daily import daily_run
from stock_research.data import read_snapshot
from stock_research.forward_ledger import read_decisions


TAIPEI = ZoneInfo("Asia/Taipei")
DECISION = date(2024, 1, 8)  # Monday
START = DECISION - timedelta(days=550)
LAST = date(2024, 1, 5)  # Friday
EVIDENCE = Path(__file__).parents[1] / "examples" / "company-evidence-2022.csv"


def _business_days(start, end):
    days, day = [], start
    while day <= end:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


SESSIONS = _business_days(START, LAST)


def _market_tables():
    taiex, total_return, etf, sox = [], [], [], []
    for index, day in enumerate(SESSIONS):
        close = 10000.0 + index * 5.0
        previous = close - 5.0 if index else close
        taiex.append({
            "date": str(day), "stock_id": "TAIEX",
            "open": f"{previous:.2f}", "max": f"{close + 1:.2f}",
            "min": f"{previous - 1:.2f}", "close": f"{close:.2f}",
            "spread": "5.00", "Trading_Volume": "1000000",
            "Trading_money": "100000000",
        })
        total_return.append({
            "date": str(day), "stock_id": "TAIEX",
            "price": f"{close * 1.1:.2f}",
        })
        etf_close = 50.0 + index * 0.05
        etf_previous = etf_close - 0.05 if index else etf_close
        etf.append({
            "date": str(day), "stock_id": "0050",
            "open": f"{etf_previous:.2f}", "max": f"{etf_close + 0.1:.2f}",
            "min": f"{etf_previous - 0.1:.2f}", "close": f"{etf_close:.2f}",
            "spread": "0.05", "Trading_Volume": "1000000",
            "Trading_money": "50000000",
        })
        sox.append({
            "date": str(day), "stock_id": "^SOX",
            "Close": f"{3000.0 + index * 2.0:.2f}",
        })
    dividend_day = SESSIONS[-30]
    return {
        ("TaiwanStockPrice", "TAIEX"): taiex,
        ("TaiwanStockTotalReturnIndex", "TAIEX"): total_return,
        ("TaiwanStockPrice", "0050"): etf,
        ("TaiwanStockDividend", "0050"): [{
            "date": str(dividend_day), "stock_id": "0050",
            "CashExDividendTradingDate": str(dividend_day),
            "CashDividendPaymentDate": str(dividend_day + timedelta(days=15)),
            "CashEarningsDistribution": "1.0", "CashStatutorySurplus": "0",
        }],
        ("TaiwanStockDividendResult", "0050"): [{
            "date": str(dividend_day), "stock_id": "0050",
            "stock_or_cache_dividend": "息",
            "stock_and_cache_dividend": "1.0", "reference_price": "50.00",
        }],
        ("TaiwanStockSplitPrice", "0050"): [{
            "date": str(SESSIONS[100]), "stock_id": "0050",
            "before_price": "60.00", "after_price": "15.00", "type": "分割",
        }],
        ("USStockPrice", "^SOX"): sox,
    }


def _company_tables():
    tables = {}
    for code in ("1216", "2330"):
        prices = [{
            "date": str(day), "stock_id": code, "close": "100.00",
            "spread": "0.00", "Trading_Volume": "1000000",
            "Trading_money": "100000000",
        } for day in SESSIONS]
        tables[("TaiwanStockPrice", code)] = prices
        tables[("TaiwanStockDividendResult", code)] = []
        tables[("TaiwanStockSplitPrice", code)] = []
        tables[("TaiwanStockCapitalReductionReferencePrice", code)] = []
    return tables


class FakeFinMind:
    """依 URL 的 dataset、data_id 與日期範圍回傳可控的假 FinMind 資料。"""

    def __init__(self):
        self.tables = _market_tables()
        self.tables.update(_company_tables())
        self.calls = []
        self.fail = None

    def __call__(self, url):
        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        if parsed.netloc == "www.twse.com.tw":
            year = query["date"][0][:4]
            self.calls.append(("holidays", year))
            return json.dumps({
                "stat": "ok", "date": f"{year}0101",
                "title": f"{year} 年市場開休市日期（測試）", "data": [],
            }).encode("utf-8")
        dataset = query["dataset"][0]
        data_id = query["data_id"][0]
        start = date.fromisoformat(query["start_date"][0])
        end = date.fromisoformat(query["end_date"][0])
        self.calls.append((dataset, data_id, start, end))
        if self.fail == (dataset, data_id):
            raise OSError("network down")
        rows = []
        for row in self.tables.get((dataset, data_id), []):
            day = date.fromisoformat(
                row.get("date") or row["CashExDividendTradingDate"]
            )
            if start <= day <= end:
                rows.append(row)
        return json.dumps({"status": 200, "msg": "ok", "data": rows}).encode("utf-8")


def _run(tmp_path, fetch, *, decision_day=DECISION, now=None, name="run",
         evidence=None, snapshot_root=None, ledger_dir=None):
    return daily_run(
        output=tmp_path / f"out-{name}",
        snapshot_root=snapshot_root or tmp_path / "snapshots",
        ledger_dir=ledger_dir or tmp_path / "ledger",
        decision_day=decision_day,
        evidence=evidence,
        now=now or datetime(2024, 1, 6, 18, 0, tzinfo=TAIPEI),
        fetch=fetch,
    )


def test_preview_publishes_verifiable_snapshots_and_daily_page(tmp_path):
    fetch = FakeFinMind()
    summary = _run(tmp_path, fetch, decision_day=None, evidence=EVIDENCE)

    assert summary["decision_day"] == "2024-01-08"
    assert summary["state"] == "常態"
    assert summary["target_exposure"] == 1.0
    assert summary["checks_ok"] is True
    assert summary["warnings"] == []
    assert summary["data_cutoff"] == "2024-01-06T05:00:00+08:00"
    assert summary["ledger"]["status"] == "skipped"
    assert "執行日" in summary["ledger"]["reason"]
    assert not (tmp_path / "ledger" / "decisions.jsonl").exists()

    market_path = Path(summary["market_snapshot"])
    company_path = Path(summary["company_snapshot"])
    with duckdb.connect(config={"TimeZone": "UTC"}) as db:
        manifest, snapshot_id = read_snapshot(market_path, db)
        assert snapshot_id == summary["market_snapshot_sha256"]
        company_manifest, company_id = read_companies(
            company_path, snapshot_id, db,
        )
        assert company_id == summary["company_snapshot_sha256"]
        taiex_last = db.execute(
            "SELECT day, close FROM taiex ORDER BY day DESC LIMIT 2",
        ).fetchall()
        assert taiex_last[0] == (DECISION, None)
        assert taiex_last[1][0] == LAST and taiex_last[1][1] is not None
        total_last = db.execute(
            "SELECT day, close FROM taiex_total_return ORDER BY day DESC LIMIT 2",
        ).fetchall()
        assert total_last[0] == (DECISION, None)
        etf_last = db.execute(
            "SELECT max(day) FROM etf",
        ).fetchone()[0]
        assert etf_last == LAST
    assert manifest["daily"]["decision_day"] == "2024-01-08"
    assert manifest["daily"]["data_through"] == str(LAST)
    assert manifest["daily"]["checks"]["ok"] is True
    assert manifest["tables"]["taiex"]["last"] == "2024-01-08"
    assert company_manifest["start"] == str(SESSIONS[0])
    assert company_manifest["end"] == "2024-01-08"
    assert company_manifest["coverage"]["1216"]["last"] == str(LAST)
    assert company_manifest["coverage"]["2330"]["last"] == str(LAST)

    output = tmp_path / "out-run"
    page = (output / "index.html").read_text(encoding="utf-8")
    payload = json.loads((output / "display.json").read_text(encoding="utf-8"))
    display_manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert display_manifest["mode"] == "daily"
    assert display_manifest["daily"]["ledger_status"] == "skipped"
    assert display_manifest["daily"]["check_ok"] is True
    assert payload["dates"][0]["market"]["state"] == "常態"
    assert payload["dates"][0]["market"]["target_exposure"] == 1.0
    assert [stock["code"] for stock in payload["dates"][0]["stocks"]] == ["1216", "2330"]
    assert payload["dates"][0]["stocks"][0]["price"]["cutoff_label"] == f"{LAST} 收盤"
    assert payload["daily"]["data_cutoff"] == "2024-01-06T05:00:00+08:00"
    assert payload["daily"]["checks"]["sox_available_at"] == "2024-01-06T05:00:00+08:00"
    assert payload["provenance"]["evidence"]["path"] == str(EVIDENCE)
    assert "台股盤前研究｜每日運行" in page
    assert "每日盤前快照" in page
    assert "未寫入（僅預覽）" in page
    assert "固定快照重播" not in page


def test_ledger_records_only_inside_premarket_window_and_is_idempotent(tmp_path):
    fetch = FakeFinMind()
    first = _run(
        tmp_path, fetch, name="first",
        now=datetime(2024, 1, 8, 8, 31, tzinfo=TAIPEI),
    )
    assert first["ledger"]["status"] == "recorded"
    decisions_path = tmp_path / "ledger" / "decisions.jsonl"
    records = read_decisions(decisions_path)
    assert len(records) == 1
    record = records[0]
    assert record["prediction_id"] == "daily-fixed-base-2024-01-08"
    assert record["mode"] == "fixed" and record["scenario_id"] == "base"
    assert record["rule_set"] == "market-risk-v1"
    assert record["decision_at"] == "2024-01-08T08:30:00+08:00"
    assert record["recorded_at"] == "2024-01-08T08:31:00+08:00"
    assert record["data_cutoff"] == "2024-01-06T05:00:00+08:00"
    assert record["market_snapshot_sha256"] == first["market_snapshot_sha256"]
    assert record["company_snapshot_sha256"] == first["company_snapshot_sha256"]
    assert record["horizons"] == [5, 20, 60]
    assert record["parameters"]["market_data_through"] == "2024-01-05"
    assert record["parameters"]["sox_latest_day"] == "2024-01-05"
    assert record["parameters"]["sox_available_at"] == "2024-01-06T05:00:00+08:00"
    assert record["evaluation"] == {
        "entry_basis": "decision_session_close",
        "return_basis": "price_only",
        "cost_model": None,
    }
    assert [(item["subject"], item["metric"]) for item in record["predictions"]] == [
        ("MARKET", "market_state_and_target"),
        ("1216", "observation"),
        ("2330", "observation"),
    ]
    assert record["predictions"][0]["value"]["state"] == "常態"
    assert record["predictions"][0]["value"]["target_exposure"] == 1.0
    assert first["display"]
    page = (tmp_path / "out-first" / "index.html").read_text(encoding="utf-8")
    assert "已寫入前瞻帳本" in page
    assert "寫入時間 2024-01-08T08:31:00+08:00" in page

    original = decisions_path.read_bytes()
    second = _run(
        tmp_path, FakeFinMind(), name="second",
        now=datetime(2024, 1, 8, 8, 32, tzinfo=TAIPEI),
    )
    assert second["ledger"]["status"] == "already_recorded"
    assert second["ledger"]["prediction_id"] == record["prediction_id"]
    assert second["ledger"]["existing_market_snapshot_sha256"] == (
        first["market_snapshot_sha256"]
    )
    assert "不同" in second["ledger"]["note"]
    assert decisions_path.read_bytes() == original
    assert len(read_decisions(decisions_path)) == 1


def test_before_decision_time_previews_without_writing_ledger(tmp_path):
    summary = _run(
        tmp_path, FakeFinMind(),
        now=datetime(2024, 1, 8, 8, 20, tzinfo=TAIPEI),
    )
    assert summary["checks_ok"] is True
    assert summary["ledger"]["status"] == "skipped"
    assert "早於決策時點 08:30" in summary["ledger"]["reason"]
    assert not (tmp_path / "ledger" / "decisions.jsonl").exists()
    assert (tmp_path / "out-run" / "index.html").exists()


def test_same_day_after_open_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="已開盤"):
        _run(
            tmp_path, FakeFinMind(),
            now=datetime(2024, 1, 8, 9, 0, tzinfo=TAIPEI),
        )
    assert not (tmp_path / "out-run").exists()
    assert not (tmp_path / "ledger" / "decisions.jsonl").exists()


def test_rejects_short_lookback(tmp_path):
    with pytest.raises(ValueError, match="回看日數至少需 400"):
        daily_run(
            output=tmp_path / "out-short",
            snapshot_root=tmp_path / "snapshots",
            ledger_dir=tmp_path / "ledger",
            decision_day=DECISION,
            now=datetime(2024, 1, 6, 18, 0, tzinfo=TAIPEI),
            fetch=FakeFinMind(),
            lookback_days=399,
        )
    assert not list(tmp_path.glob("out-*"))
    assert not (tmp_path / "snapshots").exists()


def test_rejects_backfill_and_non_trading_decision_day(tmp_path):
    with pytest.raises(ValueError, match="早於今天"):
        _run(
            tmp_path, FakeFinMind(), decision_day=date(2024, 1, 5),
            now=datetime(2024, 1, 6, 18, 0, tzinfo=TAIPEI),
        )
    with pytest.raises(ValueError, match="不是台股交易日"):
        _run(
            tmp_path, FakeFinMind(), decision_day=date(2024, 1, 6),
            now=datetime(2024, 1, 5, 18, 0, tzinfo=TAIPEI),
        )
    assert not list(tmp_path.glob("out-*"))


def test_rejects_decision_day_or_future_market_rows(tmp_path):
    fetch = FakeFinMind()
    fetch.tables[("TaiwanStockPrice", "TAIEX")].append({
        "date": str(DECISION), "stock_id": "TAIEX",
        "open": "100.00", "max": "101.00", "min": "99.00", "close": "100.50",
        "spread": "0.50", "Trading_Volume": "1000000", "Trading_money": "100000000",
    })
    with pytest.raises(ValueError, match="決策日或之後"):
        _run(tmp_path, fetch)
    assert not list(tmp_path.glob("out-*"))
    assert not (tmp_path / "snapshots").exists()


def test_rejects_decision_day_sox_and_company_rows(tmp_path):
    fetch = FakeFinMind()
    fetch.tables[("USStockPrice", "^SOX")].append({
        "date": str(DECISION), "stock_id": "^SOX", "Close": "3100.00",
    })
    with pytest.raises(ValueError, match="sox 含決策日或之後"):
        _run(tmp_path, fetch, name="sox")

    fetch = FakeFinMind()
    fetch.tables[("TaiwanStockPrice", "2330")].append({
        "date": str(DECISION), "stock_id": "2330", "close": "101.00",
        "spread": "1.00", "Trading_Volume": "1000000", "Trading_money": "100000000",
    })
    with pytest.raises(ValueError, match="2330 個股行情含決策日或之後"):
        _run(tmp_path, fetch, name="company")
    assert not list(tmp_path.glob("out-*"))


@pytest.mark.parametrize(
    ("keys", "message"),
    [
        ([("TaiwanStockPrice", "TAIEX")], "交易日不一致"),
        ([("TaiwanStockPrice", "TAIEX"), ("TaiwanStockTotalReturnIndex", "TAIEX"),
          ("TaiwanStockPrice", "0050")], "台股行情截止"),
        ([("TaiwanStockTotalReturnIndex", "TAIEX")], "交易日不一致"),
        ([("TaiwanStockPrice", "0050")], "0050 行情截止"),
    ],
)
def test_rejects_stale_or_inconsistent_market_data(tmp_path, keys, message):
    fetch = FakeFinMind()
    for key in keys:
        fetch.tables[key] = fetch.tables[key][:-1]
    with pytest.raises(ValueError, match=message):
        _run(tmp_path, fetch)
    assert not list(tmp_path.glob("out-*"))
    assert not (tmp_path / "snapshots").exists()


def test_rejects_stale_company_and_duplicate_market_rows(tmp_path):
    fetch = FakeFinMind()
    fetch.tables[("TaiwanStockPrice", "1216")] = fetch.tables[
        ("TaiwanStockPrice", "1216")
    ][:-1]
    with pytest.raises(ValueError, match="1216 個股行情截止"):
        _run(tmp_path, fetch, name="stale-company")
    assert not (tmp_path / "snapshots").exists()

    fetch = FakeFinMind()
    rows = fetch.tables[("TaiwanStockPrice", "TAIEX")]
    rows.append(dict(rows[-1]))
    with pytest.raises(ValueError, match="重複"):
        _run(tmp_path, fetch, name="duplicate")


def test_stale_sox_shows_insufficient_data_and_skips_ledger(tmp_path):
    fetch = FakeFinMind()
    cutoff = DECISION - timedelta(days=15)
    fetch.tables[("USStockPrice", "^SOX")] = [
        row for row in fetch.tables[("USStockPrice", "^SOX")]
        if date.fromisoformat(row["date"]) <= cutoff
    ]
    summary = _run(
        tmp_path, fetch,
        now=datetime(2024, 1, 8, 8, 31, tzinfo=TAIPEI),
    )
    assert summary["checks_ok"] is False
    assert any("費半" in item for item in summary["warnings"])
    assert summary["state"] == "資料不足"
    assert summary["target_exposure"] is None
    assert summary["ledger"]["status"] == "skipped"
    assert "資料檢查未全部通過" in summary["ledger"]["reason"]
    assert not (tmp_path / "ledger" / "decisions.jsonl").exists()

    payload = json.loads(
        (tmp_path / "out-run" / "display.json").read_text(encoding="utf-8")
    )
    assert payload["dates"][0]["market"]["state"] == "資料不足"
    assert payload["dates"][0]["market"]["target_exposure"] is None
    assert payload["daily"]["checks"]["sox_fresh"] is False
    page = (tmp_path / "out-run" / "index.html").read_text(encoding="utf-8")
    assert "有警告" in page
    assert "過期或無資料（不沿用舊值）" in page
    assert "未寫入（資料檢查未通過）" in page
    assert "資料不足" in page


def test_missing_sox_marks_insufficient_data_and_skips_ledger(tmp_path):
    fetch = FakeFinMind()
    fetch.tables[("USStockPrice", "^SOX")] = []
    summary = _run(
        tmp_path, fetch,
        now=datetime(2024, 1, 8, 8, 31, tzinfo=TAIPEI),
    )
    assert summary["checks_ok"] is False
    assert any("費半" in item for item in summary["warnings"])
    assert summary["state"] == "資料不足"
    assert summary["target_exposure"] is None
    assert summary["ledger"]["status"] == "skipped"
    assert not (tmp_path / "ledger" / "decisions.jsonl").exists()
    payload = json.loads(
        (tmp_path / "out-run" / "display.json").read_text(encoding="utf-8")
    )
    assert payload["daily"]["checks"]["sox_latest_day"] is None
    assert payload["daily"]["checks"]["sox_fresh"] is False
    page = (tmp_path / "out-run" / "index.html").read_text(encoding="utf-8")
    assert "未寫入（資料檢查未通過）" in page
    assert "資料不足" in page


def test_finmind_token_is_sent_only_in_request_url(monkeypatch, tmp_path):
    monkeypatch.setenv("FINMIND_TOKEN", "secret-token")
    seen = []
    fake = FakeFinMind()

    def fetch(url):
        seen.append(url)
        return fake(url)

    summary = _run(tmp_path, fetch, name="token", evidence=EVIDENCE)
    finmind = [url for url in seen if "api.finmindtrade.com" in url]
    assert finmind and all("token=secret-token" in url for url in finmind)
    assert not any("token=" in url for url in seen if "twse.com.tw" in url)
    market_manifest = json.loads(
        (Path(summary["market_snapshot"]) / "manifest.json").read_text(
            encoding="utf-8",
        )
    )
    company_manifest = json.loads(
        (Path(summary["company_snapshot"]) / "manifest.json").read_text(
            encoding="utf-8",
        )
    )
    for manifest in (market_manifest, company_manifest):
        assert "secret-token" not in json.dumps(manifest)
        assert all("token=" not in source["url"] for source in manifest["sources"].values())
    payload = json.loads(
        (tmp_path / "out-token" / "display.json").read_text(encoding="utf-8")
    )
    assert "secret-token" not in json.dumps(payload)


def test_finmind_token_can_be_read_from_dotenv(monkeypatch, tmp_path):
    monkeypatch.delenv("FINMIND_TOKEN", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "# local only\nexport FINMIND_TOKEN=\"abc.def-123\"\n", encoding="utf-8",
    )
    assert daily._finmind_token() == "abc.def-123"


def test_download_failure_and_existing_output_leave_previous_results_intact(tmp_path):
    fetch = FakeFinMind()
    fetch.fail = ("TaiwanStockPrice", "2330")
    with pytest.raises(ValueError, match="下載失敗"):
        _run(tmp_path, fetch)
    assert not (tmp_path / "out-run").exists()
    assert not (tmp_path / "snapshots").exists()

    existing = tmp_path / "out-existing"
    existing.mkdir()
    (existing / "index.html").write_text("old page", encoding="utf-8")
    with pytest.raises(ValueError, match="輸出目錄已存在"):
        daily_run(
            output=existing,
            snapshot_root=tmp_path / "snapshots",
            ledger_dir=tmp_path / "ledger",
            decision_day=DECISION,
            now=datetime(2024, 1, 6, 18, 0, tzinfo=TAIPEI),
            fetch=FakeFinMind(),
        )
    assert (existing / "index.html").read_text(encoding="utf-8") == "old page"


def test_rejects_malformed_0050_actions(tmp_path):
    fetch = FakeFinMind()
    fetch.tables[("TaiwanStockSplitPrice", "0050")][0]["after_price"] = "0"
    with pytest.raises(ValueError, match="分割價格不合理"):
        _run(tmp_path, fetch, name="split")
    fetch = FakeFinMind()
    fetch.tables[("TaiwanStockDividendResult", "0050")][0]["reference_price"] = "0"
    with pytest.raises(ValueError, match="除息參考價不合理"):
        _run(tmp_path, fetch, name="dividend")
    assert not list(tmp_path.glob("out-*"))


def test_failure_after_snapshot_publish_removes_new_snapshots(monkeypatch, tmp_path):
    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("stock_research.daily.build_display", boom)
    with pytest.raises(RuntimeError, match="boom"):
        _run(tmp_path, FakeFinMind())
    assert list((tmp_path / "snapshots").iterdir()) == []
    assert not (tmp_path / "out-run").exists()
    assert not (tmp_path / "ledger" / "decisions.jsonl").exists()


def test_finmind_token_is_not_leaked_in_error_message(monkeypatch, tmp_path):
    monkeypatch.setenv("FINMIND_TOKEN", "secret-token")
    fetch = FakeFinMind()
    fetch.fail = ("TaiwanStockPrice", "2330")
    with pytest.raises(ValueError, match="下載失敗") as caught:
        _run(tmp_path, fetch)
    assert "secret-token" not in str(caught.value)


def test_cli_daily_wires_arguments(monkeypatch, capsys, tmp_path):
    captured = {}

    def fake_daily_run(**kwargs):
        captured.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr(cli, "daily_run", fake_daily_run)
    args = cli.arguments().parse_args([
        "daily", "--date", "2024-01-08", "--stock", "1216",
        "--evidence", str(EVIDENCE), "--output", str(tmp_path / "out"),
    ])
    cli.run(args)
    assert captured["decision_day"] == date(2024, 1, 8)
    assert captured["stocks"] == ["1216"]
    assert captured["evidence"] == EVIDENCE
    assert captured["output"] == tmp_path / "out"
    assert captured["ledger_dir"] == Path("data/forward-ledger")
    assert captured["snapshot_root"] == Path("data/daily")
    assert json.loads(capsys.readouterr().out) == {"ok": True}
