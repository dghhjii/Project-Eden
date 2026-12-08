"""NPL2 N01: private capability catalog and reviewed runtime dispatch.

No new DSL or persisted authority. Bind from accepted definitions on every
invocation; detached constructors remain subject to the existing F2/F3 fence.
"""
import json
from hashlib import sha256
from dataclasses import dataclass
from typing import Literal
from types import MappingProxyType

from app.domain.actions import ExternalPairPayload, OpportunityOpenPayload, ResourceGrantPayload
from app.domain.entities import EntityRef
from app.domain.narrative_program import DebitReference, OpeningReference
from app.services import external_resource_grant as grant, opportunity_rules as op


@dataclass(frozen=True)
class BoundCapability:
    reference: DebitReference | OpeningReference
    definition_ref: EntityRef
    version: int
    location_ref: EntityRef
    configuration_digest: str
    snapshot_digest: str
    occurrence_id: str
    # The definition ref is the one state-record write. Only debit writes an
    # attribute, with the actual reviewed integer balance domain and unit.
    attribute_write: tuple[str, str] | None = None
    unit: str | None = None
    bounds: tuple[int, int] | None = None
    delta: int | None = None


def bind_v5_capabilities(world, state, proposal):
    """Resolve existing V5 refs, no caller/model-supplied amounts or permissions."""
    from app.services.external_pair import request_for
    request_for(world, state, proposal)
    payload = proposal.payload
    if not isinstance(payload, ExternalPairPayload):
        raise ValueError("typed external pair required")
    entity, spec, player, _, attr, _, digest = grant.config_for(
        world, payload.grant_id, payload.opportunity_id)
    if not isinstance(spec, grant.ComposableResourceDebitConfig):
        raise ValueError("reviewed V5 capability program required")
    slot, opening, _ = op.config_for(world, payload.opportunity_id)
    if (digest != payload.config_digest or payload.base_digest != op.snapshot_digest(state)
            or state.current_location_id != spec.location_id
            or opening.location_id != spec.location_id):
        raise ValueError("stale capability binding or scope")
    programs = [p for p in spec.programs
                if p.debit_id == entity.ref.id and p.opening_id == slot.ref.id]
    if len(programs) != 1:
        raise ValueError("exact reviewed capability pair required")
    refs = {type(ref): ref for ref in programs[0].effects}
    if set(refs) != set(_DISPATCH):
        raise ValueError("unsupported capability reference")
    require_enabled("resource", "debit", entity.components[grant.CONFIG].schema_version)
    require_enabled("opportunity_task", "opportunity_open", slot.components[op.CONFIG].schema_version)
    location = EntityRef(kind="location", id=spec.location_id)
    owner = EntityRef(kind="character", id=player.id).storage_key
    return (
        BoundCapability(refs[OpeningReference], slot.ref,
            slot.components[op.CONFIG].schema_version, location, digest,
            payload.base_digest, op.event_id(slot.ref.id, state.turn_index)),
        BoundCapability(refs[DebitReference], entity.ref,
            entity.components[grant.CONFIG].schema_version, location, digest,
            payload.base_digest, grant.event_id(entity.ref.id, state.turn_index),
            (owner, spec.attribute_id), attr.unit, (attr.minimum, attr.maximum),
            grant.resource_delta(spec)),
    )


# Exact discriminated reference types, not model strings or arbitrary code.
_DISPATCH = MappingProxyType({OpeningReference: "opportunity_open", DebitReference: "debit"})


def dispatch_reviewed_pair(world, state, proposal):
    """Keep the V5 reviewed reference binding and use common detached dispatch."""
    contracts = bind_v5_capabilities(world, state, proposal)
    payload = proposal.payload
    opening, debit = contracts
    bound_open = _bind_open(world, state, opening.definition_ref.id, paired=True)
    bound_debit = _bind_resource(world, state, debit.definition_ref.id, payload.opportunity_id)
    if (bound_debit.source_digest != debit.configuration_digest
            or bound_debit.receipt_id != debit.occurrence_id
            or bound_open.receipt_id != opening.occurrence_id
            or bound_debit.attribute_write != debit.attribute_write
            or bound_debit.parameter.delta != debit.delta):
        raise ValueError("inconsistent V5 capability binding")
    return _dispatch_stage(world, state, (bound_open, bound_debit))


# Catalog metadata is not authority. Only the three operations with existing
# lawful constructors are enabled; future modules must supply actual consumers.
@dataclass(frozen=True)
class CapabilityDefinition:
    family: str
    operation: str
    enabled: bool
    authority: Literal["reviewed_system", "reviewed_player"] | None = None
    parameter: Literal["integer_resource", "duration_minutes", "item_lifecycle", "social_information", "environment_task", "constraint_schedule"] | None = None
    versions: tuple[int, ...] = ()


