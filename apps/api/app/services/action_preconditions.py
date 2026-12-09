from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Collection, Mapping

from app.compat.legacy_entities import build_legacy_entity_catalog
from app.domain.action_results import ActionPreconditionIssue, ActionPreconditionResult
from app.domain.actions import (
    ActionProposal,
    ActionRequest,
    ActionValidationPolicy,
    GroupOperationActionPayload,
    InteractionActionPayload,
    OpportunityOpenPayload,
    OpportunityNpcClaimPayload,
    ResourceGrantPayload,
    ExternalPairPayload,
    EntityLifecyclePayload,
    SocialInformationPayload,
    EnvironmentTaskPayload,
    ConstraintSchedulePayload,
    PlanStepActionPayload,
    RuleActionPayload,
)
from app.domain.entities import EntityCatalog, EntityDefinition, EntityRef, EntityState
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
from app.services.rule_engine import RulePackage
from app.services.world_profile import resolve_world_profile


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
    accepted_same_turn_event_ids: frozenset[str] = frozenset()
    application_turn_index: int | None = None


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
    *,
    accepted_same_turn_event_ids: Collection[str] = (),
    application_turn_index: int | None = None,
) -> ActionValidationContext:
    """Build detached lookup context without mutating caller-owned inputs.

    Only trusted internal facade callers may supply accepted_same_turn_event_ids.
    Each ID must already exist in this detached snapshot and belong to the exact
    application turn. The default empty scope preserves the ordinary future-event
    rejection rule for external/current-snapshot validation.
    """
    from app.services.npl3_spawn import project_world
    world_snapshot = project_world(world,state).model_copy(deep=True)
    state_snapshot = state.model_copy(deep=True)

    entity_catalog = build_legacy_entity_catalog(world_snapshot, state_snapshot)
    validated_entity_states = entity_catalog.validate_states(state_snapshot.entity_states)
    events_by_id = _index_unique(
        state_snapshot.events,
        lambda event: event.id,
        "event IDs",
    )
    if isinstance(accepted_same_turn_event_ids, (str, bytes)):
        raise ValueError("accepted same-turn evidence must be a collection of event IDs")
    try:
        accepted_ids = tuple(accepted_same_turn_event_ids)
    except TypeError as exc:
        raise ValueError("accepted same-turn evidence must be a collection of event IDs") from exc
    if any(
        type(event_id) is not str or not event_id or event_id != event_id.strip()
        for event_id in accepted_ids
    ):
        raise ValueError("accepted same-turn evidence IDs must be nonblank and trimmed")
    if len(accepted_ids) != len(set(accepted_ids)):
        raise ValueError("accepted same-turn evidence IDs must be unique")
    trusted_same_turn_ids = frozenset(accepted_ids)
    if trusted_same_turn_ids:
        if type(application_turn_index) is not int or application_turn_index < state_snapshot.turn_index:
            raise ValueError("accepted same-turn evidence requires a valid application turn")
        if any(
            event_id not in events_by_id
            or events_by_id[event_id].turn_index != application_turn_index
            for event_id in trusted_same_turn_ids
        ):
            raise ValueError("accepted same-turn evidence must reference existing events from the application turn")
    else:
        application_turn_index = None
    # Only the verified trusted facade scope permits reading a just-accepted
    # promotion in the current invocation. Public/current snapshots cannot
    # supply a future allocation, even if its ordinal/value is mathematically valid.
    from app.services.ure_cohort_initialization import cohort_member_projections
    projections = cohort_member_projections(world_snapshot, state_snapshot,
        accepted_same_turn_event_ids=trusted_same_turn_ids,
        application_turn_index=application_turn_index)
    if projections:
        entity_catalog = EntityCatalog(definitions=[*entity_catalog.definitions,
            *(definition for definition, _ in projections)])
        validated_entity_states.extend(entity_state for _, entity_state in projections)
    entities_by_key = {definition.ref.storage_key: definition for definition in entity_catalog.definitions}
    entity_states_by_key = {entity_state.ref.storage_key: entity_state for entity_state in validated_entity_states}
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
        accepted_same_turn_event_ids=trusted_same_turn_ids,
        application_turn_index=application_turn_index,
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
    from app.services.oae2_lifecycle import retired
    if ref is not None and (ref.storage_key not in context.entities_by_key
            or ref.kind=="faction" and retired(context.state,ref.id)):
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
    *, dynamic_recipe=None,
) -> ActionPreconditionResult:
    """Run shared and payload-specific preconditions against detached snapshots.

    The validator is read-only: it validates trusted request binding, references,
    source / role, presence, knowledge, evidence and the four typed payload
    contracts. It never settles costs, applies effects or mutates world state.
    """
    issues: list[ActionPreconditionIssue] = []

    if context.state.schema_version != CURRENT_WORLD_STATE_SCHEMA_VERSION:
        # A live turn must always present the migrated schema. The only caller
        # that may present an older version is the private archival verifier,
        # which has already proved the snapshot canonical for that version; it
        # replays the archived commitment and never applies any effect.
        from app.services.archival_replay import is_archival_replay
        if not is_archival_replay():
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

    rule_package = (
        _validated_rule_package(context)
        if isinstance(proposal.payload, RuleActionPayload)
        else None
    )
    if dynamic_recipe is not None:
        from app.services.ure_dynamic_recipe import extend_package, rebind_dynamic_recipe
        live = rebind_dynamic_recipe(context.world, context.state, dynamic_recipe)
        if (not isinstance(proposal.payload, RuleActionPayload)
                or proposal.payload.rule_id != live.rule_id
                or request.actor_ref.storage_key != live.actor_key
                or request.requested_by != "player"):
            raise ValueError("dynamic recipe action mismatch")
        rule_package = extend_package(rule_package, live)
    policy = _build_action_validation_policy(
        request, proposal, rule_package
    )
    try:
        proposal.validate_for_request(request, policy=policy)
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
    from app.services.npl3_life import dead_ids
    unavailable=dead_ids(context.world,context.state)
    for ref in (request.actor_ref,*request.target_refs,*request.participant_refs,*proposal.target_refs,*proposal.participant_refs):
        if ref.kind=='character' and ref.id in unavailable:
            _add_issue(issues,code='actor_dead',field='proposal',subject_ref=ref,message='A deceased actor cannot participate in ordinary actions.')
    # An authored item definition is not evidence of physical availability.
    # Lifecycle itself is the sole exception: it brings an absent item into
    # the accepted scene, or advances a visible item's reviewed phase.
    if not isinstance(proposal.payload, EntityLifecyclePayload):
        from app.services.npl_entity_capabilities import CONFIG as ITEM_CONFIG, available
        for ref in (*request.target_refs, *proposal.target_refs, *request.participant_refs,
                    *proposal.participant_refs):
            entity = context.entities_by_key.get(ref.storage_key)
            if entity is not None and ITEM_CONFIG in entity.components:
                try:
                    usable = available(context.world, context.state, ref.id)
                except (ValueError, TypeError, KeyError):
                    usable = False
                if not usable:
                    _add_issue(issues, code="item_not_available", field="proposal.target_refs",
                               subject_ref=ref,
                               message="The item has not entered the world or has departed.")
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
    _check_payload_action_binding(request, proposal, issues)

    if isinstance(proposal.payload, RuleActionPayload):
        validate_rule_action(context, request, proposal, issues, rule_package)
    elif isinstance(proposal.payload, PlanStepActionPayload):
        validate_npc_plan_step(context, request, proposal, issues)
    elif isinstance(proposal.payload, InteractionActionPayload):
        validate_npc_interaction(context, request, proposal, issues)
    elif isinstance(proposal.payload, GroupOperationActionPayload):
        validate_group_operation(context, request, proposal, issues)
    elif isinstance(proposal.payload, OpportunityOpenPayload):
        from app.services.opportunity_rules import validate_open_binding
        if not validate_open_binding(context.world, context.state, request, proposal):
            _add_issue(issues, code="opportunity_not_eligible", field="proposal.payload",
                       message="The configured opportunity or exact snapshot is not eligible.")

    elif isinstance(proposal.payload, ConstraintSchedulePayload):
        from app.services.npl_constraints_scheduling import validate_binding
        if not validate_binding(context.world, context.state, request, proposal):
            _add_issue(issues, code="n05_constraint_schedule_unavailable",
                       field="proposal.payload", message="Reviewed constraint/schedule binding unavailable.")

    elif isinstance(proposal.payload, EnvironmentTaskPayload):
        from app.services.npl_environment_task import validate_binding
        if not validate_binding(context.world, context.state, request, proposal):
            _add_issue(issues, code="n04_reviewed_effect_unavailable", field="proposal.payload",
                       message="The reviewed environment or task consequence is not eligible.")

    elif isinstance(proposal.payload, SocialInformationPayload):
        from app.services.npl_social_information import validate_binding
        if not validate_binding(context.world, context.state, request, proposal):
            _add_issue(issues, code="n03_actor_evidence_unavailable",
                       field="proposal.payload",
                       message="N03 effect lacks reviewed independent actor evidence.")

    elif isinstance(proposal.payload, EntityLifecyclePayload):
        from app.services.npl_entity_capabilities import validate_binding
        if not validate_binding(context.world, context.state, request, proposal):
            _add_issue(issues, code="entity_lifecycle_not_eligible", field="proposal.payload",
                       message="The reviewed lifecycle or exact causal snapshot is not eligible.")

    elif isinstance(proposal.payload, ExternalPairPayload):
        from app.services.external_pair import validate_binding
        if not validate_binding(context.world, context.state, request, proposal):
            _add_issue(issues, code="external_pair_not_eligible", field="proposal.payload",
                       message="Both configured effects must be jointly eligible on the exact snapshot.")

    elif isinstance(proposal.payload, ResourceGrantPayload):
        from app.services.external_resource_grant import validate_binding
        if not validate_binding(context.world, context.state, request, proposal):
            _add_issue(issues, code="resource_grant_not_eligible", field="proposal.payload",
                       message="The configured grant or exact snapshot is not eligible.")

    elif isinstance(proposal.payload, OpportunityNpcClaimPayload):
        from app.services.local_opportunity_behavior import validate_npc_claim_binding
        if not validate_npc_claim_binding(context.world, context.state, request, proposal):
            _add_issue(issues, code="npc_opportunity_not_eligible", field="proposal.payload",
                       message="The NPC claim lacks exact local authority or available capacity.")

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
        trusted_same_turn = (
            event_id in context.accepted_same_turn_event_ids
            and event.turn_index == context.application_turn_index
        )
        if event.turn_index > context.state.turn_index and not trusted_same_turn:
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

