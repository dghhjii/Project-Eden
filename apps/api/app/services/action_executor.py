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
from app.schemas import NPCPresenceRecord, WorldState
from app.services.rule_engine import (
    EntityState as MechanicsEntityState,
    MechanicsState,
    RuleActionRequest,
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
) -> ActionExecutionResult:
    return ActionExecutionResult(
        action_id=request.action_id,
        proposal_id=proposal.proposal_id,
        precondition_result=precondition_result,
        status="blocked",
        outcome=None,
        reason_code=reason_code,
        consumed_minutes=0,
        candidate_state=context.state.model_copy(deep=True),
    )


def _build_mechanics_state(
    context: ActionExecutionContext,
    presence_by_id: Mapping[str, NPCPresenceRecord] | None,
) -> MechanicsState:
    """Project legacy character / faction state into the existing RulePackage model.

    The optional presence map must come from the same trusted validation context.
    Clear the cached WorldState presence before using the compatibility projector:
    an empty authoritative map must not fall back to stale cached presence.
    """
    projection_state = context.state.model_copy(deep=True)
    projection_state.npc_presence = []
    generic_states = build_legacy_entity_states(
        context.world,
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


def _derive_rule_seed(world_id: str, turn_index: int, rule_id: str) -> int:
    """Preserve the existing StateEngine seed contract for RulePackage v1."""
    material = f"{world_id}:{turn_index}:{rule_id}".encode("utf-8")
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
            mechanics = _build_mechanics_state(context, presence_by_id)
            rule_request = RuleActionRequest(
                rule_id=proposal.payload.rule_id,
                actor_id=request.actor_ref.storage_key,
                target_id=(
                    request.target_refs[0].storage_key
                    if request.target_refs
                    else None
                ),
            )
        except (ValidationError, ValueError, TypeError):
            return _blocked_result(
                context, request, proposal, precondition_result, "invalid_execution_context"
            )

        seed = _derive_rule_seed(
            context.world.id,
            request.expected_turn_index,
            proposal.payload.rule_id,
        )
        result = execute_action(package, mechanics, rule_request, seed=seed)

        if result.status == "blocked":
            return _blocked_result(
                context,
                request,
                proposal,
                precondition_result,
                _rule_block_reason_code(result.reason),
            )

        # Costs and effects are already applied atomically by execute_action().
        # Time is reported separately; F3 owns its eventual acceptance.
        _store_mechanics_state(candidate_state, result.state, package)
        return ActionExecutionResult(
            action_id=request.action_id,
            proposal_id=proposal.proposal_id,
            precondition_result=precondition_result,
            status="accepted",
            outcome=result.status,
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

        result = handler.handle(context, request, proposal, precondition_result)
        if result.action_id != request.action_id:
            raise ValueError("handler result action_id does not match trusted request")
        if result.proposal_id != proposal.proposal_id:
            raise ValueError("handler result proposal_id does not match proposal")
        if result.precondition_result != precondition_result:
            raise ValueError("handler result precondition result does not match validated result")
        return result
