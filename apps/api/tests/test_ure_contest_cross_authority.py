"""Legal F7 consumers in a genuinely reviewed U05 saved world.

Only synthetic F5 input, fake narrative completion and temporary SQLite.
The contest is not executed here: E owns that endpoint acceptance.
"""
import pytest

from app import main as main_module
from app.database import get_connection
from app.domain.entities import ComponentInstance, EntityDefinition, EntityRef
from app.repositories.sessions import get_session
from app.schemas import NPCGoalDefinition
from app.services import story_director, world_review
from app.services.external_resource_grant import CONFIG as GRANT, config_for as grant_config, read_record as grant_record
from app.services.opportunity_rules import CONFIG as SLOT, config_for as slot_config, read_record as slot_record
from app.services.rule_engine import RulePackage, DirectedContestActionRule
from test_local_npc_behavior import offline
from test_story_patterns import FakePrimary
from test_director_decline import response
from test_ure_contest_review_binding import pending_world
from test_world_review_lifecycle import confirm, ok


def create_reviewed_resource_world(client, monkeypatch, mechanism):
    monkeypatch.setattr(main_module, "review_workspace", world_review.ReviewWorkspace())
    draft, world, plan, _, _ = pending_world(client, monkeypatch)
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["ordinary_supply"] = {
        "label": "普通补给", "kind": "integer", "default": 0,
        "minimum": 0, "maximum": 5,
    }
    if mechanism == "grant":
        label, rule_id = "使用普通补给", "use_supply"
        mechanics["actions"][rule_id] = {
            "label": label, "minutes": 10, "success_percent": 100,
            "costs": [{"role": "actor", "attribute": "ordinary_supply",
                       "op": "add", "value": -2}],
        }
        world.world_bible.entities.append(EntityDefinition(
            ref=EntityRef(kind="external_effect", id="supply"), name="普通补给",
            components={GRANT: ComponentInstance(type_id=GRANT, data={
                "mode": "optional", "location_id": "harbor",
                "beneficiary_character_id": "lyra", "attribute_id": "ordinary_supply",
                "amount": 2, "consumer_rule_id": rule_id, "not_before_turn": 1,
            })}))
    else:
        label, rule_id = "领取普通名额", "opportunity_slot"
        mechanics["actions"][rule_id] = {
            "label": label, "minutes": 0, "success_percent": 100,
            "success_effects": [{"role": "actor", "attribute": "ordinary_supply",
                                 "op": "add", "value": 1}],
        }
        rival = next(c for c in world.world_bible.characters if c.id == "rival")
        rival.goals = [NPCGoalDefinition(id="slot-goal", title="普通工坊名额",
                                        description="招募工坊参与者")]
        world.world_bible.entities.append(EntityDefinition(
            ref=EntityRef(kind="opportunity", id="slot"), name="普通工坊名额",
            components={SLOT: ComponentInstance(type_id=SLOT, data={
                "mode": "optional", "location_id": "harbor", "goal_character_id": "rival",
                "goal_id": "slot-goal", "not_before_turn": 1, "duration_minutes": 120,
            })}))
    package = RulePackage.model_validate(mechanics)
    contest = package.actions["contest"]
    assert isinstance(contest, DirectedContestActionRule)
    keys = set(contest.directed_contest.counter_keys)
    assert "ordinary_supply" not in keys
    pending = ok(client.post("/api/worlds/review/" + draft["draft_id"] + "/edit", json={
        "expected_revision_id": draft["revision"]["revision_id"],
        "world": world.model_dump(mode="json"), "contest_plan": plan,
    }))
    assert pending["revision"]["origin"] == "manual_edit"
    created = ok(confirm(client, pending))
    saved = get_session(created["session_id"])
    assert saved["world_review"].confirmed_revision_id == pending["revision"]["revision_id"]
    assert saved["world_state"].current_location_id == "harbor"
    if mechanism == "grant":
        grant_config(saved["world"], "supply")
    else:
        slot_config(saved["world"], "slot")
    return saved, keys, label, rule_id


def counters(state, keys):
    # Include unrelated factions/characters as well as both reviewed sides.
    return {owner: {key: values[key] for key in sorted(keys)}
            for owner, values in state.entity_attributes.items()}


def assert_committed(sid, response_body, keys, original, expected_revision):
    persisted = get_session(sid)
    assert persisted["turn_count"] == expected_revision
    assert persisted["world_state"].turn_index == expected_revision
    assert persisted["world_state"].model_dump(mode="json") == response_body["world_state"]
    assert counters(persisted["world_state"], keys) == original
    with get_connection() as db:
        rows = db.execute(
            "SELECT turn_index, contest_audit_json, contest_audit_action_id, contest_audit_commitment "
            "FROM session_turns WHERE session_id=? ORDER BY turn_index", (sid,)
        ).fetchall()
    assert [row[0] for row in rows] == list(range(1, expected_revision + 1))
    assert all(tuple(row)[1:] == (None, None, None) for row in rows)
    return persisted


@pytest.mark.parametrize("mechanism", ["grant", "opportunity"])
def test_ordinary_f7_resources_preserve_reviewed_contest_counters(offline, monkeypatch, mechanism):
    saved, keys, label, rule_id = create_reviewed_resource_world(offline, monkeypatch, mechanism)
    sid, initial = saved["session_id"], saved["world_state"]
    original = counters(initial, keys)
    assert {"character:lyra", "character:rival", "faction:guild"} <= set(original)
    assert initial.entity_attributes["character:lyra"]["ordinary_supply"] == 0
    fake = FakePrimary({"time_advance_minutes": 0})
    response(fake, monkeypatch, {"time_advance_minutes": 0})
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    url = f"/api/sessions/{sid}/turns"

    # An ordinary narrative turn triggers the actual F7 system consumer.
    first = ok(offline.post(url, json={"player_action": "观察港口", "request_id": "ordinary-open"}))
    rev = initial.turn_index + 1
    opened = assert_committed(sid, first, keys, original, rev)
    state = opened["world_state"]
    if mechanism == "grant":
        record = grant_record(opened["world"], state, "supply")
        assert record is not None and (record.before, record.after) == (0, 2)
        assert state.entity_attributes["character:lyra"]["ordinary_supply"] == 2
        assert any(e.id == f"turn-{rev}-resource-grant-supply" for e in state.events)
    else:
        _, spec, _ = slot_config(opened["world"], "slot")
        record = slot_record(opened["world"], state, "slot", spec)
        assert record is not None and record.opened_turn == rev and record.claimed_turn is None
        assert state.entity_attributes["character:lyra"]["ordinary_supply"] == 0
        assert any(e.id == f"turn-{rev}-opportunity-slot" for e in state.events)

    # Existing ordinary text rule is legitimate, not a directed contest.
    response(fake, monkeypatch, {"time_advance_minutes": 0, "rule_actions": [
        {"action_id": rule_id, "summary": label}]})
    second = ok(offline.post(url, json={"player_action": label, "request_id": "ordinary-use"}))
    final = assert_committed(sid, second, keys, original, rev + 1)
    state = final["world_state"]
    assert state.entity_attributes["character:lyra"]["ordinary_supply"] == (0 if mechanism == "grant" else 1)
    assert sum(e.id == f"turn-{rev+1}-rule-{rule_id.strip('-_')}" for e in state.events) == 1
    if mechanism == "opportunity":
        _, spec, _ = slot_config(final["world"], "slot")
        assert slot_record(final["world"], state, "slot", spec).claimed_turn == rev + 1
    assert final["world_review"] == saved["world_review"]
