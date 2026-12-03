"""U05 R03: actual F5-reviewed saved consumers for categorical immunity.

Only synthetic worlds, the existing fake compiler port, and disposable SQLite.
No production/runtime contract or CI changes; immunity is already a reviewed
boolean input in the existing U05 channel contract.
"""
from copy import deepcopy

import pytest

from app.repositories.contest_audits import read_contest_audit
from app.services.ure_contest_channels import RATE_SCALE
import test_ure_contest_api_integration as integration
from test_local_npc_behavior import offline


@pytest.fixture
def client(offline, monkeypatch):
    monkeypatch.setattr(
        integration.main_module,
        "review_workspace",
        integration.world_review.ReviewWorkspace(),
    )
    return offline


def install_side_specific_immunity(monkeypatch, *, actor_immune, target_immune):
    """Author two independently reviewed boolean inputs on the real F5 path."""
    original = integration.authored_contest

    def authored_contest(*args, **kwargs):
        world, config = original(*args, **kwargs)
        attributes = world.world_bible.mechanics["attributes"]
        for side_name, enabled in (
            ("actor", actor_immune),
            ("target", target_immune),
        ):
            for channel in config[side_name]["channels"]:
                key = f"{side_name}_{channel['key']}_immune"
                attributes[key] = {
                    "label": f"{side_name} {channel['key']} immunity",
                    "kind": "boolean",
                    "default": enabled,
                }
                channel["immunity"] = key
        return world, config

    monkeypatch.setattr(integration, "authored_contest", authored_contest)


def test_reviewed_mutual_immunity_omits_saved_contest_option(client, monkeypatch):
    install_side_specific_immunity(
        monkeypatch, actor_immune=True, target_immune=True
    )

    sid, detail, config, mock = integration.reviewed_session(
        client, monkeypatch, goal=300
    )
    original = detail["world_state"]

    for side_name in ("actor", "target"):
        side = config[side_name]
        channel, = side["channels"]
        assert original["entity_attributes"][side["entity_key"]][
            channel["immunity"]
        ] is True

    before = integration.db_snapshot()
    response = client.get(f"/api/sessions/{sid}/action-options")
    integration.private_absent(response)
    assert response.status_code == 200, response.text
    assert all(
        item["selection"]["action_id"] != integration.RULE
        for item in response.json()["options"]
    )

    # Probing an impossible bilateral contest is read-only: no turn, clock,
    # resource, event, receipt, or private historical evidence is committed.
    assert integration.db_snapshot() == before
    loaded = integration.ok(client.get(f"/api/sessions/{sid}"))
    assert loaded["world_state"] == original
    assert loaded["turn_count"] == original["turn_index"] == 0
    assert integration.clock(loaded["world_state"]) == integration.clock(original)
    assert read_contest_audit(sid, 1) is None
    # Exercise both actual submission paths, not merely option visibility.
    forged = {"action_id": integration.RULE, "revision": original["turn_index"],
              "option_id": "0" * 64}
    integration.reject(
        integration.saved_turn(client, sid, forged, "mutual-forged"),
        code="invalid_action_option",
    )
    assert integration.db_snapshot() == before
    assert integration.ok(client.get(f"/api/sessions/{sid}")) == loaded
    assert read_contest_audit(sid, 1) is None
    integration.reject(
        client.post(f"/api/sessions/{sid}/turns", json={
            "player_action": integration.LABEL, "request_id": "mutual-text"}),
        detail=integration.REJECTED_TURN,
    )
    assert integration.db_snapshot() == before
    assert integration.ok(client.get(f"/api/sessions/{sid}")) == loaded
    assert read_contest_audit(sid, 1) is None

    # Positive control on this very same F5-confirmed immunity save.
    assert_same_save_stow(client, sid, original)
    assert len(mock.calls) == 1


