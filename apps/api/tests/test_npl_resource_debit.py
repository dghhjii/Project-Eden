"""NPL-01: reviewed one-shot resource loss through existing external-effect authority."""
from functools import partial

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import create_database_backup, get_connection, restore_database_backup
from app.repositories.sessions import get_session
from app.schemas import StateDelta, WorldState
from app.services.actor_evidence import actor_known_events
from app.services.external_resource_grant import (
    CONFIG, grant_proposals, grant_legal, read_record, verified_event_ids,
)
from app.services.mock_jev_client import MockJevClient
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.opportunity_rules import open_legal
from app.services.external_pair import proposals_for
from test_external_resource_grant import prepare, KEY, RULE, records, accepted_grants
from test_director_opportunities import both, configure_api
from test_director_decline import response
from test_f6_exit_matrix import seed, ok
from test_local_npc_behavior import offline


def debit_world(resource="supply", label="补给", consumer="使用补给", *, opportunity=False,
                mode="optional", before=2, amount=1):
    world, initial = prepare(opportunity=opportunity, mode=mode, before=before, amount=amount)
    entity = world.world_bible.entities[-1]
    config = entity.components[CONFIG]
    config.schema_version = 4
    config.data.update(operation="debit", attribute_id=resource)
    entity.name = "临时损耗"
    mechanics = world.world_bible.mechanics
    mechanics["attributes"][resource] = mechanics["attributes"].pop("supply")
    mechanics["attributes"][resource]["label"] = label
    mechanics["actions"][RULE]["label"] = consumer
    mechanics["actions"][RULE]["costs"][0]["attribute"] = resource
    values = initial.entity_attributes["character:hero"]
    values[resource] = values.pop("supply")
    return world, initial


@pytest.mark.parametrize("genre,resource,label,consumer,selection", [
    ("historical-fiction", "grain", "粮食", "领取口粮", "local"),
    ("science-fiction", "charge", "电量", "启动终端", "debit:supply"),
    ("science-fiction", "charge", "电量", "启动终端", "no_intervention"),
    ("historical-fiction", "grain", "粮食", "领取口粮", "grant:supply"),
])
def test_npl01_actual_loss_and_later_action(offline, monkeypatch, genre, resource, label, consumer, selection):
    world, initial = debit_world(resource, label, consumer)
    world.world_bible.genre = genre
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    port = None
    if selection != "local":
        reply = {"answers": {"director_opportunity": {"choice": selection, "confidence": .95}},
                 "usage": {"input_tokens": 20, "output_tokens": 2}}
        port = MockJevClient([reply, reply])
        monkeypatch.setattr(main_module, "coordinate_turn",
                            partial(main_module.coordinate_turn, director_port=port))
    sid = seed(world, initial)
    first = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "debit-first")
    state = first["world_state"]
    lost = selection in {"local", "debit:supply"}
    assert state["entity_attributes"]["character:hero"][resource] == (1 if lost else 2)
    assert state["minute_of_day"] == initial.minute_of_day
    assert len(records(state)) == len(accepted_grants(state)) == int(lost)
    assert not any(c["id"].startswith("director-resource-grant-") for c in first["turn"]["choices"])
    if lost:
        event, = accepted_grants(state)
        assert "减少1" in event["summary"] and "所需资源不足" in event["summary"]
        assert event["summary"] in first["turn"]["narration"]
        assert event["known_by_character_ids"] == ["hero"]
        assert not event["participant_character_ids"]
        assert event["id"] not in {e.id for e in actor_known_events(WorldState.model_validate(state), "mira")}
        assert records(state)[0]["before"] == 2 and records(state)[0]["after"] == 1
    response(fake, monkeypatch, {"time_advance_minutes": 0,
                                "rule_actions": [{"action_id": RULE, "summary": consumer}]})
    second = both(offline, world, state, sid, consumer, "debit-consume")
    final = second["world_state"]
    assert final["entity_attributes"]["character:hero"][resource] == (1 if lost else 0)
    assert final["minute_of_day"] == initial.minute_of_day + (0 if lost else 10)
    assert any(e["id"] == f"turn-{final['turn_index']}-rule-{RULE}" for e in final["events"]) == (not lost)
    assert records(final) == records(state) and accepted_grants(final) == accepted_grants(state)
    assert fake.calls == [initial.turn_index]*2 + [initial.turn_index+1]*2
    assert calls == [initial.turn_index+1]*2 + [initial.turn_index+2]*2
    if port is not None:
        assert len(port.calls) == 2
        assert all(set(call.questions["director_opportunity"]["criteria"]) == {
            "debit:" + KEY, "no_intervention"} for call in port.calls)
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": consumer, "request_id": "debit-consume"}).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == final


@pytest.mark.parametrize("defect", ["underflow", "no_crossing", "already_blocked", "wrong_scope",
    "wrong_owner", "not_due", "disabled", "missing_operation", "wrong_operation", "negative_legacy",
    "bool_amount", "pair_field", "missing_consumer"])
def test_npl01_rejects_unsupported_loss(defect):
    world, initial = debit_world()
    final = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index+1).state
    config = world.world_bible.entities[-1].components[CONFIG]
    if defect == "underflow":
        config.data["amount"] = 3
    elif defect == "no_crossing":
        final.entity_attributes["character:hero"]["supply"] = 3
    elif defect == "already_blocked":
        final.entity_attributes["character:hero"]["supply"] = 1
    elif defect == "wrong_scope":
        final.current_location_id = None
    elif defect == "wrong_owner":
        config.data["beneficiary_character_id"] = "mira"
    elif defect == "not_due":
        config.data["not_before_turn"] = final.turn_index + 1
    elif defect == "disabled":
        config.data["mode"] = "no_intervention"
    elif defect == "missing_operation":
        del config.data["operation"]
    elif defect == "wrong_operation":
        config.data["operation"] = "grant"
    elif defect == "negative_legacy":
        config.schema_version = 1
        del config.data["operation"]
        config.data["amount"] = -1
    elif defect == "bool_amount":
        config.data["amount"] = True
    elif defect == "pair_field":
        config.data["paired_opportunity_ids"] = ["slot"]
    else:
        config.data["consumer_rule_id"] = "missing"
    assert not grant_legal(world, final, KEY)
    assert not grant_proposals(world, final) and not proposals_for(world, final)


