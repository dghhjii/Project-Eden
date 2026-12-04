"""NPL2 N01: private dispatch for the existing reviewed V5 capability types.

No new DSL version, authorization, persisted registry or executor. All bindings
are reconstructed from the accepted definitions and original stage snapshot.
Only the existing atomic external-pair consumer calls this first registry slice.
"""
from dataclasses import dataclass
from types import MappingProxyType

from app.domain.actions import ExternalPairPayload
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


def _opening(world, state, contract, opening_id):
    return op.open_candidate(world, state, contract.reference.capability_id)


def _debit(world, state, contract, opening_id):
    return grant.grant_candidate(world, state, contract.reference.capability_id, opening_id)


# Exact discriminated reference types, not model strings, dynamic imports or
# a generic opcode interpreter. New types require separate reviewed handlers.
_DISPATCH = MappingProxyType({OpeningReference: _opening, DebitReference: _debit})


def dispatch_reviewed_pair(world, state, proposal):
    """Call both existing pure constructors against one pre-stage snapshot."""
    contracts = bind_v5_capabilities(world, state, proposal)
    results = []
    for contract in contracts:
        candidate = _DISPATCH[type(contract.reference)](
            world, state, contract, proposal.payload.opportunity_id)
        if (len(candidate.entity_states) != len(state.entity_states) + 1
                or candidate.entity_states[-1].ref != contract.definition_ref):
            raise ValueError("capability wrote unexpected record")
        if contract.attribute_write is not None:
            owner, attribute = contract.attribute_write
            before = state.entity_attributes[owner][attribute]
            after = candidate.entity_attributes[owner][attribute]
            low, high = contract.bounds
            if type(after) is not int or after != before + contract.delta or not low <= after <= high:
                raise ValueError("capability wrote unexpected resource delta")
        results.append(candidate)
    # The existing consumer independently checks the complete write union and
    # F3 reconstructs the canonical accepted occurrences; no commit here.
    return tuple(results)
