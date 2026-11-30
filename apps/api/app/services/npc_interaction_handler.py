"""NPC social interaction execution, independent of accepted event creation.

The legacy interaction path has no independent numeric state effects. Its
event, witness knowledge and memories must be created only by acceptance.
"""
from __future__ import annotations

from app.domain.action_results import (
    ActionExecutionContext, ActionExecutionResult, ActionPreconditionResult,
)
from app.domain.actions import ActionProposal, ActionRequest, InteractionActionPayload
from app.services.action_preconditions import (
    ActionValidationContext, validate_action_preconditions,
)


class InteractionActionHandler:
    """Validate a social interaction; return an independent unchanged candidate."""

    def handle(
        self,
        context: ActionExecutionContext,
        request: ActionRequest,
        proposal: ActionProposal,
        precondition_result: ActionPreconditionResult,
    ) -> ActionExecutionResult:
        # Import at call time: the executor will register this independent
        # handler when the NPC-plan branch is integrated.
        from app.services.action_executor import _blocked_result, _validate_correlation
        from app.services.state_engine import _safe_id

        _validate_correlation(request, proposal, precondition_result)

        def blocked(code: str) -> ActionExecutionResult:
            return _blocked_result(context, request, proposal, precondition_result, code)

        if not precondition_result.is_valid:
            return blocked(precondition_result.issues[0].code)
        if (
            proposal.action_kind != "npc.interaction"
            or not isinstance(proposal.payload, InteractionActionPayload)
        ):
            return blocked("handler_payload_mismatch")
        if request.requested_by != "npc" or request.actor_ref.kind != "character":
            return blocked("action_source_mismatch")
        if not isinstance(context, ActionValidationContext):
            return blocked("npc_interaction_validation_context_required")

        # Reuse the authoritative F2.3 presence, binding and knowledge rules.
        # In particular do not rely on a caller-supplied green result alone.
        checked = validate_action_preconditions(context, request, proposal)
        if not checked.is_valid:
            return blocked(checked.issues[0].code)

        payload = proposal.payload
        if not payload.summary.strip() or len(payload.summary) > 500:
            return blocked("npc_interaction_summary_invalid")
        params = {item.key: item.value for item in payload.parameters}
        if len(params) != len(payload.parameters) or set(params) - {
            "legacy_proposal_id", "importance",
        }:
            return blocked("npc_interaction_parameters_unsupported")
        legacy_id = params.get("legacy_proposal_id")
        if legacy_id is not None and (
            type(legacy_id) is not str or len(legacy_id) > 64 or not _safe_id(legacy_id)
        ):
            return blocked("npc_interaction_parameters_invalid")
        importance = params.get("importance", 2)
        if type(importance) is not int or not 1 <= importance <= 5:
            return blocked("npc_interaction_parameters_invalid")

        # The legacy facade creates only event and memory records for this
        # operation. It does not apply relationship, inventory, or time
        # effects. Those records must not appear before F3 acceptance.
        # The original request/proposal remain the transition inputs; the
        # current adapter loses the selected subset of authorized causes,
        # so this handler does not infer or fabricate any accepted cause IDs.
        return ActionExecutionResult(
            action_id=request.action_id,
            proposal_id=proposal.proposal_id,
            precondition_result=precondition_result,
            status="accepted",
            outcome="success",
            candidate_state=context.state.model_copy(deep=True),
        )
