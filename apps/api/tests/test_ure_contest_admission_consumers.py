"""Real reviewed admission consumers; no fabricated saved rows or settlement mocks."""
from copy import deepcopy

import pytest

from app.repositories.contest_audits import read_contest_audit
from app.repositories.sessions import get_session
from app.schemas import WorldDefinition, WorldState, RuleActionProposal
from app.services.action_preconditions import build_action_validation_context
from app.services.structured_actions import action_options
from app.services.ure_contest_channels import RATE_SCALE
from app.services.ure_contest_disengagement import read_closure
from app.services.ure_contest_public_runtime import (
    bind_public_contest, build_directed_action_pair, probe_contest_option,
)
from app.services.ure_contest_settlement import settle_reviewed_contest, verify_reviewed_contest
from test_local_npc_behavior import offline
from test_ure_contest_api_integration import (
    client, RULE, LABEL, REJECTED_TURN, accepted_stage, clock, confirm,
    db_snapshot, edit_plan, ok, options, reject, review_draft, reviewed_session,
    saved_turn,
)
from test_ure_contest_disengagement import exit_option

GATE = "readiness"
GATE_THRESHOLD = 8000
GATE_CLOSED_VALUE = 7000


def draft_with_gate(client, monkeypatch):
    draft, proposed, config, mock = review_draft(client, monkeypatch)
    mechanics = proposed["world_bible"]["mechanics"]
    mechanics["attributes"][GATE]["default"] = GATE_CLOSED_VALUE
    rules = mechanics["actions"]
    rules[RULE]["conditions"] = [
        dict(role="actor", attribute=GATE, op="gte", value=GATE_THRESHOLD),
        dict(role="target", attribute="contest_credits", op="gte", value=1),
    ]
    # Use the existing, F8-admitted layered-condition transition contract.
    # The real ordinary v2 actions change a current condition attribute by
    # bounded integer deltas; no test-only permission setter or direct SQL.
    for key, label, delta in (("open_gate", "恢复专注", 1000),
                              ("close_gate", "消耗专注", -1000)):
        rule = deepcopy(rules["rest"])
        rule["label"] = label
        rule["success_effects"] = [dict(attribute=GATE, op="add", value=delta)]
        rules[key] = rule
    return draft, proposed, config, mock


def reviewed_gate_session(client, monkeypatch):
    before = db_snapshot()
    draft, proposed, config, mock = draft_with_gate(client, monkeypatch)
    pending = ok(edit_plan(client, draft, proposed,
        contest_plan={"version": 1, "config": config, "deployment": None}))
    assert pending["revision"]["origin"] == "manual_edit"
    assert db_snapshot() == before
    sid = ok(confirm(client, pending))["session_id"]
    receipt = ok(client.get(f"/api/sessions/{sid}/world-review"))
    assert receipt["status"] == "user_confirmed"
    assert receipt["review"]["confirmed_revision_id"] == pending["revision"]["revision_id"]
    detail = ok(client.get(f"/api/sessions/{sid}"))
    assert detail["turn_count"] == 0
    assert detail["world_state"]["entity_attributes"]["character:lyra"][GATE] == GATE_CLOSED_VALUE
    return sid, detail, config, mock


def pool(client, sid):
    before = db_snapshot()
    result = ok(client.get(f"/api/sessions/{sid}/action-options"))
    assert db_snapshot() == before
    return result


def selection_for(client, sid, key):
    selection, = [o["selection"] for o in pool(client, sid)["options"]
                  if o["selection"]["action_id"] == key]
    return selection


