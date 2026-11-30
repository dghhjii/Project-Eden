from __future__ import annotations

import re
from pydantic import Field, StrictBool, StrictStr, ValidationError, model_validator

from app.compat.legacy_entities import (
    build_legacy_entity_catalog,
    build_legacy_entity_states,
)
from app.domain.actions import (
    ActionProposal,
    ActionRequest,
    GroupOperationActionPayload,
    InteractionActionPayload,
    PlanStepActionPayload,
    RuleActionPayload,
)
from app.domain.entities import DomainModel, EntityCatalog, EntityDefinition, EntityRef, EntityState
from app.schemas import WorldDefinition, WorldEventRecord, WorldState
from app.services.rule_engine import RulePackage
from app.services.state_engine import (
    CURRENT_WORLD_STATE_SCHEMA_VERSION,
    resolve_npc_presence,
)


_PERMISSION_PATTERN = re.compile(r"^[a-z][a-z0-9_.:-]{0,63}$")
_GROUP_ACTIONS_REQUIRING_TARGET = frozenset(
    {"diplomacy", "trade", "intelligence", "sabotage", "conflict"}
)
_NPC_ACTION_STATUSES = frozenset({"in_progress", "blocked", "completed"})


class KnowledgeComponentData(DomainModel):
    """Version 1 knowledge component for non-legacy entities.

    Legacy character knowledge remains authoritative in WorldEventRecord.
    known_event_ids is used only for extension entities that do not have the
    legacy character knowledge projection.
    """

    known_event_ids: list[StrictStr] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def validate_known_events(self) -> KnowledgeComponentData:
        if len(self.known_event_ids) != len(set(self.known_event_ids)):
            raise ValueError("known_event_ids must be unique")
        if any(
            not event_id.strip()
            or event_id != event_id.strip()
            or len(event_id) > 96
            for event_id in self.known_event_ids
        ):
            raise ValueError("known_event_ids must be non-blank trimmed event IDs")
        return self


class ActionPreconditionPolicy(DomainModel):
    """Trusted policy context supplied by the application layer, never by a model.

    Explicit permission grants are passed separately because the current WorldBible
    has no persisted, generic permission registry. Empty required_permissions keeps
    existing legacy actions compatible while source-role and group-membership checks
    remain mandatory.
    """

    required_permissions: list[StrictStr] = Field(default_factory=list, max_length=16)
    permission_grants_by_entity: dict[str, list[StrictStr]] = Field(
        default_factory=dict, max_length=128
    )
    require_shared_evidence: StrictBool | None = None
    require_target_presence: StrictBool | None = None

    @model_validator(mode="after")
    def validate_policy(self) -> ActionPreconditionPolicy:
        if len(self.required_permissions) != len(set(self.required_permissions)):
            raise ValueError("required permissions must be unique")
        for permission in self.required_permissions:
            if not _PERMISSION_PATTERN.fullmatch(permission):
                raise ValueError("permission IDs must be stable lowercase identifiers")

        for storage_key, grants in self.permission_grants_by_entity.items():
            kind, separator, entity_id = storage_key.partition(":")
            if not separator:
                raise ValueError("permission grant keys must be type-qualified EntityRefs")
            EntityRef(kind=kind, id=entity_id)
            if len(grants) > 64 or len(grants) != len(set(grants)):
                raise ValueError("permission grants must be unique and bounded")
            if any(not _PERMISSION_PATTERN.fullmatch(grant) for grant in grants):
                raise ValueError("permission grants must be stable lowercase identifiers")
        return self


class ActionPreconditionIssue(DomainModel):
    code: StrictStr = Field(min_length=1, max_length=64)
    message: StrictStr = Field(min_length=1, max_length=240)
    field: StrictStr = Field(default="", max_length=80)
    subject_ref: EntityRef | None = None