_MISSING_PARAMETER = object()
_GROUP_OPERATION_KINDS = {
    "diplomacy",
    "trade",
    "intelligence",
    "sabotage",
    "mobilization",
    "conflict",
    "internal_reform",
    "other",
}
_GROUP_OPERATIONS_REQUIRING_TARGET = {
    "diplomacy",
    "trade",
    "intelligence",
    "sabotage",
    "conflict",
}
_NPC_INTERACTION_KINDS = {
    "conversation",
    "cooperation",
    "conflict",
    "exchange",
    "support",
    "other",
}


def _validated_rule_package(context: ActionValidationContext) -> RulePackage | None:
    return resolve_world_profile(context.world.world_bible).rule_package


def _build_action_validation_policy(
    request: ActionRequest,
    proposal: ActionProposal,
    rule_package: RulePackage | None,
) -> ActionValidationPolicy | None:
    """Derive the only self-target exception from the trusted world rule package."""
    if (
        request.requested_by != "player"
        or proposal.action_kind != "player.rule"
        or not isinstance(proposal.payload, RuleActionPayload)
        or rule_package is None
        or request.rule_version != rule_package.version
    ):
        return None
    rule = rule_package.actions.get(proposal.payload.rule_id)
    if rule is None or not rule.requires_target or rule.distinct_target:
        return None
    return ActionValidationPolicy(
        rule_package_version=rule_package.version,
        self_target_rule_id=proposal.payload.rule_id,
    )


