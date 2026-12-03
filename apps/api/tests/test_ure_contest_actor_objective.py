"""U05 R02: asymmetric reviewed actor objective through the real saved consumer.

Synthetic F5 review, saved F8 options/turn, F2/F3 settlement and temporary
SQLite only. No provider, direct audit installation, or fabricated receipt.
"""
from copy import deepcopy

import pytest

from app import main as main_module
from app.database import get_connection
from app.repositories.contest_audits import read_contest_audit
from app.services import world_review
from app.services.ure_contest_channels import RATE_SCALE
from test_local_npc_behavior import offline
from test_structured_actions import saved_options, saved_turn
from test_world_review_lifecycle import confirm, ok

import test_ure_contest_api_integration as contest_http


@pytest.fixture
def client(offline, monkeypatch):
    monkeypatch.setattr(main_module, "review_workspace", world_review.ReviewWorkspace())
    return offline


def reviewed_asymmetric_session(client, monkeypatch):
    """Use the real F5 manual-edit/confirm path with independently reviewed goals."""
    before = contest_http.db_snapshot()
    draft, proposed, config, mock = contest_http.review_draft(
        client, monkeypatch, group=False, multi=False, goal=300
    )
    assert len(config["actor"]["channels"]) == len(config["target"]["channels"]) == 1
    config["actor"]["channels"][0]["goal"] = 100
    config["target"]["channels"][0]["goal"] = 300

    pending = ok(contest_http.edit_plan(
        client, draft, proposed,
        contest_plan={"version": 1, "config": config, "deployment": None},
    ))
    assert pending["status"] == "pending_review"
    assert pending["revision"]["origin"] == "manual_edit"
    contest_http.reject(confirm(client, draft), detail=contest_http.STALE_REVIEW)
    contest_http.reject(
        client.post("/api/sessions", json={
            "world": pending["world"],
            "opening_turn": contest_http.make_opening().model_dump(mode="json"),
        }),
        detail=contest_http.REVIEW_REQUIRED,
    )
    assert contest_http.db_snapshot() == before

    created = ok(confirm(client, pending))
    sid = created["session_id"]
    receipt = ok(client.get(f"/api/sessions/{sid}/world-review"))
    assert receipt["status"] == "user_confirmed"
    assert receipt["review"]["confirmed_revision_id"] == pending["revision"]["revision_id"]
    detail = ok(client.get(f"/api/sessions/{sid}"))
    assert detail["turn_count"] == detail["world_state"]["turn_index"] == 0
    assert read_contest_audit(sid, 1) is None
    assert len(mock.calls) == 1
    return sid, detail, config, receipt, mock


def _audit_row(sid, turn_index):
    with get_connection() as connection:
        row = connection.execute(
            "SELECT turn_index,contest_audit_json,contest_audit_action_id,"
            "contest_audit_commitment FROM session_turns "
            "WHERE session_id=? AND turn_index=?",
            (sid, turn_index),
        ).fetchone()
    return None if row is None else tuple(row)


