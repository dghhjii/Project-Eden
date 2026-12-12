"""V4 player-only waiver: same authoritative slot, independent NPC eligibility."""
import json

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.domain.entities import EntityRef
from app.repositories.sessions import get_session
from app.schemas import GameTurnRequest, WorldState
from app.services.actor_evidence import actor_known_events
from app.services.completion_port import ModelResult
from app.services.local_opportunity_behavior import select_local_opportunity_claims
from app.services.opportunity_rules import (
    CONFIG, STATE, config_for, read_record, is_active, claim_available, decline_available,
    player_declined_turn, npc_claimed_turn,
)
from app.services.prompt_builder import build_story_messages
from app.services.story_graph import build_story_graph
from app.services.story_threads import summarize_goal_threads
from app.services.state_transition import migrate_world_state
from test_director_competition import setup, OPEN, credit
from test_director_decline import DECLINE, REFUSE, REFUSAL_CHOICE, choices, component, response
from test_director_obstruction import fake_api
from test_director_opportunities import both, LABEL, RULE
from test_event_semantics import dynamic
from test_f6_exit_matrix import NEUTRAL, seed
from test_local_npc_behavior import offline

WAIVER = "turn-6-rule-" + DECLINE
NPC = "turn-7-npc-opportunity-slot"


def open_shared(offline, monkeypatch, *, preference=90, version=4):
    world, initial = setup(preference=preference)
    world.world_bible.entities[-1].components[CONFIG].schema_version = version
    if version == 4:
        world.world_bible.mechanics["actions"][DECLINE] = {
            "label": REFUSE, "success_percent": 100, "minutes": 0,
        }
    fake, calls = fake_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    assert choices(result) == ({"director-opportunity-slot": LABEL, REFUSAL_CHOICE: REFUSE}
                               if version == 4 else {"director-opportunity-slot": LABEL})
    assert component(result["world_state"])["schema_version"] == 1
    return world, result["world_state"], sid, fake, calls


def waive(offline, world, opened, sid):
    result = both(offline, world, opened, sid, REFUSE, "waive")
    state = result["world_state"]
    assert result["model"] == "local-rule-engine"
    assert component(state)["schema_version"] == 4
    assert component(state)["data"] == {
        **component(opened)["data"], "player_declined_turn": 6,
        "npc_claimed_turn": None, "npc_character_id": None,
    }
    assert state["entity_attributes"] == opened["entity_attributes"]
    assert (state["day_index"], state["minute_of_day"]) == (opened["day_index"], opened["minute_of_day"])
    assert not choices(result)
    event, = [e for e in state["events"] if e["id"] == WAIVER]
    assert event["actor_ref"] == {"kind": "character", "id": "hero"}
    assert event["event_type"] == "rule_action" and event["source_action_id"] == WAIVER
    assert event["known_by_character_ids"] == event["participant_character_ids"] == ["hero"]
    assert event["target_refs"] == event["caused_by_event_ids"] == []
    assert REFUSE in result["turn"]["narration"]
    assert not any("-npc-opportunity-" in e["id"] for e in state["events"])
    parsed = WorldState.model_validate(state)
    _, spec, _ = config_for(world, "slot")
    assert is_active(read_record(world, parsed, "slot", spec), parsed)
    assert not claim_available(world, parsed, "slot")
    assert not decline_available(world, parsed, "slot")
    assert WAIVER not in {e.id for e in actor_known_events(parsed, "mira")}
    assert not select_local_opportunity_claims(world, parsed)
    return state


