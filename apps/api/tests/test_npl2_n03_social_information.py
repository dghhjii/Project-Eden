"""NPL2-N03: accepted actor choices, F2/F3 authority, scoped knowledge, group consent.

All scenarios use synthesized worlds and in-memory/detached state only.
"""
import pytest

from app.domain.entities import ComponentInstance, EntityDefinition, EntityProvenance, EntityRef
from app.schemas import WorldEventRecord
from app.services import npl_social_information as n03
from app.services.actor_evidence import actor_known_events, plan_trigger_matches
from app.services.action_executor import ActionExecutor
from app.services.action_preconditions import (
    build_action_validation_context, validate_action_preconditions,
)
from app.services.state_transition import StateTransitionService, migrate_world_state
from test_local_npc_behavior import fixture, offline


def setup():
    world, state = fixture()
    state.turn_index = 5
    state.current_location_id = "port"
    return world, state


def contract(world, name, op, source, *, actor="mira", target="worker",
             subject=None, faction=None, consent=None):
    family = "social" if op in n03.SOCIAL else "information"
    definition = EntityDefinition(
        ref=EntityRef(kind="npl_social_info", id=name),
        name="预审核行动 " + name,
        provenance=EntityProvenance(
            source_kind="creative_addition", note="Directly reviewed fictional authorization",
        ),
        components={n03.CONFIG: ComponentInstance(
            type_id=n03.CONFIG, schema_version=1, data={
                "family": family, "operation": op,
                "actor_id": actor, "target_id": target,
                "source_event_id": source, "not_before_turn": 1,
                **({"subject_event_id": subject} if subject is not None else {}),
                **({"faction_id": faction, "consent_event_id": consent}
                   if faction is not None else {}),
            },
        )},
    )
    world.world_bible.entities.append(definition)
    return definition


def interaction(state, name, *, actor="mira", target="worker"):
    return WorldEventRecord(
        id=name, turn_index=state.turn_index, event_type="npc_interaction",
        summary="双方自主参与交谈", actor_ref=EntityRef(kind="character", id=actor),
        target_refs=[EntityRef(kind="character", id=target)],
        participant_character_ids=[actor, target],
        known_by_character_ids=[actor, target],
        location_id="port", importance=1,
        day_index=state.day_index, minute_of_day=state.minute_of_day,
        world_time=state.world_time,
    )


def settle(world, state):
    proposals = n03.proposals_for(world, state)
    assert len(proposals) == 1
    p = proposals[0]
    request = n03.request_for(world, state, p)
    context = build_action_validation_context(world, state)
    check = validate_action_preconditions(context, request, p)
    assert check.is_valid, check.issues
    f2 = ActionExecutor().execute(context, request, p, check)
    assert f2.status == "accepted" and f2.outcome == "success"
    before = state.model_dump_json()
    accepted, occurrence = StateTransitionService.apply_reviewed_social_information(
        world, state, p,
    )
    assert occurrence is not None
    assert occurrence in accepted.events
    assert len(accepted.events) == len(state.events) + 1
    assert state.model_dump_json() == before
    assert n03.proposals_for(world, accepted) == ()
    assert migrate_world_state(world, accepted)[0] == accepted
    return accepted, occurrence


def test_actual_f2_f3_relationship_change_is_familiarity_not_forced_loyalty():
    world, state = setup()
    contract(world, "meeting", "relationship_change", "meeting-source")
    state.events.append(interaction(state, "meeting-source"))
    accepted, receipt = settle(world, state)
    actor_records = [r for r in accepted.npc_relationships
                     if r.source_character_id == "mira" and r.target_character_id == "worker"]
    assert len(actor_records) == 1
    changed = actor_records[0]
    assert changed.familiarity == 1 and changed.affinity == changed.trust == changed.respect == changed.tension == 0
    assert not any(r.source_character_id == "worker" and r.target_character_id == "mira"
                   for r in accepted.npc_relationships)
    assert [e.id for e in actor_known_events(accepted, "mira") if e.id == receipt.id] == [receipt.id]
    assert not any(e.id == receipt.id for e in actor_known_events(accepted, "worker"))


