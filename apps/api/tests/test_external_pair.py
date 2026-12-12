"""E07 pair selection, true downstream consumption, atomicity and replay."""
from functools import partial

import pytest

from app import main as main_module
from app.domain.actions import ActionProposal, OpportunityOpenPayload, ResourceGrantPayload
from app.domain.entities import EntityRef
from app.repositories.sessions import get_session
from app.schemas import StateDelta, WorldEventRecord, WorldState
from app.services import external_pair as pair, external_resource_grant as grant, opportunity_rules as op
from app.services.director_opportunities import ranked_opportunity_candidates
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.mock_jev_client import MockJevClient
from app.services.shared_opportunity_evidence import shared_claim_evidence
from test_external_resource_grant import prepare as base, balance, records, accepted_grants, choice, ACTION, LABEL
from test_director_opportunities import both, configure_api, LABEL as CLAIM
from test_director_decline import response
from test_f6_exit_matrix import seed, ok
from test_local_npc_behavior import offline

KEY = "supply"
SLOT = "slot"


def prepare():
    world, state = base(opportunity=True)
    component = world.world_bible.entities[-1].components[grant.CONFIG]
    component.schema_version = 2
    component.data["paired_opportunity_id"] = SLOT
    return world, state


def final_snapshot(world, initial):
    return StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index + 1).state


def openings(snapshot):
    return [e for e in snapshot["events"] if e["id"] == op.event_id(SLOT, e["turn_index"])]


def assert_pair(snapshot, enabled):
    assert balance(snapshot) == (2 if enabled else 0)
    assert len(records(snapshot)) == len(accepted_grants(snapshot)) == len(openings(snapshot)) == int(enabled)
    assert len([e for e in snapshot["entity_states"] if e["ref"] == {"kind": "opportunity", "id": SLOT}]) == int(enabled)


@pytest.mark.parametrize("selection", ["local", "pair:supply", "no_intervention", "grant:supply", "open:slot"])
def test_actual_pair_selection_and_both_later_consumers(offline, monkeypatch, selection):
    world, initial = prepare()
    fake, calls = configure_api(monkeypatch, ACTION)
    port = None
    if selection != "local":
        answer = {"answers": {"director_opportunity": {"choice": selection, "confidence": .95}},
                  "usage": {"input_tokens": 20, "output_tokens": 2}}
        port = MockJevClient([answer, answer])
        monkeypatch.setattr(main_module, "coordinate_turn",
                            partial(main_module.coordinate_turn, director_port=port))
    sid = seed(world, initial)
    first = both(offline, world, initial.model_dump(mode="json"), sid, LABEL, "pair")
    state = first["world_state"]
    enabled = selection in {"local", "pair:supply"}
    assert_pair(state, enabled)
    assert state["minute_of_day"] == initial.minute_of_day
    assert state["turn_index"] == initial.turn_index + 1
    assert len(choice(first)) == int(enabled)
    assert len([c for c in first["turn"]["choices"] if c["id"] == "director-opportunity-slot"]) == int(enabled)
    if port is not None:
        assert len(port.calls) == 2
        assert all(set(c.questions["director_opportunity"]["criteria"]) == {
            "pair:supply", "no_intervention"} for c in port.calls)
    if not enabled:
        return
    a, = openings(state)
    g, = accepted_grants(state)
    assert a["turn_index"] == g["turn_index"] and a["minute_of_day"] == g["minute_of_day"]
    assert a["known_by_character_ids"] == g["known_by_character_ids"] == ["hero"]
    assert a["summary"] in first["turn"]["narration"] and g["summary"] in first["turn"]["narration"]
    response(fake, monkeypatch, ACTION)
    consumed = both(offline, world, state, sid, LABEL, "debit")
    after = consumed["world_state"]
    assert balance(after) == 0 and after["minute_of_day"] == initial.minute_of_day + 10
    assert any(e["id"] == f"turn-{after['turn_index']}-rule-use_supply" for e in after["events"])
    claimed = both(offline, world, after, sid, CLAIM, "claim")
    done = claimed["world_state"]
    assert done["entity_attributes"]["character:hero"]["credit"] == 1
    assert balance(done) == 0 and openings(done) == openings(state)
    assert records(done) == records(state) and accepted_grants(done) == accepted_grants(state)
    assert offline.post(f"/api/sessions/{sid}/turns", json={"player_action": CLAIM, "request_id": "claim"}).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == done


@pytest.mark.parametrize("defect", ["not_due", "grant_not_due", "location", "owner", "overlap", "insufficient",
    "already_legal", "overflow", "missing_consumer", "wrong_slot", "unsupported_slot", "mode", "event_capacity"])
