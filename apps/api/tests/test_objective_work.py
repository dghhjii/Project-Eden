"""URE-02 bounded work: pure arithmetic and actual saved/ephemeral settlement."""
import json
from functools import partial

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main as main_module
from app.repositories.sessions import create_session, get_session
from app.schemas import StateDelta
from app.services import llm_client
from app.services.decision_router import route_player_action
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.objective_work import ObjectiveWorkSpec, compute_work
from app.services.rule_engine import ActionRequest, MechanicsState, RulePackage, execute_action
from app.services.social_transition import run_jev_social_simulation
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService
from app.services.story_director import direct_story_turn
from test_completion_port import envelope, story_payload
from test_source_claim_integrity import fixture
from test_state_engine import make_opening


def work_config(kind="progress", **overrides):
    result = {
        "kind": kind, "profile_version": "work-fixture-v1",
        "output_attribute": "progress", "output_unit": "tick",
        "inputs": [{"attribute": "energy", "unit": "energy", "amount": 1 if kind == "progress" else 2}],
        "parameter_source": "curated_default", "source_note": "Synthetic constants.", "public_trace": True,
    }
    if kind == "progress":
        result["base_rate"] = 1
    else:
        result.update(yield_per_batch=1, minutes_per_batch=2, requested_batches=3, capacity_batches=3)
    result.update(overrides)
    return result


def mechanics(kind="progress", **overrides):
    return {
        "version": 1,
        "attributes": {
            "energy": {"label": "资源", "kind": "integer", "default": 3 if kind == "progress" else 5,
                       "minimum": 0, "maximum": 100, "unit": "energy"},
            "progress": {"label": "产出", "kind": "integer", "default": 1 if kind == "progress" else 0,
                         "minimum": 0, "maximum": 5, "unit": "tick"},
        },
        "actions": {"practice": {"label": "练习", "minutes": 8 if kind == "progress" else 6,
                                  "objective_work": work_config(kind, **overrides)}},
    }


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "ure-work.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)


@pytest.mark.parametrize("energy,progress,minutes,expected_gain,expected_time", [
    (3, 1, 8, 3, 3), (100, 4, 8, 1, 1), (100, 1, 2, 2, 2),
    (0, 1, 8, 0, 0), (100, 5, 8, 0, 0),
])
def test_progress_limits(energy, progress, minutes, expected_gain, expected_time):
    spec = ObjectiveWorkSpec.model_validate(work_config())
    result = compute_work(spec, {"energy": energy, "progress": progress},
                          output_max=5, requested_minutes=minutes)
    assert result.minutes == expected_time
    assert dict(result.after) == {"progress": progress + expected_gain, "energy": energy - expected_time}
    assert result.executed is (expected_gain > 0)


def test_exact_fractional_progress_with_authored_ticks_and_zero_rate():
    spec = ObjectiveWorkSpec.model_validate(work_config(base_rate=80, efficiency_bp=7500, compatibility_bp=12500,
                                                        inputs=[]))
    result = compute_work(spec, {"progress": 24000}, output_max=40000, requested_minutes=180)
    assert spec.rate == 75
    assert dict(result.after)["progress"] == 37500  # 93.75 points at 400 ticks/point
    zero = ObjectiveWorkSpec.model_validate(work_config(base_rate=0))
    blocked = compute_work(zero, {"energy": 100, "progress": 0}, output_max=5, requested_minutes=8)
    assert not blocked.executed and blocked.before == blocked.after


@pytest.mark.parametrize("energy,progress,minutes,batches", [
    (5, 0, 6, 2), (100, 4, 6, 1), (100, 0, 3, 1), (100, 0, 6, 3),
    (1, 0, 6, 0), (100, 5, 6, 0),
])
def test_production_limits(energy, progress, minutes, batches):
    spec = ObjectiveWorkSpec.model_validate(work_config("production"))
    result = compute_work(spec, {"energy": energy, "progress": progress},
                          output_max=5, requested_minutes=minutes)
    assert result.batches == batches and result.minutes == batches * 2
    assert dict(result.after) == {"progress": progress + batches, "energy": energy - 2 * batches}


def test_production_multiple_resources_and_batch_capacity():
    spec = ObjectiveWorkSpec.model_validate(work_config("production", capacity_batches=2,
        inputs=[{"attribute": "energy", "unit": "energy", "amount": 2},
                {"attribute": "material", "unit": "kg", "amount": 3}]))
    result = compute_work(spec, {"energy": 10, "material": 7, "progress": 0},
                          output_max=100, requested_minutes=20)
    assert result.batches == 2 and dict(result.after) == {"progress": 2, "energy": 6, "material": 1}


@pytest.mark.parametrize("overrides", [
    {"base_rate": -1}, {"base_rate": True}, {"efficiency_bp": 9000},
    {"inputs": [{"attribute": "progress", "unit": "tick", "amount": 1}]},
    {"public_trace": False}, {"source_note": " "}, {"yield_per_batch": 1},
])
def test_invalid_work_contract(overrides):
    with pytest.raises(ValidationError):
        ObjectiveWorkSpec.model_validate(work_config(**overrides))


@pytest.mark.parametrize("field,value", [
    ("unit", "other"), ("minimum", -1), ("maximum", None),
])
def test_invalid_attribute_binding(field, value):
    config = mechanics()
    config["attributes"]["energy"][field] = value
    with pytest.raises(ValidationError):
        RulePackage.model_validate(config)


