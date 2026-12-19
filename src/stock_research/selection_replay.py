"""Fixed equal-weight / momentum rebalancing over a named pool; functional baseline only.

The pool is a handful of reviewed named cases, not a reconstructed historical
universe. Results prove the account and comparison plumbing, not strategy efficacy.
"""

from datetime import date, datetime, time
from math import floor
from statistics import median
from zoneinfo import ZoneInfo

from .account import Account, Fill
from .backtest import LOT
from .company_data import stock_code
from .corporate_actions import apply_actions, parse_actions
from .costs import LEGACY
from .pit_cases import case_as_of


TAIPEI = ZoneInfo("Asia/Taipei")


def rebalance_schedule(sessions, start, end, schedule="monthly"):
    """First session in the window, then the first session of each new month."""
    window = [day for day in sessions if start <= day <= end]
    if not window:
        raise ValueError("再平衡區間沒有台股交易日")
    if schedule == "none":
        return [window[0]]
    if schedule != "monthly":
        raise ValueError("再平衡排程須為 monthly 或 none")
    days = [window[0]]
    for day in window[1:]:
        if (day.year, day.month) != (days[-1].year, days[-1].month):
            days.append(day)
    return days


def momentum_scores(closes, sessions, day, lookback):
    """Close-to-close return over `lookback` sessions ending the session before `day`."""
    prior = [value for value in sessions if value < day]
    if len(prior) < lookback + 1:
        return {}
    end_day, base_day = prior[-1], prior[-lookback - 1]
    scores = {}
    for code, by_day in closes.items():
        end, base = by_day.get(end_day), by_day.get(base_day)
        if end and base and end > 0 and base > 0:
            scores[code] = end / base - 1
    return scores


def select_targets(valid, scores, weight, top):
    if weight == "equal":
        return list(valid)
    if weight != "momentum":
        raise ValueError("權重方式須為 equal 或 momentum")
    ranked = [code for code in valid if code in scores]
    if not ranked:
        return list(valid)
    ranked.sort(key=lambda code: (-scores[code], code))
    return ranked[:max(1, top)]


def _liquidity_limit(turnovers, sessions, day, lookback, fraction):
    prior = [value for value in sessions if value < day][-lookback:]
    amounts = [turnovers.get(value) for value in prior]
    if len(amounts) < lookback or any(amount is None for amount in amounts):
        return None
    return fraction * median(amounts)


def _blocked(events, code, day):
    for event in events:
        if (event["stock_id"] == code
                and event["event"] in ("trading_halt", "trading_stop")
                and date.fromisoformat(event["effective_date"]) <= day):
            return True
    return False


def _execute(account, day, code, side, shares, day_closes, turnovers, sessions,
             liquidity_lookback, fraction, events):
    if _blocked(events, code, day):
        fill = Fill(str(day), code, side, shares, 0, 0.0, 0.0, "已知停止買賣或暫停交易")
        account.fills.append(fill)
        return fill
    price = day_closes.get(code)
    if price is None or price <= 0:
        fill = Fill(str(day), code, side, shares, 0, 0.0, 0.0, "無當日收盤價")
        account.fills.append(fill)
        return fill
    limit = _liquidity_limit(turnovers.get(code, {}), sessions, day, liquidity_lookback, fraction)
    if limit is None:
        fill = Fill(str(day), code, side, shares, 0, 0.0, 0.0, "成交額資料缺漏")
        account.fills.append(fill)
        return fill
    return account.trade(day, code, side, shares, price, limit)


def _scale_buys(buys, prices, cash, costs=LEGACY):
    """Shrink planned buys proportionally when capped sells left too little cash."""
    priced = {code: shares for code, shares in buys.items() if prices.get(code, 0) > 0}
    estimate = sum(
        shares * prices[code] * (1 + costs.commission_rate + costs.slippage_rate)
        for code, shares in priced.items()
    )
    if estimate <= cash:
        return buys
    scale = cash / estimate
    return {
        **buys,
        **{code: floor(shares * scale / LOT) * LOT for code, shares in priced.items()},
    }


