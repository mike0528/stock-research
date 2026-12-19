import pytest

from stock_research.account import Account
from stock_research.costs import (
    COST_MODELS,
    ETF_SELL_TAX,
    LEGACY,
    STOCK_DISCOUNT_60,
    STOCK_STANDARD,
    CostSchedule,
    cost_model,
)


def test_cost_schedule_validates_fields_and_unknown_names():
    with pytest.raises(ValueError, match="名稱"):
        CostSchedule(" ", 0.001, 20, 0.001, 0.001)
    with pytest.raises(ValueError, match="非負有限數"):
        CostSchedule("bad", -0.001, 20, 0.001, 0.001)
    with pytest.raises(ValueError, match="非負有限數"):
        CostSchedule("bad", 0.001, True, 0.001, 0.001)
    with pytest.raises(ValueError, match="費率"):
        CostSchedule("bad", 0.001, 20, 1.1, 0.001)
    with pytest.raises(ValueError, match="未知成本模型"):
        cost_model("not-a-model")


def test_commission_minimum_and_side_specific_sell_tax():
    gross = 10_000.0
    assert STOCK_STANDARD.commission(gross) == pytest.approx(20.0)
    assert STOCK_STANDARD.commission(1_000_000) == pytest.approx(1_425.0)
    assert STOCK_STANDARD.cost(gross, "BUY") == pytest.approx(20.0 + gross * 0.001)
    assert STOCK_STANDARD.cost(1_000_000, "BUY") == pytest.approx(
        1_425.0 + 1_000.0
    )
    assert STOCK_STANDARD.cost(1_000_000, "SELL") == pytest.approx(
        1_425.0 + 1_000.0 + 3_000.0
    )
    assert LEGACY.cost(1_000_000, "SELL") == pytest.approx(
        1_425.0 + 1_000.0 + 1_000.0
    )
    assert STOCK_DISCOUNT_60.cost(1_000_000, "SELL") == pytest.approx(
        855.0 + 1_000.0 + 3_000.0
    )


def test_etf_conversion_changes_only_sell_tax_and_keeps_commission_discount():
    converted = STOCK_DISCOUNT_60.with_etf_sell_tax()
    assert converted.sell_tax_rate == ETF_SELL_TAX
    assert converted.commission_rate == STOCK_DISCOUNT_60.commission_rate
    assert converted.min_fee == STOCK_DISCOUNT_60.min_fee
    assert converted.slippage_rate == STOCK_DISCOUNT_60.slippage_rate
    assert converted.name == "stock-discount-60-etf"
    assert converted.cost(1_000_000, "SELL") == pytest.approx(
        855.0 + 1_000.0 + 1_000.0
    )


def test_account_uses_explicit_schedule_and_default_preserves_legacy():
    legacy = Account(1_000_000)
    legacy.trade("2022-08-11", "1216", "BUY", 1000, 65.8, 10_000_000)
    legacy_after_buy = legacy.cash
    legacy_sell = legacy.trade("2022-08-12", "1216", "SELL", 1000, 66.0, 10_000_000)

    standard = Account(1_000_000, costs=STOCK_STANDARD)
    standard.trade("2022-08-11", "1216", "BUY", 1000, 65.8, 10_000_000)
    standard_after_buy = standard.cash
    standard_sell = standard.trade("2022-08-12", "1216", "SELL", 1000, 66.0, 10_000_000)

    assert legacy.costs is LEGACY
    assert legacy_after_buy == pytest.approx(standard_after_buy)
    assert standard_sell.cost - legacy_sell.cost == pytest.approx(66_000 * 0.002)
    assert standard.cash == pytest.approx(legacy.cash - 66_000 * 0.002)


def test_discount_commission_can_fund_a_lot_that_legacy_cannot():
    # At NT$99.8, legacy budget is just under one lot while 60% discount fits one.
    legacy = Account(100_000)
    discounted = Account(100_000, costs=STOCK_DISCOUNT_60)
    assert legacy.trade("2022-08-11", "1216", "BUY", 1000, 99.8, 10_000_000).shares == 0
    fill = discounted.trade("2022-08-11", "1216", "BUY", 1000, 99.8, 10_000_000)
    assert fill.shares == 1000 and fill.status == "成交"
    assert discounted.cash >= 0


def test_cost_models_registry_contains_named_schedules():
    assert set(COST_MODELS) == {"legacy", "stock-standard", "stock-discount-60"}
    assert cost_model("stock-standard") is STOCK_STANDARD
