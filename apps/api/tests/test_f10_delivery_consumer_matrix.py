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


@pytest.mark.parametrize("genre,root", [("现代企业", False), ("古代朝堂", True)])
def test_governance_motion_recognizes_exact_target_but_is_not_a_resolution(offline, monkeypatch, genre, root):
    from scripts.f10_turn_evidence import institution_effect
    from test_urs_integration import governance_world
    from test_wsi_dynamic_world import runner

    world, _ = governance_world(genre, root)
    sid, before, submit = runner(offline, monkeypatch, world, True)
    command = "组织治理 罢免 guild worker"
    submit(command, request_id="proposal")
    after = offline.get(f"/api/sessions/{sid}").json()
    assert institution_effect(before.model_dump(mode="json"), after, command) == "motion_opened_only"
    assert institution_effect(before.model_dump(mode="json"), after, "组织治理 罢免 guild mira") == "expected_receipt_missing"
    assert institution_effect(before.model_dump(mode="json"), after, "组织治理 核准不存在") == "unverified_command_family"


def test_player_last_signature_proves_settlement_and_conserved_cash(offline, monkeypatch):
    from fractions import Fraction
    from scripts.f10_turn_evidence import institution_effect
    from test_urs_integration import H, M, G, individual_world, pool, term
    from test_wsi_dynamic_world import runner
    from app.services import urs_rights as rights, urs_transactions

    world = individual_world()
    world.world_bible.entities = [pool("equity", G, [(M, 100)], ["ownership"],
        transfer_rule="consent", cash_attribute="money",
        terms={"sale":term("transfer", M, H, 60, 8, {"mira":90})})]
    sid, original, submit = runner(offline, monkeypatch, world, True)
    pending = submit("界面行动 0 等待 15", request_id="clock-for-independent-npc")
    journal = urs_transactions._read(world, pending)[2]["equity"]
    assert [(x.actor, x.settled) for x in journal] == [("mira", False)]
    command = "权益 同意 equity sale character:hero"
    result = submit(command, request_id="player-final-signature")
    receipt = offline.get(f"/api/sessions/{sid}").json()
    assert institution_effect(pending.model_dump(mode="json"), receipt, command) == "settlement_receipt"
    assert rights.direct_fraction(world, result, H, G, "ownership") == Fraction(3, 5)
    assert rights.direct_fraction(world, result, M, G, "ownership") == Fraction(2, 5)
    assert result.entity_attributes[H.storage_key]["money"] == original.entity_attributes[H.storage_key]["money"] - 8
    assert result.entity_attributes[M.storage_key]["money"] == original.entity_attributes[M.storage_key]["money"] + 8