_FAMILIES = (
    ("resource", ("grant", "debit", "transfer")),
    ("entity", ("introduce", "depart", "state_change")),
    ("social", ("relationship_change", "membership_change", "authority_change")),
    ("information", ("introduce", "reveal", "transmit")),
    ("environment", ("location_state_change", "modifier_apply", "modifier_remove")),
    ("opportunity_task", ("opportunity_open", "opportunity_close", "task_introduce", "objective_change")),
    ("constraint", ("apply", "remove")),
    ("scheduling", ("schedule", "cancel", "reschedule", "condition_watch")),
)
_ENABLED = {
    ("resource", "grant"): ("reviewed_system", "integer_resource", (1, 2, 3)),
    ("resource", "debit"): ("reviewed_system", "integer_resource", (4, 5)),
    ("resource", "transfer"): ("reviewed_player", "integer_resource", (1,)),
    ("entity", "introduce"): ("reviewed_system", "item_lifecycle", (1,)),
    ("entity", "state_change"): ("reviewed_system", "item_lifecycle", (1,)),
    ("entity", "depart"): ("reviewed_system", "item_lifecycle", (1,)),
    ("social", "relationship_change"): ("reviewed_system", "social_information", (1,)),
    ("social", "membership_change"): ("reviewed_system", "social_information", (1,)),
    ("social", "authority_change"): ("reviewed_system", "social_information", (1,)),
    ("information", "introduce"): ("reviewed_system", "social_information", (1,)),
    ("information", "reveal"): ("reviewed_system", "social_information", (1,)),
    ("information", "transmit"): ("reviewed_system", "social_information", (1,)),
    ("environment", "location_state_change"): ("reviewed_system", "environment_task", (1,)),
    ("environment", "modifier_apply"): ("reviewed_system", "environment_task", (1,)),
    ("environment", "modifier_remove"): ("reviewed_system", "environment_task", (1,)),
    ("opportunity_task", "opportunity_close"): ("reviewed_system", "environment_task", (1,)),
    ("opportunity_task", "task_introduce"): ("reviewed_system", "environment_task", (1,)),
    ("opportunity_task", "objective_change"): ("reviewed_system", "environment_task", (1,)),
    ("constraint", "apply"): ("reviewed_system", "constraint_schedule", (1,)),
    ("constraint", "remove"): ("reviewed_system", "constraint_schedule", (1,)),
    ("scheduling", "schedule"): ("reviewed_system", "constraint_schedule", (1,)),
    ("scheduling", "cancel"): ("reviewed_system", "constraint_schedule", (1,)),
    ("scheduling", "reschedule"): ("reviewed_system", "constraint_schedule", (1,)),
    ("scheduling", "condition_watch"): ("reviewed_system", "constraint_schedule", (1,)),
    ("opportunity_task", "opportunity_open"): ("reviewed_system", "duration_minutes", (1, 2, 3, 4)),
}
CAPABILITIES = MappingProxyType({
    (family, operation): CapabilityDefinition(
        family, operation, (family, operation) in _ENABLED,
        *_ENABLED.get((family, operation), (None, None, ())))
    for family, operations in _FAMILIES for operation in operations
})


def require_enabled(family, operation, version):
    definition = CAPABILITIES.get((family, operation))
    if (definition is None or not definition.enabled or type(version) is not int
            or version not in definition.versions):
        raise ValueError("unsupported capability or version")
    return definition


@dataclass(frozen=True)
class ResourceParameter:
    delta: int
    unit: str | None
    minimum: int
    maximum: int
    before: int
    after: int


@dataclass(frozen=True)
class OpeningParameter:
    duration_minutes: int


@dataclass(frozen=True)
class BoundOperation:
    """Invocation-local contract; not an authority token or persisted schema."""
    definition: CapabilityDefinition
    source_ref: EntityRef
    source_version: int
    source_digest: str
    snapshot_digest: str
    actor_ref: EntityRef
    location_ref: EntityRef
    beneficiary_ref: EntityRef | None
    parameter: ResourceParameter | OpeningParameter
    receipt_id: str
    attribute_write: tuple[str, str] | None = None
    paired_opening_id: str | None = None

    @property
    def read_set(self) -> tuple[str, ...]:
        # Conservative dependency: existing eligibility reads the whole reviewed
        # world and pre-stage snapshot, not only the resource being changed.
        return ("WorldBible", "WorldState")

    @property
    def write_set(self) -> tuple[tuple[str, ...], ...]:
        record = ("entity_states", self.source_ref.storage_key)
        if self.attribute_write is None:
            return (record,)
        return (record, ("entity_attributes", *self.attribute_write))



