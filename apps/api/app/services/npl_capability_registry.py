"""NPL2 N01: private capability catalog and reviewed runtime dispatch.

No new DSL or persisted authority. Bind from accepted definitions on every
invocation; detached constructors remain subject to the existing F2/F3 fence.
"""
from dataclasses import dataclass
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


# Catalog metadata is not authority. Only the three operations with existing
# lawful constructors are enabled; future modules must supply actual consumers.
@dataclass(frozen=True)
class CapabilityDefinition:
    family: str
    operation: str
    enabled: bool
    authority: str | None = None
    parameter: str | None = None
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


def dispatch_standalone(world, state, request, proposal):
    """Rebind system authority on every F2/F3 invocation; never commit here."""
    payload = proposal.payload
    if isinstance(payload, OpportunityOpenPayload):
        if not op.validate_open_binding(world, state, request, proposal):
            raise ValueError("unbound opportunity capability")
        entity, spec, _ = op.config_for(world, payload.opportunity_id)
        require_enabled("opportunity_task", "opportunity_open",
                        entity.components[op.CONFIG].schema_version)
        if type(spec.duration_minutes) is not int or not 1 <= spec.duration_minutes <= 1440:
            raise ValueError("invalid duration")
        candidate = op.open_candidate(world, state, payload.opportunity_id)
        expected_attributes = state.entity_attributes
    elif isinstance(payload, ResourceGrantPayload):
        if not grant.validate_binding(world, state, request, proposal):
            raise ValueError("unbound resource capability")
        entity, spec, player, _, attr, _, _ = grant.config_for(world, payload.grant_id)
        operation = "debit" if isinstance(spec, grant.ResourceDebitConfig) else "grant"
        require_enabled("resource", operation, entity.components[grant.CONFIG].schema_version)
        if type(spec.amount) is not int or not 1 <= spec.amount <= 20:
            raise ValueError("invalid resource amount")
        owner = EntityRef(kind="character", id=player.id).storage_key
        expected_attributes = {key: dict(values) for key, values in state.entity_attributes.items()}
        expected_attributes[owner][spec.attribute_id] = grant.checked_integer_add(
            attr, expected_attributes[owner][spec.attribute_id], grant.resource_delta(spec))
        candidate = grant.grant_candidate(world, state, payload.grant_id)
    else:
        raise ValueError("unsupported standalone capability payload")
    if (len(candidate.entity_states) != len(state.entity_states) + 1
            or candidate.entity_states[:-1] != state.entity_states
            or candidate.entity_states[-1].ref != entity.ref
            or candidate.entity_attributes != expected_attributes
            or candidate.model_copy(update={"entity_states": state.entity_states,
                                            "entity_attributes": state.entity_attributes}) != state):
        raise ValueError("unexpected capability write set")
    return candidate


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
    slot, _, _ = op.config_for(world, payload.opportunity_id)
    require_enabled("resource", "grant", entity.components[grant.CONFIG].schema_version)
    require_enabled("opportunity_task", "opportunity_open",
                    slot.components[op.CONFIG].schema_version)
    args = (payload.opportunity_id,) if grant.is_composable(spec) else ()
    # The caller checks both complete detached write sets and F3 recomputes
    # the same pair with canonical events; there is no partial commit here.
    return (op.open_candidate(world, state, payload.opportunity_id),
            grant.grant_candidate(world, state, payload.grant_id, *args))
