"""Explicit transaction-cost schedules by security type.

The legacy schedule preserves the existing 0050/B3 calculations and must not be
read as a stock tax recommendation. Stock schedules use the ordinary-share
0.3% sale tax; the ETF conversion keeps the same commission, minimum fee and
slippage while using the 0.1% ETF sale tax.
"""

from dataclasses import dataclass, replace
from math import isfinite


ETF_SELL_TAX = 0.001


@dataclass(frozen=True)
class CostSchedule:
    name: str
    commission_rate: float
    min_fee: float
    sell_tax_rate: float
    slippage_rate: float

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("成本模型名稱不可為空")
        for field in ("commission_rate", "min_fee", "sell_tax_rate", "slippage_rate"):
            value = getattr(self, field)
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not isfinite(value) or value < 0):
                raise ValueError(f"{field} 必須是非負有限數")
        if max(self.commission_rate, self.sell_tax_rate, self.slippage_rate) > 1:
            raise ValueError("費率不可大於 1")

    def commission(self, gross):
        if gross <= 0:
            return 0.0
        return max(self.min_fee, gross * self.commission_rate)

    def cost(self, gross, side):
        if side not in ("BUY", "SELL"):
            raise ValueError("買賣方向須為 BUY 或 SELL")
        if gross <= 0:
            return 0.0
        tax = gross * self.sell_tax_rate if side == "SELL" else 0.0
        return self.commission(gross) + gross * self.slippage_rate + tax

    def buy_budget(self, cash):
        """Cash cap for a buy, reserving the same fee and slippage as the account."""
        if cash <= 0:
            return 0.0
        return max(0.0, min(
            cash / (1 + self.commission_rate + self.slippage_rate),
            (cash - self.min_fee) / (1 + self.slippage_rate),
        ))

    def with_etf_sell_tax(self):
        return replace(self, name=f"{self.name}-etf", sell_tax_rate=ETF_SELL_TAX)

    @property
    def record(self):
        return {
            "name": self.name,
            "commission_rate": self.commission_rate,
            "min_fee": self.min_fee,
            "sell_tax_rate": self.sell_tax_rate,
            "slippage_rate": self.slippage_rate,
        }


LEGACY = CostSchedule("legacy", 0.001425, 20.0, 0.001, 0.001)
STOCK_STANDARD = CostSchedule("stock-standard", 0.001425, 20.0, 0.003, 0.001)
STOCK_DISCOUNT_60 = CostSchedule(
    "stock-discount-60", 0.001425 * 0.6, 20.0, 0.003, 0.001,
)
COST_MODELS = {
    schedule.name: schedule for schedule in (LEGACY, STOCK_STANDARD, STOCK_DISCOUNT_60)
}


def cost_model(name):
    try:
        return COST_MODELS[name]
    except KeyError as exc:
        raise ValueError(f"未知成本模型：{name}") from exc
