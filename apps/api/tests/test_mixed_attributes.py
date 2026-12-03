"""U02-A: synthetic mixed capability and real F2/F3/F8 saved/ephemeral consumers."""
from copy import deepcopy
from fractions import Fraction

import pytest

from app.services.mixed_attributes import compose_capability
from app.services.objective_resolution import MixedObjectiveCheckSpec
from app.services.rule_engine import (
    RulePackage, resolve_objective_check, check_replay_identity, execute_action, probe_v2_check,
)
from app.services.ure_math import Probability, Quantity
from app.services.world_profile import resolve_world_profile
from app.repositories.sessions import get_session
from test_ure_math import v2_world, v2_mechanics, v2_request, accepted_v2_event, verify_v2_event
from test_local_npc_behavior import offline
from test_structured_actions import (
    contest_saved_fixture, saved_options, ephemeral_options, choose, saved_turn, ephemeral_turn,
    assert_session_unchanged,
)
from test_director_opportunities import configure_api


def mixed_world():
    world = v2_world()
    rules = world.world_bible.mechanics
    rules["attributes"].update({
        "gear_slot": {"label": "工具", "kind": "label", "default": "tool", "allowed": ["none", "tool"]},
        "readiness": {"label": "状态", "kind": "integer", "unit": "basis-point",
                      "default": 8000, "minimum": 0, "maximum": 20000},
        "permitted": {"label": "类别许可", "kind": "boolean", "default": True},
    })
    practice = rules["actions"]["practice"]
    practice["objective_check"]["mixed_attributes"] = {
        "version": 1, "gear_attribute": "gear_slot", "gear_contributions": {"none": 0, "tool": 20},
        "condition_attribute": "readiness", "environment_factors_bp": {"harbor": 12500},
        "capability_cap": 500, "interaction_gate": {"attribute": "permitted", "value": True},
        "source_note": "Synthetic reviewed channel policy.",
    }
    for name in ("success_effects", "failure_effects"):
        practice[name].append({"attribute": "aptitude", "op": "add", "value": 1})
    return world


def mixed_state(**changes):
    state = v2_mechanics()
    state.entities["character:lyra"].location_id = "harbor"
    state.entities["character:lyra"].attributes.update(
        {"gear_slot": "tool", "readiness": 8000, "permitted": True, **changes})
    return state


def v2_identity(package, state):
    actor = state.entities["character:lyra"]
    return check_replay_identity(package, "practice", actor.attributes, actor.location_id,
                                 world_id="world-1", scope=("saved", "save-1"),
                                 attempt_id="turn-1-rule-practice", actor_key="character:lyra")


def projected(package, state):
    entity = state.entities["character:lyra"]
    return resolve_objective_check(package, package.actions["practice"], entity.attributes,
                                   location_id=entity.location_id)


