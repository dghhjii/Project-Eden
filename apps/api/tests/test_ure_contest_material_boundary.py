"""Saved HTTP U05 material boundaries, partial objectives and executed stalemate.

Synthetic authored defaults are admitted only through actual F5 manual review.
No fake mechanical results, repository writes, or model adjudication.
"""
from copy import deepcopy

import pytest

from app.database import get_connection
from app.repositories.contest_audits import read_contest_audit
from app.services.ure_contest_channels import RATE_SCALE
from test_local_npc_behavior import offline
from test_ure_contest_api_integration import (
    client, review_draft, edit_plan, confirm, ok, options, saved_turn,
    db_snapshot, reject, private_absent, clock, RULE, LABEL, REJECTED_TURN,
)

F55 = 55 * RATE_SCALE // 100
F10 = RATE_SCALE // 10
F65 = 65 * RATE_SCALE // 100
OWNERS = ("character:lyra", "character:rival")
COLUMNS = ("contest_audit_json", "contest_audit_action_id", "contest_audit_commitment")


def history(sid):
    with get_connection() as connection:
        return [dict(row) for row in connection.execute(
            "SELECT * FROM session_turns WHERE session_id=? ORDER BY turn_index", (sid,))]


def reviewed_boundary(client, monkeypatch, case):
    multi = case == "partial"
    draft, proposed, config, compiler = review_draft(
        client, monkeypatch, multi=multi, goal=300)
    attrs = proposed["world_bible"]["mechanics"]["attributes"]
    # These are ordinary author-reviewed initial values, not an edit to the
    # live save or a detached candidate after mechanical settlement.
    if case == "shield":
        attrs["craft_shield"]["default"] = 20
    elif case == "credits":
        attrs["contest_credits"]["default"] = 1
    else:
        for side in (config["actor"], config["target"]):
            for channel in side["channels"]:
                if channel["key"] == "craft":
                    channel["goal"] = 40
    before = db_snapshot()
    pending = ok(edit_plan(client, draft, proposed, contest_plan={
        "version": 1, "config": config, "deployment": None}))
    assert pending["status"] == "pending_review"
    assert pending["revision"]["origin"] == "manual_edit"
    assert pending["revision"]["parent_revision_id"] == draft["revision"]["revision_id"]
    assert db_snapshot() == before
    created = ok(confirm(client, pending))
    sid = created["session_id"]
    receipt = ok(client.get(f"/api/sessions/{sid}/world-review"))
    assert receipt["status"] == "user_confirmed"
    assert receipt["review"]["confirmed_revision_id"] == pending["revision"]["revision_id"]
    initial = ok(client.get(f"/api/sessions/{sid}"))
    assert initial["turn_count"] == initial["world_state"]["turn_index"] == 0
    assert initial["world_state"]["current_location_id"] == "harbor"
    assert not history(sid) and read_contest_audit(sid, 1) is None
    for owner in OWNERS:
        values = initial["world_state"]["entity_attributes"][owner]
        assert values["contest_credits"] == (1 if case == "credits" else 10)
        assert values["craft_shield"] == (20 if case == "shield" else 0)
        assert values["craft_progress"] == values["craft_carry"] == 0
        if multi:
            assert values["focus_progress"] == values["focus_shield"] == values["focus_carry"] == 0
    assert len(compiler.calls) == 1
    return sid, initial["world_state"], config, compiler


def effect_values(effect):
    return (effect.generated, effect.protection_debit, effect.progress_gain,
            effect.unused, effect.carry_before, effect.carry_after)


