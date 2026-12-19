import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import duckdb


TAIPEI = ZoneInfo("Asia/Taipei")
FINMIND = "https://api.finmindtrade.com/api/v4/data"
NASDAQ = "https://api.nasdaq.com/api/quote/SOX/historical"
TWSE = "https://www.twse.com.tw/rwd/zh"
SCHEMAS = {
    "taiex": "day DATE PRIMARY KEY, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE",
    "taiex_total_return": "day DATE PRIMARY KEY, close DOUBLE",
    "etf": "day DATE PRIMARY KEY, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE, turnover BIGINT",
    "sox": "day DATE PRIMARY KEY, close DOUBLE",
    "dividends": "day DATE PRIMARY KEY, payment_day DATE, amount DOUBLE, reference DOUBLE",
    "splits": "day DATE PRIMARY KEY, ratio INTEGER, reference DOUBLE",
}


def digest(content):
    return hashlib.sha256(content).hexdigest()


def code_version():
    paths = sorted(Path(__file__).parent.glob("*.py"))
    return digest(b"".join(path.read_bytes() for path in paths))


def download(url):
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json",
    }
    if url.startswith(NASDAQ):
        headers["Referer"] = "https://www.nasdaq.com/"
    with urlopen(Request(url, headers=headers), timeout=25) as response:
        return response.read()


def source_urls(start, end, audit_months):
    finmind_datasets = {
        "taiex": ("TaiwanStockPrice", "TAIEX"),
        "taiex_total_return": ("TaiwanStockTotalReturnIndex", "TAIEX"),
        "etf": ("TaiwanStockPrice", "0050"),
        "dividends": ("TaiwanStockDividend", "0050"),
        "dividend_dates": ("TaiwanStockDividendResult", "0050"),
        "splits": ("TaiwanStockSplitPrice", "0050"),
    }
    urls = {
        name: FINMIND + "?" + urlencode({
            "dataset": dataset, "data_id": symbol, "start_date": start, "end_date": end,
        })
        for name, (dataset, symbol) in finmind_datasets.items()
    }
    urls["sox"] = NASDAQ + "?" + urlencode({
        "assetclass": "index", "fromdate": start, "todate": end, "limit": 5000,
    })
    twse_paths = {
        "taiex": "TAIEX/MI_5MINS_HIST",
        "taiex_total_return": "TAIEX/MFI94U",
        "etf": "afterTrading/STOCK_DAY",
    }
    for month in audit_months:
        for name, path in twse_paths.items():
            query = {"date": month.replace("-", "") + "01", "response": "json"}
            if name == "etf":
                query["stockNo"] = "0050"
            urls[f"audit_{month}_{name}"] = f"{TWSE}/{path}?{urlencode(query)}"
    return urls


def number(value):
    return float(str(value).replace(",", ""))


def ohlc(row):
    prices = tuple(number(row[field]) for field in ("open", "max", "min", "close"))
    opened, high, low, closed = prices
    if not 0 < low <= min(opened, closed) <= max(opened, closed) <= high:
        raise ValueError(f"OHLC 欄位有誤：{row}")
    return prices


def finmind_rows(content, name):
    payload = json.loads(content)
    if payload.get("status") != 200 or not isinstance(payload.get("data"), list):
        raise ValueError(f"FinMind {name} 回應無效：{payload.get('msg')}")
    return payload["data"]


def parse_tables(raw, start, end):
    tables = {
        "taiex": [(date.fromisoformat(r["date"]), *ohlc(r)) for r in finmind_rows(raw["taiex"], "taiex")],
        "taiex_total_return": [
            (date.fromisoformat(r["date"]), number(r["price"]))
            for r in finmind_rows(raw["taiex_total_return"], "taiex_total_return")
        ],
        "etf": [
            (date.fromisoformat(r["date"]), *ohlc(r), int(r["Trading_money"]))
            for r in finmind_rows(raw["etf"], "etf")
        ],
    }
    nasdaq = json.loads(raw["sox"]).get("data") or {}
    sox = nasdaq.get("tradesTable", {}).get("rows") or []
    if not sox or len(sox) != nasdaq.get("totalRecords"):
        raise ValueError("Nasdaq SOX 回應缺漏或超過單次限制，請縮短期間")
    tables["sox"] = [
        (datetime.strptime(r["date"], "%m/%d/%Y").date(), number(r["close"]))
        for r in sox
    ]

    dividends_by_date = {}
    for row in finmind_rows(raw["dividends"], "dividends"):
        ex_day = date.fromisoformat(row["CashExDividendTradingDate"])
        payment_day = date.fromisoformat(row["CashDividendPaymentDate"])
        amount = number(row["CashEarningsDistribution"]) + number(row["CashStatutorySurplus"])
        if ex_day in dividends_by_date or payment_day < ex_day or amount <= 0:
            raise ValueError(f"0050 配息資料有誤：{row}")
        dividends_by_date[ex_day] = payment_day, amount

    tables["dividends"] = []
    for row in finmind_rows(raw["dividend_dates"], "dividend_dates"):
        ex_day = date.fromisoformat(row["date"])
        payment_day, amount = dividends_by_date[ex_day]
        if row["stock_or_cache_dividend"] != "息" or abs(
            amount - number(row["stock_and_cache_dividend"])
        ) > 1e-6:
            raise ValueError(f"0050 除息金額或類型無法核對：{row}")
        tables["dividends"].append((ex_day, payment_day, amount, number(row["reference_price"])))

    unmatched = set(dividends_by_date) - {row[0] for row in tables["dividends"]}
    if any(start <= day <= end for day in unmatched):
        raise ValueError(f"0050 具發放資訊卻無除息結果：{sorted(unmatched)}")

    tables["splits"] = []
    for row in finmind_rows(raw["splits"], "splits"):
        before, after = number(row["before_price"]), number(row["after_price"])
        ratio = round(before / after)
        if row["type"] != "分割" or ratio < 2 or abs(before / ratio - after) > 0.011:
            raise ValueError(f"0050 分割比率無法核對：{row}")
        tables["splits"].append((date.fromisoformat(row["date"]), ratio, after))

    for name, rows in tables.items():
        rows[:] = sorted(row for row in rows if start <= row[0] <= end)
        if len({row[0] for row in rows}) != len(rows):
            raise ValueError(f"{name} 有重複的交易或事件日期")
        if name not in ("splits", "dividends") and (
            not rows or (rows[0][0] - start).days > 14 or (end - rows[-1][0]).days > 14
        ):
            raise ValueError(f"{name} 歷史覆蓋不足：{start} 至 {end}")
    sessions = {row[0] for row in tables["taiex"]}
    if sessions != {row[0] for row in tables["taiex_total_return"]}:
        raise ValueError("加權價格與報酬指數交易日不一致")
    if not {row[0] for row in tables["etf"]} <= sessions:
        raise ValueError("0050 含沒有台股指數的交易日")
    if not {row[0] for row in (*tables["dividends"], *tables["splits"])} <= sessions:
        raise ValueError("0050 公司行動發生在缺少市場資料的日期")
    return tables


