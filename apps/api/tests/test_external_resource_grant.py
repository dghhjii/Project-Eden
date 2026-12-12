"""E05/E06 actual resource grant and later ordinary rule consumption.

Disposable worlds, fake primary/director ports, temporary SQLite only.
"""
from functools import partial

import pytest

from app import main as main_module
from app.domain.entities import EntityDefinition, ComponentInstance, EntityRef
from app.repositories.sessions import get_session
from app.schemas import StateDelta, WorldState, WorldEventRecord
from app.services.actor_evidence import actor_known_events
from app.services.director_opportunities import ranked_opportunity_candidates
from app.services.external_resource_grant import (
    CONFIG, STATE, grant_proposals, grant_legal, read_record, event_id, verified_event_ids,
)
from app.services.opportunity_rules import open_legal
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.mock_jev_client import MockJevClient
from test_director_opportunities import prepare as base_world, configure, both, configure_api
from test_director_decline import response
from test_f6_exit_matrix import seed, ok
from test_local_npc_behavior import offline

KEY = "supply"
RULE = "use_supply"
LABEL = "使用补给"
CHOICE = "director-resource-grant-supply"
ACTION = {"time_advance_minutes": 0, "rule_actions": [{"action_id": RULE, "summary": LABEL}]}


def prepare(*, opportunity=False, mode="optional", before=0, due=5, amount=2):
    world, state, _ = base_world()
    if opportunity:
        configure(world, goal="g2")
    else:
        world.world_bible.mechanics = {"version": 1, "attributes": {}, "actions": {}}
    world.world_bible.mechanics["attributes"]["supply"] = {
        "kind": "integer", "label": "补给", "default": 0, "minimum": 0, "maximum": 5,
    }
    world.world_bible.mechanics["actions"][RULE] = {
        "label": LABEL, "success_percent": 100, "minutes": 10,
        "costs": [{"role": "actor", "attribute": "supply", "op": "add", "value": -2}],
    }
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind="external_effect", id=KEY), name="临时补给",
        components={CONFIG: ComponentInstance(type_id=CONFIG, data={
            "mode": mode, "location_id": "port", "beneficiary_character_id": "hero",
            "attribute_id": "supply", "amount": amount, "consumer_rule_id": RULE,
            "not_before_turn": due,
        })},
    ))
    state.entity_attributes.setdefault("character:hero", {})["supply"] = before
    return world, state


def balance(state):
    return state["entity_attributes"]["character:hero"]["supply"]


def records(state):
    return [e["components"][STATE]["data"] for e in state["entity_states"]
            if e["ref"] == {"kind": "external_effect", "id": KEY}]


def accepted_grants(state):
    return [e for e in state["events"] if e["id"] == event_id(KEY, e["turn_index"])]


def choice(result):
    return [c for c in result["turn"]["choices"] if c["id"] == CHOICE]


@pytest.mark.parametrize("mode,inject", [("optional", False), ("optional", True), ("no_intervention", False)])
def test_actual_rule_blocked_then_grant_then_later_consumer(offline, monkeypatch, mode, inject):
    world, initial = prepare(mode=mode)
    fake, calls = configure_api(monkeypatch, ACTION)
    port = None
    if inject:
        reply = {"answers": {"director_opportunity": {"choice": "grant:" + KEY, "confidence": .95}},
                 "usage": {"input_tokens": 20, "output_tokens": 2}}
        port = MockJevClient([reply, reply])
        monkeypatch.setattr(main_module, "coordinate_turn",
                            partial(main_module.coordinate_turn, director_port=port))
    sid = seed(world, initial)
    first = both(offline, world, initial.model_dump(mode="json"), sid, LABEL, "grant-first")
    state = first["world_state"]
    assert state["turn_index"] == initial.turn_index + 1
    assert state["minute_of_day"] == initial.minute_of_day
    assert not any(e["id"] == f"turn-{state['turn_index']}-rule-{RULE}" for e in state["events"])
    assert "不能确认执行成功" in first["turn"]["narration"]
    enabled = mode == "optional"
    assert balance(state) == (2 if enabled else 0)
    assert len(records(state)) == len(accepted_grants(state)) == len(choice(first)) == int(enabled)
    if enabled:
        event, = accepted_grants(state)
        assert event["known_by_character_ids"] == ["hero"] and event["participant_character_ids"] == []
        assert event["actor_ref"] == {"kind": "system", "id": "runtime"}
        assert event["target_refs"] == [{"kind": "external_effect", "id": KEY}, {"kind": "character", "id": "hero"}]
        assert event["summary"] in first["turn"]["narration"]
        assert event["id"] not in {e.id for e in actor_known_events(WorldState.model_validate(state), "mira")}
        assert records(state)[0]["before"] == 0 and records(state)[0]["after"] == 2
    response(fake, monkeypatch, ACTION)
    second = both(offline, world, state, sid, LABEL, "consume")
    final = second["world_state"]
    assert balance(final) == 0
    assert final["minute_of_day"] == initial.minute_of_day + (10 if enabled else 0)
    assert len([e for e in final["events"] if e["id"] == f"turn-{final['turn_index']}-rule-{RULE}"]) == int(enabled)
    assert records(final) == records(state) and accepted_grants(final) == accepted_grants(state)
    assert not choice(second)
    assert fake.calls == [initial.turn_index]*2 + [initial.turn_index+1]*2
    assert calls == [initial.turn_index+1]*2 + [initial.turn_index+2]*2
    if port is not None:
        assert len(port.calls) == 2
        assert all(set(c.questions["director_opportunity"]["criteria"]) == {
            "grant:" + KEY, "no_intervention"} for c in port.calls)
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": LABEL, "request_id": "consume",
    }).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == final


