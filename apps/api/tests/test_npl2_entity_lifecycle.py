"""N02 reviewed item lifecycle: F2/F3, action eligibility and transaction acceptance.

Only synthesized worlds, fake primary and isolated test session databases.
"""
import pytest
from fastapi.testclient import TestClient

from app.database import get_connection
from app.domain.entities import EntityDefinition, EntityProvenance, EntityRef, ComponentInstance
from app.schemas import WorldEventRecord, WorldState
from app.services import npl_entity_capabilities as item
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.repositories.sessions import get_session
from test_director_opportunities import both, configure_api, prepare as prepare_world
from test_f6_exit_matrix import seed
from test_local_npc_behavior import offline


def evidence(state, event_id, turn):
    return WorldEventRecord(
        id=event_id, turn_index=turn, event_type="story_event",
        summary="Reviewed fictional scene evidence", location_id="port",
        known_by_character_ids=["hero"], participant_character_ids=[],
        importance=1, world_time=state.world_time,
        day_index=state.day_index, minute_of_day=state.minute_of_day,
    )


def fixture():
    world, initial, _ = prepare_world()
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind="item", id="ordinary-letter"),
        name="场景信件", provenance=EntityProvenance(
            source_kind="creative_addition", note="Manually reviewed ordinary item"),
        components={item.CONFIG: ComponentInstance(type_id=item.CONFIG, data={
            "mode": "optional", "location_id": "port", "not_before_turn": 5,
            "source_event_id": "reviewed-letter-appears",
            "changed_event_id": "reviewed-letter-opened",
            "departure_event_id": "reviewed-letter-stored",
        })},
    ))
    initial.events.append(evidence(initial, "reviewed-letter-appears", 3))
    return world, initial


def advance_with_evidence(state, event_id):
    next_state = state.model_copy(deep=True)
    next_state.turn_index += 2
    next_state.events.append(evidence(state, event_id, state.turn_index + 1))
    return WorldState.model_validate(next_state.model_dump(mode="json"))


def test_actual_saved_ephemeral_introduction_and_item_visibility(offline, monkeypatch):
    world, initial = fixture()
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    assert item.visible_items(world, initial) == ()
    result = both(offline, world, initial.model_dump(mode="json"), sid,
                  "我想与在场同伴谈谈近况", "n02-item-introduction")
    snapshot = result["world_state"]
    final = WorldState.model_validate(snapshot)
    assert final.turn_index == initial.turn_index + 1
    assert len([e for e in final.entity_states if e.ref.storage_key == "item:ordinary-letter"]) == 1
    assert item.available(world, final, "ordinary-letter")
    assert [ref.storage_key for ref in item.visible_items(world, final)] == ["item:ordinary-letter"]
    assert any(e.id == item._identity("ordinary-letter", "introduce") for e in final.events)
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "n02-item-introduction"}).status_code == 409


def test_all_three_reviewed_entity_phases_and_fail_closed_replay():
    world, initial = fixture()
    item.validate_lifecycle_definitions(world)
    state = initial.model_copy(update={"turn_index": initial.turn_index + 1}, deep=True)
    prior = state.model_dump_json()
    proposals = item.proposals_for(world, state)
    assert len(proposals) == 1 and proposals[0].payload.operation == "introduce"
    corrupted = proposals[0].model_copy(update={"payload": proposals[0].payload.model_copy(
        update={"config_digest": "0" * 64})})
    assert StateTransitionService.apply_director_entity_lifecycle(world, state, corrupted) == (state, None)
    assert state.model_dump_json() == prior
    introduced, entry = StateTransitionService.apply_director_entity_lifecycle(world, state, proposals[0])
    assert entry is not None and item.available(world, introduced, "ordinary-letter")
    assert not item.proposals_for(world, introduced)
    # A new, independently accepted causal source exists only after appearance.
    next_state = advance_with_evidence(introduced, "reviewed-letter-opened")
    change, = item.proposals_for(world, next_state)
    assert change.payload.operation == "state_change"
    changed, changed_event = StateTransitionService.apply_director_entity_lifecycle(world, next_state, change)
    assert changed_event is not None and item.available(world, changed, "ordinary-letter")
    last = advance_with_evidence(changed, "reviewed-letter-stored")
    depart, = item.proposals_for(world, last)
    assert depart.payload.operation == "depart"
    departed, departed_event = StateTransitionService.apply_director_entity_lifecycle(world, last, depart)
    assert departed_event is not None
    assert not item.available(world, departed, "ordinary-letter")
    assert item.visible_items(world, departed) == ()
    assert not item.proposals_for(world, departed)
    assert sum(e.ref.storage_key == "item:ordinary-letter" for e in departed.entity_states) == 1
    assert StateTransitionService.apply_director_entity_lifecycle(world, departed, depart) == (departed, None)
    restored, migrated = migrate_world_state(world, departed.model_dump(mode="json"))
    assert restored == departed and not migrated


