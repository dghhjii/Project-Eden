"""E10 actual opening presentation: preserve accepted action and require F3 evidence."""
import json

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.domain.entities import EntityRef
from app.repositories.sessions import get_session
from app.schemas import GameTurnRequest, WorldEventRecord, WorldState
from app.services.completion_port import ModelResult
from app.services.event_semantics import retained_event_semantics
from app.services.prompt_builder import build_story_messages, MAX_RECENT_EVENTS
from app.services.story_graph import build_story_graph, character_event_graph
from app.services.opportunity_rules import CONFIG, STATE, claim_available
from app.services.state_transition import StateTransitionService, migrate_world_state
from test_director_competition import setup, credit, OPEN
from test_director_decline import choices, component, response, REFUSE, DECLINE
from test_director_obstruction import fake_api, opened_ids
from test_director_opportunities import both, LABEL, RULE
from test_event_semantics import dynamic
from test_f6_exit_matrix import NEUTRAL, seed
from test_local_npc_behavior import offline
from test_opportunity_mechanism_dedup import (
    add_definition, add_refusal_alias, opt_in_refusal, ALIAS, ALIAS_LABEL,
)

NOTICE = f"现在可以选择：{LABEL}。"
UNKNOWN = "本回合无法核验新机会的开立结果。"


def versioned_world(version):
    world, initial = setup(preference=10, version=1 if version < 3 else 3)
    if version in {2, 4}:
        opt_in_refusal(world, version)
    return world, initial


def make_fake(monkeypatch, delta, *, narration=NEUTRAL.narration, forged=False):
    fake, calls = fake_api(monkeypatch, delta)
    async def complete(messages, **kwargs):
        rev = json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"]
        fake.calls.append(rev)
        turn = NEUTRAL.model_dump(mode="json")
        turn["narration"] = narration
        turn["choices"] = [{"id": "ordinary", "label": "继续观察", "intent": "observe"}]
        if forged:
            turn["choices"].append({"id": "director-opportunity-slot", "label": LABEL,
                                    "intent": "opportunity"})
        return ModelResult(content=json.dumps({"turn": turn, "state_delta": delta}),
                           model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", complete)
    return fake, calls


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_opening_is_visible_once_preserving_normal_turn_both_apis(offline, monkeypatch, version):
    world, initial = versioned_world(version)
    fake, calls = make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    state = result["world_state"]
    turn = result["turn"]
    assert opened_ids(state) == ["slot"]
    event, = [e for e in state["events"] if e["id"] == OPEN]
    assert event["summary"] == NOTICE
    assert turn["narration"] == NEUTRAL.narration + "\n\n" + NOTICE
    for field in ("chapter", "speaker_name", "speaker_role", "dialogue"):
        assert turn[field] == getattr(NEUTRAL, field)
    assert turn["choices"][0] == {"id": "ordinary", "label": "继续观察", "intent": "observe"}
    assert choices(result)["director-opportunity-slot"] == LABEL
    assert event["known_by_character_ids"] == (["hero", "mira"] if version >= 3 else ["hero"])
    assert event["participant_character_ids"] == []
    assert credit(state, "hero") == credit(state, "mira") == 0
    assert (state["day_index"], state["minute_of_day"]) == (initial.day_index, initial.minute_of_day)
    assert fake.calls == [4, 4] and calls == [5, 5]
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "open",
    }).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == state
    restored, _ = migrate_world_state(world, state)
    follow = both(offline, world, restored.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "follow")
    assert follow["turn"]["narration"] == NEUTRAL.narration
    assert choices(follow) == choices(result)
    assert [e for e in follow["world_state"]["events"] if e["id"] == OPEN] == [event]
    assert fake.calls == [4, 4, 5, 5] and calls == [5, 5, 6, 6]


@pytest.mark.parametrize("outcome", ["success", "failure", "blocked"])
def test_opening_appends_to_existing_primary_rule_reconciliation(offline, monkeypatch, outcome):
    world, initial = versioned_world(3)
    world.world_bible.mechanics["actions"]["practice"] = {
        "label": "练习", "success_percent": 0 if outcome == "failure" else 100,
        "minutes": 0,
        "conditions": [{"attribute": "credit", "op": "gte", "value": 5}] if outcome == "blocked" else [],
        "success_effects": [{"role": "actor", "attribute": "credit", "op": "add", "value": 2}],
        "failure_effects": [{"role": "actor", "attribute": "credit", "op": "add", "value": 1}],
    }
    control = world.model_copy(deep=True)
    next(e for e in control.world_bible.entities if e.ref.id == "slot").components[CONFIG].data["mode"] = "no_intervention"
    delta = {"time_advance_minutes": 0, "rule_actions": [{"action_id": "practice", "summary": "练习"}]}
    fake, calls = make_fake(monkeypatch, delta)
    control_id = seed(control, initial)
    without = both(offline, control, initial.model_dump(mode="json"), control_id, "进行练习", "control")
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "进行练习", "open")
    assert credit(result["world_state"], "hero") == credit(without["world_state"], "hero") == {
        "success": 2, "failure": 1, "blocked": 0}[outcome]
    assert result["turn"]["narration"] == without["turn"]["narration"] + "\n\n" + NOTICE
    assert {k: v for k, v in result["turn"].items() if k not in {"narration", "choices"}} == {
        k: v for k, v in without["turn"].items() if k not in {"narration", "choices"}}
    assert [c for c in result["turn"]["choices"] if not c["id"].startswith("director-opportunity-")] == without["turn"]["choices"]
    assert [e for e in result["world_state"]["events"] if e["id"] != OPEN] == without["world_state"]["events"]
    assert choices(result) == {"director-opportunity-slot": LABEL}
    assert fake.calls == [4, 4, 4, 4] and calls == [5, 5, 5, 5]


