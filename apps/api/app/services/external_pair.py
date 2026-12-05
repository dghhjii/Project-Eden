"""E07 bounded pair: one ordinary opening + one grant, one F2/F3 admission.

Both primitive predicates and constructors run against the same untouched
snapshot. No sequential activation, exemption from a cooldown, new ledger,
generic effect interpreter or separate executor.
"""
import json
import re
from hashlib import sha256

from app.domain.actions import ActionProposal, ActionRequest, ExternalPairPayload
from app.domain.entities import EntityRef
from app.services import opportunity_rules as op, external_resource_grant as grant


def read_pair_records(world, state, grant_key, opportunity_id=None):
    """Validate exactly one selected leg, never infer a second activation.

    V3 selection is reconstructed from the sole actual paired slot record and
    verified by the existing grant config digest bound to that exact slot.
    Unselected legs must have neither records nor reserved occurrences.
    """
    _, spec, _, _, _, _, _ = grant.config_for(world, grant_key)
    if not isinstance(spec, grant.PairedResourceGrantConfig) and not grant.is_composable(spec):
        raise ValueError("not a pair-only grant")
    keys = grant.authorized_keys(spec)
    if isinstance(spec, grant.PairedResourceGrantConfig):
        key = spec.paired_opportunity_id
    else:
        selected = [e.ref.id for e in state.entity_states
                    if e.ref.kind == "opportunity" and e.ref.id in keys]
        if len(selected) > 1:
            raise ValueError("multiple selected pair legs")
        key = selected[0] if selected else None
    for other in keys:
        if other == key:
            continue
        pattern = r"turn-[0-9]+-(?:opportunity-|rule-opportunity_)" + re.escape(other)
        if any(re.fullmatch(pattern, value) for e in state.events
               for value in (e.id, e.source_action_id or "")):
            raise ValueError("unselected pair occurrence")
    supply = grant._read_record(world, state, grant_key, key)
    if key is None:
        if supply is not None:
            raise ValueError("missing selected pair leg")
        return None, None
    _, opening, _ = op.config_for(world, key)
    # Opening precedes grant in the same accepted pair. At the exact ledger
    # boundary, the first row may be its verified grant sibling while every
    # later row is strictly newer. That proves only retention of the opening
    # record, never a retained opening occurrence or the reverse ordering.
    opening_pruned = bool(supply is not None
        and len(state.events) == 200
        and state.events[0].id == grant.event_id(grant_key, supply.applied_turn)
        and len({e.id for e in state.events}) == len(state.events)
        and all(supply.applied_turn < e.turn_index <= state.turn_index
                and (e.day_index - 1) * 1440 + e.minute_of_day <= op.clock(state)
                for e in state.events[1:]))
    slot = op._read_record(world, state, key, opening, paired_opening_pruned=opening_pruned)
    if (slot is None) != (supply is None):
        raise ValueError("partial pair record")
    if slot is None:
        pattern = r"turn-[0-9]+-(?:opportunity-|rule-opportunity_)" + re.escape(key)
        if any(re.fullmatch(pattern, value) for e in state.events
               for value in (e.id, e.source_action_id or "")):
            raise ValueError("unbound pair occurrence")
        return None, None
    if (slot.opened_turn != supply.applied_turn or slot.opened_minute != supply.applied_minute
            or opening.mode != "optional"):
        raise ValueError("mismatched paired activation")
    at_open = state.model_copy(update={
        "turn_index": supply.applied_turn, "day_index": supply.applied_minute // 1440 + 1,
        "minute_of_day": supply.applied_minute % 1440, "world_time": supply.world_time,
    })
    expected = op.canonical_opening_event(world, at_open, key)
    pattern = r"turn-[0-9]+-opportunity-" + re.escape(key)
    rows = [e for e in state.events if re.fullmatch(pattern, e.id)
            or re.fullmatch(pattern, e.source_action_id or "")]
    if rows and rows != [expected]:
        raise ValueError("contradictory pair opening")
    return (slot if opportunity_id is None or opportunity_id == key else None), supply


def _eligible(world, state, grant_key, key):
    entity, spec, player, package, _, consumer, digest = grant.config_for(world, grant_key, key)
    if key not in grant.authorized_keys(spec):
        raise ValueError("pair not configured")
    slot, opening, claim = op.config_for(world, key)
    # One director admission, one active slot, two actual retained rows/events.
    if (len(state.events) > 198 or len(state.entity_states) > 1998
            or not op.open_legal(world, state, key)
            or not grant.grant_legal(world, state, grant_key, key)):
        raise ValueError("pair not jointly eligible")
    mechanism = (op._mechanism_key(slot, opening, claim), spec.beneficiary_character_id,
                 spec.location_id, spec.attribute_id, spec.amount,
                 consumer.model_dump(mode="json", exclude={"label"}))
    if isinstance(spec, grant.ComposableResourceDebitConfig):
        program, = [p for p in spec.programs if p.opening_id == key]
        gate = claim.objective_allocation_gate
        mechanism += ("debit", program.when.value,
                      claim.model_dump(mode="json", exclude={"label"}),
                      package.attributes[gate.capability_attribute].model_dump(mode="json") if gate is not None else None)
    fingerprint = sha256(json.dumps(mechanism, sort_keys=True, separators=(",", ":"),
                                   ensure_ascii=False).encode("utf-8")).hexdigest()
    return entity, spec, player, slot, digest, fingerprint


