"""Replay explicit orders with cost, capacity and known status checks."""

import csv
from collections import defaultdict
from datetime import date, datetime, time
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from .account import Account
from .company_data import stock_code
from .corporate_actions import apply_actions, parse_actions
from .costs import LEGACY
from .pit_cases import case_as_of


TAIPEI = ZoneInfo("Asia/Taipei")


def read_orders(path):
    orders = []
    with Path(path).open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                order = {
                    "day": date.fromisoformat(row["day"]),
                    "stock_id": stock_code(row["stock_id"]),
                    "side": row["side"].upper(),
                    "shares": int(row["shares"]),
                    "price": float(row["price"]),
                }
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"委託檔欄位無效：{row}") from exc
            if order["side"] not in ("BUY", "SELL"):
                raise ValueError(f"買賣方向無效：{row['side']}")
            orders.append(order)
    return orders


def replay_orders(db, orders, sessions, turnovers, *, initial_cash, lookback, fraction,
                  events_by_order=None, cases=None, initial_positions=None,
                  company_actions=None, costs=LEGACY):
    """Process orders in session order; no signal, target or price prediction."""
    if lookback <= 0 or not 0 < fraction <= 1:
        raise ValueError("回看期間或成交額比例無效")
    account = Account(initial_cash, costs=costs)
    if initial_positions:
        account.apply_conversions(initial_positions, [])
    by_day = defaultdict(list)
    for order in orders:
        by_day[order["day"]].append(order)
    daily = []
    for day in sessions:
        decision_at = datetime.combine(day, time(8, 30), tzinfo=TAIPEI)
        codes_today = sorted(set(account.positions) | {
            order["stock_id"] for order in by_day[day]
        })
        events = []
        if cases:
            for code in codes_today:
                events.extend(case_as_of(cases, code, decision_at)["events"])
        if events:
            positions, details = apply_actions(account.positions, parse_actions(events), decision_at)
            if details["applied"]:
                account.apply_conversions(positions, details["applied"])
        for code, actions in (company_actions or {}).items():
            if code not in account.positions:
                continue
            dividend, split = actions["dividends"].get(day), actions["splits"].get(day)
            if dividend is not None and split is not None:
                raise ValueError(f"{code} {day} 同日股利與分割需人工覆核")
            if dividend is not None:
                account.apply_dividend(day, code, dividend)
            if split is not None:
                account.apply_split(day, code, split)
        prices = dict(db.execute(
            "SELECT stock_id, close FROM company_daily WHERE day = ?", [day],
        ).fetchall())
        stale = []
        for code in account.positions:
            if code in prices:
                continue
            previous = db.execute(
                "SELECT close FROM company_daily WHERE stock_id = ? AND day <= ? "
                "ORDER BY day DESC LIMIT 1", [code, day],
            ).fetchone()
            if previous:
                prices[code] = previous[0]
                stale.append(code)
        for order in by_day[day]:
            code = order["stock_id"]
            blocked = None
            status_events = events or (events_by_order or {}).get((day, code), [])
            for event in status_events:
                if (event["stock_id"] == code
                        and event["event"] in ("trading_halt", "trading_stop")
                        and date.fromisoformat(event["effective_date"]) <= day):
                    blocked = "已知停止買賣或暫停交易"
            prior = [prior_day for prior_day in sessions if prior_day < day][-lookback:]
            amounts = [turnovers.get(code, {}).get(prior_day) for prior_day in prior]
            if not blocked and any(amount is None for amount in amounts):
                blocked = "成交額資料缺漏"
            limit = 0.0 if blocked else fraction * median(amounts)
            account.trade(day, code, order["side"], order["shares"], order["price"],
                          limit, blocked=blocked)
        equity = None
        if not account.positions:
            equity = account.cash
        elif not any(code not in prices for code in account.positions):
            equity = account.equity(prices)
        daily.append({
            "day": str(day), "cash": account.cash,
            "positions": dict(sorted(account.positions.items())),
            "receivables": [record for record in account.receivables if record["day"] <= str(day)],
            "equity": equity, "stale_price_positions": stale,
            "actions": [record for record in account.actions if record["applied_on"] == str(day)],
        })
    return account, daily
