"""展示版：把既有快照的市場風險卡與個股觀察卡輸出成單一頁面。"""

from __future__ import annotations

import html
import json
from datetime import date
from zoneinfo import ZoneInfo

from .company_risk import EVIDENCE_AGE, MARKET_SHOCK, SOX_SHOCK, last_stress_entry
from .data import TAIPEI, code_version, digest, publish
from .report import card_context, percent


AXES = ("營運衝擊", "財務承受力")
NEW_YORK = ZoneInfo("America/New_York")
GLOBAL_LIMITATIONS = (
    "展示版只重播既有歷史快照，不自動更新資料，也不寫入前瞻帳本。",
    "市場狀態由台股及費半的固定規則重播；法人與信用因子尚未納入市場模型。",
    "個股評估供觀察，市場持股上限仍適用；跌後買價與復倉排序須另行重估。",
    "股價情境為固定敏感度試算，不是當日跌幅或崩盤機率預測；營運衝擊與財務承受力使用附來源的人工覆核，逾期列未知。",
    "修復期只顯示價格修復觀察；股價反彈不代表可復倉，未產出估值價帶或買進排名。",
    "快照為日後整理之歷史資料，擷取時間與來源雜湊列於下方；非 2022 年盤前即時封存，供應商後續修訂與完整歷史版本限制見 README 與資料需求。",
    "2024–2025 保留期未開啟；本頁不包含正式選股、估值或復倉回測結論。",
)


def _source_records(manifest):
    records = []
    for name, source in sorted((manifest or {}).get("sources", {}).items()):
        records.append({
            "name": name,
            "url": source.get("url"),
            "fetched_at": source.get("fetched_at"),
            "sha256": source.get("sha256"),
            "file": source.get("file"),
        })
    return records


def _provenance(
    snapshot_id, market_manifest, company_id, company_manifest,
    evidence_id, evidence_count, evidence_source, inputs,
):
    market_manifest = market_manifest or {}
    company_manifest = company_manifest or {}
    evidence = None
    if evidence_id is not None:
        evidence = {
            "path": evidence_source,
            "sha256": evidence_id,
            "records": evidence_count,
        }
    return {
        "market_snapshot_sha256": snapshot_id,
        "market_coverage": {
            "start": market_manifest.get("start"),
            "end": market_manifest.get("end"),
        },
        "market_code_sha256": market_manifest.get("code_sha256"),
        "market_sources": _source_records(market_manifest),
        "twse_audit": market_manifest.get("twse_audit", []),
        "company_snapshot_sha256": company_id,
        "company_coverage": {
            "start": company_manifest.get("start"),
            "end": company_manifest.get("end"),
            "codes": company_manifest.get("coverage", {}),
        },
        "company_code_sha256": company_manifest.get("code_sha256"),
        "company_sources": _source_records(company_manifest),
        "evidence": evidence,
        "code_sha256": code_version(),
        "inputs": inputs or {},
        "limitations": list(GLOBAL_LIMITATIONS),
    }


def _market_payload(row, state_tuple, previous_row, snapshot_id, market_manifest):
    context = card_context(row, state_tuple)
    target = context["target"]
    if target is None:
        target_label = "資料不足"
        target_note = "資料不足，暫不給新部位建議"
        target_tone = "unknown"
    else:
        target_label = f"{target:.0%}"
        target_note = (
            "可建議暫時清倉，實際成交另計"
            if target == 0 else "研究規則輸出，實際成交與未成交另計"
        )
        target_tone = "danger" if target == 0 else "warn" if target < 1 else "normal"

    decision_at = row.decision_at.astimezone(TAIPEI)
    fresh_sox = bool(row.fresh_sox)
    sox_available = row.sox_available_at if fresh_sox else None
    sox = {
        "fresh": fresh_sox,
        "close_day": str(row.sox_day) if fresh_sox and row.sox_day else None,
        "available_at": sox_available.isoformat() if sox_available else None,
        "available_at_label_taipei": (
            sox_available.astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M %Z")
            if sox_available else None
        ),
        "available_at_label_source": (
            sox_available.astimezone(NEW_YORK).strftime("%Y-%m-%d %H:%M %Z")
            if sox_available else None
        ),
        "five_day_return": row.sox_five_day if fresh_sox else None,
        "new_return": row.new_sox_return if fresh_sox else None,
        "cutoff_label": (
            f"{row.sox_day} 收盤" if fresh_sox and row.sox_day else "無近期資料"
        ),
    }
    market_manifest = market_manifest or {}
    coverage_start, coverage_end = market_manifest.get("start"), market_manifest.get("end")
    coverage = (
        f"快照範圍 {coverage_start} 至 {coverage_end}"
        if coverage_start and coverage_end else "快照範圍未知"
    )
    return {
        "day": str(row.day),
        "decision_at": decision_at.isoformat(),
        "decision_at_label": decision_at.strftime("%Y-%m-%d %H:%M %Z"),
        "state": context["external"] or "資料不足",
        "local_state": context["local"] or "資料不足",
        "google_state": context["google"] or "資料不足",
        "target_exposure": target,
        "target_label": target_label,
        "target_note": target_note,
        "target_tone": target_tone,
        "decision_summary": context["decision"].replace("**", ""),
        "sox_contribution": context["contribution"],
        "next_review": "下一個台股交易日 08:30",
        "taiex": {
            "previous_session": str(previous_row.day) if previous_row else None,
            "previous_close": row.previous_close,
            "drawdown_60d": row.market_drawdown,
            "below_ma60": row.market_below_ma,
            "cutoff_label": f"{previous_row.day} 收盤" if previous_row else "資料不足",
        },
        "sox": sox,
        "model_note": "市場狀態由台股及費半的固定規則重播。法人與信用因子尚未納入市場模型。",
        "snapshot_short": snapshot_id[:16],
        "snapshot_coverage": coverage,
    }


