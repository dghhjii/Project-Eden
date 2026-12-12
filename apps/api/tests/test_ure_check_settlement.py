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
                                    "inverted", "legacy_effect", "duplicate", "minutes", "bool_version", "float_version"])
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
    elif fault == "bool_version":
        spec["version"] = True
    elif fault == "float_version":
        spec["version"] = 1.0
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


@pytest.mark.parametrize("fault", ["receipt", "time", "attributes", "outcome"])
def test_f3_rejects_changed_full_receipt(offline, monkeypatch, fault):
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
            if fault == "receipt":
                return candidate.model_copy(update={"graded_receipt": replace(receipt, version=999)})
            if fault == "time":
                return candidate.model_copy(update={"consumed_minutes": candidate.consumed_minutes + 1})
            if fault == "outcome":
                return candidate.model_copy(update={"outcome": "success"})
            changed = candidate.candidate_state.model_copy(deep=True)
            changed.entity_attributes["character:lyra"]["progress"] += 1
            return candidate.model_copy(update={"candidate_state": changed})
        return candidate
    monkeypatch.setattr(RulePackageActionHandler, "handle", forged)
    response = saved_turn(offline, sid, option, "forged")
    assert response.status_code == 200, response.text
    state = response.json()["world_state"]
    assert state["entity_attributes"] == snapshot["entity_attributes"]
    assert state["minute_of_day"] == snapshot["minute_of_day"]
    assert not any("【URE Check-graded-v1；" in e["summary"] for e in state["events"])
    assert not fake.calls


def test_actual_multichannel_distinct_scale_limits_grade(offline, monkeypatch):
    world = graded_world(20, 50)
    raw = world.world_bible.mechanics
    # Channel 1 succeeds; distinct typed capacity (20 volume) reaches only
    # partial (12 volume) below the required success threshold (24 volume).
    second = deepcopy(raw["actions"]["practice"])
    del second["graded_check"]
    second["label"] = "检查容量"
    second["objective_check"].pop("layered_attributes")
    second["objective_check"].update(capability_attribute="capacity", unit="volume",
                    difficulty=12, efficiency_bp=10000, compatibility_bp=10000)
    second["minutes"] = 1
    raw["actions"]["capacity-check"] = second
    raw["actions"]["practice"]["graded_check"]["channels"].append(
        {"source_rule_id": "capacity-check", "partial_difficulty_ticks": 6})
    sid, snapshot = contest_saved_fixture(world)
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 0})
    option = choose(saved_options(offline, sid), "practice")
    result = saved_turn(offline, sid, option, "graded-multichannel")
    assert result.status_code == 200, result.text
    state = result.json()["world_state"]
    assert "minutes=10；" in event_grade(state, "partial")["summary"]
    assert state["entity_attributes"]["character:lyra"]["capacity"] == snapshot["entity_attributes"]["character:lyra"]["capacity"]
    assert state["entity_attributes"]["character:lyra"]["energy"] == snapshot["entity_attributes"]["character:lyra"]["energy"] - 2
    assert not fake.calls


