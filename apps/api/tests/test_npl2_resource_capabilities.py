"""N02 detached resource contract, actual NPL1/F2 consumers, synthetic only."""
import pytest

from app.schemas import StateDelta
from app.services import external_pair as pair, external_resource_grant as grant
from app.services import opportunity_rules as op
from app.services.npl_resource_capabilities import (
    configuration_digest, reviewed_external_resource, reviewed_player_transfer,
)
from app.services.state_transition import StateTransitionService
from test_external_resource_grant import prepare as grant_world
from test_npl_resource_debit import debit_world
from test_npl_narrative_program import prepare as pair_world, settled
from test_rule_package_action_executor import make_world, make_state, make_request, make_proposal


@pytest.mark.parametrize("debit", [False, True])
def test_reviewed_external_matches_real_f3_and_rejects_replay(debit):
    world, initial = debit_world() if debit else grant_world()
    state = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index + 1).state
    proposal, = grant.grant_proposals(world, state)
    request = grant.grant_request(world, state, proposal)
    before = state.model_dump_json()
    result = reviewed_external_resource(world, state, request, proposal)
    write, = result.writes
    assert write.owner == "character:hero" and write.attribute == "supply"
    assert (write.before, write.after) == ((2, 1) if debit else (0, 2))
    assert result.consumed_minutes == 0 and result.state.events == state.events
    accepted, event = StateTransitionService.apply_director_resource_grant(world, state, proposal)
    assert event is not None and result.event_inputs == (event,)
    assert accepted.entity_attributes == result.state.entity_attributes
    assert accepted.entity_states == result.state.entity_states
    with pytest.raises(ValueError):
        reviewed_external_resource(world, accepted, request, proposal)
    with pytest.raises(ValueError):
        reviewed_external_resource(world, state, request.model_copy(update={"requested_by": "player"}), proposal)
    assert state.model_dump_json() == before


def test_v5_never_split_pair():
    world, initial, _ = pair_world()
    state = settled(world, initial)
    proposal, = pair.proposals_for(world, state)
    request = pair.request_for(world, state, proposal)
    prior = state.model_dump_json()
    result = reviewed_external_resource(world, state, request, proposal)
    expected, events = pair.settled_candidate(world, state, proposal)
    assert result.event_inputs == events
    assert result.state.entity_states == expected.entity_states
    assert result.state.entity_attributes == expected.entity_attributes
    assert len(result.record_refs) == 2 and result.writes[0].after == 1
    assert state.model_dump_json() == prior


def transfer_fixture():
    world = make_world()
    world.world_bible.mechanics["attributes"]["energy"]["unit"] = "energy-point"
    state = make_state()
    # Real normalized balances; do not use the engine's missing-value defaults.
    state.entity_attributes["character:npc-1"]["progress"] = 0
    state.entity_attributes["faction:guild"]["progress"] = 0
    request = make_request("transfer", target=True)
    return world, state, request, make_proposal(request, "transfer")


def run(world, state, request, proposal, **overrides):
    bindings = dict(expected_snapshot_digest=op.snapshot_digest(state),
                    expected_configuration_digest=configuration_digest(world))
    bindings.update(overrides)
    return reviewed_player_transfer(world, state, request, proposal, **bindings)


def test_transfer_real_f2_conservation_and_exact_candidate():
    world, state, request, proposal = transfer_fixture()
    before = state.model_dump_json()
    result = run(world, state, request, proposal)
    assert [(w.owner, w.before, w.after, w.unit) for w in result.writes] == [
        ("character:player", 40, 30, "energy-point"),
        ("character:npc-1", 30, 40, "energy-point")]
    assert result.consumed_minutes == 15 and not result.event_inputs
    assert result.state.minute_of_day == state.minute_of_day
    assert result.state.events == state.events and state.model_dump_json() == before
    assert run(world, state, request, proposal) == result


@pytest.mark.parametrize("fault", ["missing", "insufficient", "cap", "unit", "stale",
                                    "config", "system", "self", "wrong_owner", "reverse",
                                    "unknown", "condition_missing"])
def test_transfer_rejects_without_mutation(fault):
    world, state, request, proposal = transfer_fixture()
    overrides = {}
    if fault == "missing":
        del state.entity_attributes["character:npc-1"]["energy"]
    elif fault == "insufficient":
        state.entity_attributes["character:player"]["energy"] = 9
    elif fault == "cap":
        state.entity_attributes["character:npc-1"]["energy"] = 95
    elif fault == "unit":
        del world.world_bible.mechanics["attributes"]["energy"]["unit"]
    elif fault == "stale":
        overrides["expected_snapshot_digest"] = "0" * 64
    elif fault == "config":
        overrides["expected_configuration_digest"] = "0" * 64
    elif fault == "system":
        request = request.model_copy(update={"requested_by": "system"})
    elif fault == "self":
        request = request.model_copy(update={"target_refs": [request.actor_ref]})
        proposal = proposal.model_copy(update={"target_refs": [request.actor_ref]})
    elif fault == "wrong_owner":
        request = request.model_copy(update={"actor_ref": request.target_refs[0]})
    elif fault == "reverse":
        world.world_bible.mechanics["actions"]["transfer"]["success_effects"][0]["role"] = "target"
    elif fault == "unknown":
        proposal = proposal.model_copy(update={"payload": proposal.payload.model_copy(update={"rule_id": "absent"})})
    else:
        world.world_bible.mechanics["actions"]["transfer"]["conditions"] = [
            {"role": "target", "attribute": "progress", "op": "ne", "value": 1}]
        del state.entity_attributes["character:npc-1"]["progress"]
    before = state.model_dump_json()
    with pytest.raises(ValueError):
        run(world, state, request, proposal, **overrides)
    assert state.model_dump_json() == before
