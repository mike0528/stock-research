import json
import sys
from datetime import date, datetime, time, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

import pytest

from stock_research import cli
from stock_research.company_risk import CompanyCard, Evidence, PriceRisk, RecoveryObservation
from stock_research.data import TAIPEI, digest
from stock_research.display import build_display, render_display, write_display


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.controls = []
        self.panels = {}
        self.scripts = {}
        self._script_id = None
        self._buffer = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            self.ids.add(values["id"])
            if "panel" in values.get("class", ""):
                self.panels[values["id"]] = "hidden" in values
        for name in ("data-date-target", "data-stock-target"):
            if name in values:
                self.controls.append((name, values[name], values.get("aria-controls")))
        if tag == "script" and values.get("type") == "application/json":
            self._script_id = values.get("id")
            self._buffer = []

    def handle_data(self, data):
        if self._script_id:
            self._buffer.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._script_id:
            self.scripts[self._script_id] = "".join(self._buffer)
            self._script_id = None


def _market_day(day, *, drawdown, below_ma, sox_day, sox_five, sox_available,
                previous_close, new_sox):
    return SimpleNamespace(
        day=day,
        decision_at=datetime.combine(day, time(8, 30), tzinfo=TAIPEI),
        previous_close=previous_close,
        market_drawdown=drawdown,
        market_below_ma=below_ma,
        market_below_long_ma=False,
        fresh_sox=True,
        sox_day=sox_day,
        sox_available_at=sox_available,
        sox_close=3000.0,
        sox_five_day=sox_five,
        sox_drawdown=-0.20,
        new_sox_return=new_sox,
    )


def _sample_payload():
    days = [
        _market_day(
            date(2022, 10, 11), drawdown=-0.10, below_ma=True, sox_day=date(2022, 10, 10),
            sox_five=-0.02, sox_available=datetime(2022, 10, 11, 4, 0, tzinfo=TAIPEI),
            previous_close=100.0, new_sox=0.01,
        ),
        _market_day(
            date(2022, 10, 12), drawdown=-0.1526, below_ma=True, sox_day=date(2022, 10, 11),
            sox_five=-0.1126,
            sox_available=datetime(2022, 10, 11, 16, 0, tzinfo=timezone(timedelta(hours=-4))),
            previous_close=9800.0, new_sox=-0.0250,
        ),
        _market_day(
            date(2022, 11, 16), drawdown=-0.0479, below_ma=False, sox_day=date(2022, 11, 15),
            sox_five=0.1227,
            sox_available=datetime(2022, 11, 15, 16, 0, tzinfo=timezone(timedelta(hours=-5))),
            previous_close=14500.0, new_sox=0.0303,
        ),
    ]
    states = {
        days[0].day: ("常態", "常態", "常態"),
        days[1].day: ("最高風險", "最高風險", "最高風險"),
        days[2].day: ("修復", "修復", "最高風險"),
    }
    price = PriceRisk(59, -0.0047, -0.0003, 355_239_057.0, 0.79, 0.1042)
    evidence = [
        (Evidence("1216", "營運衝擊", "高效能運算需求", date(2022, 8, 10), "低",
                  "https://example.com/ops", "營運說明"), False),
        (Evidence("1216", "財務承受力", "現金緩衝", date(2022, 8, 10), "中",
                  "https://example.com/cash", "現金說明"), False),
        (Evidence("1216", "財務承受力", "利率敏感度", date(2022, 2, 1), "高",
                  "https://example.com/rate", "利率說明"), True),
    ]
    card_1216 = CompanyCard(
        "1216", price, evidence,
        RecoveryObservation(0.0, -0.0288, 0.0296, -0.0529),
    )
    card_2330 = CompanyCard(
        "2330", PriceRisk(59, -0.0391, -0.0059, 18_225_995_343.0, 1.31, -0.0639),
        [], None,
    )
    cards_by_date = {
        date(2022, 10, 12): [card_1216, card_2330],
        date(2022, 11, 16): [card_1216, card_2330],
    }
    return build_display(
        days, states, [date(2022, 10, 12), date(2022, 11, 16)], "b" * 64,
        market_manifest={
            "start": "2011-01-01", "end": "2023-12-31", "code_sha256": "m" * 64,
            "sources": {"taiex": {
                "url": "https://example.com/taiex", "fetched_at": "2026-12-06T11:00:00+08:00",
                "sha256": "a" * 64, "file": "raw/taiex.json",
            }},
            "twse_audit": [{"month": "2022-10", "table": "taiex", "matched_days": 20}],
        },
        cards_by_date=cards_by_date,
        company_id="c" * 64,
        company_manifest={
            "start": "2022-04-01", "end": "2022-12-31", "code_sha256": "n" * 64,
            "coverage": {"1216": {"first": "2022-04-01", "last": "2022-12-30",
                                  "trades": 180, "returns": 179}},
            "sources": {},
        },
        evidence_id="e" * 64, evidence_count=3, evidence_source="evidence.csv",
        stress_by_date={date(2022, 10, 12): None, date(2022, 11, 16): date(2022, 9, 27)},
    )


