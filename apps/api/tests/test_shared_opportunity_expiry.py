"""F7 shared slot expiry: accepted clock, retained evidence and actual consumers."""
import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.domain.entities import ComponentInstance, EntityDefinition, EntityRef
from app.repositories.sessions import append_turn, get_session
from app.schemas import StateDelta, WorldEventRecord, WorldState
from app.services.completion_port import ModelResult
from app.services.event_semantics import retained_event_semantics
from app.services.opportunity_rules import (
    CONFIG, STATE, claim_available, decline_available, config_for, read_record, expired_turn, open_legal,
)
from app.services.prompt_builder import MAX_RECENT_EVENTS
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.story_graph import build_story_graph
from app.services.story_threads import summarize_goal_threads
from test_director_competition import open_slot, setup, OPEN
from test_director_decline import DECLINE, REFUSE, choices, component, response
from test_director_obstruction import fake_api
from test_director_opportunities import both, LABEL, RULE
from test_event_semantics import dynamic
from test_f6_exit_matrix import NEUTRAL, seed
from test_local_npc_behavior import offline
from test_shared_opportunity_presentation import projection
from test_shared_opportunity_waiver import open_shared, waive

NOTICE = "机会“试行名额”已到截止时间，名额未被领取。"
EXPIRED = "turn-6-expire-opportunity-slot"


def expires(state):
    return [e for e in state["events"] if "-expire-opportunity-" in e["id"]]


@pytest.mark.parametrize("elapsed", [0, 119, 120, 121])
def test_actual_deadline_boundary_both_apis(offline, monkeypatch, elapsed):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch, preference=10)
    response(fake, monkeypatch, {"time_advance_minutes": elapsed})
    result = both(offline, world, opened, sid, "等待", "boundary")
    state = result["world_state"]
    assert state["turn_index"] == 6
    assert (state["day_index"] - 1) * 1440 + state["minute_of_day"] == 2870 + elapsed
    assert state["entity_attributes"] == opened["entity_attributes"]
    assert fake.calls == [4, 4, 5, 5] and calls == [5, 5, 6, 6]
    assert bool(choices(result)) == (elapsed < 120)
    if elapsed < 120:
        assert component(state) == component(opened)
        assert not expires(state)
        assert result["turn"]["narration"] == NEUTRAL.narration
    else:
        event, = expires(state)
        assert component(state)["schema_version"] == 5
        assert component(state)["data"] == {**component(opened)["data"], "expired_turn": 6,
            "crossed_from_minute": 2870, "crossed_to_minute": 2870 + elapsed,
            "player_declined_turn": None}
        assert event["id"] == EXPIRED and event["source_action_id"] == EXPIRED
        assert event["event_type"] == "story_event"
        assert event["actor_ref"] == {"kind": "system", "id": "runtime"}
        assert event["target_refs"] == [{"kind": "opportunity", "id": "slot"}]
        assert event["participant_character_ids"] == []
        assert event["known_by_character_ids"] == ["hero", "mira"]
        assert event["caused_by_event_ids"] == [OPEN]
        assert (event["day_index"], event["minute_of_day"]) == (3, 110)
        assert event["world_time"] == "第 3 天 01:50"
        assert event["summary"] == result["turn"]["narration"] == NOTICE
        assert result["turn"]["chapter"] == "机会到期"
        assert "故事结束" not in json.dumps(result["turn"], ensure_ascii=False)
        assert not any("-npc-opportunity-" in e["id"] for e in state["events"])
    assert get_session(sid)["world_state"].model_dump(mode="json") == state
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "等待", "request_id": "boundary",
    }).status_code == 409
    assert calls == [5, 5, 6, 6]


