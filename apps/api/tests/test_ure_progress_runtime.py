"""Actual U02/F2 and U03 review/save inputs into U06, no mocked consumers."""
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256

import pytest

from app.domain.actions import ActionRequest, ActionProposal, RuleActionPayload
from app.domain.entities import EntityRef
from app.schemas import WorldDefinition, WorldState
from app.services.rule_engine import resolve_layered_projection, resolve_objective_work
from app.services.state_engine import create_initial_world_state
from app.services.ure_progress_runtime import (
    ReviewedProgressBinding, AdmittedProgressLimits, FIXED_RATE, REFERENCE_RATE,
    prepare_progress_runtime, begin_progress_runtime, compute_progress_runtime, verify_progress_runtime,
)
from app.services.world_profile import resolve_world_profile
from test_mixed_attributes import layered_world, scale_definition
from test_ure_initialization_review import api, review_fixture, edit_plan, confirm, ok
from test_structured_actions import saved_options, choose, saved_turn
from test_director_opportunities import configure_api

REVIEW = sha256(b"synthetic reviewed reference-rate candidate").hexdigest()
SCOPE = ("saved", "fixture")
LIMITS = AdmittedProgressLimits(3, 8, 8, 8)


def add_work(mechanics):
    mechanics["attributes"].update({
        "project_progress": {"label": "项目进度", "kind": "integer", "default": 0,
                             "minimum": 0, "maximum": 100, "unit": "tick"},
        "material": {"label": "材料", "kind": "integer", "default": 100,
                     "minimum": 0, "maximum": 100, "unit": "piece"},
    })
    mechanics["actions"]["project_work"] = {
        "label": "进行项目", "minutes": 8,
        "objective_work": {
            "kind": "progress", "profile_version": "fixture-v1",
            "output_attribute": "project_progress", "output_unit": "tick",
            "inputs": [{"attribute": "material", "unit": "piece", "amount": 2}],
            "base_rate": 2, "efficiency_bp": 5000, "compatibility_bp": 10000,
            "parameter_source": "reviewed_setting", "source_note": "Synthetic reviewed rate",
            "public_trace": True,
        },
    }


def context(world=None, state=None, *, policy=REFERENCE_RATE, stage_targets=(10, 100),
            scale=1000, attempt="project-first"):
    if world is None:
        world = layered_world()
        add_work(world.world_bible.mechanics)
    state = create_initial_world_state(world) if state is None else state
    loc = EntityRef(kind="location", id=state.current_location_id)
    request = ActionRequest(action_id=attempt, intent="进行项目",
        actor_ref=EntityRef(kind="character", id="lyra"), requested_by="player",
        expected_turn_index=state.turn_index, location_ref=loc, rule_version=1)
    proposal = ActionProposal(proposal_id="project-proposal", action_id=attempt,
        action_kind="player.rule", location_ref=loc, payload=RuleActionPayload(rule_id="project_work"))
    binding = ReviewedProgressBinding(world.id, "project-1", "project_work", loc.id,
        stage_targets, scale, policy, "practice" if policy == REFERENCE_RATE else None, REVIEW)
    return world, state, request, proposal, binding


def prepare(args, limits=LIMITS, scope=SCOPE):
    return prepare_progress_runtime(*args, scope=scope, limits=limits)


def begin(args, limits=LIMITS, scope=SCOPE):
    return begin_progress_runtime(*args, scope=scope, limits=limits)


def compute(args, checkpoint, limits=LIMITS, scope=SCOPE):
    return compute_progress_runtime(*args, scope=scope, limits=limits, checkpoint=checkpoint)


def verify(candidate, args, checkpoint, limits=LIMITS, scope=SCOPE):
    return verify_progress_runtime(candidate, *args, scope=scope, limits=limits, checkpoint=checkpoint)


def test_actual_layered_reference_rate_and_work_factors_once():
    args = context()
    world, state, *_ = args
    before = state.model_dump_json()
    package = resolve_world_profile(world.world_bible).rule_package
    projection = resolve_layered_projection(package, package.actions["practice"].objective_check,
                 state.entity_attributes["character:lyra"], location_id=state.current_location_id)
    p = prepare(args)
    assert p.evidence.post_cap_ticks == projection.capability == 110
    assert p.evidence.post_cap_quantity == projection.effective
    assert p.evidence.reference_ticks == 80 and p.evidence.work_rate_ticks == 1
    # Existing source Check's efficiency=9000 is not a Work multiplier.
    assert Fraction(p.rate.ticks_per_minute.mantissa, p.rate.ticks_per_minute.scale) == Fraction(11, 8)
    checkpoint = begin(args)
    c = compute(args, checkpoint)
    assert c.result.gain_ticks == 4 and c.result.checkpoint_after.carry == 125
    assert c.result.minutes == 3 and c.result.start_minute == 480 and c.result.end_minute == 483
    assert c.writes == (("character:lyra", "project_progress", 0, 4),
                        ("character:lyra", "material", 100, 94))
    assert verify(c, args, checkpoint) == c
    assert state.model_dump_json() == before


