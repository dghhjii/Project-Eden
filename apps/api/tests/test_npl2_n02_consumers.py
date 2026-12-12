"""Real existing saved/ephemeral paths, not a claim of new registry dispatch."""
import pytest

from app.domain.actions import ActionProposal, ActionRequest, RuleActionPayload
from app.domain.entities import EntityRef
from app.schemas import StateDelta
from app.services import external_resource_grant as grant
from app.services.npl_resource_capabilities import (
    configuration_digest, reviewed_external_resource, reviewed_player_transfer,
)
from app.services import opportunity_rules as op
from app.services.state_transition import StateTransitionService

from app.repositories.sessions import get_session
from test_director_opportunities import both, configure_api
from test_external_resource_grant import prepare, records, accepted_grants, RULE
from test_f6_exit_matrix import seed, ok
from test_local_npc_behavior import offline
from test_npl_resource_debit import debit_world
from test_structured_actions import (
    saved_options, ephemeral_options, choose, saved_turn, ephemeral_turn,
)


@pytest.mark.parametrize("debit", [False, True])
def test_resource_effect_then_actual_f8_eligibility(offline, monkeypatch, debit):
    world, initial = debit_world() if debit else prepare()
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    observed = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "n02-effect")
    snapshot = observed["world_state"]
    # Reconstruct the exact pre-grant F3 snapshot, then compare the local N02
    # detached candidate with the actual saved/ephemeral consumer result.
    candidate_input = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index + 1).state
    proposal, = grant.grant_proposals(world, candidate_input)
    request = grant.grant_request(world, candidate_input, proposal)
    candidate = reviewed_external_resource(world, candidate_input, request, proposal)
    candidate_json = candidate.state.model_dump(mode="json")
    assert candidate_json["entity_attributes"] == snapshot["entity_attributes"]
    # F3 HTTP responses are JSON; compare the typed extension models through
    # their canonical JSON representation, not Pydantic objects to dicts.
    assert candidate_json["entity_states"] == snapshot["entity_states"]
    assert (candidate_json["turn_index"], candidate_json["day_index"],
            candidate_json["minute_of_day"]) == (
        snapshot["turn_index"], snapshot["day_index"], snapshot["minute_of_day"])
    assert len(candidate.writes) == 1 and candidate.writes[0].after - candidate.writes[0].before == (
        grant.resource_delta(grant.config_for(world, proposal.payload.grant_id)[1]))
    assert len(records(snapshot)) == len(accepted_grants(snapshot)) == 1
    assert snapshot["entity_attributes"]["character:hero"]["supply"] == (1 if debit else 2)
    saved, ephemeral = saved_options(offline, sid), ephemeral_options(offline, world, snapshot)
    for pool in (saved, ephemeral):
        assert (RULE in {o["selection"]["action_id"] for o in pool["options"]}) == (not debit)
    if not debit:
        a = ok(saved_turn(offline, sid, choose(saved), "n02-use"))
        b = ok(ephemeral_turn(offline, world, snapshot, choose(ephemeral)))
        assert a["world_state"] == b["world_state"]
        assert a["world_state"]["entity_attributes"]["character:hero"]["supply"] == 0
        assert records(a["world_state"]) == records(snapshot)
        assert saved_turn(offline, sid, choose(saved), "n02-use").status_code == 409
        assert get_session(sid)["world_state"].model_dump(mode="json") == a["world_state"]


@pytest.mark.parametrize("amount,target,applied", [
    (1, "character:mira", True), (3, "character:mira", False),
    (1, "mira", False),
])
def test_ordinary_player_transfer_real_dual_api(offline, monkeypatch, amount, target, applied):
    # Legacy ordinary targeted rule path: F8 structured selection does not
    # expose general targeted transfers on this frozen parent.
    world, initial = prepare(before=2)
    world.world_bible.entities = []
    world.world_bible.mechanics["attributes"]["supply"]["unit"] = "supply-point"
    world.world_bible.mechanics["actions"] = {
        "transfer": {"label": "赠送补给", "requires_target": True, "minutes": 0,
                     "success_effects": [{"role": "actor", "attribute": "supply",
                                          "op": "transfer", "value": amount}]}}
    # Supply is the only authored attribute in this fixture. Start from the
    # canonical F3 owner map so the detached candidate and real F2 handler see
    # the same legacy character/faction projection (no stale prior-package keys).
    initial.entity_attributes = {
        **{f"character:{item.id}": {"supply": 0}
           for item in world.world_bible.characters if item.id},
        **{f"faction:{item.id}": {"supply": 0}
           for item in world.world_bible.factions if item.id},
    }
    initial.entity_attributes["character:hero"]["supply"] = 2
    initial.entity_attributes["character:mira"]["supply"] = 1
    recipient = next(c for c in world.world_bible.characters if c.id == "mira")
    action = f"我把{amount}份补给赠送给{recipient.name}"
    candidate = None
    if applied:
        actor_ref = EntityRef(kind="character", id="hero")
        target_ref = EntityRef(kind="character", id="mira")
        request = ActionRequest(
            action_id="transfer", intent=action, actor_ref=actor_ref,
            target_refs=[target_ref], requested_by="player",
            expected_turn_index=initial.turn_index, rule_version=1)
        proposal = ActionProposal(
            proposal_id="n02-transfer", action_id="transfer", action_kind="player.rule",
            target_refs=[target_ref], payload=RuleActionPayload(rule_id="transfer"))
        candidate = reviewed_player_transfer(
            world, initial, request, proposal,
            expected_snapshot_digest=op.snapshot_digest(initial),
            expected_configuration_digest=configuration_digest(world))
        assert [(w.owner, w.attribute, w.before, w.after) for w in candidate.writes] == [
            ("character:hero", "supply", 2, 1),
            ("character:mira", "supply", 1, 2)]
        assert sum(w.before for w in candidate.writes) == sum(w.after for w in candidate.writes)
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 0, "rule_actions": [
        {"action_id": "transfer", "target_entity_id": target, "summary": action}]})
    sid = seed(world, initial)
    for pool in (saved_options(offline, sid),
                 ephemeral_options(offline, world, initial.model_dump(mode="json"))):
        assert "transfer" not in {o["selection"]["action_id"] for o in pool["options"]}
    result = both(offline, world, initial.model_dump(mode="json"), sid, action, "n02-transfer")
    state = result["world_state"]
    balances = state["entity_attributes"]
    assert fake.calls == [initial.turn_index, initial.turn_index]
    assert balances["character:hero"]["supply"] == (1 if applied else 2), result
    assert balances["character:mira"]["supply"] == (2 if applied else 1)
    assert sum(balances[k]["supply"] for k in ("character:hero", "character:mira")) == 3
    if candidate is not None:
        assert candidate.state.entity_attributes == balances
    assert state["minute_of_day"] == initial.minute_of_day
    assert len([e for e in state["events"]
                if e["id"] == f"turn-{state['turn_index']}-rule-transfer"]) == int(applied)
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": action, "request_id": "n02-transfer"}).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == state
