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
from app.domain.actions import (
    ActionParameter,
    ActionProposal,
    ActionRequest,
    InteractionActionPayload,
    RuleActionPayload,
)
from app.domain.entities import EntityRef
from app.schemas import (
    CharacterProfile,
    WorldBible,
    WorldDefinition,
    WorldLocation,
    WorldState,
)
from app.services.action_executor import ActionExecutor, RulePackageActionHandler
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


from app.services.action_preconditions import (
    build_action_validation_context,
    validate_action_preconditions,
)


@dataclass(frozen=True)
class RuleExecutionContext:
    world: WorldDefinition
    state: WorldState


def rule_world(
    *,
    success_percent: int = 100,
    include_target: bool = False,
    failure_effects: list[dict] | None = None,
) -> WorldDefinition:
    characters = [CharacterProfile(id="player", name="Player")]
    if include_target:
        characters.append(CharacterProfile(id="target", name="Target"))

    actions = {
        "practice": {
            "label": "Practice",
            "conditions": [{"attribute": "energy", "op": "gte", "value": 20}],
            "costs": [{"attribute": "energy", "op": "add", "value": -20}],
            "success_effects": [{"attribute": "progress", "op": "add", "value": 10}],
            "failure_effects": failure_effects or [],
            "success_percent": success_percent,
            "minutes": 30,
        }
    }
    if include_target:
        actions["share"] = {
            "label": "Share",
            "requires_target": True,
            "success_effects": [
                {"role": "actor", "attribute": "energy", "op": "transfer", "value": 10}
            ],
            "minutes": 5,
        }

    return WorldDefinition(
        id="world-1",
        title="Rule Test World",
        tagline="A deterministic mechanics fixture",
        premise="Test the typed RulePackage handler",
        setting="Genre-neutral",
        protagonist_name="Player",
        protagonist_role="protagonist",
        opening_narration="",
        opening_line="",
        world_bible=WorldBible(
            characters=characters,
            locations=[
                WorldLocation(id="room", name="Room", description="A test room")
            ],
            mechanics={
                "version": 1,
                "attributes": {
                    "energy": {
                        "label": "Energy",
                        "kind": "integer",
                        "default": 40,
                        "minimum": 0,
                        "maximum": 100,
                    },
                    "progress": {
                        "label": "Progress",
                        "kind": "integer",
                        "default": 0,
                        "minimum": 0,
                        "maximum": 100,
                    },
                },
                "actions": actions,
            },
        ),
    )


def rule_state(*, energy: int = 40, progress: int = 0, target_energy: int = 30) -> WorldState:
    return WorldState(
        schema_version=12,
        turn_index=0,
        current_location_id="room",
        entity_attributes={
            "character:player": {"energy": energy, "progress": progress},
            "character:target": {"energy": target_energy, "progress": 0},
        },
    )


def rule_request(*, target: bool = False, expected_turn_index: int = 0) -> ActionRequest:
    return ActionRequest(
        action_id="action-001",
        intent="Practice",
        actor_ref=EntityRef(kind="character", id="player"),
        target_refs=[EntityRef(kind="character", id="target")] if target else [],
        requested_by="player",
        expected_turn_index=expected_turn_index,
        rule_version=1,
    )


def rule_proposal(*, rule_id: str = "practice", target: bool = False, parameters=None) -> ActionProposal:
    return ActionProposal(
        proposal_id="proposal-001",
        action_id="action-001",
        action_kind="player.rule",
        target_refs=[EntityRef(kind="character", id="target")] if target else [],
        payload=RuleActionPayload(
            rule_id=rule_id,
            parameters=parameters or [],
        ),
    )


def validated_rule_case(
    *,
    world: WorldDefinition | None = None,
    state: WorldState | None = None,
    request: ActionRequest | None = None,
    proposal: ActionProposal | None = None,
):
    world = world or rule_world()
    state = state or rule_state()
    request = request or rule_request()
    proposal = proposal or rule_proposal()
    context = RuleExecutionContext(world=world, state=state)
    validation_context = build_action_validation_context(world, state)
    preconditions = validate_action_preconditions(validation_context, request, proposal)
    return context, request, proposal, preconditions


def test_rule_package_handler_applies_success_to_private_candidate_and_reports_cost_time() -> None:
    context, request, proposal, preconditions = validated_rule_case()
    assert preconditions.is_valid

    result = ActionExecutor().execute(
        context, request, proposal, preconditions, seed=7
    )

    assert result.status == "accepted"
    assert result.outcome == "success"
    assert result.consumed_minutes == 30
    assert result.candidate_state.entity_attributes["character:player"] == {
        "energy": 20,
        "progress": 10,
    }
    assert result.candidate_state.minute_of_day == context.state.minute_of_day
    assert result.candidate_state.events == context.state.events
    assert context.state.entity_attributes["character:player"] == {
        "energy": 40,
        "progress": 0,
    }


def test_rule_package_failure_still_pays_cost_and_consumes_rule_time() -> None:
    context, request, proposal, preconditions = validated_rule_case(
        world=rule_world(success_percent=0, failure_effects=[
            {"attribute": "progress", "op": "add", "value": -5}
        ]),
        state=rule_state(progress=10),
    )
    assert preconditions.is_valid

    result = RulePackageActionHandler(seed=42).handle(
        context, request, proposal, preconditions
    )

    assert result.status == "accepted"
    assert result.outcome == "failure"
    assert result.reason_code == "rule_outcome_failure"
    assert result.consumed_minutes == 30
    assert result.candidate_state.entity_attributes["character:player"] == {
        "energy": 20,
        "progress": 5,
    }
    assert context.state.entity_attributes["character:player"] == {
        "energy": 40,
        "progress": 10,
    }