class ActionPreconditionResult(DomainModel):
    action_id: StrictStr
    proposal_id: StrictStr
    issues: list[ActionPreconditionIssue] = Field(default_factory=list, max_length=64)

    @property
    def is_valid(self) -> bool:
        return not self.issues

    @property
    def ready(self) -> bool:
        return self.is_valid


def _parameter_value(
    payload: PlanStepActionPayload | GroupOperationActionPayload | InteractionActionPayload,
    key: str,
    default: object = None,
) -> object:
    for parameter in payload.parameters:
        if parameter.key == key:
            return parameter.value
    return default


def _entity_knows_event(
    ref: EntityRef,
    event_id: str,
    event: WorldEventRecord,
    catalog: EntityCatalog,
    states_by_key: dict[str, EntityState],
) -> bool:
    if ref.kind == "character":
        return ref.id in event.known_by_character_ids
    if ref.kind == "faction":
        return False

    definition = catalog.get(ref)
    if definition is None:
        return False
    current_state = states_by_key.get(ref.storage_key)
    component = (
        current_state.components.get("knowledge")
        if current_state is not None
        else None
    )
    if component is None:
        component = definition.components.get("knowledge")
    if component is None or component.schema_version != 1:
        return False
    try:
        knowledge = KnowledgeComponentData.model_validate(component.data)
    except (ValidationError, ValueError, TypeError):
        return False
    return event_id in knowledge.known_event_ids


def _location_for(
    ref: EntityRef,
    states_by_key: dict[str, EntityState],
) -> EntityRef | None:
    current_state = states_by_key.get(ref.storage_key)
    return current_state.location_ref if current_state is not None else None


def _protagonist_ids(world: WorldDefinition) -> list[str]:
    expected_name = world.protagonist_name.strip()
    return [
        character.id
        for character in world.world_bible.characters
        if character.id and character.name.strip() == expected_name
    ]


def _add_issue(
    result: ActionPreconditionResult,
    seen: set[tuple[str, str, str]],
    code: str,
    message: str,
    *,
    field: str = "",
    subject_ref: EntityRef | None = None,
) -> None:
    subject_key = subject_ref.storage_key if subject_ref is not None else ""
    key = (code, field, subject_key)
    if key in seen:
        return
    seen.add(key)
    result.issues.append(
        ActionPreconditionIssue(
            code=code,
            message=message[:240],
            field=field,
            subject_ref=subject_ref,
        )
    )


def _check_presence(
    ref: EntityRef,
    expected_location: EntityRef,
    states_by_key: dict[str, EntityState],
    add_issue,
    *,
    field: str,
) -> None:
    if ref.kind == "faction":
        return
    if ref.kind == "location":
        if ref != expected_location:
            add_issue(
                "location_target_mismatch",
                "A location target must match the action location.",
                field=field,
                subject_ref=ref,
            )
        return
    current_location = _location_for(ref, states_by_key)
    if current_location is None:
        add_issue(
            "not_present",
            "The entity has no authoritative presence at the requested location.",
            field=field,
            subject_ref=ref,
        )
    elif current_location != expected_location:
        add_issue(
            "wrong_location",
            "The entity is not present at the requested location.",
            field=field,
            subject_ref=ref,
        )


def _check_same_location(
    actor_ref: EntityRef,
    target_ref: EntityRef,
    states_by_key: dict[str, EntityState],
    add_issue,
) -> None:
    actor_location = _location_for(actor_ref, states_by_key)
    if target_ref.kind == "location":
        if actor_location is None or actor_location != target_ref:
            add_issue(
                "not_co_present",
                "The actor is not present at the target location.",
                field="target_refs",
                subject_ref=target_ref,
            )
        return
    target_location = _location_for(target_ref, states_by_key)
    if actor_location is None or target_location is None or actor_location != target_location:
        add_issue(
            "not_co_present",
            "The actor and target are not present at the same location.",
            field="target_refs",
            subject_ref=target_ref,
        )