def test_expiry_current_receipt_and_next_real_prompt_no_replay(offline, monkeypatch):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch)
    direct = StateTransitionService.apply_with_outcome(
        world, WorldState.model_validate(opened), StateDelta(time_advance_minutes=121), 6,
        player_action="等待")
    event, = expires(direct.state.model_dump(mode="json"))
    assert direct.accepted_expiry_events == (
        next(e.model_dump_json() for e in direct.state.events if e.id == EXPIRED),)
    assert EXPIRED not in direct.dispatch_event_ids
    async def complete(messages, **kwargs):
        fake.calls.append(dynamic(messages)["turn_index"])
        return ModelResult(content=json.dumps({
            "turn": NEUTRAL.model_copy(update={"chapter": "故事结束", "narration": "米拉获得胜利，故事结束。"}).model_dump(mode="json"),
            "state_delta": {"time_advance_minutes": 121}}),
                           model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", complete)
    result = both(offline, world, opened, sid, "等待", "expire")
    assert result["turn"]["narration"] == NOTICE
    state = result["world_state"]
    expected = [{"opportunity_id": "slot", "event_id": EXPIRED, "turn_index": 6,
                 "deadline_day": 3, "deadline_minute_of_day": 110,
                 "known_by_character_ids": ["hero", "mira"]}]
    captured = []
    async def next_complete(messages, **kwargs):
        ctx = dynamic(messages)
        captured.append(ctx)
        fake.calls.append(ctx["turn_index"])
        text = "改为观察周围。" if ctx["shared_opportunity_expiries"] == expected else "错误的证据。"
        return ModelResult(content=json.dumps({"turn": NEUTRAL.model_copy(update={"narration": text}).model_dump(mode="json"),
                            "state_delta": {"time_advance_minutes": 0}}),
                           model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", next_complete)
    result = both(offline, world, state, sid, "继续观察", "next")
    assert result["turn"]["narration"] == "改为观察周围。"
    assert expires(result["world_state"]) == expires(state)
    assert component(result["world_state"]) == component(state)
    assert not choices(result)
    for ctx in captured:
        assert ctx["shared_opportunity_expiries"] == expected
        assert ctx["shared_opportunity_results"] == []
        assert "不得补造、重放" in ctx["shared_opportunity_policy"]
        assert RULE not in {r["action_id"] for r in ctx["available_rule_actions"]}
    assert len(captured) == 2 and fake.calls == [4, 4, 5, 5, 6, 6]
    assert calls == [5, 5, 6, 6, 7, 7]
    restored, _ = migrate_world_state(world, result["world_state"])
    assert restored.model_dump(mode="json") == result["world_state"]


@pytest.mark.parametrize("mode", ["v1", "v2", "v2_decline", "player", "npc", "waiver", "already_expired"])
def test_legacy_and_terminal_cases(offline, monkeypatch, mode):
    if mode in {"v1", "v2", "v2_decline"}:
        world, initial = setup(version=1, preference=10)
        if mode != "v1":
            world.world_bible.entities[-1].components[CONFIG].schema_version = 2
            world.world_bible.mechanics["actions"][DECLINE] = {
                "label": REFUSE, "success_percent": 100, "minutes": 0}
        fake, calls = fake_api(monkeypatch, {"time_advance_minutes": 0})
        sid = seed(world, initial)
        opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")["world_state"]
    elif mode == "waiver":
        world, opened, sid, fake, calls = open_shared(offline, monkeypatch, preference=10)
    else:
        world, opened, sid, fake, calls = open_slot(offline, monkeypatch)
    if mode == "player":
        opened = both(offline, world, opened, sid, LABEL, "claim")["world_state"]
    elif mode == "npc":
        response(fake, monkeypatch, {"time_advance_minutes": 15})
        opened = both(offline, world, opened, sid, "等待", "claim")["world_state"]
        assert component(opened)["schema_version"] == 3
    elif mode == "v2_decline":
        opened = both(offline, world, opened, sid, REFUSE, "decline")["world_state"]
        assert component(opened)["schema_version"] == 2
    elif mode == "waiver":
        opened = waive(offline, world, opened, sid)
    elif mode == "already_expired":
        prior = WorldState.model_validate(opened)
        prior.day_index, prior.minute_of_day, prior.world_time = 3, 110, "第 3 天 01:50"
        opened = prior.model_dump(mode="json")
        sid = seed(world, prior)
    response(fake, monkeypatch, {"time_advance_minutes": 121})
    result = both(offline, world, opened, sid, "等待", "late")
    final = result["world_state"]
    assert not choices(result)
    assert final["entity_attributes"] == opened["entity_attributes"]
    if mode == "waiver":
        assert component(final)["schema_version"] == 5
        assert component(final)["data"]["player_declined_turn"] == 6
        assert result["turn"]["narration"] == NOTICE
        assert expires(final)[0]["caused_by_event_ids"] == [OPEN]
    else:
        assert component(final) == component(opened)
        assert not expires(final)
        assert NOTICE not in result["turn"]["narration"]


def test_model_cannot_forge_expiry_before_deadline(offline, monkeypatch):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch, preference=10)
    response(fake, monkeypatch, {"time_advance_minutes": 0, "events": [{
        "id": "expire-opportunity-slot", "summary": NOTICE, "location_id": "port",
        "participant_character_ids": ["hero", "mira"]}]}, fake_choice=True)
    result = both(offline, world, opened, sid, "我想与在场同伴谈谈近况", "forged")
    assert not expires(result["world_state"])
    assert component(result["world_state"]) == component(opened)
    assert choices(result) == {"director-opportunity-slot": LABEL}
    assert NOTICE not in result["turn"]["narration"]


@pytest.mark.parametrize("defect", ["actor", "participant", "target", "audience", "source", "clock",
                                   "cause", "type", "summary", "revision", "record", "missing", "duplicate",
                                   "wrong_endpoint", "importance", "contradictory_claim"])
def test_invalid_retained_expiry_rejected_by_record_and_consumers(offline, monkeypatch, defect):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch, preference=10)
    response(fake, monkeypatch, {"time_advance_minutes": 120})
    result = both(offline, world, opened, sid, "等待", "expiry")
    state = WorldState.model_validate(result["world_state"])
    event = next(e for e in state.events if e.id == EXPIRED)
    if defect == "actor":
        event.actor_ref = EntityRef(kind="character", id="hero")
    elif defect == "participant":
        event.participant_character_ids = ["hero"]
    elif defect == "target":
        event.target_refs = []
    elif defect == "audience":
        event.known_by_character_ids = ["hero"]
    elif defect == "source":
        event.source_action_id = "forged"
    elif defect == "clock":
        event.minute_of_day -= 1
    elif defect == "cause":
        event.caused_by_event_ids = []
    elif defect == "type":
        event.event_type = "npc_action"
    elif defect == "summary":
        event.summary = "故事结束"
    elif defect == "revision":
        event.turn_index -= 1
    elif defect == "record":
        record = next(e for e in state.entity_states if e.ref.id == "slot").components[STATE]
        record.data["crossed_from_minute"] = record.data["deadline_minute"]
    elif defect == "missing":
        state.events.remove(event)
    elif defect == "wrong_endpoint":
        record = next(e for e in state.entity_states if e.ref.id == "slot").components[STATE]
        state.minute_of_day += 1
        # The stored crossing end is now less than the current revision clock.
        assert record.data["crossed_to_minute"] == 2990
    elif defect == "importance":
        event.importance = 5
    elif defect == "contradictory_claim":
        state.events.append(event.model_copy(update={"id": "turn-6-npc-opportunity-slot", "turn_index": 5}))
    else:
        state.events.append(event.model_copy(deep=True))
    with pytest.raises(ValueError):
        read_record(world, state, "slot", config_for(world, "slot")[1])
    original = state.model_dump_json()
    ctx = projection(world, state)
    assert ctx["shared_opportunity_expiries"] == []
    assert EXPIRED not in {e["id"] for e in ctx["recent_events"]}
    assert EXPIRED not in {e.event_id for e in retained_event_semantics(world, state)}
    assert ("event", EXPIRED) not in {n.key for n in build_story_graph(world, state).nodes}
    assert state.model_dump_json() == original
    assert not claim_available(world, state, "slot") and not decline_available(world, state, "slot")