def _check_payload_action_binding(
    request: ActionRequest,
    proposal: ActionProposal,
    issues: list[ActionPreconditionIssue],
) -> None:
    expected = {
        "rule": ("player.rule", "player"),
        "plan_step": ("npc.plan_step", "npc"),
        "interaction": ("npc.interaction", "npc"),
        "group_operation": ("group.operation", "group"),
        "opportunity_open": ("system.opportunity_open", "system"),
        "opportunity_npc_claim": ("npc.opportunity_claim", "npc"),
        "resource_grant": ("system.resource_grant", "system"),
        "external_pair": ("system.external_pair", "system"),
        "entity_lifecycle": ("system.entity_lifecycle", "system"),
        "social_information": ("system.social_information", "system"),
        "environment_task": ("system.environment_task", "system"),
        "constraint_schedule": ("system.constraint_schedule", "system"),
    }[proposal.payload.kind]
    expected_action_kind, expected_source = expected
    if proposal.action_kind != expected_action_kind:
        _add_issue(
            issues,
            code="action_kind_payload_mismatch",
            field="proposal.action_kind",
            message="The action kind does not match the typed action payload.",
        )
    if request.requested_by != expected_source:
        _add_issue(
            issues,
            code="action_source_mismatch",
            field="request.requested_by",
            message="The trusted request source is not authorized for this payload type.",
        )


