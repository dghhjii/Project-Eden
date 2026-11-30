from dataclasses import dataclass

import pytest
from pydantic import ValidationError

from app.domain.action_results import (
    ActionExecutionContext,
    ActionExecutionResult,
    ActionHandler,
    ActionPreconditionIssue,
    ActionPreconditionResult,
)
from app.domain.actions import ActionProposal, ActionRequest
from app.services.action_executor import ActionExecutor
from app.schemas import WorldDefinition, WorldState
from app.services.action_preconditions import (
    ActionPreconditionResult as ServiceActionPreconditionResult,
)


def make_request() -> ActionRequest:
    return ActionRequest.model_validate(
        {
            "action_id": "act-001",
            "intent": "Inspect the reactor",
            "actor_ref": {"kind": "character", "id": "pilot"},
            "requested_by": "player",
            "expected_turn_index": 0,
            "rule_version": 1,
        }
    )


def make_proposal() -> ActionProposal:
    return ActionProposal.model_validate(
        {
            "proposal_id": "proposal-001",
            "action_id": "act-001",
            "action_kind": "player.rule",
            "payload": {"kind": "rule", "rule_id": "inspect_reactor"},
        }
    )


def make_preconditions(*, valid: bool = True) -> ActionPreconditionResult:
    issues = []
    if not valid:
        issues.append(
            ActionPreconditionIssue(
                code="actor_unresolved",
                field="request.actor_ref",
                message="The actor does not exist.",
            )
        )
    return ActionPreconditionResult(
        action_id="act-001",
        proposal_id="proposal-001",
        issues=issues,
    )


def make_world() -> WorldDefinition:
    return WorldDefinition(
        id="world-1",
        title="Station Meridian",
        tagline="A remote orbital settlement",
        premise="A small crew investigates an incident",
        setting="Science-fiction station",
        protagonist_name="Pilot",
        protagonist_role="crew member",
        opening_narration="",
        opening_line="",
    )


def make_result(**overrides) -> ActionExecutionResult:
    data = {
        "action_id": "act-001",
        "proposal_id": "proposal-001",
        "precondition_result": make_preconditions(),
        "status": "accepted",
        "outcome": "success",
        "reason_code": "rule_applied",
        "warnings": ("non_critical_warning",),
        "consumed_minutes": 5,
        "candidate_state": WorldState(),
    }
    data.update(overrides)
    return ActionExecutionResult.model_validate(data)


def test_precondition_result_remains_available_from_legacy_service_module() -> None:
    assert ServiceActionPreconditionResult is ActionPreconditionResult

    result = make_preconditions()
    serialized = result.model_dump(mode="json")
    assert serialized["is_valid"] is True
    assert serialized["ready"] is True


def test_execution_result_accepts_success_and_failure_as_distinct_outcomes() -> None:
    success = make_result(outcome="success")
    failure = make_result(
        outcome="failure",
        reason_code="rule_roll_failed",
        consumed_minutes=15,
    )

    assert success.status == "accepted"
    assert success.outcome == "success"
    assert failure.status == "accepted"
    assert failure.outcome == "failure"
    assert failure.consumed_minutes == 15


def test_blocked_result_requires_reason_and_consumes_no_time() -> None:
    result = make_result(
        precondition_result=make_preconditions(valid=False),
        status="blocked",
        outcome=None,
        reason_code="precondition_failed",
        consumed_minutes=0,
    )

    assert result.status == "blocked"
    assert result.outcome is None
    assert result.consumed_minutes == 0


@pytest.mark.parametrize(
    "overrides",
    [
        {"precondition_result": make_preconditions(valid=False), "status": "accepted"},
        {"status": "blocked", "outcome": None, "reason_code": "blocked", "consumed_minutes": 1},
        {"status": "blocked", "outcome": "failure", "reason_code": "blocked"},
        {"status": "blocked", "outcome": None, "reason_code": None},
    ],
)
def test_execution_result_rejects_invalid_status_invariants(overrides) -> None:
    with pytest.raises(ValidationError):
        make_result(**overrides)


@pytest.mark.parametrize(
    "precondition_result",
    [
        ActionPreconditionResult(
            action_id="different-action",
            proposal_id="proposal-001",
        ),
        ActionPreconditionResult(
            action_id="act-001",
            proposal_id="different-proposal",
        ),
    ],
)
def test_execution_result_requires_matching_precondition_identity(precondition_result) -> None:
    with pytest.raises(ValidationError, match="does not match"):
        make_result(precondition_result=precondition_result)


def test_execution_result_is_strict_and_json_round_trips_stably() -> None:
    result = make_result()
    serialized = result.model_dump_json()
    restored = ActionExecutionResult.model_validate_json(serialized)

    assert restored.model_dump(mode="json") == result.model_dump(mode="json")
    assert restored.model_dump_json() == serialized
    assert restored.warnings == ("non_critical_warning",)

    with pytest.raises(ValidationError):
        make_result(consumed_minutes=True)
    with pytest.raises(ValidationError):
        make_result(consumed_minutes=-1)
    with pytest.raises(ValidationError):
        make_result(unrecognized_field="not allowed")