def parse_twse_day(value):
    year, month, day = map(int, value.split("/"))
    return date(1911 + year, month, day)


def audit_tables(raw, tables, months, start, end):
    results = []
    for month in months:
        for name in ("taiex", "taiex_total_return", "etf"):
            data = json.loads(raw[f"audit_{month}_{name}"])
            if data.get("stat") != "OK":
                raise ValueError(f"證交所無法核對 {month} {name}：{data.get('stat')}")
            expected = {}
            for row in data["data"]:
                day = parse_twse_day(row[0])
                if not start <= day <= end:
                    continue
                if name == "etf":
                    expected[day] = (*map(number, row[3:7]), int(number(row[2])))
                else:
                    expected[day] = tuple(map(number, row[1:]))
            actual = {row[0]: row[1:] for row in tables[name] if str(row[0]).startswith(month)}
            differences = sorted(day for day in (expected.keys() | actual.keys())
                                 if expected.get(day) != actual.get(day))
            if not expected or differences:
                raise ValueError(f"證交所核對失敗 {month} {name}：{differences[:5]}")
            results.append({"month": month, "table": name, "matched_days": len(expected)})
    return results


def publish(output, write):
    if output.exists():
        raise ValueError(f"輸出目錄已存在：{output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        stage = Path(temporary) / "stage"
        stage.mkdir()
        write(stage)
        stage.rename(output)


def sync(start, end, months, output):
    if start > end or end >= datetime.now(TAIPEI).date():
        raise ValueError("快照須使用已過去的日期，且起日不得晚於迄日")
    for month in months:
        if str(date.fromisoformat(month + "-01"))[:7] != month or not str(start)[:7] <= month <= str(end)[:7]:
            raise ValueError(f"核對月份不在快照範圍內：{month}")
    urls = source_urls(start, end, months)

    def fetch(item):
        name, url = item
        content = download(url)
        return name, (content, datetime.now(TAIPEI).isoformat())

    def write(stage):
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = dict(pool.map(fetch, urls.items()))
        raw = {name: content for name, (content, _) in responses.items()}
        tables = parse_tables(raw, start, end)
        audits = audit_tables(raw, tables, months, start, end)
        (stage / "raw").mkdir()
        sources = {}
        for name, content in raw.items():
            file = f"raw/{name}.json"
            (stage / file).write_bytes(content)
            sources[name] = {
                "url": urls[name], "fetched_at": responses[name][1],
                "file": file, "sha256": digest(content),
            }
        normalized = {}
        with duckdb.connect() as db:
            for name, rows in tables.items():
                db.execute(f"CREATE TABLE {name} ({SCHEMAS[name]})")
                if rows:
                    placeholders = ", ".join("?" for _ in rows[0])
                    db.executemany(f"INSERT INTO {name} VALUES ({placeholders})", rows)
                file = stage / f"{name}.parquet"
                db.table(name).order("day").write_parquet(str(file))
                normalized[name] = {
                    "file": file.name, "sha256": digest(file.read_bytes()), "rows": len(rows),
                    "first": str(rows[0][0]) if rows else None,
                    "last": str(rows[-1][0]) if rows else None,
                }
        manifest = {
            "schema": 1, "start": str(start), "end": str(end), "code_sha256": code_version(),
            "sources": sources, "tables": normalized, "twse_audit": audits,
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    publish(output, write)


def read_snapshot(snapshot, db):
    content = (snapshot / "manifest.json").read_bytes()
    manifest = json.loads(content)
    if manifest["schema"] != 1:
        raise ValueError("不支援此快照格式")
    for name in SCHEMAS:
        path = snapshot / f"{name}.parquet"
        if digest(path.read_bytes()) != manifest["tables"][name]["sha256"]:
            raise ValueError(f"快照檔案內容已變動：{path}")
        db.read_parquet(str(path)).create_view(name)
    return manifest, digest(content)
