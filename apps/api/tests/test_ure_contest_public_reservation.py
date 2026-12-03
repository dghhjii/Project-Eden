"""First U05 public schema/authority fence; no candidate treated as reviewed."""
from copy import deepcopy

import pytest

from app.services.rule_engine import (
    RulePackage, DirectedContestActionRule, MechanicsState, RuleActionRequest,
    execute_action, protected_layered_keys, ContestReviewRequired,
)
from app.repositories.sessions import create_session
from test_mixed_attributes import layered_world
from test_local_npc_behavior import offline
from test_ure_math import v2_mechanics
from app.schemas import StoryTurn


def reserved_world():
    world = layered_world()
    raw = world.world_bible.mechanics
    raw["attributes"]["duel_credit"] = {"label": "竞赛额度", "kind": "integer",
        "minimum": 0, "maximum": 100, "default": 50, "unit": "contest_credit"}
    raw["attributes"]["duel_carry"] = {"label": "竞赛余量", "kind": "integer",
        "minimum": 0, "maximum": 10**12-1, "default": 0, "unit": "contest_carry"}
    raw["actions"]["duel"] = {"label": "比试", "requires_target": True, "minutes": 5,
        "directed_contest": {"version": 1, "counter_keys": ["duel_credit", "duel_carry"]}}
    return world


def test_explicit_reservation_preserves_legacy_and_blocks_old_executor():
    package = RulePackage.model_validate(reserved_world().world_bible.mechanics)
    assert isinstance(package.actions["duel"], DirectedContestActionRule)
    assert "directed_contest" not in package.actions["practice"].model_dump()
    assert RulePackage.model_validate(package.model_dump()) == package
    assert {"duel_credit", "duel_carry"} <= protected_layered_keys(package)
    current = v2_mechanics()
    result = execute_action(package, current, RuleActionRequest(rule_id="duel",
        actor_id="character:lyra", target_id="character:other"), seed=0)
    assert result.status == "blocked" and result.minutes == 0 and result.state == current


@pytest.mark.parametrize("fault", ["bool_version", "duplicate", "ordinary_write", "checked_write",
    "graded_write", "missing_counter", "dual_authority", "other_contest", "alias_input"])
def test_public_counter_reservation_rejects_other_authorities(fault):
    from test_ure_check_settlement import graded_world
    raw = reserved_world().world_bible.mechanics
    spec = raw["actions"]["duel"]["directed_contest"]
    if fault == "bool_version":
        spec["version"] = True
    elif fault == "duplicate":
        spec["counter_keys"].append("duel_credit")
    elif fault == "ordinary_write":
        raw["actions"]["cheat"] = {"label": "偷取额度", "success_effects": [
            {"attribute": "duel_credit", "op": "add", "value": 1}]}
    elif fault == "checked_write":
        raw["actions"]["practice"]["success_effects"].append(
            {"attribute": "duel_credit", "op": "add", "value": 1})
    elif fault == "graded_write":
        raw["actions"]["practice"] = deepcopy(graded_world().world_bible.mechanics["actions"]["practice"])
        raw["actions"]["practice"]["graded_check"]["partial"]["effects"].append(
            {"attribute": "duel_credit", "op": "add", "value": 1})
    elif fault == "missing_counter":
        spec["counter_keys"].append("missing")
    elif fault == "dual_authority":
        raw["actions"]["duel"]["success_effects"] = [
            {"attribute": "duel_credit", "op": "add", "value": 1}]
    elif fault == "other_contest":
        raw["actions"]["duel2"] = deepcopy(raw["actions"]["duel"])
    else:
        spec["counter_keys"].append("aptitude")
    with pytest.raises(ValueError):
        RulePackage.model_validate(raw)


def test_direct_unreviewed_save_cannot_activate_reserved_contest(offline):
    world = reserved_world()
    turn = StoryTurn(chapter="开场", narration="开始", speaker_name="莉雅",
                     speaker_role="旅人", dialogue="你好")
    with pytest.raises(ContestReviewRequired):
        create_session(world, turn)
    response = offline.post("/api/sessions", json={
        "world": world.model_dump(mode="json"), "opening_turn": turn.model_dump(mode="json")})
    assert response.status_code == 409
