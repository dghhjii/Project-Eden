"""NPL-02/03/04: actual typed guarded loss/opening composition, not a second executor."""
import copy
import json
from functools import partial

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main as main_module
from app.database import get_connection, create_database_backup, restore_database_backup
from app.domain.narrative_program import NarrativeProgram
from app.repositories.sessions import get_session
from app.schemas import WorldState, StateDelta, Choice
from app.services import external_resource_grant as grant, external_pair as pair, opportunity_rules as op
from app.services.actor_evidence import actor_known_events
from app.services.event_semantics import retained_event_semantics
from app.services.completion_port import ModelResult
from app.services.creative_pair_proposals import (
    authorized_narrative_programs, bind_narrative_program, resolve_creative_pair,
)
from app.services.mock_jev_client import MockJevClient
from app.services.state_transition import StateTransitionService, migrate_world_state
from test_npl_resource_debit import debit_world, api
from test_external_resource_grant import KEY, RULE, records, accepted_grants
from test_director_opportunities import both, configure_api, configure_numeric_allocation, LABEL
from test_director_decline import response
from test_f6_exit_matrix import seed, ok, NEUTRAL
from test_local_npc_behavior import offline


def make_program(slot="slot", guard=2):
    return {"schema_version": 1, "effects": [
        {"kind": "resource_debit", "capability_id": KEY},
        {"kind": "opportunity_open", "capability_id": slot}],
        "when": {"kind": "resource_at_least", "value": guard}}


def prepare(resource="supply", label="补给", consumer="使用补给", *, qualified=1, guard=2):
    world, initial = debit_world(resource, label, consumer, opportunity=True)
    configure_numeric_allocation(world, initial, qualified=qualified)
    source = next(e for e in world.world_bible.entities if e.ref.id == KEY).components[grant.CONFIG]
    source.schema_version = 5
    source.data["programs"] = [make_program(guard=guard)]
    return world, initial, source


def settled(world, initial):
    outcome = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index+1)
    assert outcome.status == "accepted"
    return outcome.state


@pytest.mark.parametrize("fault", ["wrong_version", "bool_version", "amount", "code", "third_effect",
    "duplicate", "unknown_kind", "wrong_guard", "bool_value", "negative_value", "nested"])
def test_npl02_strict_bounded_language(fault):
    raw = make_program()
    if fault == "wrong_version":
        raw["schema_version"] = 2
    elif fault == "bool_version":
        raw["schema_version"] = True
    elif fault == "amount":
        raw["effects"][0]["amount"] = 10
    elif fault == "code":
        raw["code"] = "arbitrary executable text"
    elif fault == "third_effect":
        raw["effects"].append(copy.deepcopy(raw["effects"][1]))
    elif fault == "duplicate":
        raw["effects"][1] = copy.deepcopy(raw["effects"][0])
    elif fault == "unknown_kind":
        raw["effects"][0]["kind"] = "force_npc"
    elif fault == "wrong_guard":
        raw["when"]["kind"] = "evaluate"
    elif fault == "bool_value":
        raw["when"]["value"] = True
    elif fault == "negative_value":
        raw["when"]["value"] = -1
    else:
        raw["when"]["children"] = [make_program()]
    with pytest.raises(ValidationError):
        NarrativeProgram.model_validate(raw)


@pytest.mark.parametrize("fault", ["wrong_debit", "unknown_slot", "duplicate_slot", "too_many",
    "overlap", "gate_overlap", "different_scope", "wrong_mode", "ure_consumer", "guard_not_met",
    "unqualified"])
