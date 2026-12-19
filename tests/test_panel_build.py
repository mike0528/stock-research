import json
from datetime import date

import pytest

from stock_research import panel_build as universe


def test_listed_companies_filters_financials_tdrs_and_non_stocks(monkeypatch):
    payload = [
        {"公司代號": "2330", "公司簡稱": "台積電", "產業別": "24", "上市日期": "19940905"},
        {"公司代號": "2881", "公司簡稱": "富邦金", "產業別": "17", "上市日期": "20011219"},
        {"公司代號": "9105", "公司簡稱": "泰金寶", "產業別": "91", "上市日期": "20030901"},
        {"公司代號": "0050", "公司簡稱": "元大台灣50", "產業別": "24", "上市日期": "20030630"},
        {"公司代號": "1234", "公司簡稱": "未知", "產業別": "99", "上市日期": "19900101"},
        {"公司代號": "1101", "公司簡稱": "台泥", "產業別": "01", "上市日期": "19620209"},
        {"公司代號": "9999", "公司簡稱": "新股", "產業別": "24", "上市日期": "20220701"},
    ]
    monkeypatch.setattr(
        universe, "cached_download", lambda url, cache=None: json.dumps(payload).encode(),
    )
    assert universe.listed_companies() == {
        "2330": {"name": "台積電", "industry": "24"},
        "1101": {"name": "台泥", "industry": "01"},
        "9999": {"name": "新股", "industry": "24"},
    }
    assert "9999" not in universe.listed_companies(as_of=date(2022, 1, 3))
    assert "2330" in universe.listed_companies(as_of=date(2022, 1, 3))


def test_mi_index_turnover_parses_amounts_and_ignores_non_stocks(monkeypatch):
    payload = {
        "tables": [{
            "title": "111年01月03日 每日收盤行情(全部)",
            "fields": ["證券代號", "證券名稱", "成交金額"],
            "data": [
                ["2330", "台積電", "1,234,567"],
                ["0050", "元大台灣50", "9,999,999"],
                ["2317", "鴻海", "---"],
            ],
        }],
    }
    monkeypatch.setattr(
        universe, "cached_download", lambda url, cache=None: json.dumps(payload).encode(),
    )
    assert universe.mi_index_turnover(date(2022, 1, 3)) == {"2330": 1_234_567, "2317": 0}


def test_select_panel_takes_top_names_per_industry_above_floor():
    listed = {
        "2330": {"name": "台積電", "industry": "24"},
        "2454": {"name": "聯發科", "industry": "24"},
        "2303": {"name": "聯電", "industry": "24"},
        "3034": {"name": "聯詠", "industry": "24"},
        "1101": {"name": "台泥", "industry": "01"},
        "1102": {"name": "亞泥", "industry": "01"},
        "1216": {"name": "統一", "industry": "02"},
    }
    turnovers = {
        "2330": 90, "2454": 80, "2303": 70, "3034": 60,
        "1101": 40, "1102": 30, "1216": 20,
    }
    rows = universe.select_panel(listed, turnovers, per_industry=3, min_turnover=35)
    assert [(row["code"], row["group"], row["segment"]) for row in rows] == [
        ("2330", "半導體", "半導體"),
        ("2454", "半導體", "半導體"),
        ("2303", "半導體", "半導體"),
        ("1101", "傳產", "水泥"),
    ]
    with pytest.raises(ValueError):
        universe.select_panel(listed, turnovers, per_industry=0)


def test_build_panel_uses_prior_sessions_only(monkeypatch):
    sessions = [date(2021, 12, 29), date(2021, 12, 30), date(2022, 1, 3)]
    seen = []

    def fake_turnover(day, cache=None):
        seen.append(day)
        return {"2330": 100_000_000 if day != date(2022, 1, 3) else 1}

    monkeypatch.setattr(universe, "mi_index_turnover", fake_turnover)
    monkeypatch.setattr(universe, "listed_companies", lambda cache=None, as_of=None: {
        "2330": {"name": "台積電", "industry": "24"},
    })
    rows = universe.build_panel(sessions, date(2022, 1, 3), lookback=2, min_turnover=50_000_000)
    assert seen == [date(2021, 12, 29), date(2021, 12, 30)]
    assert [row["code"] for row in rows] == ["2330"]
    assert rows[0]["median_turnover"] == 100_000_000


def test_write_panel_round_trips(tmp_path):
    rows = [{
        "code": "2330", "name": "台積電", "group": "半導體", "segment": "半導體",
        "industry_code": "24", "median_turnover": 100,
    }]
    path = tmp_path / "panel.csv"
    universe.write_panel(rows, path)
    assert path.read_text(encoding="utf-8").splitlines()[0] == (
        "code,name,group,segment,industry_code,median_turnover"
    )
