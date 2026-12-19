"""Read-only audit of the 2454 employee-share cancellation in B3 reports."""

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DAYS = ("2022-08-09", "2022-08-10", "2022-08-11", "2022-08-12")
REPORT_HASHES = {
    "equal": "ec89c933235a0d32f5b1531a07facc1bdfd52f7a83bc4bd8b0f88caf408e89cd",
    "momentum5": "56a00de702b9faaa90d83d5c680e3dbef7245643d0c0c81bdebab877a2d660d5",
    "momentum10": "e7cb51204c87c5c5d91fd568c277015ff34dbb16f0ca8a3ec9ba971573b7b203",
}


def verified_json(path, expected_hash):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_hash:
        raise ValueError(f"SHA-256 不一致：{path}")
    return json.loads(raw)


def main():
    evidence = ROOT / "data/pit-issued-shares-20261210"
    for item in json.loads((evidence / "mops-manifest.json").read_text()):
        verified_json(ROOT / item["file"], item["sha256"])
    disclosure = json.loads((evidence / "mops-2454-20220811-detail.json").read_text())
    row = disclosure["result"]["data"][0]
    if row[1:3] != ["111/08/11", "18:31:15"]:
        raise ValueError("公告時間與預期不同")
    if not all(value in row[-1] for value in ("47,617", "1,599,085,195", "1,599,037,578")):
        raise ValueError("公告股數與預期不同")
    assert 1_599_085_195 - 47_617 == 1_599_037_578

    price_manifest = json.loads((evidence / "twse-price-manifest-202208.json").read_text())
    twse = verified_json(ROOT / price_manifest["file"], price_manifest["sha256"])
    if twse["stat"] != "OK":
        raise ValueError("證交所行情回應不是 OK")
    fields = twse["fields"]
    official = {row[fields.index("日期")]: row for row in twse["data"]}
    snapshot = ROOT / "data/companies-panel-expanded-2022"
    manifest = json.loads((snapshot / "manifest.json").read_text())
    raw_name = "raw/2454-prices.json"
    finmind = verified_json(snapshot / raw_name, manifest["sources"][raw_name]["sha256"])
    vendor_rows = {row["date"]: row for row in finmind["data"]}
    for day in DAYS:
        vendor = vendor_rows[day]
        official_day = f"111/08/{day[-2:]}"
        exchange = official[official_day]
        actual = (vendor["close"], vendor["Trading_Volume"], vendor["Trading_money"])
        expected = tuple(
            float(exchange[fields.index(name)].replace(",", "")) if name == "收盤價"
            else int(exchange[fields.index(name)].replace(",", ""))
            for name in ("收盤價", "成交股數", "成交金額")
        )
        if actual != expected:
            raise ValueError(f"{day} 行情不一致：{actual} != {expected}")

    for name, digest in REPORT_HASHES.items():
        report = verified_json(ROOT / "reports/panel-expanded-2022" / f"{name}.json", digest)
        days = {row["day"]: row for row in report["daily"] if row["day"] in DAYS}
        if set(days) != set(DAYS):
            raise ValueError(f"{name} 缺少核對日期")
        quantities = [days[day]["positions"].get("2454", 0) for day in DAYS]
        expected = [2000] * 4 if name == "equal" else [0] * 4
        if quantities != expected:
            raise ValueError(f"{name} 持股與預期不同：{quantities}")
        for day in DAYS:
            if any(fill["stock_id"] == "2454" for fill in days[day]["fills"]):
                raise ValueError(f"{name} {day} 出現 2454 成交")
            if any(action.get("stock_id") == "2454" for action in days[day]["actions"]):
                raise ValueError(f"{name} {day} 出現 2454 公司行動")
        print(f"{name}: 2454 股數 {quantities}；四日無該股成交及公司行動")
    print("公告數字、原始檔雜湊、四日收盤／成交量／成交額核對通過")


if __name__ == "__main__":
    main()
