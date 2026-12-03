"""N01 actual V5 registry dispatch, synthetic accepted NPL1 fixtures only."""
import pytest

from app.domain.narrative_program import DebitReference, OpeningReference
from app.schemas import WorldState
from app.services import external_pair as pair, external_resource_grant as grant
from app.services import opportunity_rules as op, npl_capability_registry as registry
from app.services.actor_evidence import actor_known_events
from test_director_opportunities import both, configure_api
from test_external_resource_grant import KEY, records, accepted_grants
from test_f6_exit_matrix import seed
from test_local_npc_behavior import offline
from test_npl_narrative_program import prepare, settled


@pytest.mark.parametrize("guard", [2, 3])
def test_actual_saved_and_ephemeral_v5_registry_dispatch(offline, monkeypatch, guard):
    world, initial, source = prepare(guard=guard)
    # Normalization must not make the order of the authored refs a different
    # authority or a sequential effect.
    source.data["programs"][0]["effects"].reverse()
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    observed = []
    actual_bind = registry.bind_v5_capabilities

    def observe(world, state, proposal):
        bound = actual_bind(world, state, proposal)
        observed.append((bound, state.model_dump(mode="json")))
        return bound

    monkeypatch.setattr(registry, "bind_v5_capabilities", observe)
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid,
                  "观察", "npl2-registry")
    snapshot = result["world_state"]
    applied = guard == 2
    assert snapshot["minute_of_day"] == initial.minute_of_day
    assert snapshot["entity_attributes"]["character:hero"]["supply"] == (1 if applied else 2)
    assert len(records(snapshot)) == len(accepted_grants(snapshot)) == int(applied)
    final = WorldState.model_validate(snapshot)
    assert op.claim_available(world, final, "slot") == applied
    assert bool(observed) == applied
    if applied:
        for (opening, debit), before in observed:
            assert type(opening.reference) is OpeningReference
            assert type(debit.reference) is DebitReference
            assert opening.reference.capability_id == opening.definition_ref.id == "slot"
            assert debit.reference.capability_id == debit.definition_ref.id == KEY
            assert opening.version == 1 and debit.version == 5
            assert opening.location_ref == debit.location_ref
            assert debit.location_ref.id == "port"
            assert opening.configuration_digest == debit.configuration_digest == records(snapshot)[0]["config_digest"]
            assert opening.snapshot_digest == debit.snapshot_digest == op.snapshot_digest(WorldState.model_validate(before))
            assert opening.attribute_write is None
            assert debit.attribute_write == ("character:hero", "supply")
            assert debit.bounds == (0, 5) and debit.delta == -1
            assert before["entity_attributes"]["character:hero"]["supply"] == 2
        ids = {op.event_id("slot", final.turn_index), grant.event_id(KEY, final.turn_index)}
        assert sum(e.id in ids for e in final.events) == 2
        assert not ids & {e.id for e in actor_known_events(final, "mira")}
        assert not pair.proposals_for(world, final)
        assert registry.dispatch_reviewed_pair is not None
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "观察", "request_id": "npl2-registry"}).status_code == 409


def test_registry_rejects_stale_or_unbound_capability_without_mutation():
    world, initial, _ = prepare()
    stage = settled(world, initial)
    proposal, = pair.proposals_for(world, stage)
    before = stage.model_dump(mode="json")
    for patch in ({"config_digest": "0" * 64}, {"opportunity_id": "unknown"},
                  {"base_digest": "0" * 64}):
        forged = proposal.model_copy(update={"payload": proposal.payload.model_copy(update=patch)})
        with pytest.raises((ValueError, KeyError)):
            registry.bind_v5_capabilities(world, stage, forged)
        with pytest.raises(ValueError):
            pair.candidate(world, stage, forged)
        assert stage.model_dump(mode="json") == before