@pytest.mark.parametrize("kind", ["progress", "production"])
def test_rule_execution_and_blocking(kind):
    package = RulePackage.model_validate(mechanics(kind))
    initial = MechanicsState.model_validate({"entities": {"a": {"attributes": {
        "energy": 3 if kind == "progress" else 5, "progress": 1 if kind == "progress" else 0}}}})
    req = ActionRequest(rule_id="practice", actor_id="a")
    result = execute_action(package, initial, req, seed=0)
    assert result.status == "success"
    assert result.minutes == (3 if kind == "progress" else 4)
    assert result.state.entities["a"].attributes == (
        {"energy": 0, "progress": 4} if kind == "progress" else {"energy": 1, "progress": 2})
    assert initial.entities["a"].attributes["energy"] == (3 if kind == "progress" else 5)
    initial.entities["a"].attributes["energy"] = 0
    blocked = execute_action(package, initial, req, seed=9)
    assert blocked.status == "blocked" and blocked.minutes == 0 and blocked.state == initial


@pytest.mark.parametrize("kind", ["progress", "production"])
def test_actual_saved_and_ephemeral_work(kind, monkeypatch):
    world, _ = fixture()
    world.world_bible.mechanics = mechanics(kind)
    sid = create_session(world, make_opening())["session_id"]
    initial = get_session(sid)
    fake_payload = json.loads(story_payload())
    fake_payload["state_delta"]["time_advance_minutes"] = 99
    fake_payload["turn"]["narration"] = "UNTRUSTED_ALL_WORK_DONE"
    primary = MockDeepSeekClient([envelope(json.dumps(fake_payload, ensure_ascii=False))])
    jev = MockJevClient(configured=False)
    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=jev))
    monkeypatch.setattr(main_module, "direct_story_turn", partial(direct_story_turn, completion_client=primary))
    monkeypatch.setattr(main_module, "run_jev_social_simulation", partial(run_jev_social_simulation, jev_client=jev))
    client = TestClient(main_module.app)
    saved = client.post(f"/api/sessions/{sid}/turns", json={"player_action": "练习", "request_id": "ure-work"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["model"] == "local-rule-engine" and not primary.calls and not jev.calls
    ephemeral = client.post("/api/game/turn", json={
        "world": initial["world"].model_dump(mode="json"),
        "world_state": initial["world_state"].model_dump(mode="json"), "player_action": "练习"})
    assert ephemeral.status_code == 200, ephemeral.text
    assert len(primary.calls) == 1 and not jev.calls
    before = initial["world_state"]
    for response in (saved, ephemeral):
        state = response.json()["world_state"]
        assert state["entity_attributes"]["character:lyra"] == (
            {"energy": 0, "progress": 4} if kind == "progress" else {"energy": 1, "progress": 2})
        elapsed = (state["day_index"] - before.day_index) * 1440 + state["minute_of_day"] - before.minute_of_day
        assert elapsed == (3 if kind == "progress" else 4)
        event = next(e for e in state["events"] if e["id"] == "turn-1-rule-practice")
        assert "URE Work-v1/work-fixture-v1" in event["summary"] and "resource_limit" in event["summary"]
        assert "Synthetic constants." not in event["summary"]
        assert "UNTRUSTED_ALL_WORK_DONE" not in response.text
    assert get_session(sid)["world_state"].model_dump(mode="json") == saved.json()["world_state"]
    duplicate = client.post(f"/api/sessions/{sid}/turns", json={"player_action": "练习", "request_id": "ure-work"})
    assert duplicate.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == saved.json()["world_state"]


@pytest.mark.parametrize("kind", ["progress", "production"])
def test_f3_blocked_work_has_no_action_time_or_cost(kind):
    world, _ = fixture()
    world.world_bible.mechanics = mechanics(kind)
    initial = create_initial_world_state(world, make_opening())
    initial.entity_attributes["character:lyra"]["energy"] = 0
    delta = StateDelta(time_advance_minutes=99, rule_actions=[{"action_id": "practice", "summary": "练习"}])
    result = StateTransitionService.apply_with_outcome(world, initial, delta, initial.turn_index + 1,
                                                       player_action="练习")
    assert result.state.entity_attributes["character:lyra"] == initial.entity_attributes["character:lyra"]
    assert result.state.minute_of_day == initial.minute_of_day
    assert result.state.day_index == initial.day_index
    assert not any(e.id == "turn-1-rule-practice" for e in result.state.events)


def test_f3_rejects_corrupt_snapshot_and_model_selected_work():
    world, _ = fixture()
    world.world_bible.mechanics = mechanics()
    initial = create_initial_world_state(world, make_opening())
    delta = StateDelta(time_advance_minutes=0, rule_actions=[{"action_id": "practice", "summary": "练习"}])
    unauthorized = StateTransitionService.apply_with_outcome(world, initial, delta, initial.turn_index + 1,
                                                             player_action="观察")
    assert unauthorized.state.entity_attributes["character:lyra"] == initial.entity_attributes["character:lyra"]
    initial.entity_attributes["character:lyra"]["energy"] = 999
    corrupt = StateTransitionService.apply_with_outcome(world, initial, delta, initial.turn_index + 1,
                                                        player_action="练习")
    assert not any(e.id == "turn-1-rule-practice" for e in corrupt.state.events)
    assert corrupt.state.entity_attributes["character:lyra"]["progress"] == 1