def test_resume_uses_live_skill_and_clock_no_idle_progress():
    args = context()
    world, state, *_ = args
    first = compute(args, begin(args))
    # Simulate a detached continuation input only; no claim of actual U06
    # persisted commit. Later controller must atomically persist this checkpoint.
    advanced = state.model_copy(deep=True)
    advanced.entity_attributes["character:lyra"].update(dict(first.result.after))
    advanced.entity_attributes["character:lyra"]["aptitude"] = 70
    advanced.turn_index = 1
    advanced.minute_of_day = 600
    next_args = context(world, advanced, attempt="project-resume")
    second = compute(next_args, first.result.checkpoint_after, AdmittedProgressLimits(2, 8, 8, 8))
    assert second.prepared.configuration_digest == first.prepared.configuration_digest
    assert second.prepared.snapshot_digest != first.prepared.snapshot_digest
    assert second.prepared.evidence.post_cap_ticks == 100
    assert second.result.minutes == 2 and second.result.start_minute == 600
    assert second.result.gain_ticks == 2 and second.result.checkpoint_after.carry == 625
    assert dict(second.result.after)["material"] == 90


def test_real_work_gate_and_projection_gate_are_no_work():
    from test_objective_resolution import check_config
    for gate in ("work", "projection"):
        args = context()
        world, state, *_ = args
        if gate == "work":
            world.world_bible.mechanics["actions"]["project_work"]["objective_work_gate"] = check_config(difficulty=100)
        else:
            state.entity_attributes["character:lyra"]["permitted"] = False
        checkpoint = begin(args)
        c = compute(args, checkpoint)
        assert c.result.status == "blocked" and c.result.minutes == 0
        assert not c.writes and c.result.checkpoint_after == checkpoint


@pytest.mark.parametrize("limits,material,minutes", [
    (AdmittedProgressLimits(8, 8, 2, 8), 100, 2),
    (AdmittedProgressLimits(8, 8, 8, 1), 100, 1),
    (AdmittedProgressLimits(8, 8, 8, 8), 3, 1),
    (AdmittedProgressLimits(8, 0, 8, 8), 100, 0),
])
def test_admitted_time_and_resource_bottlenecks(limits, material, minutes):
    args = context()
    args[1].entity_attributes["character:lyra"]["material"] = material
    result = compute(args, begin(args, limits), limits).result
    assert result.minutes == minutes
    assert dict(result.after)["material"] == material - 2*minutes


def test_stage_boundary_and_exact_rate_grid():
    args = context(stage_targets=(2, 100))
    result = compute(args, begin(args)).result
    assert result.status == "stage_complete" and result.gain_ticks == 2
    assert result.minutes == 2 and result.clipped_subticks == 750
    assert result.checkpoint_after.carry == 0
    with pytest.raises(ValueError, match="carry grid"):
        prepare(context(scale=10))


@pytest.mark.parametrize("fault", ["missing_resource", "missing_capability", "unowned", "wrong_actor",
                                  "wrong_turn", "target", "foreign_world", "wrong_location",
                                  "protected_output", "unsupported_source", "stage_bound"])
def test_real_invalid_binding_fails_closed(fault):
    world, state, request, proposal, binding = context()
    raw = state.entity_attributes["character:lyra"]
    if fault == "missing_resource":
        del raw["material"]
    elif fault == "missing_capability":
        del raw["aptitude"]
    elif fault == "unowned":
        raw["owned_tool"] = False
    elif fault == "wrong_actor":
        request = request.model_copy(update={"actor_ref": EntityRef(kind="character", id="mira")})
    elif fault == "wrong_turn":
        request = request.model_copy(update={"expected_turn_index": 1})
    elif fault == "target":
        target = EntityRef(kind="character", id="mira")
        request = request.model_copy(update={"target_refs": [target]})
        proposal = proposal.model_copy(update={"target_refs": [target]})
    elif fault == "foreign_world":
        binding = replace(binding, world_id="foreign")
    elif fault == "wrong_location":
        binding = replace(binding, location_id="archive")
    elif fault == "protected_output":
        world.world_bible.mechanics["attributes"]["project_progress"]["attribute_scale"] = scale_definition(
            dimension="capacity", channel="project", context="work")
    elif fault == "unsupported_source":
        binding = replace(binding, projection_rule_id="absent")
    else:
        binding = replace(binding, stage_targets=(101,))
    with pytest.raises(ValueError):
        prepare((world, state, request, proposal, binding))