@pytest.mark.parametrize("version", [1, 2, 3, 4])
@pytest.mark.parametrize("same_goal", [False, True])
def test_local_claim_receipt_preserved_when_distinct_slot_opens(offline, monkeypatch, version, same_goal):
    from app.services.opportunity_rules import open_legal

    world, initial = versioned_world(version)
    other = add_definition(world)
    other.data["duration_minutes"] = 180
    if not same_goal:
        other.data["goal_id"] = "g2"
    if version in {2, 4}:
        add_refusal_alias(world)
    fake, calls = make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    response(fake, monkeypatch, {"time_advance_minutes": 60})
    waited = both(offline, world, opened["world_state"], sid, "等待", "wait")
    assert opened_ids(waited["world_state"]) == ["slot"]
    result = both(offline, world, waited["world_state"], sid, LABEL, "claim")
    state = result["world_state"]
    event, = [e for e in state["events"] if e["id"] == "turn-7-rule-opportunity_slot"]
    assert result["model"] == "local-rule-engine"
    assert result["turn"]["chapter"].startswith("行动结算")
    assert credit(state, "hero") == 1 and credit(state, "mira") == 0
    expected_choices = {"director-opportunity-" + ALIAS: ALIAS_LABEL}
    if version in {2, 4}:
        expected_choices["director-opportunity-decline-" + ALIAS] = "不参加另一个活动"
    assert fake.calls == [4, 4, 5, 5] and calls == [5, 5, 6, 6, 7, 7]
    if not same_goal:
        # Preserve the previously accepted simultaneous presentation invariant
        # whenever a genuinely distinct eligible goal may open immediately.
        assert result["turn"]["narration"] == event["summary"] + "\n\n" + f"现在可以选择：{ALIAS_LABEL}。"
        assert opened_ids(state) == ["slot", ALIAS]
        assert choices(result) == expected_choices
    else:
        # The new pacing policy is separate from hard legality; the already
        # settled player claim is still rendered without a fabricated notice.
        assert open_legal(world, WorldState.model_validate(state), ALIAS)
        assert result["turn"]["narration"] == event["summary"]
        assert opened_ids(state) == ["slot"] and not choices(result)
        response(fake, monkeypatch, {"time_advance_minutes": 60})
        later = both(offline, world, state, sid, "等待", "recovered")
        assert opened_ids(later["world_state"]) == ["slot", ALIAS]
        assert choices(later) == expected_choices
        assert later["turn"]["narration"] == NEUTRAL.narration + "\n\n" + f"现在可以选择：{ALIAS_LABEL}。"
        assert [e for e in later["world_state"]["events"] if e["id"] == event["id"]] == [event]
        assert credit(later["world_state"], "hero") == 1 and credit(later["world_state"], "mira") == 0
        assert fake.calls == [4, 4, 5, 5, 7, 7] and calls == [5, 5, 6, 6, 7, 7, 8, 8]


@pytest.mark.parametrize("fault", ["rejected", "missing_return", "wrong_return",
                                  "changed_final", "removed_final", "extra_write"])