def test_actual_stochastic_original_replay_and_restore(offline, monkeypatch):
    from app.services import ure_check_settlement
    world = graded_world(mode="stochastic")
    sid, snapshot = contest_saved_fixture(world)
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 0})
    before = create_database_backup()
    observed = []
    actual = ure_check_settlement.resolve_preflighted_graded_runtime
    def record(*args, **kwargs):
        receipt = actual(*args, **kwargs)
        observed.append(receipt)
        return receipt
    monkeypatch.setattr(ure_check_settlement, "resolve_preflighted_graded_runtime", record)
    option = choose(saved_options(offline, sid), "practice")
    temporary = choose(ephemeral_options(offline, world, snapshot), "practice")
    assert not observed
    a = saved_turn(offline, sid, option, "graded-replay")
    assert a.status_code == 200, a.text
    # F2/F3 plus the private append/codec may independently replay the same
    # immutable input. All saved replays must agree, not merely the first two.
    assert len(observed) >= 2 and all(x == observed[0] for x in observed)
    first_receipt = observed[0]
    assert first_receipt.receipt.sample is not None and first_receipt.receipt.sample.draw is not None
    grade = first_receipt.receipt.grade
    first = event_grade(a.json()["world_state"], grade)
    amount = {"executed_failure": 1, "partial": 2, "success": 3}[grade]
    actor = a.json()["world_state"]["entity_attributes"]["character:lyra"]
    assert actor["energy"] == snapshot["entity_attributes"]["character:lyra"]["energy"] - amount
    assert actor["progress"] == snapshot["entity_attributes"]["character:lyra"]["progress"] + amount
    assert "minutes=" + str(amount * 5) + "；" in first["summary"]
    after = create_database_backup()
    count = len(observed)
    b = ephemeral_turn(offline, world, snapshot, temporary)
    assert b.status_code == 200, b.text
    assert len(observed) == count + 2 and observed[count] == observed[count + 1]
    assert observed[count].identity.scope_kind == "ephemeral"
    assert observed[count].identity != first_receipt.identity
    event_grade(b.json()["world_state"], observed[count].receipt.grade)
    assert restore_database_backup(before) == 1
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    assert saved_turn(offline, sid, option, "graded-replay").status_code == 409
    fresh = choose(saved_options(offline, sid), "practice")
    assert fresh["option_id"] != option["option_id"]
    assert len(observed) == count + 2
    retry_start = len(observed)
    # A fresh option cannot bypass the durable fence of a discarded request.
    assert saved_turn(offline, sid, fresh, "graded-replay").status_code == 409
    retry = saved_turn(offline, sid, fresh, "graded-replay-fresh-request")
    assert retry.status_code == 200, retry.text
    assert len(observed) >= retry_start + 2
    assert all(x == first_receipt for x in observed[retry_start:])
    assert event_grade(retry.json()["world_state"], grade) == first
    assert restore_database_backup(after) == 1
    reloaded = get_session(sid)["world_state"].model_dump(mode="json")
    assert event_grade(reloaded, grade) == first
    assert not fake.calls


@pytest.mark.parametrize("fault", ["gate", "unaffordable"])
def test_actual_free_text_blocked_neither_draws_nor_settles(offline, monkeypatch, fault):
    world = graded_world(mode="stochastic")
    _, snapshot = contest_saved_fixture(world)
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 60})
    # Keep the fake provider but exercise the actual exact local classifier.
    from app import main as main_module
    from app.services.decision_router import route_player_action
    monkeypatch.setattr(main_module, "route_player_action", route_player_action)
    if fault == "gate":
        snapshot["entity_attributes"]["character:lyra"]["permitted"] = False
    else:
        snapshot["entity_attributes"]["character:lyra"]["energy"] = 2
    def forbidden(*args, **kwargs):
        pytest.fail("blocked graded action must not draw")
    monkeypatch.setattr(ure_check_grades, "sample_replay", forbidden)
    response = offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
        "world_state": snapshot, "player_action": world.world_bible.mechanics["actions"]["practice"]["label"]})
    assert response.status_code == 200, response.text
    state = response.json()["world_state"]
    assert state["entity_attributes"] == snapshot["entity_attributes"]
    assert state["minute_of_day"] == snapshot["minute_of_day"]
    assert not any("【URE Check-graded-v1；" in e["summary"] for e in state["events"])
    data=response.json()
    assert data["execution_status"]=="read_only" and data["disposition"]=="reject"
    assert data["reason_code"]=="binding_preflight_failed"
    assert not data["provider_attempted"]
    assert state["turn_index"]==snapshot["turn_index"]
    assert state["events"]==snapshot["events"]
    assert not fake.calls


def test_actual_exact_ephemeral_free_text_partial_is_local(offline, monkeypatch):
    world = graded_world()
    _, snapshot = contest_saved_fixture(world)
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 60})
    # Keep the fake provider but exercise the actual exact local classifier.
    from app import main as main_module
    from app.services.decision_router import route_player_action
    monkeypatch.setattr(main_module, "route_player_action", route_player_action)
    response = offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
        "world_state": snapshot, "player_action": world.world_bible.mechanics["actions"]["practice"]["label"]})
    assert response.status_code == 200, response.text
    assert response.json()["model"] == "local-rule-engine"
    state = response.json()["world_state"]
    event_grade(state, "partial")
    assert state["minute_of_day"] == snapshot["minute_of_day"] + 10
    assert state["entity_attributes"]["character:lyra"]["energy"] == snapshot["entity_attributes"]["character:lyra"]["energy"] - 2
    assert not fake.calls
