from dataclasses import dataclass
from datetime import date, datetime, timedelta


LOCAL_WARNING = 0.06
LOCAL_SEVERE = 0.12
LOCAL_CONFIRMATION = 0.04
SOX_SHOCK = 0.07
SOX_MAX_AGE = timedelta(days=7)
GOOGLE_DRAWDOWN = 0.30
CONFIRM_DAYS = 3
LOOKAHEAD = 20
ALERT_LOSS = 0.08
TARGETS = {"常態": 1.0, "升溫": 0.5, "最高風險": 0.0, "修復": 0.5}


@dataclass(frozen=True)
class MarketDay:
    day: date
    decision_at: datetime
    market_open: float
    market_close: float
    previous_close: float | None
    total_return_close: float
    market_drawdown: float | None
    market_below_ma: bool | None
    market_below_long_ma: bool | None
    sox_day: date | None
    sox_available_at: datetime | None
    sox_close: float | None
    sox_five_day: float | None
    sox_drawdown: float | None
    previous_sox_day: date | None
    previous_sox_close: float | None
    etf_open: float | None
    etf_high: float | None
    etf_low: float | None
    etf_close: float | None
    etf_reference: float | None
    etf_turnover_limit: float | None
    split_ratio: int
    dividend: float
    dividend_payment: date | None

    @property
    def fresh_sox(self):
        return self.sox_available_at is not None and (
            self.decision_at - self.sox_available_at <= SOX_MAX_AGE
        )

    @property
    def new_sox_return(self):
        if not self.fresh_sox or self.previous_sox_day is None or self.sox_day == self.previous_sox_day:
            return None
        return self.sox_close / self.previous_sox_close - 1


def market_days(db):
    records = db.execute("""
        WITH taiwan AS (
            SELECT day, open, close,
                   timezone('Asia/Taipei', day + INTERVAL '8 hours 30 minutes') AS decision_at,
                   lag(close) OVER (ORDER BY day) AS prev,
                   CASE WHEN count(*) OVER prior60 = 60 THEN max(close) OVER prior60 END AS high60,
                   CASE WHEN count(*) OVER prior60 = 60 THEN avg(close) OVER prior60 END AS ma60,
                   CASE WHEN count(*) OVER prior240 = 240 THEN avg(close) OVER prior240 END AS ma240
            FROM taiex
            WINDOW prior60 AS (ORDER BY day ROWS BETWEEN 60 PRECEDING AND 1 PRECEDING),
                   prior240 AS (ORDER BY day ROWS BETWEEN 240 PRECEDING AND 1 PRECEDING)
        ), american AS (
            SELECT day,
                   timezone('America/New_York', day + INTERVAL '16 hours') AS availability,
                   close,
                   close / lag(close, 5) OVER (ORDER BY day) - 1 AS change5,
                   CASE WHEN count(*) OVER recent = 252 THEN close / max(close) OVER recent - 1 END AS drawdown
            FROM sox
            WINDOW recent AS (ORDER BY day ROWS BETWEEN 251 PRECEDING AND CURRENT ROW)
        ), etf_features AS (
            SELECT *,
                   lag(close) OVER (ORDER BY day) AS previous_close,
                   CASE WHEN count(*) OVER prior = 20 THEN 0.01 * median(turnover) OVER prior END AS turnover_limit
            FROM etf
            WINDOW prior AS (ORDER BY day ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING)
        )
        SELECT t.day, t.decision_at, t.open, t.close, t.prev, tr.close,
               t.prev / t.high60 - 1, t.prev < t.ma60, t.prev < t.ma240,
               s.day, s.availability, s.close, s.change5, s.drawdown,
               lag(s.day) OVER (ORDER BY t.day), lag(s.close) OVER (ORDER BY t.day),
               f.open, f.high, f.low, f.close, coalesce(d.reference, p.reference, f.previous_close),
               f.turnover_limit, coalesce(p.ratio, 1), coalesce(d.amount, 0), d.payment_day
        FROM taiwan t
        ASOF LEFT JOIN american s ON t.decision_at >= s.availability
        JOIN taiex_total_return tr ON tr.day = t.day
        LEFT JOIN etf_features f ON f.day = t.day
        LEFT JOIN dividends d ON d.day = t.day
        LEFT JOIN splits p ON p.day = t.day
        ORDER BY t.day
    """).fetchall()
    return [MarketDay(*row) for row in records]


def raw_pressures(row):
    local = None
    if row.market_drawdown is not None:
        local = 0
        if row.market_drawdown <= -LOCAL_SEVERE:
            local = 2
        elif row.market_drawdown <= -LOCAL_WARNING and row.market_below_ma:
            local = 1
    external = None
    if local is not None and row.fresh_sox and row.sox_five_day is not None:
        raises_risk = row.sox_five_day <= -SOX_SHOCK and row.market_drawdown <= -LOCAL_CONFIRMATION
        external = min(2, local + int(raises_risk))
    google = None
    if row.fresh_sox and row.sox_drawdown is not None and row.market_below_long_ma is not None:
        google = 2 if row.sox_drawdown <= -GOOGLE_DRAWDOWN and row.market_below_long_ma else 0
    return local, external, google


@dataclass
class RiskState:
    current: str = "常態"
    quiet_days: int = 0

    def step(self, pressure):
        if pressure is None:
            self.quiet_days = 0
            return None
        if pressure == 2:
            self.current = "最高風險"
            self.quiet_days = 0
        elif self.current in ("最高風險", "修復"):
            self.quiet_days = self.quiet_days + 1 if pressure == 0 else 0
            if self.quiet_days == CONFIRM_DAYS:
                self.current = "修復" if self.current == "最高風險" else "常態"
                self.quiet_days = 0
        else:
            self.current = "升溫" if pressure == 1 else "常態"
        return self.current


def decisions(days):
    local, external, google = RiskState(), RiskState(), RiskState()
    return {
        row.day: tuple(
            state.step(pressure)
            for state, pressure in zip((local, external, google), raw_pressures(row), strict=True)
        )
        for row in days
    }


def stress_labels(days, stop):
    """回傳當日標籤和首次觸及門檻的日期；跨越迄日的觀察窗留空。"""
    until_stop = [row for row in days if row.day <= stop]
    results = {}
    for index in range(1, len(until_stop) - LOOKAHEAD + 1):
        row = until_stop[index]
        threshold = until_stop[index - 1].total_return_close * (1 - ALERT_LOSS)
        hit_day = next(
            (future.day for future in until_stop[index:index + LOOKAHEAD]
             if future.total_return_close <= threshold),
            None,
        )
        results[row.day] = hit_day
    return results
