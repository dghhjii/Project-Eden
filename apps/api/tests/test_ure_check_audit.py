"""Private persisted evidence codec with real F3/U04/U02/U03, synthetic only."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json

import pytest

from app.compat.legacy_actions import adapt_rule_action_proposal
from app.domain.actions import ActionRequest
from app.domain.entities import EntityRef
from app.schemas import StateDelta, WorldDefinition
from app.services.action_preconditions import build_action_validation_context
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService, _safe_id
from app.services.ure_check_audit import (
    MAX_GRADED_AUDIT_BYTES, encode_graded_audit, verify_graded_audit, AuditEvidenceError,
)
from app.services.ure_check_settlement import settle_graded_action, graded_event_summary
from app.services.ure_cohort_initialization import (
    CohortReviewPlan, BandInput, CohortLedger, prepare_cohort_record,
    install_cohort_record, _ledger_state, cohort_ledger,
)
from test_ure_check_settlement import graded_world
from test_objective_resolution import check_config

SCOPE = ("saved", "synthetic-audit-save")


def actual_turn(world, state, rule_id):
    label = world.world_bible.mechanics["actions"][rule_id]["label"]
    delta = StateDelta(time_advance_minutes=0, rule_actions=[
        {"action_id": rule_id, "summary": label},
    ])
    result = StateTransitionService.apply_with_outcome(
        world, state, delta, state.turn_index + 1, player_action=label, replay_scope=SCOPE)
    assert result.status == "accepted", result.warnings
    event_id = f"turn-{state.turn_index + 1}-rule-{_safe_id(rule_id)}"[:96]
    assert any(e.id == event_id for e in result.state.events), result.warnings
    return result.state, delta.rule_actions[0]


def capture_inputs(world, state):
    later, legacy = actual_turn(world, state, "practice")
    loc = EntityRef(kind="location", id=state.current_location_id)
    request = ActionRequest(action_id=f"turn-{state.turn_index + 1}-rule-practice",
        intent=legacy.summary, actor_ref=EntityRef(kind="character", id="lyra"),
        requested_by="player", location_ref=loc, expected_turn_index=state.turn_index,
        rule_version=1)
    proposal = adapt_rule_action_proposal(legacy, request,
                         build_action_validation_context(world, state).entity_catalog)
    settled, receipt = settle_graded_action(world, state, request, proposal, scope=SCOPE)
    after = dict(settled.state.entities[request.actor_ref.storage_key].attributes)
    assert later.entity_attributes[request.actor_ref.storage_key] == after
    event = next(e for e in later.events if e.id == request.action_id)
    assert event.summary.endswith(graded_event_summary(receipt, settled.minutes))
    return request, proposal, receipt, after, settled.minutes, later


def capture(world, state):
    req, prop, receipt, after, minutes, later = capture_inputs(world, state)
    raw = encode_graded_audit(world, state, req, prop, scope=SCOPE,
                              receipt=receipt, after_attributes=after, consumed_minutes=minutes)
    return raw, req, receipt, after, minutes, later


def verify(world, raw, *, turn_index=1, action_id="turn-1-rule-practice",
           commitment=None, session_id=SCOPE[1]):
    return verify_graded_audit(world, raw, session_id=session_id, turn_index=turn_index,
                               action_id=action_id, expected_receipt_commitment=commitment)


@pytest.mark.parametrize("mode", ["deterministic", "stochastic"])
def test_actual_f3_receipt_roundtrip_after_later_action(tmp_path, mode):
    world = graded_world(mode=mode)
    state = create_initial_world_state(world)
    # Not a mechanical dependency; this private material must not be archived.
    state.flags["unrelated"] = "synthetic-secret-not-in-audit"
    before = deepcopy(state.entity_attributes["character:lyra"])
    raw, req, receipt, after, minutes, later = capture(world, state)
    assert state.turn_index == 0 and state.entity_attributes["character:lyra"] == before
    assert "synthetic-secret-not-in-audit" not in raw
    assert json.loads(raw)["body"]["snapshot"]["entity_attributes"] == {"character:lyra": before}
    assert "world_bible" not in json.loads(raw)["body"]
    assert (receipt.receipt.sample is not None) == (mode == "stochastic")
    subsequent, _ = actual_turn(world, later, "rest")
    assert subsequent.turn_index == 2
    # Codec-only persistence simulation: reload immutable world and private
    # evidence from bytes, no original state or receipt supplied to verifier.
    # Controller owns actual session_turns/restart/backup transaction tests.
    (tmp_path / "world.json").write_text(world.model_dump_json(), encoding="utf-8")
    (tmp_path / "audit.json").write_text(raw, encoding="ascii")
    anchor = receipt.commitment
    expected = json.loads(raw)["body"]["result"]["receipt"]
    del world, state, later, subsequent, receipt, raw
    restored_world = WorldDefinition.model_validate_json((tmp_path / "world.json").read_text(encoding="utf-8"))
    result = verify(restored_world, (tmp_path / "audit.json").read_text(encoding="ascii"), commitment=anchor)
    assert result.before_attributes == before and result.after_attributes == after
    assert result.minutes == minutes and result.action_id == req.action_id
    assert result.original_turn_index == 0 and result.turn_index == 1
    assert result.receipt.commitment == anchor
    assert result.grade == expected["receipt"]["grade"]
    assert result.receipt.receipt.identity_digest == expected["receipt"]["identity_digest"]


def test_exact_large_integer_probability_and_draw_roundtrip():
    world = graded_world(partial=123456789, success=987654321, mode="stochastic")
    world.world_bible.mechanics["actions"]["practice"]["objective_check"]["probability_exponent"] = 4
    state = create_initial_world_state(world)
    raw, _, receipt, _, _, _ = capture(world, state)
    sample = receipt.receipt.sample
    assert sample is not None and sample.denominator > 2**53
    stored = json.loads(raw)["body"]["result"]["receipt"]["receipt"]["sample"]
    assert type(stored["denominator"]) is int and stored["denominator"] == sample.denominator
    assert stored["draw"] == sample.draw
    assert verify(world, raw, commitment=receipt.commitment).receipt == receipt


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def rechecksum(document):
    # Deliberately allow an adversary to recompute the unkeyed checksum.
    # The real solver and trusted row anchor must still reject inconsistent data.
    document["digest"] = sha256(canonical(["eden/ure2/graded-audit-v1", document["body"]]).encode("ascii")).hexdigest()
    return canonical(document)


@pytest.mark.parametrize("fault", ["receipt", "cost", "minutes", "grade", "input", "action",
                                   "version", "formula", "missing", "extra", "float_integer"])
def test_tampered_payload_rejected_even_with_recomputed_checksum(fault):
    world = graded_world(mode="stochastic")
    raw, _, receipt, _, _, _ = capture(world, create_initial_world_state(world))
    doc = json.loads(raw)
    body = doc["body"]
    if fault == "receipt":
        body["result"]["receipt"]["version"] = 999
    elif fault == "cost":
        body["result"]["after_attributes"]["energy"] += 1
    elif fault == "minutes":
        body["result"]["minutes"] += 1
    elif fault == "grade":
        body["result"]["outcome"] = "forged"
    elif fault == "input":
        body["snapshot"]["entity_attributes"]["character:lyra"]["aptitude"] += 1
    elif fault == "action":
        body["request"]["action_id"] = "other-attempt"
    elif fault == "version":
        body["version"] = 2
    elif fault == "formula":
        body["formula_version"] = True
    elif fault == "missing":
        del body["snapshot"]["minute_of_day"]
    elif fault == "extra":
        body["snapshot"]["flags"] = {}
    else:
        body["result"]["minutes"] = float(body["result"]["minutes"])
    with pytest.raises(AuditEvidenceError):
        verify(world, rechecksum(doc), commitment=receipt.commitment)


def test_authoritative_row_and_world_binding_and_bad_encoding():
    world = graded_world()
    raw, _, receipt, _, _, _ = capture(world, create_initial_world_state(world))
    for overrides in ({"session_id": "different-save"}, {"turn_index": 2},
                      {"action_id": "turn-1-rule-other"}, {"commitment": "0"*64}):
        with pytest.raises(AuditEvidenceError):
            verify(world, raw, **overrides)
    changed = world.model_copy(deep=True)
    changed.world_bible.mechanics["actions"]["practice"]["objective_check"]["difficulty"] += 1
    with pytest.raises(AuditEvidenceError):
        verify(changed, raw)
    for damaged in (None, "", " " + raw, raw.replace('"digest":', '"digest":"bad","digest":', 1),
                    raw[:-1], "x" * (MAX_GRADED_AUDIT_BYTES + 1)):
        with pytest.raises(AuditEvidenceError):
            verify(world, damaged)
    doc = json.loads(raw)
    doc["body"]["result"]["minutes"] += 1
    with pytest.raises(AuditEvidenceError):
        verify(world, canonical(doc))


def test_capture_rejects_detached_receipt_or_unaccepted_after_values():
    world = graded_world()
    state = create_initial_world_state(world)
    req, prop, receipt, after, minutes, _ = capture_inputs(world, state)
    for forged, values, duration in (
        (replace(receipt, version=999), after, minutes),
        (receipt, {**after, "energy": after["energy"]+1}, minutes),
        (receipt, after, minutes+1),
    ):
        with pytest.raises(AuditEvidenceError):
            encode_graded_audit(world, state, req, prop, scope=SCOPE, receipt=forged,
                                 after_attributes=values, consumed_minutes=duration)
    with pytest.raises(AuditEvidenceError):
        encode_graded_audit(world, state, req, prop, scope=("ephemeral","ephemeral"),
            receipt=receipt, after_attributes=after, consumed_minutes=minutes)


def test_actual_prior_cohort_promotion_replay_dependencies_are_retained():
    world = graded_world(mode="stochastic")
    world.world_bible.mechanics["actions"]["meet_member"] = {
        "label":"Meet member","minutes":1,
        "objective_check":check_config(formula_version=2,probability_exponent=1,difficulty=0),
    }
    plan = CohortReviewPlan(version=1, cohort_id="audit-students", attribute_id="aptitude",
        template_ref="synthetic-student", promotion_rule_id="meet_member", location_id="harbor",
        promotion_limit=2, bands=[BandInput(tick=40,count=1), BandInput(tick=55,count=9)])
    record = prepare_cohort_record(world, plan, "synthetic review")
    install_cohort_record(world, record)
    state = create_initial_world_state(world)
    state.entity_states = [_ledger_state(CohortLedger(version=1,distribution_digest=record.distribution_digest))]
    promoted, _ = actual_turn(world, state, "meet_member")
    assert len(cohort_ledger(world, promoted).members) == 1
    raw, req, receipt, after, minutes, _ = capture(world, promoted)
    doc = json.loads(raw)
    assert len(doc["body"]["snapshot"]["entity_states"]) == 1
    assert [e["id"] for e in doc["body"]["snapshot"]["events"]] == ["turn-1-rule-meet_member"]
    result = verify(world, raw, turn_index=2, action_id=req.action_id, commitment=receipt.commitment)
    assert result.receipt == receipt and result.after_attributes == after and result.minutes == minutes
    doc["body"]["snapshot"]["events"] = []
    with pytest.raises(AuditEvidenceError):
        verify(world, rechecksum(doc), turn_index=2, action_id=req.action_id, commitment=receipt.commitment)