def validate_rule_action(
    context: ActionValidationContext,
    request: ActionRequest,
    proposal: ActionProposal,
    issues: list[ActionPreconditionIssue] | None = None,
    rule_package: RulePackage | None = None,
) -> list[ActionPreconditionIssue]:
    """Validate RulePackage identity, version, target cardinality and location policy."""
    output = issues if issues is not None else []
    if not isinstance(proposal.payload, RuleActionPayload):
        return output

    package = rule_package if rule_package is not None else _validated_rule_package(context)
    if package is None:
        _add_issue(
            output,
            code="rule_package_invalid",
            field="world.world_bible.mechanics",
            message="The current WorldBible RulePackage is invalid.",
        )
        return output

    if request.rule_version is None:
        _add_issue(
            output,
            code="rule_version_missing",
            field="request.rule_version",
            message="RulePackage actions must be bound to an explicit rule package version.",
        )
    elif request.rule_version != package.version:
        _add_issue(
            output,
            code="rule_version_mismatch",
            field="request.rule_version",
            message="The requested RulePackage version does not match the current world rules.",
        )

    rule = package.actions.get(proposal.payload.rule_id)
    if rule is None:
        _add_issue(
            output,
            code="rule_not_found",
            field="proposal.payload.rule_id",
            message="The requested action rule does not exist in the current RulePackage.",
        )
        return output

    from app.services.npl3_effects import ability_rule_available
    if not ability_rule_available(context.world,context.state,request.actor_ref.id,proposal.payload.rule_id):
        _add_issue(output,code="npl3_ability_required",field="proposal.payload.rule_id",
                   message="The actor does not hold the reviewed required ability.")
    from app.services.opportunity_rules import (
        opportunity_rule_available, is_opportunity_rule, is_claim_rule, is_decline_rule, protagonist,
    )
    if is_opportunity_rule(context.world, proposal.payload.rule_id) and not opportunity_rule_available(
        context.world, context.state, proposal.payload.rule_id
    ):
        _add_issue(output, code="opportunity_claim_unavailable", field="proposal.payload.rule_id",
                   message="This opportunity is not open, in scope and available.")
    if rule.objective_allocation_gate is not None:
        player = protagonist(context.world)
        if (not is_claim_rule(context.world, proposal.payload.rule_id)
                or player is None or request.requested_by != "player"
                or request.actor_ref != EntityRef(kind="character", id=player.id)
                or request.intent != rule.label):
            _add_issue(output, code="objective_allocation_authority", field="request.actor_ref",
                       message="Gated allocation requires the exact configured player claim.")
    if is_decline_rule(context.world, proposal.payload.rule_id):
        player = protagonist(context.world)
        if (player is None or request.requested_by != "player"
                or request.actor_ref != EntityRef(kind="character", id=player.id)
                or request.intent != rule.label):
            _add_issue(output, code="opportunity_decline_authority", field="request.actor_ref",
                       message="Decline requires the exact player action.")

    from app.services.npl_constraints_scheduling import rule_available as n05_rule_available
    if not n05_rule_available(context.world, context.state, proposal.payload.rule_id,
                              _current_location_for_ref(context, request.actor_ref)):
        _add_issue(output, code="n05_action_restricted", field="proposal.payload.rule_id",
                   message="An accepted scoped constraint restricts this action.")
    from app.services.npl_environment_task import rule_available
    if not rule_available(context.world, context.state, proposal.payload.rule_id,
                          _current_location_for_ref(context, request.actor_ref)):
        _add_issue(output, code="n04_environment_modifier", field="proposal.payload.rule_id",
                   message="A current reviewed environmental modifier prevents this action.")

    if rule.requires_target:
        if len(request.target_refs) != 1 or len(proposal.target_refs) != 1:
            _add_issue(
                output,
                code="rule_target_required",
                field="proposal.target_refs",
                message="This rule requires exactly one requested and proposed target.",
            )
    elif request.target_refs or proposal.target_refs:
        _add_issue(
            output,
            code="rule_target_unexpected",
            field="proposal.target_refs",
            message="This rule does not accept a target.",
        )

    actor_key = request.actor_ref.storage_key
    for index, target_ref in enumerate(proposal.target_refs):
        if rule.distinct_target and target_ref.storage_key == actor_key:
            _add_issue(
                output,
                code="rule_target_must_be_distinct",
                field=f"proposal.target_refs[{index}]",
                subject_ref=target_ref,
                message="This RulePackage action requires a target distinct from its actor.",
            )
        if target_ref.kind not in {"character", "faction"}:
            _add_issue(
                output,
                code="rule_target_kind_unsupported",
                field=f"proposal.target_refs[{index}].kind",
                subject_ref=target_ref,
                message="RulePackage v1 can target only character or faction mechanics entities.",
            )

    if rule.same_location and len(proposal.target_refs) == 1:
        actor_location_id = _current_location_for_ref(context, request.actor_ref)
        target_location_id = _current_location_for_ref(
            context, proposal.target_refs[0]
        )
        if (
            actor_location_id is None
            or target_location_id is None
            or actor_location_id != target_location_id
        ):
            _add_issue(
                output,
                code="rule_same_location_required",
                field="proposal.target_refs[0]",
                subject_ref=proposal.target_refs[0],
                message="This RulePackage action requires actor and target to share a resolved location.",
            )
    return output