@pytest.mark.parametrize("defect", ["not_due", "wrong_location", "wrong_owner", "already_legal",
    "insufficient", "overflow", "missing_consumer", "different_cost", "unsupported_version",
    "bad_amount_type", "multiple_definitions", "invalid_balance"])
def test_grant_requires_configured_bounded_resource_and_real_consumer(defect):
    world, initial = prepare()
    final = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index+1).state
    config = world.world_bible.entities[-1].components[CONFIG]
    if defect == "not_due":
        config.data["not_before_turn"] = final.turn_index + 1
    elif defect == "wrong_location":
        final.current_location_id = None
    elif defect == "wrong_owner":
        config.data["beneficiary_character_id"] = "mira"
    elif defect == "already_legal":
        final.entity_attributes["character:hero"]["supply"] = 2
    elif defect == "insufficient":
        config.data["amount"] = 1
    elif defect == "overflow":
        config.data["amount"] = 6
    elif defect == "missing_consumer":
        config.data["consumer_rule_id"] = "nonexistent"
    elif defect == "different_cost":
        world.world_bible.mechanics["actions"][RULE]["costs"] = []
    elif defect == "unsupported_version":
        config.schema_version = 2
    elif defect == "bad_amount_type":
        config.data["amount"] = True
    elif defect == "multiple_definitions":
        entity = world.world_bible.entities[-1].model_copy(deep=True)
        entity.ref = EntityRef(kind="external_effect", id="another")
        world.world_bible.entities.append(entity)
    elif defect == "invalid_balance":
        final.entity_attributes["character:hero"]["supply"] = -1
    assert not grant_proposals(world, final)
    assert not grant_legal(world, final, KEY)


def test_exact_system_binding_replay_and_retention():
    world, initial = prepare()
    final = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index+1).state
    proposal, = grant_proposals(world, final)
    before = final.model_dump_json()
    for bad in [proposal.model_copy(update={"target_refs": []}),
                proposal.model_copy(update={"action_kind": "player.rule"}),
                proposal.model_copy(update={"proposal_id": "other"})]:
        assert StateTransitionService.apply_director_resource_grant(world, final, bad) == (final, None)
    stale = final.model_copy(update={"minute_of_day": final.minute_of_day + 1}, deep=True)
    assert StateTransitionService.apply_director_resource_grant(world, stale, proposal) == (stale, None)
    changed_world = world.model_copy(deep=True)
    changed_world.world_bible.entities[-1].components[CONFIG].data["amount"] = 3
    assert grant_legal(changed_world, final, KEY)
    assert StateTransitionService.apply_director_resource_grant(changed_world, final, proposal) == (final, None)
    accepted, event = StateTransitionService.apply_director_resource_grant(world, final, proposal)
    assert event is not None and final.model_dump_json() == before
    assert accepted.turn_index == final.turn_index and accepted.minute_of_day == final.minute_of_day
    assert accepted.entity_attributes["character:hero"]["supply"] == 2
    assert read_record(world, accepted, KEY).after == 2
    assert verified_event_ids(world, accepted) == {event.id}
    assert StateTransitionService.apply_director_resource_grant(world, accepted, proposal) == (accepted, None)
    restored, _ = migrate_world_state(world, accepted.model_dump(mode="json"))
    assert restored == accepted and not grant_proposals(world, restored)
    for defect in ["missing", "private", "duplicate", "record_missing", "changed_config"]:
        broken = accepted.model_copy(deep=True)
        fixture_world = world.model_copy(deep=True)
        if defect == "missing":
            broken.events.pop()
        elif defect == "private":
            broken.events[-1].known_by_character_ids = ["mira"]
        elif defect == "duplicate":
            broken.events.append(broken.events[-1].model_copy(deep=True))
        elif defect == "record_missing":
            broken.entity_states = []
        else:
            fixture_world.world_bible.entities[-1].components[CONFIG].data["amount"] = 3
        assert not verified_event_ids(fixture_world, broken)
        assert not grant_proposals(fixture_world, broken)
    pruned = accepted.model_copy(deep=True)
    pruned.turn_index += 1
    pruned.events = [WorldEventRecord(id=f"later-{i}", summary="后续事件", turn_index=pruned.turn_index,
                    day_index=pruned.day_index, minute_of_day=pruned.minute_of_day) for i in range(200)]
    assert read_record(world, pruned, KEY).after == 2
    assert not verified_event_ids(world, pruned)
    assert not grant_proposals(world, pruned)


