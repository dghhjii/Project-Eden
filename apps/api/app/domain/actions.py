from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr, model_validator

from app.domain.entities import DomainModel, EntityRef

_ACTION_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$")
_ACTION_KIND_PATTERN = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
_RULE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_PARAMETER_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_EVENT_ID_MAX_LENGTH = 96
_MAX_ACTION_PARAMETERS = 32

ActionParameterValue = StrictBool | StrictInt | StrictFloat | StrictStr | EntityRef


def _validate_identifier(value: str, pattern: re.Pattern[str], label: str) -> None:
    if not pattern.fullmatch(value):
        raise ValueError(f"{label} must be a lowercase or stable ASCII identifier")


def _validate_parameter_list(parameters: list[ActionParameter]) -> None:
    keys = [parameter.key for parameter in parameters]
    if len(keys) != len(set(keys)):
        raise ValueError("action parameter keys must be unique")


def _validate_resource_delta_list(deltas: list[ActionResourceDelta]) -> None:
    keys = [delta.resource_key for delta in deltas]
    if len(keys) != len(set(keys)):
        raise ValueError("resource delta keys must be unique")


def _validate_location_ref(location_ref: EntityRef | None) -> None:
    if location_ref is not None and location_ref.kind != "location":
        raise ValueError("location_ref must reference a location entity")


def _validate_distinct_roles(
    actor_ref: EntityRef,
    target_refs: list[EntityRef],
    participant_refs: list[EntityRef],
    *,
    allow_actor_target: bool = False,
) -> None:
    # Targets and additional participants are always distinct. The actor can
    # occupy the target role only for a versioned player request; the proposal
    # binding layer still requires a trusted payload-specific policy.
    target_keys = [item.storage_key for item in target_refs]
    participant_keys = [item.storage_key for item in participant_refs]
    if (
        len(target_keys + participant_keys) != len(set(target_keys + participant_keys))
        or actor_ref.storage_key in participant_keys
        or (not allow_actor_target and actor_ref.storage_key in target_keys)
    ):
        raise ValueError("actor, targets, and additional participants must be distinct")


def _validate_proposal_roles(
    target_refs: list[EntityRef],
    participant_refs: list[EntityRef],
) -> None:
    keys = [
        *(item.storage_key for item in target_refs),
        *(item.storage_key for item in participant_refs),
    ]
    if len(keys) != len(set(keys)):
        raise ValueError("targets and additional participants must be distinct")


class ActionParameter(DomainModel):
    """One bounded, typed parameter; arbitrary nested JSON is not accepted."""

    key: StrictStr = Field(min_length=1, max_length=64)
    value: ActionParameterValue

    @model_validator(mode="after")
    def validate_parameter(self) -> ActionParameter:
        _validate_identifier(self.key, _PARAMETER_KEY_PATTERN, "parameter key")
        if type(self.value) is float and not math.isfinite(self.value):
            raise ValueError("floating-point action parameters must be finite")
        if type(self.value) is str and (
            not self.value.strip() or len(self.value) > 256
        ):
            raise ValueError("string action parameters must contain 1 to 256 characters")
        return self


class RuleActionPayload(DomainModel):
    """Payload for a world-configured RulePackage action."""

    kind: Literal["rule"] = "rule"
    rule_id: StrictStr = Field(min_length=1, max_length=64)
    parameters: list[ActionParameter] = Field(
        default_factory=list, max_length=_MAX_ACTION_PARAMETERS
    )

    @model_validator(mode="after")
    def validate_payload(self) -> RuleActionPayload:
        _validate_identifier(self.rule_id, _RULE_ID_PATTERN, "rule_id")
        _validate_parameter_list(self.parameters)
        return self


@dataclass(frozen=True, slots=True)
class ActionValidationPolicy:
    """Trusted, non-serialized policy derived by the backend from world rules.

    This type is deliberately not part of ActionRequest / ActionProposal wire
    data. A self-target exception is bound to one validated RulePackage version
    and one rule ID; it cannot be declared by a model proposal or browser input.
    """

    rule_package_version: int | None = None
    self_target_rule_id: str | None = None

    def allows_self_target(
        self,
        request: ActionRequest,
        proposal: ActionProposal,
    ) -> bool:
        return (
            self.rule_package_version is not None
            and request.requested_by == "player"
            and request.actor_ref.kind == "character"
            and request.rule_version == self.rule_package_version
            and self.self_target_rule_id is not None
            and proposal.action_kind == "player.rule"
            and isinstance(proposal.payload, RuleActionPayload)
            and proposal.payload.rule_id == self.self_target_rule_id
        )