def accepted_boundary(client, sid, config, selection, original, *,
                      request_id, outcome, reason, minutes, credits,
                      channels, step_effects):
    # Expected counters and per-minute integrals are hand-derived from the
    # fixture (55.55 exact ticks/min, not another invocation of the solver).
    previous_rows = history(sid)
    response = saved_turn(client, sid, selection, request_id)
    result = ok(response)
    state = result["world_state"]
    index = original["turn_index"] + 1
    assert state["turn_index"] == result["turn_index"] == index
    assert result["model"] == "local-rule-engine"
    assert clock(state) - clock(original) == minutes
    assert state["current_location_id"] == original["current_location_id"]
    assert state["model_usage_total_calls"] == original["model_usage_total_calls"]
    expected = deepcopy(original["entity_attributes"])
    write_keys = set()
    for side in (config["actor"], config["target"]):
        owner = side["entity_key"]
        assert owner in OWNERS
        values = expected[owner]
        values[side["credits"]] = credits
        write_keys.add((owner, side["credits"]))
        for channel in side["channels"]:
            assert channel["key"] in channels
            progress, shield, carry = channels[channel["key"]]
            for role, value in (("progress", progress), ("protection", shield), ("carry", carry)):
                key = channel[role]
                values[key] = value
                write_keys.add((owner, key))
    assert state["entity_attributes"] == expected

    audit = read_contest_audit(sid, index)
    assert audit is not None
    assert (audit.outcome, audit.minutes, audit.actor_key, audit.target_key) == (
        outcome, minutes, *OWNERS)
    assert audit.original_turn_index == original["turn_index"]
    assert audit.replay_inputs.original_state.entity_attributes == original["entity_attributes"]
    assert audit.replay_inputs.disengage is False
    assert audit.before_attributes == {owner: original["entity_attributes"][owner] for owner in OWNERS}
    assert audit.after_attributes == {owner: expected[owner] for owner in OWNERS}
    assert {(w.entity_key, w.attribute) for w in audit.writes} == write_keys
    assert len(audit.writes) == len(write_keys)
    for write in audit.writes:
        assert write.before == original["entity_attributes"][write.entity_key][write.attribute]
        assert write.after == expected[write.entity_key][write.attribute]

    actual = audit.candidate.result
    assert actual.stop_reason == reason
    assert len(actual.steps) == len(step_effects) == minutes
    for step, effects in zip(actual.steps, step_effects):
        assert (step.actor_credit_debit, step.target_credit_debit) == (1, 1)
        for direction in (step.actor_effects, step.target_effects):
            assert {effect.key for effect in direction} == set(effects)
            assert len(direction) == len(effects)
            for effect in direction:
                expected_rate, expected_values = effects[effect.key]
                assert effect.exact_rate.mantissa * 100 == expected_rate * effect.exact_rate.scale
                assert effect_values(effect) == expected_values
                assert effect.generated == effect.protection_debit + effect.progress_gain + effect.unused
    # The accepted stage is not a winner declaration: neither side achieved
    # every objective, and the public event carries the exact neutral outcome.
    for side in (actual.actor_after, actual.target_after):
        assert not all(channel.progress == channel.goal for channel in side.channels)
    event_id = f"turn-{index}-rule-{RULE}"
    event, = [e for e in state["events"] if e["id"] == event_id]
    assert audit.action_id == event["source_action_id"] == event_id
    assert event["event_type"] == "rule_action" and event["turn_index"] == index
    label = {"ongoing": "对抗仍在进行", "partial": "取得部分进展",
             "stalemate": "对抗暂时停滞"}[outcome]
    assert event["summary"].endswith(f"【URE Contest-v2；{label}；minutes={minutes}】")
    private_absent(response, audit)
    loaded = client.get(f"/api/sessions/{sid}")
    private_absent(loaded, audit)
    assert loaded.json()["world_state"] == state and loaded.json()["turn_count"] == index
    rows = history(sid)
    assert rows[:-1] == previous_rows and len(rows) == index
    assert rows[-1]["request_id"] == request_id
    assert rows[-1]["contest_audit_json"]
    assert rows[-1]["contest_audit_action_id"] == event_id
    assert rows[-1]["contest_audit_commitment"] == audit.commitment
    assert read_contest_audit(sid, index) == audit

    committed = db_snapshot()
    reject(saved_turn(client, sid, selection, request_id), code="request_already_committed")
    reject(saved_turn(client, sid, selection, request_id + "-stale"), code="invalid_action_option")
    assert db_snapshot() == committed
    return state, audit


def ordinary_continuation(client, sid, previous, proofs):
    before_rows = history(sid)
    pool = client.get(f"/api/sessions/{sid}/action-options")
    private_absent(pool, proofs[-1])
    stow, = [item["selection"] for item in pool.json()["options"]
             if item["selection"]["action_id"] == "stow"]
    response = saved_turn(client, sid, stow, "boundary-ordinary")
    private_absent(response, proofs[-1])
    result = response.json()
    state = result["world_state"]
    assert result["model"] == "local-rule-engine"
    assert state["turn_index"] == result["turn_index"] == previous["turn_index"] + 1
    assert clock(state) - clock(previous) == 1
    expected = deepcopy(previous["entity_attributes"])
    assert expected["character:lyra"]["gear_slot"] == "tool"
    expected["character:lyra"]["gear_slot"] = "none"
    assert state["entity_attributes"] == expected
    assert state["model_usage_total_calls"] == previous["model_usage_total_calls"]
    rows = history(sid)
    assert len(rows) == len(before_rows) + 1 and rows[:-1] == before_rows
    assert all(rows[-1][column] is None for column in COLUMNS)
    assert read_contest_audit(sid, state["turn_index"]) is None
    for audit in proofs:
        assert read_contest_audit(sid, audit.turn_index) == audit
    assert ok(client.get(f"/api/sessions/{sid}"))["world_state"] == state


