"""E07 bounded composition: actual saved/ephemeral choice and reload."""
from functools import partial

import pytest

from app import main as main_module
from app.domain.entities import EntityRef
from app.services import external_pair as pair, external_resource_grant as grant, opportunity_rules as op
from app.services.director_opportunities import ranked_opportunity_candidates
from app.services.mock_jev_client import MockJevClient
from app.services.state_transition import StateTransitionService, migrate_world_state
from test_external_pair import prepare as static, final_snapshot, KEY, SLOT
from test_external_resource_grant import ACTION, LABEL, balance, records, accepted_grants
from test_director_opportunities import both, configure_api, LABEL as CLAIM
from test_f6_exit_matrix import seed
from test_director_decline import response
from test_local_npc_behavior import offline


def add_slot(world, key, duration=120, *, reward=1, due=5, mode="optional"):
    original = next(e for e in world.world_bible.entities if e.ref.id == SLOT)
    new = original.model_copy(deep=True, update={"ref": EntityRef(kind="opportunity", id=key),
                                               "name": key})
    new.components[op.CONFIG].data.update(duration_minutes=duration, not_before_turn=due, mode=mode)
    world.world_bible.entities.append(new)
    action = {"label": "领取" + key, "success_percent": 100, "minutes": 0,
              "success_effects": [{"role": "actor", "attribute": "credit", "op": "add", "value": reward}]}
    world.world_bible.mechanics["actions"][op.rule_id(key)] = action


def prepare():
    world, initial = static()
    source = next(e for e in world.world_bible.entities if e.ref.id == KEY).components[grant.CONFIG]
    source.schema_version = 3
    source.data.pop("paired_opportunity_id")
    source.data["paired_opportunity_ids"] = ["slot", "second"]
    add_slot(world, "second", reward=2)
    return world, initial, source


@pytest.mark.parametrize("selection,selected", [("local", "second"), ("pair:supply:slot", "slot"),
    ("pair:supply:second", "second"), ("no_intervention", None), ("pair:supply", None),
    ("open:slot", None), ("grant:supply", None)])
def test_actual_selected_pair_only(offline, monkeypatch, selection, selected):
    world, initial, source = prepare()
    fake, calls = configure_api(monkeypatch, ACTION)
    if selection != "local":
        answer = {"answers": {"director_opportunity": {"choice": selection, "confidence": .95}},
                  "usage": {"input_tokens": 20, "output_tokens": 2}}
        port = MockJevClient([answer, answer])
        monkeypatch.setattr(main_module, "coordinate_turn",
                            partial(main_module.coordinate_turn, director_port=port))
    sid = seed(world, initial)
    first = both(offline, world, initial.model_dump(mode="json"), sid, LABEL, "compose")
    state = first["world_state"]
    assert state["turn_index"] == initial.turn_index + 1
    assert state["minute_of_day"] == initial.minute_of_day
    assert calls == [state["turn_index"]] * 2
    assert balance(state) == (2 if selected else 0)
    assert len(records(state)) == len(accepted_grants(state)) == int(selected is not None)
    actual = [e["ref"]["id"] for e in state["entity_states"] if e["ref"]["kind"] == "opportunity"]
    assert actual == ([selected] if selected else [])
    assert {c["id"] for c in first["turn"]["choices"] if c["id"].startswith("director-opportunity-")} == (
        {"director-opportunity-" + selected} if selected else set())
    if selection != "local":
        assert len(port.calls) == 2
        assert all(set(c.questions["director_opportunity"]["criteria"]) == {
            "pair:supply:slot", "pair:supply:second", "no_intervention"} for c in port.calls)
    if selected:
        response(fake, monkeypatch, ACTION)
        second = both(offline, world, state, sid, LABEL, "consume")
        assert balance(second["world_state"]) == 0
        assert records(second["world_state"]) == records(state)
        assert accepted_grants(second["world_state"]) == accepted_grants(state)
        claimed = both(offline, world, second["world_state"], sid,
                       CLAIM if selected == "slot" else "领取second", "claim-selected")
        assert claimed["world_state"]["entity_attributes"]["character:hero"]["credit"] == (
            1 if selected == "slot" else 2)