def test_information_claim_is_private_then_revealed_and_transmitted_by_accepted_choices():
    world, state = setup()
    contract(world, "rumor", "introduce", "introduce-actor-event")
    contract(world, "reveal", "reveal", "reveal-actor-event",
             target="hero", subject=n03._receipt("npl_social_info:rumor", "introduce-actor-event"))
    contract(world, "transmit", "transmit", "transmit-actor-event",
             target="worker", subject=n03._receipt("npl_social_info:rumor", "introduce-actor-event"))
    state.events.append(interaction(state, "introduce-actor-event"))
    introduced, rumor = settle(world, state)
    assert rumor.id in {e.id for e in actor_known_events(introduced, "mira")}
    assert rumor.id not in {e.id for e in actor_known_events(introduced, "hero")}
    assert rumor.id not in {e.id for e in actor_known_events(introduced, "worker")}
    assert "未经核实" in rumor.summary

    second = introduced.model_copy(deep=True)
    second.turn_index += 1
    second.events.append(interaction(second, "reveal-actor-event", target="hero"))
    revealed, news = settle(world, second)
    assert news.id in {e.id for e in actor_known_events(revealed, "hero")}
    assert news.id not in {e.id for e in actor_known_events(revealed, "worker")}
    assert plan_trigger_matches(news, "hero", rumor.id)
    assert rumor.id in news.caused_by_event_ids
    # A derived audience event is not an upgrade of an existing private rumor
    # into a universally known objective fact.
    source = next(e for e in revealed.events if e.id == rumor.id)
    assert source.known_by_character_ids == ["mira"]

    third = revealed.model_copy(deep=True)
    third.turn_index += 1
    third.events.append(interaction(third, "transmit-actor-event"))
    transmitted, message = settle(world, third)
    assert message.id in {e.id for e in actor_known_events(transmitted, "worker")}
    assert message.id not in {e.id for e in actor_known_events(transmitted, "hero")}
    assert rumor.known_by_character_ids == ["mira"]


@pytest.mark.parametrize("fault", ["forged_digest", "missing_actor_choice", "wrong_actor",
                                   "wrong_recipient", "hidden_subject", "already_known"])
def test_n03_rejects_untrusted_actor_or_information_forgery_without_writes(fault):
    world, state = setup()
    contract(world, "message", "transmit", "transmit-event", subject="private-event")
    state.events.append(interaction(state, "transmit-event"))
    private = WorldEventRecord(
        id="private-event", turn_index=4, event_type="story_event",
        summary="秘密情报", location_id="port", known_by_character_ids=["mira"],
        day_index=state.day_index, minute_of_day=state.minute_of_day,
    )
    state.events.append(private)
    if fault == "missing_actor_choice":
        state.events = [e for e in state.events if e.id != "transmit-event"]
    elif fault == "wrong_actor":
        state.events[1].actor_ref = EntityRef(kind="character", id="hero")
    elif fault == "wrong_recipient":
        state.events[1].target_refs = [EntityRef(kind="character", id="hero")]
    elif fault == "hidden_subject":
        private.known_by_character_ids = ["hero"]
    elif fault == "already_known":
        private.known_by_character_ids = ["mira", "worker"]
    baseline = state.model_dump_json()
    if fault == "forged_digest":
        valid, = n03.proposals_for(world, state)
        forged = valid.model_copy(update={"payload": valid.payload.model_copy(
            update={"config_digest": "0" * 64},
        )})
        assert StateTransitionService.apply_reviewed_social_information(world, state, forged) == (state, None)
    else:
        assert n03.proposals_for(world, state) == ()
    assert state.model_dump_json() == baseline


def test_group_membership_needs_independent_actor_consent_and_office_delegation():
    world, state = setup()
    contract(world, "membership", "membership_change", "faction-accepts-member",
             actor="mira", target="worker", faction="guild", consent="worker-accepts-guild")
    contract(world, "authority", "authority_change", "faction-appoints-member",
             actor="mira", target="worker", faction="guild", consent="worker-accepts-office")
    state.events.extend([
        WorldEventRecord(
            id="worker-accepts-guild", turn_index=4, event_type="npc_action",
            summary="个人自愿申请加入商会", actor_ref=EntityRef(kind="character", id="worker"),
            target_refs=[EntityRef(kind="faction", id="guild")],
            known_by_character_ids=["worker"], location_id="port",
            day_index=state.day_index, minute_of_day=state.minute_of_day,
        ),
        WorldEventRecord(
            id="faction-accepts-member", turn_index=5, event_type="faction_action",
            summary="商会自主同意成员申请", actor_ref=EntityRef(kind="faction", id="guild"),
            target_refs=[EntityRef(kind="character", id="worker")],
            participant_character_ids=["mira"],
            known_by_character_ids=["mira", "worker"], location_id="port",
            day_index=state.day_index, minute_of_day=state.minute_of_day,
        ),
    ])
    assert not n03.dynamic_member(world, state, "guild", "worker")
    member, receipt = settle(world, state)
    assert "worker" in next(r for r in member.faction_states if r.faction_id == "guild").member_character_ids
    assert not n03.dynamic_member(world, member, "guild", "worker")
    later = member.model_copy(deep=True)
    later.turn_index += 1
    later.events.extend([
        WorldEventRecord(
            id="worker-accepts-office", turn_index=5, event_type="npc_action",
            summary="个人自愿同意代表组织", actor_ref=EntityRef(kind="character", id="worker"),
            target_refs=[EntityRef(kind="faction", id="guild")],
            known_by_character_ids=["worker"], location_id="port",
            day_index=later.day_index, minute_of_day=later.minute_of_day,
        ),
        WorldEventRecord(
            id="faction-appoints-member", turn_index=6, event_type="faction_action",
            summary="组织正式授权代理职责", actor_ref=EntityRef(kind="faction", id="guild"),
            target_refs=[EntityRef(kind="character", id="worker")],
            participant_character_ids=["mira"],
            known_by_character_ids=["mira", "worker"], location_id="port",
            day_index=later.day_index, minute_of_day=later.minute_of_day,
        ),
    ])
    delegated, office_receipt = settle(world, later)
    assert n03.dynamic_member(world, delegated, "guild", "worker")
    assert not n03.dynamic_member(world, delegated, "guild", "hero")
    tampered = delegated.model_copy(deep=True)
    tampered.events = [e for e in tampered.events if e.id != office_receipt.id]
    assert not n03.dynamic_member(world, tampered, "guild", "worker")