class InteractionActionPayload(DomainModel):
    """Payload for a social or object interaction without fixed genre semantics."""

    kind: Literal["interaction"] = "interaction"
    interaction_kind: StrictStr = Field(min_length=1, max_length=64)
    summary: StrictStr = Field(min_length=1, max_length=500)
    # Proposed causal subset, not authority; validate against trusted request evidence.
    caused_by_event_ids: list[StrictStr] = Field(default_factory=list, max_length=8)
    parameters: list[ActionParameter] = Field(
        default_factory=list, max_length=_MAX_ACTION_PARAMETERS
    )

    @model_validator(mode="after")
    def validate_payload(self) -> InteractionActionPayload:
        _validate_identifier(
            self.interaction_kind, _PARAMETER_KEY_PATTERN, "interaction_kind"
        )
        if not self.summary.strip():
            raise ValueError("interaction summary cannot be blank")
        if any(not event_id.strip() or event_id != event_id.strip() or len(event_id) > _EVENT_ID_MAX_LENGTH
               for event_id in self.caused_by_event_ids):
            raise ValueError("interaction cause IDs must be nonblank, trimmed and at most 96 characters")
        if len(set(self.caused_by_event_ids)) != len(self.caused_by_event_ids):
            raise ValueError("interaction cause IDs must be unique")
        _validate_parameter_list(self.parameters)
        return self


class PlanStepActionPayload(DomainModel):
    """Payload for advancing one step in an entity's existing plan."""

    kind: Literal["plan_step"] = "plan_step"
    plan_id: StrictStr = Field(min_length=1, max_length=96)
    step_id: StrictStr = Field(min_length=1, max_length=96)
    operation_kind: StrictStr = Field(min_length=1, max_length=64)
    parameters: list[ActionParameter] = Field(
        default_factory=list, max_length=_MAX_ACTION_PARAMETERS
    )

    @model_validator(mode="after")
    def validate_payload(self) -> PlanStepActionPayload:
        _validate_identifier(self.operation_kind, _PARAMETER_KEY_PATTERN, "operation_kind")
        if not self.plan_id.strip() or not self.step_id.strip():
            raise ValueError("plan_id and step_id cannot be blank")
        _validate_parameter_list(self.parameters)
        return self


class ActionResourceDelta(DomainModel):
    """A typed resource change proposed by a group operation, not an applied fact."""

    resource_key: StrictStr = Field(min_length=1, max_length=80)
    amount: StrictInt

    @model_validator(mode="after")
    def validate_resource_delta(self) -> ActionResourceDelta:
        if not self.resource_key.strip() or self.resource_key != self.resource_key.strip():
            raise ValueError("resource delta key must be non-blank and trimmed")
        return self


class GroupOperationActionPayload(DomainModel):
    """Payload for a bounded operation initiated by a group entity."""

    kind: Literal["group_operation"] = "group_operation"
    operation_kind: StrictStr = Field(min_length=1, max_length=64)
    summary: StrictStr = Field(min_length=1, max_length=500)
    parameters: list[ActionParameter] = Field(
        default_factory=list, max_length=_MAX_ACTION_PARAMETERS
    )
    resource_deltas: list[ActionResourceDelta] = Field(default_factory=list, max_length=8)
    target_resource_deltas: list[ActionResourceDelta] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def validate_payload(self) -> GroupOperationActionPayload:
        _validate_identifier(self.operation_kind, _PARAMETER_KEY_PATTERN, "operation_kind")
        if not self.summary.strip():
            raise ValueError("group operation summary cannot be blank")
        _validate_parameter_list(self.parameters)
        _validate_resource_delta_list(self.resource_deltas)
        _validate_resource_delta_list(self.target_resource_deltas)
        return self


class OpportunityOpenPayload(DomainModel):
    """A local, snapshot-bound system proposal; never a StateDelta field."""

    kind: Literal["opportunity_open"] = "opportunity_open"
    opportunity_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
    base_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")


class OpportunityNpcClaimPayload(DomainModel):
    """Backend local NPC claim, never a player rule or StateDelta field."""
    kind: Literal["opportunity_npc_claim"] = "opportunity_npc_claim"
    opportunity_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
    opening_event_id: StrictStr = Field(min_length=1, max_length=96)
    base_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")