@pytest.mark.parametrize("preference", [10, 90])
def test_personal_waiver_does_not_assign_npc_winner_both_apis(offline, monkeypatch, preference):
    world, opened, sid, fake, calls = open_shared(offline, monkeypatch, preference=preference)
    state = waive(offline, world, opened, sid)
    assert fake.calls == [4, 4] and calls == [5, 5, 6, 6]
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": REFUSE, "request_id": "waive",
    }).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == state
    captured = []
    async def complete(messages, **kwargs):
        ctx = dynamic(messages)
        captured.append(ctx)
        fake.calls.append(ctx["turn_index"])
        return ModelResult(content=json.dumps({"turn": NEUTRAL.model_dump(mode="json"),
                            "state_delta": {"time_advance_minutes": 15}}),
                           model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", complete)
    result = both(offline, world, state, sid, "等待", "next-day")
    final = result["world_state"]
    assert component(final)["schema_version"] == 4
    assert component(final)["data"]["player_declined_turn"] == 6
    final_state = WorldState.model_validate(final)
    if preference >= 60:
        thread = next(row for row in summarize_goal_threads(build_story_graph(world, final_state))
                      if ("slot", "claimed_by_npc") in row.opportunity_states)
        assert "opportunity_claimed_by_npc" in thread.branch_predicates
        assert "opportunity_declined_by_player" in thread.branch_predicates
        assert any(item.kind == "opportunity_claimed_by_npc" and item.evidence_ids == (NPC,)
                   for item in thread.milestones)
        assert any(item.kind == "opportunity_declined_by_player" and item.evidence_ids == (WAIVER,)
                   for item in thread.milestones)
    else:
        thread = next(row for row in summarize_goal_threads(build_story_graph(world, final_state))
                      if ("slot", "declined") in row.opportunity_states)
        assert "opportunity_declined_by_player" in thread.branch_predicates
        assert any(item.kind == "opportunity_declined_by_player" and item.evidence_ids == (WAIVER,)
                   for item in thread.milestones)
    assert not choices(result)
    assert (final["day_index"], final["minute_of_day"]) == (3, 5)
    assert final["last_jev_evaluation_turn"] == 7
    assert fake.calls == [4, 4, 6, 6] and calls == [5, 5, 6, 6, 7, 7]
    for ctx in captured:
        assert RULE not in {a["action_id"] for a in ctx["available_rule_actions"]}
        assert DECLINE not in {a["action_id"] for a in ctx["available_rule_actions"]}
        row, = [e for e in ctx["recent_event_semantics"] if e["event_id"] == WAIVER]
        assert row["known_by_character_ids"] == ["hero"]
        assert ctx["shared_opportunity_results"] == []
    if preference >= 60:
        assert component(final)["data"]["npc_claimed_turn"] == 7
        assert component(final)["data"]["npc_character_id"] == "mira"
        assert credit(final, "mira") == 2
        event, = [e for e in final["events"] if e["id"] == NPC]
        assert event["caused_by_event_ids"] == [OPEN]
        assert event["known_by_character_ids"] == ["hero", "mira"]
        assert "米拉已领取" in result["turn"]["narration"]
        assert "争夺" not in result["turn"]["narration"]
    else:
        assert component(final) == component(state)
        assert credit(final, "mira") == 0
        assert result["turn"]["narration"] == NEUTRAL.narration
    assert credit(final, "hero") == 0
    restored, _ = migrate_world_state(world, final)
    assert restored.model_dump(mode="json") == final
    for action, rid in [(REFUSE, "repeat-waive"), (LABEL, "late-claim")]:
        repeated = both(offline, world, final, sid, action, rid)
        assert component(repeated["world_state"]) == component(final)
        assert repeated["world_state"]["entity_attributes"] == final["entity_attributes"]
        final = repeated["world_state"]


@pytest.mark.parametrize("version", [3, 4])
def test_player_claim_without_waiver_keeps_v1_state_and_v3_world_unchanged(offline, monkeypatch, version):
    world, opened, sid, fake, calls = open_shared(offline, monkeypatch, version=version)
    result = both(offline, world, opened, sid, LABEL, "claim")
    assert component(result["world_state"])["schema_version"] == 1
    assert component(result["world_state"])["data"]["claimed_turn"] == 6
    assert not choices(result) and credit(result["world_state"], "hero") == 1


@pytest.mark.parametrize("case", ["forged_rule", "forged_event"])
def test_primary_cannot_waive_for_player(offline, monkeypatch, case):
    world, opened, sid, fake, calls = open_shared(offline, monkeypatch)
    delta = {"time_advance_minutes": 0}
    if case == "forged_rule":
        delta["rule_actions"] = [{"action_id": DECLINE, "summary": REFUSE}]
    else:
        delta["events"] = [{"id": "rule-" + DECLINE, "summary": REFUSE,
                            "participant_character_ids": ["hero"]}]
    response(fake, monkeypatch, delta, fake_choice=True)
    result = both(offline, world, opened, sid, "我想与在场同伴谈谈近况", "forgery")
    assert component(result["world_state"]) == component(opened)
    assert WAIVER not in {e["id"] for e in result["world_state"]["events"]}
    assert choices(result) == {"director-opportunity-slot": LABEL, REFUSAL_CHOICE: REFUSE}


@pytest.mark.parametrize("defect", ["actor", "audience", "source", "missing", "duplicate", "old_terminal", "revision"])
def test_waiver_record_rejects_contradictory_retained_evidence(offline, monkeypatch, defect):
    world, opened, sid, fake, calls = open_shared(offline, monkeypatch)
    state = WorldState.model_validate(waive(offline, world, opened, sid))
    event = next(e for e in state.events if e.id == WAIVER)
    record = next(e for e in state.entity_states if e.ref.id == "slot").components[STATE]
    if defect == "actor":
        event.actor_ref = EntityRef(kind="character", id="mira")
    elif defect == "audience":
        event.known_by_character_ids = ["hero", "mira"]
    elif defect == "source":
        event.source_action_id = "wrong"
    elif defect == "missing":
        state.events.remove(event)
    elif defect == "duplicate":
        state.events.append(event.model_copy(deep=True))
    elif defect == "old_terminal":
        record.schema_version = 2
        record.data = {k: v for k, v in record.data.items() if k not in {
            "player_declined_turn", "npc_claimed_turn", "npc_character_id"}}
        record.data["declined_turn"] = 6
    else:
        event.turn_index -= 1
    with pytest.raises(ValueError):
        read_record(world, state, "slot", config_for(world, "slot")[1])
    assert not claim_available(world, state, "slot")
    assert not decline_available(world, state, "slot")
    assert not select_local_opportunity_claims(world, state)
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))
    assert WAIVER not in {e["id"] for e in ctx["recent_events"]}