def test_rule_package_blocked_condition_does_not_pay_cost_or_advance_time() -> None:
    context, request, proposal, preconditions = validated_rule_case(
        state=rule_state(energy=10)
    )
    assert preconditions.is_valid

    result = ActionExecutor().execute(
        context, request, proposal, preconditions, seed=1
    )

    assert result.status == "blocked"
    assert result.reason_code == "condition_failed"
    assert result.consumed_minutes == 0
    assert result.candidate_state is not context.state
    assert result.candidate_state.entity_attributes == context.state.entity_attributes
    assert result.candidate_state.minute_of_day == context.state.minute_of_day
    assert context.state.entity_attributes["character:player"]["energy"] == 10


def test_rule_package_failed_effect_rolls_back_cost_atomically() -> None:
    context, request, proposal, preconditions = validated_rule_case(
        state=rule_state(progress=95)
    )
    assert preconditions.is_valid

    result = RulePackageActionHandler(seed=1).handle(
        context, request, proposal, preconditions
    )

    assert result.status == "blocked"
    assert result.reason_code == "attribute_above_maximum"
    assert result.consumed_minutes == 0
    assert result.candidate_state.entity_attributes == context.state.entity_attributes
    assert result.candidate_state.entity_attributes["character:player"] == {
        "energy": 40,
        "progress": 95,
    }
    assert context.state.entity_attributes["character:player"] == {
        "energy": 40,
        "progress": 95,
    }


def test_rule_package_handler_binds_typed_target_to_rule_engine_transfer_role() -> None:
    context, request, proposal, preconditions = validated_rule_case(
        world=rule_world(include_target=True),
        state=rule_state(),
        request=rule_request(target=True),
        proposal=rule_proposal(rule_id="share", target=True),
    )
    assert preconditions.is_valid

    result = ActionExecutor().execute(
        context, request, proposal, preconditions, seed=1
    )

    assert result.status == "accepted"
    assert result.outcome == "success"
    assert result.consumed_minutes == 5
    assert result.candidate_state.entity_attributes["character:player"]["energy"] == 30
    assert result.candidate_state.entity_attributes["character:target"]["energy"] == 40
    assert context.state.entity_attributes["character:player"]["energy"] == 40
    assert context.state.entity_attributes["character:target"]["energy"] == 30


def test_executor_blocks_invalid_preconditions_without_running_handler() -> None:
    context, request, proposal, preconditions = validated_rule_case(
        request=rule_request(expected_turn_index=5)
    )
    assert not preconditions.is_valid
    assert "stale_turn" in [issue.code for issue in preconditions.issues]

    result = ActionExecutor().execute(
        context, request, proposal, preconditions, seed=7
    )

    assert result.status == "blocked"
    assert result.reason_code == "precondition_failed"
    assert result.consumed_minutes == 0
    assert result.candidate_state.entity_attributes == context.state.entity_attributes


def test_rule_package_v1_rejects_undefined_payload_parameters_instead_of_ignoring_them() -> None:
    context, request, proposal, preconditions = validated_rule_case(
        proposal=rule_proposal(
            parameters=[ActionParameter(key="difficulty", value="hard")]
        )
    )
    assert preconditions.is_valid

    result = ActionExecutor().execute(
        context, request, proposal, preconditions, seed=7
    )

    assert result.status == "blocked"
    assert result.reason_code == "rule_parameters_unsupported"
    assert result.candidate_state.entity_attributes == context.state.entity_attributes


def test_executor_reports_unimplemented_typed_handler_without_mutating_state() -> None:
    context, request, _, _ = validated_rule_case()
    proposal = ActionProposal(
        proposal_id="proposal-001",
        action_id="action-001",
        action_kind="npc.interaction",
        payload=InteractionActionPayload(
            interaction_kind="conversation",
            summary="Talk",
        ),
    )
    preconditions = ActionPreconditionResult(
        action_id=request.action_id,
        proposal_id=proposal.proposal_id,
    )

    result = ActionExecutor().execute(
        context, request, proposal, preconditions, seed=7
    )

    assert result.status == "blocked"
    assert result.reason_code == "handler_not_registered"
    assert result.candidate_state.entity_attributes == context.state.entity_attributes


def test_rule_package_handler_replays_the_same_seed_deterministically() -> None:
    context, request, proposal, preconditions = validated_rule_case(
        world=rule_world(success_percent=50)
    )

    first = RulePackageActionHandler(seed=42).handle(
        context, request, proposal, preconditions
    )
    second = RulePackageActionHandler(seed=42).handle(
        context, request, proposal, preconditions
    )

    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert context.state.entity_attributes["character:player"] == {
        "energy": 40,
        "progress": 0,
    }


def test_rule_package_handler_satisfies_the_shared_action_handler_protocol() -> None:
    handler = RulePackageActionHandler(seed=1)
    assert isinstance(handler, ActionHandler)


def test_rule_package_handler_initializes_missing_legacy_attributes_on_candidate_only() -> None:
    context, request, proposal, preconditions = validated_rule_case(
        state=WorldState(schema_version=12, turn_index=0, current_location_id="room")
    )
    assert preconditions.is_valid

    result = RulePackageActionHandler(seed=1).handle(
        context, request, proposal, preconditions
    )

    assert result.status == "accepted"
    assert result.candidate_state.entity_attributes["character:player"] == {
        "energy": 20,
        "progress": 10,
    }
    assert context.state.entity_attributes == {}


def test_rule_engine_request_accepts_maximum_type_qualified_entity_key() -> None:
    from app.services.rule_engine import RuleActionRequest

    key = f"{'k' * 48}:{'i' * 96}"
    assert len(key) == 145
    request = RuleActionRequest(rule_id="practice", actor_id=key)
    assert request.actor_id == key
