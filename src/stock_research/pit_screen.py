"""Explain a named-stock liquidity screen; this is not an order eligibility check."""

import csv
from collections import Counter
from datetime import date, datetime, time
from math import isfinite
from statistics import median
from zoneinfo import ZoneInfo

from .company_data import stock_code
from .universe import ListingRecord, listing_as_of


TAIPEI = ZoneInfo("Asia/Taipei")


def read_listings(path):
    records, sources = [], {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["is_financial"] not in ("true", "false") or not row["source_url"]:
                raise ValueError("分類須明確標記金融業並附來源")
            record = ListingRecord(
                stock_code(row["stock_id"]), row["market"], row["security_type"], row["industry"],
                row["is_financial"] == "true", date.fromisoformat(row["valid_from"]),
                date.fromisoformat(row["valid_to"]) if row["valid_to"] else None,
                datetime.fromisoformat(row["available_at"]),
            )
            key = (record.stock_id, record.valid_from, record.available_at)
            if key in sources:
                raise ValueError(f"重複上市分類版本：{key}")
            sources[key] = row["source_url"]
            records.append(record)
    return records, sources


def screen_cases(db, codes, decision, listings, sources, *, lookback, min_turnover, min_ratio,
                 events_by_stock=None, turnovers_by_stock=None, facts_by_stock=None):
    """Screen requested cases using only preceding market sessions, with fail-closed reasons."""
    if decision.tzinfo is None or decision.utcoffset() is None:
        raise ValueError("決策時間必須包含時區")
    local = decision.astimezone(TAIPEI)
    if local.time().replace(tzinfo=None) != time(8, 30):
        raise ValueError("目前僅支援台北時間 08:30 盤前決策")
    if (not isinstance(lookback, int) or isinstance(lookback, bool) or lookback <= 0
            or not isfinite(min_turnover) or min_turnover <= 0
            or not isfinite(min_ratio) or not 0 <= min_ratio <= 1):
        raise ValueError("流動性參數無效")
    day = local.date()
    if not db.execute("SELECT count(*) FROM taiex WHERE day = ?", [day]).fetchone()[0]:
        raise ValueError("決策日不是市場快照內的交易日")
    days = [row[0] for row in db.execute(
        "SELECT day FROM taiex WHERE day < ? ORDER BY day DESC LIMIT ?", [day, lookback],
    ).fetchall()][::-1]
    if len(days) != lookback:
        raise ValueError("決策日前市場交易日不足")
    active = listing_as_of(listings, decision)
    result = []
    for code in sorted({stock_code(code) for code in codes}):
        listing = active.get(code)
        reasons = []
        known_events = []
        for event in (events_by_stock or {}).get(code, []):
            if event["stock_id"] != code:
                raise ValueError("事件股票代號與篩選標的不一致")
            published = datetime.fromisoformat(event["available_at"])
            if published.tzinfo is None or published.utcoffset() is None:
                raise ValueError("事件可得時間必須包含時區")
            if (published <= decision and date.fromisoformat(event["effective_date"]) <= day
                    and event["event"] in ("trading_halt", "trading_stop", "trading_resume")):
                known_events.append(event)
        known_events.sort(key=lambda event: (
            event["effective_date"], datetime.fromisoformat(event["available_at"]),
        ))
        if len(known_events) > 1 and (
            known_events[-1]["effective_date"], datetime.fromisoformat(known_events[-1]["available_at"])
        ) == (known_events[-2]["effective_date"], datetime.fromisoformat(known_events[-2]["available_at"])):
            raise ValueError(f"{code} 同時有多筆無法排序的交易狀態事件")
        status_event = known_events[-1] if known_events else None
        stopped = status_event is not None and status_event["event"] in ("trading_halt", "trading_stop")
        if stopped:
            reasons.append("已知停止買賣或暫停交易")
        listing_info = None
        if listing is None:
            reasons.append("決策時點缺少有效上市分類")
        else:
            listing_info = {
                "market": listing.market, "security_type": listing.security_type,
                "industry": listing.industry, "is_financial": listing.is_financial,
                "valid_from": str(listing.valid_from),
                "valid_to": str(listing.valid_to) if listing.valid_to else None,
                "available_at": listing.available_at.isoformat(),
                "source_url": sources[(code, listing.valid_from, listing.available_at)],
            }
            if listing.market != "上市":
                reasons.append("非上市")
            if listing.security_type != "普通股":
                reasons.append("非普通股")
            if listing.is_financial:
                reasons.append("金融業")
        if turnovers_by_stock is None:
            rows = db.execute(
                "SELECT day, turnover FROM company_daily WHERE stock_id = ? AND day BETWEEN ? AND ?",
                [code, days[0], days[-1]],
            ).fetchall()
            amounts = dict(rows)
        else:
            amounts = turnovers_by_stock.get(code, {})
        missing = [str(d) for d in days if d not in amounts or amounts[d] is None]
        observed = [amounts[d] for d in days if d in amounts and amounts[d] is not None]
        if any(not isfinite(amount) or amount < 0 for amount in observed):
            raise ValueError(f"{code} 成交額無效")
        typical, ratio = None, None
        if missing:
            reasons.append("成交額資料缺漏")
        else:
            typical = median(observed)
            ratio = sum(amount > 0 for amount in observed) / lookback
            if typical < min_turnover:
                reasons.append("成交額中位數不足")
            if ratio < min_ratio:
                reasons.append("有成交日比例不足")
        facts = facts_by_stock.get(code, []) if facts_by_stock else []
        result.append({
            "stock_id": code, "listing": listing_info, "window_start": str(days[0]),
            "window_end": str(days[-1]), "observed_sessions": len(observed),
            "zero_turnover_sessions": [str(d) for d in days if amounts.get(d) == 0],
            "missing_sessions": missing, "median_turnover": typical, "traded_session_ratio": ratio,
            "screen_pass": not reasons, "reasons": reasons,
            "status_evidence": status_event, "facts": facts,
            "trade_status": (
                "已知停止買賣或暫停交易" if stopped
                else "未知；本篩選未核實完整停復牌紀錄與可成交性"
            ),
        })
    return result


def summarize_screen(results):
    """Count independent screen stages; counts need not add up to requested."""
    reasons = Counter(reason for row in results for reason in row["reasons"])
    listing_reasons = {"非上市", "非普通股", "金融業"}
    liquidity_reasons = {"成交額中位數不足", "有成交日比例不足"}
    return {
        "requested": len(results),
        "listing_known": sum(row["listing"] is not None for row in results),
        "listing_eligible": sum(
            row["listing"] is not None
            and not any(reason in listing_reasons for reason in row["reasons"])
            for row in results
        ),
        "liquidity_complete": sum(not row["missing_sessions"] for row in results),
        "liquidity_threshold_pass": sum(
            row["median_turnover"] is not None
            and not any(reason in liquidity_reasons for reason in row["reasons"])
            for row in results
        ),
        "event_status_known": sum(row["status_evidence"] is not None for row in results),
        "facts_known": sum(len(row["facts"]) for row in results),
        "known_stop": sum(row["trade_status"] == "已知停止買賣或暫停交易" for row in results),
        "screen_pass": sum(row["screen_pass"] for row in results),
        "reason_counts": dict(sorted(reasons.items())),
        "note": "各階段為獨立計數，不保證相加等於 requested；未列事件不代表可交易。",
    }
