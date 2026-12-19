"""Read-only audit of the 2026-12-11 semiconductor-materials subcategory check.

Verifies the manual mapping against the saved TWSE listing file, the 20-session
turnover cache, and the annual-report/OCR evidence. It does not change B3, run a
backtest, or produce a valuation.
"""

import csv
import hashlib
import json
import statistics
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

import duckdb

from stock_research.company_data import cached_download, digest
from stock_research.panel_build import LISTED, MI_INDEX, mi_index_turnover


ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "examples/.twse-raw-cache"
EVIDENCE = ROOT / "data/pit-materials-20261211"
MAPPING = ROOT / "examples/industry-subcategory-map-2022.csv"
AS_OF = date(2022, 1, 3)
KEYWORDS = {
    "3532": "矽晶圓",
    "3016": "磊晶",
    "1560": "再生晶圓",
    "4755": "精密化學品",
}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    mapping = list(csv.DictReader(MAPPING.open(encoding="utf-8")))
    if {row["code"] for row in mapping} != set(KEYWORDS):
        raise ValueError("分項對照表的代號與預期不同")

    liquidity = json.loads((EVIDENCE / "liquidity-manifest.json").read_text())
    if liquidity["as_of"] != str(AS_OF) or liquidity["lookback"] != 20:
        raise ValueError("流動性 manifest 的日期或回看長度不符")
    for item in liquidity["files"]:
        path = ROOT / item["path"]
        if sha256(path) != item["sha256"]:
            raise ValueError(f"成交額原始檔雜湊不符：{item['date']}")
        url = MI_INDEX + "?" + urlencode({
            "date": date.fromisoformat(item["date"]).strftime("%Y%m%d"),
            "type": "ALL", "response": "json",
        })
        if url != item["url"]:
            raise ValueError(f"成交額查詢網址不符：{item['date']}")

    sessions = [date.fromisoformat(value) for value in liquidity["sessions"]]
    daily = [mi_index_turnover(day, CACHE) for day in sessions]
    for row in mapping:
        code = row["code"]
        median = statistics.median(day.get(code, 0) for day in daily)
        if median != float(row["median_turnover_20d"]):
            raise ValueError(f"{code} 中位成交額不符：{median}")
        if median != liquidity["candidates"][code]["median"]:
            raise ValueError(f"{code} manifest 中位成交額不符")

    listed = {row["公司代號"].strip(): row for row in json.loads(cached_download(LISTED, CACHE))}
    for row in mapping:
        code = row["code"]
        info = listed[code]
        listed_at = info["上市日期"].strip()
        listed_day = date(int(listed_at[:4]), int(listed_at[4:6]), int(listed_at[6:]))
        if listed_day > AS_OF:
            raise ValueError(f"{code} 上市日晚於 {AS_OF}")
        if listed_day.isoformat() != row["listing_date"]:
            raise ValueError(f"{code} 上市日不符：{listed_day} != {row['listing_date']}")
        if info["產業別"].strip() != row["industry_code"]:
            raise ValueError(f"{code} 產業別不符：{info['產業別']}")
        if info["公司簡稱"].strip() != row["name"]:
            raise ValueError(f"{code} 公司簡稱不符：{info['公司簡稱']}")

    reports = json.loads((EVIDENCE / "annual-report-manifest.json").read_text())
    by_code = {Path(item["file"]).name[:4]: item for item in reports}
    images = json.loads((EVIDENCE / "page-images-manifest.json").read_text())
    for item in images:
        if sha256(ROOT / item["file"]) != item["sha256"]:
            raise ValueError(f"{item['code']} 第 {item['page']} 頁影像雜湊不符")
    if {item["code"] for item in images} != set(KEYWORDS):
        raise ValueError("指定頁影像未涵蓋四個分項代表")
    for row in mapping:
        code = row["code"]
        item = by_code[code]
        if sha256(ROOT / item["file"]) != item["sha256"]:
            raise ValueError(f"{code} 年報 PDF 雜湊不符")
        text_path = ROOT / item["ocr_file"]
        if sha256(text_path) != item["ocr_sha256"]:
            raise ValueError(f"{code} OCR 文字雜湊不符")
        if KEYWORDS[code] not in text_path.read_text(encoding="utf-8"):
            raise ValueError(f"{code} OCR 文字缺少關鍵字")
        print(f"{code} {row['name']}: 上市 {row['listing_date']}、中位成交額 "
              f"{int(float(row['median_turnover_20d'])):,} 元；年報與 OCR 雜湊通過")

    print("4 檔分項代表的上市資格、20 日流動性、年報與 OCR 證據核對通過")


if __name__ == "__main__":
    main()