def _stock_payload(card, decision_day, price_cutoff):
    price = card.price
    axes = []
    for axis in AXES:
        items = []
        for item, stale in card.evidence:
            if item.axis != axis:
                continue
            items.append({
                "axis": item.axis,
                "factor": item.factor,
                "published_on": str(item.published_on),
                "age_days": (decision_day - item.published_on).days,
                "expires_after_days": EVIDENCE_AGE[item.axis],
                "rating": "未知（證據逾期）" if stale else item.rating,
                "rating_short": "未知" if stale else item.rating,
                "reviewed_rating": item.rating,
                "stale": stale,
                "source": item.source,
                "note": item.note,
            })
        summaries = []
        for item in items:
            if item["rating_short"] not in summaries:
                summaries.append(item["rating_short"])
        axes.append({
            "axis": axis,
            "items": items,
            "missing": not items,
            "summary": "／".join(summaries) if summaries else "未知",
        })

    recovery = None
    if card.recovery is not None:
        recovery = {
            "stress_return": card.recovery.stress_return,
            "worst_from_start": card.recovery.worst_from_start,
            "rebound": card.recovery.rebound,
            "relative_return": card.recovery.relative_return,
        }
    return {
        "code": card.code,
        "price": {
            "rating": price.rating,
            "shock_return": price.shock_return,
            "market_impact": price.market_impact,
            "sox_impact": price.sox_impact,
            "pairs": price.pairs,
            "turnover_5d": price.turnover_5d,
            "liquidity_ratio": price.liquidity_ratio,
            "relative_return_20d": price.relative_return,
            "cutoff_label": f"{price_cutoff} 收盤" if price_cutoff else "資料不足",
            "scenario": {"market": MARKET_SHOCK, "sox": SOX_SHOCK},
            "method_note": (
                "股價情境：台股 −3%、費半 −5%，用盤前已知的近 60 個台股交易日估計兩項敏感度。"
                "分項是控制另一指數後的歷史關聯。這是固定情境的敏感度試算，不是當日跌幅或崩盤機率預測。"
            ),
        },
        "evidence": {"axes": axes},
        "recovery": recovery,
    }


def _recovery_payload(cards, stress_entry):
    if stress_entry is None:
        return {"active": False, "stress_entry": None, "note": "", "rows": []}
    rows = []
    for card in cards:
        observation = card.recovery
        rows.append({
            "code": card.code,
            "stress_return": observation.stress_return if observation else None,
            "worst_from_start": observation.worst_from_start if observation else None,
            "rebound": observation.rebound if observation else None,
            "relative_return": observation.relative_return if observation else None,
        })
    return {
        "active": True,
        "stress_entry": str(stress_entry),
        "note": (
            "以該次最高風險起日前一日收盤為基準，按已公布的日資料累算，截止決策日前收。"
            "股價反彈只代表價格修復；是否復倉仍須複核營運及壓力估值。"
        ),
        "rows": rows,
    }


def build_display(
    days, states, dates, snapshot_id, *, market_manifest=None,
    cards_by_date=None, company_id=None, company_manifest=None,
    evidence_id=None, evidence_count=0, evidence_source=None,
    stress_by_date=None, inputs=None,
):
    """建立可序列化的展示資料；不重算交易規則，直接呈現上游卡片輸出。"""
    requested = sorted({
        value if isinstance(value, date) else date.fromisoformat(value)
        for value in dates
    })
    if not requested:
        raise ValueError("展示版至少需要一個決策日期")
    index = {row.day: position for position, row in enumerate(days)}
    cards_by_date = cards_by_date or {}
    payload_dates = []
    for decision_day in requested:
        if decision_day not in index:
            raise ValueError(f"快照沒有此台股交易日：{decision_day}")
        if decision_day not in states:
            raise ValueError(f"快照沒有此交易日的市場狀態：{decision_day}")
        position = index[decision_day]
        row = days[position]
        previous_row = days[position - 1] if position > 0 else None
        state_tuple = states[decision_day]
        if stress_by_date is None:
            stress_entry = (
                last_stress_entry(days, states, decision_day)
                if state_tuple[1] == "修復" else None
            )
        else:
            stress_entry = stress_by_date.get(decision_day)
        cards = cards_by_date.get(decision_day, [])
        price_cutoff = str(previous_row.day) if previous_row else None
        payload_dates.append({
            "date": str(decision_day),
            "market": _market_payload(
                row, state_tuple, previous_row, snapshot_id, market_manifest,
            ),
            "stocks": [
                _stock_payload(card, decision_day, price_cutoff) for card in cards
            ],
            "recovery": _recovery_payload(cards, stress_entry),
        })

    return {
        "schema": 1,
        "scope": (
            "展示版：既有快照的市場風險卡與個股觀察卡；非每日自動更新、"
            "非選股排名、非估值、非交易建議"
        ),
        "provenance": _provenance(
            snapshot_id, market_manifest, company_id, company_manifest,
            evidence_id, evidence_count, evidence_source, inputs,
        ),
        "dates": payload_dates,
    }


def write_display(output, payload):
    """以既有 publish 契約寫出不可覆寫的展示目錄。"""
    html_text = render_display(payload)
    data_text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"

    def write(stage):
        (stage / "index.html").write_text(html_text, encoding="utf-8")
        (stage / "display.json").write_text(data_text, encoding="utf-8")
        manifest = {
            "schema": 1,
            "scope": payload["scope"],
            "market_snapshot_sha256": payload["provenance"]["market_snapshot_sha256"],
            "company_snapshot_sha256": payload["provenance"]["company_snapshot_sha256"],
            "evidence_sha256": (payload["provenance"]["evidence"] or {}).get("sha256"),
            "code_sha256": payload["provenance"]["code_sha256"],
            "dates": [item["date"] for item in payload["dates"]],
            "files": {
                "index.html": digest(html_text.encode("utf-8")),
                "display.json": digest(data_text.encode("utf-8")),
            },
        }
        if payload.get("daily"):
            daily = payload["daily"]
            manifest["mode"] = "daily"
            manifest["daily"] = {
                "decision_day": daily["decision_day"],
                "run_at": daily["run_at"],
                "data_cutoff": daily["data_cutoff"],
                "check_ok": daily["checks"]["ok"],
                "warnings": daily["checks"]["warnings"],
                "ledger_status": daily["ledger"]["status"],
                "ledger_reason": daily["ledger"]["reason"],
                "prediction_id": daily["ledger"].get("prediction_id"),
            }
        (stage / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )

    publish(output, write)


def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def _pct(value):
    return percent(value)


def _money(value):
    return "資料不足" if value is None else f"NT${value:,.0f}"


def _ratio(value):
    return "資料不足" if value is None else f"{value:.2f} 倍"


def _price(value):
    return "資料不足" if value is None else f"{value:,.2f}"


def _answer(value):
    if value is None:
        return "資料不足"
    return "是" if value else "否"


def _sox_new(value):
    return "無新觀察或資料不足" if value is None else _pct(value)


def _short_hash(value):
    return "—" if not value else (value[:16] + "…" if len(value) > 16 else value)