def replay_baseline(db, codes, sessions, *, start, end, initial_cash, weight,
                    top=1, momentum_lookback=60, liquidity_lookback=20,
                    fraction=0.01, schedule="monthly", cases=None,
                    company_actions=None, costs=LEGACY):
    """Rebalance a fixed named pool; decisions use prior close, fills use same-day close."""
    codes = sorted({stock_code(code) for code in codes})
    if not codes:
        raise ValueError("基準池不可為空")
    if weight not in ("equal", "momentum"):
        raise ValueError("權重方式須為 equal 或 momentum")
    if top < 1:
        raise ValueError("動能取樣數必須為正")
    if momentum_lookback <= 0 or liquidity_lookback <= 0:
        raise ValueError("回看期間必須為正")
    if not 0 < fraction <= 1:
        raise ValueError("成交額比例無效")
    if initial_cash <= 0:
        raise ValueError("初始現金必須大於零")

    closes = {
        code: dict(db.execute(
            "SELECT day, close FROM company_daily WHERE stock_id = ? ORDER BY day", [code],
        ).fetchall())
        for code in codes
    }
    turnovers = {
        code: dict(db.execute(
            "SELECT day, turnover FROM company_daily WHERE stock_id = ? ORDER BY day", [code],
        ).fetchall())
        for code in codes
    }
    rebalance_days = set(rebalance_schedule(sessions, start, end, schedule))
    account = Account(initial_cash, costs=costs)
    daily = []
    last_close = {}
    for day in sessions:
        decision_at = datetime.combine(day, time(8, 30), tzinfo=TAIPEI)
        events = []
        if cases:
            for code in sorted(set(account.positions) | set(codes)):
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

        day_closes = {code: values[day] for code, values in closes.items() if day in values}
        last_close.update(day_closes)
        prior = [value for value in sessions if value < day]
        prior_day = prior[-1] if prior else None
        prior_prices = (
            {code: values[prior_day] for code, values in closes.items() if prior_day in values}
            if prior_day else {}
        )
        for code, actions in (company_actions or {}).items():
            if day in actions["splits"] and code in prior_prices:
                prior_prices[code] /= actions["splits"][day]

        fills_today, targets, turnover = [], {}, 0.0
        if day in rebalance_days:
            valuation = dict(prior_prices)
            for code in account.positions:
                if code not in valuation and code in last_close:
                    valuation[code] = last_close[code]
            equity_before = None
            if all(code in valuation for code in account.positions):
                equity_before = (
                    account.cash
                    + sum(record["amount"] for record in account.receivables)
                    + sum(shares * valuation[code] for code, shares in account.positions.items())
                )
            valid = [code for code in codes if prior_prices.get(code, 0) > 0]
            scores = (
                momentum_scores(closes, sessions, day, momentum_lookback)
                if weight == "momentum" else {}
            )
            selected = select_targets(valid, scores, weight, top) if valid else []
            if equity_before is None or not selected:
                # Missing valuation or no usable prior price: hold rather than liquidate.
                targets = dict(account.positions)
            else:
                # Reserve commission and slippage so equal-weight buys fit in cash.
                per = equity_before / len(selected) / (
                    1 + costs.commission_rate + costs.slippage_rate
                )
                targets = {
                    code: floor(per / prior_prices[code] / LOT) * LOT for code in selected
                }
            for code in sorted(set(account.positions) | set(targets)):
                current, desired = account.positions.get(code, 0), targets.get(code, 0)
                if desired < current:
                    fills_today.append(_execute(
                        account, day, code, "SELL", current - desired, day_closes,
                        turnovers, sessions, liquidity_lookback, fraction, events,
                    ))
            buys = {}
            for code in sorted(targets):
                current, desired = account.positions.get(code, 0), targets[code]
                if desired > current:
                    buys[code] = desired - current
            # If capped sells left less cash than planned, scale buys proportionally
            # instead of letting alphabetical order decide who gets funded.
            buys = _scale_buys(buys, day_closes, account.cash, costs)
            for code in sorted(buys):
                if buys[code] > 0:
                    fills_today.append(_execute(
                        account, day, code, "BUY", buys[code], day_closes,
                        turnovers, sessions, liquidity_lookback, fraction, events,
                    ))
            if equity_before:
                turnover = sum(fill.gross for fill in fills_today) / equity_before

        prices = dict(day_closes)
        stale = []
        for code in account.positions:
            if code not in prices and code in last_close:
                prices[code] = last_close[code]
                stale.append(code)
        equity = None
        if not account.positions:
            equity = account.cash + sum(record["amount"] for record in account.receivables)
        elif all(code in prices for code in account.positions):
            equity = account.equity(prices)
        daily.append({
            "day": str(day), "rebalance": day in rebalance_days,
            "targets": dict(sorted(targets.items())),
            "cash": account.cash,
            "positions": dict(sorted(account.positions.items())),
            "receivables": [record for record in account.receivables if record["day"] <= str(day)],
            "equity": equity, "stale_price_positions": stale,
            "turnover": turnover,
            "fills": [fill.record for fill in fills_today],
            "actions": [record for record in account.actions if record["applied_on"] == str(day)],
        })
    return account, daily