def assert_denied(client, sid, *, old_selection=None):
    detail = ok(client.get(f"/api/sessions/{sid}"))
    revision = detail["turn_count"]
    before = db_snapshot()
    assert RULE not in {o["selection"]["action_id"] for o in pool(client, sid)["options"]}
    # A current-revision manufactured selection cannot supply permission.
    forged = dict(action_id=RULE, revision=revision, option_id="0" * 64)
    reject(saved_turn(client, sid, forged, f"forged-{revision}"), code="invalid_action_option")
    reject(client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": LABEL, "request_id": f"text-{revision}"}), detail=REJECTED_TURN)
    if old_selection is not None:
        reject(saved_turn(client, sid, old_selection, f"stale-{revision}"),
               code="invalid_action_option")
        # Even rewriting the revision of a formerly issued option is not authority.
        reject(saved_turn(client, sid, dict(old_selection, revision=revision),
                          f"retarget-{revision}"), code="invalid_action_option")
    assert ok(client.get(f"/api/sessions/{sid}")) == detail
    assert read_contest_audit(sid, revision + 1) is None
    assert db_snapshot() == before


def ordinary_gate(client, sid, state, key, expected, request_id):
    result = ok(saved_turn(client, sid, selection_for(client, sid, key), request_id))
    after = result["world_state"]
    attrs = deepcopy(state["entity_attributes"])
    attrs["character:lyra"][GATE] = expected
    assert after["entity_attributes"] == attrs
    assert after["turn_index"] == state["turn_index"] + 1
    assert clock(after) == clock(state) + 1
    assert read_contest_audit(sid, after["turn_index"]) is None
    return after


def test_real_gate_reopens_and_closes_preserving_history_and_independent_exit(client, monkeypatch):
    sid, detail, config, mock = reviewed_gate_session(client, monkeypatch)
    original = detail["world_state"]
    assert_denied(client, sid)
    assert not exit_option(client, sid)
    opened = ordinary_gate(client, sid, original, "open_gate", GATE_THRESHOLD, "permit")
    first, proof = accepted_stage(client, sid, config, options(client, sid), "positive",
        opened, minutes=2, outcome="ongoing", progress=(111, 111),
        carry=(RATE_SCALE // 10, RATE_SCALE // 10))
    assert proof.replay_inputs.original_state.entity_attributes["character:lyra"][GATE] == GATE_THRESHOLD
    stale = options(client, sid, audit=proof)
    closed = ordinary_gate(client, sid, first, "close_gate", GATE_CLOSED_VALUE, "revoke")
    assert_denied(client, sid, old_selection=stale)
    assert read_contest_audit(sid, first["turn_index"]) == proof
    # Open and close again through ordinary authorized turns, not SQL edits.
    reopened = ordinary_gate(client, sid, closed, "open_gate", GATE_THRESHOLD, "permit-again")
    assert options(client, sid)["revision"] == reopened["turn_index"]
    closed_again = ordinary_gate(client, sid, reopened, "close_gate", GATE_CLOSED_VALUE, "revoke-again")
    assert_denied(client, sid)
    withdrawal, = exit_option(client, sid)
    assert withdrawal["minutes"] == 0
    response = saved_turn(client, sid, withdrawal["selection"], "lawful-withdrawal")
    final = ok(response)["world_state"]
    assert final["turn_index"] == closed_again["turn_index"] + 1
    assert clock(final) == clock(closed_again)
    assert final["entity_attributes"] == closed_again["entity_attributes"]
    assert final["model_usage_total_calls"] == closed_again["model_usage_total_calls"]
    exit_proof = read_contest_audit(sid, final["turn_index"])
    assert exit_proof.outcome == "disengaged" and exit_proof.minutes == 0
    assert exit_proof.replay_inputs.disengage is True
    assert exit_proof.replay_inputs.original_state.entity_attributes["character:lyra"][GATE] is False
    assert all(w.before == w.after for w in exit_proof.writes)
    assert read_closure(WorldDefinition.model_validate(detail["world"]),
                        WorldState.model_validate(final)) is not None
    assert read_contest_audit(sid, first["turn_index"]) == proof
    assert not exit_option(client, sid)
    assert_denied(client, sid)
    assert len(mock.calls) == 1


@pytest.mark.parametrize("fault", ["missing", "invalid", "false"])
def test_actual_detached_validator_denies_bad_gate_without_persisting_invalid_state(client, monkeypatch, fault):
    sid, detail, _, _ = reviewed_gate_session(client, monkeypatch)
    ordinary_gate(client, sid, detail["world_state"], "open_gate", True, "permit")
    saved = get_session(sid)
    world, state, receipt = saved["world"], saved["world_state"], saved["world_review"]
    scope = ("saved", sid)
    option_scope = (*scope, saved["database_generation"])
    binding = bind_public_contest(world, state, receipt, scope, RULE)
    legacy = RuleActionProposal(action_id=RULE, summary=LABEL, importance=2,
        target_entity_id=binding.target.entity_key, location_id=binding.location_id)
    request, proposal = build_directed_action_pair(
        world, state, binding, legacy, build_action_validation_context(world, state))
    candidate_state, candidate = settle_reviewed_contest(
        world, state, binding, request, proposal, scope=scope)
    assert candidate.result.minutes == 2
    assert probe_contest_option(world, state, receipt, option_scope, RULE) == binding.target.entity_key
    before = db_snapshot()
    # Only a detached copy at the actual validator boundary is malformed.
    # Current reviewed saves materialize all attributes: no public API accepts
    # an arbitrary replacement saved snapshot, and no invalid row is inserted.
    bad = state.model_copy(deep=True)
    attrs = bad.entity_attributes[binding.actor.entity_key]
    if fault == "missing":
        del attrs[GATE]
    elif fault == "invalid":
        attrs[GATE] = "invalid"
    else:
        attrs[GATE] = GATE_CLOSED_VALUE
    bad_before = bad.model_dump(mode="python")
    assert probe_contest_option(world, bad, receipt, option_scope, RULE) is None
    assert RULE not in {o.selection.action_id for o in
                        action_options(world, bad, option_scope, contest_review=receipt)}
    with pytest.raises(ValueError):
        settle_reviewed_contest(world, bad, binding, request, proposal, scope=scope)
    with pytest.raises(ValueError):
        verify_reviewed_contest(candidate, candidate_state, world, bad, binding,
                                request, proposal, scope=scope)
    assert bad.model_dump(mode="python") == bad_before
    assert get_session(sid)["world_state"] == state
    assert db_snapshot() == before


@pytest.mark.parametrize("fault", ["unknown_attribute", "invalid_value", "ordered_label"])
def test_f5_rejects_invalid_reviewed_gate_definition(client, monkeypatch, fault):
    before = db_snapshot()
    draft, proposed, config, _ = draft_with_gate(client, monkeypatch)
    gate = proposed["world_bible"]["mechanics"]["actions"][RULE]["conditions"][0]
    if fault == "unknown_attribute":
        gate.update(attribute="absent_gate", op="ne")
    elif fault == "invalid_value":
        gate.update(value=True, op="ne")
    else:
        gate.update(attribute="gear_slot", op="gte", value="tool")
    response = edit_plan(client, draft, proposed,
        contest_plan={"version": 1, "config": config, "deployment": None})
    assert response.status_code == 409, response.text
    assert db_snapshot() == before


def test_real_no_condition_history_compatibility(client, monkeypatch):
    sid, detail, config, _ = reviewed_session(client, monkeypatch)
    assert not detail["world"]["world_bible"]["mechanics"]["actions"][RULE].get("conditions")
    first, proof = accepted_stage(client, sid, config, options(client, sid), "legacy-first",
        detail["world_state"], minutes=2, outcome="ongoing", progress=(111, 111),
        carry=(RATE_SCALE // 10, RATE_SCALE // 10))
    _, terminal = accepted_stage(client, sid, config, options(client, sid), "legacy-second",
        first, minutes=1, outcome="mutual_objective", progress=(150, 150), carry=(0, 0))
    assert read_contest_audit(sid, 1) == proof
    assert read_contest_audit(sid, 2) == terminal