def test_unconfirmed_opening_cannot_add_authoritative_notice_or_choice(offline, monkeypatch, fault):
    world, initial = versioned_world(3)
    fake, calls = make_fake(monkeypatch, {"time_advance_minutes": 0})
    actual = StateTransitionService.apply_director_opportunity
    def altered(world, state, proposal):
        if fault == "rejected":
            return state, None
        final, event = actual(world, state, proposal)
        assert event is not None
        if fault == "missing_return":
            return final, None
        if fault == "wrong_return":
            return final, event.model_copy(update={"actor_ref": EntityRef(kind="character", id="hero")})
        final = final.model_copy(deep=True)
        if fault == "changed_final":
            next(e for e in final.events if e.id == OPEN).summary = "伪造的开放通知"
        elif fault == "removed_final":
            final.events = [e for e in final.events if e.id != OPEN]
        elif fault == "extra_write":
            final.entity_attributes["character:hero"]["credit"] = 1
        return final, event
    monkeypatch.setattr(StateTransitionService, "apply_director_opportunity", staticmethod(altered))
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "fault")
    assert result["turn"]["narration"] == NEUTRAL.narration + ("" if fault == "rejected" else "\n\n" + UNKNOWN)
    assert not choices(result)
    assert result["turn"]["choices"][0]["id"] == "ordinary"
    assert fake.calls == [4, 4] and calls == [5, 5]
    assert opened_ids(result["world_state"]) == ([] if fault == "rejected" else ["slot"])


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_model_cannot_impersonate_system_opening_or_fake_choice(offline, monkeypatch, version):
    world, initial = versioned_world(version)
    next(e for e in world.world_bible.entities if e.ref.id == "slot").components[CONFIG].data["not_before_turn"] = 6
    fake, calls = make_fake(monkeypatch, {"time_advance_minutes": 0, "events": [{
        "id": "opportunity-slot", "summary": NOTICE, "location_id": "port",
        "participant_character_ids": ["hero"],
    }]}, narration=NOTICE, forged=True)
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "forge")
    assert not opened_ids(result["world_state"])
    assert not choices(result)
    assert not any(e["id"] == OPEN for e in result["world_state"]["events"])
    assert NOTICE not in result["turn"]["narration"]
    assert not claim_available(world, WorldState.model_validate(result["world_state"]), "slot")


def test_real_saved_transaction_rollback_keeps_opening_and_notice_uncommitted(offline, monkeypatch):
    world, initial = versioned_world(3)
    fake, calls = make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    before = get_session(sid)
    actual = main_module.append_turn
    def checked(**kwargs):
        assert component(kwargs["world_state"].model_dump(mode="json"))["data"]["opened_turn"] == 5
        assert NOTICE in kwargs["turn"].narration
        return actual(**kwargs)
    monkeypatch.setattr(main_module, "append_turn", checked)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_opening BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    assert client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "failed-open"}).status_code == 500
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_opening")
    after = get_session(sid)
    for key in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[key] == before[key]
    assert fake.calls == [4] and calls == [5]
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "retry-open")
    assert result["turn"]["narration"] == NEUTRAL.narration + "\n\n" + NOTICE
    assert len([e for e in result["world_state"]["events"] if e["id"] == OPEN]) == 1


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("corrupt", [False, True])
def test_ordinary_retained_opening_reaches_actual_next_primary_only_if_verified(
        offline, monkeypatch, version, corrupt):
    world, initial = versioned_world(version)
    fake, calls = make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    state = WorldState.model_validate(opened["world_state"])
    if corrupt:
        next(e for e in state.events if e.id == OPEN).summary = "伪造的开放通知"
        # Deliberately malformed synthetic snapshot; never a real user save.
        sid = seed(world, state)
    captured = []
    async def complete(messages, **kwargs):
        ctx = dynamic(messages)
        captured.append(ctx)
        fake.calls.append(ctx["turn_index"])
        visible = OPEN in {e["id"] for e in ctx["recent_events"]}
        narration = "有已核验的历史通知。" if visible else "没有已核验的历史通知。"
        return ModelResult(content=json.dumps({
            "turn": NEUTRAL.model_copy(update={"narration": narration}).model_dump(mode="json"),
            "state_delta": {"time_advance_minutes": 0},
        }), model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", complete)
    result = both(offline, world, state.model_dump(mode="json"), sid, "继续观察", "follow")
    assert result["turn"]["narration"] == (
        "没有已核验的历史通知。" if corrupt else "有已核验的历史通知。")
    assert len(captured) == 2
    for ctx in captured:
        assert (OPEN in {e["id"] for e in ctx["recent_events"]}) is not corrupt
        assert (OPEN in {e["event_id"] for e in ctx["recent_event_semantics"]}) is not corrupt
        assert not ctx.get("shared_opportunity_results")
        assert len(ctx["recent_events"]) <= MAX_RECENT_EVENTS
    graph = build_story_graph(world, state)
    assert (("event", OPEN) in {n.key for n in graph.nodes}) is not corrupt
    assert ("event", OPEN) not in {n.key for n in character_event_graph(graph, "mira").nodes}
    assert result["world_state"]["turn_index"] == state.turn_index + 1
    assert (result["world_state"]["day_index"], result["world_state"]["minute_of_day"]) == (
        state.day_index, state.minute_of_day)
    assert credit(result["world_state"], "hero") == credit(result["world_state"], "mira") == 0
    assert fake.calls == [4, 4, 5, 5] and calls == [5, 5, 6, 6]


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("fault", ["missing_record", "actor", "summary", "audience", "source",
                                  "revision", "target", "duplicate", "legacy", "clock", "alias",
                                  "participant", "importance", "opt_out"])
def test_ordinary_retained_opening_rejects_unbound_occurrence_without_mutation(
        offline, monkeypatch, version, fault):
    world, initial = versioned_world(version)
    make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    state = WorldState.model_validate(opened["world_state"])
    event = next(e for e in state.events if e.id == OPEN)
    if fault == "missing_record":
        state.entity_states = [e for e in state.entity_states if e.ref.kind != "opportunity"]
    elif fault == "actor":
        event.actor_ref = EntityRef(kind="character", id="hero")
    elif fault == "summary":
        event.summary = "伪造的开放通知"
    elif fault == "audience":
        event.known_by_character_ids = ["hero", "mira"]
    elif fault == "source":
        event.source_action_id = "forged"
    elif fault == "revision":
        event.turn_index -= 1
    elif fault == "target":
        event.target_refs = []
    elif fault == "duplicate":
        state.events.append(event.model_copy(deep=True))
    elif fault == "legacy":
        state.schema_version = 12
    elif fault == "clock":
        event.minute_of_day += 1
    elif fault == "alias":
        event.id = "ordinary-alias"
    elif fault == "participant":
        event.participant_character_ids = ["hero"]
    elif fault == "importance":
        event.importance = 1
    elif fault == "opt_out":
        next(e for e in world.world_bible.entities if e.ref.id == "slot").components[CONFIG].data["mode"] = "no_intervention"
    state.events.append(WorldEventRecord(id="unrelated", turn_index=state.turn_index,
                        day_index=state.day_index, minute_of_day=state.minute_of_day,
                        summary="其他已保留事实", known_by_character_ids=["hero"]))
    original = state.model_dump_json()
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))
    for ids in ({e["id"] for e in ctx["recent_events"]},
                {e["event_id"] for e in ctx["recent_event_semantics"]},
                {e.event_id for e in retained_event_semantics(world, state)},
                {n.key[1] for n in build_story_graph(world, state).nodes if n.key[0] == "event"}):
        assert OPEN not in ids and "ordinary-alias" not in ids
        assert "unrelated" in ids
    assert state.model_dump_json() == original


