"""U05 source projection ActionRule.conditions are hard member gates.

The contest reservation rule's own actor/target conditions are independent
from each named member's projection source rule conditions. Real F5 review,
saved F8 options, F2/F3 settlement and private historical replay only.
"""
from copy import deepcopy

import pytest

from app.repositories.contest_audits import read_contest_audit
from app.repositories.sessions import get_session
from app.schemas import RuleActionProposal
from app.services.action_preconditions import (
    build_action_validation_context,
    validate_action_preconditions,
)
from app.services.structured_actions import action_options
from app.services.ure_contest_public_runtime import (
    bind_public_contest,
    build_directed_action_pair,
    probe_contest_option,
)
from app.services.ure_contest_settlement import (
    settle_reviewed_contest,
    verify_reviewed_contest,
)
from app.services.ure_contest_channels import RATE_SCALE
from test_ure_contest_api_integration import (
    LABEL, REJECTED_TURN, REVIEW_REQUIRED, RULE, STALE_REVIEW,
    accepted_stage, client, db_snapshot, edit_plan, options, reject,
    review_draft, saved_turn,
)
from test_objective_resolution import make_opening
from test_world_review_lifecycle import confirm, ok


def configure_source_rules(proposed, config, *, actor_readiness=8000,
                           actor_gear="tool", target_focus=10000, credits=10):
    mechanics = proposed["world_bible"]["mechanics"]
    attrs = mechanics["attributes"]
    attrs["readiness"]["default"] = actor_readiness
    attrs["gear_slot"]["default"] = actor_gear
    attrs["focus"]["default"] = target_focus
    attrs["contest_credits"]["default"] = credits

    template = deepcopy(mechanics["actions"]["practice"])
    actor_source = deepcopy(template)
    actor_source.update({
        "label": "玩家成员能力来源",
        "minutes": 0,
        "success_effects": [],
        "failure_effects": [],
        "conditions": [
            {"role": "actor", "attribute": "readiness", "op": "gte", "value": 8000},
            {"role": "actor", "attribute": "gear_slot", "op": "eq", "value": "tool"},
        ],
    })
    target_source = deepcopy(template)
    target_source.update({
        "label": "对方成员能力来源",
        "minutes": 0,
        "success_effects": [],
        "failure_effects": [],
        "conditions": [
            {"role": "actor", "attribute": "focus", "op": "gte", "value": 10000},
        ],
    })
    mechanics["actions"]["actor_projection"] = actor_source
    mechanics["actions"]["target_projection"] = target_source
    config["actor"]["named"][0]["rates"][0]["projection_rule"] = "actor_projection"
    config["target"]["named"][0]["rates"][0]["projection_rule"] = "target_projection"

    # These are the separate contest-action hard gates. Both sides must have
    # an actual positive contest-credit balance, independently of projection
    # source conditions on the two named members.
    mechanics["actions"][RULE]["conditions"] = [
        {"role": "actor", "attribute": "contest_credits", "op": "gte", "value": 1},
        {"role": "target", "attribute": "contest_credits", "op": "gte", "value": 1},
    ]


def reviewed_source_session(client, monkeypatch, *, actor_readiness=8000,
                            actor_gear="tool", target_focus=10000, credits=10):
    before = db_snapshot()
    draft, proposed, config, mock = review_draft(client, monkeypatch)
    configure_source_rules(proposed, config, actor_readiness=actor_readiness,
                           actor_gear=actor_gear, target_focus=target_focus,
                           credits=credits)
    pending = ok(edit_plan(client, draft, proposed, contest_plan={
        "version": 1, "config": config, "deployment": None,
    }))
    assert pending["status"] == "pending_review"
    assert pending["revision"]["origin"] == "manual_edit"
    assert pending["revision"]["parent_revision_id"] == draft["revision"]["revision_id"]
    assert db_snapshot() == before
    reject(confirm(client, draft), detail=STALE_REVIEW)
    reject(client.post("/api/sessions", json={
        "world": pending["world"],
        "opening_turn": make_opening().model_dump(mode="json"),
    }), detail=REVIEW_REQUIRED)

    created = ok(confirm(client, pending))
    sid = created["session_id"]
    receipt = ok(client.get(f"/api/sessions/{sid}/world-review"))
    assert receipt["status"] == "user_confirmed"
    assert receipt["review"]["confirmed_revision_id"] == pending["revision"]["revision_id"]
    detail = ok(client.get(f"/api/sessions/{sid}"))
    assert detail["turn_count"] == detail["world_state"]["turn_index"] == 0
    assert read_contest_audit(sid, 1) is None
    assert len(mock.calls) == 1
    return sid, detail, config, mock


