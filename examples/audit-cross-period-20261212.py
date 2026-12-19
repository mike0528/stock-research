"""Read-only integrity and arithmetic checks; not a PIT version certification."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/pit-cross-period-20261212"


def main():
    for name, expected in (("index-manifest.json", 7), ("pdf-manifest.json", 7)):
        entries = json.loads((DATA / name).read_text())
        assert len(entries) == expected, name
        for entry in entries:
            raw = (ROOT / entry["file"]).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == entry["sha256"], entry["file"]
            if name.startswith("pdf"):
                assert raw.startswith(b"%PDF-") and len(raw) == entry["bytes"]
        print(f"{name}: {len(entries)} 檔雜湊通過")

    annual = (DATA / "202104_1216_AI1-first-pages.txt").read_text()
    old = (DATA / "202102_1216_AI1-first-pages.txt").read_text()
    recent = (DATA / "202202_1216_AI1-first-pages.txt").read_text()
    for text, values in (
        (annual, ("473,501,669", "317,395,795", "156,105,874")),
        (old, ("232,797,860", "153,902,120", "78,895,740")),
        (recent, ("254,735,335", "172,379,091", "82,356,244",
                  "232,797,860", "153,902,120", "78,895,740")),
    ):
        assert all(value in text for value in values)
    for revenue, cost, gross in (
        (473_501_669, 317_395_795, 156_105_874),
        (232_797_860, 153_902_120, 78_895_740),
        (254_735_335, 172_379_091, 82_356_244),
    ):
        assert revenue - cost == gross
    assert 254_735_335 + 473_501_669 - 232_797_860 == 495_439_144
    assert 82_356_244 + 156_105_874 - 78_895_740 == 159_566_378
    print("1216 收入減成本及跨期算術通過；僅為片段核對，非版本驗收")


if __name__ == "__main__":
    main()
