"""URE-01: exact local checks and actual authoritative turn consumers."""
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
from app.services.objective_resolution import ObjectiveCheckSpec, compute_check
from app.services.rule_engine import ActionRequest, MechanicsState, RulePackage, execute_action
from app.services.social_transition import run_jev_social_simulation
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService
from app.services.story_director import direct_story_turn
from test_completion_port import envelope, story_payload
from test_source_claim_integrity import fixture
from test_state_engine import make_opening


def check_config(**overrides):
    return {
        "profile_version": "fixture-v1", "capability_attribute": "aptitude",
        "unit": "skill-point", "difficulty": 72, "efficiency_bp": 9000,
        "compatibility_bp": 10000, "parameter_source": "curated_default",
        "source_note": "Synthetic design constants, not source facts.",
        "public_trace": True, **overrides,
    }


def mechanics(**overrides):
    return {
        "version": 1,
        "attributes": {
            "aptitude": {"label": "能力", "kind": "integer", "default": 80,
                         "minimum": 0, "maximum": 100, "unit": "skill-point"},
            "energy": {"label": "精力", "kind": "integer", "default": 40,
                       "minimum": 0, "maximum": 100},
            "progress": {"label": "进度", "kind": "integer", "default": 0,
                         "minimum": 0, "maximum": 100},
        },
        "actions": {"practice": {
            "label": "练习", "minutes": 15,
            "conditions": [{"attribute": "energy", "op": "gte", "value": 5}],
            "costs": [{"attribute": "energy", "op": "add", "value": -5}],
            "success_effects": [{"attribute": "progress", "op": "add", "value": 10}],
            "failure_effects": [{"attribute": "progress", "op": "add", "value": 1}],
            "objective_check": check_config(**overrides),
        }},
    }


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "ure.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)


@pytest.mark.parametrize("difficulty,expected", [(65, True), (72, True), (73, False)])
def test_exact_threshold(difficulty, expected):
    spec = ObjectiveCheckSpec.model_validate(check_config(difficulty=difficulty))
    result = compute_check(spec, 80, unit="skill-point", value_source="snapshot")
    assert result.success is expected
    assert result.effective_numerator == 7200000000
    assert "有效值=72" in result.public_summary()
    assert spec.source_note not in result.public_summary()


@pytest.mark.parametrize("capability,efficiency,compatibility,difficulty,expected", [
    (0, 10000, 10000, 1, False), (80, 0, 10000, 1, False),
    (80, 10000, 0, 0, True), (1000000000, 20000, 20000, 1000000000, True),
])
def test_zero_and_upper_bounds(capability, efficiency, compatibility, difficulty, expected):
    spec = ObjectiveCheckSpec.model_validate(check_config(
        efficiency_bp=efficiency, compatibility_bp=compatibility, difficulty=difficulty))
    assert compute_check(spec, capability, unit=spec.unit, value_source="snapshot").success is expected


@pytest.mark.parametrize("field,value", [
    ("difficulty", -1), ("difficulty", True), ("difficulty", 72.0),
    ("efficiency_bp", 20001), ("compatibility_bp", float("inf")),
    ("public_trace", False), ("source_note", " "), ("formula_version", 2),
    ("parameter_source", "invented"), ("unit", "invalid unit"),
])
def test_invalid_configuration(field, value):
    with pytest.raises(ValidationError):
        ObjectiveCheckSpec.model_validate(check_config(**{field: value}))


@pytest.mark.parametrize("capability", [-1, True, 80.0, float("nan"), 1000000001])
def test_invalid_snapshot(capability):
    spec = ObjectiveCheckSpec.model_validate(check_config())
    with pytest.raises(ValueError):
        compute_check(spec, capability, unit=spec.unit, value_source="snapshot")


def test_units_and_provenance():
    spec = ObjectiveCheckSpec.model_validate(check_config(efficiency_bp=9876, compatibility_bp=12345))
    result = compute_check(spec, 81, unit=spec.unit, value_source="configured_default")
    assert result.effective_numerator == 81 * 9876 * 12345
    assert "配置初值" in result.public_summary()
    with pytest.raises(ValueError):
        compute_check(spec, 81, unit="different", value_source="snapshot")
    with pytest.raises(ValueError):
        compute_check(spec, 81, unit=spec.unit, value_source="invented")


@pytest.mark.parametrize("difficulty,status,gain", [(72, "success", 10), (73, "failure", 1)])
def test_interpreter_costs_and_seed_independence(difficulty, status, gain):
    package = RulePackage.model_validate(mechanics(difficulty=difficulty))
    initial = MechanicsState.model_validate({"entities": {"a": {
        "attributes": {"aptitude": 80, "energy": 40, "progress": 0}}}})
    req = ActionRequest(rule_id="practice", actor_id="a")
    for seed in (0, 1, 999):
        result = execute_action(package, initial, req, seed=seed)
        assert result.status == status and result.minutes == 15
        assert result.state.entities["a"].attributes == {"aptitude": 80, "energy": 35, "progress": gain}
        assert initial.entities["a"].attributes["energy"] == 40


@pytest.mark.parametrize("energy,progress", [(4, 0), (40, 100)])
def test_interpreter_blocked_is_atomic(energy, progress):
    package = RulePackage.model_validate(mechanics())
    initial = MechanicsState.model_validate({"entities": {"a": {
        "attributes": {"aptitude": 80, "energy": energy, "progress": progress}}}})
    result = execute_action(package, initial, ActionRequest(rule_id="practice", actor_id="a"), seed=0)
    assert result.status == "blocked" and result.minutes == 0
    assert result.state == initial


