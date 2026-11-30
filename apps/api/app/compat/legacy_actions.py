from __future__ import annotations

import hashlib

from app.domain.actions import (
    ActionDecisionMetadata,
    ActionParameter,
    ActionProposal,
    ActionRequest,
    ActionResourceDelta,
    GroupOperationActionPayload,
    InteractionActionPayload,
    PlanStepActionPayload,
    RuleActionPayload,
)
from app.domain.entities import EntityCatalog, EntityRef
from app.schemas import (
    FactionActionProposal,
    NPCActionProposal,
    NPCInteractionProposal,
    RuleActionProposal,
)


def _stable_proposal_id(kind: str, request_id: str, legacy_id: str) -> str:
    digest = hashlib.sha256(
        f"{kind}\0{request_id}\0{legacy_id}".encode("utf-8")
    ).hexdigest()[:32]
    return f"legacy.{kind}.{digest}"


def _metadata(kind: str, legacy_id: str) -> ActionDecisionMetadata:
    return ActionDecisionMetadata(
        source="legacy_adapter",
        route_reason=f"legacy {kind} proposal id={legacy_id}",
    )


def _parameter(key: str, value: bool | int | float | str | EntityRef) -> ActionParameter:
    return ActionParameter(key=key, value=value)


def _require_catalog_refs(
    request: ActionRequest,
    catalog: EntityCatalog,
) -> None:
    refs = [
        request.actor_ref,
        *request.target_refs,
        *request.participant_refs,
    ]
    if request.location_ref is not None:
        refs.append(request.location_ref)

    missing = [ref.storage_key for ref in refs if catalog.get(ref) is None]
    if missing:
        raise ValueError(
            f"action request contains references outside the world catalog: {sorted(missing)}"
        )


def _require_actor(
    request: ActionRequest,
    catalog: EntityCatalog,
    *,
    requested_by: str,
    expected_actor: EntityRef | None = None,
    expected_actor_kind: str | None = None,
) -> None:
    if request.requested_by != requested_by:
        raise ValueError(f"legacy proposal requires requested_by='{requested_by}'")
    if expected_actor is not None and request.actor_ref != expected_actor:
        raise ValueError("trusted request actor does not match the legacy proposal actor")
    if expected_actor_kind is not None and request.actor_ref.kind != expected_actor_kind:
        raise ValueError(
            f"trusted request actor must have entity kind '{expected_actor_kind}'"
        )
    _require_catalog_refs(request, catalog)


def _require_evidence(request: ActionRequest, event_ids: list[str]) -> None:
    normalized = [event_id.strip() for event_id in event_ids]
    if any(not event_id for event_id in normalized):
        raise ValueError("legacy proposal evidence IDs cannot be blank")
    if len(normalized) != len(set(normalized)):
        raise ValueError("legacy proposal evidence IDs must be unique")
    missing = set(normalized) - set(request.evidence_event_ids)
    if missing:
        raise ValueError(
            f"trusted request does not authorize legacy evidence IDs: {sorted(missing)}"
        )


def _require_roles(
    request: ActionRequest,
    *,
    target_refs: list[EntityRef],
    participant_refs: list[EntityRef],
    location_ref: EntityRef | None,
) -> None:
    if request.target_refs != target_refs:
        raise ValueError("trusted request targets do not match the legacy proposal")
    if request.participant_refs != participant_refs:
        raise ValueError("trusted request participants do not match the legacy proposal")
    if request.location_ref != location_ref:
        raise ValueError("trusted request location does not match the legacy proposal")


def _resolve_legacy_target(
    raw_target_id: str | None,
    catalog: EntityCatalog,
) -> EntityRef | None:
    target_id = (raw_target_id or "").strip()
    if not target_id:
        return None

    if ":" in target_id:
        kind, entity_id = target_id.split(":", 1)
        ref = EntityRef(kind=kind, id=entity_id)
        if catalog.get(ref) is None:
            raise ValueError(
                f"legacy rule action references an unknown target: {ref.storage_key}"
            )
        return ref

    matches = [
        definition.ref
        for definition in catalog.definitions
        if definition.ref.id == target_id
    ]
    if not matches:
        raise ValueError(f"legacy rule action references an unknown target: {target_id}")
    if len(matches) > 1:
        raise ValueError(
            f"legacy rule action target '{target_id}' is ambiguous; use a type-qualified ID"
        )
    return matches[0]


