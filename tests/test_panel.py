from datetime import date
from pathlib import Path

import pytest

from stock_research.panel import eligibility, group_exposure, read_panel


def write_panel(tmp_path, text):
    path = tmp_path / "panel.csv"
    path.write_text(text, encoding="utf-8")
    return path


def test_read_panel_accepts_required_columns(tmp_path):
    path = write_panel(
        tmp_path,
        "code,name,group,segment\n2330,台積電,半導體,晶圓製造\n1216,統一,傳產,食品\n",
    )
    rows = read_panel(path)
    assert [row["code"] for row in rows] == ["2330", "1216"]
    assert rows[0]["segment"] == "晶圓製造"


@pytest.mark.parametrize(
    "text",
    [
        "code,name,group\n2330,台積電,半導體\n",
        "code,name,group,segment\n2330,台積電,半導體,晶圓製造\n2330,台積電,半導體,晶圓製造\n",
        "code,name,group,segment\n2330,,半導體,晶圓製造\n",
        "code,name,group,segment\n",
        "code,name,group,segment\n233,台積電,半導體,晶圓製造\n",
    ],
)
def test_read_panel_rejects_invalid_files(tmp_path, text):
    with pytest.raises(ValueError):
        read_panel(write_panel(tmp_path, text))


def test_eligibility_uses_prior_window_and_flags_missing_data():
    panel = [
        {"code": "2330", "name": "台積電", "group": "半導體", "segment": "晶圓製造"},
        {"code": "1216", "name": "統一", "group": "傳產", "segment": "食品"},
        {"code": "2002", "name": "中鋼", "group": "傳產", "segment": "鋼鐵"},
    ]
    sessions = [date(2022, 1, 3), date(2022, 1, 4), date(2022, 1, 5), date(2022, 1, 6)]
    turnovers = {
        "2330": {day: 100_000_000 for day in sessions},
        "1216": {day: 10_000_000 for day in sessions},
        "2002": {sessions[0]: 100_000_000, sessions[1]: 100_000_000},
    }
    eligible, excluded = eligibility(panel, turnovers, sessions, sessions[-1], 2, 50_000_000)
    assert [row["code"] for row in eligible] == ["2330"]
    assert eligible[0]["median_turnover"] == 100_000_000
    reasons = {row["code"]: row["reason"] for row in excluded}
    assert reasons == {"1216": "成交額低於門檻", "2002": "成交額資料不足"}


def test_group_exposure_weights_by_market_value():
    panel = [
        {"code": "2330", "name": "台積電", "group": "半導體", "segment": "晶圓製造"},
        {"code": "2454", "name": "聯發科", "group": "半導體", "segment": "IC設計"},
        {"code": "1216", "name": "統一", "group": "傳產", "segment": "食品"},
    ]
    exposure = group_exposure({"2330": 1000, "2454": 1000, "1216": 2000}, panel,
                              {"2330": 500.0, "2454": 700.0, "1216": 60.0})
    total = 500_000 + 700_000 + 120_000
    assert exposure["半導體"] == pytest.approx(1_200_000 / total)
    assert exposure["傳產"] == pytest.approx(120_000 / total)
    assert group_exposure({}, panel, {}) == {}