def _tone(value):
    if value is None:
        return "unknown"
    text = str(value)
    if text.startswith("最高風險"):
        return "danger"
    if text.startswith("升溫"):
        return "warn"
    if text.startswith("修復"):
        return "recovery"
    if text.startswith("常態"):
        return "normal"
    if "高" in text:
        return "high"
    if "中" in text:
        return "medium"
    if "低" in text:
        return "low"
    return "unknown"


def _badge(text, tone=None, title=None):
    tone = tone or _tone(text)
    title_attr = f' title="{esc(title)}"' if title else ""
    return f'<span class="badge badge-{tone}"{title_attr}>{esc(text)}</span>'


STYLE = """
:root {
  --bg: #f3f0e8;
  --panel: #fffdf8;
  --panel-2: #f8f4ea;
  --ink: #1f2a30;
  --muted: #5e6a70;
  --line: #ddd5c6;
  --teal: #0f5c5c;
  --teal-dark: #0a4242;
  --danger: #a32119;
  --danger-bg: #fbe7e3;
  --warn: #9a5a08;
  --warn-bg: #fdf0d8;
  --recovery: #1c5d86;
  --recovery-bg: #e5f0f7;
  --normal: #24633c;
  --normal-bg: #e3f1e7;
  --unknown: #5d666d;
  --unknown-bg: #eceff1;
  --shadow: 0 10px 28px rgba(31, 42, 48, 0.07);
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC",
    "PingFang TC", "Microsoft JhengHei", sans-serif;
  line-height: 1.65;
  font-size: 15px;
}
[hidden] { display: none !important; }
a { color: var(--teal); text-underline-offset: 3px; }
a:hover { color: var(--teal-dark); }
code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.9em;
  background: rgba(15, 92, 92, 0.08);
  padding: 0.12em 0.38em;
  border-radius: 5px;
}
.wrap { max-width: 1140px; margin: 0 auto; padding: 0 24px; }
.topbar {
  background:
    radial-gradient(circle at 88% 8%, rgba(255, 255, 255, 0.16), transparent 30%),
    linear-gradient(135deg, #0a4242 0%, #0f5c5c 58%, #1b6f65 100%);
  color: #f7fbf8;
  padding: 38px 0 30px;
  border-bottom: 4px solid #d7a64b;
}
.topbar .eyebrow { color: #bfe3d8; }
.topbar h1 { margin: 4px 0 10px; font-size: clamp(1.7rem, 3vw, 2.45rem); letter-spacing: 0.02em; }
.lede { max-width: 780px; margin: 0 0 18px; color: #e2f1ec; font-size: 1.02rem; }
.eyebrow, .section-kicker {
  margin: 0;
  font-size: 0.76rem;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--teal);
}
.meta-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border: 1px solid rgba(255, 255, 255, 0.28);
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.14);
  color: #f2fbf8;
  font-size: 0.8rem;
}
.chip code { background: rgba(255, 255, 255, 0.13); color: #f2fbf8; }
main { padding: 26px 0 46px; }
.notice {
  border: 1px solid var(--line);
  background: var(--panel);
  border-radius: 14px;
  padding: 16px 18px;
  margin-bottom: 18px;
  box-shadow: var(--shadow);
}
.notice-scope { border-left: 5px solid #d7a64b; }
.notice h2 { margin: 0 0 6px; font-size: 1rem; }
.notice p { margin: 0; color: var(--muted); font-size: 0.92rem; }
.switch-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0 0 16px;
}
.switch-label { font-size: 0.82rem; font-weight: 700; color: var(--muted); margin-right: 4px; }
.switch-button {
  appearance: none;
  border: 1px solid var(--line);
  background: var(--panel);
  color: var(--ink);
  border-radius: 999px;
  padding: 8px 15px;
  font: inherit;
  font-weight: 650;
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s, color 0.15s, transform 0.15s;
}
.switch-button:hover { border-color: var(--teal); color: var(--teal-dark); transform: translateY(-1px); }
.switch-button[aria-pressed="true"] {
  background: var(--teal);
  border-color: var(--teal);
  color: #fff;
}
.switch-button:focus-visible, .stock-link:focus-visible {
  outline: 3px solid rgba(215, 166, 75, 0.65);
  outline-offset: 2px;
}
.panel {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 22px;
  margin-bottom: 18px;
  box-shadow: var(--shadow);
}
.market-head {
  display: flex;
  justify-content: space-between;
  gap: 20px;
  align-items: flex-start;
  margin-bottom: 18px;
}
.market-head h2 { margin: 2px 0 4px; font-size: clamp(1.35rem, 2.2vw, 1.8rem); }
.muted { color: var(--muted); }
.fineprint { color: var(--muted); font-size: 0.84rem; margin: 12px 0 0; }
.target-card {
  min-width: 250px;
  max-width: 330px;
  padding: 16px 18px;
  border-radius: 14px;
  border: 1px solid var(--line);
  background: var(--panel-2);
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.target-card.tone-danger { background: var(--danger-bg); border-color: #efb7ae; }
.target-card.tone-warn { background: var(--warn-bg); border-color: #e8ca90; }
.target-card.tone-normal { background: var(--normal-bg); border-color: #b9d9c2; }
.target-label { font-size: 0.8rem; font-weight: 700; color: var(--muted); }
.target-value { font-size: 2.5rem; line-height: 1.1; letter-spacing: -0.02em; }
.target-note { font-size: 0.84rem; color: var(--muted); }
.badge {
  display: inline-flex;
  align-items: center;
  border-radius: 999px;
  padding: 2px 9px;
  font-size: 0.78rem;
  font-weight: 700;
  white-space: nowrap;
  border: 1px solid transparent;
  vertical-align: middle;
}
.badge-danger { background: var(--danger-bg); color: var(--danger); border-color: #e8ada3; }
.badge-warn { background: var(--warn-bg); color: var(--warn); border-color: #e5c78f; }
.badge-recovery { background: var(--recovery-bg); color: var(--recovery); border-color: #a9cbe0; }
.badge-normal { background: var(--normal-bg); color: var(--normal); border-color: #acd3b9; }
.badge-high { background: var(--danger-bg); color: var(--danger); border-color: #e8ada3; }
.badge-medium { background: var(--warn-bg); color: var(--warn); border-color: #e5c78f; }
.badge-low { background: var(--normal-bg); color: var(--normal); border-color: #acd3b9; }
.badge-unknown { background: var(--unknown-bg); color: var(--unknown); border-color: #cdd4d8; }
.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 14px 0;
}
.metric-grid-3 { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.metric {
  background: var(--panel-2);
  border: 1px solid #e7e0d3;
  border-radius: 11px;
  padding: 11px 12px;
  min-width: 0;
}
.metric-label { display: block; color: var(--muted); font-size: 0.78rem; }
.metric strong { display: block; font-size: 1.25rem; line-height: 1.3; margin: 2px 0; overflow-wrap: anywhere; }
.metric strong.metric-text { font-size: 1rem; }
.metric small { display: block; color: var(--muted); font-size: 0.78rem; line-height: 1.45; }
.cutoff-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin: 12px 0;
}
.cutoff {
  border-left: 3px solid #d7a64b;
  padding: 2px 0 2px 11px;
}
.cutoff span { display: block; color: var(--muted); font-size: 0.76rem; }
.cutoff strong { display: block; font-size: 0.95rem; overflow-wrap: anywhere; }
.cutoff small { display: block; color: var(--muted); font-size: 0.78rem; line-height: 1.45; }
.section-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.section-head h2, .section-head h3 { margin: 2px 0 0; }
.section-head h2 { font-size: 1.35rem; }
.section-head h3 { font-size: 1.08rem; }
.section-note { max-width: 700px; color: var(--muted); font-size: 0.88rem; margin: 0; }
.table-wrap { overflow-x: auto; margin: 12px 0 4px; border: 1px solid var(--line); border-radius: 11px; }
table { border-collapse: collapse; width: 100%; font-size: 0.9rem; background: #fff; }
th, td { padding: 10px 12px; text-align: left; border-bottom: 1px solid #ece6da; vertical-align: top; }
th { background: var(--panel-2); color: var(--muted); font-size: 0.78rem; letter-spacing: 0.03em; white-space: nowrap; }
tr:last-child td { border-bottom: 0; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.stock-link {
  appearance: none;
  border: 1px solid transparent;
  background: transparent;
  padding: 2px 4px;
  border-radius: 6px;
  font: inherit;
  font-weight: 750;
  color: var(--teal-dark);
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 3px;
}
.stock-link.is-active { background: var(--recovery-bg); border-color: #a9cbe0; text-decoration: none; }
.mini-factor { display: flex; align-items: center; gap: 6px; margin: 2px 0; white-space: nowrap; }
.mini-factor span:first-child { font-size: 0.84rem; }
.recovery-card {
  background: #f5f9fc;
  border: 1px solid #b9d3e3;
  border-radius: 14px;
  padding: 16px 18px;
  margin: 16px 0;
}
.recovery-card h3 { margin: 0 0 4px; font-size: 1.05rem; }
.recovery-card p { margin: 0 0 8px; color: var(--muted); font-size: 0.88rem; }
.recovery-card table { background: transparent; }
.stock-tabs { margin-top: 16px; }
.stock-detail {
  border-top: 1px dashed var(--line);
  margin-top: 16px;
  padding-top: 16px;
}
.stock-detail-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 4px; }
.stock-detail-head h3 { margin: 0; font-size: 1.25rem; }
.stock-detail-head .muted { font-size: 0.86rem; }
.cutoff-line { color: var(--muted); font-size: 0.82rem; margin: 4px 0 0; }
.axis-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-top: 14px; }
.axis-block { background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 12px; padding: 13px 14px; }
.axis-block h4 { margin: 0 0 8px; font-size: 0.95rem; }
.evidence-item { background: #fff; border: 1px solid #ece6da; border-radius: 10px; padding: 10px 11px; margin-top: 8px; }
.evidence-head { display: flex; justify-content: space-between; gap: 8px; align-items: flex-start; flex-wrap: wrap; }
.evidence-head strong { font-size: 0.9rem; }
.evidence-item p { margin: 6px 0; font-size: 0.86rem; }
.evidence-meta { color: var(--muted); font-size: 0.78rem; line-height: 1.5; }
.recovery-mini { margin-top: 14px; }
.recovery-mini h4 { margin: 0 0 4px; font-size: 0.95rem; }
.provenance-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin: 12px 0 16px; }
.provenance-grid > div { background: var(--panel-2); border: 1px solid #e7e0d3; border-radius: 11px; padding: 11px 12px; }
.provenance-grid span { display: block; color: var(--muted); font-size: 0.76rem; }
.provenance-grid strong, .provenance-grid code { display: block; margin: 2px 0; overflow-wrap: anywhere; }
.provenance-grid small { display: block; color: var(--muted); font-size: 0.78rem; }
details { border: 1px solid var(--line); border-radius: 11px; padding: 10px 12px; margin: 8px 0; background: #fff; }
summary { cursor: pointer; font-weight: 700; color: var(--teal-dark); }
.source-table { margin-top: 10px; font-size: 0.8rem; }
.source-table td, .source-table th { padding: 7px 8px; }
.source-table .url { max-width: 430px; overflow-wrap: anywhere; }
.hash { word-break: break-all; }
.limitations-list { margin: 8px 0 0; padding-left: 20px; color: var(--muted); font-size: 0.88rem; }
.limitations-list li { margin: 4px 0; }
footer { color: var(--muted); font-size: 0.8rem; padding: 0 0 30px; text-align: center; }
@media (max-width: 860px) {
  .metric-grid, .metric-grid-3 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .cutoff-grid, .provenance-grid { grid-template-columns: 1fr; }
  .axis-grid { grid-template-columns: 1fr; }
  .market-head { flex-direction: column; }
  .target-card { max-width: none; width: 100%; }
}
@media (max-width: 560px) {
  .wrap { padding: 0 15px; }
  .panel { padding: 16px; }
  .metric-grid, .metric-grid-3 { grid-template-columns: 1fr; }
}
@media print {
  body { background: #fff; }
  .topbar { background: #fff; color: #000; border-bottom: 1px solid #000; }
  .topbar .eyebrow, .lede, .chip { color: #333; }
  .chip { border-color: #999; background: #fff; }
  .chip code { color: #000; background: #eee; }
  .switch-row { display: none; }
  .panel, .notice { box-shadow: none; break-inside: avoid; }
}
"""

