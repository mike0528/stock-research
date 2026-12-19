import csv
from dataclasses import dataclass
from datetime import date
from math import prod
from statistics import covariance, median, variance
from urllib.parse import urlsplit

from .company_data import stock_code
from .data import digest


MARKET_SHOCK = -0.03
SOX_SHOCK = -0.05
EVIDENCE_AGE = {"營運衝擊": 365, "財務承受力": 180}
EVIDENCE_COLUMNS = {"stock_id", "axis", "factor", "published_on", "rating", "source", "note"}


@dataclass(frozen=True)
class Evidence:
    stock_id: str
    axis: str
    factor: str
    published_on: date
    rating: str
    source: str
    note: str


def read_evidence(path):
    if path is None:
        return [], None
    content = path.read_bytes()
    reader = csv.DictReader(content.decode("utf-8-sig").splitlines(keepends=True))
    if set(reader.fieldnames or []) != EVIDENCE_COLUMNS or len(reader.fieldnames) != len(EVIDENCE_COLUMNS):
        raise ValueError(f"個股證據欄位應為：{', '.join(sorted(EVIDENCE_COLUMNS))}")
    items, seen = [], set()
    for line, row in enumerate(reader, start=2):
        if set(row) != EVIDENCE_COLUMNS or not all(value and value.strip() for value in row.values()):
            raise ValueError(f"個股證據第 {line} 列有缺漏或多餘欄位")
        values = {key: value.strip() for key, value in row.items()}
        values["stock_id"] = stock_code(values["stock_id"])
        values["published_on"] = date.fromisoformat(values["published_on"])
        item = Evidence(**values)
        url = urlsplit(item.source)
        if (item.axis not in EVIDENCE_AGE or item.rating not in ("高", "中", "低", "未知")
                or url.scheme not in ("http", "https") or not url.hostname):
            raise ValueError(f"個股證據第 {line} 列的面向、等級或來源不支援")
        key = (item.stock_id, item.axis, item.factor, item.published_on)
        if key in seen:
            raise ValueError(f"同一個股因子在同一天有多筆覆核紀錄：{key}")
        seen.add(key)
        items.append(item)
    return items, digest(content)


def evidence_at(items, stock_id, decision_day):
    latest = {}
    for item in items:
        # Date-only evidence enters no earlier than the day after publication.
        if item.stock_id != stock_id or item.published_on >= decision_day:
            continue
        key = (item.axis, item.factor)
        if key not in latest or latest[key].published_on < item.published_on:
            latest[key] = item
    return [
        (item, (decision_day - item.published_on).days > EVIDENCE_AGE[item.axis])
        for _, item in sorted(latest.items())
    ]


@dataclass(frozen=True)
class PriceRisk:
    pairs: int
    market_impact: float | None
    sox_impact: float | None
    turnover_5d: float | None
    liquidity_ratio: float | None
    relative_return: float | None

    @property
    def shock_return(self):
        if self.market_impact is None or self.sox_impact is None:
            return None
        return self.market_impact + self.sox_impact

    @property
    def rating(self):
        shock = self.shock_return
        if shock is None or self.liquidity_ratio is None:
            return "未知"
        level = 2 if shock <= -0.05 else 1 if shock <= -0.02 else 0
        if self.liquidity_ratio < 0.60:
            level = min(2, level + 1)
        return ("低", "中", "高")[level]


@dataclass(frozen=True)
class RecoveryObservation:
    stress_return: float
    worst_from_start: float
    rebound: float
    relative_return: float


@dataclass(frozen=True)
class CompanyCard:
    code: str
    price: PriceRisk
    evidence: list[tuple[Evidence, bool]]
    recovery: RecoveryObservation | None


def fitted_impacts(pairs):
    if len(pairs) < 40:
        return None, None
    market, sox, stock = zip(*pairs, strict=True)
    market_var, sox_var, joint = variance(market), variance(sox), covariance(market, sox)
    determinant = market_var * sox_var - joint**2
    if min(market_var, sox_var) < 1e-8 or determinant <= 0.05 * market_var * sox_var:
        return None, None
    stock_market, stock_sox = covariance(stock, market), covariance(stock, sox)
    market_beta = (sox_var * stock_market - joint * stock_sox) / determinant
    sox_beta = (market_var * stock_sox - joint * stock_market) / determinant
    return market_beta * MARKET_SHOCK, sox_beta * SOX_SHOCK


def price_risk(days, observations, decision_day):
    """Estimate from trades and corresponding Taiwan sessions strictly before the decision."""
    prior_index = [index for index, row in enumerate(days) if row.day < decision_day]
    pairs, comparative = [], []
    for index in prior_index[-60:]:
        row = days[index]
        observed = observations.get(row.day)
        stock_return = observed[1] if observed else None
        # A missing US session update is not imputed as zero.
        if index == 0 or stock_return is None:
            comparative.append(None)
            continue
        market_return = row.total_return_close / days[index - 1].total_return_close - 1
        comparative.append((stock_return, market_return))
        if row.new_sox_return is not None:
            pairs.append((market_return, row.new_sox_return, stock_return))
    short = comparative[-20:]
    relative = None
    if len(short) == 20 and all(value is not None for value in short):
        relative = prod(1 + stock for stock, _ in short) / prod(1 + market for _, market in short) - 1

    turnover = [
        observations.get(days[index].day, (None, None))[0] for index in prior_index[-25:]
    ]
    recent_turnover, liquidity = None, None
    if len(turnover) == 25 and all(value is not None for value in turnover):
        recent_turnover = median(turnover[-5:])
        liquidity = recent_turnover / median(turnover[:20])
    market_impact, sox_impact = fitted_impacts(pairs)
    return PriceRisk(len(pairs), market_impact, sox_impact, recent_turnover, liquidity, relative)


def last_stress_entry(days, states, decision_day):
    previous, entry = None, None
    for row in days:
        if row.day >= decision_day:
            break
        state = states[row.day][1]
        if state is None:
            continue
        if state == "最高風險" and previous != state:
            entry = row.day
        previous = state
    return entry


def observe_recovery(days, observations, entry, decision_day):
    sessions = [
        index for index, row in enumerate(days) if entry <= row.day < decision_day
    ]
    if not sessions or sessions[0] == 0:
        return None
    wealth, low = 1.0, 1.0
    for index in sessions:
        _, change = observations.get(days[index].day, (None, None))
        if change is None:
            return None
        wealth *= 1 + change
        low = min(wealth, low)
    market = days[sessions[-1]].total_return_close / days[sessions[0] - 1].total_return_close
    return RecoveryObservation(wealth - 1, low - 1, wealth / low - 1, wealth / market - 1)


def company_cards(db, days, decision_day, codes, items, *, stress_entry=None):
    result = []
    for code in codes:
        observations = {
            day: (turnover, change) for day, turnover, change in db.execute("""
                SELECT day, turnover, session_return
                FROM company_daily
                WHERE stock_id = ? AND day < ?
            """, [code, decision_day]).fetchall()
        }
        price = price_risk(days, observations, decision_day)
        recovery = observe_recovery(days, observations, stress_entry, decision_day) if stress_entry else None
        result.append(CompanyCard(code, price, evidence_at(items, code, decision_day), recovery))
    return result
