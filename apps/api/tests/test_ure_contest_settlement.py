"""Actual U05 adapter/F2 context with strict detached settlement and replay."""
from copy import deepcopy
from dataclasses import replace

import pytest

from app.services.rule_engine import RuleError
from app.services.ure_contest_settlement import settle_reviewed_contest, verify_reviewed_contest
from app.services.ure_contest_adapter import CohortBinding
from app.services.ure_contest_channels import RATE_SCALE
from app.services.ure_cohort_initialization import (
    BandInput, CohortReviewPlan, CohortLedger, prepare_cohort_record,
    install_cohort_record, _ledger_state, cohort_ledger,
)
from test_ure_contest_adapter import setup
from test_objective_resolution import check_config

SCOPE = ("saved", "synthetic-settlement")


def reserve(args):
    world, state, binding, request, proposal = args
    keys = {side.credits for side in (binding.actor, binding.target)}
    for side in (binding.actor, binding.target):
        for ch in side.channels:
            keys.update((ch.progress, ch.protection, ch.carry))
    world.world_bible.mechanics["actions"][binding.rule_id]["directed_contest"] = {
        "version": 1, "counter_keys": sorted(keys)}
    return attempt(world, state, binding, request, proposal)


def attempt(world, state, binding, request, proposal):
    identity = f"turn-{state.turn_index + 1}-rule-{binding.rule_id}"
    return (world, state, binding,
            request.model_copy(update={"action_id": identity, "expected_turn_index": state.turn_index}),
            proposal.model_copy(update={"action_id": identity}))


def settle(args, **kwargs):
    return settle_reviewed_contest(*args, scope=kwargs.pop("scope", SCOPE), **kwargs)


def verify(candidate, detached, args, **kwargs):
    return verify_reviewed_contest(candidate, detached, *args,
                                   scope=kwargs.pop("scope", SCOPE), **kwargs)


@pytest.mark.parametrize("group", [False, True])
def test_actual_both_side_settlement_and_full_snapshot_recompute(group):
    args = reserve(setup(group=group, multi=True))
    world, original, binding, _, _ = args
    before = original.model_dump(mode="json")
    detached, candidate = settle(args)
    assert candidate.result.minutes == 2
    assert len(candidate.writes) == 14
    expected = deepcopy(before)
    for side in (binding.actor, binding.target):
        values = expected["entity_attributes"][side.entity_key]
        values[side.credits] -= 2
        for ch in side.channels:
            values[ch.progress] += 110
    assert detached.model_dump(mode="json") == expected
    assert original.model_dump(mode="json") == before
    assert verify(candidate, detached, args) == (detached, candidate)
    # Returned candidate is independent of trusted original object.
    detached.entity_attributes[binding.actor.entity_key]["contest_credits"] = 0
    assert original.model_dump(mode="json") == before


@pytest.mark.parametrize("fault", ["write", "missing", "duplicate", "receipt",
    "other_actor", "unreserved", "clock", "turn", "flag", "scope", "original"])
def test_f3_recompute_rejects_tampered_candidate_or_state(fault):
    args = reserve(setup())
    world, original, binding, request, proposal = args
    detached, candidate = settle(args)
    before = original.model_dump(mode="json")
    if fault == "write":
        w = candidate.writes[0]
        candidate = replace(candidate, writes=(replace(w, after=0), *candidate.writes[1:]))
    elif fault == "missing":
        candidate = replace(candidate, writes=candidate.writes[1:])
    elif fault == "duplicate":
        candidate = replace(candidate, writes=(*candidate.writes, candidate.writes[0]))
    elif fault == "receipt":
        candidate = replace(candidate, result=replace(candidate.result, minutes=1))
    elif fault == "other_actor":
        detached.entity_attributes["faction:guild"]["contest_credits"] -= 1
    elif fault == "unreserved":
        detached.entity_attributes[binding.actor.entity_key]["aptitude"] += 1
    elif fault == "clock":
        detached.minute_of_day += 1
    elif fault == "turn":
        detached.turn_index += 1
    elif fault == "flag":
        detached.flags["invented"] = "unauthorized"
    elif fault == "scope":
        with pytest.raises(ValueError):
            verify(candidate, detached, args, scope=("saved", "another-save"))
        return
    else:
        changed = original.model_copy(deep=True)
        changed.entity_attributes[binding.target.entity_key]["contest_credits"] -= 1
        args = (world, changed, binding, request, proposal)
    with pytest.raises(ValueError):
        verify(candidate, detached, args)
    assert original.model_dump(mode="json") == before


@pytest.mark.parametrize("fault", ["unreserved", "extra_key", "missing_key",
    "missing_counter", "boolean_counter", "wrong_attempt", "parameter",
    "zero_interval", "disengage", "terminal", "wrong_location"])