SCRIPT = """
(function () {
  function setPressed(buttons, activeButton) {
    buttons.forEach(function (button) {
      var active = button === activeButton;
      button.setAttribute("aria-pressed", active ? "true" : "false");
      button.classList.toggle("is-active", active);
    });
  }
  var dateButtons = Array.prototype.slice.call(document.querySelectorAll("[data-date-target]"));
  var datePanels = Array.prototype.slice.call(document.querySelectorAll(".date-panel"));
  dateButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      var target = button.getAttribute("data-date-target");
      datePanels.forEach(function (panel) { panel.hidden = panel.id !== target; });
      setPressed(dateButtons, button);
    });
  });
  datePanels.forEach(function (datePanel) {
    var stockButtons = Array.prototype.slice.call(datePanel.querySelectorAll("[data-stock-target]"));
    var stockPanels = Array.prototype.slice.call(datePanel.querySelectorAll(".stock-panel"));
    stockButtons.forEach(function (button) {
      button.addEventListener("click", function () {
        var target = button.getAttribute("data-stock-target");
        stockPanels.forEach(function (panel) { panel.hidden = panel.id !== target; });
        stockButtons.forEach(function (candidate) {
          var active = candidate.getAttribute("data-stock-target") === target;
          candidate.setAttribute("aria-pressed", active ? "true" : "false");
          candidate.classList.toggle("is-active", active);
        });
      });
    });
  });
})();
"""