def _payload_parameter_value(payload, key: str):
    return next(
        (item.value for item in payload.parameters if item.key == key),
        _MISSING_PARAMETER,
    )


def _same_refs(left: list[EntityRef], right: list[EntityRef]) -> bool:
    return (
        len(left) == len(right)
        and {item.storage_key for item in left}
        == {item.storage_key for item in right}
    )


def validate_npc_plan_step(
    context: ActionValidationContext,
    request: ActionRequest,
    proposal: ActionProposal,
    issues: list[ActionPreconditionIssue] | None = None,
) -> list[ActionPreconditionIssue]:
    """Validate an NPC plan step against the authoritative plan and current state."""
    output = issues if issues is not None else []
    if not isinstance(proposal.payload, PlanStepActionPayload):
        return output

    actor_id = request.actor_ref.id if request.actor_ref.kind == "character" else ""
    plan_matches = [
        plan for plan in context.state.npc_plans
        if plan.id == proposal.payload.plan_id
    ]
    if len(plan_matches) != 1:
        _add_issue(
            output,
            code="npc_plan_not_found",
            field="proposal.payload.plan_id",
            message="The referenced NPC plan does not exist uniquely in the current WorldState.",
        )
        return output
    plan = plan_matches[0]
    from app.services.npl_environment_task import objective_available
    if not objective_available(context.world, context.state, plan.character_id, plan.goal_id):
        _add_issue(output, code="n04_objective_suspended", field="proposal.payload.plan_id",
                   message="The goal owner has suspended this reviewed objective.")
    if plan.character_id != actor_id:
        _add_issue(
            output,
            code="npc_plan_actor_mismatch",
            field="proposal.payload.plan_id",
            subject_ref=request.actor_ref,
            message="An NPC may advance only a plan owned by that same character.",
        )
    if plan.status != "active":
        _add_issue(
            output,
            code="npc_plan_not_active",
            field="proposal.payload.plan_id",
            message="Only an active NPC plan can be advanced.",
        )

    step_matches = [
        step for step in plan.steps if step.id == proposal.payload.step_id
    ]
    if len(step_matches) != 1:
        _add_issue(
            output,
            code="npc_plan_step_not_found",
            field="proposal.payload.step_id",
            message="The referenced plan step does not exist uniquely in the plan.",
        )
        return output
    step = step_matches[0]
    if step.status in {"completed", "cancelled"}:
        _add_issue(
            output,
            code="npc_plan_step_closed",
            field="proposal.payload.step_id",
            message="A completed or cancelled NPC plan step cannot be advanced again.",
        )
    if step.action_type != proposal.payload.operation_kind:
        _add_issue(
            output,
            code="npc_plan_action_type_mismatch",
            field="proposal.payload.operation_kind",
            message="The proposed operation type does not match the authoritative plan step.",
        )

    steps_by_id = {item.id: item for item in plan.steps}
    for dependency_id in step.depends_on_step_ids:
        dependency = steps_by_id.get(dependency_id)
        if dependency is None:
            _add_issue(
                output,
                code="npc_plan_dependency_missing",
                field="proposal.payload.step_id",
                message="The plan step references a dependency that does not exist.",
            )
        elif dependency.status != "completed":
            _add_issue(
                output,
                code="npc_plan_dependency_incomplete",
                field="proposal.payload.step_id",
                subject_ref=request.actor_ref,
                message="Every dependency step must be completed before this step can advance.",
            )

    status = _payload_parameter_value(proposal.payload, "status")
    progress = _payload_parameter_value(proposal.payload, "progress")
    travel_minutes = _payload_parameter_value(proposal.payload, "travel_minutes")
    if status is _MISSING_PARAMETER or not isinstance(status, str):
        _add_issue(
            output,
            code="npc_plan_status_missing",
            field="proposal.payload.parameters.status",
            message="An NPC plan-step proposal must declare a valid status.",
        )
    elif status not in {"in_progress", "blocked", "completed"}:
        _add_issue(
            output,
            code="npc_plan_status_invalid",
            field="proposal.payload.parameters.status",
            message="The proposed NPC plan-step status is unsupported.",
        )
    if type(progress) is not int or not 0 <= progress <= 100:
        _add_issue(
            output,
            code="npc_plan_progress_invalid",
            field="proposal.payload.parameters.progress",
            message="NPC plan-step progress must be an integer from 0 to 100.",
        )
    else:
        if progress < step.progress:
            _add_issue(
                output,
                code="npc_plan_progress_regression",
                field="proposal.payload.parameters.progress",
                message="NPC plan-step progress cannot move backwards.",
            )
        if status == "completed" and progress != 100:
            _add_issue(
                output,
                code="npc_plan_completion_inconsistent",
                field="proposal.payload.parameters.progress",
                message="A completed NPC plan step must have 100 percent progress.",
            )
        if progress == 100 and status != "completed":
            _add_issue(
                output,
                code="npc_plan_completion_inconsistent",
                field="proposal.payload.parameters.status",
                message="A plan step at 100 percent progress must be marked completed.",
            )

    if proposal.payload.operation_kind == "travel":
        if status != "in_progress" or progress != 0:
            _add_issue(
                output,
                code="npc_travel_status_invalid",
                field="proposal.payload.parameters",
                message="A travel step may only begin as in_progress with zero progress.",
            )
        destination_id = step.location_id
        from app.services.npl_environment_task import location_available
        if destination_id and not location_available(context.world, context.state, destination_id):
            _add_issue(output, code="n04_location_closed", field="proposal.payload.plan_id",
                       message="The reviewed destination is temporarily closed to entry.")
        if not destination_id or destination_id not in context.locations_by_id:
            _add_issue(
                output,
                code="npc_travel_destination_invalid",
                field="proposal.payload.step_id",
                message="A travel step must declare an existing destination location.",
            )
        if (
            request.location_ref is None
            or request.location_ref.kind != "location"
            or request.location_ref.id != destination_id
            or proposal.location_ref != request.location_ref
        ):
            _add_issue(
                output,
                code="npc_plan_location_mismatch",
                field="request.location_ref",
                message="The trusted travel destination must match the plan step destination.",
            )
        if request.target_refs or proposal.target_refs:
            _add_issue(
                output,
                code="npc_plan_target_mismatch",
                field="proposal.target_refs",
                message="NPC travel steps do not accept character targets.",
            )
        if type(travel_minutes) is not int or not 15 <= travel_minutes <= 360:
            _add_issue(
                output,
                code="npc_travel_duration_invalid",
                field="proposal.payload.parameters.travel_minutes",
                message="NPC travel duration must be an integer from 15 to 360 minutes.",
            )
        presence = context.npc_presence_by_id.get(actor_id)
        if presence is not None and destination_id == presence.location_id:
            _add_issue(
                output,
                code="npc_travel_already_at_destination",
                field="proposal.payload.step_id",
                subject_ref=request.actor_ref,
                message="An NPC already at the destination cannot start another journey there.",
            )
        now_absolute = (context.state.day_index - 1) * 1440 + context.state.minute_of_day
        if any(
            item.character_id == actor_id
            and item.departure_absolute_minute <= now_absolute < item.arrival_absolute_minute
            for item in context.state.npc_travel
        ):
            _add_issue(
                output,
                code="npc_already_traveling",
                field="request.actor_ref",
                subject_ref=request.actor_ref,
                message="An NPC already in transit cannot start another journey.",
            )
    else:
        if step.location_id and step.location_id not in context.locations_by_id:
            _add_issue(
                output,
                code="npc_plan_location_invalid",
                field="proposal.payload.step_id",
                message="The plan step references a location that does not exist.",
            )
        actor_location_id = _current_location_for_ref(context, request.actor_ref)
        expected_location_id = step.location_id or actor_location_id
        if (
            expected_location_id is None
            or (request.location_ref is not None and request.location_ref.id != expected_location_id)
            or proposal.location_ref != request.location_ref
        ):
            _add_issue(
                output,
                code="npc_plan_location_mismatch",
                field="request.location_ref",
                message="The action location must match the authoritative plan step location.",
            )

        expected_target_refs = (
            [EntityRef(kind="character", id=step.target_character_id)]
            if step.target_character_id
            else []
        )
        if (
            step.target_character_id == actor_id
            or not _same_refs(request.target_refs, expected_target_refs)
            or not _same_refs(proposal.target_refs, expected_target_refs)
        ):
            _add_issue(
                output,
                code="npc_plan_target_mismatch",
                field="proposal.target_refs",
                message="The proposed target must exactly match the plan step target.",
            )
        if step.target_character_id and step.target_character_id not in context.characters_by_id:
            _add_issue(
                output,
                code="npc_plan_target_unresolved",
                field="proposal.payload.step_id",
                message="The plan step target character does not exist in the WorldBible.",
            )
    if request.participant_refs or proposal.participant_refs:
        _add_issue(
            output,
            code="npc_plan_participants_unsupported",
            field="proposal.participant_refs",
            message="NPC plan-step actions do not accept additional participants.",
        )
    return output


