"""Real directed adapter and solver; synthetic review correlation only.

Actual manual SQL review/settlement/route/restore authority is covered by the
controller's integrated consumer, not claimed by this standalone fixture.
"""
from dataclasses import replace
import json

import pytest

from app.domain.world_review import RevisionIdentity, WorldReviewReceipt, world_digest, digest_text
from app.services.ure_contest_adapter import build_contest_candidate, CohortBinding
from app.services.ure_cohort_initialization import (
    CohortReviewPlan, BandInput, CohortLedger, prepare_cohort_record,
    install_cohort_record, _ledger_state, cohort_ledger,
)
from app.schemas import StateDelta
from app.services.state_transition import StateTransitionService
from test_objective_resolution import check_config
from app.services.ure_contest_audit_evidence import (
    MAX_CONTEST_AUDIT_BYTES, ContestAuditEvidenceError, encode_contest_audit,
    verify_contest_audit, _canonical, _hash, _DOMAIN,
)
from test_ure_contest_adapter import setup

SCOPE = ("saved", "audit-synthetic")
ACTION = "turn-1-rule-contest"


def fixture(*, group=False, multi=False, cohort=False):
    world, state, binding, request, proposal = setup(group=group, multi=multi)
    if group:
        next(c for c in world.world_bible.characters if c.id == "rival").faction_ids = ["guild"]
    if cohort:
        assert group and not multi
        world.world_bible.mechanics["actions"]["meet_member"] = {
            "label": "Meet member", "minutes": 1,
            "objective_check": check_config(formula_version=2, probability_exponent=1, difficulty=0),
        }
        plan = CohortReviewPlan(version=1, cohort_id="harbor-group", attribute_id="aptitude",
            template_ref="synthetic-student", promotion_rule_id="meet_member", location_id="harbor",
            promotion_limit=2, bands=[BandInput(tick=40, count=1), BandInput(tick=55, count=9998)])
        record = prepare_cohort_record(world, plan, "synthetic source")
        install_cohort_record(world, record)
        state.entity_states = [_ledger_state(CohortLedger(version=1, distribution_digest=record.distribution_digest))]
        transition = StateTransitionService.apply_with_outcome(
            world, state, StateDelta(time_advance_minutes=0, rule_actions=[
                {"action_id": "meet_member", "summary": "Meet member"}]),
            1, player_action="Meet member", replay_scope=SCOPE)
        assert transition.status == "accepted", transition.warnings
        state = transition.state
        assert len(cohort_ledger(world, state).members) == 1
        binding = replace(binding, target=replace(binding.target, cohort=CohortBinding(
            plan.cohort_id, record.distribution_digest, "reviewed-cohort-deployment", "craft", 10000)))
    keys = sorted({k for side in (binding.actor, binding.target)
                   for k in (side.credits, *(k for ch in side.channels
                                             for k in (ch.progress, ch.protection, ch.carry)))})
    world.world_bible.mechanics["actions"]["contest"]["directed_contest"] = {
        "version": 1, "counter_keys": keys}
    occurrence = f"turn-{state.turn_index + 1}-rule-contest"
    request = request.model_copy(update={"action_id": occurrence, "expected_turn_index": state.turn_index})
    proposal = proposal.model_copy(update={"action_id": occurrence})
    # No permission is conferred by this synthetic typed receipt. It tests
    # the codec's correlation against an independently passed typed input.
    rev = RevisionIdentity(revision_id="1"*32, number=1, origin="compile",
                           world_sha256="a"*64, source_sha256=digest_text("synthetic source"),
                           input_sha256="c"*64, source_name="synthetic")
    final = rev.model_copy(update={"revision_id": "2"*32,
                                    "parent_revision_id": rev.revision_id,
                                    "number": 2, "origin": "manual_edit",
                                    "world_sha256": world_digest(world)})
    receipt = WorldReviewReceipt(draft_id="3"*32, confirmed_revision_id=final.revision_id,
                                 history=(rev, final))
    candidate = build_contest_candidate(world, state, binding, request, proposal,
                                        scope=SCOPE, attempt_id=occurrence)
    detached = state.model_copy(deep=True)
    for write in candidate.writes:
        detached.entity_attributes[write.entity_key][write.attribute] = write.after
    return world, state, binding, request, proposal, receipt, candidate, detached


def encode(args, **updates):
    world, state, binding, request, proposal, receipt, candidate, detached = args
    kwargs = dict(receipt=receipt, scope=SCOPE, candidate=candidate,
                  candidate_state=detached, consumed_minutes=candidate.result.minutes)
    kwargs.update(updates)
    return encode_contest_audit(world, state, binding, request, proposal, **kwargs)


def verify(args, payload, **updates):
    kwargs = dict(receipt=args[5], session_id=SCOPE[1], turn_index=args[3].expected_turn_index + 1,
                  action_id=args[3].action_id, expected_commitment=args[6].commitment())
    kwargs.update(updates)
    return verify_contest_audit(args[0], payload, **kwargs)