def _location_ref(
    location_id: str | None,
    *,
    whitespace_is_none: bool = False,
) -> EntityRef | None:
    if location_id is None or location_id == "":
        return None
    value = location_id.strip()
    if not value:
        if whitespace_is_none:
            return None
        raise ValueError("legacy location IDs cannot contain only whitespace")
    return EntityRef(kind="location", id=value)


def _unique_legacy_ids(values: list[str]) -> list[str]:
    result: list[str] = []
    for raw_value in values:
        value = raw_value.strip()
        if value and value not in result:
            result.append(value)
    return result


def _resource_deltas(values: dict[str, int]) -> list[ActionResourceDelta]:
    normalized: dict[str, int] = {}
    for raw_key, amount in values.items():
        resource_key = raw_key.strip()
        if not resource_key:
            raise ValueError("legacy resource keys cannot be blank")
        if resource_key in normalized:
            raise ValueError("legacy resource keys collide after whitespace normalization")
        if type(amount) is not int:
            raise ValueError("legacy resource deltas must be integer values")
        normalized[resource_key] = amount
    return [
        ActionResourceDelta(resource_key=resource_key, amount=amount)
        for resource_key, amount in sorted(normalized.items())
    ]


def adapt_rule_action_proposal(
    proposal: RuleActionProposal,
    request: ActionRequest,
    catalog: EntityCatalog,
) -> ActionProposal:
    """Convert a player RuleActionProposal without accepting or executing it.

    The legacy action_id is a RulePackage rule ID. The trusted request action_id
    remains the correlation ID of this particular action attempt.
    """
    _require_actor(
        request, catalog, requested_by="player", expected_actor_kind="character"
    )
    if request.rule_version != 1:
        raise ValueError("player RulePackage actions require explicit rule version 1")

    target_ref = _resolve_legacy_target(proposal.target_entity_id, catalog)
    expected_targets = [target_ref] if target_ref is not None else []
    expected_location = request.location_ref
    declared_location = _location_ref(proposal.location_id)
    if declared_location is not None and declared_location != request.location_ref:
        raise ValueError("trusted request location does not match the legacy proposal")
    _require_roles(
        request,
        target_refs=expected_targets,
        participant_refs=[],
        location_ref=expected_location,
    )

    legacy_id = proposal.action_id
    result = ActionProposal(
        proposal_id=_stable_proposal_id("player_rule", request.action_id, legacy_id),
        action_id=request.action_id,
        action_kind="player.rule",
        target_refs=expected_targets,
        location_ref=expected_location,
        payload=RuleActionPayload(
            rule_id=proposal.action_id,
            parameters=[_parameter("importance", proposal.importance)],
        ),
        rationale=proposal.summary,
        decision_metadata=_metadata("player_rule", legacy_id),
    )
    # Conversion validates correlation / requested bindings but does not
    # authorize a self-target. F2.3 must resolve the real RulePackage.
    return result.validate_candidate_for_request(request)


def adapt_npc_action_proposal(
    proposal: NPCActionProposal,
    request: ActionRequest,
    catalog: EntityCatalog,
) -> ActionProposal:
    """Convert a character plan-step proposal using trusted actor / evidence context.

    Target and location references come from the trusted request, which the
    application layer must build from the current plan step and authoritative state.
    """
    character_id = proposal.character_id.strip()
    actor_ref = EntityRef(kind="character", id=character_id)
    if request.requested_by not in {"npc", "player"}:
        raise ValueError("NPC plan-step proposals require requested_by='npc' or 'player'")
    # The shared precondition validator later proves that a player requester is
    # the unique protagonist; this adapter only binds the trusted actor identity.
    _require_actor(
        request, catalog, requested_by=request.requested_by, expected_actor=actor_ref
    )
    _require_evidence(request, [proposal.source_event_id])
    if request.participant_refs:
        raise ValueError("NPC plan-step proposals cannot add extra participants")

    parameters = [
        _parameter("legacy_proposal_id", proposal.id),
        _parameter("source_event_id", proposal.source_event_id.strip()),
        _parameter("status", proposal.status),
        _parameter("progress", proposal.progress),
        _parameter("travel_minutes", proposal.travel_minutes),
    ]
    result = ActionProposal(
        proposal_id=_stable_proposal_id("npc_plan_step", request.action_id, proposal.id),
        action_id=request.action_id,
        action_kind="npc.plan_step",
        target_refs=list(request.target_refs),
        location_ref=request.location_ref,
        payload=PlanStepActionPayload(
            plan_id=proposal.plan_id.strip(),
            step_id=proposal.step_id,
            operation_kind=proposal.action_type,
            parameters=parameters,
        ),
        rationale=proposal.summary,
        decision_metadata=_metadata("npc_plan_step", proposal.id),
    )
    return result.validate_for_request(request)


