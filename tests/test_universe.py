from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from stock_research.universe import ListingRecord, liquid_universe


TAIPEI = ZoneInfo("Asia/Taipei")
DECISION = datetime(2022, 4, 5, 8, 30, tzinfo=TAIPEI)
SESSIONS = [date(2022, 4, 1) - timedelta(days=day) for day in range(6, -1, -1)]
SESSIONS = sorted(day for day in SESSIONS if day.weekday() < 5)
WINDOW = SESSIONS[-3:]


def listing(code, *, market="上市", security_type="普通股", industry="食品", is_financial=False,
            available_at=datetime(2022, 1, 1, tzinfo=TAIPEI), valid_from=date(2020, 1, 1),
            valid_to=None):
    return ListingRecord(
        code, market, security_type, industry, is_financial, valid_from, valid_to, available_at,
    )


def test_liquidity_window_uses_only_prior_sessions_and_excludes_nonqualifying_shares():
    prior = [day for day in SESSIONS if day < DECISION.date()]
    turnover = {
        "1216": {day: amount for day, amount in zip(WINDOW, (1_000_000, 2_000_000, 3_000_000))},
        "2330": {day: 100_000_000 for day in prior},
        "2881": {day: 100_000_000 for day in prior},
        "6488": {day: 100_000_000 for day in prior},
        "9999": {day: 100_000_000 for day in prior},
    }
    turnover["1216"][DECISION.date()] = 10**12
    candidates = liquid_universe(
        DECISION, SESSIONS + [DECISION.date()],
        [
            listing("1216"),
            listing("2330"),
            listing("2881", industry="金融保險業", is_financial=True),
            listing("6488", market="上櫃"),
            listing("9999", security_type="特別股"),
        ],
        turnover,
        lookback_sessions=3,
        min_median_turnover=1_000_000,
        min_traded_session_ratio=1,
    )
    assert [candidate.stock_id for candidate in candidates] == ["1216", "2330"]
    assert candidates[0].median_turnover == 2_000_000


def test_unknown_or_future_listing_classification_is_not_used():
    later = listing("1216", available_at=datetime(2022, 4, 5, 9, 0, tzinfo=TAIPEI))
    turnover = {"1216": {day: 10_000_000 for day in WINDOW}}
    result = liquid_universe(
        DECISION, SESSIONS, [later], turnover, lookback_sessions=3,
        min_median_turnover=1, min_traded_session_ratio=0,
    )
    assert result == ()


def test_delisted_or_missing_turnover_history_does_not_enter_the_pool():
    delisted = listing("1216", valid_to=DECISION.date())
    missing = listing("2330")
    turnover = {"2330": {day: 10_000_000 for day in WINDOW[:-1]}}
    result = liquid_universe(
        DECISION, SESSIONS, [delisted, missing], turnover, lookback_sessions=3,
        min_median_turnover=1, min_traded_session_ratio=0,
    )
    assert result == ()


def test_listing_revision_takes_effect_only_when_the_revision_is_known():
    original = listing("1216")
    delisting_revision = listing(
        "1216",
        available_at=datetime(2022, 4, 6, 9, 0, tzinfo=TAIPEI),
        valid_to=date(2022, 4, 5),
    )
    turnover = {"1216": {day: 10_000_000 for day in SESSIONS}}
    before_revision = liquid_universe(
        DECISION, SESSIONS, [original, delisting_revision], turnover,
        lookback_sessions=3, min_median_turnover=1, min_traded_session_ratio=0,
    )
    after_decision = datetime(2022, 4, 7, 8, 30, tzinfo=TAIPEI)
    after_revision = liquid_universe(
        after_decision, SESSIONS, [original, delisting_revision], turnover,
        lookback_sessions=3, min_median_turnover=1, min_traded_session_ratio=0,
    )
    assert [candidate.stock_id for candidate in before_revision] == ["1216"]
    assert after_revision == ()


def test_latest_known_classification_supersedes_old_industry_and_financial_flag():
    original = listing("1216", industry="食品")
    revised = listing(
        "1216", industry="金融保險業", is_financial=True,
        available_at=datetime(2022, 4, 6, 9, 0, tzinfo=TAIPEI),
    )
    turnover = {"1216": {day: 10_000_000 for day in SESSIONS}}
    result = liquid_universe(
        datetime(2022, 4, 7, 8, 30, tzinfo=TAIPEI), SESSIONS, [original, revised], turnover,
        lookback_sessions=3, min_median_turnover=1, min_traded_session_ratio=0,
    )
    assert result == ()


def test_duplicate_listing_version_timestamp_is_rejected():
    first = listing("1216")
    conflicting = listing("1216", industry="電子零組件業")
    with pytest.raises(ValueError, match="重複版本"):
        liquid_universe(
            DECISION, SESSIONS, [first, conflicting], {"1216": {day: 10_000_000 for day in SESSIONS}},
            lookback_sessions=3, min_median_turnover=1, min_traded_session_ratio=0,
        )


def test_invalid_session_calendar_or_timezone_is_rejected():
    with pytest.raises(ValueError, match="交易日"):
        liquid_universe(
            DECISION, [SESSIONS[0], SESSIONS[0]], [], {}, lookback_sessions=1,
            min_median_turnover=1, min_traded_session_ratio=0,
        )
    with pytest.raises(ValueError, match="時區"):
        liquid_universe(
            datetime(2022, 4, 5, 8, 30), SESSIONS, [], {}, lookback_sessions=1,
            min_median_turnover=1, min_traded_session_ratio=0,
        )