def test_npl03_no_partial_or_unauthorized_program(fault):
    from test_objective_resolution import check_config
    world, initial, source = prepare()
    final = settled(world, initial)
    cfg = source.data
    if fault == "wrong_debit":
        cfg["programs"][0]["effects"][0]["capability_id"] = "unknown"
    elif fault == "unknown_slot":
        cfg["programs"] = [make_program("unknown")]
    elif fault == "duplicate_slot":
        cfg["programs"].append(make_program(guard=3))
    elif fault == "too_many":
        cfg["programs"] = [make_program(str(i)) for i in range(8)]
    elif fault == "overlap":
        world.world_bible.mechanics["actions"][op.rule_id("slot")]["success_effects"][0]["attribute"] = "supply"
    elif fault == "gate_overlap":
        world.world_bible.mechanics["attributes"]["supply"]["unit"] = "supply"
        world.world_bible.mechanics["actions"][op.rule_id("slot")]["objective_allocation_gate"] = check_config(
            profile_version="allocation-fixture-v1", capability_attribute="supply", unit="supply",
            difficulty=2, efficiency_bp=10000)
    elif fault == "different_scope":
        cfg["location_id"] = "missing"
    elif fault == "wrong_mode":
        cfg["mode"] = "no_intervention"
    elif fault == "ure_consumer":
        world.world_bible.mechanics["actions"][RULE]["objective_check"] = check_config()
    elif fault == "guard_not_met":
        cfg["programs"] = [make_program(guard=3)]
    else:
        final.entity_attributes["character:hero"]["qualification"] = 0
    assert not pair.proposals_for(world, final)
    assert not grant.grant_proposals(world, final)
    assert not grant.grant_legal(world, final, KEY)


@pytest.mark.parametrize("mechanism", [
    "objective_check", "objective_work", "objective_work_gate",
    "objective_allocation_gate", "objective_contest",
])
def test_npl03_v5_debit_consumer_rejects_every_ure_mechanism(mechanism):
    """EDEN-ADR-URE2-002: a V5 debit consumer must stay an ordinary rule.

    The composable debit subclass must not escape the non-URE guard that main
    already enforced for the V4 base class. This covers all five specialised
    URE mechanisms, not only the Check consumer that first exposed the gap.
    The paired-opening claim rule is a different object and is unaffected.
    """
    from test_objective_resolution import check_config
    from test_objective_work import work_config
    from test_director_opportunities import configure_numeric_allocation

    world, initial, source = prepare()
    final = settled(world, initial)
    assert pair.proposals_for(world, final), "fixture must be eligible before the fault"
    config = check_config()
    world.world_bible.mechanics["attributes"]["aptitude"] = {
        "kind": "integer", "label": "能力", "default": 80,
        "minimum": 0, "maximum": 100, "unit": "skill-point"}
    final.entity_attributes["character:hero"]["aptitude"] = 80
    rule = world.world_bible.mechanics["actions"][RULE]
    if mechanism == "objective_check":
        rule["objective_check"] = config
    elif mechanism == "objective_work":
        rule["objective_work"] = work_config(
            output_attribute="aptitude", output_unit="skill-point")
    elif mechanism == "objective_work_gate":
        rule["objective_work_gate"] = config
    elif mechanism == "objective_allocation_gate":
        rule["objective_allocation_gate"] = config
    else:
        rule["objective_contest"] = config
    assert not pair.proposals_for(world, final)
    assert not grant.grant_proposals(world, final)


def test_npl03_v5_paired_claim_keeps_lawful_allocation_gate():
    """The claim rule is a distinct consumer and keeps its reviewed gate."""
    world, initial, source = prepare()
    final = settled(world, initial)
    slot, opening, claim = op.config_for(world, "slot")
    assert claim.objective_allocation_gate is not None
    assert pair.proposals_for(world, final)


