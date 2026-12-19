from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from stock_research.corporate_actions import apply_actions, parse_actions, parse_positions
from stock_research.pit_cases import parse_events


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TAIPEI_AT = lambda text: datetime.fromisoformat(text)


def reviewed_actions():
    return parse_actions(parse_events((EXAMPLES / "pit-events.csv").read_bytes()))


def test_6251_conversion_action_is_parsed_from_reviewed_event():
    actions = reviewed_actions()
    assert len(actions) == 1
    action = actions[0]
    assert (action.stock_id, action.to_stock_id, action.ratio_from, action.ratio_to) == (
        "6251", "3715", 1, 1,
    )
    assert str(action.effective_date) == "2022-08-25"
    assert action.available_at == TAIPEI_AT("2022-07-13T09:15:00+08:00")
    assert "moneydj" in action.source_url


@pytest.mark.parametrize("at,reason", [
    ("2022-07-13T08:30:00+08:00", "公告尚未可得"),
    ("2022-07-14T08:30:00+08:00", "尚未生效"),
    ("2022-08-12T08:30:00+08:00", "尚未生效"),
    ("2022-08-15T08:30:00+08:00", "尚未生效"),
])
def test_conversion_is_not_applied_before_effective_date(at, reason):
    output, details = apply_actions({"6251": 1000}, reviewed_actions(), TAIPEI_AT(at))
    assert output == {"6251": 1000}
    assert details["applied"] == []
    assert details["pending"][0]["reason"] == reason


def test_conversion_applies_on_effective_day_with_full_provenance():
    output, details = apply_actions(
        {"6251": 1000}, reviewed_actions(), TAIPEI_AT("2022-08-25T08:30:00+08:00"),
    )
    assert output == {"3715": 1000}
    assert len(details["applied"]) == 1
    assert details["applied"][0]["from_shares"] == 1000
    assert details["applied"][0]["to_shares"] == 1000
    assert details["applied"][0]["source_record_id"] == "6251-moneydj-20220713-conversion"
    assert details["applied"][0]["available_at"] == "2022-07-13T09:15:00+08:00"
    assert details["pending"] == [] and details["not_held"] == []


def test_future_announcement_cannot_convert_past_decision():
    action = reviewed_actions()[0]
    late = replace(action, available_at=TAIPEI_AT("2022-08-26T09:00:00+08:00"))
    output, details = apply_actions({"6251": 1000}, [late], TAIPEI_AT("2022-08-25T08:30:00+08:00"))
    assert output == {"6251": 1000}
    assert details["pending"][0]["reason"] == "公告尚未可得"


def test_late_replay_with_unconverted_position_is_rejected():
    with pytest.raises(ValueError, match="不應仍然存在"):
        apply_actions(
            {"6251": 1000}, reviewed_actions(), TAIPEI_AT("2022-08-26T08:30:00+08:00"),
        )


def test_share_ratio_must_be_integral_and_positions_validated():
    action = replace(reviewed_actions()[0], ratio_from=2, ratio_to=1)
    with pytest.raises(ValueError, match="整數轉換"):
        apply_actions({"6251": 3}, [action], TAIPEI_AT("2022-08-25T08:30:00+08:00"))
    with pytest.raises(ValueError, match="格式"):
        parse_positions(["6251"])
    with pytest.raises(ValueError, match="負"):
        parse_positions(["6251=-1"])


def test_malformed_conversion_event_is_rejected():
    event = {
        "stock_id": "6251", "event": "share_conversion", "to_stock_id": "3715",
        "ratio_from": "0", "ratio_to": "1",
        "available_at": "2022-07-13T09:15:00+08:00", "effective_date": "2022-08-25",
        "source_url": "https://example.test", "source_record_id": "bad",
    }
    with pytest.raises(ValueError, match="正整數"):
        parse_actions([event])