@pytest.mark.parametrize("version", [1, 2])
def test_ordinary_opening_window_and_pruning_never_reconstruct_occurrence(offline, monkeypatch, version):
    world, initial = versioned_world(version)
    make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    state = WorldState.model_validate(opened["world_state"])
    state.turn_index += 1
    state.minute_of_day += 1
    for i in range(MAX_RECENT_EVENTS):
        state.events.append(WorldEventRecord(id=f"later-{i}", turn_index=state.turn_index,
                            day_index=state.day_index, minute_of_day=state.minute_of_day,
                            summary="其他已保留事实", known_by_character_ids=["hero"]))
    assert OPEN in {e.event_id for e in retained_event_semantics(world, state)}
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))
    assert OPEN not in {e["id"] for e in ctx["recent_events"]}
    assert len(ctx["recent_events"]) == MAX_RECENT_EVENTS
    state.events = [WorldEventRecord(id=f"newer-{i}", turn_index=state.turn_index,
                        day_index=state.day_index, minute_of_day=state.minute_of_day,
                        summary="较新事实", known_by_character_ids=["hero"]) for i in range(200)]
    assert OPEN not in {e.event_id for e in retained_event_semantics(world, state)}
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))
    assert OPEN not in {e["id"] for e in ctx["recent_events"]}
    assert ("event", OPEN) not in {n.key for n in build_story_graph(world, state).nodes}


@pytest.mark.parametrize("version,action,expected_credit", [
    (1, LABEL, 1), (2, LABEL, 1), (2, REFUSE, 0),
])
def test_ordinary_terminal_preserves_historical_opening_not_current_availability(
        offline, monkeypatch, version, action, expected_credit):
    world, initial = versioned_world(version)
    make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    result = both(offline, world, opened["world_state"], sid, action, "terminal")
    state = WorldState.model_validate(result["world_state"])
    assert OPEN in {e.event_id for e in retained_event_semantics(world, state)}
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))
    assert OPEN in {e["id"] for e in ctx["recent_events"]}
    assert not ctx.get("shared_opportunity_results")
    assert not claim_available(world, state, "slot")
    assert "opportunity_slot" not in {a["action_id"] for a in ctx["available_rule_actions"]}
    assert "director-opportunity-slot" not in choices(result)
    assert credit(result["world_state"], "hero") == expected_credit
    assert credit(result["world_state"], "mira") == 0
    assert NOTICE not in result["turn"]["narration"]


