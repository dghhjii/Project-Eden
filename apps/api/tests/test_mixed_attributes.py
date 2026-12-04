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


# U02-B: opt-in typed reference scales and distinct owned equipment slots.
from app.services.objective_resolution import LayeredObjectiveCheckSpec
from app.services.rule_engine import (
    TypedAttributeSpec, resolve_attribute_space, resolve_layered_projection,
)
from app.services.state_transition import StateTransitionService
from app.services.state_engine import create_initial_world_state
from app.schemas import StateDelta
from test_state_engine import make_opening


def scale_definition(**overrides):
    return {"version": 1, "dimension": "world_capability", "channel": "study",
            "context": "training", "scale_version": 1, "quantum_mantissa": 1,
            "quantum_scale": 10, "reference_ticks": 80,
            "source_note": "Synthetic approved reference.", **overrides}


def layered_world():
    world = mixed_world()
    rules = world.world_bible.mechanics
    attrs = rules["attributes"]
    attrs["aptitude"]["attribute_scale"] = scale_definition()
    attrs["gear_slot"]["allowed"] = ["none", "tool", "lens"]
    attrs.update({
        "lens_slot": {"label": "镜片槽", "kind": "label", "default": "lens",
                      "allowed": ["none", "lens"]},
        "owned_tool": {"label": "拥有工具", "kind": "boolean", "default": True},
        "owned_lens": {"label": "拥有镜片", "kind": "boolean", "default": True},
        "focus": {"label": "专注", "kind": "integer", "default": 10000,
                  "unit": "basis-point", "minimum": 0, "maximum": 20000},
        "capacity": {"label": "容量", "kind": "integer", "default": 10,
                     "minimum": 0, "maximum": 100, "unit": "volume",
                     "attribute_scale": scale_definition(dimension="capacity", channel="storage",
                        context="workshop", scale_version=2, quantum_mantissa=2, quantum_scale=1)},
    })
    check = rules["actions"]["practice"]["objective_check"]
    del check["mixed_attributes"]
    check["layered_attributes"] = {
        "version": 2, "base_channel": "study", "base_context": "training",
        "base_scale_version": 1, "gear_slots": {"gear_slot": ["none", "tool", "lens"],
                                                "lens_slot": ["none", "lens"]},
        "equipment": {"tool": {"ownership_attribute": "owned_tool", "contribution_ticks": 20},
                      "lens": {"ownership_attribute": "owned_lens", "contribution_ticks": 10}},
        "condition_attributes": ["readiness", "focus"],
        "environment_factors_bp": {"harbor": 12500, "archive": 7500},
        "capability_cap": 500, "interaction_gates": [{"attribute": "permitted", "value": True}],
        "source_note": "Synthetic reviewed gear and environment policy.",
    }
    # Explicit v2 actor-only deterministic endpoint: no legacy write bypass.
    from test_objective_resolution import check_config
    def edit(label, attribute, value, op="set"):
        return {"label": label, "minutes": 1, "success_effects": [
            {"attribute": attribute, "op": op, "value": value}],
            "objective_check": check_config(formula_version=2, probability_exponent=1, difficulty=0)}
    rules["actions"].update({
        "stow": edit("收起工具", "gear_slot", "none"),
        "rest": edit("休息", "readiness", 1000, "add"),
        "duplicate": edit("重复佩戴镜片", "gear_slot", "lens"),
        "revoke": edit("丢弃已装备镜片", "owned_lens", False),
    })
    return world


def layered_mechanics(package, **changes):
    state = mixed_state()
    actor = state.entities["character:lyra"]
    actor.attributes = {key: attr.default for key, attr in package.attributes.items()}
    actor.attributes.update(changes)
    return state