def validate_action_preconditions(
    world: WorldDefinition,
    state: WorldState,
    request: ActionRequest,
    proposal: ActionProposal,
    policy: ActionPreconditionPolicy | None = None,
) -> ActionPreconditionResult:
    """Validate a typed proposal against authoritative world and save state.

    This is a read-only precondition service. It does not execute RulePackage
    conditions/costs/effects, apply StateDelta, create events, mutate WorldState,
    or replace NPC/group-specific settlement checks in StateEngine.
    """
    trusted_policy = policy or ActionPreconditionPolicy()
    result = ActionPreconditionResult(
        action_id=request.action_id,
        proposal_id=proposal.proposal_id,
    )
    seen_issues: set[tuple[str, str, str]] = set()

    def add_issue(
        code: str,
        message: str,
        *,
        field: str = "",
        subject_ref: EntityRef | None = None,
    ) -> None:
        _add_issue(
            result,
            seen_issues,
            code,
            message,
            field=field,
            subject_ref=subject_ref,
        )

    if state.schema_version != CURRENT_WORLD_STATE_SCHEMA_VERSION:
        add_issue(
            "unsupported_state_version",
            "Action preconditions require a migrated current WorldState snapshot.",
            field="schema_version",
        )
        return result

    if request.expected_turn_index != state.turn_index:
        add_issue(
            "stale_turn",
            "The action request was built for a different WorldState turn.",
            field="expected_turn_index",
        )
        return result

    try:
        proposal.validate_for_request(request)
    except ValueError as error:
        add_issue(
            "proposal_request_mismatch",
            str(error),
            field="proposal",
        )
        return result

    try:
        catalog = build_legacy_entity_catalog(world)
        presence = resolve_npc_presence(
            world,
            state.day_index,
            state.minute_of_day,
            state.npc_travel,
        )
        presence_by_id = {item.character_id: item for item in presence}
        entity_states = build_legacy_entity_states(world, state, presence_by_id)
    except (ValidationError, ValueError, TypeError) as error:
        add_issue(
            "invalid_world_context",
            f"The authoritative world/entity context is invalid: {str(error)[:160]}",
            field="world_state",
        )
        return result

    states_by_key = {item.ref.storage_key: item for item in entity_states}
    actor_ref = request.actor_ref
    actor_definition = catalog.get(actor_ref)
    if actor_definition is None:
        add_issue(
            "unknown_actor",
            "The trusted actor does not exist in the current world catalog.",
            field="actor_ref",
            subject_ref=actor_ref,
        )

    for field, refs in (
        ("target_refs", request.target_refs),
        ("participant_refs", request.participant_refs),
        ("proposal.target_refs", proposal.target_refs),
        ("proposal.participant_refs", proposal.participant_refs),
    ):
        for ref in refs:
            if catalog.get(ref) is None:
                add_issue(
                    "unknown_entity",
                    "An action reference does not exist in the current world catalog.",
                    field=field,
                    subject_ref=ref,
                )

    if request.location_ref is not None and catalog.get(request.location_ref) is None:
        add_issue(
            "unknown_location",
            "The trusted action location does not exist in the current world catalog.",
            field="location_ref",
            subject_ref=request.location_ref,
        )

    effective_location = proposal.location_ref or request.location_ref
    if effective_location is not None and catalog.get(effective_location) is None:
        add_issue(
            "unknown_location",
            "The proposed action location does not exist in the current world catalog.",
            field="location_ref",
            subject_ref=effective_location,
        )

    if actor_definition is None or any(
        issue.code in {"unknown_entity", "unknown_location"}
        for issue in result.issues
    ):
        return result

    protagonist_ids = _protagonist_ids(world)
    if request.requested_by == "player":
        if (
            actor_ref.kind != "character"
            or len(protagonist_ids) != 1
            or actor_ref.id != protagonist_ids[0]
        ):
            add_issue(
                "player_actor_mismatch",
                "A player action must use the unique protagonist character as actor.",
                field="actor_ref",
                subject_ref=actor_ref,
            )
    elif request.requested_by == "npc":
        if actor_ref.kind != "character" or actor_ref.id in protagonist_ids:
            add_issue(
                "npc_actor_mismatch",
                "An NPC action must use a non-protagonist character as actor.",
                field="actor_ref",
                subject_ref=actor_ref,
            )
    elif request.requested_by == "group":
        if actor_ref.kind != "faction":
            add_issue(
                "group_actor_mismatch",
                "A group action must use a faction/organization entity as actor.",
                field="actor_ref",
                subject_ref=actor_ref,
            )

    allowed_sources = {
        "rule": {"player", "system"},
        "plan_step": {"npc", "system"},
        "interaction": {"player", "npc", "system"},
        "group_operation": {"group", "system"},
    }
    payload_kind = proposal.payload.kind
    if request.requested_by not in allowed_sources[payload_kind]:
        add_issue(
            "action_source_mismatch",
            "The trusted request source is not authorized for this payload type.",
            field="requested_by",
            subject_ref=actor_ref,
        )

    if trusted_policy.required_permissions:
        grants = set(
            trusted_policy.permission_grants_by_entity.get(actor_ref.storage_key, [])
        )
        for permission in trusted_policy.required_permissions:
            if permission not in grants:
                add_issue(
                    "permission_denied",
                    f"The actor lacks required permission '{permission}'.",
                    field="permissions",
                    subject_ref=actor_ref,
                )

    if isinstance(proposal.payload, GroupOperationActionPayload):
        _validate_group_operation(
            world,
            state,
            request,
            proposal,
            catalog,
            add_issue,
        )
    elif isinstance(proposal.payload, PlanStepActionPayload):
        _validate_npc_plan_step(
            world,
            state,
            request,
            proposal,
            catalog,
            states_by_key,
            add_issue,
        )
    elif isinstance(proposal.payload, InteractionActionPayload):
        _validate_interaction(
            request,
            proposal,
            effective_location,
            add_issue,
        )

    events_by_id: dict[str, WorldEventRecord] = {}
    duplicate_event_ids: set[str] = set()
    for event in state.events:
        if event.id in events_by_id:
            duplicate_event_ids.add(event.id)
        else:
            events_by_id[event.id] = event
    for event_id in sorted(duplicate_event_ids):
        add_issue(
            "duplicate_world_event_id",
            "The authoritative WorldState contains duplicate event IDs.",
            field="events",
        )

    requires_evidence = isinstance(
        proposal.payload, (PlanStepActionPayload, GroupOperationActionPayload)
    )
    if requires_evidence and not request.evidence_event_ids:
        add_issue(
            "missing_evidence",
            "This action type requires at least one trusted evidence event.",
            field="evidence_event_ids",
            subject_ref=actor_ref,
        )

    shared_evidence = (
        trusted_policy.require_shared_evidence
        if trusted_policy.require_shared_evidence is not None
        else proposal.action_kind == "npc.interaction"
    )
    evidence_subjects: list[EntityRef]
    if actor_ref.kind == "faction":
        evidence_subjects = list(proposal.participant_refs)
    elif request.requested_by == "system":
        evidence_subjects = []
    else:
        evidence_subjects = [actor_ref]

    for event_id in request.evidence_event_ids:
        event = events_by_id.get(event_id)
        if event is None:
            add_issue(
                "unknown_evidence",
                "An evidence event does not exist in the authoritative WorldState.",
                field="evidence_event_ids",
                subject_ref=actor_ref,
            )
            continue
        if event.turn_index > request.expected_turn_index or event.turn_index > state.turn_index:
            add_issue(
                "future_evidence",
                "An action cannot cite an event from a future turn.",
                field="evidence_event_ids",
                subject_ref=actor_ref,
            )
            continue

        for subject in evidence_subjects:
            if not _entity_knows_event(
                subject, event_id, event, catalog, states_by_key
            ):
                add_issue(
                    "evidence_not_known",
                    "An acting character does not know the cited evidence event.",
                    field="evidence_event_ids",
                    subject_ref=subject,
                )

        if shared_evidence:
            shared_subjects = [
                *proposal.participant_refs,
                *proposal.target_refs,
            ]
            for subject in shared_subjects:
                if subject == actor_ref:
                    continue
                if not _entity_knows_event(
                    subject, event_id, event, catalog, states_by_key
                ):
                    add_issue(
                        "shared_evidence_not_known",
                        "A required interaction participant does not know the cited evidence event.",
                        field="evidence_event_ids",
                        subject_ref=subject,
                    )

    if effective_location is not None:
        if actor_ref.kind not in {"faction", "location"}:
            _check_presence(
                actor_ref,
                effective_location,
                states_by_key,
                add_issue,
                field="actor_ref",
            )
        for participant in proposal.participant_refs:
            _check_presence(
                participant,
                effective_location,
                states_by_key,
                add_issue,
                field="participant_refs",
            )

    target_presence_required = (
        trusted_policy.require_target_presence
        if trusted_policy.require_target_presence is not None
        else isinstance(proposal.payload, InteractionActionPayload)
    )
    if isinstance(proposal.payload, GroupOperationActionPayload) and effective_location is not None:
        target_presence_required = True
    if isinstance(proposal.payload, PlanStepActionPayload) and proposal.target_refs:
        target_presence_required = True

    if target_presence_required and effective_location is not None:
        for target in proposal.target_refs:
            _check_presence(
                target,
                effective_location,
                states_by_key,
                add_issue,
                field="target_refs",
            )

    if isinstance(proposal.payload, RuleActionPayload):
        _validate_rule_action(
            world,
            request,
            proposal,
            effective_location,
            states_by_key,
            add_issue,
        )

    if isinstance(proposal.payload, InteractionActionPayload):
        if effective_location is None:
            add_issue(
                "missing_location",
                "An interaction requires a trusted action location.",
                field="location_ref",
            )
        elif proposal.action_kind == "npc.interaction":
            for target in proposal.target_refs:
                _check_presence(
                    target,
                    effective_location,
                    states_by_key,
                    add_issue,
                    field="target_refs",
                )

    return result


