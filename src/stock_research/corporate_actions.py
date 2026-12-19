"""Named-case corporate action replay; not a trading or P&L engine."""

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .company_data import stock_code


TAIPEI = ZoneInfo("Asia/Taipei")


@dataclass(frozen=True)
class CorporateAction:
    stock_id: str
    event: str
    to_stock_id: str
    ratio_from: int
    ratio_to: int
    effective_date: date
    available_at: datetime
    source_url: str
    source_record_id: str

    @property
    def record(self):
        return {
            "stock_id": self.stock_id, "event": self.event, "to_stock_id": self.to_stock_id,
            "ratio_from": self.ratio_from, "ratio_to": self.ratio_to,
            "effective_date": str(self.effective_date),
            "available_at": self.available_at.isoformat(),
            "source_url": self.source_url, "source_record_id": self.source_record_id,
        }


def parse_actions(events):
    """Extract conversion actions from reviewed PIT events.

    ``to_stock_id``, ``ratio_from`` and ``ratio_to`` are authoritative; the event
    name is only a human label. Events without those fields are not actions.
    """
    actions = []
    for event in events:
        to_stock_id = (event.get("to_stock_id") or "").strip()
        if not to_stock_id:
            continue
        if not event.get("event", "").startswith("share_conversion"):
            raise ValueError("換股欄位只能出現在 share_conversion 事件")
        try:
            ratio_from, ratio_to = int(event["ratio_from"]), int(event["ratio_to"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("換股比例必須是正整數") from exc
        if ratio_from <= 0 or ratio_to <= 0:
            raise ValueError("換股比例必須是正整數")
        available = datetime.fromisoformat(event["available_at"])
        if available.tzinfo is None or available.utcoffset() is None:
            raise ValueError("公司行動可得時間必須包含時區")
        action = CorporateAction(
            stock_id=stock_code(event["stock_id"]), event=event["event"],
            to_stock_id=stock_code(to_stock_id), ratio_from=ratio_from, ratio_to=ratio_to,
            effective_date=date.fromisoformat(event["effective_date"]),
            available_at=available, source_url=event["source_url"],
            source_record_id=event["source_record_id"],
        )
        if action.stock_id == action.to_stock_id:
            raise ValueError("換股前後代號不可相同")
        actions.append(action)
    keys = [(a.stock_id, a.effective_date, a.source_record_id) for a in actions]
    if len(keys) != len(set(keys)):
        raise ValueError("公司行動來源版本重複")
    return sorted(actions, key=lambda a: (a.effective_date, a.available_at))


def parse_positions(items):
    result = {}
    for item in items:
        try:
            code, shares_text = item.split("=", 1)
            shares = int(shares_text)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"持股格式須為代號=股數：{item}") from exc
        code = stock_code(code)
        if shares < 0:
            raise ValueError("持股數不可為負")
        if code in result:
            raise ValueError(f"持股代號重複：{code}")
        result[code] = shares
    return result


def apply_actions(positions, actions, decision_at):
    """Apply known, effective conversions to a share-position mapping.

    No price, cash or sale is involved. Unknown or not-yet-effective actions are
    returned separately so the caller cannot mistake them for applied actions.
    """
    if decision_at.tzinfo is None or decision_at.utcoffset() is None:
        raise ValueError("決策時間必須包含時區")
    day = decision_at.astimezone(TAIPEI).date()
    result = dict(positions)
    applied, pending, not_held = [], [], []
    for action in actions:
        if action.available_at > decision_at:
            pending.append({**action.record, "reason": "公告尚未可得"})
            continue
        if action.effective_date > day:
            pending.append({**action.record, "reason": "尚未生效"})
            continue
        shares = result.get(action.stock_id, 0)
        if action.effective_date < day and shares:
            raise ValueError(
                f"{action.stock_id} 已於 {action.effective_date} 轉換，"
                f"{day} 的輸入持股不應仍然存在"
            )
        if shares == 0:
            not_held.append(action.record)
            continue
        if shares % action.ratio_from:
            raise ValueError(
                f"{action.stock_id} {shares} 股無法依 {action.ratio_from}:{action.ratio_to} 整數轉換"
            )
        new_shares = shares // action.ratio_from * action.ratio_to
        result[action.stock_id] = 0
        result[action.to_stock_id] = result.get(action.to_stock_id, 0) + new_shares
        applied.append({
            **action.record, "from_shares": shares, "to_shares": new_shares,
            "applied_on": str(day),
        })
    result = {code: shares for code, shares in result.items() if shares > 0}
    return result, {"applied": applied, "pending": pending, "not_held": not_held}
