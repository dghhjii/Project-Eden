"""N01 actual V5 registry dispatch, synthetic accepted NPL1 fixtures only."""
import pytest

from app.domain.narrative_program import DebitReference, OpeningReference
from app.schemas import WorldState
from app.services import external_pair as pair, external_resource_grant as grant
from app.services import opportunity_rules as op, npl_capability_registry as registry
from app.services.actor_evidence import actor_known_events
from app.services.state_transition import StateTransitionService
from test_director_opportunities import both, configure_api
from test_external_resource_grant import KEY, records, accepted_grants
from test_f6_exit_matrix import seed
from test_local_npc_behavior import offline
from test_npl_narrative_program import prepare, settled


@pytest.mark.parametrize("guard", [2, 3])
def test_actual_saved_and_ephemeral_v5_registry_dispatch(offline, monkeypatch, guard):
    world, initial, source = prepare(resource="grain", label="粮食", consumer="领取口粮", guard=guard)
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
                  "我想与在场同伴谈谈近况", "npl2-registry")
    snapshot = result["world_state"]
    applied = guard == 2
    assert snapshot["minute_of_day"] == initial.minute_of_day
    assert snapshot["entity_attributes"]["character:hero"]["grain"] == (1 if applied else 2)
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
            assert debit.attribute_write == ("character:hero", "grain")
            assert debit.bounds == (0, 5) and debit.delta == -1
            assert before["entity_attributes"]["character:hero"]["grain"] == 2
        ids = {op.event_id("slot", final.turn_index), grant.event_id(KEY, final.turn_index)}
        assert sum(e.id in ids for e in final.events) == 2
        assert not ids & {e.id for e in actor_known_events(final, "mira")}
        assert not pair.proposals_for(world, final)
        assert registry.dispatch_reviewed_pair is not None
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "npl2-registry"}).status_code == 409


def test_registry_rejects_stale_or_unbound_capability_without_mutation():
    world, initial, _ = prepare(resource="grain", label="粮食", consumer="领取口粮")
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

@pytest.mark.parametrize("digest_field", ["config_digest", "mechanism_digest"])
def test_f3_rejects_forged_v5_digest_without_partial_writes(digest_field):
    world, initial, _ = prepare(resource="grain", label="粮食", consumer="领取口粮")
    stage = settled(world, initial)
    proposal, = pair.proposals_for(world, stage)

    # Start from a valid reviewed V5 proposal; alter exactly one digest while
    # keeping the snapshot and all other bindings unchanged.
    original_digest = getattr(proposal.payload, digest_field)
    forged_payload = proposal.payload.model_copy(update={digest_field: "0" * 64})
    forged = proposal.model_copy(update={"payload": forged_payload})
    assert getattr(forged.payload, digest_field) != original_digest
    assert forged.payload.base_digest == proposal.payload.base_digest

    before_json = stage.model_dump_json()
    accepted, events = StateTransitionService.apply_director_external_pair(world, stage, forged)

    # F3 rejects the stale/forged proposal as the original state, with no
    # opportunity leg, resource leg, accepted event, or serialized write.
    assert accepted is stage
    assert events == ()
    assert accepted.model_dump_json() == before_json

    snapshot = accepted.model_dump(mode="json")
    assert records(snapshot) == []
    assert accepted_grants(snapshot) == []
    assert not any(
        row["ref"] == {"kind": "opportunity", "id": forged.payload.opportunity_id}
        for row in snapshot["entity_states"]
    )
    pair_event_ids = {
        op.event_id(forged.payload.opportunity_id, stage.turn_index),
        grant.event_id(forged.payload.grant_id, stage.turn_index),
    }
    assert not any(event["id"] in pair_event_ids for event in snapshot["events"])



