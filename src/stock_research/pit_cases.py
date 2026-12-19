"""Small, manually reviewed PIT evidence snapshots; not a securities universe."""

import csv
import io
import json
from datetime import date, datetime

import duckdb

from .data import code_version, digest, publish
from .point_in_time import FundamentalFact, facts_as_of, read_facts, write_facts


def csv_rows(content):
    return list(csv.DictReader(io.StringIO(content.decode("utf-8"), newline="")))


def parse_facts(content):
    facts = []
    for row in csv_rows(content):
        if not row["value"]:
            continue
        status = row["availability_status"]
        if status not in ("verified_original_report", "verified_source_version",
                          "publication_time_unverified"):
            raise ValueError(f"未支援的數值可得時間狀態：{status}")
        if status == "publication_time_unverified" and row["available_at"]:
            raise ValueError("未核實首發時間的數值不可指定 available_at")
        if status != "publication_time_unverified" and not row["available_at"]:
            raise ValueError("已核實的數值缺少 available_at")
        facts.append(FundamentalFact(
            stock_id=row["stock_id"], dataset=row["dataset"], metric=row["metric"],
            period_end=date.fromisoformat(row["period_end"]), value=float(row["value"]),
            unit=row["unit"],
            available_at=datetime.fromisoformat(row["available_at"]) if row["available_at"] else None,
            captured_at=datetime.fromisoformat(row["captured_at"]),
            source_url=row["source_url"], source_record_id=row["source_record_id"],
            revision_id=row.get("revision_id") or "original",
        ))
        if facts[-1].available_at is not None and facts[-1].available_at > facts[-1].captured_at:
            raise ValueError("數值可得時間不可晚於證據擷取時間")
    # Duplicate keys must fail during import, rather than silently overwrite.
    keys = [(f.stock_id, f.dataset, f.metric, f.period_end, f.source_record_id, f.revision_id)
            for f in facts]
    if len(keys) != len(set(keys)):
        raise ValueError("基本面來源版本重複")
    return facts


def parse_events(content):
    events = csv_rows(content)
    seen = set()
    for event in events:
        required = (
            "stock_id", "event", "available_at", "effective_date", "source_url", "source_record_id",
        )
        if not all(event.get(key) for key in required):
            raise ValueError("事件缺少欄位")
        available = datetime.fromisoformat(event["available_at"])
        if available.tzinfo is None or available.utcoffset() is None:
            raise ValueError("事件可得時間必須包含時區")
        date.fromisoformat(event["effective_date"])
        key = (event["stock_id"], event["source_record_id"])
        if key in seen:
            raise ValueError("事件來源版本重複")
        seen.add(key)
    return events


def sync_cases(facts_file, events_file, output):
    inputs = {"facts.csv": facts_file.read_bytes(), "events.csv": events_file.read_bytes()}
    facts = parse_facts(inputs["facts.csv"])
    parse_events(inputs["events.csv"])

    def write(stage):
        for name, content in inputs.items():
            (stage / name).write_bytes(content)
        db_file = stage / "facts.duckdb"
        with duckdb.connect(str(db_file)) as db:
            db.execute("BEGIN TRANSACTION")
            try:
                write_facts(db, facts)
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
        manifest = {
            "schema": 2, "scope": "named_cases_only", "code_sha256": code_version(),
            "files": {**{name: digest(content) for name, content in inputs.items()},
                      "facts.duckdb": digest(db_file.read_bytes())},
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    publish(output, write)


def case_as_of(snapshot, stock_id, decision):
    if decision.tzinfo is None or decision.utcoffset() is None:
        raise ValueError("決策時間必須包含時區")
    manifest_bytes = (snapshot / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    if manifest.get("schema") not in (1, 2) or manifest.get("scope") != "named_cases_only":
        raise ValueError("不支援此案例快照")
    contents = {}
    for name in ("facts.csv", "events.csv"):
        contents[name] = (snapshot / name).read_bytes()
        if digest(contents[name]) != manifest["files"][name]:
            raise ValueError(f"案例快照內容已變動：{name}")
    if manifest["schema"] == 2:
        db_file = snapshot / "facts.duckdb"
        if digest(db_file.read_bytes()) != manifest["files"]["facts.duckdb"]:
            raise ValueError("案例快照內容已變動：facts.duckdb")
        with duckdb.connect(str(db_file), read_only=True) as db:
            facts = read_facts(db, stock_id)
    else:
        facts = parse_facts(contents["facts.csv"])
    events = parse_events(contents["events.csv"])
    known_facts = facts_as_of(facts, stock_id, decision)
    known_events = [e for e in events if e["stock_id"] == stock_id
                    and datetime.fromisoformat(e["available_at"]) <= decision]
    return {
        "scope": "具名案例；不是完整標的池或交易資格判定",
        "snapshot_sha256": digest(manifest_bytes),
        "stock_id": stock_id,
        "decision_at": decision.isoformat(),
        "facts": [{
            "dataset": f.dataset, "metric": f.metric, "period_end": str(f.period_end),
            "value": f.value, "unit": f.unit, "available_at": f.available_at.isoformat(),
            "source_url": f.source_url, "source_record_id": f.source_record_id,
            "revision_id": f.revision_id,
        } for f in known_facts],
        "events": known_events,
        "limitations": [
            "無完整上市身分、流動性及停復牌歷史，不可判定入選或可成交",
            "首發時間未知的基本面不納入；未公開事件不顯示",
        ],
    }