def ordinary_refusal(offline, monkeypatch):
    world, initial = versioned_world(2)
    fake, calls = make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    result = both(offline, world, opened["world_state"], sid, REFUSE, "refuse")
    state = WorldState.model_validate(result["world_state"])
    event_id = f"turn-{state.turn_index}-rule-{DECLINE}"
    assert component(result["world_state"])["data"]["declined_turn"] == state.turn_index
    assert result["model"] == "local-rule-engine"
    assert REFUSE in result["turn"]["narration"]
    assert result["world_state"]["entity_attributes"] == opened["world_state"]["entity_attributes"]
    assert not choices(result)
    return world, state, event_id, sid, fake, calls


@pytest.mark.parametrize("corrupt", [False, True])
def test_v2_refusal_actual_next_primary_consumes_only_verified_private_result(
        offline, monkeypatch, corrupt):
    world, state, event_id, sid, fake, calls = ordinary_refusal(offline, monkeypatch)
    if corrupt:
        # Normal persistence correctly rejects an inconsistent terminal save.
        # Fault-inject a detached synthetic snapshot only at the real primary
        # prompt boundary, leaving both API state/commit paths untouched.
        from app.services import story_director
        actual_build = story_director.build_story_messages

        def corrupt_prompt_input(request):
            detached = request.model_copy(deep=True)
            next(e for e in detached.world_state.events if e.id == event_id).summary = "伪造的拒绝"
            return actual_build(detached)

        monkeypatch.setattr(story_director, "build_story_messages", corrupt_prompt_input)
    captured = []
    async def complete(messages, **kwargs):
        ctx = dynamic(messages)
        captured.append(ctx)
        fake.calls.append(ctx["turn_index"])
        visible = event_id in {e["id"] for e in ctx["recent_events"]}
        narration = "有已核验的拒绝记录。" if visible else "没有已核验的拒绝记录。"
        return ModelResult(content=json.dumps({
            "turn": NEUTRAL.model_copy(update={"narration": narration}).model_dump(mode="json"),
            "state_delta": {"time_advance_minutes": 0},
        }), model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", complete)
    result = both(offline, world, state.model_dump(mode="json"), sid, "继续观察", "follow")
    assert result["turn"]["narration"] == (
        "没有已核验的拒绝记录。" if corrupt else "有已核验的拒绝记录。")
    assert len(captured) == 2
    for ctx in captured:
        rows = [e for e in ctx["recent_event_semantics"] if e["event_id"] == event_id]
        assert bool(rows) is not corrupt
        if rows:
            assert rows[0]["known_by_character_ids"] == ["hero"]
            assert rows[0]["recorded_actor_key"] == "character:hero"
        assert not ctx.get("shared_opportunity_results")
        assert DECLINE not in {a["action_id"] for a in ctx["available_rule_actions"]}
    assert ("event", event_id) not in {n.key for n in character_event_graph(
        build_story_graph(world, state), "mira").nodes}
    assert component(result["world_state"]) == component(state.model_dump(mode="json"))
    assert credit(result["world_state"], "hero") == credit(result["world_state"], "mira") == 0
    assert (result["world_state"]["day_index"], result["world_state"]["minute_of_day"]) == (
        state.day_index, state.minute_of_day)
    assert fake.calls == [4, 4, 6, 6] and calls == [5, 5, 6, 6, 7, 7]


@pytest.mark.parametrize("fault", ["missing_record", "active_record", "actor", "summary", "audience",
                                  "source", "revision", "duplicate", "legacy", "clock", "alias",
                                  "participant", "type", "typed_audience"])
def test_v2_refusal_retained_projection_rejects_unbound_or_contradictory_evidence(
        offline, monkeypatch, fault):
    world, state, event_id, _, _, _ = ordinary_refusal(offline, monkeypatch)
    event = next(e for e in state.events if e.id == event_id)
    record = next(e for e in state.entity_states if e.ref.id == "slot").components[STATE]
    if fault == "missing_record":
        state.entity_states = [e for e in state.entity_states if e.ref.kind != "opportunity"]
    elif fault == "active_record":
        record.schema_version = 1
        record.data.pop("declined_turn")
    elif fault == "actor":
        event.actor_ref = EntityRef(kind="character", id="mira")
    elif fault == "summary":
        event.summary = "伪造的拒绝"
    elif fault == "audience":
        event.known_by_character_ids = ["hero", "mira"]
    elif fault == "source":
        event.source_action_id = "forged"
    elif fault == "revision":
        event.turn_index -= 1
    elif fault == "duplicate":
        state.events.append(event.model_copy(deep=True))
    elif fault == "legacy":
        state.schema_version = 12
    elif fault == "clock":
        event.minute_of_day += 1
    elif fault == "alias":
        event.id = "ordinary-alias"
    elif fault == "participant":
        event.participant_character_ids = ["hero", "mira"]
    elif fault == "type":
        event.event_type = "story_event"
    else:
        event.known_by_refs.append(EntityRef(kind="character", id="mira"))
    state.events.append(WorldEventRecord(id="unrelated", turn_index=state.turn_index,
                        day_index=state.day_index, minute_of_day=state.minute_of_day,
                        summary="其他已保留事实", known_by_character_ids=["hero"]))
    original = state.model_dump_json()
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))
    for ids in ({e["id"] for e in ctx["recent_events"]},
                {e["event_id"] for e in ctx["recent_event_semantics"]},
                {e.event_id for e in retained_event_semantics(world, state)},
                {n.key[1] for n in build_story_graph(world, state).nodes if n.key[0] == "event"}):
        assert event_id not in ids and "ordinary-alias" not in ids
        assert "unrelated" in ids
    assert state.model_dump_json() == original