def test_n03_review_limits_authority_and_save_snapshot_rejects_forged_receipts():
    world, state = setup()
    first = contract(world, "one", "relationship_change", "original-source")
    state.events.append(interaction(state, "original-source"))
    accepted, receipt = settle(world, state)
    corrupt = accepted.model_copy(deep=True)
    row = next(r for r in corrupt.entity_states if r.ref == first.ref)
    row.components[n03.STATE].data["digest"] = "0" * 64
    with pytest.raises(ValueError, match="forged durable effect"):
        migrate_world_state(world, corrupt)
    assert migrate_world_state(world, accepted)[0] == accepted
    for index in range(2, 10):
        contract(world, "slot-" + str(index), "relationship_change", "source-" + str(index))
    assert len(n03.definitions(world)) == 9
    with pytest.raises(ValueError, match="maximum reviewed definitions"):
        n03.validate_definitions(world)
    assert n03.proposals_for(world, state) == ()


@pytest.mark.parametrize("approved", [True, False])
def test_real_ephemeral_saved_apis_apply_only_accepted_actor_meeting(
    offline, monkeypatch, approved,
):
    """One fake-primary F3-accepted NPC choice drives both actual API consumers."""
    from app.repositories.sessions import get_session
    from test_director_opportunities import both, configure_api
    from test_f6_exit_matrix import seed
    from test_story_patterns import prepare as prepare_exchange

    world, initial, _ = prepare_exchange()
    initial.current_location_id = "port"
    contract(world, "n03-meeting", "relationship_change",
             "turn-5-npc-interaction-n03-meeting")
    # Existing F6/legacy F3 independently adjudicates this proposal. The
    # N03 consumer may act only if its EXACT actor-owned occurrence is kept.
    payload = {"time_advance_minutes": 0, "npc_interactions": [{
        "id": "n03-meeting", "actor_character_id": "mira" if approved else "worker",
        "target_character_id": "worker" if approved else "mira",
        "interaction_type": "conversation", "location_id": "port",
        "summary": "自主选择交流",
    }]}
    configure_api(monkeypatch, payload)
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid,
                  "我想与在场同伴谈谈近况", "n03-actor-meeting-" + str(approved))
    snapshot = result["world_state"]
    assert any(event["id"] == "turn-5-npc-interaction-n03-meeting"
               for event in snapshot["events"])
    derived = [e for e in snapshot["events"] if e["id"].startswith("npl3-")]
    assert len(derived) == int(approved)
    changed = [r for r in snapshot["npc_relationships"]
               if r["source_character_id"] == "mira" and r["target_character_id"] == "worker"]
    if approved:
        assert len(changed) == 1
        assert changed[0]["familiarity"] == 1
        assert changed[0]["trust"] == changed[0]["affinity"] == 0
    else:
        assert not changed
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    again = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "n03-actor-meeting-" + str(approved)})
    assert again.status_code == 409


