"""Actual post-contest F7 opportunity opening and F8 claim, with private history."""
from copy import deepcopy

from app.database import get_connection
from app.domain.entities import ComponentInstance, EntityDefinition, EntityRef
from app.repositories.contest_audits import read_contest_audit
from app.repositories.sessions import get_session
from app.schemas import NPCGoalDefinition, WorldDefinition
from app.services import decision_router, jev_simulation, story_director
from app.services.opportunity_rules import CONFIG, config_for, read_record
from app.services.ure_contest_channels import RATE_SCALE
from test_director_decline import response
from test_local_npc_behavior import offline
from test_story_patterns import FakePrimary
from test_structured_actions import saved_options, saved_turn
from test_ure_contest_api_integration import (
    client, review_draft, edit_plan, options, accepted_stage, db_snapshot, clock, reject,
)
from test_world_review_lifecycle import confirm, ok


def test_post_contest_opportunity_opens_and_claims_without_rewriting_private_history(client, monkeypatch):
    draft, proposed, config, compiler = review_draft(client, monkeypatch)
    world = WorldDefinition.model_validate(proposed)
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["ordinary_supply"] = {
        "label": "普通补给", "kind": "integer", "default": 0,
        "minimum": 0, "maximum": 5,
    }
    rule_id = "opportunity_slot"
    mechanics["actions"][rule_id] = {
        "label": "领取普通名额", "minutes": 0, "success_percent": 100,
        "success_effects": [{"role": "actor", "attribute": "ordinary_supply",
                             "op": "add", "value": 1}],
    }
    rival = next(c for c in world.world_bible.characters if c.id == "rival")
    rival.goals = [NPCGoalDefinition(id="slot-goal", title="普通工坊名额",
                                     description="招募工坊参与者")]
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind="opportunity", id="slot"), name="普通工坊名额",
        components={CONFIG: ComponentInstance(type_id=CONFIG, data={
            "mode": "optional", "location_id": "harbor", "goal_character_id": "rival",
            "goal_id": "slot-goal", "not_before_turn": 2, "duration_minutes": 120,
        })}))
    pending = ok(edit_plan(client, draft, world.model_dump(mode="json"),
        contest_plan={"version": 1, "config": config, "deployment": None}))
    assert pending["revision"]["origin"] == "manual_edit"
    sid = ok(confirm(client, pending))["session_id"]
    initial = ok(client.get(f"/api/sessions/{sid}"))
    saved = get_session(sid)
    assert saved["world_review"].confirmed_revision_id == pending["revision"]["revision_id"]
    _, spec, _ = config_for(saved["world"], "slot")
    assert spec.not_before_turn == 2
    assert read_record(saved["world"], saved["world_state"], "slot", spec) is None
    assert rule_id not in {o["selection"]["action_id"] for o in saved_options(client, sid)["options"]}

    stage, audit = accepted_stage(client, sid, config, options(client, sid),
        "opportunity-prerequisite", initial["world_state"], minutes=2,
        outcome="ongoing", progress=(111, 111),
        carry=(RATE_SCALE // 10, RATE_SCALE // 10))
    settled = get_session(sid)
    assert read_record(settled["world"], settled["world_state"], "slot", spec) is None
    assert stage["entity_attributes"]["character:lyra"]["ordinary_supply"] == 0
    assert rule_id not in {o["selection"]["action_id"] for o in saved_options(client, sid)["options"]}
    with get_connection() as db:
        first_row = tuple(db.execute(
            "SELECT * FROM session_turns WHERE session_id=? AND turn_index=1", (sid,)
        ).fetchone())

    # Real F7 director opens the now-due optional slot; only narration is fake.
    monkeypatch.setattr(decision_router, "JevClient", jev_simulation.JevClient)
    fake = FakePrimary({"time_advance_minutes": 0})
    response(fake, monkeypatch, {"time_advance_minutes": 0})
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    from f10_fixture_routes import admit_fixture_story
    admit_fixture_story(monkeypatch,lambda text: text=="观察港口")
    opened = ok(client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "观察港口", "request_id": "post-contest-open",
    }))
    state = opened["world_state"]
    assert opened["turn_index"] == state["turn_index"] == 2
    assert clock(state) == clock(stage)
    assert state["entity_attributes"] == stage["entity_attributes"]
    current = get_session(sid)
    record = read_record(current["world"], current["world_state"], "slot", spec)
    assert record is not None and record.opened_turn == 2 and record.claimed_turn is None
    assert sum(e["id"] == "turn-2-opportunity-slot" for e in state["events"]) == 1
    assert read_contest_audit(sid, 1) == audit
    assert read_contest_audit(sid, 2) is None

    # Actual F8 selection and F2/F3 claim, not a model-issued reward.
    pool = saved_options(client, sid)
    selection, = [o["selection"] for o in pool["options"]
                  if o["selection"]["action_id"] == rule_id]
    assert selection["revision"] == 2
    prior_calls = list(fake.calls)
    result = ok(saved_turn(client, sid, selection, "post-contest-claim"))
    final = result["world_state"]
    assert result["model"] == "local-rule-engine"
    assert result["turn_index"] == final["turn_index"] == 3
    assert clock(final) == clock(state)
    expected = deepcopy(state["entity_attributes"])
    expected["character:lyra"]["ordinary_supply"] = 1
    assert final["entity_attributes"] == expected
    assert final["model_usage_total_calls"] == state["model_usage_total_calls"]
    assert fake.calls == prior_calls
    assert sum(e["id"] == "turn-3-rule-opportunity_slot" for e in final["events"]) == 1
    persisted = get_session(sid)
    assert persisted["world_review"] == saved["world_review"]
    assert persisted["world_state"].model_dump(mode="json") == final
    assert persisted["turn_count"] == 3
    assert read_record(persisted["world"], persisted["world_state"], "slot", spec).claimed_turn == 3
    assert rule_id not in {o["selection"]["action_id"] for o in saved_options(client, sid)["options"]}
    assert read_contest_audit(sid, 1) == audit
    assert read_contest_audit(sid, 2) is None and read_contest_audit(sid, 3) is None
    with get_connection() as db:
        assert tuple(db.execute(
            "SELECT * FROM session_turns WHERE session_id=? AND turn_index=1", (sid,)
        ).fetchone()) == first_row
        rows = db.execute(
            "SELECT turn_index, contest_audit_json, contest_audit_action_id, contest_audit_commitment "
            "FROM session_turns WHERE session_id=? AND turn_index>1 ORDER BY turn_index", (sid,)
        ).fetchall()
        assert [tuple(row) for row in rows] == [(2, None, None, None), (3, None, None, None)]
    before = db_snapshot()
    reject(saved_turn(client, sid, selection, "post-contest-claim"), code="request_already_committed")
    assert saved_turn(client, sid, selection, "stale-post-contest-claim").status_code == 409
    assert db_snapshot() == before
    assert fake.calls == prior_calls
    assert len(compiler.calls) == 1