def test_display_payload_preserves_market_cap_unknowns_and_recovery():
    payload = _sample_payload()
    day1, day2 = payload["dates"]
    assert day1["market"]["state"] == "最高風險"
    assert day1["market"]["target_exposure"] == 0.0
    assert day1["market"]["target_label"] == "0%"
    assert "清倉" in day1["market"]["target_note"]
    assert day1["market"]["decision_at_label"] == "2022-10-12 08:30 CST"
    assert day1["market"]["taiex"]["cutoff_label"] == "2022-10-11 收盤"
    assert day1["market"]["sox"]["cutoff_label"] == "2022-10-11 收盤"
    assert day1["market"]["sox"]["available_at_label_taipei"] == "2022-10-12 04:00 CST"
    assert day1["market"]["sox"]["available_at_label_source"] == "2022-10-11 16:00 EDT"
    assert day1["recovery"] == {"active": False, "stress_entry": None, "note": "", "rows": []}

    stock_1216, stock_2330 = day1["stocks"]
    assert stock_1216["code"] == "1216"
    assert stock_1216["price"]["rating"] == "低"
    assert stock_1216["price"]["cutoff_label"] == "2022-10-11 收盤"
    assert [axis["summary"] for axis in stock_1216["evidence"]["axes"]] == ["低", "中／未知"]
    stale = stock_1216["evidence"]["axes"][1]["items"][1]
    assert stale["rating"] == "未知（證據逾期）"
    assert stale["rating_short"] == "未知"
    assert stale["reviewed_rating"] == "高"
    assert stale["stale"] is True
    assert stock_2330["evidence"]["axes"][0]["missing"] is True
    assert stock_2330["evidence"]["axes"][0]["summary"] == "未知"
    assert stock_2330["evidence"]["axes"][1]["missing"] is True

    assert day2["market"]["state"] == "修復"
    assert day2["market"]["target_exposure"] == 0.5
    assert day2["market"]["target_label"] == "50%"
    assert day2["recovery"]["active"] is True
    assert day2["recovery"]["stress_entry"] == "2022-09-27"
    assert [row["code"] for row in day2["recovery"]["rows"]] == ["1216", "2330"]
    assert day2["recovery"]["rows"][0]["stress_return"] == pytest.approx(0.0)
    assert day2["recovery"]["rows"][0]["worst_from_start"] == pytest.approx(-0.0288)
    assert day2["recovery"]["rows"][1]["stress_return"] is None
    assert day2["recovery"]["rows"][1]["worst_from_start"] is None


def test_display_html_controls_match_panels_and_embedded_data():
    payload = _sample_payload()
    html = render_display(payload)
    parser = _Collector()
    parser.feed(html)
    assert parser.controls
    for _attribute, target, aria_controls in parser.controls:
        assert target in parser.ids
        assert aria_controls == target
    assert parser.panels["date-2022-10-12"] is False
    assert parser.panels["date-2022-11-16"] is True
    assert parser.panels["stock-2022-10-12-1216"] is False
    assert parser.panels["stock-2022-10-12-2330"] is True
    assert parser.panels["stock-2022-11-16-1216"] is False
    assert parser.panels["stock-2022-11-16-2330"] is True
    assert json.loads(parser.scripts["display-data"]) == payload
    assert "股票目標部位上限" in html
    assert "資料截止" in html
    assert "未知（證據逾期）" in html
    assert "https://example.com/ops" in html
    assert "2024–2025 保留期未開啟" in html
    assert "修復觀察｜最近一次最高風險起日 2022-09-27" in html