def test_dynamic_group_representative_permission_uses_two_accepted_roles():
    """A newcomer cannot represent a faction until BOTH independent approvals."""
    from app.schemas import CharacterProfile
    from test_group_operation_handler import make_case

    context, old_request, old_proposal = make_case()
    world = context.world.model_copy(deep=True)
    state = context.state.model_copy(deep=True)
    world.world_bible.characters.append(CharacterProfile(id="newcomer", name="新人"))
    state.current_location_id = "square"
    consented = EntityRef(kind="character", id="newcomer")
    # The synthetic fixture grants knowledge to a new character *after*
    # WorldEventRecord construction. Legacy IDs are authoritative, but an
    # in-place append does not refresh their typed projection automatically.
    # Construct the same canonical snapshot a real save/load would produce.
    stale = state.model_copy(deep=True)
    for event in stale.events:
        event.known_by_character_ids.append("newcomer")
    expected = stale.model_copy(deep=True)
    for event in expected.events:
        assert consented not in event.known_by_refs
        event.known_by_refs.append(consented)
    restored, migrated = migrate_world_state(world, stale)
    assert migrated
    assert restored == expected  # Only the derived event refs may differ.
    assert restored.faction_states == stale.faction_states
    assert restored.entity_states == stale.entity_states
    assert restored.npc_relationships == stale.npc_relationships
    assert migrate_world_state(world, restored) == (restored, False)
    state = restored
    request = old_request.model_copy(update={
        "participant_refs": [consented],
        "expected_turn_index": state.turn_index,
    })
    proposal = old_proposal.model_copy(update={"participant_refs": [consented]})

    def missing_membership(snapshot):
        check = validate_action_preconditions(
            build_action_validation_context(world, snapshot),
            request.model_copy(update={"expected_turn_index": snapshot.turn_index}),
            proposal,
        )
        return {issue.code for issue in check.issues}

    assert "group_representative_not_member" in missing_membership(state)
    contract(world, "join", "membership_change", "approved-join",
             actor="member", target="newcomer", faction="a",
             consent="join-consent")
    contract(world, "office", "authority_change", "approved-office",
             actor="member", target="newcomer", faction="a",
             consent="office-consent")

    def consent(name, turn):
        return WorldEventRecord(
            id=name, turn_index=turn, event_type="npc_action",
            summary="本人自愿同意", actor_ref=consented,
            target_refs=[EntityRef(kind="faction", id="a")],
            known_by_character_ids=["newcomer"],
            location_id="square", day_index=state.day_index,
            minute_of_day=state.minute_of_day,
        )
    def decision(name, turn):
        return WorldEventRecord(
            id=name, turn_index=turn, event_type="faction_action",
            summary="商会经正式代表作出授权",
            actor_ref=EntityRef(kind="faction", id="a"),
            target_refs=[consented], participant_character_ids=["member"],
            known_by_character_ids=["member", "newcomer"],
            location_id="square", day_index=state.day_index,
            minute_of_day=state.minute_of_day,
        )

    state.events.extend([consent("join-consent", 2), decision("approved-join", 3)])
    member, _ = settle(world, state)
    assert "newcomer" in next(r for r in member.faction_states if r.faction_id == "a").member_character_ids
    assert "group_representative_not_member" in missing_membership(member)
    advanced = member.model_copy(deep=True)
    advanced.turn_index = 4
    advanced.events.extend([consent("office-consent", 3), decision("approved-office", 4)])
    granted, _ = settle(world, advanced)
    assert "group_representative_not_member" not in missing_membership(granted)
    # Exercise the actual persisted JSON representation, not just a model copy.
    reloaded, migrated = migrate_world_state(world, granted.model_dump(mode="json"))
    assert reloaded == granted and not migrated
    assert "group_representative_not_member" not in missing_membership(reloaded)
    # The real F3 faction-action facade must accept this newly authorized
    # representative on the following turn; a mere F2 green result is not enough.
    from app.schemas import FactionActionProposal, StateDelta
    resumed = StateTransitionService.apply_with_outcome(
        world, reloaded, StateDelta(
            time_advance_minutes=0,
            faction_actions=[FactionActionProposal(
                id="n03-delegated-reform", faction_id="a",
                actor_character_ids=["newcomer"], action_type="internal_reform",
                summary="新人获得授权后参与组织内部事务",
                source_event_id="cause",
            )],
        ), granted.turn_index + 1,
    )
    assert resumed.status == "accepted"
    assert any(e.id == "turn-5-faction-action-n03-delegated-reform"
               for e in resumed.state.events)
    assert "newcomer" in next(r for r in resumed.state.faction_states
                              if r.faction_id == "a").member_character_ids
    # Removal of the accepted authority receipt fails closed, without
    # silently erasing an already accepted membership.

    corrupted = granted.model_copy(deep=True)
    corrupted.events = [e for e in corrupted.events
                        if e.id != n03._receipt("npl_social_info:office", "approved-office")]
    assert "group_representative_not_member" in missing_membership(corrupted)