def test_pair_rejects_either_invalid_leg_without_standalone_fallback(defect):
    world, initial = prepare()
    final = final_snapshot(world, initial)
    slot = world.world_bible.entities[-2].components[op.CONFIG]
    supply = world.world_bible.entities[-1].components[grant.CONFIG]
    if defect == "not_due": slot.data["not_before_turn"] = final.turn_index + 1
    elif defect == "grant_not_due": supply.data["not_before_turn"] = final.turn_index + 1
    elif defect == "location": final.current_location_id = None
    elif defect == "owner": supply.data["beneficiary_character_id"] = "mira"
    elif defect == "overlap": world.world_bible.mechanics["actions"]["opportunity_slot"]["success_effects"][0]["attribute"] = "supply"
    elif defect == "insufficient": supply.data["amount"] = 1
    elif defect == "already_legal": final.entity_attributes["character:hero"]["supply"] = 2
    elif defect == "overflow": supply.data["amount"] = 6
    elif defect == "missing_consumer": supply.data["consumer_rule_id"] = "missing"
    elif defect == "wrong_slot": supply.data["paired_opportunity_id"] = "absent"
    elif defect == "unsupported_slot": slot.schema_version = 3
    elif defect == "mode": supply.data["mode"] = "no_intervention"
    elif defect == "event_capacity":
        final.events = [WorldEventRecord(id=f"fixture-{i}", summary="fixture", turn_index=final.turn_index,
                         day_index=final.day_index, minute_of_day=final.minute_of_day) for i in range(199)]
    before = final.model_dump_json()
    assert pair.proposal_for(world, final) is None
    assert not ranked_opportunity_candidates(world, initial, final, (), frozenset())
    assert final.model_dump_json() == before


def test_exact_pair_binding_replay_and_partial_record_fence():
    world, initial = prepare()
    final = final_snapshot(world, initial)
    p = pair.proposal_for(world, final)
    assert p is not None and op.open_legal(world, final, SLOT) and grant.grant_legal(world, final, KEY)
    assert not grant.grant_proposals(world, final)
    before = final.model_dump_json()
    opening = ActionProposal(action_id=op.event_id(SLOT, final.turn_index),
        proposal_id=op.event_id(SLOT, final.turn_index), action_kind="system.opportunity_open",
        target_refs=[EntityRef(kind="opportunity", id=SLOT)], location_ref=p.location_ref,
        payload=OpportunityOpenPayload(opportunity_id=SLOT, base_digest=p.payload.base_digest))
    assert StateTransitionService.apply_director_opportunity(world, final, opening) == (final, None)
    supply = ActionProposal(action_id=p.action_id, proposal_id=p.proposal_id, action_kind="system.resource_grant",
        target_refs=p.target_refs[1:], location_ref=p.location_ref,
        payload=ResourceGrantPayload(grant_id=KEY, base_digest=p.payload.base_digest,
                                    config_digest=p.payload.config_digest))
    assert StateTransitionService.apply_director_resource_grant(world, final, supply) == (final, None)
    for bad in [p.model_copy(update={"target_refs": p.target_refs[:-1]}),
                p.model_copy(update={"action_kind": "player.rule"}),
                p.model_copy(update={"payload": p.payload.model_copy(update={"mechanism_digest": "0"*64})})]:
        assert StateTransitionService.apply_director_external_pair(world, final, bad) == (final, ())
    stale = final.model_copy(update={"minute_of_day": final.minute_of_day + 1}, deep=True)
    assert StateTransitionService.apply_director_external_pair(world, stale, p) == (stale, ())
    changed = world.model_copy(deep=True)
    changed.world_bible.entities[-2].components[op.CONFIG].data["duration_minutes"] += 1
    assert pair.proposal_for(changed, final) is not None
    assert StateTransitionService.apply_director_external_pair(changed, final, p) == (final, ())
    accepted, events = StateTransitionService.apply_director_external_pair(world, final, p)
    assert len(events) == 2 and final.model_dump_json() == before
    assert_pair(accepted.model_dump(mode="json"), True)
    assert op.claim_available(world, accepted, SLOT)
    assert StateTransitionService.apply_director_external_pair(world, accepted, p) == (accepted, ())
    restored, _ = migrate_world_state(world, accepted.model_dump(mode="json"))
    assert restored == accepted
    for defect in ["slot_record", "grant_record", "opening", "grant_event", "duplicate", "changed_config"]:
        broken = accepted.model_copy(deep=True)
        w = world.model_copy(deep=True)
        if defect == "slot_record": broken.entity_states = [e for e in broken.entity_states if e.ref.kind != "opportunity"]
        elif defect == "grant_record": broken.entity_states = [e for e in broken.entity_states if e.ref.kind != "external_effect"]
        elif defect == "opening": broken.events = [e for e in broken.events if e.id != events[0].id]
        elif defect == "grant_event": broken.events.pop()
        elif defect == "duplicate": broken.events.append(events[1].model_copy(deep=True))
        elif defect == "changed_config": w.world_bible.entities[-2].components[op.CONFIG].data["duration_minutes"] += 1
        assert not pair.proposal_for(w, broken) and not op.claim_available(w, broken, SLOT)
        assert not grant.verified_event_ids(w, broken)
        assert events[0].id not in shared_claim_evidence(w, broken)[0]
    pruned = accepted.model_copy(deep=True)
    pruned.turn_index += 1
    pruned.events = [WorldEventRecord(id=f"later-{i}", summary="fixture", turn_index=pruned.turn_index,
                    day_index=pruned.day_index, minute_of_day=pruned.minute_of_day) for i in range(200)]
    assert pair.read_pair_records(world, pruned, KEY)[0].opened_turn == accepted.turn_index
    assert not pair.proposal_for(world, pruned) and not grant.verified_event_ids(world, pruned)