def test_catalog_is_complete_and_disabled_operations_fail_closed():
    assert len(registry.CAPABILITIES) == 25
    assert len({family for family, _ in registry.CAPABILITIES}) == 8
    enabled = {key for key, value in registry.CAPABILITIES.items() if value.enabled}
    assert enabled == {("resource", "grant"), ("resource", "debit"),
                       ("resource", "transfer"), ("entity", "introduce"),
                       ("entity", "state_change"), ("entity", "depart"),
                       ("social", "relationship_change"),
                       ("social", "membership_change"), ("social", "authority_change"),
                       ("information", "introduce"), ("information", "reveal"),
                       ("information", "transmit"),
                       ("environment", "location_state_change"),
                       ("environment", "modifier_apply"), ("environment", "modifier_remove"),
                       ("opportunity_task", "opportunity_open"), ("opportunity_task", "opportunity_close"),
                       ("opportunity_task", "task_introduce"), ("opportunity_task", "objective_change"),
                       ("constraint", "apply"), ("constraint", "remove"),
                       ("scheduling", "schedule"), ("scheduling", "cancel"),
                       ("scheduling", "reschedule"), ("scheduling", "condition_watch")}
    for key, definition in registry.CAPABILITIES.items():
        if definition.enabled:
            for version in definition.versions:
                assert registry.require_enabled(*key, version) is definition
        else:
            with pytest.raises(ValueError):
                registry.require_enabled(*key, 1)
    for version in (True, 0, 6, "1"):
        with pytest.raises(ValueError):
            registry.require_enabled("resource", "grant", version)
    with pytest.raises(ValueError):
        registry.require_enabled("unknown", "grant", 1)


def test_standalone_resource_dispatch_actual_both_apis(offline, monkeypatch):
    from test_external_resource_grant import prepare as prepare_grant
    world, initial = prepare_grant()
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    observed = []
    actual = registry.dispatch_standalone

    def observe(world, state, request, proposal):
        candidate = actual(world, state, request, proposal)
        observed.append((request, proposal, state, candidate))
        return candidate

    monkeypatch.setattr(registry, "dispatch_standalone", observe)
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid,
                  "我想与在场同伴谈谈近况", "n01-standalone-resource")
    assert len(accepted_grants(result["world_state"])) == 1
    assert len(observed) >= 4  # F2 and F3 in each API scope
    for request, proposal, before, after in observed:
        assert request.requested_by == "system"
        assert after.entity_attributes["character:hero"]["supply"] == 2
        snapshot = before.model_dump_json()
        forged = request.model_copy(update={"requested_by": "player"})
        with pytest.raises(ValueError):
            actual(world, before, forged, proposal)
        assert before.model_dump_json() == snapshot


def test_standalone_open_dispatch_actual_both_apis(offline, monkeypatch):
    from test_director_opportunities import prepare as prepare_open, configure
    from test_director_opportunities import records as opening_records
    world, initial, payload = prepare_open()
    configure(world, goal="g2")
    configure_api(monkeypatch, payload)
    observed = []
    actual = registry.dispatch_standalone

    def observe(world, state, request, proposal):
        candidate = actual(world, state, request, proposal)
        observed.append((state, request, proposal))
        return candidate

    monkeypatch.setattr(registry, "dispatch_standalone", observe)
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid,
                  "我想与在场同伴谈谈近况", "n01-standalone-opening")
    assert len(opening_records(result["world_state"])) == 1
    assert len(observed) >= 4
    for before, request, proposal in observed:
        snapshot = before.model_dump_json()
        forged = proposal.model_copy(update={"payload": proposal.payload.model_copy(
            update={"base_digest": "0" * 64})})
        with pytest.raises(ValueError):
            actual(world, before, request, forged)
        assert before.model_dump_json() == snapshot


def test_bound_contract_rejects_forgery_and_changed_source():
    from dataclasses import replace
    from test_external_resource_grant import prepare as prepare_grant
    world, initial = prepare_grant()
    stage = settled(world, initial)
    proposal, = grant.grant_proposals(world, stage)
    request = grant.grant_request(world, stage, proposal)
    bound = registry.bind_standalone(world, stage, request, proposal)
    assert bound.definition.operation == "grant"
    assert bound.parameter.before == 0 and bound.parameter.after == 2
    assert bound.parameter.delta == 2
    assert bound.beneficiary_ref.storage_key == "character:hero"
    assert bound.write_set == (("entity_states", bound.source_ref.storage_key),
                              ("entity_attributes", "character:hero", "supply"))
    assert registry.stage_admission_cost((bound,)) == 1
    before = stage.model_dump_json()
    for forged in (
        replace(bound, source_digest="0" * 64),
        replace(bound, receipt_id="forged"),
        replace(bound, parameter=replace(bound.parameter, unit="forged")),
        replace(bound, parameter=replace(bound.parameter, maximum=999)),
        replace(bound, beneficiary_ref=None),
    ):
        with pytest.raises(ValueError):
            registry._dispatch_stage(world, stage, (forged,))
        assert stage.model_dump_json() == before
    changed = world.model_copy(deep=True)
    changed.world_bible.entities[-1].components[grant.CONFIG].data["amount"] = 3
    with pytest.raises(ValueError):
        registry._dispatch_stage(changed, stage, (bound,))
    assert stage.model_dump_json() == before