def test_bounded_candidates_dedup_compatibility_and_exact_binding():
    world, initial, source = prepare()
    add_slot(world, "duplicate", reward=1)
    add_slot(world, "late", reward=3, due=99)
    add_slot(world, "incompatible", reward=4, mode="no_intervention")
    source.data["paired_opportunity_ids"] = ["slot", "second", "slot", "duplicate",
                                            "late", "incompatible", "absent"]
    final = final_snapshot(world, initial)
    before = final.model_dump_json()
    candidates = pair.proposals_for(world, final)
    assert [p.payload.opportunity_id for p in candidates] == ["duplicate", "second"]
    assert len({p.proposal_id for p in candidates}) == 2
    assert tuple(ranked_opportunity_candidates(world, initial, final, (), frozenset())) == candidates
    assert final.model_dump_json() == before
    chosen = candidates[1]
    assert StateTransitionService.apply_director_external_pair(
        world, final, chosen.model_copy(update={"payload": chosen.payload.model_copy(
            update={"opportunity_id": "slot"})})) == (final, ())
    stale = final.model_copy(deep=True, update={"minute_of_day": final.minute_of_day + 1})
    assert StateTransitionService.apply_director_external_pair(world, stale, chosen) == (stale, ())
    accepted, events = StateTransitionService.apply_director_external_pair(world, final, chosen)
    assert len(events) == 2
    restored, _ = migrate_world_state(world, accepted.model_dump(mode="json"))
    assert restored == accepted
    assert op.claim_available(world, restored, "second")
    assert not op.claim_available(world, restored, "duplicate")
    assert not pair.proposals_for(world, restored)
    assert StateTransitionService.apply_director_external_pair(world, restored, chosen) == (restored, ())
    # Changing the actual selected config cannot turn a prior grant into a new one.
    changed = world.model_copy(deep=True)
    next(e for e in changed.world_bible.entities if e.ref.id == "second").components[
        op.CONFIG].data["duration_minutes"] += 1
    assert not grant.verified_event_ids(changed, restored)
    assert not op.claim_available(changed, restored, "second")
    # Oversized explicit authorization is rejected, not truncated into an action.
    source.data["paired_opportunity_ids"].append("other")
    assert not pair.proposals_for(world, final)
    assert not ranked_opportunity_candidates(world, initial, final, (), frozenset())
    source.data["paired_opportunity_ids"] = []
    assert not ranked_opportunity_candidates(world, initial, final, (), frozenset())


def test_composer_atomic_fault_and_unselected_record_fence(monkeypatch):
    from app.services.action_executor import ExternalPairHandler
    world, initial, _ = prepare()
    final = final_snapshot(world, initial)
    first, second = pair.proposals_for(world, final)
    accepted, events = StateTransitionService.apply_director_external_pair(world, final, second)
    alternative, _ = StateTransitionService.apply_director_external_pair(world, final, first)
    broken = accepted.model_copy(deep=True)
    broken.entity_states += [e for e in alternative.entity_states
                             if e.ref.kind == "opportunity"]
    assert not grant.verified_event_ids(world, broken)
    assert not op.claim_available(world, broken, "slot")
    assert not pair.proposals_for(world, broken)
    actual = ExternalPairHandler.handle
    def fault(self, context, request, proposal, checks):
        result = actual(self, context, request, proposal, checks)
        result.candidate_state.entity_states.pop()
        return result
    monkeypatch.setattr(ExternalPairHandler, "handle", fault)
    assert StateTransitionService.apply_director_external_pair(world, final, second) == (final, ())



def test_composer_opt_out_and_sqlite_atomic_rollback_restore(offline, monkeypatch):
    from fastapi.testclient import TestClient
    from app.database import create_database_backup, get_connection, restore_database_backup
    from app.repositories.sessions import get_session
    from test_f6_exit_matrix import ok

    world, initial, _ = prepare()
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    quiet = {"player_action": "观察", "director_preference": "no_intervention"}
    ep = ok(offline.post("/api/game/turn", json={**quiet, "world": world.model_dump(mode="json"),
                   "world_state": initial.model_dump(mode="json")}))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={**quiet, "request_id": "quiet"}))
    assert ep["world_state"] == saved["world_state"]
    assert balance(saved["world_state"]) == 0 and not records(saved["world_state"])
    before = get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_composer BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'fixture rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    payload = {"player_action": "观察", "request_id": "compose-rollback"}
    assert client.post(url, json=payload).status_code == 500
    after = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[field] == before[field]
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_composer")
    result = ok(client.post(url, json=payload))
    state = result["world_state"]
    assert balance(state) == 2 and len(records(state)) == len(accepted_grants(state)) == 1
    assert [e["ref"]["id"] for e in state["entity_states"] if e["ref"]["kind"] == "opportunity"] == ["second"]
    committed = get_session(sid)
    assert client.post(url, json=payload).status_code == 409
    backup = create_database_backup()
    with get_connection() as db:
        db.execute("DELETE FROM game_sessions")
    assert restore_database_backup(backup) == 1
    restored = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert restored[field] == committed[field]
    assert op.claim_available(world, restored["world_state"], "second")
    assert not op.claim_available(world, restored["world_state"], SLOT)