def _validate_rule_action(
    world: WorldDefinition,
    request: ActionRequest,
    proposal: ActionProposal,
    effective_location: EntityRef | None,
    states_by_key: dict[str, EntityState],
    add_issue,
) -> None:
    payload = proposal.payload
    assert isinstance(payload, RuleActionPayload)

    try:
        package = RulePackage.model_validate(world.world_bible.mechanics or {})
    except (ValidationError, ValueError, TypeError):
        add_issue(
            "invalid_rule_package",
            "The current world's RulePackage is invalid or unavailable.",
            field="rule_version",
        )
        return

    if request.rule_version is not None and request.rule_version != package.version:
        add_issue(
            "rule_version_mismatch",
            "The action request was built against a different RulePackage version.",
            field="rule_version",
        )

    rule = package.actions.get(payload.rule_id)
    if rule is None:
        add_issue(
            "unknown_rule",
            "The requested rule does not exist in the current RulePackage.",
            field="payload.rule_id",
        )
        return

    if request.participant_refs or proposal.participant_refs:
        add_issue(
            "unexpected_participants",
            "RulePackage v1 actions bind only an actor and an optional single target.",
            field="participant_refs",
        )

    target_count = len(proposal.target_refs)
    if rule.requires_target and target_count != 1:
        add_issue(
            "target_required" if target_count == 0 else "target_count_invalid",
            "This rule requires exactly one target.",
            field="target_refs",
        )
    elif not rule.requires_target and target_count:
        add_issue(
            "unexpected_target",
            "This rule does not accept a target.",
            field="target_refs",
        )

    if rule.distinct_target and proposal.target_refs:
        if proposal.target_refs[0] == request.actor_ref:
            add_issue(
                "self_target",
                "This rule requires a target distinct from its actor.",
                field="target_refs",
                subject_ref=proposal.target_refs[0],
            )

    if rule.same_location and proposal.target_refs:
        target = proposal.target_refs[0]
        if effective_location is None:
            _check_same_location(
                request.actor_ref,
                target,
                states_by_key,
                add_issue,
            )
        else:
            _check_presence(
                target,
                effective_location,
                states_by_key,
                add_issue,
                field="target_refs",
            )


