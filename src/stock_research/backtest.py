from dataclasses import dataclass
from datetime import date
from math import floor

from .market import TARGETS


INITIAL_CASH = 10_000_000
LOT = 1_000
COMMISSION = 0.001425
MIN_FEE = 20
SELL_TAX = 0.001
SLIPPAGE = 0.001
LIMIT_CHANGE = date(2015, 6, 1)
STRATEGIES = {
    "passive": "0050 被動持有",
    "local": "只看台股",
    "sox": "台股＋費半",
    "sox_partial": "台股＋費半（最高風險保留 25%）",
    "google": "費半深跌＋台股跌破年線",
}


@dataclass(frozen=True)
class Trade:
    shares: int = 0
    gross: float = 0.0
    cost: float = 0.0
    status: str = ""


@dataclass(frozen=True)
class DayResult:
    day: date
    state: str | None
    target: float | None
    shares: int
    cash: float
    receivable: float
    equity: float
    exposure: float
    turnover: float
    trade: Trade


def execution_available(day, buy):
    if day.etf_open is None:
        return "無 0050 開盤價"
    if day.etf_high == day.etf_low:
        return "整日單一成交價"
    if day.etf_reference is None or day.etf_turnover_limit is None:
        return "缺少成交參考資料"
    limit = 0.10 if day.day >= LIMIT_CHANGE else 0.07
    signed_gap = (day.etf_open - day.etf_reference) * (1 if buy else -1)
    if signed_gap >= day.etf_reference * limit - 0.05:
        return "開盤接近不利方向漲跌幅限制"
    return None


class Portfolio:
    def __init__(self):
        self.cash = float(INITIAL_CASH)
        self.shares = 0
        self.last_close = 0.0
        self.receivables = []

    def corporate_actions(self, day):
        due = [amount for payday, amount in self.receivables if payday < day.day]
        self.cash += sum(due)
        self.receivables = [(payday, amount) for payday, amount in self.receivables if payday >= day.day]
        if day.split_ratio != 1:
            self.shares *= day.split_ratio
            self.last_close /= day.split_ratio
        if self.shares and day.dividend:
            self.receivables.append((day.dividend_payment, self.shares * day.dividend))
            self.last_close -= day.dividend

    def rebalance(self, day, target, receivable):
        if target is None:
            return Trade(status="無有效決策")
        if day.etf_open is None:
            if self.shares or target:
                return Trade(status="無 0050 開盤價")
            return Trade(status="已空倉")
        if day.etf_reference is None or day.etf_turnover_limit is None:
            return Trade(status="缺少成交參考資料")
        # 委託張數以開盤前可知的參考價決定；開盤價只用於模擬成交。
        expected_equity = self.cash + receivable + self.shares * day.etf_reference
        desired = floor(target * expected_equity / day.etf_reference / LOT) * LOT
        difference = desired - self.shares
        if not difference:
            return Trade(status="已達整張目標")
        buy = difference > 0
        blocked = execution_available(day, buy)
        if blocked:
            return Trade(status=blocked)

        max_shares = min(abs(difference), floor(day.etf_turnover_limit / day.etf_open / LOT) * LOT)
        if buy:
            # 避免費用或滑價使可用現金變成負數；應收股利不支應買進。
            budget = min(self.cash / (1 + COMMISSION + SLIPPAGE),
                         (self.cash - MIN_FEE) / (1 + SLIPPAGE))
            cash_lots = max(0, floor(budget / day.etf_open / LOT))
            max_shares = min(max_shares, cash_lots * LOT)
        if not max_shares:
            return Trade(status="資金或成交額上限不足一張")

        shares = max_shares if buy else -max_shares
        gross = max_shares * day.etf_open
        cost = max(MIN_FEE, gross * COMMISSION) + gross * (SLIPPAGE + (0 if buy else SELL_TAX))
        self.cash -= shares * day.etf_open + cost
        self.shares += shares
        return Trade(shares, gross, cost, "成交" if max_shares == abs(difference) else "部分成交")

    def step(self, day, state, target):
        self.corporate_actions(day)
        receivable = sum(amount for _, amount in self.receivables)
        mark_open = day.etf_open if day.etf_open is not None else self.last_close
        before = self.cash + receivable + self.shares * mark_open
        trade = self.rebalance(day, target, receivable)
        if day.etf_close is not None:
            self.last_close = day.etf_close
        stock_value = self.shares * self.last_close
        equity = stock_value + self.cash + receivable
        return DayResult(day.day, state, target, self.shares, self.cash, receivable, equity,
                         stock_value / equity, trade.gross / before, trade)


def simulate(days, states, start, stop, delay=0):
    portfolios = {name: Portfolio() for name in STRATEGIES}
    results = {name: [] for name in STRATEGIES}
    for index, day in enumerate(days):
        if not start <= day.day <= stop:
            continue
        decision_index = index - delay
        decision = states[days[decision_index].day] if decision_index >= 0 else (None, None, None)
        local, sox, google = decision
        variants = {
            "passive": ("常態", 1.0),
            "local": (local, TARGETS.get(local)),
            "sox": (sox, TARGETS.get(sox)),
            "sox_partial": (sox, 0.25 if sox == "最高風險" else TARGETS.get(sox)),
            "google": (google, TARGETS.get(google)),
        }
        for name, (state, target) in variants.items():
            results[name].append(portfolios[name].step(day, state, target))
    return results


def performance(results, initial=INITIAL_CASH):
    peak, max_drawdown = initial, 0.0
    for row in results:
        peak = max(peak, row.equity)
        max_drawdown = min(max_drawdown, row.equity / peak - 1)
    return {
        "return": results[-1].equity / initial - 1,
        "max_drawdown": max_drawdown,
        "average_exposure": sum(row.exposure for row in results) / len(results),
        "turnover": sum(row.turnover for row in results),
        "trades": sum(row.trade.shares != 0 for row in results),
        "cost": sum(row.trade.cost for row in results),
        "cash_days": sum(row.shares == 0 for row in results),
    }