def validate_npc_interaction(
    context: ActionValidationContext,
    request: ActionRequest,
    proposal: ActionProposal,
    issues: list[ActionPreconditionIssue] | None = None,
) -> list[ActionPreconditionIssue]:
    """Validate a social interaction as one distinct, co-present character pair."""
    output = issues if issues is not None else []
    if not isinstance(proposal.payload, InteractionActionPayload):
        return output

    if (
        len(request.target_refs) != 1
        or len(proposal.target_refs) != 1
        or not _same_refs(request.target_refs, proposal.target_refs)
    ):
        _add_issue(
            output,
            code="npc_interaction_target_count",
            field="proposal.target_refs",
            message="An NPC interaction must bind exactly one requested character target.",
        )
    for index, target_ref in enumerate(proposal.target_refs):
        if target_ref.kind != "character":
            _add_issue(
                output,
                code="npc_interaction_target_kind_invalid",
                field=f"proposal.target_refs[{index}].kind",
                subject_ref=target_ref,
                message="NPC social interactions can target only another character.",
            )
        if target_ref == request.actor_ref:
            _add_issue(
                output,
                code="npc_interaction_self_target",
                field=f"proposal.target_refs[{index}]",
                subject_ref=target_ref,
                message="An NPC social interaction requires a distinct character target.",
            )
    if request.participant_refs or proposal.participant_refs:
        _add_issue(
            output,
            code="npc_interaction_participants_unsupported",
            field="proposal.participant_refs",
            message="The current NPC interaction contract supports one actor and one target only.",
        )
    if request.location_ref is None or proposal.location_ref != request.location_ref:
        _add_issue(
            output,
            code="npc_interaction_location_required",
            field="request.location_ref",
            message="An NPC interaction must be bound to its trusted physical location.",
        )
    causes = proposal.payload.caused_by_event_ids
    if (
        len(causes) > 8
        or any(type(item) is not str or not item.strip() or item != item.strip() or len(item) > 96
               for item in causes)
        or len(set(causes)) != len(causes)
        or not set(causes).issubset(request.evidence_event_ids)
    ):
        _add_issue(
            output,
            code="npc_interaction_causes_invalid",
            field="proposal.payload.caused_by_event_ids",
            message="Selected interaction causes must be unique and authorized by the trusted request.",
        )
    if proposal.payload.interaction_kind not in _NPC_INTERACTION_KINDS:
        _add_issue(
            output,
            code="npc_interaction_kind_unsupported",
            field="proposal.payload.interaction_kind",
            message="The interaction kind is not supported by the current NPC interaction contract.",
        )
    return output