def assert_same_save_stow(client, sid, original, prior_audit=None):
    before = integration.db_snapshot()
    pool = client.get(f"/api/sessions/{sid}/action-options")
    integration.private_absent(pool, prior_audit)
    stow, = [item["selection"] for item in pool.json()["options"]
             if item["selection"]["action_id"] == "stow"]
    assert stow["revision"] == original["turn_index"]
    assert integration.db_snapshot() == before
    index = original["turn_index"] + 1
    expected = deepcopy(original["entity_attributes"])
    assert expected["character:lyra"]["gear_slot"] == "tool"
    expected["character:lyra"]["gear_slot"] = "none"
    response = integration.saved_turn(client, sid, stow, "ordinary-stow")
    integration.private_absent(response, prior_audit)
    result = integration.ok(response)
    state = result["world_state"]
    assert result["turn_index"] == state["turn_index"] == index
    assert integration.clock(state) - integration.clock(original) == 1
    assert state["entity_attributes"] == expected
    assert read_contest_audit(sid, index) is None
    loaded = integration.ok(client.get(f"/api/sessions/{sid}"))
    assert loaded["world_state"] == state
    assert loaded["turn_count"] == index
    after = integration.db_snapshot()
    assert len(after["session_turns"]) == len(before["session_turns"]) + 1
    assert all(row in after["session_turns"] for row in before["session_turns"])
    for table in ("worlds", "world_reviews", "source_documents", "source_chunks"):
        assert after[table] == before[table]
    if prior_audit is not None:
        assert read_contest_audit(sid, original["turn_index"]) == prior_audit


