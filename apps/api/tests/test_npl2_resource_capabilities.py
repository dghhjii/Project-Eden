"""N02 detached resource contract, actual NPL1/F2 consumers, synthetic only."""
import pytest

from app.schemas import StateDelta
from app.services import external_pair as pair, external_resource_grant as grant
from app.services import opportunity_rules as op
from app.services.npl_resource_capabilities import (
    configuration_digest, reviewed_external_resource, reviewed_player_transfer,
)
from app.services.state_transition import StateTransitionService
from test_external_resource_grant import prepare as grant_world, RULE as GRANT_CONSUMER_RULE
from test_npl_resource_debit import debit_world
from test_npl_narrative_program import prepare as pair_world, settled
from test_rule_package_action_executor import make_world, make_state, make_request, make_proposal
from test_objective_contest import mechanics as objective_contest_mechanics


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
    assert result.writes == (write,)
    expected_attributes = {key: dict(values) for key, values in state.entity_attributes.items()}
    expected_attributes[write.owner][write.attribute] = write.after
    assert result.state.entity_attributes == expected_attributes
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
    proposals = pair.proposals_for(world, state)
    proposal, = proposals
    request = pair.request_for(world, state, proposal)
    prior = state.model_dump_json()
    result = reviewed_external_resource(world, state, request, proposal)
    expected, events = pair.settled_candidate(world, state, proposal)
    assert result.event_inputs == events
    assert result.state.entity_states == expected.entity_states
    assert result.state.entity_attributes == expected.entity_attributes
    assert len(result.record_refs) == 2 and result.writes[0].after == 1
    assert state.model_dump_json() == prior
    stale = proposal.model_copy(update={
        "payload": proposal.payload.model_copy(update={"base_digest": "0" * 64})})
    with pytest.raises(ValueError):
        reviewed_external_resource(world, state, request, stale)
    mismatched = request.model_copy(update={"expected_turn_index": state.turn_index + 1})
    with pytest.raises(ValueError):
        reviewed_external_resource(world, state, mismatched, proposal)
    assert state.model_dump_json() == prior


def external_candidate_fixture(*, debit=False):
    world, initial = debit_world() if debit else grant_world()
    state = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index + 1).state
    proposal, = grant.grant_proposals(world, state)
    return world, state, grant.grant_request(world, state, proposal), proposal


@pytest.mark.parametrize("fault", [
    "missing_owner", "missing_balance", "wrong_scalar", "below_minimum",
    "above_maximum", "stale_request", "mismatched_proposal",
])
def test_external_rejects_bad_account_or_review_binding_without_mutation(fault):
    world, state, request, proposal = external_candidate_fixture()
    bad_state = state.model_copy(deep=True)
    if fault == "missing_owner":
        del bad_state.entity_attributes["character:hero"]
    elif fault == "missing_balance":
        del bad_state.entity_attributes["character:hero"]["supply"]
    elif fault == "wrong_scalar":
        bad_state.entity_attributes["character:hero"]["supply"] = True
    elif fault == "below_minimum":
        bad_state.entity_attributes["character:hero"]["supply"] = -1
    elif fault == "above_maximum":
        bad_state.entity_attributes["character:hero"]["supply"] = 6
    elif fault == "stale_request":
        request = request.model_copy(update={"expected_turn_index": state.turn_index + 1})
    else:
        proposal = proposal.model_copy(update={
            "payload": proposal.payload.model_copy(update={"base_digest": "0" * 64})})
    before = bad_state.model_dump_json()
    with pytest.raises(ValueError):
        reviewed_external_resource(world, bad_state, request, proposal)
    assert bad_state.model_dump_json() == before


def add_protected_contest_counters(world, state, owners):
    """Use the frozen ObjectiveContestSpec.counter_keys protection contract."""
    contest = objective_contest_mechanics()
    world.world_bible.mechanics["attributes"].update(contest["attributes"])
    world.world_bible.mechanics["actions"]["protected_practice"] = contest["actions"]["practice"]
    for owner in owners:
        state.entity_attributes[owner].update(match_score=0, match_credit=4)