def validate_group_operation(
    context: ActionValidationContext,
    request: ActionRequest,
    proposal: ActionProposal,
    issues: list[ActionPreconditionIssue] | None = None,
) -> list[ActionPreconditionIssue]:
    """Validate group operations through canonical faction membership records."""
    output = issues if issues is not None else []
    if not isinstance(proposal.payload, GroupOperationActionPayload):
        return output

    actor_ref = request.actor_ref
    if actor_ref.kind == "organization":
        _add_issue(
            output,
            code="group_membership_unavailable",
            field="request.actor_ref",
            subject_ref=actor_ref,
            message="Extension organizations cannot act until a versioned membership contract exists.",
        )
        return output
    if actor_ref.kind != "faction":
        _add_issue(
            output,
            code="group_actor_kind_invalid",
            field="request.actor_ref.kind",
            subject_ref=actor_ref,
            message="Group operations currently require a canonical faction actor.",
        )
        return output
    faction = context.factions_by_id.get(actor_ref.id)
    if faction is None:
        # The shared reference validator already reports an unresolved actor.
        return output
    if not any(
        item.faction_id == actor_ref.id for item in context.state.faction_states
    ):
        _add_issue(
            output,
            code="group_actor_state_missing",
            field="state.faction_states",
            subject_ref=actor_ref,
            message="A group action requires an initialized authoritative faction state.",
        )
        return output

    operation_kind = proposal.payload.operation_kind
    if operation_kind not in _GROUP_OPERATION_KINDS:
        _add_issue(
            output,
            code="group_operation_kind_unsupported",
            field="proposal.payload.operation_kind",
            message="The group operation kind is not supported by the current faction contract.",
        )

    if (
        not proposal.participant_refs
        or len(proposal.participant_refs) > 4
        or not _same_refs(request.participant_refs, proposal.participant_refs)
    ):
        _add_issue(
            output,
            code="group_representative_missing",
            field="proposal.participant_refs",
            message="A group operation must bind one to four trusted representative members.",
        )
    from app.services.oae_organization import policies as oae_policies, permitted, internal_target_allowed
    try:
        configured = oae_policies(context.world)
    except (ValueError, TypeError, KeyError):
        _add_issue(output, code="group_oae_policy_invalid", field="request.actor_ref",
                   message="Invalid reviewed organization policy.")
        return output
    for index, member_ref in enumerate(proposal.participant_refs):
        if member_ref.kind != "character":
            _add_issue(
                output,
                code="group_representative_kind_invalid",
                field=f"proposal.participant_refs[{index}].kind",
                subject_ref=member_ref,
                message="A faction representative must be a character.",
            )
            continue
        member = context.characters_by_id.get(member_ref.id)
        if actor_ref.id in configured:
            from app.services.oae2_authority import operation_allowed,debit_map
            target_id=next((r.id for r in request.target_refs if r.kind=="faction"),None)
            if not operation_allowed(context.world,context.state,actor_ref.id,member_ref.id,operation_kind,
                    target=target_id,debits=debit_map({x.resource_key:x.amount for x in proposal.payload.resource_deltas})):
                _add_issue(output, code="group_oae_authority_required",
                           field=f"proposal.participant_refs[{index}]", subject_ref=member_ref,
                           message="The organization representative lacks explicit current office authority.")
            continue
        if member is not None and actor_ref.id not in member.faction_ids:
            from app.services.npl_social_information import dynamic_member
            try:
                allowed = dynamic_member(context.world, context.state, actor_ref.id, member_ref.id)
            except (ValueError, TypeError, KeyError):
                allowed = False
            if allowed:
                continue
            _add_issue(
                output,
                code="group_representative_not_member",
                field=f"proposal.participant_refs[{index}]",
                subject_ref=member_ref,
                message="A faction action representative must belong to the acting faction.",
            )

    target_factions = [ref for ref in proposal.target_refs if ref.kind == "faction"]
    target_characters = [ref for ref in proposal.target_refs if ref.kind == "character"]
    unsupported_targets = [
        ref for ref in proposal.target_refs
        if ref.kind not in {"faction", "character"}
    ]
    if unsupported_targets:
        _add_issue(
            output,
            code="group_target_kind_unsupported",
            field="proposal.target_refs",
            subject_ref=unsupported_targets[0],
            message="Faction operations may target only another faction and its members.",
        )
    if len(target_factions) > 1:
        _add_issue(
            output,
            code="group_target_faction_cardinality",
            field="proposal.target_refs",
            message="A faction operation may target at most one other faction.",
        )
    target_faction_ref = target_factions[0] if len(target_factions) == 1 else None
    if operation_kind in _GROUP_OPERATIONS_REQUIRING_TARGET and target_faction_ref is None:
        _add_issue(
            output,
            code="group_target_faction_required",
            field="proposal.target_refs",
            message="This group operation requires exactly one target faction.",
        )
    if target_faction_ref is not None:
        if target_faction_ref.id == actor_ref.id:
            _add_issue(
                output,
                code="group_target_faction_self",
                field="proposal.target_refs",
                subject_ref=target_faction_ref,
                message="A faction cannot direct an inter-faction operation at itself.",
            )
        elif target_faction_ref.id not in context.factions_by_id:
            # The shared reference validator already reports an unresolved target.
            pass
    if target_characters and target_faction_ref is None and not internal_target_allowed(
            context.world, actor_ref.id, operation_kind, request.action_id,
            [ref.id for ref in proposal.participant_refs], [ref.id for ref in target_characters]):
        _add_issue(
            output,
            code="group_target_member_requires_target_faction",
            field="proposal.target_refs",
            message="Target characters must be bound to an explicit target faction.",
        )
    elif (
        target_faction_ref is not None
        and target_faction_ref.id in context.factions_by_id
        and target_faction_ref.id != actor_ref.id
    ):
        for index, member_ref in enumerate(target_characters):
            member = context.characters_by_id.get(member_ref.id)
            allowed = member is not None and target_faction_ref.id in member.faction_ids
            if target_faction_ref.id in configured:
                from app.services.oae_organization import organization_roster
                try:
                    roster, _ = organization_roster(context.world, context.state, target_faction_ref.id)
                    allowed = member is not None and member_ref.id in roster
                except (ValueError, TypeError, KeyError):
                    allowed = False
            if member is not None and not allowed:
                _add_issue(
                    output,
                    code="group_target_member_not_in_target_faction",
                    field=f"proposal.target_refs[{index}]",
                    subject_ref=member_ref,
                    message="A target character must belong to the explicitly targeted faction.",
                )
    if len(target_characters) > 4:
        _add_issue(
            output,
            code="group_target_member_limit",
            field="proposal.target_refs",
            message="A group operation may target at most four individual characters.",
        )
    if not _same_refs(request.target_refs, proposal.target_refs):
        _add_issue(
            output,
            code="group_target_binding_mismatch",
            field="proposal.target_refs",
            message="Group operation targets must exactly match the trusted request.",
        )
    return output