def _bind_open(world, state, key, *, paired=False):
    entity, spec, rule = op.config_for(world, key)
    version = entity.components[op.CONFIG].schema_version
    definition = require_enabled("opportunity_task", "opportunity_open", version)
    if (type(spec.duration_minutes) is not int or not 1 <= spec.duration_minutes <= 1440
            or (key in grant.paired_keys(world)) != paired
            or not op.open_legal(world, state, key)):
        raise ValueError("invalid opportunity parameter or scope")
    # Private provenance only: preserve historical proposal and event hashes.
    source = json.dumps([entity.model_dump(mode="json"), rule.model_dump(mode="json")],
                        sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return BoundOperation(
        definition, entity.ref, version, sha256(source.encode("utf-8")).hexdigest(),
        op.snapshot_digest(state), op.SYSTEM, EntityRef(kind="location", id=spec.location_id),
        None, OpeningParameter(spec.duration_minutes), op.event_id(key, state.turn_index),
        paired_opening_id=key if paired else None)


def _bind_resource(world, state, key, opening_id=None):
    entity, spec, player, _, attr, _, digest = grant.config_for(world, key, opening_id)
    if isinstance(spec, grant.PairedResourceGrantConfig):
        entity, spec, player, _, attr, _, digest = grant.config_for(world, key)
    operation = "debit" if isinstance(spec, grant.ResourceDebitConfig) else "grant"
    version = entity.components[grant.CONFIG].schema_version
    if ((opening_id is not None) != grant.pair_only(world, key)
            or (opening_id is not None and opening_id not in grant.authorized_keys(spec))):
        raise ValueError("invalid resource stage scope")
    definition = require_enabled("resource", operation, version)
    if (type(spec.amount) is not int or not 1 <= spec.amount <= 20
            or not grant.grant_legal(world, state, key,
                                     opening_id if version in (3, 5) else None)):
        raise ValueError("invalid resource parameter or scope")
    beneficiary = EntityRef(kind="character", id=player.id)
    owner = beneficiary.storage_key
    before = state.entity_attributes[owner][spec.attribute_id]
    delta = grant.resource_delta(spec)
    after = grant.checked_integer_add(attr, before, delta)
    return BoundOperation(
        definition, entity.ref, version, digest, op.snapshot_digest(state), op.SYSTEM,
        EntityRef(kind="location", id=spec.location_id), beneficiary,
        ResourceParameter(delta, attr.unit, attr.minimum, attr.maximum, before, after),
        grant.event_id(key, state.turn_index), (owner, spec.attribute_id), opening_id)


def bind_standalone(world, state, request, proposal):
    """Bind only an exact authorized system request; never accept a model token."""
    payload = proposal.payload
    if isinstance(payload, OpportunityOpenPayload):
        if not op.validate_open_binding(world, state, request, proposal):
            raise ValueError("unbound opportunity capability")
        return _bind_open(world, state, payload.opportunity_id)
    if isinstance(payload, ResourceGrantPayload):
        if not grant.validate_binding(world, state, request, proposal):
            raise ValueError("unbound resource capability")
        return _bind_resource(world, state, payload.grant_id)
    raise ValueError("unsupported standalone capability payload")


def _dispatch_bound(world, state, bound):
    """Internal only: dispatch a freshly derived contract and verify all writes."""
    definition = require_enabled(bound.definition.family, bound.definition.operation,
                                 bound.source_version)
    if (definition != bound.definition or bound.actor_ref != op.SYSTEM
            or bound.snapshot_digest != op.snapshot_digest(state)
            or bound.location_ref.id != state.current_location_id):
        raise ValueError("stale capability contract")
    # Never use a caller-supplied contract as authority, even inside this module.
    # Re-derive the exact reviewed parameters, provenance and role binding.
    if definition.operation == "opportunity_open":
        fresh = _bind_open(world, state, bound.source_ref.id,
                           paired=bound.paired_opening_id is not None)
    elif definition.family == "resource":
        fresh = _bind_resource(world, state, bound.source_ref.id, bound.paired_opening_id)
    else:
        raise ValueError("unsupported capability")
    if fresh != bound:
        raise ValueError("changed capability contract")
    parameter = bound.parameter
    expected_attributes = {key: dict(values) for key, values in state.entity_attributes.items()}
    if definition.operation == "opportunity_open" and isinstance(parameter, OpeningParameter):
        candidate = op.open_candidate(world, state, bound.source_ref.id)
        if len(candidate.entity_states) != len(state.entity_states) + 1:
            raise ValueError("missing opening receipt")
        record = candidate.entity_states[-1].components[op.STATE].data
        if (record["opened_turn"] != state.turn_index
                or record["opened_minute"] != op.clock(state)
                or record["deadline_minute"] != op.clock(state) + parameter.duration_minutes
                or bound.receipt_id != op.event_id(bound.source_ref.id, state.turn_index)):
            raise ValueError("unexpected opening receipt")
    elif definition.family == "resource" and isinstance(parameter, ResourceParameter):
        owner, attribute = bound.attribute_write
        if (expected_attributes[owner][attribute] != parameter.before
                or type(parameter.after) is not int
                or parameter.after != parameter.before + parameter.delta
                or not parameter.minimum <= parameter.after <= parameter.maximum
                or bound.receipt_id != grant.event_id(bound.source_ref.id, state.turn_index)):
            raise ValueError("unexpected resource parameter")
        expected_attributes[owner][attribute] = parameter.after
        # V2 binds the selected opportunity for provenance, but its historical
        # constructor uses the standalone argument shape. V3/V5 use selection.
        selection = bound.paired_opening_id if bound.source_version in (3, 5) else None
        args = (selection,) if selection is not None else ()
        candidate = grant.grant_candidate(world, state, bound.source_ref.id, *args)
        if len(candidate.entity_states) != len(state.entity_states) + 1:
            raise ValueError("missing resource receipt")
        record = candidate.entity_states[-1].components[grant.STATE].data
        if (record["applied_turn"] != state.turn_index
                or record["applied_minute"] != op.clock(state)
                or record["world_time"] != state.world_time
                or record["before"] != parameter.before or record["after"] != parameter.after
                or record["config_digest"] != bound.source_digest):
            raise ValueError("unexpected resource receipt")
    else:
        raise ValueError("unsupported typed capability")
    if (len(candidate.entity_states) != len(state.entity_states) + 1
            or candidate.entity_states[:-1] != state.entity_states
            or candidate.entity_states[-1].ref != bound.source_ref
            or candidate.entity_states[-1].location_ref != bound.location_ref
            or candidate.entity_attributes != expected_attributes
            or candidate.model_copy(update={"entity_states": state.entity_states,
                                            "entity_attributes": state.entity_attributes}) != state):
        raise ValueError("unexpected capability write set")
    return candidate


def stage_admission_cost(contracts: tuple[BoundOperation, ...]) -> int:
    """One existing F7 admission per complete legal stage, never per leg.

    The director owns selection/budget/cooldown; this is not a new ledger.
    Reject split pairs, unrelated legs, duplicate receipts or overlapping writes.
    """
    if len(contracts) == 1:
        if contracts[0].paired_opening_id is not None:
            raise ValueError("paired capability cannot execute alone")
    elif len(contracts) == 2:
        opening, resource = contracts
        if (opening.definition.operation != "opportunity_open"
                or resource.definition.family != "resource"
                or opening.paired_opening_id != opening.source_ref.id
                or resource.paired_opening_id != opening.source_ref.id
                or resource.location_ref != opening.location_ref
                or resource.snapshot_digest != opening.snapshot_digest):
            raise ValueError("invalid atomic capability stage")
    else:
        raise ValueError("unsupported capability stage size")
    writes = [key for contract in contracts for key in contract.write_set]
    receipts = {contract.receipt_id for contract in contracts}
    if len(writes) != len(set(writes)) or len(receipts) != len(contracts):
        raise ValueError("conflicting capability writes or receipts")
    return 1


def _dispatch_stage(world, state, contracts):
    # This checks stage shape and admission cost, not a new spend operation.
    # Existing director chooses at most one proposal and F3 owns settlement.
    if stage_admission_cost(contracts) != 1:
        raise ValueError("unsupported intervention cost")
    if len(contracts) == 2:
        from app.services.external_pair import proposals_for
        opening, resource = contracts
        if not any(p.payload.opportunity_id == opening.source_ref.id
                   and p.payload.grant_id == resource.source_ref.id
                   for p in proposals_for(world, state)):
            raise ValueError("pair not jointly authorized")
    if len(state.events) + len(contracts) > 200 or len(state.entity_states) + len(contracts) > 2000:
        raise ValueError("capability stage exceeds retained capacity")
    return tuple(_dispatch_bound(world, state, contract) for contract in contracts)


def dispatch_standalone(world, state, request, proposal):
    """F2/F3 each derive a fresh contract; detached candidate only."""
    return _dispatch_stage(world, state, (bind_standalone(world, state, request, proposal),))[0]


def dispatch_legacy_pair(world, state, proposal):
    """Register existing V2/V3 pair legs without altering historical identities."""
    from app.services.external_pair import request_for
    request_for(world, state, proposal)
    payload = proposal.payload
    entity, spec, _, _, _, _, _ = grant.config_for(
        world, payload.grant_id, payload.opportunity_id)
    if not isinstance(spec, (grant.PairedResourceGrantConfig,
                             grant.ComposableResourceGrantConfig)):
        raise ValueError("unsupported legacy pair")
    opening = _bind_open(world, state, payload.opportunity_id, paired=True)
    resource = _bind_resource(world, state, payload.grant_id, payload.opportunity_id)
    return _dispatch_stage(world, state, (opening, resource))