def runtime_inputs(sid, state=None):
    saved = get_session(sid)
    world = saved["world"]
    original = state if state is not None else saved["world_state"]
    receipt = saved["world_review"]
    scope = ("saved", sid)
    binding = bind_public_contest(world, original, receipt, scope, RULE)
    legacy = RuleActionProposal(
        action_id=RULE, summary=LABEL, importance=2,
        target_entity_id=binding.target.entity_key,
        location_id=binding.location_id,
    )
    context = build_action_validation_context(world, original)
    request, proposal = build_directed_action_pair(world, original, binding, legacy, context)
    return saved, world, original, receipt, binding, request, proposal, scope


def positive_snapshot(state):
    candidate = state.model_copy(deep=True)
    actor = candidate.entity_attributes["character:lyra"]
    target = candidate.entity_attributes["character:rival"]
    actor["readiness"] = 8000
    actor["gear_slot"] = "tool"
    target["focus"] = 10000
    actor["contest_credits"] = 10
    target["contest_credits"] = 10
    return candidate


def assert_no_f8_contest(client, sid, saved, world, state, receipt):
    scope = ("saved", sid)
    option_scope = (*scope, saved["database_generation"])
    before = db_snapshot()
    assert probe_contest_option(world, state, receipt, option_scope, RULE) is None
    pool = ok(client.get(f"/api/sessions/{sid}/action-options"))
    assert RULE not in {item["selection"]["action_id"] for item in pool["options"]}
    assert db_snapshot() == before
    forged = {"action_id": RULE, "revision": state.turn_index, "option_id": "0" * 64}
    reject(saved_turn(client, sid, forged, f"source-denied-{state.turn_index}"),
           code="invalid_action_option")
    assert db_snapshot() == before
    assert get_session(sid)["world_state"] == state
    assert read_contest_audit(sid, state.turn_index + 1) is None


@pytest.mark.parametrize(
    "case,actor_readiness,actor_gear,target_focus,credits",
    [
        ("actor-member-source-false", 7000, "tool", 10000, 10),
        ("target-member-source-false", 8000, "tool", 9000, 10),
        ("contest-rule-gate-false", 8000, "tool", 10000, 0),
    ],
)
def test_each_source_member_gate_is_independent_from_contest_rule_gate(
    client, monkeypatch, case, actor_readiness, actor_gear, target_focus, credits,
):
    sid, detail, _, _ = reviewed_source_session(
        client, monkeypatch, actor_readiness=actor_readiness,
        actor_gear=actor_gear, target_focus=target_focus, credits=credits,
    )
    saved, world, state, receipt, binding, request, proposal, scope = runtime_inputs(sid)
    contest_preconditions = validate_action_preconditions(
        build_action_validation_context(world, state), request, proposal)
    if case == "contest-rule-gate-false":
        assert not contest_preconditions.is_valid
        # Both member projection rules are independently true here.
        assert state.entity_attributes["character:lyra"]["readiness"] >= 8000
        assert state.entity_attributes["character:lyra"]["gear_slot"] == "tool"
        assert state.entity_attributes["character:rival"]["focus"] >= 10000
    else:
        # The contest reservation's own actor/target conditions pass. Only
        # the named member's own projection source condition is false.
        assert contest_preconditions.is_valid
        if case == "actor-member-source-false":
            assert state.entity_attributes["character:lyra"]["readiness"] < 8000
            assert state.entity_attributes["character:rival"]["focus"] >= 10000
        else:
            assert state.entity_attributes["character:lyra"]["readiness"] >= 8000
            assert state.entity_attributes["character:lyra"]["gear_slot"] == "tool"
            assert state.entity_attributes["character:rival"]["focus"] < 10000

    assert_no_f8_contest(client, sid, saved, world, state, receipt)
    before_db = db_snapshot()

    # A valid candidate from a fully eligible original snapshot is not
    # transferable to a snapshot whose member source condition (or contest
    # action gate) is false. Exercise the actual F2 settlement and F3 replay.
    eligible = positive_snapshot(state)
    eligible_state, candidate = settle_reviewed_contest(
        world, eligible, binding, request, proposal, scope=scope)
    assert verify_reviewed_contest(
        candidate, eligible_state, world, eligible, binding, request, proposal,
        scope=scope,
    ) == (eligible_state, candidate)
    unchanged = state.model_dump(mode="python")
    with pytest.raises(ValueError):
        settle_reviewed_contest(world, state, binding, request, proposal, scope=scope)
    with pytest.raises(ValueError):
        verify_reviewed_contest(
            candidate, eligible_state, world, state, binding, request, proposal,
            scope=scope,
        )
    assert state.model_dump(mode="python") == unchanged
    assert get_session(sid)["world_state"] == state
    assert db_snapshot() == before_db