@pytest.mark.parametrize("case", ["shield", "credits", "partial"])
def test_real_saved_contest_boundary_and_no_forced_winner(client, monkeypatch, case):
    sid, original, config, compiler = reviewed_boundary(client, monkeypatch, case)
    selection = options(client, sid)  # actual public 2-minute upper bound
    before = db_snapshot()
    forged = dict(selection, option_id="0" * 64)
    reject(saved_turn(client, sid, forged, "boundary-forged"), code="invalid_action_option")
    reject(client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": LABEL, "request_id": "boundary-free-text"}), detail=REJECTED_TURN)
    assert db_snapshot() == before

    # Each parameter independently crosses a different actual boundary at
    # minute one, despite the server offering a two-minute upper limit.
    if case == "shield":
        # 55 whole ticks, 20 absorbed by opposing protection, 35 progress.
        first, proof = accepted_boundary(client, sid, config, selection, original,
            request_id="boundary-first", outcome="ongoing", reason="material_boundary",
            minutes=1, credits=9, channels={"craft": (35, 0, F55)},
            step_effects=[{"craft": (5555, (55, 20, 35, 0, 0, F55))}])
        fresh = options(client, sid, audit=proof)
        final, second = accepted_boundary(client, sid, config, fresh, first,
            request_id="boundary-second", outcome="ongoing", reason="interval_budget",
            minutes=2, credits=7, channels={"craft": (146, 0, F65)},
            step_effects=[{"craft": (5555, (56, 0, 56, 0, F55, F10))},
                          {"craft": (5555, (55, 0, 55, 0, F10, F65))}])
        proofs = (proof, second)
        options(client, sid, audit=second)
    elif case == "credits":
        # Both spend the last credit exactly once. Positive-time stalemate
        # is committed; a subsequent zero-effect interval is not offered.
        final, proof = accepted_boundary(client, sid, config, selection, original,
            request_id="boundary-first", outcome="stalemate", reason="no_available_effect",
            minutes=1, credits=0, channels={"craft": (55, 0, F55)},
            step_effects=[{"craft": (5555, (55, 0, 55, 0, 0, F55))}])
        proofs = (proof,)
        committed = db_snapshot()
        pool = client.get(f"/api/sessions/{sid}/action-options")
        private_absent(pool, proof)
        assert RULE not in {item["selection"]["action_id"] for item in pool.json()["options"]}
        assert read_contest_audit(sid, 2) is None
        reject(client.post(f"/api/sessions/{sid}/turns", json={
            "player_action": LABEL, "request_id": "boundary-no-effect"}), detail=REJECTED_TURN)
        assert db_snapshot() == committed
    else:
        # Craft reaches its individual goal (40), focus is still at 55/300.
        # Excess 15 whole ticks and fractional craft carry cannot be transferred.
        first, proof = accepted_boundary(client, sid, config, selection, original,
            request_id="boundary-first", outcome="partial", reason="material_boundary",
            minutes=1, credits=9, channels={"craft": (40, 0, 0), "focus": (55, 0, F55)},
            step_effects=[{"craft": (5555, (55, 0, 40, 15, 0, 0)),
                           "focus": (5555, (55, 0, 55, 0, 0, F55))}])
        fresh = options(client, sid, audit=proof)
        final, second = accepted_boundary(client, sid, config, fresh, first,
            request_id="boundary-second", outcome="partial", reason="interval_budget",
            minutes=2, credits=7, channels={"craft": (40, 0, 0), "focus": (166, 0, F65)},
            step_effects=[{"craft": (0, (0, 0, 0, 0, 0, 0)),
                           "focus": (5555, (56, 0, 56, 0, F55, F10))},
                          {"craft": (0, (0, 0, 0, 0, 0, 0)),
                           "focus": (5555, (55, 0, 55, 0, F10, F65))}])
        proofs = (proof, second)
        options(client, sid, audit=second)

    ordinary_continuation(client, sid, final, proofs)
    assert len(compiler.calls) == 1