def adapt_npc_interaction_proposal(
    proposal: NPCInteractionProposal,
    request: ActionRequest,
    catalog: EntityCatalog,
) -> ActionProposal:
    """Convert an NPC social-interaction proposal without asserting it occurred."""
    actor_ref = EntityRef(kind="character", id=proposal.actor_character_id.strip())
    target_ref = EntityRef(kind="character", id=proposal.target_character_id.strip())
    location_ref = _location_ref(proposal.location_id)
    if location_ref is None:
        raise ValueError("NPC interaction proposals require a location")

    _require_actor(request, catalog, requested_by="npc", expected_actor=actor_ref)
    _require_roles(
        request,
        target_refs=[target_ref],
        participant_refs=[],
        location_ref=location_ref,
    )
    _require_evidence(request, proposal.caused_by_event_ids)

    result = ActionProposal(
        proposal_id=_stable_proposal_id("npc_interaction", request.action_id, proposal.id),
        action_id=request.action_id,
        action_kind="npc.interaction",
        target_refs=[target_ref],
        location_ref=location_ref,
        payload=InteractionActionPayload(
            interaction_kind=proposal.interaction_type,
            summary=proposal.summary,
            caused_by_event_ids=[event_id.strip() for event_id in proposal.caused_by_event_ids],
            parameters=[
                _parameter("legacy_proposal_id", proposal.id),
                _parameter("importance", proposal.importance),
            ],
        ),
        rationale=proposal.summary,
        decision_metadata=_metadata("npc_interaction", proposal.id),
    )
    return result.validate_for_request(request)


def adapt_faction_action_proposal(
    proposal: FactionActionProposal,
    request: ActionRequest,
    catalog: EntityCatalog,
) -> ActionProposal:
    """Convert a faction proposal while keeping members distinct from the group actor."""
    faction_id = proposal.faction_id.strip()
    actor_ref = EntityRef(kind="faction", id=faction_id)
    _require_actor(request, catalog, requested_by="group", expected_actor=actor_ref)
    _require_evidence(request, [proposal.source_event_id])

    actor_character_ids = _unique_legacy_ids(proposal.actor_character_ids)
    if not actor_character_ids:
        raise ValueError("faction proposals require at least one non-blank actor member")
    target_character_ids = _unique_legacy_ids(proposal.target_character_ids)
    target_faction_id = (proposal.target_faction_id or "").strip()
    location_ref = _location_ref(proposal.location_id, whitespace_is_none=True)

    participant_refs = [
        EntityRef(kind="character", id=character_id)
        for character_id in actor_character_ids
    ]
    target_refs: list[EntityRef] = []
    if target_faction_id:
        target_refs.append(EntityRef(kind="faction", id=target_faction_id))
    target_refs.extend(
        EntityRef(kind="character", id=character_id)
        for character_id in target_character_ids
    )
    _require_roles(
        request,
        target_refs=target_refs,
        participant_refs=participant_refs,
        location_ref=location_ref,
    )

    parameters = [
        _parameter("legacy_proposal_id", proposal.id),
        _parameter("source_event_id", proposal.source_event_id.strip()),
        _parameter("influence_delta", proposal.influence_delta),
        _parameter("cohesion_delta", proposal.cohesion_delta),
        _parameter("relation_delta", proposal.relation_delta),
    ]
    result = ActionProposal(
        proposal_id=_stable_proposal_id("group_operation", request.action_id, proposal.id),
        action_id=request.action_id,
        action_kind="group.operation",
        target_refs=target_refs,
        participant_refs=participant_refs,
        location_ref=location_ref,
        payload=GroupOperationActionPayload(
            operation_kind=proposal.action_type,
            summary=proposal.summary,
            parameters=parameters,
            resource_deltas=_resource_deltas(proposal.resource_deltas),
            target_resource_deltas=_resource_deltas(proposal.target_resource_deltas),
        ),
        rationale=proposal.summary,
        decision_metadata=_metadata("group_operation", proposal.id),
    )
    return result.validate_for_request(request)