def performance(daily, initial_cash, start=None, end=None):
    rows = [
        row for row in daily
        if (start is None or date.fromisoformat(row["day"]) >= start)
        and (end is None or date.fromisoformat(row["day"]) <= end)
    ]
    equities = [row["equity"] for row in rows if row["equity"] is not None]
    peak, max_drawdown = initial_cash, 0.0
    for equity in equities:
        peak = max(peak, equity)
        max_drawdown = min(max_drawdown, equity / peak - 1)
    exposures = []
    for row in rows:
        if row["equity"] and row["equity"] > 0:
            stock = row["equity"] - row["cash"] - sum(r["amount"] for r in row["receivables"])
            exposures.append(stock / row["equity"])
    fills = [fill for row in rows for fill in row["fills"]]
    return {
        "return": equities[-1] / initial_cash - 1 if equities else None,
        "max_drawdown": max_drawdown,
        "average_exposure": sum(exposures) / len(exposures) if exposures else None,
        "turnover": sum(row["turnover"] for row in rows),
        "trades": sum(fill["shares"] > 0 for fill in fills),
        "unfilled": sum(fill["shares"] == 0 for fill in fills),
        "cost": sum(fill["cost"] for fill in fills),
    }


def calendar_performance(daily, initial_cash, start=None, end=None):
    """Year-by-year return and drawdown, chained from the prior year-end equity."""
    years = {}
    for row in daily:
        day = date.fromisoformat(row["day"])
        if row["equity"] is None or (start and day < start) or (end and day > end):
            continue
        years.setdefault(day.year, []).append(row["equity"])
    result, start_equity = {}, initial_cash
    for year in sorted(years):
        equities = years[year]
        peak, max_drawdown = start_equity, 0.0
        for equity in [start_equity, *equities]:
            peak = max(peak, equity)
            max_drawdown = min(max_drawdown, equity / peak - 1)
        result[str(year)] = {
            "return": equities[-1] / start_equity - 1,
            "max_drawdown": max_drawdown,
        }
        start_equity = equities[-1]
    return result


def etf_baseline(db, start, end, initial_cash, costs=LEGACY):
    """0050 buy-and-hold over the same window; ETF sale tax is kept separate from stocks."""
    etf_costs = costs.with_etf_sell_tax()
    first = db.execute(
        "SELECT day, close FROM etf WHERE day >= ? AND close IS NOT NULL ORDER BY day LIMIT 1",
        [start],
    ).fetchone()
    last = db.execute(
        "SELECT day, close FROM etf WHERE day <= ? AND close IS NOT NULL ORDER BY day DESC LIMIT 1",
        [end],
    ).fetchone()
    if not first or not last or first[1] <= 0:
        return None
    budget = etf_costs.buy_budget(initial_cash)
    shares = floor(budget / first[1] / LOT) * LOT
    if shares <= 0:
        return None
    gross = shares * first[1]
    cost = etf_costs.cost(gross, "BUY")
    cash = initial_cash - gross - cost
    receivable = 0.0
    for ex_day, pay_day, amount in db.execute(
        "SELECT day, payment_day, amount FROM dividends WHERE day > ? AND day <= ? ORDER BY day",
        [first[0], last[0]],
    ).fetchall():
        value = shares * amount
        if pay_day is not None and pay_day <= last[0]:
            cash += value
        else:
            receivable += value
    equity = cash + receivable + shares * last[1]
    return {
        "first_day": str(first[0]), "last_day": str(last[0]), "shares": shares,
        "entry_price": first[1], "exit_price": last[1], "cash": cash,
        "receivable": receivable, "equity": equity,
        "return": equity / initial_cash - 1, "cost": cost,
    }