def test_layered_typed_space_and_exact_projection():
    world = layered_world()
    package = resolve_world_profile(world.world_bible).rule_package
    assert package is not None
    assert isinstance(package.attributes["aptitude"], TypedAttributeSpec)
    assert RulePackage.model_validate(package.model_dump(mode="json")) == package
    assert isinstance(package.actions["practice"].objective_check, LayeredObjectiveCheckSpec)
    study = resolve_attribute_space(package, "aptitude", world.id)
    capacity = resolve_attribute_space(package, "capacity", world.id)
    assert (study.definition.channel, study.definition.context, study.definition.scale_version) == (
        "study", "training", 1)
    assert study.quantity(80) == Quantity(80, 10, "skill-point")
    assert study.ticks_from_quantity(Quantity(8, 1, "skill-point")) == 80
    assert capacity.quantity(10) == Quantity(20, 1, "volume")
    for bad in (Quantity(801, 100, "skill-point"), Quantity(101, 10, "skill-point"),
                Quantity(8, 1, "volume")):
        with pytest.raises(ValueError):
            study.ticks_from_quantity(bad)
    with pytest.raises(ValueError):
        resolve_attribute_space(package, "energy", world.id)
    values = layered_mechanics(package).entities["character:lyra"].attributes
    spec = package.actions["practice"].objective_check
    harbor = resolve_layered_projection(package, spec, values, location_id="harbor")
    archive = resolve_layered_projection(package, spec, values, location_id="archive")
    assert harbor.capability == 110 and harbor.effective == Quantity(110, 10, "skill-point")
    assert archive.capability == 66
    assert sum(amount for _, _, amount in harbor.equipment) == 30
    assert Fraction(harbor.exact.mantissa, harbor.exact.scale) == 11
    assert Fraction(archive.exact.mantissa, archive.exact.scale) == Fraction(66, 10)
    assert values["aptitude"] == 80


@pytest.mark.parametrize("fault", ["scale", "context", "alias", "bad_unit", "float_quantum",
                                    "unowned_default", "duplicate_default", "ordinary_write",
                                    "missing_choice"])
def test_layered_invalid_definition_fails_closed(fault):
    raw = layered_world().world_bible.mechanics
    attrs = raw["attributes"]
    policy = raw["actions"]["practice"]["objective_check"]["layered_attributes"]
    if fault == "scale":
        policy["base_scale_version"] = 2
    elif fault == "context":
        policy["base_context"] = "other"
    elif fault == "alias":
        policy["equipment"]["lens"]["ownership_attribute"] = "owned_tool"
    elif fault == "bad_unit":
        attrs["focus"]["unit"] = "volume"
    elif fault == "float_quantum":
        attrs["aptitude"]["attribute_scale"]["quantum_scale"] = 10.0
    elif fault == "unowned_default":
        attrs["owned_tool"]["default"] = False
    elif fault == "duplicate_default":
        attrs["gear_slot"]["default"] = "lens"
    elif fault == "ordinary_write":
        del raw["actions"]["stow"]["objective_check"]
    elif fault == "missing_choice":
        attrs["gear_slot"]["allowed"].remove("lens")
    with pytest.raises(ValueError):
        RulePackage.model_validate(raw)


@pytest.mark.parametrize("fault", ["duplicate", "revoke", "unowned", "missing", "gate"])
def test_layered_invalid_snapshot_or_branch_never_draws(monkeypatch, fault):
    from app.services import rule_engine
    package = RulePackage.model_validate(layered_world().world_bible.mechanics)
    state = layered_mechanics(package)
    actor = state.entities["character:lyra"]
    key = fault if fault in ("duplicate", "revoke") else "practice"
    identity = check_replay_identity(package, key, actor.attributes, actor.location_id,
                                     world_id="world", scope=("saved", "save"),
                                     attempt_id="turn-1-rule-" + key, actor_key="character:lyra")
    if fault == "unowned":
        actor.attributes["owned_tool"] = False
    elif fault == "missing":
        del actor.attributes["focus"]
    elif fault == "gate":
        actor.attributes["permitted"] = False
    request = v2_request().model_copy(update={"rule_id": key})
    before = state.model_copy(deep=True)
    def forbidden(*args, **kwargs):
        pytest.fail("invalid layered branch must never sample")
    monkeypatch.setattr(rule_engine, "sample_replay", forbidden)
    assert not probe_v2_check(package, state, request)
    result = execute_action(package, state, request, seed=0, replay_identity=identity)
    assert result.status == "blocked" and result.state == before and result.minutes == 0
    assert result.replay is None and state == before