@pytest.mark.parametrize("base,gear,condition,environment,cap", [
    (80, 20, 8000, 12500, 500), (80, 0, 8000, 12500, 500),
    (1, 0, 5001, 5001, 500), (100, 20, 20000, 20000, 150),
    (0, 0, 20000, 20000, 500), (80, 20, 0, 12500, 500),
])
def test_exact_single_count_floor_cap(base, gear, condition, environment, cap):
    raw = mixed_world().world_bible.mechanics
    mixed = raw["actions"]["practice"]["objective_check"]["mixed_attributes"]
    mixed["gear_contributions"]["tool"] = gear
    mixed["environment_factors_bp"]["harbor"] = environment
    mixed["capability_cap"] = cap
    package = RulePackage.model_validate(raw)
    spec = package.actions["practice"].objective_check.mixed_attributes
    values = mixed_state(readiness=condition).entities["character:lyra"].attributes
    result = compose_capability(spec, base, unit="skill-point", values=values, location_id="harbor")
    reference = Fraction((base + gear) * condition * environment, 10000**2)
    assert Fraction(result.exact.mantissa, result.exact.scale) == reference
    assert result.capability == min(cap, reference.numerator // reference.denominator)


@pytest.mark.parametrize("fault", ["base_alias", "duplicate_role", "unit", "unknown_gear",
                                    "unknown_gate", "wrong_gate_kind", "version", "float_factor",
                                    "unbounded_condition", "negative_gear", "missing_gear_mapping"])
def test_mixed_binding_rejects_invalid_configuration(fault):
    raw = mixed_world().world_bible.mechanics
    m = raw["actions"]["practice"]["objective_check"]["mixed_attributes"]
    if fault == "base_alias":
        m["condition_attribute"] = "aptitude"
    elif fault == "duplicate_role":
        m["condition_attribute"] = "gear_slot"
    elif fault == "unit":
        raw["attributes"]["readiness"]["unit"] = "skill-point"
    elif fault == "unknown_gear":
        m["gear_attribute"] = "unknown"
    elif fault == "unknown_gate":
        m["interaction_gate"]["attribute"] = "unknown"
    elif fault == "wrong_gate_kind":
        m["interaction_gate"]["attribute"] = "energy"
    elif fault == "version":
        m["version"] = 2
    elif fault == "float_factor":
        m["environment_factors_bp"]["harbor"] = 12500.0
    elif fault == "unbounded_condition":
        del raw["attributes"]["readiness"]["maximum"]
    elif fault == "negative_gear":
        m["gear_contributions"]["tool"] = -1
    elif fault == "missing_gear_mapping":
        del m["gear_contributions"]["none"]
    with pytest.raises(ValueError):
        RulePackage.model_validate(raw)


def test_mixed_world_round_trip_and_unknown_environment():
    world = mixed_world()
    package = resolve_world_profile(world.world_bible).rule_package
    assert package is not None
    assert {loc.id for loc in world.world_bible.locations} == {"harbor", "archive"}
    assert isinstance(package.actions["practice"].objective_check, MixedObjectiveCheckSpec)
    assert RulePackage.model_validate(package.model_dump(mode="json")) == package
    assert package.model_dump(mode="json")["actions"]["practice"]["objective_check"]["mixed_attributes"]
    world.world_bible.mechanics["actions"]["practice"]["objective_check"]["mixed_attributes"][
        "environment_factors_bp"]["not-a-location"] = 10000
    assert resolve_world_profile(world.world_bible).rule_package is None


def test_mixed_independent_inputs_and_configuration_commitments():
    package = RulePackage.model_validate(mixed_world().world_bible.mechanics)
    state = mixed_state()
    original = v2_identity(package, state)
    assert projected(package, state).capability == 100
    for changed, value in ((mixed_state(gear_slot="none"), 80),
                           (mixed_state(readiness=4000), 50),
                           (mixed_state(aptitude=90), 110)):
        assert projected(package, changed).capability == value
        assert v2_identity(package, changed).snapshot_digest != original.snapshot_digest
    raw = mixed_world().world_bible.mechanics
    raw["actions"]["practice"]["objective_check"]["mixed_attributes"]["environment_factors_bp"]["harbor"] = 10000
    other = RulePackage.model_validate(raw)
    assert projected(other, state).capability == 80
    assert v2_identity(other, state).configuration_digest != original.configuration_digest


@pytest.mark.parametrize("fault", ["gate", "missing", "wrong_location", "condition", "gear"])
def test_mixed_blocked_and_preview_never_sample(monkeypatch, fault):
    from app.services import rule_engine
    package = RulePackage.model_validate(mixed_world().world_bible.mechanics)
    state = mixed_state()
    identity = v2_identity(package, state)
    actor = state.entities["character:lyra"]
    if fault == "gate":
        actor.attributes["permitted"] = False
    elif fault == "missing":
        del actor.attributes["gear_slot"]
    elif fault == "wrong_location":
        actor.location_id = "unmapped"
    elif fault == "condition":
        actor.attributes["readiness"] = 20001
    elif fault == "gear":
        actor.attributes["gear_slot"] = "forged"
    before = state.model_copy(deep=True)
    def forbidden(*args, **kwargs):
        pytest.fail("invalid/preview capability cannot sample")
    monkeypatch.setattr(rule_engine, "sample_replay", forbidden)
    assert not probe_v2_check(package, state, v2_request())
    result = execute_action(package, state, v2_request(), seed=0, replay_identity=identity)
    assert result.status == "blocked" and result.state == before and result.minutes == 0
    assert state == before


def test_mixed_actual_dual_api_growth_and_persistence(offline, monkeypatch):
    from app.services import rule_engine
    world = mixed_world()
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    samples = []
    actual = rule_engine.sample_replay
    def observe(chance, identity):
        receipt = actual(chance, identity)
        samples.append(receipt)
        return receipt
    monkeypatch.setattr(rule_engine, "sample_replay", observe)
    saved = choose(saved_options(offline, sid), "practice")
    temporary = choose(ephemeral_options(offline, world, snapshot), "practice")
    assert not samples
    assert_session_unchanged(sid, before)
    a = saved_turn(offline, sid, saved)
    b = ephemeral_turn(offline, world, snapshot, temporary)
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    assert len(samples) == 4 and samples[0] == samples[1] and samples[2] == samples[3]
    expected = Probability.capability_ratio(Quantity(90, 1, "skill-point"),
                                            Quantity(72, 1, "skill-point"), exponent=3)
    for response, receipt, scope in ((a, samples[0], ("saved", sid)),
                                     (b, samples[2], ("ephemeral", "ephemeral"))):
        state = response.json()["world_state"]
        assert (receipt.numerator, receipt.denominator) == (expected.numerator, expected.denominator)
        assert verify_v2_event(accepted_v2_event(state), world.id, scope) == receipt
        attrs = state["entity_attributes"]["character:lyra"]
        assert attrs == {"aptitude": 81, "energy": 35, "progress": 10 if receipt.accepted else 1,
                         "gear_slot": "tool", "readiness": 8000, "permitted": True}
        assert state["minute_of_day"] == snapshot["minute_of_day"] + 15
        assert state["schema_version"] == snapshot["schema_version"]
    stored = get_session(sid)
    assert stored["world_state"].model_dump(mode="json") == a.json()["world_state"]
    # The next check sees lawful persistent growth, never an accumulated derived value.
    next_selection = choose(saved_options(offline, sid), "practice")
    assert len(samples) == 4
    second = saved_turn(offline, sid, next_selection, "mixed-second")
    assert second.status_code == 200, second.text
    assert second.json()["world_state"]["entity_attributes"]["character:lyra"]["aptitude"] == 82
    assert samples[4] == samples[5]
    assert (samples[4].numerator, samples[4].denominator) != (samples[0].numerator, samples[0].denominator)
    assert saved_turn(offline, sid, saved).status_code == 409
    assert not fake.calls


def test_mixed_ephemeral_options_require_all_current_values(offline, monkeypatch):
    from app.services import rule_engine
    world = mixed_world()
    sid, snapshot = contest_saved_fixture(world)
    def forbidden(*args, **kwargs):
        pytest.fail("preview must not draw")
    monkeypatch.setattr(rule_engine, "sample_replay", forbidden)
    assert snapshot["current_location_id"] == "harbor"
    assert choose(ephemeral_options(offline, world, snapshot), "practice")
    for change in ({"permitted": False}, {"gear_slot": "unknown"}, {"readiness": 20001}):
        damaged = deepcopy(snapshot)
        damaged["entity_attributes"]["character:lyra"].update(change)
        assert not any(o["selection"]["action_id"] == "practice"
                       for o in ephemeral_options(offline, world, damaged)["options"])