class ResourceGrantPayload(DomainModel):
    """Snapshot-bound system-only one-shot effect; not a model StateDelta field."""

    kind: Literal["resource_grant"] = "resource_grant"
    grant_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
    base_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    config_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")


class ExternalPairPayload(DomainModel):
    """Exactly one authored opportunity plus one bounded grant, not an effect list."""
    kind: Literal["external_pair"] = "external_pair"
    opportunity_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
    grant_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
    base_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    config_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    mechanism_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")


class ConstraintSchedulePayload(DomainModel):
    """Reviewed N05 operation or deterministic pending-instance transition."""
    kind: Literal["constraint_schedule"] = "constraint_schedule"
    definition_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
    operation: Literal["apply", "remove", "schedule", "cancel", "reschedule", "condition_watch"]
    stage: Literal["accept", "fire", "expire"]
    source_event_id: StrictStr | None = Field(default=None, min_length=1, max_length=96)
    base_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    config_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")


class EnvironmentTaskPayload(DomainModel):
    """Snapshot-bound reviewed N04 operation, never a model delta field."""
    kind: Literal["environment_task"] = "environment_task"
    definition_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
    operation: Literal["location_state_change", "modifier_apply", "modifier_remove",
                       "opportunity_close", "task_introduce", "objective_change"]
    source_event_id: StrictStr = Field(min_length=1, max_length=96)
    base_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    config_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")


class SocialInformationPayload(DomainModel):
    """Exact NPL2-N03 consequence of an already accepted actor-owned action."""
    kind: Literal["social_information"] = "social_information"
    definition_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$")
    family: Literal["social", "information"]
    operation: Literal[
        "relationship_change", "membership_change", "authority_change",
        "introduce", "reveal", "transmit",
    ]
    source_event_id: StrictStr = Field(min_length=1, max_length=96)
    base_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    config_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")


class EntityLifecyclePayload(DomainModel):
    """Reviewed finite extension-item lifecycle; not a model StateDelta."""
    kind: Literal["entity_lifecycle"] = "entity_lifecycle"
    entity_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
    operation: Literal["introduce", "state_change", "depart"]
    base_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    config_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")


ActionPayload = Annotated[
    RuleActionPayload
    | InteractionActionPayload
    | PlanStepActionPayload
    | GroupOperationActionPayload
    | OpportunityOpenPayload
    | OpportunityNpcClaimPayload
    | ResourceGrantPayload
    | ExternalPairPayload
    | EntityLifecyclePayload
    | SocialInformationPayload
    | EnvironmentTaskPayload
    | ConstraintSchedulePayload,
    Field(discriminator="kind"),
]


class ActionRequest(DomainModel):
    """Trusted action context assembled by the application layer.

    The actor, evidence, current location, and expected turn must be derived from
    authoritative session state. Target and participant references remain subject
    to validation; this request is not itself an accepted world-state change.
    """

    action_id: StrictStr = Field(min_length=1, max_length=96)
    intent: StrictStr = Field(min_length=1, max_length=1_000)
    actor_ref: EntityRef
    target_refs: list[EntityRef] = Field(default_factory=list, max_length=8)
    participant_refs: list[EntityRef] = Field(default_factory=list, max_length=12)
    location_ref: EntityRef | None = None
    requested_by: Literal["player", "npc", "group", "system"]
    evidence_event_ids: list[StrictStr] = Field(default_factory=list, max_length=16)
    expected_turn_index: StrictInt = Field(ge=0)
    rule_version: StrictInt | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_request(self) -> ActionRequest:
        _validate_identifier(self.action_id, _ACTION_ID_PATTERN, "action_id")
        if not self.intent.strip():
            raise ValueError("action intent cannot be blank")
        _validate_location_ref(self.location_ref)
        _validate_distinct_roles(
            self.actor_ref,
            self.target_refs,
            self.participant_refs,
            allow_actor_target=(self.requested_by == "player" and self.rule_version is not None),
        )

        for event_id in self.evidence_event_ids:
            if not event_id.strip() or len(event_id) > _EVENT_ID_MAX_LENGTH:
                raise ValueError("evidence event IDs must contain 1 to 96 characters")
        if len(self.evidence_event_ids) != len(set(self.evidence_event_ids)):
            raise ValueError("evidence event IDs must be unique")
        return self


