from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite


FACT_SCHEMA = """
    stock_id VARCHAR NOT NULL,
    dataset VARCHAR NOT NULL,
    metric VARCHAR NOT NULL,
    period_end DATE NOT NULL,
    value DOUBLE NOT NULL,
    unit VARCHAR NOT NULL,
    available_at TIMESTAMPTZ,
    captured_at TIMESTAMPTZ NOT NULL,
    source_url VARCHAR NOT NULL,
    source_record_id VARCHAR NOT NULL,
    revision_id VARCHAR NOT NULL,
    PRIMARY KEY (stock_id, dataset, metric, period_end, source_record_id, revision_id)
"""
FACT_COLUMNS = (
    "stock_id, dataset, metric, period_end, value, unit, available_at, captured_at, "
    "source_url, source_record_id, revision_id"
)


@dataclass(frozen=True)
class FundamentalFact:
    stock_id: str
    dataset: str
    metric: str
    period_end: date
    value: float
    unit: str
    available_at: datetime | None
    captured_at: datetime
    source_url: str
    source_record_id: str
    revision_id: str = "original"

    def __post_init__(self):
        if not all((
            self.stock_id, self.dataset, self.metric, self.unit, self.source_url,
            self.source_record_id, self.revision_id,
        )):
            raise ValueError("基本面資料缺少代號、資料集、欄位、單位或來源識別")
        if not isfinite(self.value):
            raise ValueError("基本面數值須為有限數")
        if self.available_at is not None and not _aware(self.available_at):
            raise ValueError("available_at 必須包含時區；未知時點請留空")
        if not _aware(self.captured_at):
            raise ValueError("captured_at 必須包含時區")


def _aware(value):
    return value.tzinfo is not None and value.utcoffset() is not None


def write_facts(connection, facts):
    """Append facts without replacing earlier source records or revisions."""
    connection.execute(f"CREATE TABLE IF NOT EXISTS fundamental_facts ({FACT_SCHEMA})")
    rows = [
        (
            fact.stock_id, fact.dataset, fact.metric, fact.period_end, fact.value, fact.unit,
            fact.available_at, fact.captured_at, fact.source_url, fact.source_record_id,
            fact.revision_id,
        )
        for fact in facts
    ]
    if rows:
        placeholders = ", ".join("?" for _ in range(11))
        connection.executemany(
            f"INSERT INTO fundamental_facts ({FACT_COLUMNS}) VALUES ({placeholders})",
            rows,
        )


def read_facts(connection, stock_id=None):
    query = f"SELECT {FACT_COLUMNS} FROM fundamental_facts"
    params = []
    if stock_id is not None:
        query += " WHERE stock_id = ?"
        params.append(stock_id)
    query += " ORDER BY stock_id, dataset, metric, period_end, captured_at, source_record_id"
    rows = connection.execute(query, params).fetchall()
    return tuple(FundamentalFact(*row) for row in rows)


def facts_as_of(facts, stock_id, decision_at):
    """Return the latest published revision per dataset/metric/period at cutoff."""
    if not _aware(decision_at):
        raise ValueError("決策時點必須包含時區")

    latest = {}
    seen = set()
    for fact in facts:
        if (fact.stock_id != stock_id or fact.available_at is None
                or fact.available_at > decision_at):
            continue
        key = (fact.stock_id, fact.dataset, fact.metric, fact.period_end)
        publication_key = (*key, fact.available_at)
        if publication_key in seen:
            raise ValueError(f"同一基本面欄位與公告時點有重複版本：{publication_key}")
        seen.add(publication_key)
        if key not in latest or fact.available_at > latest[key].available_at:
            latest[key] = fact
    return tuple(sorted(latest.values(), key=lambda fact: (fact.metric, fact.period_end)))
