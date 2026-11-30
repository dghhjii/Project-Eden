from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from pydantic import ConfigDict, Field, StrictStr, computed_field

from app.compat.legacy_entities import build_legacy_entity_catalog
from app.domain.actions import ActionProposal, ActionRequest
from app.domain.entities import DomainModel, EntityCatalog, EntityDefinition, EntityRef, EntityState
from app.services.state_engine import CURRENT_WORLD_STATE_SCHEMA_VERSION
from app.schemas import (
    CharacterProfile,
    NPCPresenceRecord,
    WorldDefinition,
    WorldEventRecord,
    WorldFaction,
    WorldLocation,
    WorldState,
)
from app.services.state_engine import resolve_npc_presence


class ActionPreconditionIssue(DomainModel):
    """Stable, serializable description of one failed action precondition."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    code: StrictStr = Field(min_length=1, max_length=80)
    field: StrictStr = Field(min_length=1, max_length=128)
    subject_ref: EntityRef | None = None
    message: StrictStr = Field(min_length=1, max_length=240)


class ActionPreconditionResult(DomainModel):
    """Precondition outcome; validity is derived exclusively from its issues."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    action_id: StrictStr = Field(min_length=1, max_length=96)
    proposal_id: StrictStr = Field(min_length=1, max_length=96)
    issues: list[ActionPreconditionIssue] = Field(default_factory=list, max_length=128)

    @computed_field
    @property
    def is_valid(self) -> bool:
        return not self.issues

    @computed_field
    @property
    def ready(self) -> bool:
        return self.is_valid


@dataclass(frozen=True, slots=True)
class ActionValidationContext:
    """Detached read-only snapshot and indexes used by action precondition checks.

    The contained Pydantic snapshots are deep copies of caller-owned inputs.
    Lookup maps are read-only mapping proxies. Consumers must not mutate the
    snapshots; later validation steps only inspect them.
    """

    world: WorldDefinition
    state: WorldState
    entity_catalog: EntityCatalog
    entities_by_key: Mapping[str, EntityDefinition]
    entity_states_by_key: Mapping[str, EntityState]
    events_by_id: Mapping[str, WorldEventRecord]
    characters_by_id: Mapping[str, CharacterProfile]
    factions_by_id: Mapping[str, WorldFaction]
    locations_by_id: Mapping[str, WorldLocation]
    protagonist_character_ids: tuple[str, ...]
    npc_presence_by_id: Mapping[str, NPCPresenceRecord]


def _index_unique(items: list[object], key_getter, label: str) -> dict[str, object]:
    indexed: dict[str, object] = {}
    for item in items:
        key = key_getter(item)
        if not key:
            continue
        if key in indexed:
            raise ValueError(f"duplicate {label}: {key}")
        indexed[key] = item
    return indexed