def test_recompute_binds_original_snapshot_limits_and_checkpoint():
    args = context()
    checkpoint = begin(args)
    candidate = compute(args, checkpoint)
    for forged in (replace(candidate, commitment="0"*64),
                   replace(candidate, writes=()),
                   replace(candidate, result=replace(candidate.result, gain_ticks=99))):
        with pytest.raises(ValueError):
            verify(forged, args, checkpoint)
    with pytest.raises(ValueError):
        verify(candidate, args, checkpoint, limits=AdmittedProgressLimits(2, 8, 8, 8))
    with pytest.raises(ValueError):
        verify(candidate, args, checkpoint, scope=("saved", "another"))
    changed = args[1].model_copy(deep=True)
    changed.entity_attributes["character:lyra"]["aptitude"] -= 1
    with pytest.raises(ValueError):
        verify(candidate, context(args[0], changed), checkpoint)
    with pytest.raises(ValueError):
        compute(args, None)
    with pytest.raises(ValueError):
        compute(args, replace(checkpoint, progress_witness=5))
    with pytest.raises(ValueError):
        compute(args, replace(checkpoint, last_end_minute=481))


def test_actual_f5_reviewed_u03_saved_values_and_fixed_work_api_parity(api, monkeypatch):
    draft, world, plan, mock = review_fixture(api, monkeypatch)
    add_work(world["world_bible"]["mechanics"])
    # F8 only issues bounded exact options. Work-v1 effect_bound is
    # minutes * (rate + input amounts); 8 * (1 + 2) exceeds 20.
    # Keep the actual reviewed rule below that fence; no production bypass.
    world["world_bible"]["mechanics"]["actions"]["project_work"]["minutes"] = 6
    pending = ok(edit_plan(api, draft, world, plan))
    saved = ok(confirm(api, pending))
    sid = saved["session_id"]
    world = WorldDefinition.model_validate(saved["world"])
    state = WorldState.model_validate(saved["world_state"])
    scope = ("saved", sid)
    assert state.entity_attributes["character:lyra"]["aptitude"] == 60
    layered = prepare(context(world, state), scope=scope)
    assert layered.evidence.post_cap_ticks == 90
    assert Fraction(layered.rate.ticks_per_minute.mantissa, layered.rate.ticks_per_minute.scale) == Fraction(9, 8)
    # The supported fixed-rate adapter must match actual existing Work-v1,
    # not a new U06 public execution path. Full U06 F3 wiring is deferred.
    args = context(world, state, policy=FIXED_RATE, stage_targets=(100,))
    limits = AdmittedProgressLimits(8, 8, 8, 8)
    checkpoint = begin(args, limits, scope)
    candidate = compute(args, checkpoint, limits, scope)
    package = resolve_world_profile(world.world_bible).rule_package
    original = resolve_objective_work(package, package.actions["project_work"],
                                      state.entity_attributes["character:lyra"])
    assert candidate.result.after == original.after and candidate.result.minutes == original.minutes == 6
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 0})
    option = choose(saved_options(api, sid), "project_work")
    actual = ok(saved_turn(api, sid, option, "actual-legacy-work"))
    for key, value in candidate.result.after:
        assert actual["world_state"]["entity_attributes"]["character:lyra"][key] == value
    assert actual["world_state"]["minute_of_day"] == candidate.result.end_minute
    assert len(mock.calls) == 1 and not fake.calls



def test_reviewed_actor_conditions_are_preflighted_as_an_additional_zero_write_gate():
    args = context()
    world, state, *_ = args
    world.world_bible.mechanics["actions"]["project_work"]["conditions"] = [
        {"role": "actor", "attribute": "aptitude", "op": "gte", "value": 50},
        {"role": "actor", "attribute": "material", "op": "gte", "value": 10},
    ]
    original = state.model_dump(mode="json")

    prepared = prepare(args)
    assert prepared.interval.eligible is True
    checkpoint = begin(args)
    candidate = compute(args, checkpoint)
    assert candidate.result.status == "ongoing"
    assert candidate.result.minutes > 0
    assert verify(candidate, args, checkpoint) == candidate
    assert state.model_dump(mode="json") == original


