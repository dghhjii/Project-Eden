"""U04 public-rule and actual F2/F3/F8 regression. Synthetic worlds/temp DB only."""
from copy import deepcopy
from dataclasses import replace

import pytest

from app.repositories.sessions import get_session
from app.database import create_database_backup, restore_database_backup
from app.services import ure_check_grades
from app.services.action_executor import RulePackageActionHandler
from app.services.rule_engine import RulePackage, GradedActionRule, execute_action, probe_v2_check
from test_mixed_attributes import layered_world
from test_structured_actions import (
    contest_saved_fixture, saved_options, ephemeral_options, choose, saved_turn,
    ephemeral_turn, assert_session_unchanged,
)
from test_ure_math import v2_mechanics, v2_request
from test_local_npc_behavior import offline
from test_director_opportunities import configure_api


def graded_world(partial=40, success=200, mode="deterministic"):
    world = layered_world()
    rule = world.world_bible.mechanics["actions"]["practice"]
    rule["objective_check"]["difficulty"] = success
    rule.update(costs=[], success_effects=[], failure_effects=[], minutes=15)
    def branch(amount):
        return {"costs": [{"attribute": "energy", "op": "add", "value": -amount}],
                "effects": [{"attribute": "progress", "op": "add", "value": amount}],
                "minutes": amount * 5}
    rule["graded_check"] = {
        "version": 1, "mode": mode,
        "probability_policy": "correlated-bottleneck-candidate-v1",
        "channels": [{"source_rule_id": "practice", "partial_difficulty_ticks": partial}],
        "executed_failure": branch(1), "partial": branch(2), "success": branch(3),
    }
    return world


@pytest.mark.parametrize("fault", ["missing_policy", "target", "positive_cost", "unknown_effect",
                                    "inverted", "legacy_effect", "duplicate", "minutes"])
def test_graded_configuration_fails_closed(fault):
    world = graded_world()
    raw = world.world_bible.mechanics
    rule = raw["actions"]["practice"]
    spec = rule["graded_check"]
    if fault == "missing_policy":
        del spec["probability_policy"]
    elif fault == "target":
        spec["partial"]["effects"][0]["role"] = "target"
    elif fault == "positive_cost":
        spec["partial"]["costs"][0]["value"] = 1
    elif fault == "unknown_effect":
        spec["partial"]["effects"][0]["attribute"] = "missing"
    elif fault == "inverted":
        spec["channels"][0]["partial_difficulty_ticks"] = 201
    elif fault == "legacy_effect":
        rule["success_effects"] = [{"attribute": "progress", "op": "add", "value": 1}]
    elif fault == "duplicate":
        spec["channels"].append(deepcopy(spec["channels"][0]))
    else:
        rule["minutes"] = 10
    with pytest.raises(ValueError):
        RulePackage.model_validate(raw)


def test_old_executor_cannot_settle_graded_rule():
    raw = graded_world().world_bible.mechanics
    package = RulePackage.model_validate(raw)
    assert isinstance(package.actions["practice"], GradedActionRule)
    assert RulePackage.model_validate(package.model_dump()).model_dump() == package.model_dump()
    current = v2_mechanics()
    result = execute_action(package, current, v2_request(), seed=0)
    assert result.status == "blocked" and result.minutes == 0 and result.state == current
    assert not probe_v2_check(package, current, v2_request())


def event_grade(state, grade):
    matches = [e for e in state["events"]
               if e["id"] == f"turn-{state['turn_index']}-rule-practice"]
    assert len(matches) == 1
    assert f"【URE Check-graded-v1；grade={grade}；" in matches[0]["summary"]
    return matches[0]


@pytest.mark.parametrize("partial,success,grade,amount", [
    (200, 300, "executed_failure", 1), (40, 200, "partial", 2), (20, 50, "success", 3),
])
def test_real_deterministic_grades_both_api_modes(offline, monkeypatch, partial, success, grade, amount):
    world = graded_world(partial, success)
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 0})
    def forbidden(*args, **kwargs):
        pytest.fail("deterministic grade must not draw")
    monkeypatch.setattr(ure_check_grades, "sample_replay", forbidden)
    saved = choose(saved_options(offline, sid), "practice")
    temp = choose(ephemeral_options(offline, world, snapshot), "practice")
    assert_session_unchanged(sid, before)
    a = saved_turn(offline, sid, saved, "graded")
    b = ephemeral_turn(offline, world, snapshot, temp)
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    for response in (a, b):
        state = response.json()["world_state"]
        values = state["entity_attributes"]["character:lyra"]
        original = snapshot["entity_attributes"]["character:lyra"]
        assert values["energy"] == original["energy"] - amount
        assert values["progress"] == original["progress"] + amount
        assert state["minute_of_day"] == snapshot["minute_of_day"] + amount * 5
        event_grade(state, grade)
        assert state["schema_version"] == snapshot["schema_version"]
    assert saved_turn(offline, sid, saved, "graded").status_code == 409
    assert not fake.calls


def test_actual_stochastic_preview_and_invalid_reachable_branch_no_draw(offline, monkeypatch):
    world = graded_world(mode="stochastic")
    sid, snapshot = contest_saved_fixture(world)
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 0})
    def forbidden(*args, **kwargs):
        pytest.fail("preview or invalid branch must not draw")
    monkeypatch.setattr(ure_check_grades, "sample_replay", forbidden)
    assert choose(saved_options(offline, sid), "practice")
    damaged = deepcopy(snapshot)
    damaged["entity_attributes"]["character:lyra"]["energy"] = 2
    assert not any(o["selection"]["action_id"] == "practice"
                   for o in ephemeral_options(offline, world, damaged)["options"])
    assert not fake.calls


def test_f3_rejects_changed_full_receipt(offline, monkeypatch):
    world = graded_world()
    sid, snapshot = contest_saved_fixture(world)
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 0})
    option = choose(saved_options(offline, sid), "practice")
    original = RulePackageActionHandler.handle
    def forged(self, *args, **kwargs):
        candidate = original(self, *args, **kwargs)
        receipt = candidate.graded_receipt
        if receipt is not None:
            # Keep the same commitment; mutate an actual member of the full receipt.
            return candidate.model_copy(update={"graded_receipt": replace(receipt, version=999)})
        return candidate
    monkeypatch.setattr(RulePackageActionHandler, "handle", forged)
    response = saved_turn(offline, sid, option, "forged")
    assert response.status_code == 200, response.text
    state = response.json()["world_state"]
    assert state["entity_attributes"] == snapshot["entity_attributes"]
    assert state["minute_of_day"] == snapshot["minute_of_day"]
    assert not any("【URE Check-graded-v1；" in e["summary"] for e in state["events"])
    assert not fake.calls
