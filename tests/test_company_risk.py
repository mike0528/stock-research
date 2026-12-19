import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from stock_research.company_data import company_rows
from stock_research.company_risk import (
    Evidence,
    evidence_at,
    fitted_impacts,
    last_stress_entry,
    observe_recovery,
    price_risk,
)


def test_company_rows_maps_closed_day_action_to_next_session():
    days = [date(2023, 8, 2), date(2023, 8, 4)]
    payloads = {
        "prices": [
            {"date": str(days[0]), "stock_id": "1216", "close": 76.2, "Trading_Volume": 1000,
             "Trading_money": 76200, "spread": 0},
            {"date": str(days[1]), "stock_id": "1216", "close": 71.1, "Trading_Volume": 1000,
             "Trading_money": 71100, "spread": -3.15},
        ],
        # 2023-08-03 was a typhoon closure; the exchange applies the ex-date on 08-04.
        "dividends": [{"date": "2023-08-03", "stock_id": "1216", "reference_price": 73.05,
                       "stock_or_cache_dividend": "除息"}],
        "splits": [],
        "reductions": [],
    }
    raw = {name: json.dumps({"status": 200, "data": rows}) for name, rows in payloads.items()}
    by_day = {row[1]: row[4] for row in company_rows(raw, "1216", days)}
    assert by_day[days[1]] == pytest.approx(71.1 / 73.05 - 1)


def test_company_rows_does_not_use_reference_for_stock_dividend():
    days = [date(2022, 7, 20), date(2022, 7, 21)]
    payloads = {
        "prices": [
            {"date": str(day), "stock_id": "1101", "close": 40.0, "Trading_Volume": 1000,
             "Trading_money": 40000, "spread": 0}
            for day in days
        ],
        "dividends": [{"date": str(days[1]), "stock_id": "1101", "reference_price": 39.0,
                       "stock_or_cache_dividend": "權息"}],
        "splits": [],
        "reductions": [],
    }
    raw = {name: json.dumps({"status": 200, "data": rows}) for name, rows in payloads.items()}
    rows = company_rows(raw, "1101", days)
    assert rows[-1][4] is None
    assert "股票股利" in rows[-1][5]


def test_return_uses_ex_dividend_reference_and_keeps_trade_gaps_unknown():
    days = [date(2022, 9, day) for day in (14, 15, 16, 19, 20, 21)]
    prices = [
        {"date": str(day), "stock_id": "2330", "close": close,
         "Trading_Volume": 1000, "Trading_money": 480000, "spread": spread}
        for day, close, spread in zip(
            (days[0], days[1], days[2], days[4], days[5]),
            (480, 476.5, 472, 470, 460), (-13, 0, -4.5, 0, 0), strict=True,
        )
    ]
    payloads = {
        "prices": prices,
        "dividends": [{"date": str(days[1]), "stock_id": "2330", "reference_price": 477.25,
                       "stock_or_cache_dividend": "息"}],
        "splits": [],
        "reductions": [],
    }
    raw = {name: json.dumps({"status": 200, "data": rows}) for name, rows in payloads.items()}
    by_day = {row[1]: row[4] for row in company_rows(raw, "2330", days)}
    assert by_day[days[1]] == pytest.approx(476.5 / 477.25 - 1)
    assert by_day[days[2]] == pytest.approx(472 / 476.5 - 1)
    assert days[3] not in by_day
    assert by_day[days[4]] is None
    assert by_day[days[5]] is None