def test_external_resource_cannot_write_reviewed_objective_contest_counter():
    world, initial = grant_world()
    entity = world.world_bible.entities[-1]
    entity.components[grant.CONFIG].data["attribute_id"] = "match_score"
    # The frozen ObjectiveContestSpec targets Mira as well as the protagonist.
    # F3 validates both owners before accepting even a zero-time transition.
    initial.entity_attributes["character:hero"] = {"supply": 0}
    initial.entity_attributes["character:mira"] = {"supply": 0}
    add_protected_contest_counters(
        world, initial, ("character:hero", "character:mira"))
    world.world_bible.mechanics["actions"][GRANT_CONSUMER_RULE]["costs"][0]["attribute"] = "match_score"
    expected_keys = set(world.world_bible.mechanics["attributes"])
    assert set(initial.entity_attributes["character:hero"]) == expected_keys
    assert set(initial.entity_attributes["character:mira"]) == expected_keys

    initial_before = initial.model_dump_json()
    transition = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index + 1)
    assert transition.status == "accepted", transition.warnings
    state = transition.state
    assert state.turn_index == initial.turn_index + 1
    assert initial.model_dump_json() == initial_before

    # The ordinary V1 grant is genuinely eligible before the protected write
    # guard rejects its target counter. Do not lower the authored due turn.
    grant.config_for(world, "supply")
    grant._eligible(world, state, "supply")
    assert len(grant.definitions(world)) == 1
    assert not grant.pair_only(world, "supply")
    proposal, = grant.grant_proposals(world, state)
    assert proposal.action_kind == "system.resource_grant"
    assert proposal.payload.grant_id == "supply"
    request = grant.grant_request(world, state, proposal)
    before = state.model_dump_json()
    with pytest.raises(ValueError, match="protected resource"):
        reviewed_external_resource(world, state, request, proposal)
    assert state.model_dump_json() == before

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
    expected = {key: dict(values) for key, values in state.entity_attributes.items()}
    expected["character:player"]["energy"] = 30
    expected["character:npc-1"]["energy"] = 40
    assert result.state.entity_attributes == expected
    assert [(w.owner, w.attribute, w.unit, w.bounds, w.before, w.after) for w in result.writes] == [
        ("character:player", "energy", "energy-point", (0, 100), 40, 30),
        ("character:npc-1", "energy", "energy-point", (0, 100), 30, 40)]
    assert sum(w.before for w in result.writes) == sum(w.after for w in result.writes)
    assert result.state.minute_of_day == state.minute_of_day
    assert result.state.events == state.events and state.model_dump_json() == before
    assert run(world, state, request, proposal) == result


def test_transfer_candidate_matches_f2_default_attribute_normalization():
    world, state, request, proposal = transfer_fixture()
    # F2 materializes every RulePackage attribute for each legacy character
    # and faction. A missing unrelated faction progress value is filled from
    # its authored default; source/target balances remain explicit and required.
    del state.entity_attributes["faction:guild"]["progress"]
    before = state.model_dump_json()
    result = run(world, state, request, proposal)
    assert result.state.entity_attributes["faction:guild"] == {
        "energy": 25, "progress": 0,
    }
    assert result.state.entity_attributes["character:player"]["energy"] == 30
    assert result.state.entity_attributes["character:npc-1"]["energy"] == 40
    assert state.model_dump_json() == before



@pytest.mark.parametrize("fault", [
    "missing", "missing_owner", "missing_source_balance", "insufficient", "cap", "unit",
    "wrong_scalar_source", "wrong_scalar_target", "below_minimum_source",
    "above_maximum_target", "invalid_unrelated_balance", "stale", "stale_turn",
    "config", "system", "self",
    "wrong_owner", "mismatched_target", "reverse", "unknown", "condition_missing",
])
def test_transfer_rejects_without_mutation(fault):
    world, state, request, proposal = transfer_fixture()
    overrides = {}
    if fault == "missing":
        del state.entity_attributes["character:npc-1"]["energy"]
    elif fault == "missing_owner":
        del state.entity_attributes["character:npc-1"]
    elif fault == "missing_source_balance":
        del state.entity_attributes["character:player"]["energy"]
    elif fault == "insufficient":
        state.entity_attributes["character:player"]["energy"] = 9
    elif fault == "cap":
        state.entity_attributes["character:npc-1"]["energy"] = 95
    elif fault == "unit":
        del world.world_bible.mechanics["attributes"]["energy"]["unit"]
    elif fault == "wrong_scalar_source":
        state.entity_attributes["character:player"]["energy"] = True
    elif fault == "wrong_scalar_target":
        state.entity_attributes["character:npc-1"]["energy"] = True
    elif fault == "below_minimum_source":
        state.entity_attributes["character:player"]["energy"] = -1
    elif fault == "above_maximum_target":
        state.entity_attributes["character:npc-1"]["energy"] = 101
    elif fault == "invalid_unrelated_balance":
        state.entity_attributes["faction:guild"]["energy"] = True
    elif fault == "stale":
        overrides["expected_snapshot_digest"] = "0" * 64
    elif fault == "config":
        overrides["expected_configuration_digest"] = "0" * 64
    elif fault == "stale_turn":
        request = request.model_copy(update={"expected_turn_index": state.turn_index + 1})
    elif fault == "system":
        request = request.model_copy(update={"requested_by": "system"})
    elif fault == "self":
        request = request.model_copy(update={"target_refs": [request.actor_ref]})
        proposal = proposal.model_copy(update={"target_refs": [request.actor_ref]})
    elif fault == "wrong_owner":
        request = request.model_copy(update={"actor_ref": request.target_refs[0]})
    elif fault == "mismatched_target":
        proposal = proposal.model_copy(update={"target_refs": [request.actor_ref]})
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