@dataclass(frozen=True)
class FakeExecutionContext:
    world: WorldDefinition
    state: WorldState


class CopyingFakeHandler:
    def handle(
        self,
        context: ActionExecutionContext,
        request: ActionRequest,
        proposal: ActionProposal,
        precondition_result: ActionPreconditionResult,
    ) -> ActionExecutionResult:
        candidate = context.state.model_copy(deep=True)
        candidate.turn_index += 1
        return ActionExecutionResult(
            action_id=request.action_id,
            proposal_id=proposal.proposal_id,
            precondition_result=precondition_result,
            status="accepted",
            outcome="success",
            reason_code="candidate_updated",
            consumed_minutes=1,
            candidate_state=candidate,
        )


def test_minimal_handler_protocol_returns_a_private_candidate_snapshot() -> None:
    current_state = WorldState(turn_index=4)
    context = FakeExecutionContext(world=make_world(), state=current_state)
    request = make_request()
    proposal = make_proposal()
    preconditions = make_preconditions()
    handler = CopyingFakeHandler()

    assert isinstance(context, ActionExecutionContext)
    assert isinstance(handler, ActionHandler)

    result = handler.handle(context, request, proposal, preconditions)

    assert result.candidate_state is not current_state
    assert result.candidate_state.turn_index == 5
    assert current_state.turn_index == 4

    result.candidate_state.turn_index = 99
    assert current_state.turn_index == 4


def test_precondition_computed_fields_are_rederived_when_round_tripping() -> None:
    invalid = make_preconditions(valid=False)
    payload = invalid.model_dump(mode="json")

    assert payload["is_valid"] is False
    assert payload["ready"] is False

    payload["is_valid"] = True
    payload["ready"] = True
    restored = ActionPreconditionResult.model_validate(payload)

    assert restored.is_valid is False
    assert restored.ready is False
    assert restored.issues == invalid.issues

    payload["unrecognized"] = "not allowed"
    with pytest.raises(ValidationError):
        ActionPreconditionResult.model_validate(payload)


class NeverCalledFakeHandler:
    def handle(self, context, request, proposal, precondition_result):
        raise AssertionError("An invalid precondition must short-circuit before handler dispatch")


class NestedCopyingFakeHandler(CopyingFakeHandler):
    def handle(self, context, request, proposal, precondition_result):
        result = super().handle(context, request, proposal, precondition_result)
        result.candidate_state.entity_attributes["nested_candidate"] = {"value": "private"}
        return result


class MutatingBlockedFakeHandler:
    def handle(self, context, request, proposal, precondition_result):
        candidate = context.state.model_copy(deep=True)
        candidate.entity_attributes["partial_effect"] = {"value": "must not escape"}
        return ActionExecutionResult(
            action_id=request.action_id,
            proposal_id=proposal.proposal_id,
            precondition_result=precondition_result,
            status="blocked",
            outcome=None,
            reason_code="handler_blocked",
            consumed_minutes=0,
            candidate_state=candidate,
        )


def test_action_executor_replays_deterministically_and_keeps_nested_candidate_private():
    initial = WorldState(turn_index=0)
    before = initial.model_dump(mode="json")
    context = FakeExecutionContext(world=make_world(), state=initial)
    executor = ActionExecutor(handlers={"rule": NestedCopyingFakeHandler()})

    first = executor.execute(context, make_request(), make_proposal(), make_preconditions())
    second = executor.execute(context, make_request(), make_proposal(), make_preconditions())

    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.status == "accepted"
    assert first.candidate_state.entity_attributes == {"nested_candidate": {"value": "private"}}
    assert initial.model_dump(mode="json") == before

    first.candidate_state.entity_attributes["nested_candidate"]["value"] = "mutated after return"
    assert second.candidate_state.entity_attributes == {"nested_candidate": {"value": "private"}}
    assert initial.entity_attributes == {}
    assert initial.model_dump(mode="json") == before


def test_action_executor_short_circuits_invalid_preconditions_without_mutation():
    initial = WorldState(turn_index=0)
    before = initial.model_dump(mode="json")
    context = FakeExecutionContext(world=make_world(), state=initial)
    executor = ActionExecutor(handlers={"rule": NeverCalledFakeHandler()})

    result = executor.execute(
        context,
        make_request(),
        make_proposal(),
        make_preconditions(valid=False),
    )

    assert result.status == "blocked"
    assert result.outcome is None
    assert result.consumed_minutes == 0
    assert result.candidate_state is not initial
    assert result.candidate_state.model_dump(mode="json") == before
    assert initial.model_dump(mode="json") == before


def test_action_executor_rejects_blocked_candidate_with_partial_effects():
    initial = WorldState(turn_index=0)
    before = initial.model_dump(mode="json")
    context = FakeExecutionContext(world=make_world(), state=initial)
    executor = ActionExecutor(handlers={"rule": MutatingBlockedFakeHandler()})

    with pytest.raises(ValueError, match="blocked"):
        executor.execute(context, make_request(), make_proposal(), make_preconditions())

    assert initial.model_dump(mode="json") == before