def test_display_cli_replays_fixed_cases_and_is_reproducible(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    base_args = [
        "stock-research", "display",
        "--snapshot", str(root / "data" / "market-2011-2023"),
        "--companies", str(root / "data" / "companies-2022"),
        "--evidence", str(root / "examples" / "company-evidence-2022.csv"),
        "--date", "2022-10-12", "--date", "2022-11-16",
    ]
    first, second = tmp_path / "first", tmp_path / "second"
    for output in (first, second):
        monkeypatch.setattr(sys, "argv", base_args + ["--output", str(output)])
        cli.main()

    assert (first / "index.html").read_bytes() == (second / "index.html").read_bytes()
    assert (first / "display.json").read_bytes() == (second / "display.json").read_bytes()
    manifest = json.loads((first / "manifest.json").read_text())
    assert manifest["files"]["index.html"] == digest((first / "index.html").read_bytes())
    assert manifest["files"]["display.json"] == digest((first / "display.json").read_bytes())
    data = json.loads((first / "display.json").read_text())
    assert data["provenance"]["market_snapshot_sha256"].startswith("b827cef3687b57e4")
    assert data["provenance"]["company_snapshot_sha256"].startswith("852fdc0e2f68b86e")
    assert data["provenance"]["evidence"]["sha256"].startswith("57812a4e9c68f107")
    assert [day["date"] for day in data["dates"]] == ["2022-10-12", "2022-11-16"]

    day1, day2 = data["dates"]
    assert day1["market"]["state"] == "最高風險"
    assert day1["market"]["target_label"] == "0%"
    assert "清倉" in day1["market"]["target_note"]
    assert [stock["code"] for stock in day1["stocks"]] == ["1216", "2330"]
    assert [stock["price"]["rating"] for stock in day1["stocks"]] == ["低", "中"]
    assert day1["recovery"]["active"] is False
    assert day1["market"]["sox"]["close_day"] == "2022-10-11"
    assert day1["market"]["sox"]["available_at_label_taipei"] == "2022-10-12 04:00 CST"

    assert day2["market"]["state"] == "修復"
    assert day2["market"]["target_label"] == "50%"
    assert day2["recovery"]["active"] is True
    assert day2["recovery"]["stress_entry"] == "2022-09-27"
    assert [stock["price"]["rating"] for stock in day2["stocks"]] == ["低", "高"]
    recovery = {row["code"]: row for row in day2["recovery"]["rows"]}
    assert recovery["1216"]["stress_return"] == pytest.approx(0.0, abs=1e-12)
    assert recovery["1216"]["worst_from_start"] == pytest.approx(-0.0287878788)
    assert recovery["1216"]["rebound"] == pytest.approx(0.0296411856)
    assert recovery["1216"]["relative_return"] == pytest.approx(-0.0528710518)
    assert recovery["2330"]["stress_return"] == pytest.approx(0.0750279955)
    assert recovery["2330"]["rebound"] == pytest.approx(0.2938005391)
    assert recovery["2330"]["relative_return"] == pytest.approx(0.0181901346)

    rate_evidence = next(
        item for item in day1["stocks"][0]["evidence"]["axes"][1]["items"]
        if item["factor"] == "利率敏感度"
    )
    assert rate_evidence["rating"] == "未知"
    assert rate_evidence["stale"] is False
    assert rate_evidence["reviewed_rating"] == "未知"
    assert day1["stocks"][1]["evidence"]["axes"][0]["items"][1]["rating"] == "高"

    with pytest.raises(ValueError, match="輸出目錄已存在"):
        write_display(first, data)