def test_pair_f2_fault_is_atomic(monkeypatch):
    from app.services.action_executor import ExternalPairHandler
    world, initial = prepare()
    final = final_snapshot(world, initial)
    p = pair.proposal_for(world, final)
    actual = ExternalPairHandler.handle
    def partial_result(self, context, request, proposal, checks):
        result = actual(self, context, request, proposal, checks)
        result.candidate_state.entity_states.pop()
        return result
    monkeypatch.setattr(ExternalPairHandler, "handle", partial_result)
    before = final.model_dump_json()
    assert StateTransitionService.apply_director_external_pair(world, final, p) == (final, ())
    assert final.model_dump_json() == before


def test_explicit_opt_out_and_atomic_append_rollback_restore(offline, monkeypatch):
    from fastapi.testclient import TestClient
    from app.database import create_database_backup, get_connection, restore_database_backup
    world, initial = prepare()
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    quiet = {"player_action": "我想与在场同伴谈谈近况", "director_preference": "no_intervention"}
    ep = ok(offline.post("/api/game/turn", json={**quiet, "world": world.model_dump(mode="json"),
                   "world_state": initial.model_dump(mode="json")}))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={**quiet, "request_id": "quiet"}))
    assert ep["world_state"] == saved["world_state"]
    assert_pair(saved["world_state"], False)
    before = get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_pair BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'fixture rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    payload = {"player_action": "我想与在场同伴谈谈近况", "request_id": "pair-rollback"}
    assert client.post(url, json=payload).status_code == 500
    after = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[field] == before[field]
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_pair")
    result = ok(client.post(url, json=payload))
    assert_pair(result["world_state"], True)
    committed = get_session(sid)
    assert client.post(url, json=payload).status_code == 409
    backup = create_database_backup()
    with get_connection() as db:
        db.execute("DELETE FROM game_sessions")
    assert restore_database_backup(backup) == 1
    restored = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert restored[field] == committed[field]


def test_actual_retention_cut_between_pair_occurrences_preserves_live_slot():
    world, initial = prepare()
    final = final_snapshot(world, initial)
    p = pair.proposal_for(world, final)
    accepted, events = StateTransitionService.apply_director_external_pair(world, final, p)
    # A full synthetic ledger: opening then grant then newer occurrences.
    # Apply a real F3 transition that removes only its oldest opening.
    accepted.turn_index += 1
    accepted.events = list(events) + [
        WorldEventRecord(id=f"later-{i}", summary="fixture", turn_index=accepted.turn_index,
                         day_index=accepted.day_index, minute_of_day=accepted.minute_of_day)
        for i in range(198)]
    result = StateTransitionService.apply_with_outcome(
        world, accepted, StateDelta(time_advance_minutes=0, events=[
            {"id": "retention-cut", "summary": "保留边界", "location_id": "port",
             "participant_character_ids": ["hero"]}]), accepted.turn_index + 1)
    cut = result.state
    assert result.status == "accepted"
    assert len(cut.events) == 200 and cut.events[0].id == events[1].id
    assert events[0].id not in {e.id for e in cut.events}
    assert op.claim_available(world, cut, SLOT)
    assert not pair.proposal_for(world, cut)
    assert grant.verified_event_ids(world, cut) == {events[1].id}
    assert events[0].id not in shared_claim_evidence(world, cut)[0]
    # A missing grant with the earlier opening still retained is not this cut.
    reverse = cut.model_copy(deep=True)
    reverse.events[0] = events[0]
    assert not op.claim_available(world, reverse, SLOT)
    assert not pair.proposal_for(world, reverse)
    # Nor is an arbitrary missing opening in a small ledger.
    missing = cut.model_copy(deep=True)
    missing.events.pop()
    assert not op.claim_available(world, missing, SLOT)


def test_primitive_write_set_rejects_extra_balance_change(monkeypatch):
    world, initial = prepare()
    final = final_snapshot(world, initial)
    p = pair.proposal_for(world, final)
    actual = grant.grant_candidate
    def injected(world, state, key):
        prepared = actual(world, state, key)
        prepared.entity_attributes["character:hero"]["credit"] += 1
        return prepared
    monkeypatch.setattr(grant, "grant_candidate", injected)
    before = final.model_dump_json()
    assert StateTransitionService.apply_director_external_pair(world, final, p) == (final, ())
    assert final.model_dump_json() == before