def _validate_interaction(
    request: ActionRequest,
    proposal: ActionProposal,
    effective_location: EntityRef | None,
    add_issue,
) -> None:
    if proposal.action_kind == "npc.interaction":
        if request.actor_ref.kind != "character":
            add_issue(
                "interaction_actor_kind",
                "Legacy NPC interactions require a character actor.",
                field="actor_ref",
                subject_ref=request.actor_ref,
            )
        if len(proposal.target_refs) != 1 or proposal.target_refs[0].kind != "character":
            add_issue(
                "interaction_target_invalid",
                "Legacy NPC interactions require exactly one character target.",
                field="target_refs",
            )
        if proposal.participant_refs:
            add_issue(
                "unexpected_participants",
                "Legacy NPC interactions express the other character as a target, not an extra participant.",
                field="participant_refs",
            )
    elif not proposal.target_refs:
        add_issue(
            "interaction_target_required",
            "An interaction requires at least one target.",
            field="target_refs",
        )

    if effective_location is None:
        add_issue(
            "missing_location",
            "An interaction requires a trusted action location.",
            field="location_ref",
        )


def _validate_npc_plan_step(
    world: WorldDefinition,
    state: WorldState,
    request: ActionRequest,
    proposal: ActionProposal,
    catalog: EntityCatalog,
    states_by_key: dict[str, EntityState],
    add_issue,
) -> None:
    payload = proposal.payload
    assert isinstance(payload, PlanStepActionPayload)

    if request.actor_ref.kind != "character":
        add_issue(
            "npc_plan_actor_kind",
            "NPC plan steps require a character actor.",
            field="actor_ref",
            subject_ref=request.actor_ref,
        )
        return
    if proposal.participant_refs:
        add_issue(
            "unexpected_participants",
            "NPC plan steps cannot introduce extra participants.",
            field="participant_refs",
        )

    plan = next(
        (item for item in state.npc_plans if item.id == payload.plan_id),
        None,
    )
    if plan is None:
        add_issue(
            "npc_plan_missing",
            "The referenced NPC plan does not exist.",
            field="payload.plan_id",
        )
        return
    if plan.character_id != request.actor_ref.id:
        add_issue(
            "npc_plan_owner_mismatch",
            "The action actor does not own the referenced NPC plan.",
            field="payload.plan_id",
            subject_ref=request.actor_ref,
        )
    if plan.status != "active":
        add_issue(
            "npc_plan_not_active",
            "Only an active NPC plan can execute a step.",
            field="payload.plan_id",
        )

    step = next((item for item in plan.steps if item.id == payload.step_id), None)
    if step is None:
        add_issue(
            "npc_plan_step_missing",
            "The referenced step does not exist in the NPC plan.",
            field="payload.step_id",
        )
        return
    if step.action_type != payload.operation_kind:
        add_issue(
            "npc_plan_step_type_mismatch",
            "The proposed operation type does not match the stored plan step.",
            field="payload.operation_kind",
        )
    if step.status in {"completed", "cancelled"}:
        add_issue(
            "npc_plan_step_closed",
            "A completed or cancelled plan step cannot execute again.",
            field="payload.step_id",
        )

    steps_by_id = {item.id: item for item in plan.steps}
    for dependency_id in step.depends_on_step_ids:
        dependency = steps_by_id.get(dependency_id)
        if dependency is None or dependency.status != "completed":
            add_issue(
                "npc_plan_dependency_incomplete",
                "Every dependent plan step must be completed before this step can execute.",
                field="payload.step_id",
            )
            break

    status = _parameter_value(payload, "status", "in_progress")
    progress = _parameter_value(payload, "progress", 0)
    travel_minutes = _parameter_value(payload, "travel_minutes", 60)
    if type(status) is not str or status not in _NPC_ACTION_STATUSES:
        add_issue(
            "npc_plan_status_invalid",
            "The proposed NPC plan status is invalid.",
            field="payload.parameters.status",
        )
    if type(progress) is not int or not 0 <= progress <= 100:
        add_issue(
            "npc_plan_progress_invalid",
            "NPC plan progress must be an integer from 0 to 100.",
            field="payload.parameters.progress",
        )
    elif progress < step.progress:
        add_issue(
            "npc_plan_progress_regression",
            "NPC plan step progress cannot move backwards.",
            field="payload.parameters.progress",
        )
    if type(status) is str and type(progress) is int:
        if status == "completed" and progress != 100:
            add_issue(
                "npc_plan_completion_incomplete",
                "A completed NPC plan step must have 100 percent progress.",
                field="payload.parameters.progress",
            )
        if progress == 100 and status != "completed":
            add_issue(
                "npc_plan_completion_status_mismatch",
                "A plan step at 100 percent must be marked completed.",
                field="payload.parameters.status",
            )

    actor_location = _location_for(request.actor_ref, states_by_key)
    if actor_location is None:
        add_issue(
            "npc_actor_not_present",
            "An NPC must have an authoritative current location before executing a plan step.",
            field="actor_ref",
            subject_ref=request.actor_ref,
        )

    if step.action_type == "travel":
        if status != "in_progress" or progress != 0:
            add_issue(
                "npc_travel_status_invalid",
                "A travel step can only start as in_progress with zero progress.",
                field="payload.parameters",
            )
        if type(travel_minutes) is not int or not 15 <= travel_minutes <= 360:
            add_issue(
                "npc_travel_duration_invalid",
                "Travel duration must be an integer from 15 to 360 minutes.",
                field="payload.parameters.travel_minutes",
            )
        destination_id = step.location_id
        destination_ref = (
            EntityRef(kind="location", id=destination_id)
            if destination_id
            else None
        )
        if destination_ref is None or catalog.get(destination_ref) is None:
            add_issue(
                "npc_travel_destination_invalid",
                "A travel step requires a valid destination location.",
                field="payload.step_id",
                subject_ref=destination_ref,
            )
        elif actor_location == destination_ref:
            add_issue(
                "npc_already_at_destination",
                "The NPC is already at the plan step destination.",
                field="payload.step_id",
                subject_ref=destination_ref,
            )

        if proposal.target_refs:
            add_issue(
                "npc_travel_unexpected_target",
                "A travel step uses its stored destination, not a model-selected target.",
                field="target_refs",
            )
        if request.location_ref is not None and actor_location != request.location_ref:
            add_issue(
                "npc_travel_origin_mismatch",
                "The trusted travel location must match the NPC's current origin.",
                field="location_ref",
                subject_ref=request.location_ref,
            )

        now_absolute = (state.day_index - 1) * 1440 + state.minute_of_day
        if any(
            travel.character_id == request.actor_ref.id
            and travel.status == "traveling"
            and travel.departure_absolute_minute <= now_absolute < travel.arrival_absolute_minute
            for travel in state.npc_travel
        ):
            add_issue(
                "npc_already_traveling",
                "An NPC already in transit cannot start another journey.",
                field="actor_ref",
                subject_ref=request.actor_ref,
            )
    else:
        expected_targets = (
            [EntityRef(kind="character", id=step.target_character_id)]
            if step.target_character_id
            else []
        )
        if proposal.target_refs != expected_targets:
            add_issue(
                "npc_plan_target_mismatch",
                "The proposal targets must match the target stored on the plan step.",
                field="target_refs",
            )
        if step.location_id:
            expected_location = EntityRef(kind="location", id=step.location_id)
            if request.location_ref != expected_location:
                add_issue(
                    "npc_plan_location_mismatch",
                    "The trusted action location must match the plan step location.",
                    field="location_ref",
                    subject_ref=expected_location,
                )
            if actor_location != expected_location:
                add_issue(
                    "npc_plan_actor_not_at_step_location",
                    "The NPC must be at the plan step location before executing it.",
                    field="actor_ref",
                    subject_ref=request.actor_ref,
                )
        elif proposal.target_refs and actor_location is not None:
            _check_same_location(
                request.actor_ref,
                proposal.target_refs[0],
                states_by_key,
                add_issue,
            )