def test_transfer_cannot_write_reviewed_objective_contest_counter():
    world, state, request, proposal = transfer_fixture()
    add_protected_contest_counters(world, state,
                                   ("character:player", "character:npc-1"))
    world.world_bible.mechanics["actions"]["transfer"]["success_effects"][0][
        "attribute"] = "match_score"
    before = state.model_dump_json()
    with pytest.raises(ValueError, match="protected or untyped transfer resource"):
        run(world, state, request, proposal)
    assert state.model_dump_json() == before

@pytest.mark.parametrize("version", [2, 3])
def test_reviewed_external_pair_v2_v3_matches_real_f3_without_split(version):
    """The N02 detached resource candidate preserves both legacy pair contracts."""
    if version == 2:
        from test_external_pair import prepare as prepare_v2, final_snapshot

        world, initial = prepare_v2()
        state = final_snapshot(world, initial)
    else:
        from test_external_composer import prepare as prepare_v3

        world, initial, _ = prepare_v3()
        outcome = StateTransitionService.apply_with_outcome(
            world, initial, StateDelta(time_advance_minutes=0), initial.turn_index + 1)
        assert outcome.status == "accepted", outcome.warnings
        state = outcome.state

    source = next(e for e in world.world_bible.entities if e.ref.id == "supply")
    assert source.components[grant.CONFIG].schema_version == version
    proposals = pair.proposals_for(world, state)
    selected_ids = [proposal.payload.opportunity_id for proposal in proposals]
    if version == 2:
        assert selected_ids == ["slot"]
    else:
        assert len(selected_ids) == 2
        assert set(selected_ids) == {"slot", "second"}
    prior = state.model_dump_json()

    # V3 exposes multiple independently selectable alternatives. Validate each
    # against the same untouched snapshot; neither candidate may split its pair.
    for proposal in proposals:
        request = pair.request_for(world, state, proposal)
        candidate = reviewed_external_resource(world, state, request, proposal)
        expected, events = pair.settled_candidate(world, state, proposal)
        assert candidate.event_inputs == events
        assert len(candidate.record_refs) == 2
        assert len(candidate.writes) == 1
        assert candidate.state.entity_attributes == expected.entity_attributes
        assert candidate.state.entity_states == expected.entity_states
        assert candidate.state.events == state.events
        assert candidate.consumed_minutes == 0
        assert state.model_dump_json() == prior

        stale = proposal.model_copy(update={
            "payload": proposal.payload.model_copy(update={"base_digest": "0" * 64})})
        with pytest.raises(ValueError):
            reviewed_external_resource(world, state, request, stale)
        mismatched = request.model_copy(update={"expected_turn_index": state.turn_index + 1})
        with pytest.raises(ValueError):
            reviewed_external_resource(world, state, mismatched, proposal)
        assert state.model_dump_json() == prior

        accepted, accepted_events = StateTransitionService.apply_director_external_pair(
            world, state, proposal)
        assert accepted_events == events
        assert accepted.entity_attributes == candidate.state.entity_attributes
        assert accepted.entity_states == candidate.state.entity_states
        assert accepted.turn_index == state.turn_index
        assert accepted.minute_of_day == state.minute_of_day
        assert state.model_dump_json() == prior
        assert StateTransitionService.apply_director_external_pair(
            world, accepted, proposal) == (accepted, ())
        with pytest.raises(ValueError):
            reviewed_external_resource(world, accepted, request, proposal)
        assert state.model_dump_json() == prior