def test_personal_waiver_expiry_does_not_restore_player_eligibility(offline, monkeypatch):
    world, opened, sid, fake, calls = open_shared(offline, monkeypatch, preference=10)
    state = waive(offline, world, opened, sid)
    response(fake, monkeypatch, {"time_advance_minutes": 120})
    result = both(offline, world, state, sid, "等待", "expire")
    final = WorldState.model_validate(result["world_state"])
    record = read_record(world, final, "slot", config_for(world, "slot")[1])
    assert player_declined_turn(record) == 6 and npc_claimed_turn(record) is None
    assert component(result["world_state"])["schema_version"] == 5
    assert component(result["world_state"])["data"]["expired_turn"] == 7
    assert not is_active(record, final)
    assert not claim_available(world, final, "slot") and not decline_available(world, final, "slot")
    assert not choices(result) and final.entity_attributes == WorldState.model_validate(state).entity_attributes


def test_waiver_and_later_claim_receipts_cannot_have_reversed_clock(offline, monkeypatch):
    world, opened, sid, fake, calls = open_shared(offline, monkeypatch)
    state = waive(offline, world, opened, sid)
    response(fake, monkeypatch, {"time_advance_minutes": 15})
    result = both(offline, world, state, sid, "等待", "daily")
    final = WorldState.model_validate(result["world_state"])
    claim = next(e for e in final.events if e.id == NPC)
    claim.day_index = 2
    claim.minute_of_day = 1430
    # Both legitimate events may share a clock, but reverse chronology is
    # invalid even if each individual event is inside the configured window.
    refusal = next(e for e in final.events if e.id == WAIVER)
    refusal.day_index = 2
    refusal.minute_of_day = 1431
    with pytest.raises(ValueError, match="contradictory NPC claim"):
        read_record(world, final, "slot", config_for(world, "slot")[1])


def test_personal_waiver_saved_transaction_failure_rolls_back(offline, monkeypatch):
    world, opened, sid, fake, calls = open_shared(offline, monkeypatch)
    before = get_session(sid)
    original = main_module.append_turn
    def checked_append(**kwargs):
        assert component(kwargs["world_state"].model_dump(mode="json"))["schema_version"] == 4
        return original(**kwargs)
    monkeypatch.setattr(main_module, "append_turn", checked_append)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_waiver BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    assert client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": REFUSE, "request_id": "failed-waiver",
    }).status_code == 500
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_waiver")
    after = get_session(sid)
    for key in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[key] == before[key]
    assert fake.calls == [4, 4] and calls == [5, 5, 6]