def test_v2_refusal_pruned_occurrence_not_reconstructed(offline, monkeypatch):
    world, state, event_id, _, _, _ = ordinary_refusal(offline, monkeypatch)
    state.turn_index += 1
    state.events = [WorldEventRecord(id=f"newer-{i}", turn_index=state.turn_index,
                        day_index=state.day_index, minute_of_day=state.minute_of_day,
                        summary="较新事实", known_by_character_ids=["hero"]) for i in range(200)]
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))
    assert event_id not in {e.event_id for e in retained_event_semantics(world, state)}
    assert event_id not in {e["id"] for e in ctx["recent_events"]}
    assert not claim_available(world, state, "slot")
    assert DECLINE not in {a["action_id"] for a in ctx["available_rule_actions"]}


@pytest.mark.parametrize("version", [1, 2])
def test_generic_model_refusal_id_is_reserved_only_in_opted_in_world(
        offline, monkeypatch, version):
    world, initial = versioned_world(version)
    fake, calls = make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    response(fake, monkeypatch, {"time_advance_minutes": 0, "events": [{
        "id": "rule-" + DECLINE, "summary": REFUSE, "participant_character_ids": ["hero"],
    }]})
    result = both(offline, world, opened["world_state"], sid, "我想与在场同伴谈谈近况", "forged-refusal")
    state = WorldState.model_validate(result["world_state"])
    occurrence = f"turn-{state.turn_index}-rule-{DECLINE}"
    assert (occurrence in {e.id for e in state.events}) is (version == 1)
    assert (occurrence in {e.event_id for e in retained_event_semantics(world, state)}) is (version == 1)
    assert component(result["world_state"]) == component(opened["world_state"])
    assert credit(result["world_state"], "hero") == credit(result["world_state"], "mira") == 0


def test_v1_same_named_ordinary_rule_retains_real_settlement_and_prompt_evidence(
        offline, monkeypatch):
    world, initial = versioned_world(1)
    world.world_bible.mechanics["actions"][DECLINE] = {
        "label": REFUSE, "success_percent": 100, "minutes": 0,
        "success_effects": [{"role": "actor", "attribute": "credit", "op": "add", "value": 1}],
    }
    fake, calls = make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    response(fake, monkeypatch, {"time_advance_minutes": 0, "rule_actions": [
        {"action_id": DECLINE, "summary": REFUSE},
    ]})
    result = both(offline, world, opened["world_state"], sid, REFUSE, "ordinary-rule")
    state = WorldState.model_validate(result["world_state"])
    occurrence = f"turn-{state.turn_index}-rule-{DECLINE}"
    event, = [e for e in state.events if e.id == occurrence]
    assert event.event_type == "rule_action"
    assert credit(result["world_state"], "hero") == 1
    assert component(result["world_state"]) == component(opened["world_state"])
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))
    assert occurrence in {e["id"] for e in ctx["recent_events"]}
    assert occurrence in {e.event_id for e in retained_event_semantics(world, state)}
    assert not ctx.get("shared_opportunity_results")


