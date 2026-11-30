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
    WorldDefinition,
    WorldEventRecord,
    WorldFaction,
    WorldLocation,
    WorldState,
)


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

    if actor.storage_key not in context.entities_by_key:
        _add_issue(
            issues,
            code="actor_unresolved",
            field="request.actor_ref",
            subject_ref=actor,
            message="The action actor does not exist in the current world.",
        )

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

    return ActionPreconditionResult(
        action_id=request.action_id,
        proposal_id=proposal.proposal_id,
        issues=issues,
    )