def _render_market(day):
    market = day["market"]
    taiex = market["taiex"]
    sox = market["sox"]
    state = market["state"]
    if sox["fresh"]:
        sox_availability = (
            f'收盤 {esc(sox["close_day"])}；可用時點：台北 '
            f'{esc(sox["available_at_label_taipei"])}（來源時區 '
            f'{esc(sox["available_at_label_source"])}）'
        )
    else:
        sox_availability = "無近期可用的費半收盤資料"
    return f"""
    <section class="panel market-card" aria-label="市場風險卡">
      <div class="market-head">
        <div>
          <p class="section-kicker">市場風險卡</p>
          <h2>{esc(day["date"])} {_badge(state)}</h2>
          <p class="muted">決策時點：{esc(market["decision_at_label"])}・下次覆核：{esc(market["next_review"])}</p>
        </div>
        <div class="target-card tone-{esc(market["target_tone"])}">
          <span class="target-label">股票目標部位上限</span>
          <strong class="target-value">{esc(market["target_label"])}</strong>
          <span class="target-note">{esc(market["target_note"])}</span>
        </div>
      </div>
      <div class="metric-grid">
        <div class="metric">
          <span class="metric-label">台股前收距近 60 日高點</span>
          <strong>{_pct(taiex["drawdown_60d"])}</strong>
          <small>前收 {_price(taiex["previous_close"])}・在 60 日均線下：{_answer(taiex["below_ma60"])}</small>
        </div>
        <div class="metric">
          <span class="metric-label">費半最近可用收盤</span>
          <strong>{esc(sox["close_day"] or "無近期資料")}</strong>
          <small>近五日 {_pct(sox["five_day_return"])}</small>
        </div>
        <div class="metric">
          <span class="metric-label">較前一台股決策新增的美股報酬</span>
          <strong>{_sox_new(sox["new_return"])}</strong>
          <small>費半對原始訊號：{esc(market["sox_contribution"])}</small>
        </div>
        <div class="metric">
          <span class="metric-label">對照規則</span>
          <strong class="metric-text">只看台股：{esc(market["local_state"])}</strong>
          <small>費半深跌規則：{esc(market["google_state"])}</small>
        </div>
      </div>
      <div class="cutoff-grid">
        <div class="cutoff">
          <span>台股資料截止</span>
          <strong>{esc(taiex["cutoff_label"])}</strong>
          <small>決策使用決策日前最後一個台股收盤</small>
        </div>
        <div class="cutoff">
          <span>費半資料截止</span>
          <strong>{esc(sox["cutoff_label"])}</strong>
          <small>{sox_availability}</small>
        </div>
        <div class="cutoff">
          <span>市場快照</span>
          <strong><code>{esc(market["snapshot_short"])}</code></strong>
          <small>{esc(market["snapshot_coverage"])}</small>
        </div>
      </div>
      <p class="fineprint">{esc(market["model_note"])} 即使股票目標部位為 0%，仍保留觀察名單與個股風險。</p>
    </section>
    """


def _render_axis_detail(axis):
    items = axis["items"]
    if not items:
        return (
            f'<div class="axis-block"><h4>{esc(axis["axis"])}</h4>'
            '<p class="muted">沒有在決策前可用的覆核紀錄。</p></div>'
        )
    blocks = []
    for item in items:
        meta = (
            f'公告 {esc(item["published_on"])}・距決策 {item["age_days"]} 天'
            f'（期限 {item["expires_after_days"]} 天）'
        )
        if item["stale"]:
            meta += f'・原評等：{esc(item["reviewed_rating"])}'
        blocks.append(f"""
          <article class="evidence-item">
            <div class="evidence-head">
              <strong>{esc(item["factor"])}</strong>
              {_badge(item["rating"])}
            </div>
            <p>{esc(item["note"])}</p>
            <div class="evidence-meta">
              {meta}・<a href="{esc(item["source"])}" target="_blank" rel="noopener noreferrer">查看來源文件</a>
            </div>
          </article>
        """)
    return (
        f'<div class="axis-block"><h4>{esc(axis["axis"])}</h4>'
        + "".join(blocks) + "</div>"
    )


def _render_stock_detail(stock):
    price = stock["price"]
    axes = stock["evidence"]["axes"]
    recovery = stock["recovery"]
    parts = [f"""
      <div class="stock-detail-head">
        <h3>{esc(stock["code"])}</h3>
        <span class="muted">個股觀察明細</span>
        {_badge("股價／流動性壓力：" + price["rating"])}
      </div>
      <div class="metric-grid metric-grid-3">
        <div class="metric">
          <span class="metric-label">情境變動</span>
          <strong>{_pct(price["shock_return"])}</strong>
          <small>台股 {_pct(price["market_impact"])}・費半 {_pct(price["sox_impact"])}</small>
        </div>
        <div class="metric">
          <span class="metric-label">有效配對</span>
          <strong>{price["pairs"]} 筆</strong>
          <small>近 60 個台股交易日內</small>
        </div>
        <div class="metric">
          <span class="metric-label">近 5 日成交額中位數</span>
          <strong>{_money(price["turnover_5d"])}</strong>
          <small>為再前 20 日的 {_ratio(price["liquidity_ratio"])}</small>
        </div>
        <div class="metric">
          <span class="metric-label">近 20 日相對台股表現</span>
          <strong>{_pct(price["relative_return_20d"])}</strong>
          <small>盤前已知的最近 20 個台股交易日</small>
        </div>
      </div>
      <p class="cutoff-line">個股行情截止：{esc(price["cutoff_label"])}・證據截止：決策前已公告（日期人工覆核）</p>
      <p class="fineprint">{esc(price["method_note"])}</p>
    """]
    parts.append('<div class="axis-grid">')
    for axis in axes:
        parts.append(_render_axis_detail(axis))
    parts.append("</div>")
    if recovery is not None:
        parts.append(f"""
        <div class="recovery-mini">
          <h4>價格修復觀察</h4>
          <div class="metric-grid metric-grid-3">
            <div class="metric"><span class="metric-label">至前收累計</span><strong>{_pct(recovery["stress_return"])}</strong></div>
            <div class="metric"><span class="metric-label">最低點相對起點</span><strong>{_pct(recovery["worst_from_start"])}</strong></div>
            <div class="metric"><span class="metric-label">從低點反彈</span><strong>{_pct(recovery["rebound"])}</strong></div>
            <div class="metric"><span class="metric-label">同期相對台股</span><strong>{_pct(recovery["relative_return"])}</strong></div>
          </div>
        </div>
        """)
    return "".join(parts)