class ActionDecisionMetadata(DomainModel):
    """Non-diegetic routing metadata; never a world-state fact."""

    source: Literal["local_rule", "decision_model", "legacy_adapter"] | None = None
    confidence: StrictInt | StrictFloat | None = Field(default=None, ge=0.0, le=1.0)
    route_reason: StrictStr = Field(default="", max_length=240)

    @model_validator(mode="after")
    def validate_confidence(self) -> ActionDecisionMetadata:
        if type(self.confidence) is float and not math.isfinite(self.confidence):
            raise ValueError("decision confidence must be finite")
        return self


class ActionProposal(DomainModel):
    """Untrusted structured candidate returned by a decision layer.

    Actor identity, evidence ownership, request source, expected turn, and rule
    version are deliberately absent. The application layer must bind those from
    ActionRequest and validate every proposed reference before execution. Decision metadata
    is diagnostic only and must be normalized by the trusted runtime.
    """

    proposal_id: StrictStr = Field(min_length=1, max_length=96)
    action_id: StrictStr = Field(min_length=1, max_length=96)
    action_kind: StrictStr = Field(min_length=1, max_length=64)
    target_refs: list[EntityRef] = Field(default_factory=list, max_length=8)
    participant_refs: list[EntityRef] = Field(default_factory=list, max_length=12)
    location_ref: EntityRef | None = None
    payload: ActionPayload
    rationale: StrictStr = Field(default="", max_length=500)
    decision_metadata: ActionDecisionMetadata = Field(default_factory=ActionDecisionMetadata)

    @model_validator(mode="after")
    def validate_proposal(self) -> ActionProposal:
        _validate_identifier(self.proposal_id, _ACTION_ID_PATTERN, "proposal_id")
        _validate_identifier(self.action_id, _ACTION_ID_PATTERN, "action_id")
        _validate_identifier(self.action_kind, _ACTION_KIND_PATTERN, "action_kind")
        _validate_location_ref(self.location_ref)
        _validate_proposal_roles(self.target_refs, self.participant_refs)
        return self

    def validate_for_request(
        self,
        request: ActionRequest,
        *,
        policy: ActionValidationPolicy | None = None,
    ) -> ActionProposal:
        """Bind a proposal to trusted context and an optional backend policy."""
        return self._validate_for_request(request, policy=policy)

    def validate_candidate_for_request(
        self,
        request: ActionRequest,
    ) -> ActionProposal:
        """Validate adapter binding for a candidate; this does not authorize it.

        The only structural exception is a versioned player RulePackage
        self-target candidate. The shared precondition validator must still
        resolve the real RulePackage and supply its exact backend policy.
        """
        return self._validate_for_request(
            request,
            allow_self_target_candidate=True,
        )

    def _validate_for_request(
        self,
        request: ActionRequest,
        *,
        policy: ActionValidationPolicy | None = None,
        allow_self_target_candidate: bool = False,
    ) -> ActionProposal:
        if self.action_id != request.action_id:
            raise ValueError("action proposal does not match the request action_id")
        actor_key = request.actor_ref.storage_key
        proposed_target_keys = {item.storage_key for item in self.target_refs}
        proposed_participant_keys = {item.storage_key for item in self.participant_refs}
        actor_is_target = actor_key in proposed_target_keys
        actor_is_participant = actor_key in proposed_participant_keys
        self_target_authorized = (
            policy is not None and policy.allows_self_target(request, self)
        )
        self_target_candidate = (
            allow_self_target_candidate
            and request.requested_by == "player"
            and request.actor_ref.kind == "character"
            and request.rule_version is not None
            and self.action_kind == "player.rule"
            and isinstance(self.payload, RuleActionPayload)
        )
        if actor_is_participant or (
            actor_is_target
            and not self_target_authorized
            and not self_target_candidate
        ):
            raise ValueError("an action proposal cannot reassign the trusted actor")

        allowed_target_keys = {item.storage_key for item in request.target_refs}
        allowed_participant_keys = {item.storage_key for item in request.participant_refs}
        if not proposed_target_keys.issubset(allowed_target_keys):
            raise ValueError("an action proposal cannot introduce an unrequested target")
        if not proposed_participant_keys.issubset(allowed_participant_keys):
            raise ValueError("an action proposal cannot introduce an unrequested participant")
        if self.location_ref is not None and self.location_ref != request.location_ref:
            raise ValueError("an action proposal cannot introduce an unrequested location")
        return self