def test_composer_selected_pair_retention_cut_and_standalone_fence():
    from app.domain.actions import ActionProposal, OpportunityOpenPayload, ResourceGrantPayload
    from app.schemas import StateDelta, WorldEventRecord

    world, initial, _ = prepare()
    final = final_snapshot(world, initial)
    candidates = pair.proposals_for(world, final)
    chosen = candidates[1]
    selected = chosen.payload.opportunity_id
    other = candidates[0].payload.opportunity_id
    for p in candidates:
        key = p.payload.opportunity_id
        opening = ActionProposal(action_id=op.event_id(key, final.turn_index),
            proposal_id=op.event_id(key, final.turn_index), action_kind="system.opportunity_open",
            target_refs=[EntityRef(kind="opportunity", id=key)], location_ref=p.location_ref,
            payload=OpportunityOpenPayload(opportunity_id=key, base_digest=p.payload.base_digest))
        assert StateTransitionService.apply_director_opportunity(world, final, opening) == (final, None)
        supply = ActionProposal(action_id=p.action_id, proposal_id=p.proposal_id,
            action_kind="system.resource_grant", target_refs=p.target_refs[1:], location_ref=p.location_ref,
            payload=ResourceGrantPayload(grant_id=KEY, base_digest=p.payload.base_digest,
                                        config_digest=p.payload.config_digest))
        assert StateTransitionService.apply_director_resource_grant(world, final, supply) == (final, None)
    accepted, events = StateTransitionService.apply_director_external_pair(world, final, chosen)
    assert len(events) == 2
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
    assert op.claim_available(world, cut, selected)
    assert not op.claim_available(world, cut, other)
    assert not pair.proposals_for(world, cut)
    assert grant.verified_event_ids(world, cut) == {events[1].id}
    reverse = cut.model_copy(deep=True)
    reverse.events[0] = events[0]
    assert not op.claim_available(world, reverse, selected)
    assert not pair.proposals_for(world, reverse)



def test_long_composition_choice_probability_key_matches_actual_selection(offline, monkeypatch):
    from hashlib import sha256

    world, initial, source = prepare()
    grant_key = "g" * 48
    slot_key = "s" * 48
    entity = next(e for e in world.world_bible.entities if e.ref.id == KEY)
    entity.ref = EntityRef(kind="external_effect", id=grant_key)
    add_slot(world, slot_key, reward=3)
    source.data["paired_opportunity_ids"] = [SLOT, slot_key]
    occurrence = grant.event_id(grant_key, initial.turn_index + 1)
    digest = sha256(f"{occurrence}:{slot_key}".encode("utf-8")).hexdigest()
    alias = "pair:" + digest[-59:]
    assert len(alias) == 64
    fake, calls = configure_api(monkeypatch, ACTION)
    # Existing JEV parser supports probabilities without explicit confidence.
    answer = {"answers": {"director_opportunity": {"choice": alias,
              "probabilities": {alias: .95}}},
              "usage": {"input_tokens": 20, "output_tokens": 2}}
    port = MockJevClient([answer, answer])
    monkeypatch.setattr(main_module, "coordinate_turn",
                        partial(main_module.coordinate_turn, director_port=port))
    sid = seed(world, initial)
    first = both(offline, world, initial.model_dump(mode="json"), sid, LABEL, "long-pair")
    state = first["world_state"]
    assert calls == [state["turn_index"]] * 2
    assert len(port.calls) == 2
    assert all(alias in call.questions["director_opportunity"]["criteria"]
               and all(len(k) <= 64 for k in call.questions["director_opportunity"]["criteria"])
               for call in port.calls)
    assert balance(state) == 2
    assert [e["ref"]["id"] for e in state["entity_states"]
            if e["ref"]["kind"] == "opportunity"] == [slot_key]
    assert len([e for e in state["events"] if e["id"] == occurrence]) == 1
    assert len([e for e in state["events"] if e["id"] == op.event_id(slot_key, state["turn_index"])]) == 1