def _validate_group_operation(
    world: WorldDefinition,
    state: WorldState,
    request: ActionRequest,
    proposal: ActionProposal,
    catalog: EntityCatalog,
    add_issue,
) -> None:
    payload = proposal.payload
    assert isinstance(payload, GroupOperationActionPayload)

    if request.actor_ref.kind != "faction":
        add_issue(
            "group_actor_kind",
            "A group operation requires a faction/organization actor.",
            field="actor_ref",
            subject_ref=request.actor_ref,
        )
        return

    faction = next(
        (
            item for item in world.world_bible.factions
            if item.id == request.actor_ref.id
        ),
        None,
    )
    if faction is None:
        add_issue(
            "group_actor_missing",
            "The acting organization is not defined in WorldBible.",
            field="actor_ref",
            subject_ref=request.actor_ref,
        )
        return

    members = {
        character.id
        for character in world.world_bible.characters
        if request.actor_ref.id in character.faction_ids
    }
    if not proposal.participant_refs:
        add_issue(
            "group_representative_required",
            "A group operation requires at least one named member representative.",
            field="participant_refs",
        )
    for participant in proposal.participant_refs:
        if participant.kind != "character" or participant.id not in members:
            add_issue(
                "group_member_required",
                "Every group representative must be a character member of the acting organization.",
                field="participant_refs",
                subject_ref=participant,
            )

    target_factions = [
        ref for ref in proposal.target_refs if ref.kind == "faction"
    ]
    target_characters = [
        ref for ref in proposal.target_refs if ref.kind == "character"
    ]
    if len(target_factions) > 1:
        add_issue(
            "group_target_faction_count",
            "A legacy group operation supports at most one target organization.",
            field="target_refs",
        )
    target_faction_id = target_factions[0].id if target_factions else None
    if target_faction_id == request.actor_ref.id:
        add_issue(
            "group_self_target",
            "An organization cannot target itself as an external group.",
            field="target_refs",
            subject_ref=target_factions[0],
        )
    if payload.operation_kind in _GROUP_ACTIONS_REQUIRING_TARGET and not target_faction_id:
        add_issue(
            "group_target_required",
            "This group operation requires a target organization.",
            field="target_refs",
        )
    if target_characters and not target_faction_id:
        add_issue(
            "group_target_membership_context_missing",
            "Target characters require an explicitly identified target organization.",
            field="target_refs",
        )

    if target_faction_id:
        target_members = {
            character.id
            for character in world.world_bible.characters
            if target_faction_id in character.faction_ids
        }
        for target in target_characters:
            if target.id not in target_members:
                add_issue(
                    "group_target_member_required",
                    "Every target character must belong to the selected target organization.",
                    field="target_refs",
                    subject_ref=target,
                )
        if catalog.get(EntityRef(kind="faction", id=target_faction_id)) is None:
            add_issue(
                "group_target_missing",
                "The target organization is not defined in the current world.",
                field="target_refs",
                subject_ref=EntityRef(kind="faction", id=target_faction_id),
            )