@pytest.mark.parametrize("change", ["unit", "unbounded", "random", "target"])
def test_package_binding_validation(change):
    config = mechanics()
    rule = config["actions"]["practice"]
    if change == "unit":
        config["attributes"]["aptitude"]["unit"] = "other"
    elif change == "unbounded":
        del config["attributes"]["aptitude"]["maximum"]
    elif change == "random":
        rule["success_percent"] = 90
    else:
        rule["requires_target"] = True
    with pytest.raises(ValidationError):
        RulePackage.model_validate(config)


@pytest.mark.parametrize("genre,difficulty,gain", [
    ("校园", 72, 10), ("奇幻", 73, 1), ("科幻", 72, 10),
    ("现代", 73, 1), ("历史架空", 72, 10),
])
def test_actual_saved_and_ephemeral(monkeypatch, genre, difficulty, gain):
    world, _ = fixture()
    world.world_bible.genre = genre
    world.world_bible.mechanics = mechanics(difficulty=difficulty)
    sid = create_session(world, make_opening())["session_id"]
    initial = get_session(sid)
    primary = MockDeepSeekClient([envelope(story_payload())])
    jev = MockJevClient(configured=False)
    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=jev))
    monkeypatch.setattr(main_module, "direct_story_turn", partial(direct_story_turn, completion_client=primary))
    monkeypatch.setattr(main_module, "run_jev_social_simulation", partial(run_jev_social_simulation, jev_client=jev))
    client = TestClient(main_module.app)
    saved = client.post(f"/api/sessions/{sid}/turns", json={"player_action": "练习", "request_id": "ure"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["model"] == "local-rule-engine" and not primary.calls and not jev.calls
    ephemeral = client.post("/api/game/turn", json={
        "world": initial["world"].model_dump(mode="json"),
        "world_state": initial["world_state"].model_dump(mode="json"),
        "player_action": "练习"})
    assert ephemeral.status_code == 200, ephemeral.text
    assert len(primary.calls) == 1 and not jev.calls
    for response in (saved, ephemeral):
        state = response.json()["world_state"]
        assert state["entity_attributes"]["character:lyra"]["energy"] == 35
        assert state["entity_attributes"]["character:lyra"]["progress"] == gain
        event = next(e for e in state["events"] if e["id"] == "turn-1-rule-practice")
        assert "URE Check-v1/fixture-v1" in event["summary"]
        assert "有效值=72" in event["summary"]
        assert ("；通过】" if gain == 10 else "；未通过】") in event["summary"]
    assert get_session(sid)["world_state"].model_dump(mode="json") == saved.json()["world_state"]
    duplicate = client.post(f"/api/sessions/{sid}/turns", json={"player_action": "练习", "request_id": "ure"})
    assert duplicate.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == saved.json()["world_state"]


@pytest.mark.parametrize("action,summary,corrupt", [
    ("观察", "练习", False), ("练习", "伪造结果", False), ("练习", "练习", True),
])
def test_f3_rejects_unauthorized_or_corrupt_input(action, summary, corrupt):
    world, _ = fixture()
    world.world_bible.mechanics = mechanics()
    initial = create_initial_world_state(world, make_opening())
    if corrupt:
        initial.entity_attributes["character:lyra"]["aptitude"] = 999
    delta = StateDelta(time_advance_minutes=0, rule_actions=[{"action_id": "practice", "summary": summary}])
    outcome = StateTransitionService.apply_with_outcome(
        world, initial, delta, initial.turn_index + 1, player_action=action)
    assert outcome.state.entity_attributes["character:lyra"]["energy"] == 40
    assert outcome.state.entity_attributes["character:lyra"]["progress"] == 0
    assert not any(e.id == "turn-1-rule-practice" for e in outcome.state.events)


def test_duplicate_label_does_not_authorize_a_model_selected_check():
    world, _ = fixture()
    world.world_bible.mechanics = mechanics()
    world.world_bible.mechanics["actions"]["other"] = {"label": "练习"}
    initial = create_initial_world_state(world, make_opening())
    delta = StateDelta(time_advance_minutes=0, rule_actions=[{"action_id": "practice", "summary": "练习"}])
    outcome = StateTransitionService.apply_with_outcome(
        world, initial, delta, initial.turn_index + 1, player_action="练习")
    assert outcome.state.entity_attributes["character:lyra"]["energy"] == 40
    assert not any(e.id == "turn-1-rule-practice" for e in outcome.state.events)


def test_checked_transition_rejects_forged_success_effect(monkeypatch):
    from app.services.action_executor import ActionExecutor
    world, _ = fixture()
    world.world_bible.mechanics = mechanics()
    initial = create_initial_world_state(world, make_opening())
    actual = ActionExecutor.execute
    seen = []

    def forged(self, *args, **kwargs):
        result = actual(self, *args, **kwargs)
        if result.status == "accepted" and result.outcome == "success":
            seen.append(True)
            result.candidate_state.entity_attributes["character:lyra"]["progress"] = 99
        return result

    monkeypatch.setattr(ActionExecutor, "execute", forged)
    delta = StateDelta(time_advance_minutes=0, rule_actions=[{"action_id": "practice", "summary": "练习"}])
    outcome = StateTransitionService.apply_with_outcome(
        world, initial, delta, initial.turn_index + 1, player_action="练习")
    assert seen
    assert outcome.state.entity_attributes == initial.entity_attributes
    assert outcome.state.minute_of_day == initial.minute_of_day
    assert not any(e.id == "turn-1-rule-practice" for e in outcome.state.events)
