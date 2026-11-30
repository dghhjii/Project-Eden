"""Typed action execution over private WorldState candidate snapshots.

The executor is deliberately in-memory only. It dispatches by the typed payload
kind and does not persist, create accepted events, or advance authoritative time.
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping

from pydantic import ValidationError

from app.compat.legacy_entities import build_legacy_entity_states
from app.domain.action_results import (
    ActionExecutionContext,
    ActionExecutionResult,
    ActionHandler,
    ActionPreconditionResult,
)
from app.domain.actions import ActionProposal, ActionRequest, RuleActionPayload
from app.domain.entities import EntityRef
from app.schemas import NPCPresenceRecord, WorldDefinition, WorldState
from app.services.rule_engine import (
    EntityState as MechanicsEntityState,
    MechanicsState,
    RuleActionRequest,
    RuleError,
    RulePackage,
    execute_action,
)


_RULE_PAYLOAD_KIND = "rule"
_RULE_ACTION_KIND = "player.rule"


def _validate_correlation(
    request: ActionRequest,
    proposal: ActionProposal,
    precondition_result: ActionPreconditionResult,
) -> None:
    """Reject cross-request results before dispatching any handler."""
    if request.action_id != proposal.action_id:
        raise ValueError("proposal action_id does not match trusted request")
    if precondition_result.action_id != request.action_id:
        raise ValueError("precondition result action_id does not match trusted request")
    if precondition_result.proposal_id != proposal.proposal_id:
        raise ValueError("precondition result proposal_id does not match proposal")


def _blocked_result(
    context: ActionExecutionContext,
    request: ActionRequest,
    proposal: ActionProposal,
    precondition_result: ActionPreconditionResult,
    reason_code: str,
    warnings: tuple[str, ...] = (),
) -> ActionExecutionResult:
    return ActionExecutionResult(
        action_id=request.action_id,
        proposal_id=proposal.proposal_id,
        precondition_result=precondition_result,
        status="blocked",
        outcome=None,
        reason_code=reason_code,
        warnings=warnings[:32],
        consumed_minutes=0,
        candidate_state=context.state.model_copy(deep=True),
    )


def _initialize_rule_attributes(
    state: WorldState,
    world: WorldDefinition,
    package: RulePackage,
) -> tuple[str, ...]:
    """Preserve the legacy StateEngine initialization / sanitization contract."""
    warnings: list[str] = []
    valid_entities = {
        *(
            EntityRef(kind="character", id=item.id).storage_key
            for item in world.world_bible.characters
        ),
        *(
            EntityRef(kind="faction", id=item.id).storage_key
            for item in world.world_bible.factions
        ),
    }
    retained: dict[str, dict[str, int | bool | str]] = {}
    for entity_id in sorted(valid_entities):
        current = state.entity_attributes.get(entity_id, {})
        values: dict[str, int | bool | str] = {}
        for attribute_id, spec in package.attributes.items():
            value = current.get(attribute_id, spec.default)
            try:
                spec.check(value)
            except RuleError:
                value = spec.default
                warnings.append(
                    f"实体 {entity_id} 的属性 {attribute_id} 无效，已恢复默认值。"
                )
            values[attribute_id] = value
        if values:
            retained[entity_id] = values
    state.entity_attributes = retained
    return tuple(warnings[:20])


def _build_mechanics_state(
    world: WorldDefinition,
    state: WorldState,
    presence_by_id: Mapping[str, NPCPresenceRecord] | None,
) -> MechanicsState:
    """Project a sanitized private snapshot and trusted presence into RulePackage state.

    Clear the cached WorldState presence before projection so stale persisted presence
    cannot override the authoritative schedule / travel snapshot from validation.
    """
    projection_state = state.model_copy(deep=True)
    projection_state.npc_presence = []
    generic_states = build_legacy_entity_states(
        world,
        projection_state,
        dict(presence_by_id) if presence_by_id is not None else {},
    )
    entities: dict[str, MechanicsEntityState] = {}
    for entity_state in generic_states:
        if entity_state.ref.kind not in {"character", "faction"}:
            continue
        entities[entity_state.ref.storage_key] = MechanicsEntityState(
            location_id=(
                entity_state.location_ref.id
                if entity_state.location_ref is not None
                else None
            ),
            attributes=dict(entity_state.attributes),
        )
    return MechanicsState(entities=entities)


def _store_mechanics_state(
    state: WorldState,
    mechanics: MechanicsState,
    package: RulePackage,
) -> None:
    """Copy only legacy RulePackage attributes into the private candidate snapshot."""
    state.entity_attributes = {
        entity_id: {
            key: value
            for key, value in entity.attributes.items()
            if key in package.attributes
        }
        for entity_id, entity in mechanics.entities.items()
        if entity.attributes
    }


def _derive_rule_seed(world_id: str, execution_turn_index: int, rule_id: str) -> int:
    """Preserve the legacy seed contract using the turn being applied."""
    material = f"{world_id}:{execution_turn_index}:{rule_id}".encode("utf-8")
    return int.from_bytes(hashlib.sha256(material).digest()[:8], "big")


def _rule_block_reason_code(reason: str) -> str:
    """Normalize RuleError details to stable, non-localized result codes."""
    exact = {
        "unknown_rule": "rule_not_found",
        "unknown_actor": "actor_unresolved",
        "unknown_target": "target_unresolved",
        "unexpected_target": "rule_target_unexpected",
        "same_entity": "rule_target_not_distinct",
        "not_co_present": "same_location_required",
        "cannot transfer to self": "self_transfer_forbidden",
        "insufficient transferable balance": "insufficient_resource",
    }
    if reason in exact:
        return exact[reason]
    if reason.startswith("condition_failed:"):
        return "condition_failed"
    return "rule_execution_blocked"


class RulePackageActionHandler:
    """Execute only the player RulePackage payload using the existing interpreter."""

    def handle(
        self,
        context: ActionExecutionContext,
        request: ActionRequest,
        proposal: ActionProposal,
        precondition_result: ActionPreconditionResult,
    ) -> ActionExecutionResult:
        _validate_correlation(request, proposal, precondition_result)

        if not precondition_result.is_valid:
            reason_code = (
                precondition_result.issues[0].code
                if precondition_result.issues
                else "precondition_failed"
            )
            return _blocked_result(
                context, request, proposal, precondition_result, reason_code
            )

        if request.expected_turn_index != context.state.turn_index:
            return _blocked_result(
                context, request, proposal, precondition_result, "stale_turn"
            )
        if request.requested_by != "player" or request.actor_ref.kind != "character":
            return _blocked_result(
                context, request, proposal, precondition_result, "action_source_mismatch"
            )
        if proposal.action_kind != _RULE_ACTION_KIND or not isinstance(
            proposal.payload, RuleActionPayload
        ):
            return _blocked_result(
                context, request, proposal, precondition_result, "handler_payload_mismatch"
            )
        if proposal.payload.parameters and not (
            len(proposal.payload.parameters) == 1
            and proposal.payload.parameters[0].key == "importance"
            and type(proposal.payload.parameters[0].value) is int
            and 1 <= proposal.payload.parameters[0].value <= 5
        ):
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_parameters_unsupported"
            )
        # The legacy player-rule adapter carries importance as a bounded hint.
        # It is preserved for the downstream transition layer, not applied as a DSL input.
        if request.participant_refs or proposal.participant_refs:
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_participants_unsupported"
            )

        try:
            package = RulePackage.model_validate(
                context.world.world_bible.mechanics or {}
            )
        except (ValidationError, ValueError, TypeError):
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_package_invalid"
            )

        if request.rule_version is None:
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_version_missing"
            )
        if request.rule_version != package.version:
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_version_mismatch"
            )

        rule = package.actions.get(proposal.payload.rule_id)
        if rule is None:
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_not_found"
            )
        if proposal.target_refs != request.target_refs:
            return _blocked_result(
                context, request, proposal, precondition_result, "proposal_request_mismatch"
            )
        if rule.requires_target:
            if len(request.target_refs) != 1:
                return _blocked_result(
                    context, request, proposal, precondition_result, "rule_target_required"
                )
            if request.target_refs[0].kind not in {"character", "faction"}:
                return _blocked_result(
                    context, request, proposal, precondition_result, "rule_target_kind_unsupported"
                )
        elif request.target_refs:
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_target_unexpected"
            )

        presence_by_id = getattr(context, "npc_presence_by_id", None)
        if presence_by_id is not None and not isinstance(presence_by_id, Mapping):
            return _blocked_result(
                context, request, proposal, precondition_result, "presence_context_invalid"
            )
        if rule.same_location and not isinstance(presence_by_id, Mapping):
            return _blocked_result(
                context, request, proposal, precondition_result, "presence_context_required"
            )

        candidate_state = context.state.model_copy(deep=True)
        try:
            warnings = _initialize_rule_attributes(candidate_state, context.world, package)
            mechanics = _build_mechanics_state(
                context.world, candidate_state, presence_by_id
            )
            rule_request = RuleActionRequest(
                rule_id=proposal.payload.rule_id,
                actor_id=request.actor_ref.storage_key,
                target_id=(
                    request.target_refs[0].storage_key
                    if request.target_refs
                    else None
                ),
            )
        except (ValidationError, ValueError, TypeError, RuleError) as exc:
            return _blocked_result(
                context,
                request,
                proposal,
                precondition_result,
                "invalid_execution_context",
                warnings=(str(exc)[:240],),
            )

        # expected_turn_index identifies the input snapshot. The legacy
        # StateEngine seeded the action with the next turn index it was applying.
        seed = _derive_rule_seed(
            context.world.id,
            request.expected_turn_index + 1,
            proposal.payload.rule_id,
        )
        try:
            result = execute_action(package, mechanics, rule_request, seed=seed)
        except (ValidationError, ValueError, TypeError, RuleError) as exc:
            return _blocked_result(
                context,
                request,
                proposal,
                precondition_result,
                "rule_execution_invalid",
                warnings=(str(exc)[:240],),
            )

        if result.status == "blocked":
            return _blocked_result(
                context,
                request,
                proposal,
                precondition_result,
                _rule_block_reason_code(result.reason),
                warnings=tuple([*warnings, result.reason[:240]]),
            )

        # Costs and effects are already applied atomically by execute_action().
        # Time is reported separately; F3 owns its eventual acceptance.
        try:
            _store_mechanics_state(candidate_state, result.state, package)
        except (ValidationError, ValueError, TypeError) as exc:
            return _blocked_result(
                context,
                request,
                proposal,
                precondition_result,
                "candidate_state_invalid",
                warnings=(str(exc)[:240],),
            )
        return ActionExecutionResult(
            action_id=request.action_id,
            proposal_id=proposal.proposal_id,
            precondition_result=precondition_result,
            status="accepted",
            outcome=result.status,
            reason_code="rule_outcome_failure" if result.status == "failure" else None,
            warnings=warnings,
            consumed_minutes=result.minutes,
            candidate_state=candidate_state,
        )


class ActionExecutor:
    """Dispatch typed payloads to explicitly registered deterministic handlers."""

    def __init__(
        self,
        handlers: Mapping[str, ActionHandler] | None = None,
    ) -> None:
        self._handlers: dict[str, ActionHandler] = (
            dict(handlers)
            if handlers is not None
            else {_RULE_PAYLOAD_KIND: RulePackageActionHandler()}
        )

    def execute(
        self,
        context: ActionExecutionContext,
        request: ActionRequest,
        proposal: ActionProposal,
        precondition_result: ActionPreconditionResult,
    ) -> ActionExecutionResult:
        _validate_correlation(request, proposal, precondition_result)

        if not precondition_result.is_valid:
            reason_code = (
                precondition_result.issues[0].code
                if precondition_result.issues
                else "precondition_failed"
            )
            return _blocked_result(
                context, request, proposal, precondition_result, reason_code
            )
        if request.expected_turn_index != context.state.turn_index:
            return _blocked_result(
                context, request, proposal, precondition_result, "stale_turn"
            )

        handler = self._handlers.get(proposal.payload.kind)
        if handler is None:
            return _blocked_result(
                context, request, proposal, precondition_result, "handler_unavailable"
            )

        original_state = context.state.model_dump(mode="json")
        result = handler.handle(context, request, proposal, precondition_result)
        if context.state.model_dump(mode="json") != original_state:
            raise ValueError("handler mutated the supplied context state")
        if result.candidate_state is context.state:
            raise ValueError("handler result must contain an independent candidate state")
        if (
            result.status == "blocked"
            and result.candidate_state.model_dump(mode="json") != original_state
        ):
            raise ValueError("blocked handler result changed the candidate state")
        if result.action_id != request.action_id:
            raise ValueError("handler result action_id does not match trusted request")
        if result.proposal_id != proposal.proposal_id:
            raise ValueError("handler result proposal_id does not match proposal")
        if result.precondition_result != precondition_result:
            raise ValueError("handler result precondition result does not match validated result")
        return result