def _render_recovery(recovery):
    if not recovery["active"]:
        return ""
    rows = []
    for row in recovery["rows"]:
        rows.append(
            "<tr>"
            f'<td><strong>{esc(row["code"])}</strong></td>'
            f'<td class="num">{_pct(row["stress_return"])}</td>'
            f'<td class="num">{_pct(row["worst_from_start"]) if row["worst_from_start"] is not None else "—"}</td>'
            f'<td class="num">{_pct(row["rebound"]) if row["rebound"] is not None else "—"}</td>'
            f'<td class="num">{_pct(row["relative_return"]) if row["relative_return"] is not None else "—"}</td>'
            "</tr>"
        )
    body = "".join(rows) if rows else (
        '<tr><td colspan="5" class="muted">未提供個股快照，無個股修復觀察。</td></tr>'
    )
    return f"""
    <section class="recovery-card" aria-label="修復觀察">
      <h3>修復觀察｜最近一次最高風險起日 {esc(recovery["stress_entry"])}</h3>
      <p>{esc(recovery["note"])}</p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>代號</th><th class="num">至前收累計</th><th class="num">最低點相對起點</th><th class="num">從低點反彈</th><th class="num">同期相對台股</th></tr>
          </thead>
          <tbody>{body}</tbody>
        </table>
      </div>
    </section>
    """


def _render_stocks(day):
    stocks = day["stocks"]
    recovery = day["recovery"]
    if not stocks:
        note = (
            '<p class="muted">未提供個股快照；本頁僅顯示市場風險卡。</p>'
            if not recovery["active"] else ""
        )
        return f'<section class="panel" aria-label="個股觀察名單">{_render_recovery(recovery)}{note}</section>'

    overview_rows = []
    for index, stock in enumerate(stocks):
        axes = {axis["axis"]: axis for axis in stock["evidence"]["axes"]}
        panel_id = f'stock-{day["date"]}-{stock["code"]}'
        active = index == 0
        cells = []
        for axis_name in AXES:
            axis = axes[axis_name]
            if axis["missing"]:
                cells.append('<td><span class="badge badge-unknown">未知</span></td>')
            else:
                items = "".join(
                    '<div class="mini-factor">'
                    f'<span>{esc(item["factor"])}</span>'
                    + _badge(
                        item["rating_short"],
                        title="證據逾期，決策時列未知" if item["stale"] else None,
                    )
                    + "</div>"
                    for item in axis["items"]
                )
                cells.append(f"<td>{items}</td>")
        overview_rows.append(
            "<tr>"
            f'<td><button type="button" class="stock-link{" is-active" if active else ""}" data-stock-target="{panel_id}" aria-controls="{panel_id}" aria-pressed="{"true" if active else "false"}">{esc(stock["code"])}</button></td>'
            f'<td>{_badge(stock["price"]["rating"])}</td>'
            + "".join(cells) + "</tr>"
        )

    tabs = []
    details = []
    for index, stock in enumerate(stocks):
        panel_id = f'stock-{day["date"]}-{stock["code"]}'
        active = index == 0
        tabs.append(
            f'<button type="button" class="switch-button stock-tab" data-stock-target="{panel_id}" '
            f'aria-controls="{panel_id}" aria-pressed="{"true" if active else "false"}">'
            f'{esc(stock["code"])}</button>'
        )
        details.append(
            f'<div class="stock-panel" id="{panel_id}"{" hidden" if not active else ""}>'
            + _render_stock_detail(stock) + "</div>"
        )

    return f"""
    <section class="panel" aria-label="個股風險因子卡">
      <div class="section-head">
        <div>
          <p class="section-kicker">個股風險因子卡</p>
          <h2>觀察名單</h2>
        </div>
        <p class="section-note">點選代號或下方觀察股按鈕可切換明細。個股評估供觀察，市場持股上限仍適用；跌後買價與復倉排序須另行重估。</p>
      </div>
      <p class="fineprint">股價情境：台股 −3%、費半 −5%，用盤前已知的近 60 個台股交易日估計兩項敏感度；分項是控制另一指數後的歷史關聯。營運衝擊與財務承受力使用附來源的人工覆核；財務承受力「高」代表緩衝較強。</p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>代號</th><th>股價／流動性壓力</th><th>營運衝擊</th><th>財務承受力</th></tr>
          </thead>
          <tbody>{"".join(overview_rows)}</tbody>
        </table>
      </div>
      {_render_recovery(recovery)}
      <div class="switch-row stock-tabs" aria-label="選擇觀察股">
        <span class="switch-label">觀察股明細</span>
        {"".join(tabs)}
      </div>
      {"".join(details)}
    </section>
    """


def _render_source_table(sources):
    if not sources:
        return '<p class="muted">無來源紀錄。</p>'
    rows = []
    for source in sources:
        url = source.get("url")
        link = (
            f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(url)}</a>'
            if url else "—"
        )
        rows.append(
            "<tr>"
            f'<td><code>{esc(source.get("name"))}</code></td>'
            f'<td class="url">{link}</td>'
            f'<td>{esc(source.get("fetched_at") or "—")}</td>'
            f'<td><code class="hash" title="{esc(source.get("sha256"))}">{esc(_short_hash(source.get("sha256")))}</code></td>'
            "</tr>"
        )
    return f"""
      <div class="table-wrap">
        <table class="source-table">
          <thead><tr><th>來源</th><th>網址</th><th>擷取時間</th><th>SHA-256</th></tr></thead>
          <tbody>{"".join(rows)}</tbody>
        </table>
      </div>
    """