def test_failed_reviewed_actor_condition_blocks_progress_without_time_or_writes():
    args = context()
    world, state, *_ = args
    world.world_bible.mechanics["actions"]["project_work"]["conditions"] = [
        {"role": "actor", "attribute": "aptitude", "op": "gte", "value": 50},
        {"role": "actor", "attribute": "material", "op": "gte", "value": 10},
    ]
    state.entity_attributes["character:lyra"]["aptitude"] = 49
    original = state.model_dump(mode="json")

    prepared = prepare(args)
    assert prepared.interval.eligible is False
    assert prepared.rate.ticks_per_minute.mantissa == 0
    assert prepared.evidence.work_gate_passed is True
    checkpoint = begin(args)
    candidate = compute(args, checkpoint)
    assert candidate.result.status == "blocked"
    assert candidate.result.minutes == 0
    assert candidate.writes == ()
    assert candidate.result.checkpoint_after == checkpoint
    assert verify(candidate, args, checkpoint) == candidate
    assert state.model_dump(mode="json") == original


def test_false_actor_condition_is_rejected_by_real_f2_execute_action_consumer():
    from app.services.action_executor import ActionExecutor
    from app.services.action_preconditions import (
        build_action_validation_context,
        validate_action_preconditions,
    )

    args = context()
    world, state, request, proposal, _binding = args
    world.world_bible.mechanics["actions"]["project_work"]["conditions"] = [
        {"role": "actor", "attribute": "aptitude", "op": "gte", "value": 50},
        {"role": "actor", "attribute": "material", "op": "gte", "value": 10},
    ]
    state.entity_attributes["character:lyra"]["aptitude"] = 49
    original = state.model_dump(mode="json")

    # Shared preconditions bind the real player/rule/actor/location snapshot;
    # authored conditions are intentionally enforced by the canonical F2
    # RulePackageActionHandler -> rule_engine.execute_action path below.
    action_context = build_action_validation_context(world, state)
    preconditions = validate_action_preconditions(action_context, request, proposal)
    assert preconditions.is_valid, preconditions.issues
    context_before = action_context.state.model_dump(mode="json")

    result = ActionExecutor().execute(action_context, request, proposal, preconditions)

    assert result.status == "blocked"
    assert result.reason_code == "condition_failed"
    assert "condition_failed:aptitude" in result.warnings
    assert result.consumed_minutes == 0
    assert result.candidate_state.model_dump(mode="json") == context_before
    assert action_context.state.model_dump(mode="json") == context_before
    assert state.model_dump(mode="json") == original

def test_false_actor_condition_is_rejected_through_state_transition_f2_consumer():
    from app.schemas import RuleActionProposal, StateDelta
    from app.services.state_transition import StateTransitionService

    args = context()
    world, state, _request, _proposal, _binding = args
    world.world_bible.mechanics["actions"]["project_work"]["conditions"] = [
        {"role": "actor", "attribute": "aptitude", "op": "gte", "value": 50},
        {"role": "actor", "attribute": "material", "op": "gte", "value": 10},
    ]
    state.entity_attributes["character:lyra"]["aptitude"] = 49
    original = state.model_dump(mode="json")

    outcome = StateTransitionService.apply_with_outcome(
        world,
        state,
        StateDelta(
            time_advance_minutes=0,
            rule_actions=[
                RuleActionProposal(action_id="project_work", summary="进行项目")
            ],
        ),
        state.turn_index + 1,
        player_action="进行项目",
    )

    # The outer turn is accepted, but the actual player rule action is rejected.
    # The only allowed state difference is the normal turn-index increment;
    # there is no rule-action receipt, cost/effect write or elapsed clock time.
    assert outcome.status == "accepted"
    assert not outcome.receipts
    assert any(
        "condition_failed:aptitude" in warning for warning in outcome.warnings
    )
    after = outcome.state.model_dump(mode="json")
    assert after["turn_index"] == original["turn_index"] + 1
    for key in (
        "entity_attributes",
        "faction_states",
        "entity_states",
        "current_location_id",
        "day_index",
        "minute_of_day",
        "events",
    ):
        assert after[key] == original[key], key
    assert state.model_dump(mode="json") == original
    # This regression proves the real F2 consumer's rejection and domain-state
    # invariants only. It does not read or persist a U06 checkpoint, so it makes
    # no claim about checkpoint persistence or checkpoint immutability.