def test_explicit_zero_volume_is_not_zero_price_and_resumption_return_is_unknown():
    days = [date(2021, 6, 29), date(2021, 6, 30), date(2021, 7, 1)]
    prices = [
        {"date": str(days[0]), "stock_id": "2456", "close": 101,
         "Trading_Volume": 4_776_359, "Trading_money": 487_811_942, "spread": 0},
        {"date": str(days[1]), "stock_id": "2456", "close": 0,
         "Trading_Volume": 0, "Trading_money": 0, "spread": 0},
        {"date": str(days[2]), "stock_id": "2456", "close": 106,
         "Trading_Volume": 23_714_648, "Trading_money": 2_574_655_088, "spread": 0},
    ]
    payloads = {"prices": prices, "dividends": [], "splits": [], "reductions": []}
    raw = {name: json.dumps({"status": 200, "data": rows}) for name, rows in payloads.items()}
    by_day = {row[1]: row for row in company_rows(raw, "2456", days)}
    assert days[1] not in by_day
    assert by_day[days[2]][4] is None
    assert by_day[days[2]][5] == "前一交易日無成交或資料不足"


def test_stress_components_control_the_other_index_and_reject_collinearity():
    crossed = [(a, b, 0.002 + 0.8 * a + 0.3 * b)
               for a in (-0.02, -0.01, 0.01, 0.02)
               for b in (-0.04, -0.02, 0.02, 0.04)] * 3
    assert fitted_impacts(crossed) == pytest.approx((-0.024, -0.015))
    assert fitted_impacts(crossed[:39]) == (None, None)
    assert fitted_impacts([(a, 2 * a, stock) for a, _, stock in crossed]) == (None, None)


def test_price_card_does_not_use_any_decision_day_trades_or_closes():
    start = date(2022, 1, 1)
    days, observed, close = [], {}, 100
    for i in range(63):
        day = start + timedelta(days=i)
        market, foreign = (-0.01, 0.01)[i % 2], (-0.02, 0.02)[(i // 2) % 2]
        close *= 1 + market
        days.append(SimpleNamespace(day=day, total_return_close=close, new_sox_return=foreign))
        observed[day] = (10_000_000, market + 0.1 * foreign)
    cutoff = days[-2].day
    original = price_risk(days, observed, cutoff)
    assert original.pairs == 60
    assert original.rating == "中"
    assert original.liquidity_ratio == 1
    for day in days[-2:]:
        day.total_return_close = 1
        day.new_sox_return = -0.9
        observed[day.day] = (1, -0.99)
    assert price_risk(days, observed, cutoff) == original


def test_reviewed_evidence_has_a_publication_cutoff_and_expiry():
    decision = date(2022, 10, 12)
    source = "https://www.twse.com.tw/"
    items = [
        Evidence("2330", "營運衝擊", "需求", decision - timedelta(days=2), "高", source, "舊資料"),
        Evidence("2330", "營運衝擊", "需求", decision - timedelta(days=1), "中", source, "新資料"),
        Evidence("2330", "營運衝擊", "需求", decision, "低", source, "當日才公告"),
        Evidence("2330", "財務承受力", "現金", decision - timedelta(days=181), "高", source, "過期"),
        Evidence("1216", "營運衝擊", "需求", decision - timedelta(days=1), "低", source, "其他公司"),
    ]
    assert evidence_at(items, "2330", decision) == [(items[1], False), (items[3], True)]


def test_recovery_resets_on_new_stress_and_never_includes_today():
    start = date(2022, 8, 1)
    days = [SimpleNamespace(day=start + timedelta(days=i), total_return_close=value)
            for i, value in enumerate((100, 90, 89, 92, 90, 99, 60))]
    status = ("常態", "最高風險", None, "修復", "最高風險", "最高風險", "修復")
    states = {row.day: (None, state, None) for row, state in zip(days, status, strict=True)}
    observed = {days[4].day: (120, -0.20), days[5].day: (100, 0.25), days[6].day: (20, -0.8)}
    decision = days[-1].day
    entry = last_stress_entry(days, states, decision)
    assert entry == days[4].day
    result = observe_recovery(days, observed, entry, decision)
    assert result.stress_return == pytest.approx(0)
    assert result.worst_from_start == pytest.approx(-0.20)
    assert result.rebound == pytest.approx(0.25)
    assert result.relative_return == pytest.approx(92 / 99 - 1)
    del observed[days[5].day]
    assert observe_recovery(days, observed, entry, decision) is None
