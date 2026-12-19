"""Fixed stratified research panel with explicit eligibility and concentration output.

The panel is a convenience sample chosen by industry segment, not a reconstructed
historical universe. It is used to exercise the comparison pipeline across
industries; it cannot support market-wide selection claims.
"""

import csv
from statistics import median

from .company_data import stock_code

REQUIRED = ("code", "name", "group", "segment")


def read_panel(path):
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or any(name not in reader.fieldnames for name in REQUIRED):
            raise ValueError(f"面板檔缺少欄位：{REQUIRED}")
        rows = []
        for raw in reader:
            row = {name: (raw.get(name) or "").strip() for name in REQUIRED}
            if not all(row.values()):
                raise ValueError(f"面板欄位不可空白：{raw}")
            row["code"] = stock_code(row["code"])
            rows.append(row)
    if not rows:
        raise ValueError("面板不可為空")
    codes = [row["code"] for row in rows]
    if len(set(codes)) != len(codes):
        raise ValueError(f"面板代號重複：{codes}")
    return rows


def eligibility(panel, turnovers, sessions, day, lookback, min_turnover):
    """Screen the fixed panel with data available before `day`.

    Uses the median turnover of the prior `lookback` sessions. Codes without a
    complete window are excluded rather than assumed liquid.
    """
    prior = [value for value in sessions if value < day][-lookback:]
    eligible, excluded = [], []
    for row in panel:
        amounts = [turnovers.get(row["code"], {}).get(value) for value in prior]
        if len(amounts) < lookback or any(amount is None for amount in amounts):
            excluded.append({"code": row["code"], "reason": "成交額資料不足"})
            continue
        value = median(amounts)
        if value < min_turnover:
            excluded.append({
                "code": row["code"], "reason": "成交額低於門檻", "median_turnover": value,
            })
            continue
        eligible.append({**row, "median_turnover": value})
    return eligible, excluded


def group_exposure(positions, panel, prices):
    """Market value share by industry group for the given holdings."""
    meta = {row["code"]: row for row in panel}
    values, total = {}, 0.0
    for code, shares in positions.items():
        price = prices.get(code)
        if not shares or not price or price <= 0 or code not in meta:
            continue
        value = shares * price
        values[meta[code]["group"]] = values.get(meta[code]["group"], 0.0) + value
        total += value
    if total <= 0:
        return {}
    return {group: value / total for group, value in sorted(values.items())}