def build_action_validation_context(
    world: WorldDefinition,
    state: WorldState,
) -> ActionValidationContext:
    """Build detached lookup context without mutating the supplied world or state."""
    world_snapshot = world.model_copy(deep=True)
    state_snapshot = state.model_copy(deep=True)

    entity_catalog = build_legacy_entity_catalog(world_snapshot)
    validated_entity_states = entity_catalog.validate_states(state_snapshot.entity_states)

    entities_by_key = {
        definition.ref.storage_key: definition
        for definition in entity_catalog.definitions
    }
    entity_states_by_key = {
        entity_state.ref.storage_key: entity_state
        for entity_state in validated_entity_states
    }
    events_by_id = _index_unique(
        state_snapshot.events,
        lambda event: event.id,
        "event IDs",
    )
    characters_by_id = _index_unique(
        world_snapshot.world_bible.characters,
        lambda character: character.id,
        "character IDs",
    )
    factions_by_id = _index_unique(
        world_snapshot.world_bible.factions,
        lambda faction: faction.id,
        "faction IDs",
    )
    locations_by_id = _index_unique(
        world_snapshot.world_bible.locations,
        lambda location: location.id,
        "location IDs",
    )
    presence_records = resolve_npc_presence(
        world_snapshot,
        state_snapshot.day_index,
        state_snapshot.minute_of_day,
        state_snapshot.npc_travel,
    )
    npc_presence_by_id = _index_unique(
        presence_records,
        lambda presence: presence.character_id,
        "NPC presence character IDs",
    )
    protagonist_name = world_snapshot.protagonist_name.strip()
    protagonist_character_ids = tuple(
        character.id
        for character in world_snapshot.world_bible.characters
        if character.id and character.name.strip() == protagonist_name
    )

    return ActionValidationContext(
        world=world_snapshot,
        state=state_snapshot,
        entity_catalog=entity_catalog,
        entities_by_key=MappingProxyType(entities_by_key),
        entity_states_by_key=MappingProxyType(entity_states_by_key),
        events_by_id=MappingProxyType(events_by_id),
        characters_by_id=MappingProxyType(characters_by_id),
        factions_by_id=MappingProxyType(factions_by_id),
        locations_by_id=MappingProxyType(locations_by_id),
        protagonist_character_ids=protagonist_character_ids,
        npc_presence_by_id=MappingProxyType(npc_presence_by_id),
    )



def _add_issue(
    issues: list[ActionPreconditionIssue],
    *,
    code: str,
    field: str,
    message: str,
    subject_ref: EntityRef | None = None,
) -> None:
    key = (
        code,
        field,
        subject_ref.storage_key if subject_ref is not None else None,
        message,
    )
    if any(
        (
            item.code,
            item.field,
            item.subject_ref.storage_key if item.subject_ref is not None else None,
            item.message,
        ) == key
        for item in issues
    ):
        return
    issues.append(
        ActionPreconditionIssue(
            code=code,
            field=field,
            subject_ref=subject_ref,
            message=message,
        )
    )


def _check_entity_reference(
    context: ActionValidationContext,
    issues: list[ActionPreconditionIssue],
    ref: EntityRef | None,
    *,
    code: str,
    field: str,
) -> None:
    if ref is not None and ref.storage_key not in context.entities_by_key:
        _add_issue(
            issues,
            code=code,
            field=field,
            subject_ref=ref,
            message="The referenced entity does not exist in the current world.",
        )


def _check_actor_source_and_role(
    context: ActionValidationContext,
    request: ActionRequest,
    issues: list[ActionPreconditionIssue],
) -> None:
    actor = request.actor_ref

    if request.requested_by == "system":
        if actor != EntityRef(kind="system", id="runtime"):
            _add_issue(
                issues,
                code="system_actor_invalid",
                field="request.actor_ref",
                subject_ref=actor,
                message="System actions must use the reserved runtime actor reference.",
            )
        return

    if request.requested_by == "player":
        if actor.kind != "character":
            _add_issue(
                issues,
                code="actor_kind_mismatch",
                field="request.actor_ref.kind",
                subject_ref=actor,
                message="Player actions must be issued by a character.",
            )
        matches = context.protagonist_character_ids
        if not matches:
            _add_issue(
                issues,
                code="player_actor_unresolved",
                field="world.protagonist_name",
                subject_ref=actor,
                message="The protagonist name does not resolve to a world character.",
            )
        elif len(matches) > 1:
            _add_issue(
                issues,
                code="player_actor_ambiguous",
                field="world.protagonist_name",
                subject_ref=actor,
                message="The protagonist name matches more than one world character.",
            )
        elif actor.kind != "character" or actor.id != matches[0]:
            _add_issue(
                issues,
                code="actor_not_player",
                field="request.actor_ref",
                subject_ref=actor,
                message="The player action actor is not the unique protagonist.",
            )
        return

    if request.requested_by == "npc":
        if actor.kind != "character":
            _add_issue(
                issues,
                code="actor_kind_mismatch",
                field="request.actor_ref.kind",
                subject_ref=actor,
                message="NPC actions must be issued by a character.",
            )
        elif actor.id in context.protagonist_character_ids:
            _add_issue(
                issues,
                code="npc_actor_is_player",
                field="request.actor_ref",
                subject_ref=actor,
                message="An NPC action cannot use the player protagonist as its actor.",
            )
        return

    if request.requested_by == "group" and actor.kind not in {"faction", "organization"}:
        _add_issue(
            issues,
            code="actor_kind_mismatch",
            field="request.actor_ref.kind",
            subject_ref=actor,
            message="Group actions must be issued by a faction or organization.",
        )