@pytest.mark.parametrize(
    "member,attribute,kind",
    [
        ("character:lyra", "readiness", "missing"),
        ("character:lyra", "readiness", "invalid"),
        ("character:rival", "focus", "missing"),
        ("character:rival", "focus", "invalid"),
    ],
)
def test_missing_or_invalid_typed_member_source_values_fail_closed(
    client, monkeypatch, member, attribute, kind,
):
    sid, _, _, _ = reviewed_source_session(client, monkeypatch)
    saved, world, state, receipt, binding, request, proposal, scope = runtime_inputs(sid)
    bad = state.model_copy(deep=True)
    if kind == "missing":
        del bad.entity_attributes[member][attribute]
    else:
        bad.entity_attributes[member][attribute] = "invalid"
    before_bad = bad.model_dump(mode="python")
    before_db = db_snapshot()
    option_scope = (*scope, saved["database_generation"])

    # The public save is immutable through this validator boundary. Probe the
    # detached invalid snapshot only; never write malformed state to SQLite.
    assert probe_contest_option(world, bad, receipt, option_scope, RULE) is None
    pool = action_options(world, bad, option_scope, contest_review=receipt)
    assert RULE not in {item.selection.action_id for item in pool}

    eligible_state = positive_snapshot(state)
    eligible_state_after, candidate = settle_reviewed_contest(
        world, eligible_state, binding, request, proposal, scope=scope)
    with pytest.raises(ValueError):
        settle_reviewed_contest(world, bad, binding, request, proposal, scope=scope)
    with pytest.raises(ValueError):
        verify_reviewed_contest(
            candidate, eligible_state_after, world, bad, binding, request, proposal,
            scope=scope,
        )
    assert bad.model_dump(mode="python") == before_bad
    assert get_session(sid)["world_state"] == state
    assert db_snapshot() == before_db
    assert read_contest_audit(sid, 1) is None


@pytest.mark.parametrize("fault", ["unknown_attribute", "wrong_type", "out_of_range", "ordered_label"])
def test_f5_rejects_invalid_projection_source_condition_definitions(
    client, monkeypatch, fault,
):
    before = db_snapshot()
    draft, proposed, config, mock = review_draft(client, monkeypatch)
    configure_source_rules(proposed, config)
    actor = proposed["world_bible"]["mechanics"]["actions"]["actor_projection"]
    target = proposed["world_bible"]["mechanics"]["actions"]["target_projection"]
    if fault == "unknown_attribute":
        actor["conditions"][0]["attribute"] = "missing_source_attribute"
    elif fault == "wrong_type":
        actor["conditions"][1]["value"] = True
    elif fault == "out_of_range":
        target["conditions"][0]["value"] = 20001
    else:
        actor["conditions"][1]["op"] = "gte"
    response = edit_plan(client, draft, proposed, contest_plan={
        "version": 1, "config": config, "deployment": None,
    })
    assert response.status_code == 409, response.text
    assert db_snapshot() == before
    assert len(mock.calls) == 1


def test_true_source_conditions_settle_and_historically_replay_original_member_snapshot(
    client, monkeypatch,
):
    sid, detail, config, mock = reviewed_source_session(client, monkeypatch)
    saved, world, state, receipt, binding, request, proposal, scope = runtime_inputs(sid)
    option_scope = (*scope, saved["database_generation"])
    assert probe_contest_option(world, state, receipt, option_scope, RULE) == binding.target.entity_key
    selection = options(client, sid)
    original = detail["world_state"]
    first, audit = accepted_stage(
        client, sid, config, selection, "source-condition-positive", original,
        minutes=2, outcome="ongoing", progress=(111, 111),
        carry=(RATE_SCALE // 10, RATE_SCALE // 10),
    )
    assert {(rate.entity_key, rate.source) for rate in audit.candidate.rates} == {
        ("character:lyra", "actor_projection"),
        ("character:rival", "target_projection"),
    }
    assert audit.replay_inputs.original_state.entity_attributes["character:lyra"]["readiness"] == 8000
    assert audit.replay_inputs.original_state.entity_attributes["character:lyra"]["gear_slot"] == "tool"
    assert audit.replay_inputs.original_state.entity_attributes["character:rival"]["focus"] == 10000

    # Existing authorized F8/F2 'stow' transition changes the actor member's
    # current source condition to false. F3's later history check must still
    # replay the archived contest against the original 'tool' snapshot.
    pool = ok(client.get(f"/api/sessions/{sid}/action-options"))
    stow_selection, = [
        item["selection"] for item in pool["options"]
        if item["selection"]["action_id"] == "stow"
    ]
    stowed = ok(saved_turn(client, sid, stow_selection, "source-history-stow"))
    current = stowed["world_state"]
    assert current["entity_attributes"]["character:lyra"]["gear_slot"] == "none"
    current_saved = get_session(sid)
    current_scope = (*scope, current_saved["database_generation"])
    assert probe_contest_option(world, current_saved["world_state"], receipt,
                                current_scope, RULE) is None
    current_pool = ok(client.get(f"/api/sessions/{sid}/action-options"))
    assert RULE not in {item["selection"]["action_id"] for item in current_pool["options"]}

    replayed = read_contest_audit(sid, 1)
    assert replayed == audit
    assert replayed.replay_inputs.original_state.entity_attributes["character:lyra"]["gear_slot"] == "tool"
    assert current_saved["world_state"].entity_attributes["character:lyra"]["gear_slot"] == "none"
    assert len(mock.calls) == 1