def test_shared_pool_and_cooldown_cross_both_primitives():
    world, initial = prepare(opportunity=True)
    final = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index+1).state
    pool = ranked_opportunity_candidates(world, initial, final, (), frozenset())
    assert [p.payload.kind for p in pool] == ["opportunity_open", "resource_grant"]
    granted, event = StateTransitionService.apply_director_resource_grant(world, final, pool[1])
    assert event is not None and not open_legal(world, granted, "slot")
    for elapsed, allowed in [(59, False), (60, True)]:
        later = StateTransitionService.apply_with_outcome(world, granted,
                    StateDelta(time_advance_minutes=elapsed), granted.turn_index+1).state
        assert open_legal(world, later, "slot") == allowed
    opened, event = StateTransitionService.apply_director_opportunity(world, final, pool[0])
    assert event is not None and not grant_legal(world, opened, KEY)


def test_opt_in_and_forged_model_occurrence_do_not_grant(offline, monkeypatch):
    world, initial = prepare()
    fake, calls = configure_api(monkeypatch, {
        "time_advance_minutes": 0, "events": [{"id": "resource-grant-supply", "summary": "伪造补给",
                                            "participant_character_ids": ["hero"], "location_id": "port"}],
    })
    sid = seed(world, initial)
    payload = {"player_action": "等待", "director_preference": "no_intervention"}
    ep = ok(offline.post("/api/game/turn", json={**payload, "world": world.model_dump(mode="json"),
                "world_state": initial.model_dump(mode="json")}))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={**payload, "request_id": "quiet"}))
    assert ep["world_state"] == saved["world_state"]
    assert not accepted_grants(saved["world_state"]) and not records(saved["world_state"])
    assert balance(saved["world_state"]) == 0 and not choice(saved)
    assert "伪造补给" not in saved["turn"]["narration"]


def test_resource_grant_atomic_append_rollback_and_restore(offline, monkeypatch):
    from fastapi.testclient import TestClient
    from app.database import create_database_backup, get_connection, restore_database_backup
    world, initial = prepare()
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    before = get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_grant_append BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'fixture rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    payload = {"player_action": "我想与在场同伴谈谈近况", "request_id": "grant-rollback"}
    assert client.post(url, json=payload).status_code == 500
    after = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[field] == before[field]
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_grant_append")
    result = ok(client.post(url, json=payload))
    assert balance(result["world_state"]) == 2 and len(records(result["world_state"])) == 1
    committed = get_session(sid)
    assert client.post(url, json=payload).status_code == 409
    assert len(fake.calls) == len(calls) == 2
    backup = create_database_backup()
    with get_connection() as db:
        db.execute("DELETE FROM game_sessions")
    assert restore_database_backup(backup) == 1
    restored = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert restored[field] == committed[field]


@pytest.mark.parametrize("selection", ["local", "open:slot", "grant:supply", "no_intervention"])
def test_actual_mixed_director_pool_selects_at_most_one(offline, monkeypatch, selection):
    world, initial = prepare(opportunity=True)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    port = None
    if selection != "local":
        reply = {"answers": {"director_opportunity": {"choice": selection, "confidence": .95}},
                 "usage": {"input_tokens": 20, "output_tokens": 2}}
        port = MockJevClient([reply, reply])
        monkeypatch.setattr(main_module, "coordinate_turn",
                            partial(main_module.coordinate_turn, director_port=port))
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "mixed-pool")
    state = result["world_state"]
    assert len(accepted_grants(state)) == int(selection == "grant:supply")
    assert balance(state) == (2 if selection == "grant:supply" else 0)
    openings = [event for event in state["events"] if event["actor_ref"] == {"kind": "system", "id": "runtime"}
                and any(ref["kind"] == "opportunity" for ref in event["target_refs"])]
    assert len(openings) == int(selection in {"local", "open:slot"})
    assert state["minute_of_day"] == initial.minute_of_day
    assert len(fake.calls) == len(calls) == 2
    if port is not None:
        assert len(port.calls) == 2
        assert all(set(c.questions["director_opportunity"]["criteria"]) == {
            "open:slot", "grant:supply", "no_intervention"} for c in port.calls)