def validate_action_preconditions(
    context: ActionValidationContext,
    request: ActionRequest,
    proposal: ActionProposal,
) -> ActionPreconditionResult:
    """Validate request binding, entity references and trusted actor role.

    This F2.3-B slice intentionally does not validate presence, knowledge,
    evidence ownership, permissions or payload-specific business rules; those
    are handled by the subsequent F2.3 tasks.
    """
    issues: list[ActionPreconditionIssue] = []

    if context.state.schema_version != CURRENT_WORLD_STATE_SCHEMA_VERSION:
        _add_issue(
            issues,
            code="unsupported_state_schema",
            field="state.schema_version",
            message="The WorldState snapshot has not been migrated to the current schema.",
        )
        return ActionPreconditionResult(
            action_id=request.action_id,
            proposal_id=proposal.proposal_id,
            issues=issues,
        )

    if request.expected_turn_index != context.state.turn_index:
        _add_issue(
            issues,
            code="stale_turn",
            field="request.expected_turn_index",
            message="The request turn does not match the current WorldState turn.",
        )
        return ActionPreconditionResult(
            action_id=request.action_id,
            proposal_id=proposal.proposal_id,
            issues=issues,
        )

    try:
        proposal.validate_for_request(request)
    except ValueError:
        _add_issue(
            issues,
            code="proposal_request_invalid",
            field="proposal",
            message="The proposal does not match the trusted action request.",
        )

    if request.requested_by != "system":
        _check_entity_reference(
            context, issues, request.actor_ref,
            code="actor_unresolved", field="request.actor_ref",
        )
    for index, ref in enumerate(request.target_refs):
        _check_entity_reference(
            context, issues, ref,
            code="target_unresolved", field=f"request.target_refs[{index}]",
        )
    for index, ref in enumerate(request.participant_refs):
        _check_entity_reference(
            context, issues, ref,
            code="participant_unresolved", field=f"request.participant_refs[{index}]",
        )
    _check_entity_reference(
        context, issues, request.location_ref,
        code="location_unresolved", field="request.location_ref",
    )

    for index, ref in enumerate(proposal.target_refs):
        _check_entity_reference(
            context, issues, ref,
            code="target_unresolved", field=f"proposal.target_refs[{index}]",
        )
    for index, ref in enumerate(proposal.participant_refs):
        _check_entity_reference(
            context, issues, ref,
            code="participant_unresolved", field=f"proposal.participant_refs[{index}]",
        )
    _check_entity_reference(
        context, issues, proposal.location_ref,
        code="location_unresolved", field="proposal.location_ref",
    )

    for index, event_id in enumerate(request.evidence_event_ids):
        if event_id not in context.events_by_id:
            _add_issue(
                issues,
                code="evidence_event_unresolved",
                field=f"request.evidence_event_ids[{index}]",
                message="The evidence event does not exist in the current WorldState.",
            )

    _check_actor_source_and_role(context, request, issues)
    _check_action_presence(context, request, proposal, issues)
    _check_evidence_knowledge(context, request, proposal, issues)

    return ActionPreconditionResult(
        action_id=request.action_id,
        proposal_id=proposal.proposal_id,
        issues=issues,
    )