def proposals_for(world, state):
    """Bounded deterministic enumeration, deduplicated by actual mechanism."""
    entries = grant.definitions(world)
    if len(entries) != 1 or not grant.pair_only(world, entries[0].ref.id):
        return ()
    grant_key = entries[0].ref.id
    try:
        _, configured, _, _, _, _, _ = grant.config_for(world, grant_key)
    except (ValueError, TypeError, KeyError):
        return ()
    proposals = []
    seen = set()
    for key in grant.authorized_keys(configured):
        try:
            entity, spec, player, slot, digest, fingerprint = _eligible(world, state, grant_key, key)
            if fingerprint in seen:
                continue
            occurrence = grant.event_id(entity.ref.id, state.turn_index)
            identity = (occurrence if isinstance(spec, grant.PairedResourceGrantConfig)
                        else "pair-" + sha256(f"{occurrence}:{key}".encode("utf-8")).hexdigest())
            proposals.append(ActionProposal(
                action_id=occurrence, proposal_id=identity, action_kind="system.external_pair",
                target_refs=[slot.ref, entity.ref, EntityRef(kind="character", id=player.id)],
                location_ref=EntityRef(kind="location", id=spec.location_id),
                payload=ExternalPairPayload(opportunity_id=slot.ref.id, grant_id=entity.ref.id,
                                            base_digest=op.snapshot_digest(state), config_digest=digest,
                                            mechanism_digest=fingerprint),
            ))
            seen.add(fingerprint)
        except (ValueError, TypeError, KeyError):
            continue
    return tuple(proposals)


def proposal_for(world, state):
    """Legacy single-choice helper; actual director consumes proposals_for."""
    candidates = proposals_for(world, state)
    return candidates[0] if candidates else None


def request_for(world, state, proposal):
    if not isinstance(proposal.payload, ExternalPairPayload) or proposal not in proposals_for(world, state):
        raise ValueError("invalid external pair proposal")
    return ActionRequest(
        action_id=proposal.action_id, intent="apply configured atomic external pair",
        actor_ref=op.SYSTEM, requested_by="system", target_refs=proposal.target_refs,
        location_ref=proposal.location_ref, expected_turn_index=state.turn_index,
    )


def validate_binding(world, state, request, proposal):
    try:
        return request == request_for(world, state, proposal)
    except (ValueError, TypeError, KeyError):
        return False


def candidate(world, state, proposal):
    request_for(world, state, proposal)
    _, spec, player, _, attr, _, _ = grant.config_for(
        world, proposal.payload.grant_id, proposal.payload.opportunity_id)
    if isinstance(spec, grant.ComposableResourceDebitConfig):
        # NPL2 N01: dispatch the already-reviewed typed V5 references through
        # the private registry; the existing atomic F2/F3 fence remains below.
        from app.services.npl_capability_registry import dispatch_reviewed_pair
        opened, supplied = dispatch_reviewed_pair(world, state, proposal)
    else:
        opened = op.open_candidate(world, state, proposal.payload.opportunity_id)
        args = ((proposal.payload.opportunity_id,) if grant.is_composable(spec) else ())
        supplied = grant.grant_candidate(world, state, proposal.payload.grant_id, *args)
    owner = f"character:{player.id}"
    expected_attributes = {key: dict(values) for key, values in state.entity_attributes.items()}
    expected_attributes[owner][spec.attribute_id] = grant.checked_integer_add(
        attr, expected_attributes[owner][spec.attribute_id], grant.resource_delta(spec))
    # Both constructors revalidate against the original state. Check their
    # detached write sets before combining them.
    if (len(opened.entity_states) != len(state.entity_states) + 1
            or len(supplied.entity_states) != len(state.entity_states) + 1
            or opened.entity_states[:-1] != state.entity_states
            or supplied.entity_states[:-1] != state.entity_states
            or opened.model_copy(update={"entity_states": state.entity_states}) != state
            or supplied.model_copy(update={"entity_states": state.entity_states,
                                          "entity_attributes": state.entity_attributes}) != state
            or supplied.entity_attributes != expected_attributes
            or opened.entity_states[-1].ref != EntityRef(kind="opportunity", id=proposal.payload.opportunity_id)
            or supplied.entity_states[-1].ref != EntityRef(kind="external_effect", id=proposal.payload.grant_id)):
        raise ValueError("unexpected primitive write set")
    opened.entity_states.append(supplied.entity_states[-1])
    opened.entity_attributes = supplied.entity_attributes
    return opened


def settled_candidate(world, state, proposal):
    """Pure F3/reconciliation expectation, not another executor or writer."""
    expected = candidate(world, state, proposal)
    events = (op.canonical_opening_event(world, state, proposal.payload.opportunity_id),
              grant.canonical_event(world, state, proposal.payload.grant_id, proposal.payload.opportunity_id))
    expected.events.extend(events)
    slot, supply = read_pair_records(world, expected, proposal.payload.grant_id)
    if (slot is None or supply is None
            or not op.claim_available(world, expected, proposal.payload.opportunity_id)):
        raise ValueError("pair did not yield both accepted effects")
    return expected, events