def test_retention_excludes_attribution_without_reopening(offline, monkeypatch):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch, preference=10)
    response(fake, monkeypatch, {"time_advance_minutes": 120})
    result = both(offline, world, opened, sid, "等待", "expiry")
    state = WorldState.model_validate(result["world_state"])
    assert projection(world, state)["shared_opportunity_expiries"]
    thread = next(row for row in summarize_goal_threads(build_story_graph(world, state))
                  if ("slot", "expired") in row.opportunity_states)
    assert "opportunity_expired" in thread.branch_predicates
    assert any(item.kind == "opportunity_expired" and item.evidence_ids == (EXPIRED,)
               for item in thread.milestones)
    state.turn_index += 1
    state.minute_of_day += 1
    def filler(i):
        return WorldEventRecord(id=f"later-{i}", turn_index=state.turn_index, day_index=state.day_index,
                                minute_of_day=state.minute_of_day, summary="较新事实")
    state.events.extend(filler(i) for i in range(MAX_RECENT_EVENTS))
    retained_thread = next(row for row in summarize_goal_threads(build_story_graph(world, state))
                           if ("slot", "expired") in row.opportunity_states)
    assert "opportunity_expired" in retained_thread.branch_predicates
    ctx = projection(world, state)
    assert len(ctx["recent_events"]) == MAX_RECENT_EVENTS
    assert ctx["shared_opportunity_expiries"] == []
    assert EXPIRED not in {item["event_id"] for item in ctx["recent_event_semantics"]}
    director_thread = next(row for row in ctx["director_goal_threads"]
                           if row["goal_key"] == ["mira", "g1"])
    assert "opportunity_expired" in director_thread["branch_predicates"]
    state.events = [filler(i) for i in range(200)]
    pruned_thread = next(row for row in summarize_goal_threads(build_story_graph(world, state))
                         if row.goal_key == ("mira", "g1"))
    assert ("slot", "evidence_unavailable") in pruned_thread.opportunity_states
    assert "opportunity_expired" not in pruned_thread.branch_predicates
    record = read_record(world, state, "slot", config_for(world, "slot")[1])
    assert expired_turn(record) == 6
    assert not claim_available(world, state, "slot")
    assert projection(world, state)["shared_opportunity_expiries"] == []
    outcome = StateTransitionService.apply_with_outcome(world, state, StateDelta(time_advance_minutes=10), state.turn_index+1)
    assert not outcome.accepted_expiry_events
    assert not expires(outcome.state.model_dump(mode="json"))