def _current_location_for_ref(
    context: ActionValidationContext,
    ref: EntityRef,
) -> str | None:
    """Resolve only authoritative positions; do not infer presence from schedules or events."""
    if ref.kind == "character":
        if (
            len(context.protagonist_character_ids) == 1
            and ref.id == context.protagonist_character_ids[0]
        ):
            return context.state.current_location_id
        presence = context.npc_presence_by_id.get(ref.id)
        return presence.location_id if presence is not None else None

    if ref.kind in {"location", "faction", "organization", "system"}:
        return None

    entity_state = context.entity_states_by_key.get(ref.storage_key)
    if entity_state is None or entity_state.location_ref is None:
        return None
    return entity_state.location_ref.id


def _require_presence_at(
    context: ActionValidationContext,
    issues: list[ActionPreconditionIssue],
    ref: EntityRef,
    *,
    location_id: str,
    code: str,
    field: str,
) -> None:
    # Abstract groups and locations do not have physical presence. All other
    # position-bearing refs must have an explicit current location.
    if ref.kind in {"location", "faction", "organization", "system"}:
        return
    if ref.storage_key not in context.entities_by_key:
        # F2.3-B already reports unresolved references.
        return
    actual_location_id = _current_location_for_ref(context, ref)
    if actual_location_id != location_id:
        _add_issue(
            issues,
            code=code,
            field=field,
            subject_ref=ref,
            message=(
                "The entity has no resolved physical presence at the action location."
                if actual_location_id is None
                else "The entity is not physically present at the action location."
            ),
        )


def _require_any_presence(
    context: ActionValidationContext,
    issues: list[ActionPreconditionIssue],
    ref: EntityRef,
    *,
    code: str,
    field: str,
) -> None:
    if ref.kind in {"location", "faction", "organization", "system"}:
        return
    if ref.storage_key not in context.entities_by_key:
        return
    if _current_location_for_ref(context, ref) is None:
        _add_issue(
            issues,
            code=code,
            field=field,
            subject_ref=ref,
            message="The entity has no resolved physical presence at the current world time.",
        )


def _check_action_presence(
    context: ActionValidationContext,
    request: ActionRequest,
    proposal: ActionProposal,
    issues: list[ActionPreconditionIssue],
) -> None:
    payload_kind = proposal.payload.kind

    if request.requested_by == "npc" and payload_kind == "interaction":
        if request.location_ref is None:
            _add_issue(
                issues,
                code="action_location_required",
                field="request.location_ref",
                message="NPC interactions require an explicit action location.",
            )
            return
        location_id = request.location_ref.id
        _require_presence_at(
            context, issues, request.actor_ref,
            location_id=location_id, code="actor_not_present",
            field="request.actor_ref",
        )
        for index, ref in enumerate(proposal.target_refs):
            _require_presence_at(
                context, issues, ref,
                location_id=location_id, code="target_not_present",
                field=f"proposal.target_refs[{index}]",
            )
        for index, ref in enumerate(proposal.participant_refs):
            _require_presence_at(
                context, issues, ref,
                location_id=location_id, code="participant_not_present",
                field=f"proposal.participant_refs[{index}]",
            )
        return

    if request.requested_by == "npc" and payload_kind == "plan_step":
        if proposal.payload.operation_kind == "travel":
            # A travel step's request location is its destination. The NPC must
            # be at a valid origin, not already at that destination.
            _require_any_presence(
                context, issues, request.actor_ref,
                code="actor_not_present", field="request.actor_ref",
            )
            return

        actor_location_id = (
            request.location_ref.id
            if request.location_ref is not None
            else _current_location_for_ref(context, request.actor_ref)
        )
        if actor_location_id is None:
            _require_any_presence(
                context, issues, request.actor_ref,
                code="actor_not_present", field="request.actor_ref",
            )
            return
        _require_presence_at(
            context, issues, request.actor_ref,
            location_id=actor_location_id, code="actor_not_present",
            field="request.actor_ref",
        )
        for index, ref in enumerate(proposal.target_refs):
            _require_presence_at(
                context, issues, ref,
                location_id=actor_location_id, code="target_not_present",
                field=f"proposal.target_refs[{index}]",
            )
        for index, ref in enumerate(proposal.participant_refs):
            _require_presence_at(
                context, issues, ref,
                location_id=actor_location_id, code="participant_not_present",
                field=f"proposal.participant_refs[{index}]",
            )
        return

    if request.requested_by == "group" and payload_kind == "group_operation":
        # Group entities are abstract. When an operation declares a location,
        # validate the actual character representatives / target characters.
        if request.location_ref is None:
            return
        location_id = request.location_ref.id
        for index, ref in enumerate(proposal.participant_refs):
            _require_presence_at(
                context, issues, ref,
                location_id=location_id, code="participant_not_present",
                field=f"proposal.participant_refs[{index}]",
            )
        for index, ref in enumerate(proposal.target_refs):
            _require_presence_at(
                context, issues, ref,
                location_id=location_id, code="target_not_present",
                field=f"proposal.target_refs[{index}]",
            )
        return

    # RulePackage same_location is payload-specific and belongs to F2.3-D.
    # Other player/system actions must not inherit a blanket same-location rule.