def _render_provenance(payload):
    p = payload["provenance"]
    evidence = p["evidence"]
    evidence_text = (
        f'{esc(evidence["path"] or "—")}（{evidence["records"]} 筆，SHA-256 '
        f'<code class="hash">{esc(evidence["sha256"])}</code>）'
        if evidence else "未提供覆核證據檔"
    )
    coverage = p["company_coverage"]
    company_codes = coverage.get("codes") or {}
    coverage_rows = "".join(
        "<tr>"
        f"<td><strong>{esc(code)}</strong></td>"
        f'<td>{esc(info.get("first"))}</td>'
        f'<td>{esc(info.get("last"))}</td>'
        f'<td class="num">{esc(info.get("trades"))}</td>'
        f'<td class="num">{esc(info.get("returns"))}</td>'
        "</tr>"
        for code, info in sorted(company_codes.items())
    )
    coverage_table = (
        f"""
        <details>
          <summary>個股快照覆蓋（{len(company_codes)} 檔）</summary>
          <div class="table-wrap">
            <table class="source-table">
              <thead><tr><th>代號</th><th>首日</th><th>末日</th><th class="num">成交日</th><th class="num">可估報酬日</th></tr></thead>
              <tbody>{coverage_rows}</tbody>
            </table>
          </div>
        </details>
        """ if company_codes else ""
    )
    audit = p.get("twse_audit") or []
    audit_months = sorted({item.get("month") for item in audit if item.get("month")})
    audit_text = (
        f"證交所抽樣核對月份：{'、'.join(audit_months)}（共 {len(audit)} 個表×月核對）"
        if audit else "無證交所抽樣核對紀錄"
    )
    limitations = "".join(f"<li>{esc(item)}</li>" for item in p["limitations"])
    is_daily = bool(payload.get("daily"))
    section_note = (
        "本次執行時間與資料檢查列於上方；快照擷取時間與來源雜湊保留下方。"
        if is_daily
        else "同一快照與參數重跑應得到相同頁面內容；快照擷取時間與來源雜湊保留下方。"
    )
    nature_title = "每日盤前快照" if is_daily else "固定快照重播"
    nature_note = (
        "決策日盤前擷取；無即時報價、無交易下單。"
        if is_daily else "無即時報價、無每日更新、無交易下單。"
    )
    limitations_title = "每日運行界線與已知限制" if is_daily else "展示版界線與已知限制"
    program_label = "程式雜湊" if is_daily else "展示版程式雜湊"
    return f"""
    <section class="panel" id="provenance" aria-label="資料與版本">
      <div class="section-head">
        <div>
          <p class="section-kicker">資料與版本</p>
          <h2>來源、快照與資料截止</h2>
        </div>
        <p class="section-note">{esc(section_note)}</p>
      </div>
      <div class="provenance-grid">
        <div>
          <span>市場快照</span>
          <code title="{esc(p["market_snapshot_sha256"])}">{esc(p["market_snapshot_sha256"][:16])}…</code>
          <small>覆蓋 {esc(p["market_coverage"].get("start"))} 至 {esc(p["market_coverage"].get("end"))}；{esc(audit_text)}</small>
        </div>
        <div>
          <span>個股快照</span>
          <code title="{esc(p["company_snapshot_sha256"])}">{esc((p["company_snapshot_sha256"] or "未提供")[:16])}{"…" if p["company_snapshot_sha256"] and len(p["company_snapshot_sha256"]) > 16 else ""}</code>
          <small>覆蓋 {esc(coverage.get("start") or "—")} 至 {esc(coverage.get("end") or "—")}</small>
        </div>
        <div>
          <span>覆核證據</span>
          <small>{evidence_text}</small>
        </div>
        <div>
          <span>{program_label}</span>
          <code class="hash" title="{esc(p["code_sha256"])}">{esc(p["code_sha256"][:16])}…</code>
          <small>市場快照建立時程式：<code title="{esc(p["market_code_sha256"])}">{esc(_short_hash(p["market_code_sha256"]))}</code></small>
        </div>
        <div>
          <span>個股快照建立時程式</span>
          <code class="hash" title="{esc(p["company_code_sha256"])}">{esc(_short_hash(p["company_code_sha256"]))}</code>
          <small>證據按公告日與可得性規則回放，日期精度見個股明細。</small>
        </div>
        <div>
          <span>本頁性質</span>
          <strong>{esc(nature_title)}</strong>
          <small>{esc(nature_note)}</small>
        </div>
      </div>
      {coverage_table}
      <details>
        <summary>市場快照來源（{len(p["market_sources"])} 筆）</summary>
        {_render_source_table(p["market_sources"])}
      </details>
      <details>
        <summary>個股快照來源（{len(p["company_sources"])} 筆）</summary>
        {_render_source_table(p["company_sources"])}
      </details>
      <details>
        <summary>{esc(limitations_title)}</summary>
        <ul class="limitations-list">{limitations}</ul>
      </details>
      <p class="fineprint">同目錄另存 display.json（頁面資料）與 manifest.json（檔案雜湊）。</p>
    </section>
    """