def test_reviewed_one_sided_immunity_only_active_direction_effects_and_costs(
    client, monkeypatch
):
    install_side_specific_immunity(
        monkeypatch, actor_immune=True, target_immune=False
    )
    sid, detail, config, mock = integration.reviewed_session(
        client, monkeypatch, goal=300
    )
    original = detail["world_state"]
    actor, target = config["actor"], config["target"]
    actor_channel, = actor["channels"]
    target_channel, = target["channels"]
    actor_key, target_key = actor["entity_key"], target["entity_key"]

    # The two sides use distinct, explicitly reviewed immunity attributes.
    assert actor_channel["immunity"] != target_channel["immunity"]
    assert original["entity_attributes"][actor_key][
        actor_channel["immunity"]
    ] is True
    assert original["entity_attributes"][target_key][
        target_channel["immunity"]
    ] is False
    assert original["entity_attributes"][actor_key][actor_channel["progress"]] == 0
    assert original["entity_attributes"][target_key][target_channel["progress"]] == 0
    assert original["entity_attributes"][actor_key][actor["credits"]] == 10
    assert original["entity_attributes"][target_key][target["credits"]] == 10

    selection = integration.options(client, sid)
    review_receipt = integration.ok(
        client.get(f"/api/sessions/{sid}/world-review")
    )
    before = integration.db_snapshot()
    response = integration.saved_turn(
        client, sid, selection, "one-sided-immunity"
    )
    result = integration.ok(response)
    state = result["world_state"]

    assert result["model"] == "local-rule-engine"
    assert result["turn_index"] == state["turn_index"] == 1
    assert integration.clock(state) - integration.clock(original) == 2
    assert state["model_usage_total_calls"] == original["model_usage_total_calls"]

    # 110 reviewed effective capability * 5050 bp = 55.55 ticks/minute:
    # two accepted minutes produce 111 whole ticks and a 0.10 carry.
    expected = deepcopy(original["entity_attributes"])
    expected[actor_key][actor["credits"]] -= 2
    expected[actor_key][actor_channel["progress"]] = 111
    expected[actor_key][actor_channel["carry"]] = RATE_SCALE // 10
    assert state["entity_attributes"] == expected
    assert state["entity_attributes"][actor_key][
        actor_channel["immunity"]
    ] is True
    assert state["entity_attributes"][target_key][
        target_channel["immunity"]
    ] is False
    assert state["entity_attributes"][target_key][
        target_channel["progress"]
    ] == 0
    assert state["entity_attributes"][target_key][target_channel["carry"]] == 0
    assert state["entity_attributes"][target_key][target["credits"]] == 10

    audit = read_contest_audit(sid, 1)
    assert audit is not None
    assert (audit.minutes, audit.outcome, audit.actor_key, audit.target_key) == (
        2, "ongoing", actor_key, target_key
    )
    assert audit.original_turn_index == original["turn_index"]
    assert audit.before_attributes == {
        actor_key: original["entity_attributes"][actor_key],
        target_key: original["entity_attributes"][target_key],
    }
    assert audit.after_attributes == {
        actor_key: expected[actor_key],
        target_key: expected[target_key],
    }

    steps = audit.candidate.result.steps
    assert len(steps) == 2
    for step in steps:
        actor_effect, = step.actor_effects
        target_effect, = step.target_effects
        assert actor_effect.exact_rate.mantissa > 0
        assert actor_effect.effective_members == 1
        assert actor_effect.progress_gain > 0
        assert target_effect.exact_rate.mantissa == 0
        assert target_effect.effective_members == 0
        assert (
            target_effect.generated,
            target_effect.protection_debit,
            target_effect.progress_gain,
            target_effect.unused,
            target_effect.carry_before,
            target_effect.carry_after,
        ) == (0, 0, 0, 0, 0, 0)
        assert step.actor_credit_debit == 1
        assert step.target_credit_debit == 0
    assert sum(step.actor_effects[0].progress_gain for step in steps) == 111
    assert sum(step.target_effects[0].progress_gain for step in steps) == 0
    assert sum(step.actor_credit_debit for step in steps) == 2
    assert sum(step.target_credit_debit for step in steps) == 0

    # Immunity blocks incoming effect; it does not award an objective or
    # manufacture a winner while the actor's own objective remains incomplete.
    assert audit.candidate.result.outcome == "ongoing"
    assert audit.candidate.result.actor_after.channels[0].progress == 111
    assert audit.candidate.result.target_after.channels[0].progress == 0

    expected_writes = {
        (side["entity_key"], key)
        for side in (actor, target)
        for key in (
            {side["credits"]}
            | {
                channel[role]
                for channel in side["channels"]
                for role in ("progress", "protection", "carry")
            }
        )
    }
    assert {
        (write.entity_key, write.attribute) for write in audit.writes
    } == expected_writes
    assert len(audit.writes) == len(expected_writes)
    for write in audit.writes:
        assert write.before == original["entity_attributes"][write.entity_key][
            write.attribute
        ]
        assert write.after == expected[write.entity_key][write.attribute]

    action_id = f"turn-1-rule-{integration.RULE}"
    event, = [item for item in state["events"] if item["id"] == action_id]
    assert audit.action_id == event["source_action_id"] == action_id
    assert event["event_type"] == "rule_action"
    assert event["summary"].endswith(
        "【URE Contest-v2；对抗仍在进行；minutes=2】"
    )
    integration.private_absent(response, audit)

    loaded_response = client.get(f"/api/sessions/{sid}")
    integration.private_absent(loaded_response, audit)
    loaded = integration.ok(loaded_response)
    assert loaded["world_state"] == state
    assert loaded["turn_count"] == 1
    assert read_contest_audit(sid, 1) == audit
    assert integration.ok(
        client.get(f"/api/sessions/{sid}/world-review")
    ) == review_receipt

    after = integration.db_snapshot()
    assert len(after["session_turns"]) == len(before["session_turns"]) + 1
    for table in (
        "worlds",
        "world_reviews",
        "source_documents",
        "source_chunks",
    ):
        assert after[table] == before[table]
    # Reject both replay of the committed request and the old revision.
    for request_id, code in (
        ("one-sided-immunity", "request_already_committed"),
        ("one-sided-stale", "invalid_action_option"),
    ):
        integration.reject(
            integration.saved_turn(client, sid, selection, request_id), code=code
        )
        assert integration.db_snapshot() == after
        assert integration.ok(client.get(f"/api/sessions/{sid}")) == loaded
        assert read_contest_audit(sid, 1) == audit
        assert read_contest_audit(sid, 2) is None

    assert_same_save_stow(client, sid, state, prior_audit=audit)
    assert read_contest_audit(sid, 1) == audit
    assert integration.ok(
        client.get(f"/api/sessions/{sid}/world-review")
    ) == review_receipt
    assert len(mock.calls) == 1
