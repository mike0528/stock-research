"""Build a mechanical, stratified panel from TWSE listed stocks.

Selection uses only data available before the panel date: the prior N sessions of
TWSE turnover plus the current TWSE industry classification. The classification
is a present-day proxy, so delisted or reclassified companies are not recovered;
this is a convenience panel, not a historical universe.
"""

import csv
import json
import re
from datetime import date
from statistics import median
from urllib.parse import urlencode

from .company_data import cached_download

LISTED = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
MI_INDEX = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"

INDUSTRIES = {
    "01": "水泥", "02": "食品", "03": "塑膠", "04": "紡織", "05": "電機機械",
    "06": "電器電纜", "08": "玻璃陶瓷", "09": "造紙", "10": "鋼鐵", "11": "橡膠",
    "12": "汽車", "13": "電子", "14": "建材營造", "15": "航運", "16": "觀光餐旅",
    "17": "金融保險", "18": "貿易百貨", "19": "綜合", "20": "其他", "21": "化學",
    "22": "生技醫療", "23": "油電燃氣", "24": "半導體", "25": "電腦及週邊",
    "26": "光電", "27": "通信網路", "28": "電子零組件", "29": "電子通路",
    "30": "資訊服務", "31": "其他電子", "32": "文化創意", "33": "農業科技",
    "34": "電子商務", "35": "綠能環保", "36": "數位雲端", "37": "運動休閒",
    "38": "居家生活",
}
GROUPS = {
    "24": "半導體", "25": "電腦週邊", "26": "光電", "27": "通信網路",
    "28": "電子零組件", "29": "電子通路", "30": "資訊服務", "31": "其他電子",
}
GROUP_ORDER = {
    "半導體": 0, "電腦週邊": 1, "光電": 2, "通信網路": 3, "電子零組件": 4,
    "電子通路": 5, "資訊服務": 6, "其他電子": 7, "傳產": 8,
}
EXCLUDED = {"17", "91"}  # financials and TDRs are outside the first-round universe


def listed_companies(cache=None, as_of=None):
    """Return TWSE listed common stocks keyed by code.

    `as_of` drops companies whose listing date is later than that day. The
    industry code and the absence of delisted names still reflect the present
    listing file, so this remains a convenience panel, not a historical universe.
    """
    rows = json.loads(cached_download(LISTED, cache))
    result = {}
    for row in rows:
        code = row["公司代號"].strip()
        industry = row["產業別"].strip()
        if not re.fullmatch(r"[1-9][0-9]{3}", code) or industry in EXCLUDED:
            continue
        if industry not in INDUSTRIES:
            continue
        listed_at = row.get("上市日期", "").strip()
        if as_of is not None:
            if not re.fullmatch(r"[0-9]{8}", listed_at):
                raise ValueError(f"{code} 缺少可解析的上市日期")
            if date(int(listed_at[:4]), int(listed_at[4:6]), int(listed_at[6:])) > as_of:
                continue
        result[code] = {"name": row["公司簡稱"].strip(), "industry": industry}
    return result


def mi_index_turnover(day, cache=None):
    """Parse one day of TWSE closing quotes into code -> turnover."""
    url = MI_INDEX + "?" + urlencode({
        "date": day.strftime("%Y%m%d"), "type": "ALL", "response": "json",
    })
    payload = json.loads(cached_download(url, cache))
    table = next(
        (item for item in payload.get("tables", [])
         if (item.get("title") or "").endswith("每日收盤行情(全部)")),
        None,
    )
    if table is None:
        raise ValueError(f"{day} 證交所行情缺少每日收盤行情表")
    fields = table["fields"]
    code_at, amount_at = fields.index("證券代號"), fields.index("成交金額")
    result = {}
    for row in table["data"]:
        code = row[code_at].strip()
        if not re.fullmatch(r"[1-9][0-9]{3}", code):
            continue
        raw = row[amount_at].replace(",", "").strip()
        result[code] = int(raw) if raw.isdigit() else 0
    return result


def select_panel(listed, turnovers, per_industry=3, min_turnover=50_000_000):
    """Pick the largest median-turnover names in each industry, above a floor."""
    if per_industry < 1 or min_turnover < 0:
        raise ValueError("每產業檔數須為正，成交額門檻不可為負")
    by_industry = {}
    for code, info in listed.items():
        amount = turnovers.get(code)
        if amount is None or amount < min_turnover:
            continue
        by_industry.setdefault(info["industry"], []).append((amount, code))
    rows = []
    for industry, candidates in sorted(by_industry.items()):
        candidates.sort(key=lambda item: (-item[0], item[1]))
        for amount, code in candidates[:per_industry]:
            rows.append({
                "code": code,
                "name": listed[code]["name"],
                "group": GROUPS.get(industry, "傳產"),
                "segment": INDUSTRIES[industry],
                "industry_code": industry,
                "median_turnover": amount,
            })
    rows.sort(key=lambda row: (
        GROUP_ORDER[row["group"]], row["segment"], -row["median_turnover"],
    ))
    return rows


def build_panel(sessions, day, lookback=20, per_industry=3,
                min_turnover=50_000_000, cache=None):
    """Build the panel from the prior `lookback` sessions ending before `day`."""
    prior = [value for value in sessions if value < day][-lookback:]
    if len(prior) < lookback:
        raise ValueError(f"{day} 前的交易日不足 {lookback} 日")
    daily = [mi_index_turnover(value, cache) for value in prior]
    codes = set().union(*daily)
    turnovers = {
        code: median(day.get(code, 0) for day in daily) for code in codes
    }
    return select_panel(
        listed_companies(cache, as_of=day), turnovers, per_industry, min_turnover,
    )


def write_panel(rows, path):
    fields = ["code", "name", "group", "segment", "industry_code", "median_turnover"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