def _render_daily(payload):
    daily = payload.get("daily")
    if not daily:
        return ""
    checks = daily["checks"]
    ledger = daily["ledger"]
    status_labels = {
        "recorded": "已寫入前瞻帳本",
        "already_recorded": "已存在，不重複寫入",
        "skipped": (
            "未寫入（僅預覽）" if checks.get("ok")
            else "未寫入（資料檢查未通過）"
        ),
    }
    ledger_tone = {
        "recorded": "normal", "already_recorded": "normal", "skipped": "warn",
    }.get(ledger.get("status"), "unknown")
    watch = "、".join(
        f"{esc(code)}（截止 {esc(info.get('last_session'))}）"
        for code, info in sorted(checks.get("watch_stocks", {}).items())
    ) or "—"
    warnings = "".join(f"<li>{esc(item)}</li>" for item in checks.get("warnings", []))
    warning_block = (
        f'<ul class="limitations-list">{warnings}</ul>'
        if warnings else "<small>全部必要檢查通過。</small>"
    )
    sox_text = "新鮮" if checks.get("sox_fresh") else "過期或無資料（不沿用舊值）"
    ledger_reason = ledger.get("reason") or ""
    ledger_note = ledger.get("note") or ""
    ledger_time = (
        f"寫入時間 {ledger['recorded_at']}"
        if ledger.get("status") == "recorded" and ledger.get("recorded_at") else ""
    )
    sox_available = checks.get("sox_available_at") or "—"
    return f"""
    <section class="panel" id="daily-run" aria-label="每日資料檢查與前瞻帳本">
      <div class="section-head">
        <div>
          <p class="section-kicker">每日資料檢查</p>
          <h2>截止、缺漏與前瞻帳本</h2>
        </div>
        <p class="section-note">決策日盤前擷取；失敗或過期不沿用舊值，未通過檢查或不在盤前寫入窗時不寫入帳本。</p>
      </div>
      <div class="provenance-grid">
        <div>
          <span>決策日</span>
          <strong>{esc(daily["decision_day"])}</strong>
          <small>決策時點 {esc(daily.get("decision_at") or "—")}</small>
        </div>
        <div>
          <span>本次執行時間</span>
          <code>{esc(daily["run_at"])}</code>
          <small>資料截止 {esc(daily["data_cutoff"])}</small>
        </div>
        <div>
          <span>台股／0050 截止</span>
          <strong>{esc(checks.get("market_last_session") or "—")}</strong>
          <small>預期前一交易日 {esc(checks.get("expected_last_session") or "—")}；報酬指數 {esc(checks.get("taiex_total_return_last") or "—")}；0050 {esc(checks.get("etf_last_session") or "—")}</small>
        </div>
        <div>
          <span>費半截止</span>
          <strong>{esc(checks.get("sox_latest_day") or "無資料")}</strong>
          <small>可用時間 {esc(sox_available)}；{esc(sox_text)}</small>
        </div>
        <div>
          <span>觀察股截止</span>
          <small>{watch}</small>
        </div>
        <div>
          <span>資料檢查結果</span>
          {_badge("通過" if checks.get("ok") else "有警告", "normal" if checks.get("ok") else "warn")}
          {warning_block}
        </div>
        <div>
          <span>前瞻帳本</span>
          {_badge(status_labels.get(ledger.get("status"), ledger.get("status")), ledger_tone)}
          <small>{esc(ledger_time)}</small>
          <small>{esc(ledger_reason)}</small>
          <small>{esc(ledger_note)}</small>
          <small><code>{esc(ledger.get("prediction_id") or "—")}</code></small>
        </div>
      </div>
    </section>
    """


def render_display(payload):
    dates = payload["dates"]
    daily = payload.get("daily")
    is_daily = bool(daily)
    date_buttons = []
    date_panels = []
    for index, day in enumerate(dates):
        active = index == 0
        panel_id = f'date-{day["date"]}'
        state = day["market"]["state"]
        date_buttons.append(
            f'<button type="button" class="switch-button" data-date-target="{panel_id}" '
            f'aria-controls="{panel_id}" aria-pressed="{"true" if active else "false"}">'
            f'{esc(day["date"])}・{esc(state)}</button>'
        )
        date_panels.append(
            f'<section class="date-panel" id="{panel_id}"{" hidden" if not active else ""}>'
            + _render_market(day) + _render_stocks(day) + "</section>"
        )
    p = payload["provenance"]
    company_short = (p["company_snapshot_sha256"] or "未提供")[:16]
    evidence_short = (
        p["evidence"]["sha256"][:16] if p["evidence"] else "未提供"
    )
    embedded = json.dumps(payload, ensure_ascii=False, indent=2).replace("<", "\\u003c")
    page_title = (
        "台股盤前研究｜每日運行" if is_daily
        else "台股盤前研究展示版｜固定快照重播"
    )
    heading = "盤前研究每日運行" if is_daily else "盤前研究展示版"
    lede = (
        "每日盤前擷取新資料、檢查截止與缺漏，重播固定市場風險卡與個股觀察卡。"
        "市場先決定持股上限，個股只用來觀察；不新增估值、混合排名或交易建議。"
        if is_daily else
        "用既有歷史快照重播市場風險卡與個股觀察卡。市場先決定持股上限，"
        "個股只用來觀察；不新增估值、混合排名或交易建議。"
    )
    date_chip = (
        f'<span class="chip">決策日 {esc(dates[0]["date"])}</span>'
        if is_daily else f'<span class="chip">重播日期 {len(dates)} 天</span>'
    )
    mode_chip = "每日運行・非交易建議" if is_daily else "展示版・非交易建議"
    notice_aria = "每日運行界線" if is_daily else "展示版界線"
    notice_tail = (
        "本次執行時間、資料檢查與前瞻帳本狀態列於下方；失敗或過期不沿用舊值。"
        if is_daily else
        "目前僅重播既有歷史快照；每日自動運行、前瞻帳本寫入與策略驗收分開處理。"
    )
    daily_panel = _render_daily(payload)
    daily_block = f"\n    {daily_panel.strip()}" if daily_panel else ""
    footer = (
        "台股盤前研究每日運行・非交易建議・2024–2025 保留期未開啟"
        if is_daily else
        "台股盤前研究展示版・固定快照重播・2024–2025 保留期未開啟"
    )
    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{page_title}</title>
  <style>{STYLE}</style>
</head>
<body>
  <header class="topbar">
    <div class="wrap">
      <p class="eyebrow">台股趨勢預判與選股研究</p>
      <h1>{heading}</h1>
      <p class="lede">{lede}</p>
      <div class="meta-chips">
        <span class="chip">市場快照 <code>{esc(p["market_snapshot_sha256"][:16])}</code></span>
        <span class="chip">個股快照 <code>{esc(company_short)}</code></span>
        <span class="chip">覆核證據 <code>{esc(evidence_short)}</code></span>
        {date_chip}
        <span class="chip">{mode_chip}</span>
      </div>
    </div>
  </header>
  <main class="wrap">
    <section class="notice notice-scope" aria-label="{notice_aria}">
      <h2>先看界線</h2>
      <p>{esc(payload["scope"])}。{notice_tail}</p>
    </section>{daily_block}
    <nav class="switch-row" aria-label="選擇決策日期">
      <span class="switch-label">決策日期</span>
      {"".join(date_buttons)}
    </nav>
    <div id="date-panels">
      {"".join(date_panels)}
    </div>
    {_render_provenance(payload)}
  </main>
  <footer>{footer}</footer>
  <script type="application/json" id="display-data">{embedded}</script>
  <noscript><p class="wrap fineprint">此頁的日期與觀察股切換需要 JavaScript；未啟用時仍可閱讀預設的第一個日期與第一檔觀察股。</p></noscript>
  <script>{SCRIPT}</script>
</body>
</html>
"""
