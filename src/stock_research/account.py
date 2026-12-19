"""Explicit-order account mechanics; no strategy signals or P&L attribution."""

from dataclasses import dataclass
from math import floor

from .backtest import LOT
from .company_data import stock_code
from .costs import LEGACY, CostSchedule


@dataclass(frozen=True)
class Fill:
    day: str
    stock_id: str
    side: str
    requested_shares: int
    shares: int
    gross: float
    cost: float
    status: str

    @property
    def record(self):
        return {
            "day": self.day, "stock_id": self.stock_id, "side": self.side,
            "requested_shares": self.requested_shares, "shares": self.shares,
            "gross": self.gross, "cost": self.cost, "status": self.status,
        }


class Account:
    """Cash and per-stock share accounting for hand-entered execution prices."""

    def __init__(self, cash, *, costs=LEGACY):
        if cash <= 0:
            raise ValueError("初始現金必須大於零")
        if not isinstance(costs, CostSchedule):
            raise ValueError("成本模型必須是 CostSchedule")
        self.cash = float(cash)
        self.costs = costs
        self.positions = {}
        self.fills = []
        self.actions = []
        self.receivables = []

    def apply_conversions(self, positions, applied):
        """Replace share positions from a reviewed corporate action; cash is unchanged."""
        self.positions = dict(positions)
        self.actions.extend(applied)

    def apply_dividend(self, day, code, per_share):
        """Record a cash dividend as a receivable; payment date is not assumed."""
        shares = self.positions.get(stock_code(code), 0)
        if not shares:
            return None
        if per_share <= 0:
            raise ValueError("每股現金股利必須為正")
        record = {
            "day": str(day), "applied_on": str(day), "stock_id": stock_code(code),
            "action": "cash_dividend",
            "shares": shares, "per_share": per_share, "amount": shares * per_share,
            "payment_day": None,
        }
        self.receivables.append(record)
        self.actions.append(record)
        return record

    def apply_split(self, day, code, ratio):
        """Adjust share count by a verified split ratio; cash is unchanged."""
        code = stock_code(code)
        shares = self.positions.get(code, 0)
        if not shares:
            return None
        if not isinstance(ratio, int) or ratio <= 1:
            raise ValueError("分割比例須為大於一的整數")
        new_shares = shares * ratio
        record = {
            "day": str(day), "applied_on": str(day), "stock_id": code,
            "action": "split",
            "ratio": ratio, "from_shares": shares, "to_shares": new_shares,
        }
        self.positions[code] = new_shares
        self.actions.append(record)
        return record

    def trade(self, day, code, side, shares, price, liquidity_limit, *, blocked=None):
        code = stock_code(code)
        if side not in ("BUY", "SELL"):
            raise ValueError("買賣方向須為 BUY 或 SELL")
        if not isinstance(shares, int) or isinstance(shares, bool) or shares <= 0:
            raise ValueError("委託股數須為正整數")
        if shares % LOT:
            raise ValueError(f"委託股數須為 {LOT} 股的整數倍")
        if not isinstance(price, (int, float)) or price <= 0:
            raise ValueError("成交價必須為正數")
        if not isinstance(liquidity_limit, (int, float)) or liquidity_limit < 0:
            raise ValueError("成交額上限不可為負")
        fill = Fill(str(day), code, side, shares, 0, 0.0, 0.0, blocked or "成交")
        if blocked:
            self.fills.append(fill)
            return fill
        capacity = floor(liquidity_limit / price / LOT) * LOT
        if side == "SELL":
            capacity = min(capacity, self.positions.get(code, 0))
        else:
            # Same cash budget rule as the 0050 prototype; receivables excluded.
            budget = self.costs.buy_budget(self.cash)
            capacity = min(capacity, max(0, floor(budget / price / LOT)) * LOT)
        executed = min(shares, capacity)
        if executed <= 0:
            fill = Fill(
                str(day), code, side, shares, 0, 0.0, 0.0,
                "持股不足" if side == "SELL" else "資金或成交額上限不足一張",
            )
            self.fills.append(fill)
            return fill
        gross = executed * price
        cost = self.costs.cost(gross, side)
        if side == "BUY":
            self.cash -= gross + cost
            self.positions[code] = self.positions.get(code, 0) + executed
        else:
            self.cash += gross - cost
            self.positions[code] -= executed
            if self.positions[code] == 0:
                del self.positions[code]
        status = "成交" if executed == shares else "部分成交"
        fill = Fill(str(day), code, side, shares, executed, gross, cost, status)
        self.fills.append(fill)
        return fill

    def equity(self, prices):
        value = self.cash + sum(record["amount"] for record in self.receivables)
        for code, shares in self.positions.items():
            if code not in prices:
                raise ValueError(f"缺少持股收盤價：{code}")
            close = prices[code]
            if close is None or close <= 0:
                raise ValueError(f"持股收盤價無效：{code}")
            value += shares * close
        return value