def test_saved_lifecycle_append_failure_rolls_back_entire_turn(offline, monkeypatch):
    from app.main import app
    world, initial = fixture()
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    before = get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER n02_item_reject_append BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'n02 injected rollback'); END")
    client = TestClient(app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    payload = {"player_action": "我想与在场同伴谈谈近况", "request_id": "n02-item-rollback"}
    try:
        assert client.post(url, json=payload).status_code == 500
        after = get_session(sid)
        for field in ("world_state", "runtime_metadata", "history", "turn_count"):
            assert after[field] == before[field]
    finally:
        with get_connection() as db:
            db.execute("DROP TRIGGER IF EXISTS n02_item_reject_append")
    accepted = client.post(url, json=payload)
    assert accepted.status_code == 200, accepted.text
    final = get_session(sid)["world_state"]
    assert item.available(world, final, "ordinary-letter")
    assert client.post(url, json=payload).status_code == 409


def test_invalid_authored_state_and_review_scope_rejected_without_repair():
    world, initial = fixture()
    state = initial.model_copy(update={"turn_index": initial.turn_index + 1}, deep=True)
    proposal, = item.proposals_for(world, state)
    original = state.model_dump_json()
    for field, value in (("base_digest", "0" * 64), ("config_digest", "0" * 64)):
        forged = proposal.model_copy(update={"payload": proposal.payload.model_copy(update={field: value})})
        assert StateTransitionService.apply_director_entity_lifecycle(world, state, forged) == (state, None)
    corrupt = state.model_copy(deep=True)
    corrupt.entity_states.append(item.EntityState(ref=EntityRef(kind="item", id="ordinary-letter"),
        components={item.STATE: ComponentInstance(type_id=item.STATE, data={
            "phase": "depart", "config_digest": "0" * 64, "accepted_turn": state.turn_index})}))
    with pytest.raises(ValueError):
        migrate_world_state(world, corrupt)
    assert state.model_dump_json() == original
    world.world_bible.entities[-1].attribute_schema["energy"] = {"key": "energy", "default": 0}
    with pytest.raises((ValueError, TypeError)):
        item.validate_lifecycle_definitions(world)


def test_actual_preconditions_consume_item_presence_not_just_definition():
    from app.domain.actions import ActionProposal, ActionRequest, RuleActionPayload
    from app.services.action_preconditions import (
        build_action_validation_context, validate_action_preconditions,
    )
    world, initial = fixture()
    state = initial.model_copy(update={"turn_index": initial.turn_index + 1}, deep=True)
    item_ref = EntityRef(kind="item", id="ordinary-letter")
    actor = EntityRef(kind="character", id="hero")
    def reasons(snapshot):
        request = ActionRequest(
            action_id="inspect-item", intent="Inspect reviewed item",
            actor_ref=actor, target_refs=[item_ref], requested_by="player",
            expected_turn_index=snapshot.turn_index, rule_version=1,
        )
        proposal = ActionProposal(
            proposal_id="inspect-item", action_id="inspect-item",
            action_kind="player.rule", target_refs=[item_ref],
            payload=RuleActionPayload(rule_id="inspect-item"),
        )
        context = build_action_validation_context(world, snapshot)
        return {issue.code for issue in validate_action_preconditions(context, request, proposal).issues}
    assert "item_not_available" in reasons(state)
    proposal, = item.proposals_for(world, state)
    introduced, event = StateTransitionService.apply_director_entity_lifecycle(world, state, proposal)
    assert event is not None
    assert "item_not_available" not in reasons(introduced)
    moved = advance_with_evidence(introduced, "reviewed-letter-opened")
    changed, _ = StateTransitionService.apply_director_entity_lifecycle(
        world, moved, item.proposals_for(world, moved)[0])
    departing = advance_with_evidence(changed, "reviewed-letter-stored")
    departed, _ = StateTransitionService.apply_director_entity_lifecycle(
        world, departing, item.proposals_for(world, departing)[0])
    assert "item_not_available" in reasons(departed)


def test_orphan_lifecycle_event_must_not_be_interpreted_as_presence():
    world, initial = fixture()
    corrupt = initial.model_copy(deep=True)
    corrupt.events.append(evidence(initial, item._identity("ordinary-letter", "introduce"), 4))
    with pytest.raises(ValueError, match="without durable"):
        migrate_world_state(world, corrupt)
    assert not item.available(world, initial, "ordinary-letter")


def test_ninth_lifecycle_definition_exceeds_authority_limit_and_cannot_settle():
    """Eight independently reviewed definitions are legal; a ninth fails closed."""
    world, initial = fixture()
    state = initial.model_copy(update={"turn_index": initial.turn_index + 1}, deep=True)
    source = next(entity for entity in world.world_bible.entities
                  if item.CONFIG in entity.components)
    for count in range(2, 9):
        copy = source.model_copy(deep=True)
        copy.ref = EntityRef(kind="item", id=f"ordinary-item-{count}")
        config = copy.components[item.CONFIG].data
        config["source_event_id"] = f"reviewed-item-{count}-introduce"
        config["changed_event_id"] = f"reviewed-item-{count}-change"
        config["departure_event_id"] = f"reviewed-item-{count}-depart"
        world.world_bible.entities.append(copy)
    assert len(item.definitions(world)) == 8
    item.validate_lifecycle_definitions(world)
    candidate, = item.proposals_for(world, state)

    ninth = source.model_copy(deep=True)
    ninth.ref = EntityRef(kind="item", id="ordinary-item-9")
    ninth_config = ninth.components[item.CONFIG].data
    ninth_config["source_event_id"] = "reviewed-item-9-introduce"
    ninth_config["changed_event_id"] = "reviewed-item-9-change"
    ninth_config["departure_event_id"] = "reviewed-item-9-depart"
    world.world_bible.entities.append(ninth)
    assert len(item.definitions(world)) == 9

    with pytest.raises(ValueError, match="too many lifecycle entities"):
        item.validate_lifecycle_definitions(world)
    assert item.proposals_for(world, state) == ()
    with pytest.raises(ValueError, match="invalid lifecycle proposal"):
        item.request_for(world, state, candidate)

    before = state.model_dump_json()
    settled, event = StateTransitionService.apply_director_entity_lifecycle(
        world, state, candidate
    )
    assert settled == state and event is None
    assert state.model_dump_json() == before
    with pytest.raises(ValueError, match="too many lifecycle definitions"):
        migrate_world_state(world, state)