def test_layered_real_saved_and_ephemeral_equip_condition_growth(offline, monkeypatch):
    from app.services import rule_engine
    world = layered_world()
    sid, snapshot = contest_saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    samples = []
    actual = rule_engine.sample_replay
    def observe(chance, identity):
        result = actual(chance, identity)
        samples.append(result)
        return result
    monkeypatch.setattr(rule_engine, "sample_replay", observe)
    saved = saved_options(offline, sid)
    temporary = ephemeral_options(offline, world, snapshot)
    assert {o["selection"]["action_id"] for o in saved["options"]} == {"practice", "stow", "rest"}
    assert {o["selection"]["action_id"] for o in temporary["options"]} == {"practice", "stow", "rest"}
    assert not samples
    a = saved_turn(offline, sid, choose(saved, "stow"), "layered-stow")
    b = ephemeral_turn(offline, world, snapshot, choose(temporary, "stow"))
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    for response in (a, b):
        values = response.json()["world_state"]["entity_attributes"]["character:lyra"]
        assert values["gear_slot"] == "none" and values["owned_tool"] is True
        assert values["lens_slot"] == "lens" and values["aptitude"] == 80
    assert len(samples) == 4 and all(receipt.draw is None for receipt in samples)
    next_saved = saved_options(offline, sid)
    rested = saved_turn(offline, sid, choose(next_saved, "rest"), "layered-rest")
    assert rested.status_code == 200, rested.text
    assert rested.json()["world_state"]["entity_attributes"]["character:lyra"]["readiness"] == 9000
    next_saved = saved_options(offline, sid)
    done = saved_turn(offline, sid, choose(next_saved, "practice"), "layered-practice")
    assert done.status_code == 200, done.text
    current = done.json()["world_state"]
    expected_ticks = (80 + 10) * 9000 * 10000 * 12500 // (10000 ** 3)
    expected = Probability.capability_ratio(Quantity(expected_ticks, 1, "skill-point").scaled(9000, 10000),
                                           Quantity(72, 1, "skill-point"), exponent=3)
    assert (samples[-1].numerator, samples[-1].denominator) == (expected.numerator, expected.denominator)
    assert samples[-1] == samples[-2]
    event, = [e for e in current["events"] if e["id"] == "turn-3-rule-practice"]
    assert verify_v2_event(event, world.id, ("saved", sid)) == samples[-1]
    values = current["entity_attributes"]["character:lyra"]
    assert values["aptitude"] == 81 and values["gear_slot"] == "none" and values["capacity"] == 10
    assert get_session(sid)["world_state"].model_dump(mode="json") == current
    assert current["schema_version"] == snapshot["schema_version"]
    assert current["minute_of_day"] == snapshot["minute_of_day"] + 17
    assert not fake.calls


@pytest.mark.parametrize("fault", ["unauthorized", "forged_ownership"])
def test_layered_f3_rejects_unauthorized_or_forged_equipment_effect(monkeypatch, fault):
    from app.services.action_executor import ActionExecutor
    world = layered_world()
    initial = create_initial_world_state(world, make_opening())
    before = initial.model_copy(deep=True)
    if fault == "forged_ownership":
        actual = ActionExecutor.execute
        def forged(self, *args, **kwargs):
            result = actual(self, *args, **kwargs)
            if result.status == "accepted":
                result.candidate_state.entity_attributes["character:lyra"]["owned_lens"] = False
            return result
        monkeypatch.setattr(ActionExecutor, "execute", forged)
    result = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0, rule_actions=[
            {"action_id": "stow", "summary": "收起工具"}]), 1,
        player_action="观察" if fault == "unauthorized" else "收起工具",
        replay_scope=("ephemeral", "ephemeral"))
    assert result.state.entity_attributes == before.entity_attributes
    assert result.state.minute_of_day == before.minute_of_day and initial == before
    assert not any(event.id == "turn-1-rule-stow" for event in result.state.events)


def test_exact_layered_route_keeps_ordinary_risk_fence():
    from app.schemas import GameTurnRequest
    from app.services.task_routing import classify_player_task
    world = layered_world()
    state = create_initial_world_state(world, make_opening())
    def route(text):
        return classify_player_task(GameTurnRequest(world=world, world_state=state, player_action=text))
    assert route("收起工具").route == "local"
    assert route("休息").route == "local"
    assert route("我要收起工具").route == "deepseek"
    assert route("不要收起工具").route == "deepseek"
    assert route("丢弃已装备镜片").route == "deepseek"
    world.world_bible.mechanics["actions"]["rest"]["success_effects"][0]["value"] = 2001
    assert route("休息").route == "deepseek"
    world = mixed_world()
    world.world_bible.mechanics["actions"]["set_slot"] = {
        "label": "收起工具", "minutes": 1,
        "success_effects": [{"attribute": "gear_slot", "op": "set", "value": "none"}],
    }
    state = create_initial_world_state(world, make_opening())
    assert route("收起工具").route == "deepseek"