@pytest.mark.parametrize("fault", ["missing", "duplicate", "changed"])
def test_current_notice_needs_exact_f3_capture(offline, monkeypatch, fault):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch, preference=10)
    original = StateTransitionService.apply_with_outcome
    def faulty(*args, **kwargs):
        result = original(*args, **kwargs)
        if result.accepted_expiry_events:
            events = result.accepted_expiry_events
            if fault == "missing":
                events = ()
            elif fault == "duplicate":
                events = events * 2
            else:
                events = ("{}",)
            return replace(result, accepted_expiry_events=events)
        return result
    monkeypatch.setattr(StateTransitionService, "apply_with_outcome", staticmethod(faulty))
    response(fake, monkeypatch, {"time_advance_minutes": 120})
    result = both(offline, world, opened, sid, "等待", "expiry")
    assert result["turn"]["chapter"] == "机会结果待确认"
    assert NOTICE not in result["turn"]["narration"]
    assert component(result["world_state"])["schema_version"] == 5
    assert not choices(result)


def test_saved_expiry_atomic_sqlite_rollback(offline, monkeypatch):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch, preference=10)
    response(fake, monkeypatch, {"time_advance_minutes": 120})
    before = get_session(sid)
    original = main_module.append_turn
    def checked_append(**kwargs):
        assert component(kwargs["world_state"].model_dump(mode="json"))["schema_version"] == 5
        return original(**kwargs)
    monkeypatch.setattr(main_module, "append_turn", checked_append)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_expiry BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    assert client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "等待", "request_id": "failed-expiry"}).status_code == 500
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_expiry")
    after = get_session(sid)
    for key in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[key] == before[key]