def ordinary_claim(offline, monkeypatch, version, *, witness=True, presence_changes=False):
    world, initial = versioned_world(version)
    actor = world.world_bible.characters[1]
    if presence_changes:
        # Actual schedule changes at the already supported next day boundary.
        actor.daily_schedule = [actor.daily_schedule[0].model_copy(update={
            "start_minute": 1380 if witness else 0,
            "end_minute": 1440 if witness else 60,
        })]
    elif not witness:
        actor.daily_schedule = []
    fake, calls = make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    claimed = both(offline, world, opened["world_state"], sid, LABEL, "claim")
    state = WorldState.model_validate(claimed["world_state"])
    occurrence = f"turn-{state.turn_index}-rule-{RULE}"
    event, = [e for e in state.events if e.id == occurrence]
    assert component(claimed["world_state"])["data"]["claimed_turn"] == state.turn_index
    assert claimed["model"] == "local-rule-engine"
    assert event.participant_character_ids == ["hero"]
    assert event.known_by_character_ids == (["hero", "mira"] if witness else ["hero"])
    assert credit(claimed["world_state"], "hero") == 1
    assert credit(claimed["world_state"], "mira") == 0
    assert not choices(claimed)
    return world, state, occurrence, sid, fake, calls


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("corrupt,witness", [(False, True), (False, False), (True, True)])
def test_ordinary_claim_actual_next_primary_consumes_only_bound_result(
        offline, monkeypatch, version, corrupt, witness):
    world, state, occurrence, sid, fake, calls = ordinary_claim(
        offline, monkeypatch, version, witness=witness)
    if corrupt:
        from app.services import story_director
        actual_build = story_director.build_story_messages

        def corrupt_prompt_input(request):
            detached = request.model_copy(deep=True)
            next(e for e in detached.world_state.events if e.id == occurrence).summary = "伪造领取结果"
            return actual_build(detached)

        monkeypatch.setattr(story_director, "build_story_messages", corrupt_prompt_input)
    captured = []

    async def complete(messages, **kwargs):
        ctx = dynamic(messages)
        captured.append(ctx)
        fake.calls.append(ctx["turn_index"])
        visible = occurrence in {e["id"] for e in ctx["recent_events"]}
        narration = "有已核验的领取记录。" if visible else "没有已核验的领取记录。"
        return ModelResult(content=json.dumps({
            "turn": NEUTRAL.model_copy(update={"narration": narration}).model_dump(mode="json"),
            "state_delta": {"time_advance_minutes": 0},
        }), model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})

    monkeypatch.setattr(fake, "complete", complete)
    result = both(offline, world, state.model_dump(mode="json"), sid, "继续观察", "follow")
    assert result["turn"]["narration"] == (
        "没有已核验的领取记录。" if corrupt else "有已核验的领取记录。")
    assert len(captured) == 2
    for ctx in captured:
        rows = [e for e in ctx["recent_event_semantics"] if e["event_id"] == occurrence]
        assert bool(rows) is not corrupt
        if rows:
            assert rows[0]["known_by_character_ids"] == (["hero", "mira"] if witness else ["hero"])
            assert rows[0]["recorded_actor_key"] == "character:hero"
        assert not ctx.get("shared_opportunity_results")
        assert RULE not in {a["action_id"] for a in ctx["available_rule_actions"]}
    assert (("event", occurrence) in {n.key for n in character_event_graph(
        build_story_graph(world, state), "mira").nodes}) is witness
    assert component(result["world_state"]) == component(state.model_dump(mode="json"))
    assert credit(result["world_state"], "hero") == 1
    assert credit(result["world_state"], "mira") == 0
    assert (result["world_state"]["day_index"], result["world_state"]["minute_of_day"]) == (
        state.day_index, state.minute_of_day)
    assert fake.calls == [4, 4, 6, 6] and calls == [5, 5, 6, 6, 7, 7]


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("fault", ["missing_record", "active_record", "actor", "summary",
    "audience", "unknown_audience", "source", "revision", "duplicate", "legacy",
    "clock", "alias", "participant", "target", "cause", "type", "typed_audience"])
def test_ordinary_claim_retained_projection_rejects_unbound_or_contradictory_evidence(
        offline, monkeypatch, version, fault):
    world, state, occurrence, _, _, _ = ordinary_claim(offline, monkeypatch, version)
    event = next(e for e in state.events if e.id == occurrence)
    record = next(e for e in state.entity_states if e.ref.id == "slot").components[STATE]
    if fault == "missing_record":
        state.entity_states = [e for e in state.entity_states if e.ref.kind != "opportunity"]
    elif fault == "active_record":
        record.data["claimed_turn"] = None
    elif fault == "actor":
        event.actor_ref = EntityRef(kind="character", id="mira")
    elif fault == "summary":
        event.summary = "伪造领取结果"
    elif fault == "audience":
        event.known_by_character_ids = ["mira"]
        event.sync_legacy_event_refs()
    elif fault == "unknown_audience":
        event.known_by_character_ids.append("unknown")
        event.sync_legacy_event_refs()
    elif fault == "source":
        event.source_action_id = "forged"
    elif fault == "revision":
        event.turn_index -= 1
    elif fault == "duplicate":
        state.events.append(event.model_copy(deep=True))
    elif fault == "legacy":
        state.schema_version = 12
    elif fault == "clock":
        event.minute_of_day += 1
    elif fault == "alias":
        event.id = "ordinary-alias"
    elif fault == "participant":
        event.participant_character_ids = ["hero", "mira"]
        event.sync_legacy_event_refs()
    elif fault == "target":
        event.target_refs = [EntityRef(kind="character", id="mira")]
    elif fault == "cause":
        event.caused_by_event_ids = [OPEN]
    elif fault == "type":
        event.event_type = "story_event"
    else:
        event.known_by_refs.append(EntityRef(kind="character", id="unknown"))
    state.events.append(WorldEventRecord(id="unrelated", turn_index=state.turn_index,
                        day_index=state.day_index, minute_of_day=state.minute_of_day,
                        summary="其他已保留事实", known_by_character_ids=["hero"]))
    original = state.model_dump_json()
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))
    for ids in ({e["id"] for e in ctx["recent_events"]},
                {e["event_id"] for e in ctx["recent_event_semantics"]},
                {e.event_id for e in retained_event_semantics(world, state)},
                {n.key[1] for n in build_story_graph(world, state).nodes if n.key[0] == "event"}):
        assert occurrence not in ids and "ordinary-alias" not in ids
        assert "unrelated" in ids
    assert state.model_dump_json() == original