def test_npl03_exact_normalized_reference_atomicity_and_retention(monkeypatch):
    from app.services.action_executor import ExternalPairHandler
    from app.domain.actions import ActionProposal, OpportunityOpenPayload, ResourceGrantPayload
    world, initial, source = prepare()
    final = settled(world, initial)
    proposal, = pair.proposals_for(world, final)
    auth = authorized_narrative_programs(world)
    program = make_program()
    program["effects"].reverse()
    bound = bind_narrative_program({"schema_version": 2, "kind": "narrative_program",
        "source_turn": initial.turn_index, "program": program}, initial.turn_index, op.snapshot_digest(initial), auth)
    assert resolve_creative_pair(bound, initial, final, (proposal,)) == proposal
    assert resolve_creative_pair(bound, initial, final, (proposal, proposal)) is None
    changed = final.model_copy(update={"minute_of_day": final.minute_of_day + 1}, deep=True)
    assert resolve_creative_pair(bound, initial, changed, (proposal,)) is None
    changed_world = world.model_copy(deep=True)
    next(e for e in changed_world.world_bible.entities if e.ref.id == KEY).components[grant.CONFIG].data["programs"][0]["when"]["value"] = 1
    assert StateTransitionService.apply_director_external_pair(changed_world, final, proposal) == (final, ())
    gate_changed = world.model_copy(deep=True)
    gate_changed.world_bible.mechanics["attributes"]["qualification"]["maximum"] = 11
    new_proposal, = pair.proposals_for(gate_changed, final)
    assert new_proposal.payload.config_digest != proposal.payload.config_digest
    assert StateTransitionService.apply_director_external_pair(gate_changed, final, proposal) == (final, ())
    assert StateTransitionService.apply_director_external_pair(world, changed, proposal) == (changed, ())
    opening = ActionProposal(action_id=op.event_id("slot", final.turn_index), proposal_id="standalone",
        action_kind="system.opportunity_open", target_refs=proposal.target_refs[:1], location_ref=proposal.location_ref,
        payload=OpportunityOpenPayload(opportunity_id="slot", base_digest=proposal.payload.base_digest))
    loss = ActionProposal(action_id=proposal.action_id, proposal_id=proposal.proposal_id,
        action_kind="system.resource_grant", target_refs=proposal.target_refs[1:], location_ref=proposal.location_ref,
        payload=ResourceGrantPayload(grant_id=KEY, base_digest=proposal.payload.base_digest,
                                     config_digest=proposal.payload.config_digest))
    assert StateTransitionService.apply_director_opportunity(world, final, opening) == (final, None)
    assert StateTransitionService.apply_director_resource_grant(world, final, loss) == (final, None)
    original = ExternalPairHandler.handle
    def partial_effect(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        if result.status == "accepted":
            result.candidate_state.entity_states.pop()
        return result
    with monkeypatch.context() as patch:
        patch.setattr(ExternalPairHandler, "handle", partial_effect)
        assert StateTransitionService.apply_director_external_pair(world, final, proposal) == (final, ())
    accepted, events = StateTransitionService.apply_director_external_pair(world, final, proposal)
    assert len(events) == 2 and accepted.entity_attributes["character:hero"]["supply"] == 1
    assert accepted.minute_of_day == final.minute_of_day and final.entity_attributes["character:hero"]["supply"] == 2
    assert op.claim_available(world, accepted, "slot")
    assert grant.verified_event_ids(world, accepted) == {events[1].id}
    assert StateTransitionService.apply_director_external_pair(world, accepted, proposal) == (accepted, ())
    restored, _ = migrate_world_state(world, accepted.model_dump(mode="json"))
    assert restored == accepted and not pair.proposals_for(world, restored)
    assert op.claim_available(world, restored, "slot")


@pytest.mark.parametrize("genre,resource,label,consumer,case", [
    ("historical-fiction", "grain", "粮食", "领取口粮", "valid"),
    ("science-fiction", "charge", "电量", "启动终端", "reverse"),
    ("science-fiction", "charge", "电量", "启动终端", "invalid"),
    ("historical-fiction", "grain", "粮食", "领取口粮", "guard"),
    ("historical-fiction", "grain", "粮食", "领取口粮", "none"),
    ("science-fiction", "charge", "电量", "启动终端", "stale"),
])
def test_npl04_actual_director_ure_and_f6_f7_consumers(offline, monkeypatch, genre, resource, label, consumer, case):
    from test_story_patterns import prepare as exchange_fixture
    world, initial, _ = prepare(resource, label, consumer, qualified=0, guard=3 if case == "guard" else 2)
    world.world_bible.genre = genre
    # g1's existing NPC plan and task have independent primary authority;
    # the opened opportunity is for g2. No director permission to change either.
    _, _, delta = exchange_fixture()
    delta["rule_actions"] = [{"action_id": "qualify", "summary": "资格审核"}]
    fake, calls = configure_api(monkeypatch, delta)
    raw = {"schema_version": 2, "kind": "narrative_program", "source_turn": initial.turn_index,
           "program": make_program(guard=3 if case == "guard" else 2)}
    if case == "reverse":
        raw["program"]["effects"].reverse()
    elif case == "invalid":
        raw["program"]["effects"][0]["amount"] = 20
    elif case == "stale":
        raw["source_turn"] -= 1
    prompts = []
    turn = NEUTRAL.model_copy(update={"choices": [
        Choice(id="normal-consume", label=consumer, intent="action"),
        Choice(id="normal-observe", label="继续观察", intent="neutral")]})
    async def complete(messages, **kwargs):
        dynamic = json.loads(messages[2]["content"].split("\n", 1)[1])
        prompts.append(dynamic)
        fake.calls.append(dynamic["turn_index"])
        return ModelResult(content=json.dumps({"turn": turn.model_dump(mode="json"),
            "state_delta": delta, "narrative_program": raw}), model=fake.model,
            usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", complete)
    class ChoosingMock(MockJevClient):
        async def evaluate(self, state, questions, **kwargs):
            choice = state.get("creative_pair_suggestion", "no_intervention") if case != "none" else "no_intervention"
            self._replies.append({"answers": {"director_opportunity": {"choice": choice, "confidence": .95}},
                                  "usage": {"input_tokens": 20, "output_tokens": 2}})
            return await super().evaluate(state, questions, **kwargs)
    port = ChoosingMock([])
    monkeypatch.setattr(main_module, "coordinate_turn", partial(main_module.coordinate_turn, director_port=port))
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "资格审核", "npl-composed")
    state = opened["world_state"]
    applied = case in {"valid", "reverse"}
    assert state["minute_of_day"] == initial.minute_of_day
    assert state["entity_attributes"]["character:hero"]["qualification"] == 1
    assert state["entity_attributes"]["character:hero"][resource] == (1 if applied else 2)
    assert any(e["id"] == "turn-5-rule-qualify" and "URE Check-v1" in e["summary"] for e in state["events"])
    assert any(e["id"] == "turn-5-npc-action-exchange-step" for e in state["events"])
    assert next(t for t in state["tasks"] if t["id"] == "shared")["progress"] == 40
    assert len(prompts) == 2 and all(p["director_narrative_programs"] == [make_program(guard=3 if case == "guard" else 2)] for p in prompts)
    assert len(port.calls) == (0 if case == "guard" else 2)
    if port.calls:
        assert all(set(c.questions["director_opportunity"]["criteria"]) == {"debit-pair:supply:slot", "no_intervention"} for c in port.calls)
    assert len(records(state)) == int(applied)
    snap = WorldState.model_validate(state)
    assert op.claim_available(world, snap, "slot") == applied
    expected_ids = {op.event_id("slot", snap.turn_index), grant.event_id(KEY, snap.turn_index)}
    assert {e.event_id for e in retained_event_semantics(world, snap)} & expected_ids == (expected_ids if applied else set())
    assert not (expected_ids & {e.id for e in actor_known_events(snap, "mira")})
    if applied:
        assert all(e["summary"] in opened["turn"]["narration"] for e in state["events"] if e["id"] in expected_ids)
        assert not any(c["label"] == consumer for c in opened["turn"]["choices"])
        assert any(c["id"] == "director-opportunity-slot" for c in opened["turn"]["choices"])
        claimed = both(offline, world, state, sid, LABEL, "npl-claim")
        state = claimed["world_state"]
        assert state["entity_attributes"]["character:hero"]["credit"] == 1
        assert not op.claim_available(world, WorldState.model_validate(state), "slot")
        assert len(records(state)) == 1
    response(fake, monkeypatch, {"time_advance_minutes": 0, "rule_actions": [{"action_id": RULE, "summary": consumer}]})
    after = both(offline, world, state, sid, consumer, "npl-consumer")["world_state"]
    assert after["entity_attributes"]["character:hero"][resource] == (1 if applied else 0)
    assert after["minute_of_day"] == initial.minute_of_day + (0 if applied else 10)
    assert len(records(after)) == int(applied)
    assert offline.post(f"/api/sessions/{sid}/turns", json={"player_action": consumer, "request_id": "npl-consumer"}).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == after


def test_npl04_pair_transaction_rollback_and_restore(offline, monkeypatch):
    world, initial, _ = prepare()
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    before = get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER npl_pair_failure BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'fixture rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    payload = {"player_action": "我想与在场同伴谈谈近况", "request_id": "npl-rollback"}
    assert client.post(url, json=payload).status_code == 500
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert get_session(sid)[field] == before[field]
    with get_connection() as db:
        db.execute("DROP TRIGGER npl_pair_failure")
    result = ok(client.post(url, json=payload))
    assert len(records(result["world_state"])) == 1
    assert op.claim_available(world, WorldState.model_validate(result["world_state"]), "slot")
    committed = get_session(sid)
    assert client.post(url, json=payload).status_code == 409
    backup = create_database_backup()
    with get_connection() as db:
        db.execute("DELETE FROM game_sessions")
    assert restore_database_backup(backup) == 1
    restored = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert restored[field] == committed[field]


def test_npl02_program_requires_manual_review(api, monkeypatch):
    from test_world_review_lifecycle import install_mock, compile_draft, edit, confirm
    from test_external_composer import add_slot
    world, initial, _ = prepare()
    add_slot(world, "independent", reward=2)
    # The compiler also strips the URE gate and its action; restore explicit
    # authored mechanics as part of the manual edit, never model authority.
    raw = world.model_dump(mode="json")
    entity = next(e for e in raw["world_bible"]["entities"] if e["ref"]["id"] == KEY)
    slot = next(e for e in raw["world_bible"]["entities"] if e["ref"]["id"] == "slot")
    install_mock(monkeypatch, copy.deepcopy(raw))
    first = ok(compile_draft(api))
    bible = first["world"]["world_bible"]
    assert not any(grant.CONFIG in e["components"] for e in bible["entities"])
    assert {e["ref"]["id"] for e in bible["entities"] if e["ref"]["kind"] == "opportunity"} == {"independent"}
    assert op.rule_id("slot") not in bible["mechanics"]["actions"]
    assert op.rule_id("independent") in bible["mechanics"]["actions"]
    edited = copy.deepcopy(first["world"])
    edited["world_bible"]["entities"].extend([slot, entity])
    edited["world_bible"]["mechanics"] = raw["world_bible"]["mechanics"]
    invalid = copy.deepcopy(edited)
    invalid["world_bible"]["entities"][-1]["components"][grant.CONFIG]["data"]["programs"][0]["when"]["value"] = 999
    assert edit(api, first, invalid).status_code == 409
    reviewed = ok(edit(api, first, edited))
    saved = ok(confirm(api, reviewed))
    assert saved["world"]["world_bible"]["entities"][-1]["components"][grant.CONFIG]["schema_version"] == 5


def test_npl03_multiple_alternatives_normalize_and_dedup_without_erasing_distinct_gate():
    from test_external_composer import add_slot
    world, initial, source = prepare(qualified=2)
    for key in ("alias", "second"):
        add_slot(world, key)
        world.world_bible.mechanics["actions"][op.rule_id(key)]["objective_allocation_gate"] = copy.deepcopy(
            world.world_bible.mechanics["actions"][op.rule_id("slot")]["objective_allocation_gate"])
    world.world_bible.mechanics["actions"][op.rule_id("second")]["objective_allocation_gate"]["difficulty"] = 2
    source.data["programs"] = [make_program("slot"), make_program("second"), make_program("alias")]
    source.data["programs"][-1]["effects"].reverse()
    final = settled(world, initial)
    proposals = pair.proposals_for(world, final)
    assert [p.payload.opportunity_id for p in proposals] == ["alias", "second"]
    assert len({p.payload.mechanism_digest for p in proposals}) == 2
    assert pair.proposals_for(world, final) == proposals
    accepted, events = StateTransitionService.apply_director_external_pair(world, final, proposals[1])
    assert len(events) == 2 and op.claim_available(world, accepted, "second")
    assert not op.claim_available(world, accepted, "slot") and not op.claim_available(world, accepted, "alias")
    assert not pair.proposals_for(world, accepted)
    assert not grant.grant_proposals(world, accepted)


def test_npl02_malformed_compiler_program_never_releases_any_leg(api, monkeypatch):
    from test_world_review_lifecycle import install_mock, compile_draft
    from test_external_composer import add_slot
    world, _, source = prepare()
    add_slot(world, "independent", reward=2)
    source.data["programs"][0]["when"]["value"] = True
    # Include a same-named rule that would be ordinary without its slot.
    world.world_bible.mechanics["actions"]["decline_opportunity_slot"] = {
        "label": "拒绝", "minutes": 0}
    install_mock(monkeypatch, world.model_dump(mode="json"))
    first = ok(compile_draft(api))
    bible = first["world"]["world_bible"]
    assert not any(e["ref"]["kind"] in {"opportunity", "external_effect"} for e in bible["entities"])
    assert not any(k.startswith(("opportunity_", "decline_opportunity_"))
                   for k in bible["mechanics"]["actions"])