def test_atomic_pair_cost_one_and_refuses_split_or_conflicting_stage(monkeypatch):
    from dataclasses import replace
    world, initial, _ = prepare(resource="grain", label="粮食", consumer="领取口粮")
    stage = settled(world, initial)
    proposal, = pair.proposals_for(world, stage)
    observed = []
    actual = registry._dispatch_stage

    def observe(world, state, contracts):
        observed.append(contracts)
        return actual(world, state, contracts)

    monkeypatch.setattr(registry, "_dispatch_stage", observe)
    accepted, events = StateTransitionService.apply_director_external_pair(world, stage, proposal)
    assert len(events) == 2 and accepted != stage
    assert observed
    before = stage.model_dump_json()
    for contracts in observed:
        opening, resource = contracts
        assert registry.stage_admission_cost(contracts) == 1
        assert opening.paired_opening_id == resource.paired_opening_id == "slot"
        for invalid in ((opening,), (resource,), (resource, opening),
                        (opening, replace(resource, receipt_id=opening.receipt_id)),
                        (opening, replace(resource, paired_opening_id="other"))):
            with pytest.raises(ValueError):
                actual(world, stage, invalid)
            assert stage.model_dump_json() == before
    assert pair.proposals_for(world, accepted) == ()


def test_f3_rejects_invalid_registry_result_without_committing(monkeypatch):
    world, initial, _ = prepare(resource="grain", label="粮食", consumer="领取口粮")
    stage = settled(world, initial)
    proposal, = pair.proposals_for(world, stage)
    actual = registry._dispatch_bound

    def fail_resource(world, state, contract):
        if contract.definition.family == "resource":
            raise ValueError("injected second leg failure")
        return actual(world, state, contract)

    monkeypatch.setattr(registry, "_dispatch_bound", fail_resource)
    before = stage.model_dump_json()
    accepted, events = StateTransitionService.apply_director_external_pair(world, stage, proposal)
    assert accepted is stage and events == ()
    assert stage.model_dump_json() == before


@pytest.mark.parametrize("version", [2, 3])
def test_historical_positive_pairs_share_one_stage_without_digest_changes(version):
    from test_external_pair import prepare as prepare_pair
    world, initial = prepare_pair()
    source = world.world_bible.entities[-1].components[grant.CONFIG]
    if version == 3:
        source.schema_version = 3
        source.data["paired_opportunity_ids"] = [source.data.pop("paired_opportunity_id")]
    stage = settled(world, initial)
    proposal, = pair.proposals_for(world, stage)
    opened, supplied = registry.dispatch_legacy_pair(world, stage, proposal)
    assert opened == op.open_candidate(world, stage, "slot")
    args = ("slot",) if version == 3 else ()
    assert supplied == grant.grant_candidate(world, stage, KEY, *args)
    accepted, events = StateTransitionService.apply_director_external_pair(world, stage, proposal)
    assert len(events) == 2
    assert records(accepted.model_dump(mode="json"))[0]["config_digest"] == proposal.payload.config_digest
    assert accepted.entity_attributes["character:hero"]["supply"] == 2


def test_v4_debit_uses_reviewed_unit_bounds_and_negative_delta():
    from test_npl_resource_debit import debit_world
    world, initial = debit_world()
    stage = settled(world, initial)
    proposal, = grant.grant_proposals(world, stage)
    request = grant.grant_request(world, stage, proposal)
    bound = registry.bind_standalone(world, stage, request, proposal)
    assert bound.source_version == 4 and bound.definition.operation == "debit"
    assert (bound.parameter.before, bound.parameter.delta, bound.parameter.after) == (2, -1, 1)
    accepted, event = StateTransitionService.apply_director_resource_grant(world, stage, proposal)
    assert event is not None
    assert accepted.entity_attributes["character:hero"]["supply"] == 1
    assert grant.grant_proposals(world, accepted) == ()
