from __future__ import annotations

from pydantic import ValidationError

from app.compat.legacy_entities import (
    build_rule_mechanics_state,
    ensure_rule_entity_attributes,
    store_rule_mechanics_state,
)
from app.domain.action_results import (
    ActionExecutionContext,
    ActionExecutionResult,
    ActionHandler,
    ActionPreconditionResult,
)
from app.domain.actions import ActionProposal, ActionRequest, RuleActionPayload
from app.services.rule_engine import RuleActionRequest, RuleError, RulePackage, execute_action


def _correlate(
    request: ActionRequest,
    proposal: ActionProposal,
    precondition_result: ActionPreconditionResult,
) -> None:
    if request.action_id != proposal.action_id:
        raise ValueError("action proposal does not match the request action_id")
    if precondition_result.action_id != request.action_id:
        raise ValueError("precondition result does not match the request action_id")
    if precondition_result.proposal_id != proposal.proposal_id:
        raise ValueError("precondition result does not match the proposal_id")


def _blocked(
    context: ActionExecutionContext,
    request: ActionRequest,
    proposal: ActionProposal,
    precondition_result: ActionPreconditionResult,
    reason_code: str,
    *,
    warnings: tuple[str, ...] = (),
) -> ActionExecutionResult:
    return ActionExecutionResult(
        action_id=request.action_id,
        proposal_id=proposal.proposal_id,
        precondition_result=precondition_result,
        status="blocked",
        reason_code=reason_code,
        warnings=warnings[:32],
        consumed_minutes=0,
        candidate_state=context.state.model_copy(deep=True),
    )


def _rule_reason_code(reason: str) -> str:
    """Normalize RuleEngine's human-readable block reason to a stable code."""
    direct_codes = {
        "unknown_rule",
        "unknown_actor",
        "unknown_target",
        "same_entity",
        "unexpected_target",
        "not_co_present",
        "missing role",
        "cannot transfer to self",
        "insufficient transferable balance",
    }
    if reason in direct_codes:
        return {
            "missing role": "missing_role",
            "cannot transfer to self": "self_transfer",
            "insufficient transferable balance": "insufficient_balance",
        }.get(reason, reason)

    if reason.startswith("condition_failed:"):
        return "condition_failed"
    if "below minimum" in reason:
        return "attribute_below_minimum"
    if "above maximum" in reason:
        return "attribute_above_maximum"
    if "invalid type" in reason:
        return "attribute_invalid_type"
    if "invalid value" in reason:
        return "attribute_invalid_value"
    return "rule_execution_blocked"


class RulePackageActionHandler:
    """Execute one typed RulePackage action on a private WorldState candidate.

    The trusted seed is supplied by the application layer, never by the proposal.
    RulePackage v1 has only actor / target roles; unsupported payload parameters
    and additional participants fail closed instead of being silently ignored.
    """

    def __init__(self, *, seed: int) -> None:
        if type(seed) is not int:
            raise TypeError("RulePackage execution seed must be an integer")
        self._seed = seed

    def handle(
        self,
        context: ActionExecutionContext,
        request: ActionRequest,
        proposal: ActionProposal,
        precondition_result: ActionPreconditionResult,
    ) -> ActionExecutionResult:
        _correlate(request, proposal, precondition_result)

        if not precondition_result.is_valid:
            return _blocked(
                context,
                request,
                proposal,
                precondition_result,
                "precondition_failed",
                warnings=tuple(issue.code for issue in precondition_result.issues),
            )

        if (
            not isinstance(proposal.payload, RuleActionPayload)
            or request.requested_by != "player"
            or request.actor_ref.kind != "character"
            or proposal.action_kind != "player.rule"
        ):
            return _blocked(
                context, request, proposal, precondition_result, "rule_action_binding_invalid"
            )

        if proposal.payload.parameters:
            return _blocked(
                context,
                request,
                proposal,
                precondition_result,
                "rule_parameters_unsupported",
                warnings=("RulePackage v1 does not define parameter binding.",),
            )

        if request.participant_refs or proposal.participant_refs:
            return _blocked(
                context,
                request,
                proposal,
                precondition_result,
                "rule_participants_unsupported",
            )

        request_targets = tuple(item.storage_key for item in request.target_refs)
        proposal_targets = tuple(item.storage_key for item in proposal.target_refs)
        if request_targets != proposal_targets:
            return _blocked(
                context,
                request,
                proposal,
                precondition_result,
                "rule_target_binding_mismatch",
            )

        try:
            package = RulePackage.model_validate(context.world.world_bible.mechanics or {})
        except (ValidationError, ValueError, TypeError):
            return _blocked(
                context, request, proposal, precondition_result, "rule_package_invalid"
            )

        if request.rule_version != package.version:
            return _blocked(
                context, request, proposal, precondition_result, "rule_package_version_mismatch"
            )

        if proposal.payload.rule_id not in package.actions:
            return _blocked(
                context, request, proposal, precondition_result, "unknown_rule"
            )

        candidate = context.state.model_copy(deep=True)
        try:
            warnings = ensure_rule_entity_attributes(candidate, context.world, package)
            mechanics = build_rule_mechanics_state(context.world, candidate)
        except (ValidationError, ValueError, TypeError, RuleError) as exc:
            return _blocked(
                context,
                request,
                proposal,
                precondition_result,
                "invalid_mechanics_snapshot",
                warnings=(str(exc)[:240],),
            )

        target_id = proposal_targets[0] if proposal_targets else None
        try:
            result = execute_action(
                package,
                mechanics,
                RuleActionRequest(
                    rule_id=proposal.payload.rule_id,
                    actor_id=request.actor_ref.storage_key,
                    target_id=target_id,
                ),
                seed=self._seed,
            )
        except (ValidationError, ValueError, TypeError, RuleError) as exc:
            return _blocked(
                context,
                request,
                proposal,
                precondition_result,
                "rule_execution_invalid",
                warnings=(str(exc)[:240],),
            )

        if result.status == "blocked":
            return _blocked(
                context,
                request,
                proposal,
                precondition_result,
                _rule_reason_code(result.reason),
                warnings=tuple([*warnings, result.reason[:240]]),
            )

        try:
            store_rule_mechanics_state(candidate, result.state, package)
        except (ValidationError, ValueError, TypeError) as exc:
            return _blocked(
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
            reason_code=(
                "rule_outcome_failure" if result.status == "failure" else None
            ),
            warnings=tuple(warnings[:32]),
            consumed_minutes=result.minutes,
            candidate_state=candidate,
        )


class ActionExecutor:
    """Small discriminator-based dispatcher; F2.4-C adds the remaining handlers."""

    def execute(
        self,
        context: ActionExecutionContext,
        request: ActionRequest,
        proposal: ActionProposal,
        precondition_result: ActionPreconditionResult,
        *,
        seed: int,
    ) -> ActionExecutionResult:
        _correlate(request, proposal, precondition_result)

        if not precondition_result.is_valid:
            return _blocked(
                context,
                request,
                proposal,
                precondition_result,
                "precondition_failed",
                warnings=tuple(issue.code for issue in precondition_result.issues),
            )

        if isinstance(proposal.payload, RuleActionPayload):
            handler: ActionHandler = RulePackageActionHandler(seed=seed)
            return handler.handle(context, request, proposal, precondition_result)

        return _blocked(
            context,
            request,
            proposal,
            precondition_result,
            "handler_not_registered",
        )