@pytest.mark.parametrize("fault", ["scale", "ownership", "role"])
def test_layered_registry_rejects_cross_channel_identity_conflicts(fault):
    raw = layered_world().world_bible.mechanics
    if fault == "scale":
        attr = deepcopy(raw["attributes"]["aptitude"])
        attr["attribute_scale"]["quantum_scale"] = 100
        raw["attributes"]["alternate"] = attr
    else:
        other = deepcopy(raw["actions"]["practice"])
        other["label"] = "另一能力"
        policy = other["objective_check"]["layered_attributes"]
        if fault == "ownership":
            raw["attributes"]["owned_other"] = {"label": "另一所有权", "kind": "boolean", "default": True}
            policy["equipment"]["tool"]["ownership_attribute"] = "owned_other"
        else:
            # Same boolean must not be treated as an equipment flag in one
            # channel and a special categorical gate in another.
            policy["interaction_gates"] = [{"attribute": "owned_tool", "value": True}]
            raw["attributes"]["owned_other"] = {"label": "另一所有权", "kind": "boolean", "default": True}
            policy["equipment"]["tool"]["ownership_attribute"] = "owned_other"
        raw["actions"]["other"] = other
    with pytest.raises(ValueError):
        RulePackage.model_validate(raw)


def test_layered_corrupt_nonplayer_snapshot_never_resets(monkeypatch):
    from app.services import rule_engine
    world = layered_world()
    initial = create_initial_world_state(world, make_opening())
    initial.entity_attributes["character:mira"]["owned_lens"] = False
    before = initial.model_copy(deep=True)
    def forbidden(*args, **kwargs):
        pytest.fail("corrupt protected entity must fail before sampling")
    monkeypatch.setattr(rule_engine, "sample_replay", forbidden)
    result = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0, rule_actions=[
            {"action_id": "stow", "summary": "收起工具"}]), 1,
        player_action="收起工具", replay_scope=("ephemeral", "ephemeral"))
    assert result.state == before == initial



def test_layered_global_unique_equipment_across_disjoint_channel_slots():
    from app.services.rule_engine import validate_layered_values
    raw = layered_world().world_bible.mechanics
    other = deepcopy(raw["actions"]["practice"])
    other["label"] = "另一能力"
    # The same physical item may affect different channels, but cannot be
    # equipped in two distinct slots even if no one policy sees both slots.
    left = raw["actions"]["practice"]["objective_check"]["layered_attributes"]
    right = other["objective_check"]["layered_attributes"]
    del left["gear_slots"]["lens_slot"]
    del right["gear_slots"]["gear_slot"]
    del right["equipment"]["tool"]
    raw["actions"]["other"] = other
    package = RulePackage.model_validate(raw)
    values = {key: attr.default for key, attr in package.attributes.items()}
    validate_layered_values(package, values)
    values["gear_slot"] = "lens"
    with pytest.raises(ValueError, match="duplicate equipment across layered channels"):
        validate_layered_values(package, values)
    raw["attributes"]["gear_slot"]["default"] = "lens"
    with pytest.raises(ValueError, match="duplicate equipment across layered channels"):
        RulePackage.model_validate(raw)
    # Multiple policies may read the same slot, not count it as a second item.
    raw = layered_world().world_bible.mechanics
    raw["actions"]["other"] = deepcopy(raw["actions"]["practice"])
    raw["actions"]["other"]["label"] = "另一能力"
    package = RulePackage.model_validate(raw)
    validate_layered_values(package, {key: attr.default for key, attr in package.attributes.items()})


@pytest.mark.parametrize("fault", ["unowned", "missing"])
def test_layered_actual_ephemeral_preview_rejects_corrupt_nonplayer(offline, monkeypatch, fault):
    from app.services import rule_engine
    world = layered_world()
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    def forbidden(*args, **kwargs):
        pytest.fail("option preview must not draw")
    monkeypatch.setattr(rule_engine, "sample_replay", forbidden)
    assert choose(ephemeral_options(offline, world, snapshot), "practice")
    damaged = deepcopy(snapshot)
    values = damaged["entity_attributes"]["character:mira"]
    if fault == "unowned":
        values["owned_lens"] = False
    else:
        del values["capacity"]
    assert ephemeral_options(offline, world, damaged)["options"] == []
    assert_session_unchanged(sid, before)
