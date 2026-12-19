from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
from statistics import median
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class ListingRecord:
    """A bitemporal listing/classification version.

    Each change is a new record with a later ``available_at``; do not overwrite
    the earlier row. ``valid_to`` is exclusive and must reflect what was known
    in that version, not a current-history correction pasted onto an old row.
    """

    stock_id: str
    market: str
    security_type: str
    industry: str
    is_financial: bool
    valid_from: date
    valid_to: date | None
    available_at: datetime

    def __post_init__(self):
        if not all((self.stock_id, self.market, self.security_type, self.industry)):
            raise ValueError("標的資料缺少代號、市場、證券類型或產業")
        if not isinstance(self.is_financial, bool):
            raise ValueError("金融業分類必須明確為是或否；未知分類不得進入標的池")
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise ValueError("標的有效期間必須為正")
        if self.available_at.tzinfo is None or self.available_at.utcoffset() is None:
            raise ValueError("標的資料 available_at 必須包含時區")


@dataclass(frozen=True)
class LiquidCandidate:
    stock_id: str
    industry: str
    median_turnover: float
    traded_session_ratio: float


def listing_as_of(listings, decision_at):
    """Return active known listing versions, rejecting contradictory spells."""
    listing_versions = {}
    for listing in listings:
        if listing.available_at > decision_at:
            continue
        version_key = (listing.stock_id, listing.valid_from)
        versions = listing_versions.setdefault(version_key, [])
        if any(previous.available_at == listing.available_at for previous in versions):
            raise ValueError(f"標的分類在同一公告時點有重複版本：{version_key}")
        versions.append(listing)

    active = {}
    local_day = decision_at.astimezone(ZoneInfo("Asia/Taipei")).date()
    for (stock_id, _), versions in listing_versions.items():
        listing = max(versions, key=lambda version: version.available_at)
        if listing.valid_from > local_day or (
            listing.valid_to is not None and local_day >= listing.valid_to
        ):
            continue
        if stock_id in active:
            raise ValueError(f"標的有重疊的上市有效期間：{stock_id}")
        active[stock_id] = listing
    return active


def liquid_universe(
    decision_at,
    sessions,
    listings,
    turnovers,
    *,
    lookback_sessions,
    min_median_turnover,
    min_traded_session_ratio,
):
    """Screen listed non-financial ordinary shares using only prior-session data.

    Missing turnover observations fail closed instead of being treated as zero.
    Explicit zero turnover counts as a non-traded session.
    """
    if decision_at.tzinfo is None or decision_at.utcoffset() is None:
        raise ValueError("標的池決策時點必須包含時區")
    if (not isinstance(lookback_sessions, int) or isinstance(lookback_sessions, bool)
            or lookback_sessions <= 0 or not isfinite(min_median_turnover)
            or min_median_turnover <= 0):
        raise ValueError("流動性期間及成交額門檻必須大於零")
    if not 0 <= min_traded_session_ratio <= 1:
        raise ValueError("有成交日比例門檻必須介於 0 與 1")
    if list(sessions) != sorted(set(sessions)):
        raise ValueError("市場交易日必須依序且不得重複")

    local_day = decision_at.astimezone(ZoneInfo("Asia/Taipei")).date()
    prior_sessions = [day for day in sessions if day < local_day]
    if len(prior_sessions) < lookback_sessions:
        raise ValueError("決策日前市場交易日不足，無法計算流動性")
    window = prior_sessions[-lookback_sessions:]

    result = []
    active_listing = listing_as_of(listings, decision_at)

    for stock_id, listing in active_listing.items():
        if (listing.market != "上市" or listing.security_type != "普通股"
                or listing.is_financial):
            continue
        history = turnovers.get(stock_id, {})
        if any(day not in history for day in window):
            continue
        amounts = [history[day] for day in window]
        if any(amount is None or not isfinite(amount) or amount < 0 for amount in amounts):
            continue
        typical_turnover = median(amounts)
        active_ratio = sum(amount > 0 for amount in amounts) / lookback_sessions
        if (typical_turnover >= min_median_turnover
                and active_ratio >= min_traded_session_ratio):
            result.append(LiquidCandidate(stock_id, listing.industry, typical_turnover, active_ratio))
    return tuple(sorted(result, key=lambda candidate: candidate.stock_id))