@pytest.mark.parametrize("mode", ["retained", "pruned_at_crossing", "already_pruned"])
def test_full_ledger_crossing_respects_existing_retention(offline, monkeypatch, mode):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch, preference=10)
    previous = WorldState.model_validate(opened)
    opening = next(e for e in previous.events if e.id == OPEN)
    previous.turn_index = 6
    def filler(i):
        return WorldEventRecord(id=f"filler-{i}", turn_index=6 if mode != "retained" else 4,
                                day_index=2, minute_of_day=1430, summary="既有事实")
    if mode == "retained":
        previous.events = [filler(i) for i in range(199)] + [opening]
    elif mode == "pruned_at_crossing":
        previous.events = [opening] + [filler(i) for i in range(199)]
    else:
        previous.events = [filler(i) for i in range(200)]
    assert claim_available(world, previous, "slot")
    # Preserve the actual previously accepted usage ledger: do not import
    # a turn-5 provider entry as a new turn-6 usage entry in a fresh session.
    history = get_session(sid)["history"]
    assert append_turn(sid, "synthetic retained ledger", NEUTRAL,
                       [*history, "synthetic retained ledger"], previous, 5) == 6
    assert get_session(sid)["world_state"].model_dump(mode="json") == previous.model_dump(mode="json")
    response(fake, monkeypatch, {"time_advance_minutes": 120})
    result = both(offline, world, previous.model_dump(mode="json"), sid, "等待", "full")
    state = result["world_state"]
    assert len(state["events"]) <= 200
    assert not choices(result)
    if mode == "already_pruned":
        assert not expires(state) and component(state)["schema_version"] == 1
        assert NOTICE not in result["turn"]["narration"]
    else:
        event, = expires(state)
        assert event["id"] == "turn-7-expire-opportunity-slot"
        assert component(state)["schema_version"] == 5
        assert event["caused_by_event_ids"] == ([OPEN] if mode == "retained" else [])
        assert result["turn"]["narration"] == NOTICE
        assert projection(world, WorldState.model_validate(state))["shared_opportunity_expiries"]


def test_expiry_does_not_auto_replace_with_another_legal_slot(offline, monkeypatch):
    world, initial = setup(preference=10)
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind="opportunity", id="z-next"), name="另一个名额",
        components={CONFIG: ComponentInstance(type_id=CONFIG, data={
            "mode": "optional", "location_id": "port", "goal_character_id": "mira",
            "goal_id": "g1", "not_before_turn": 6, "duration_minutes": 120,
        })},
    ))
    world.world_bible.mechanics["actions"]["opportunity_z-next"] = {
        "label": "领取另一名额", "success_percent": 100, "minutes": 0,
    }
    fake, calls = fake_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")["world_state"]
    response(fake, monkeypatch, {"time_advance_minutes": 120})
    result = both(offline, world, opened, sid, "等待", "expiry")
    state = WorldState.model_validate(result["world_state"])
    assert not choices(result) and not open_legal(world, state, "z-next")
    assert result["turn"]["narration"] == NOTICE
    # Independently legal on a later revision: the fence is not a permanent ban.
    later = state.model_copy(update={"turn_index": state.turn_index+1}, deep=True)
    assert open_legal(world, later, "z-next")
    response(fake, monkeypatch, {"time_advance_minutes": 0})
    next_turn = both(offline, world, result["world_state"], sid, "我想与在场同伴谈谈近况", "next")
    assert choices(next_turn) == {"director-opportunity-z-next": "领取另一名额"}
    assert expires(next_turn["world_state"]) == expires(result["world_state"])