@pytest.mark.parametrize("version", [1, 2])
def test_ordinary_claim_pruned_occurrence_not_reconstructed(offline, monkeypatch, version):
    world, state, occurrence, _, _, _ = ordinary_claim(offline, monkeypatch, version)
    state.turn_index += 1
    state.events = [WorldEventRecord(id=f"newer-{i}", turn_index=state.turn_index,
                        day_index=state.day_index, minute_of_day=state.minute_of_day,
                        summary="较新事实", known_by_character_ids=["hero"]) for i in range(200)]
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))
    assert occurrence not in {e.event_id for e in retained_event_semantics(world, state)}
    assert occurrence not in {e["id"] for e in ctx["recent_events"]}
    assert not claim_available(world, state, "slot")
    assert RULE not in {a["action_id"] for a in ctx["available_rule_actions"]}


@pytest.mark.parametrize("version", [1, 2])
def test_model_generic_event_cannot_impersonate_configured_ordinary_claim(
        offline, monkeypatch, version):
    world, initial = versioned_world(version)
    fake, calls = make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    response(fake, monkeypatch, {"time_advance_minutes": 0, "events": [{
        "id": "rule-" + RULE, "summary": LABEL, "participant_character_ids": ["hero"],
    }]})
    result = both(offline, world, opened["world_state"], sid, "我想与在场同伴谈谈近况", "forged-claim")
    state = WorldState.model_validate(result["world_state"])
    occurrence = f"turn-{state.turn_index}-rule-{RULE}"
    assert occurrence not in {e.id for e in state.events}
    assert occurrence not in {e.event_id for e in retained_event_semantics(world, state)}
    assert component(result["world_state"]) == component(opened["world_state"])
    assert credit(result["world_state"], "hero") == credit(result["world_state"], "mira") == 0
    assert choices(result)["director-opportunity-slot"] == LABEL


def test_ordinary_same_named_claim_rule_without_config_keeps_settlement(offline, monkeypatch):
    world, initial = versioned_world(1)
    world.world_bible.entities = [e for e in world.world_bible.entities if e.ref.kind != "opportunity"]
    fake, calls = make_fake(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    response(fake, monkeypatch, {"time_advance_minutes": 0, "rule_actions": [
        {"action_id": RULE, "summary": LABEL},
    ]})
    result = both(offline, world, initial.model_dump(mode="json"), sid, LABEL, "ordinary-rule")
    state = WorldState.model_validate(result["world_state"])
    occurrence = f"turn-{state.turn_index}-rule-{RULE}"
    assert credit(result["world_state"], "hero") == 1
    assert not opened_ids(result["world_state"])
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))
    assert occurrence in {e["id"] for e in ctx["recent_events"]}
    assert occurrence in {e.event_id for e in retained_event_semantics(world, state)}
    assert not ctx.get("shared_opportunity_results")


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("witness", [True, False])
def test_ordinary_claim_historical_audience_survives_actual_presence_change(
        offline, monkeypatch, version, witness):
    world, state, occurrence, sid, fake, calls = ordinary_claim(
        offline, monkeypatch, version, witness=witness, presence_changes=True)
    response(fake, monkeypatch, {"time_advance_minutes": 15})
    result = both(offline, world, state.model_dump(mode="json"), sid, "等待", "next-day")
    final = WorldState.model_validate(result["world_state"])
    assert (final.day_index, final.minute_of_day) == (3, 5)
    assert any(p.character_id == "mira" and p.location_id == "port"
               for p in final.npc_presence) is not witness
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=final, player_action="观察")))
    row, = [e for e in ctx["recent_event_semantics"] if e["event_id"] == occurrence]
    assert row["known_by_character_ids"] == (["hero", "mira"] if witness else ["hero"])
    assert (("event", occurrence) in {n.key for n in character_event_graph(
        build_story_graph(world, final), "mira").nodes}) is witness
    assert credit(result["world_state"], "hero") == 1
    assert credit(result["world_state"], "mira") == 0
    assert not ctx.get("shared_opportunity_results")
    assert RULE not in {a["action_id"] for a in ctx["available_rule_actions"]}
    assert component(result["world_state"]) == component(state.model_dump(mode="json"))
    assert fake.calls == [4, 4, 6, 6] and calls == [5, 5, 6, 6, 7, 7]