@pytest.mark.parametrize("group,multi", [(False, True), (True, False)])
def test_real_historical_replay_without_original_live_state(group, multi):
    args = fixture(group=group, multi=multi)
    world, state, binding, request, proposal, receipt, candidate, detached = args
    before = state.model_dump(mode="json")
    payload = encode(args)
    assert state.model_dump(mode="json") == before
    assert candidate.result.minutes == 2
    assert candidate.result.actor_after.credits == 8
    assert candidate.result.target_after.credits == 8
    assert len(payload.encode("utf-8")) <= MAX_CONTEST_AUDIT_BYTES
    # Ordinary continuation changes historical attributes and membership.
    state.entity_attributes.clear()
    state.faction_states.clear()
    replayed = verify_contest_audit(world, payload, receipt=receipt,
                                    session_id=SCOPE[1], turn_index=1, action_id=ACTION,
                                    expected_commitment=candidate.commitment())
    assert replayed.candidate == candidate
    assert replayed.writes == candidate.writes
    assert replayed.before_attributes[binding.actor.entity_key] == before["entity_attributes"][binding.actor.entity_key]
    assert replayed.after_attributes[binding.target.entity_key] == detached.entity_attributes[binding.target.entity_key]
    assert replayed.replay_inputs.original_state.model_dump(mode="json") == before
    assert replayed.replay_inputs.binding == binding


@pytest.mark.parametrize("fault", ["version", "unknown", "missing", "binding_extra",
                                   "result", "write_type", "snapshot", "review"])
def test_rehashed_corrupt_record_still_rejects(fault):
    args = fixture()
    raw = json.loads(encode(args))
    body = raw["body"]
    if fault == "version":
        body["version"] = True
    elif fault == "unknown":
        body["unexpected"] = "private-marker"
    elif fault == "missing":
        del body["proposal"]
    elif fault == "binding_extra":
        body["binding"]["actor"]["unknown"] = "private-marker"
    elif fault == "result":
        body["result"]["candidate"]["result"]["minutes"] += 1
    elif fault == "write_type":
        body["result"]["candidate"]["writes"][0]["before"] = False
    elif fault == "snapshot":
        body["snapshot"]["entity_attributes"]["character:lyra"]["contest_credits"] = 9
    else:
        body["review"]["source_digest"] = "private-marker"
    raw["digest"] = _hash([_DOMAIN, body])
    with pytest.raises(ContestAuditEvidenceError) as error:
        verify(args, _canonical(raw))
    assert "private-marker" not in str(error.value)


def test_row_identity_receipt_and_capacity_rejection():
    args = fixture()
    payload = encode(args)
    for override in ({"session_id": "other"}, {"turn_index": 2}, {"action_id": "other"},
                     {"receipt": None}, {"expected_commitment": "0"*64}):
        with pytest.raises(ContestAuditEvidenceError):
            verify(args, payload, **override)
    for corrupt in (payload + " ", payload.replace('"version":1', '"version":1,"version":1', 1),
                    '{"body":' + "9"*257 + '}', "x"*(MAX_CONTEST_AUDIT_BYTES+1)):
        with pytest.raises(ContestAuditEvidenceError):
            verify(args, corrupt)


def test_capture_rejects_wrong_detached_settlement_and_candidate():
    args = fixture()
    detached = args[-1].model_copy(deep=True)
    detached.entity_attributes["character:lyra"]["contest_credits"] += 1
    for override in ({"candidate_state": detached}, {"consumed_minutes": 1},
                     {"candidate": replace(args[6], writes=())},
                     {"scope": ("ephemeral", "ephemeral")}):
        with pytest.raises(ContestAuditEvidenceError):
            encode(args, **override)


def test_actual_cohort_replay_retains_promotion_and_histogram_remainder():
    args = fixture(group=True, cohort=True)
    world, state, binding, request, proposal, receipt, candidate, detached = args
    ledger = cohort_ledger(world, state)
    assert ledger is not None and len(ledger.members) == 1
    spans = candidate.result.before.target.population
    assert sum(p.count for p in spans if not p.named) == 9998
    assert sum(p.count for p in spans) == 9999
    payload = encode(args)
    state.entity_states.clear()
    state.events.clear()
    result = verify(args, payload)
    assert result.candidate == candidate
    assert cohort_ledger(world, result.replay_inputs.original_state) == ledger
    assert result.original_turn_index == 1 and result.turn_index == 2


def test_capture_capacity_and_exact_non_js_integer():
    args = fixture()
    state, detached = args[1], args[-1]
    state.model_usage_total_calls = detached.model_usage_total_calls = 2**53 + 1
    payload = encode(args)
    assert verify(args, payload).replay_inputs.original_state.model_usage_total_calls == 2**53 + 1
    state.flags["private"] = detached.flags["private"] = "x" * MAX_CONTEST_AUDIT_BYTES
    with pytest.raises(ContestAuditEvidenceError, match="byte limit"):
        encode(args)
