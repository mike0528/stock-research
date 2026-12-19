"""Check saved evidence hashes and manually transcribed income arithmetic.

This does not extract the table from the image or prove historical versions.
"""

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/pit-cross-period-20261213"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    originals = {}
    for path in (
        ROOT / "data/pit-cross-period-20261212/pdf-manifest.json",
        ROOT / "data/pit-feasibility-2022/pdf-capture-manifest.json",
    ):
        for entry in json.loads(path.read_text()):
            originals[entry["file"]] = entry["sha256"]

    images = json.loads((DATA / "images-manifest.json").read_text())
    for item in images:
        assert originals[item["pdf"]] == item["pdf_sha256"]
        assert sha256(ROOT / item["pdf"]) == item["pdf_sha256"]
        assert sha256(ROOT / item["image"]) == item["image_sha256"]
    image_keys = {(Path(i["pdf"]).name, i["page"]) for i in images}

    with (DATA / "manual-income.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 8
    metrics = ("revenue_twd_thousand", "cost_twd_thousand", "gross_profit_twd_thousand")
    by_key = {(r["code"], r["period"]): r for r in rows}
    assert len(by_key) == 8
    for row in rows:
        assert (row["document"], int(row["pdf_page"])) in image_keys
        revenue, cost, gross = (int(row[k]) for k in metrics)
        assert revenue - cost == gross, (row["code"], row["period"])
    for code in ("1301", "2454"):
        old = by_key[code, "2021-H1"]
        comp = by_key[code, "2021-H1-comparative"]
        assert all(old[k] == comp[k] for k in metrics)
        annual, recent = by_key[code, "2021-FY"], by_key[code, "2022-H1"]
        ttm = tuple(int(recent[k]) + int(annual[k]) - int(old[k]) for k in metrics)
        assert ttm[0] - ttm[1] == ttm[2]
        print(f"{code}: 手錄比較欄、毛利與 TTM 算術一致；TTM 收入／成本／毛利 {ttm}")
    print(f"{len(images)} 張影像及對應來源 PDF 雜湊通過；數值正確性仍須視讀")


if __name__ == "__main__":
    main()
