"""Offline W4 delivery gate: two real routes into the same rule consumer."""
import pytest

from app.database import create_database_backup, restore_database_backup
from scripts.f10_turn_evidence import classify_saved, has_player_rule_receipt
from test_local_npc_behavior import offline
from test_structured_actions import (
    RULE, natural_confirmation, saved_fixture, saved_options, saved_turn, world_fixture,
)


@pytest.mark.parametrize("genre,attribute,label,action", [
    ("现代企业", "stock", "库存", "领用库存"),
    ("古代朝堂", "grain", "口粮", "领取口粮"),
    ("修仙宗门", "spirit", "灵气", "消耗灵气"),
    ("校园社团", "supply", "器材", "领用器材"),
    ("科幻殖民地", "charge", "电量", "启动终端"),
])
def test_same_rule_by_button_or_natural_confirmation_and_durable_resume(
    offline, genre, attribute, label, action,
):
    world = world_fixture(attribute, label, action)
    world.world_bible.genre = genre
    paths = {}
    for route in ("button", "natural"):
        sid, snapshot = saved_fixture(world)
        endpoint = f"/api/sessions/{sid}"
        before = offline.get(endpoint).json()
        option = next(row for row in saved_options(offline, sid)["options"]
                      if row["selection"]["action_id"] == RULE)
        selection = (
            natural_confirmation(offline, world, snapshot, option, sid=sid, request_id="preview")
            if route == "natural" else option["selection"]
        )
        assert offline.get(endpoint).json() == before
        response = saved_turn(offline, sid, selection, request_id="execute")
        assert response.status_code == 200, response.text
        first = offline.get(endpoint).json()
        outcome = classify_saved(before, first, response.status_code, response.json())
        assert outcome.kind == "committed", outcome
        assert has_player_rule_receipt(first, RULE)
        assert first["world_state"]["entity_attributes"]["character:hero"][attribute] == 0
        assert first["world_state"]["minute_of_day"] - snapshot["minute_of_day"] == 10
        paths[route] = (sid, endpoint, selection, first)

    a, b = (paths[route][-1] for route in ("button", "natural"))
    for key in ("world", "world_state", "current_turn", "history", "turn_count"):
        assert a[key] == b[key], key

    restore_database_backup(create_database_backup())
    for sid, endpoint, selection, first in paths.values():
        assert offline.get(endpoint).json() == first
        replay = saved_turn(offline, sid, selection, request_id="execute")
        assert replay.status_code == 409
        assert replay.json()["detail"]["code"] == "request_already_committed"
        assert offline.get(endpoint).json() == first
        next_option = next(row for row in saved_options(offline, sid)["options"]
                           if row["selection"]["action_id"] == "inspect")
        response = saved_turn(offline, sid, next_option["selection"], request_id="resume")
        assert response.status_code == 200, response.text
        after = offline.get(endpoint).json()
        assert classify_saved(first, after, response.status_code, response.json()).kind == "committed"
        assert has_player_rule_receipt(after, "inspect")
        assert after["world_state"]["entity_attributes"]["character:hero"][attribute] == 0