def test_reject_invalid_reservation_inputs_and_unexecuted_stage(fault):
    args = reserve(setup())
    world, state, binding, request, proposal = args
    raw = world.world_bible.mechanics["actions"]["contest"]
    scope, disengage = SCOPE, False
    if fault == "unreserved":
        del raw["directed_contest"]
    elif fault == "extra_key":
        raw["directed_contest"]["counter_keys"].append("energy")
    elif fault == "missing_key":
        raw["directed_contest"]["counter_keys"].remove("craft_carry")
    elif fault == "missing_counter":
        del state.entity_attributes[binding.target.entity_key]["craft_carry"]
    elif fault == "boolean_counter":
        state.entity_attributes[binding.target.entity_key]["contest_credits"] = True
    elif fault == "wrong_attempt":
        request = request.model_copy(update={"action_id": "other-attempt"})
        proposal = proposal.model_copy(update={"action_id": request.action_id})
    elif fault == "parameter":
        from app.domain.actions import ActionParameter, RuleActionPayload
        proposal = proposal.model_copy(update={"payload": RuleActionPayload(
            rule_id="contest", parameters=[ActionParameter(key="disengage", value=True)])})
    elif fault == "zero_interval":
        for side in (binding.actor, binding.target):
            state.entity_attributes[side.entity_key]["craft_immune"] = True
    elif fault == "disengage":
        disengage = True
    elif fault == "terminal":
        state.entity_attributes[binding.actor.entity_key]["craft_progress"] = 1000
    else:
        state.current_location_id = "archive"
    before = state.model_dump(mode="json")
    with pytest.raises(ValueError):
        settle((world, state, binding, request, proposal), scope=scope, disengage=disengage)
    assert state.model_dump(mode="json") == before


def test_the_pure_engine_accepts_a_trusted_ephemeral_scope():
    """The pure solver supports a trusted stateless scope (P0-2), no audit claim."""
    world, state, binding, request, proposal = reserve(setup())
    detached, candidate = settle((world, state, binding, request, proposal),
                                 scope=("ephemeral", "ephemeral"))
    assert candidate.result.minutes > 0
    assert detached.entity_attributes[binding.actor.entity_key]["contest_credits"] != \
        state.entity_attributes[binding.actor.entity_key]["contest_credits"]


def test_bounded_importance_and_two_stage_continuation_without_reset():
    from app.domain.actions import ActionParameter, RuleActionPayload
    world, original, binding, request, proposal = reserve(setup())
    original.entity_attributes[binding.target.entity_key]["craft_received"] = 1
    plain = (world, original, binding, request, proposal)
    normalized = proposal.model_copy(update={"payload": RuleActionPayload(
        rule_id="contest", parameters=[ActionParameter(key="importance", value=3)])})
    first, receipt = settle((world, original, binding, request, normalized))
    assert (first, receipt) == settle(plain)
    assert first.entity_attributes[binding.actor.entity_key]["craft_carry"] == 11 * RATE_SCALE // 1000
    assert first.turn_index == original.turn_index
    assert first.minute_of_day == original.minute_of_day
    # Simulate only the trusted consumer's next committed interval. This is
    # detached continuation evidence, not an accepted API/save transition.
    next_state = first.model_copy(deep=True)
    next_state.turn_index += 1
    next_state.minute_of_day += receipt.result.minutes
    next_args = attempt(world, next_state, binding, request, proposal)
    second, next_receipt = settle(next_args)
    assert second.entity_attributes[binding.actor.entity_key]["craft_carry"] == 22 * RATE_SCALE // 1000
    assert second.entity_attributes[binding.actor.entity_key]["contest_credits"] == 6
    assert second.entity_attributes[binding.target.entity_key]["craft_progress"] == 220
    assert next_receipt.identity.attempt_id != receipt.identity.attempt_id
    assert verify(next_receipt, second, next_args) == (second, next_receipt)
    with pytest.raises(RuleError):
        verify(receipt, first, next_args)


def test_real_u03_cohort_remainder_is_read_only_during_settlement():
    world, state, binding, request, proposal = setup(group=True)
    world.world_bible.characters[1].faction_ids = ["guild"]
    world.world_bible.mechanics["actions"]["meet_member"] = {
        "label": "Meet member", "minutes": 1,
        "objective_check": check_config(formula_version=2, probability_exponent=1, difficulty=0)}
    plan = CohortReviewPlan(version=1, cohort_id="harbor-group", attribute_id="aptitude",
        template_ref="synthetic-student", promotion_rule_id="meet_member", location_id="harbor",
        promotion_limit=2, bands=[BandInput(tick=40, count=1), BandInput(tick=55, count=9999)])
    # Reserve before preparing actual U03 record, not after reviewing it.
    world, state, binding, request, proposal = reserve((world, state, binding, request, proposal))
    record = prepare_cohort_record(world, plan, "synthetic source")
    install_cohort_record(world, record)
    state.entity_states = [_ledger_state(CohortLedger(version=1,
        distribution_digest=record.distribution_digest))]
    from app.schemas import StateDelta
    from app.services.state_transition import StateTransitionService
    outcome = StateTransitionService.apply_with_outcome(
        world, state, StateDelta(time_advance_minutes=0, rule_actions=[
            {"action_id": "meet_member", "summary": "Meet member"}]), 1,
        player_action="Meet member", replay_scope=SCOPE)
    assert outcome.status == "accepted", outcome.warnings
    state = outcome.state
    ledger = cohort_ledger(world, state)
    assert len(ledger.members) == 1
    cohort = CohortBinding(plan.cohort_id, record.distribution_digest,
        "reviewed-cohort-deployment", "craft", 10000)
    binding = replace(binding, target=replace(binding.target, cohort=cohort))
    args = attempt(world, state, binding, request, proposal)
    detached, candidate = settle(args)
    spans = candidate.result.before.target.population
    assert sum(p.count for p in spans) == 10000
    assert sum(p.count for p in spans if not p.named) == 9999
    assert cohort_ledger(world, detached) == ledger
    assert detached.entity_states == state.entity_states and detached.events == state.events
    assert detached.entity_attributes["character:rival"] == state.entity_attributes["character:rival"]
    assert {w.entity_key for w in candidate.writes} == {"character:lyra", "faction:guild"}
    assert verify(candidate, detached, args) == (detached, candidate)