def test_saved_actor_objective_clamps_independently_and_preserves_history(
        client, monkeypatch):
    sid, detail, config, receipt, mock = reviewed_asymmetric_session(client, monkeypatch)
    original = detail["world_state"]
    actor = config["actor"]
    target = config["target"]
    actor_key, target_key = actor["entity_key"], target["entity_key"]
    assert actor_key != target_key
    assert actor["channels"][0]["goal"] == 100
    assert target["channels"][0]["goal"] == 300
    for side in (actor, target):
        assert side["credits"] in original["entity_attributes"][side["entity_key"]]
        assert original["entity_attributes"][side["entity_key"]][side["credits"]] == 10
        channel = side["channels"][0]
        assert original["entity_attributes"][side["entity_key"]][channel["progress"]] == 0
        assert original["entity_attributes"][side["entity_key"]][channel["carry"]] == 0

    # A single actual saved F8 option; the helper checks it is read-only and
    # exposes no private audit data. Both reviewed sides use the same 55.55/min rate.
    selection = contest_http.options(client, sid)
    before_options = contest_http.db_snapshot()
    assert contest_http.db_snapshot() == before_options

    accepted = ok(saved_turn(client, sid, selection, "actor-objective-accepted"))
    state = accepted["world_state"]
    assert accepted["turn_index"] == state["turn_index"] == 1
    assert accepted["model"] == "local-rule-engine"
    assert contest_http.clock(state) - contest_http.clock(original) == 2

    expected = deepcopy(original["entity_attributes"])
    for side, progress, carry in (
        (actor, 100, 0),
        (target, 111, RATE_SCALE // 10),
    ):
        values = expected[side["entity_key"]]
        values[side["credits"]] = 8
        channel = side["channels"][0]
        values[channel["progress"]] = progress
        values[channel["carry"]] = carry
    assert state["entity_attributes"] == expected
    assert state["model_usage_total_calls"] == original["model_usage_total_calls"]

    audit = read_contest_audit(sid, 1)
    assert audit is not None
    assert (audit.minutes, audit.outcome, audit.actor_key, audit.target_key) == (
        2, "actor_objective", actor_key, target_key
    )
    assert audit.original_turn_index == 0
    assert audit.replay_inputs.original_state.model_dump(mode="json") == original
    assert audit.before_attributes == {
        actor_key: original["entity_attributes"][actor_key],
        target_key: original["entity_attributes"][target_key],
    }
    assert audit.after_attributes == {
        actor_key: expected[actor_key],
        target_key: expected[target_key],
    }

    # The actual first step has equal directed rates; the second step clamps
    # only the actor at 100 while the target continues toward 300.
    first_step = audit.candidate.result.steps[0]
    actor_effect, = first_step.actor_effects
    target_effect, = first_step.target_effects
    assert actor_effect.effective_members == target_effect.effective_members == 1
    assert actor_effect.exact_rate == target_effect.exact_rate
    assert actor_effect.exact_rate.floor() == target_effect.exact_rate.floor() == 55
    assert actor_effect.progress_gain == target_effect.progress_gain == 55
    assert actor_effect.progress_gain < 100 and target_effect.progress_gain < 300
    second_step = audit.candidate.result.steps[1]
    assert second_step.actor_effects[0].progress_gain == 45
    assert second_step.target_effects[0].progress_gain == 56
    result = audit.candidate.result
    assert result.actor_after.channels[0].goal == 100
    assert result.actor_after.channels[0].progress == 100
    assert result.actor_after.channels[0].carry == 0
    assert result.target_after.channels[0].goal == 300
    assert result.target_after.channels[0].progress == 111
    assert result.target_after.channels[0].carry == RATE_SCALE // 10

    expected_writes = {
        (side["entity_key"], key)
        for side in (actor, target)
        for key in (
            {side["credits"]}
            | {channel[role] for channel in side["channels"]
               for role in ("progress", "protection", "carry")}
        )
    }
    assert {(write.entity_key, write.attribute) for write in audit.writes} == expected_writes
    assert len(audit.writes) == len(expected_writes)
    for write in audit.writes:
        assert write.before == original["entity_attributes"][write.entity_key][write.attribute]
        assert write.after == expected[write.entity_key][write.attribute]

    action_id = "turn-1-rule-contest"
    event, = [item for item in state["events"] if item["id"] == action_id]
    assert event["source_action_id"] == action_id
    assert event["turn_index"] == 1 and event["event_type"] == "rule_action"
    assert event["summary"].endswith(
        "【URE Contest-v2；已达成玩家方目标；minutes=2】"
    )
    stored_audit = _audit_row(sid, 1)
    assert stored_audit is not None and stored_audit[0] == 1
    assert all(type(value) is str and value for value in stored_audit[1:])

    # Re-read through the public saved-session route: the accepted event is
    # visible, but its private replay inputs, hashes and counter trace are not.
    loaded = client.get(f"/api/sessions/{sid}")
    contest_http.private_absent(loaded, audit)
    assert loaded.json()["world_state"] == state
    assert loaded.json()["turn_count"] == 1
    assert ok(client.get(f"/api/sessions/{sid}/world-review")) == receipt

    # Terminal actor-objective result must not be offered again.
    committed = contest_http.db_snapshot()
    options_after = client.get(f"/api/sessions/{sid}/action-options")
    contest_http.private_absent(options_after, audit)
    assert "contest" not in {
        item["selection"]["action_id"] for item in options_after.json()["options"]
    }
    assert contest_http.db_snapshot() == committed

    # Duplicate request and a fresh request using the expired option both
    # reject without changing any durable row or sequence.
    contest_http.reject(
        saved_turn(client, sid, selection, "actor-objective-accepted"),
        code="request_already_committed",
    )
    assert contest_http.db_snapshot() == committed
    contest_http.reject(
        saved_turn(client, sid, selection, "actor-objective-stale"),
        code="invalid_action_option",
    )
    assert contest_http.db_snapshot() == committed

    # Same saved world still accepts an ordinary action. It creates no contest
    # audit and cannot alter the immutable historical proof for turn one.
    first_row = _audit_row(sid, 1)
    ordinary_pool = saved_options(client, sid)
    # The reviewed layered fixture actually defines the ordinary v2 stow
    # action (one minute, gear_slot -> none), not world_fixture's inspect.
    choices = [item for item in ordinary_pool["options"]
               if item["selection"]["action_id"] == "stow"]
    assert len(choices) == 1, ordinary_pool
    choice = choices[0]
    assert choice["selection"]["revision"] == 1
    assert choice["minutes"] == 1
    assert state["entity_attributes"]["character:lyra"]["gear_slot"] == "tool"
    ordinary_response = saved_turn(
        client, sid, choice["selection"], "actor-objective-ordinary"
    )
    ordinary = ok(ordinary_response)
    contest_http.private_absent(ordinary_response, audit)
    ordinary_state = ordinary["world_state"]
    assert ordinary["turn_index"] == ordinary_state["turn_index"] == 2
    assert contest_http.clock(ordinary_state) - contest_http.clock(state) == 1
    ordinary_expected = deepcopy(expected)
    ordinary_expected["character:lyra"]["gear_slot"] = "none"
    assert ordinary_state["entity_attributes"] == ordinary_expected
    assert read_contest_audit(sid, 2) is None
    assert _audit_row(sid, 2) == (2, None, None, None)
    assert read_contest_audit(sid, 1) == audit
    assert _audit_row(sid, 1) == first_row
    assert first_row is not None
    assert committed["session_turns"][0] in contest_http.db_snapshot()["session_turns"]
    assert ok(client.get(f"/api/sessions/{sid}"))["world_state"] == ordinary_state
    assert ok(client.get(f"/api/sessions/{sid}/world-review")) == receipt
    assert len(mock.calls) == 1