def test_real_n03_saved_turn_sqlite_injected_append_failure_is_atomic(
    offline, monkeypatch,
):
    """No partial relationship, information, usage or turn count on SQL abort."""
    from fastapi.testclient import TestClient
    from app import main as main_module
    from app.database import get_connection
    from app.repositories.sessions import get_session
    from test_director_opportunities import configure_api
    from test_f6_exit_matrix import seed
    from test_story_patterns import prepare as prepare_exchange

    world, initial, _ = prepare_exchange()
    initial.current_location_id = "port"
    contract(world, "n03-rollback", "relationship_change",
             "turn-5-npc-interaction-n03-rollback")
    configure_api(monkeypatch, {
        "time_advance_minutes": 0,
        "npc_interactions": [{
            "id": "n03-rollback", "actor_character_id": "mira",
            "target_character_id": "worker", "interaction_type": "conversation",
            "location_id": "port", "summary": "NPC 自主互动",
        }],
    })
    sid = seed(world, initial)
    before = get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER n03_abort_turn BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'n03 test rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    payload = {"player_action": "我想与在场同伴谈谈近况", "request_id": "n03-rollback"}
    try:
        failed = client.post(url, json=payload)
        assert failed.status_code == 500, failed.text
        after = get_session(sid)
        for key in ("world_state", "runtime_metadata", "history", "turn_count"):
            assert after[key] == before[key]
    finally:
        with get_connection() as db:
            db.execute("DROP TRIGGER IF EXISTS n03_abort_turn")
    restored = client.post(url, json=payload)
    assert restored.status_code == 200, restored.text
    snapshot = get_session(sid)["world_state"]
    assert any(row.ref.id == "n03-rollback" for row in snapshot.entity_states)
    assert any(event.id.startswith("npl3-") for event in snapshot.events)
    assert client.post(url, json=payload).status_code == 409


def test_n03_f3_rejects_forged_f2_candidate_without_any_partial_writes(monkeypatch):
    world, state = setup()
    contract(world, "guard", "relationship_change", "guard-source")
    state.events.append(interaction(state, "guard-source"))
    proposed, = n03.proposals_for(world, state)
    before = state.model_dump_json()
    actual = ActionExecutor.execute

    def falsified(self, context, request, proposal, preconditions):
        result = actual(self, context, request, proposal, preconditions)
        if proposal.payload.kind == "social_information":
            wrong = result.candidate_state.model_copy(deep=True)
            wrong.npc_relationships.clear()
            return result.model_copy(update={"candidate_state": wrong})
        return result

    monkeypatch.setattr(ActionExecutor, "execute", falsified)
    rejected, event = StateTransitionService.apply_reviewed_social_information(
        world, state, proposed,
    )
    assert rejected == state and event is None
    assert state.model_dump_json() == before
    assert not state.entity_states


@pytest.mark.parametrize("fault", ["missing_consent", "wrong_owner", "wrong_faction", "late_consent"])
def test_n03_faction_permission_cannot_be_granted_by_director_claim(fault):
    world, state = setup()
    contract(world, "request", "membership_change", "faction-decides",
             actor="mira", target="worker", faction="guild",
             consent="worker-opt-in")
    approved = WorldEventRecord(
        id="faction-decides", turn_index=state.turn_index, event_type="faction_action",
        summary="组织独立决定", actor_ref=EntityRef(kind="faction", id="guild"),
        target_refs=[EntityRef(kind="character", id="worker")],
        participant_character_ids=["mira"], known_by_character_ids=["mira", "worker"],
        day_index=state.day_index, minute_of_day=state.minute_of_day,
    )
    consent = WorldEventRecord(
        id="worker-opt-in", turn_index=state.turn_index - 1,
        event_type="npc_action", summary="接受邀约",
        actor_ref=EntityRef(kind="character", id="worker"),
        target_refs=[EntityRef(kind="faction", id="guild")],
        known_by_character_ids=["worker"],
        day_index=state.day_index, minute_of_day=state.minute_of_day,
    )
    if fault == "missing_consent":
        state.events.append(approved)
    else:
        if fault == "wrong_owner":
            consent.actor_ref = EntityRef(kind="character", id="hero")
        elif fault == "wrong_faction":
            consent.target_refs = [EntityRef(kind="faction", id="unknown")]
        elif fault == "late_consent":
            consent.turn_index = state.turn_index + 1
        state.events.extend((consent, approved))
    before = state.model_dump_json()
    assert n03.proposals_for(world, state) == ()
    assert state.model_dump_json() == before