@pytest.mark.parametrize("bad", [None, -1, 99])
def test_npl01_invalid_original_balance_cannot_be_repaired(bad):
    world, initial = debit_world()
    if bad is None:
        del initial.entity_attributes["character:hero"]["supply"]
    else:
        initial.entity_attributes["character:hero"]["supply"] = bad
    result = StateTransitionService.apply_with_outcome(world, initial,
        StateDelta(time_advance_minutes=0), initial.turn_index + 1, player_action="观察")
    assert result.status == "rejected" and result.state == initial and not result.receipts


def test_npl01_snapshot_forgery_replay_and_shared_cooldown(monkeypatch):
    from app.services.action_executor import ResourceGrantHandler
    world, initial = debit_world(opportunity=True)
    final = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index+1).state
    proposal, = grant_proposals(world, final)
    assert open_legal(world, final, "slot") and not proposals_for(world, final)
    stale = final.model_copy(update={"minute_of_day": final.minute_of_day + 1}, deep=True)
    assert StateTransitionService.apply_director_resource_grant(world, stale, proposal) == (stale, None)
    altered = proposal.model_copy(update={"target_refs": []})
    assert StateTransitionService.apply_director_resource_grant(world, final, altered) == (final, None)
    original = ResourceGrantHandler.handle
    def forged(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        if result.status == "accepted":
            result.candidate_state.entity_attributes["character:hero"]["supply"] = 0
        return result
    with monkeypatch.context() as patch:
        patch.setattr(ResourceGrantHandler, "handle", forged)
        assert StateTransitionService.apply_director_resource_grant(world, final, proposal) == (final, None)
    accepted, event = StateTransitionService.apply_director_resource_grant(world, final, proposal)
    assert event is not None and accepted.entity_attributes["character:hero"]["supply"] == 1
    assert final.entity_attributes["character:hero"]["supply"] == 2
    assert read_record(world, accepted, KEY).after == 1
    assert verified_event_ids(world, accepted) == {event.id}
    assert StateTransitionService.apply_director_resource_grant(world, accepted, proposal) == (accepted, None)
    restored, _ = migrate_world_state(world, accepted.model_dump(mode="json"))
    assert restored == accepted and not grant_proposals(world, restored)
    for elapsed, allowed in [(59, False), (60, True)]:
        later = StateTransitionService.apply_with_outcome(world, restored,
            StateDelta(time_advance_minutes=elapsed), restored.turn_index+1).state
        assert open_legal(world, later, "slot") == allowed
    corrupted = accepted.model_copy(deep=True)
    corrupted.events[-1].summary = "伪造损耗"
    assert not verified_event_ids(world, corrupted) and not grant_proposals(world, corrupted)


def test_npl01_saved_append_rollback_and_restore(offline, monkeypatch):
    world, initial = debit_world()
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    before = get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_debit_append BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'fixture rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    payload = {"player_action": "我想与在场同伴谈谈近况", "request_id": "debit-rollback"}
    assert client.post(url, json=payload).status_code == 500
    after = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[field] == before[field]
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_debit_append")
    result = ok(client.post(url, json=payload))
    assert result["world_state"]["entity_attributes"]["character:hero"]["supply"] == 1
    assert len(records(result["world_state"])) == 1
    committed = get_session(sid)
    assert client.post(url, json=payload).status_code == 409
    backup = create_database_backup()
    with get_connection() as db:
        db.execute("DELETE FROM game_sessions")
    assert restore_database_backup(backup) == 1
    restored = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert restored[field] == committed[field]


def test_npl01_explicit_review_only(api, monkeypatch):
    from test_world_review_lifecycle import install_mock, compile_draft, edit, confirm
    import copy
    world, initial = debit_world()
    source = world.model_dump(mode="json")
    entity = source["world_bible"]["entities"][-1]
    install_mock(monkeypatch, source)
    first = ok(compile_draft(api))
    assert not any(CONFIG in item["components"] for item in first["world"]["world_bible"]["entities"])
    edited = copy.deepcopy(first["world"])
    edited["world_bible"]["entities"].append(entity)
    invalid = copy.deepcopy(edited)
    invalid["world_bible"]["entities"][-1]["components"][CONFIG]["data"]["beneficiary_character_id"] = "mira"
    assert edit(api, first, invalid).status_code == 409
    reviewed = ok(edit(api, first, edited))
    saved = ok(confirm(api, reviewed))
    assert saved["world"]["world_bible"]["entities"][-1]["components"][CONFIG]["schema_version"] == 4


from test_world_review_lifecycle import api


def test_npl01_ordinary_dry_run_cannot_authorize_special_objective_consumer():
    from test_objective_resolution import check_config
    world, initial = debit_world()
    final = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index+1).state
    world.world_bible.mechanics["attributes"]["aptitude"] = {
        "kind": "integer", "label": "能力", "default": 80, "minimum": 0, "maximum": 100,
        "unit": "skill-point"}
    final.entity_attributes["character:hero"]["aptitude"] = 80
    world.world_bible.mechanics["actions"][RULE]["objective_check"] = check_config()
    assert not grant_legal(world, final, KEY) and not grant_proposals(world, final)