def _is_known_event_by(
    context: ActionValidationContext,
    ref: EntityRef,
    event_id: str,
) -> bool | None:
    """Return True / False for legacy character knowledge, None when unsupported."""
    if ref.kind == "character":
        event = context.events_by_id.get(event_id)
        return event is not None and ref.id in event.known_by_character_ids

    # F1 extension entities do not yet define a versioned knowledge-component
    # schema. Unknown component payloads must never be interpreted as knowledge.
    return None


def _check_evidence_knowledge(
    context: ActionValidationContext,
    request: ActionRequest,
    proposal: ActionProposal,
    issues: list[ActionPreconditionIssue],
) -> None:
    if not request.evidence_event_ids:
        return

    knowledge_refs: list[EntityRef] = []
    if request.requested_by == "system":
        # Trusted system actions have no diegetic character knowledge owner,
        # but their evidence must still exist and not come from the future.
        knowledge_refs = []
    elif request.requested_by == "group":
        if request.actor_ref.kind not in {"faction", "organization"}:
            # The F2.3-B actor-role issue is authoritative; do not infer a group.
            knowledge_refs = []
        else:
            knowledge_refs = list(proposal.participant_refs)
            if not knowledge_refs:
                _add_issue(
                    issues,
                    code="group_evidence_representative_missing",
                    field="proposal.participant_refs",
                    message="Group evidence must be bound to at least one actual representative member.",
                )
    elif request.requested_by == "npc" and proposal.payload.kind == "interaction":
        knowledge_refs = [
            request.actor_ref,
            *proposal.target_refs,
            *proposal.participant_refs,
        ]
    else:
        knowledge_refs = [request.actor_ref]

    for evidence_index, event_id in enumerate(request.evidence_event_ids):
        event = context.events_by_id.get(event_id)
        if event is None:
            # F2.3-B already reports unresolved evidence references.
            continue
        if event.turn_index > context.state.turn_index:
            _add_issue(
                issues,
                code="evidence_event_future",
                field=f"request.evidence_event_ids[{evidence_index}]",
                message="Evidence events cannot come from a future WorldState turn.",
            )
            continue

        for ref in knowledge_refs:
            if ref.storage_key not in context.entities_by_key:
                # Unresolved refs are already reported by the F2.3-B reference checks.
                continue
            known = _is_known_event_by(context, ref, event_id)
            if known is True:
                continue
            if known is None:
                _add_issue(
                    issues,
                    code="evidence_knowledge_unavailable",
                    field=f"request.evidence_event_ids[{evidence_index}]",
                    subject_ref=ref,
                    message="No supported, versioned knowledge record exists for this evidence owner.",
                )
                continue
            _add_issue(
                issues,
                code="evidence_not_known",
                field=f"request.evidence_event_ids[{evidence_index}]",
                subject_ref=ref,
                message="The action participant is not recorded as knowing this evidence event.",
            )



