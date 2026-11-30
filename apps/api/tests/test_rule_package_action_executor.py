from dataclasses import dataclass

import pytest

from app.domain.action_results import (
    ActionExecutionResult,
    ActionPreconditionIssue,
    ActionPreconditionResult,
)
from app.compat.legacy_actions import adapt_rule_action_proposal
from app.domain.actions import ActionParameter, ActionProposal, ActionRequest, RuleActionPayload
from app.compat.legacy_entities import build_legacy_entity_catalog
from app.domain.entities import EntityRef
from app.schemas import (
    CharacterProfile,
    NPCPresenceRecord,
    NPCScheduleEntry,
    WorldBible,
    WorldDefinition,
    WorldFaction,
    WorldLocation,
    WorldState,
    RuleActionProposal,
)
from app.services.action_executor import ActionExecutor, RulePackageActionHandler
from app.services.action_preconditions import (
    build_action_validation_context,
    validate_action_preconditions,
)


def make_world(*, success_percent: int = 100) -> WorldDefinition:
    return WorldDefinition(
        id="world-rule-handler",
        title="Test world",
        tagline="A genre-neutral test setting",
        premise="A player uses a configured world rule",
        setting="Any genre",
        protagonist_name="Player",
        protagonist_role="protagonist",
        opening_narration="",
        opening_line="",
        world_bible=WorldBible(
            characters=[
                CharacterProfile(id="player", name="Player"),
                CharacterProfile(
                    id="npc-1",
                    name="Companion",
                    daily_schedule=[
                        NPCScheduleEntry(
                            id="at-square",
                            start_minute=480,
                            end_minute=600,
                            location_id="square",
                            activity="waiting",
                        )
                    ],
                ),
            ],
            factions=[
                WorldFaction(id="guild", name="Guild", goal="Protect members")
            ],
            locations=[
                WorldLocation(
                    id="square",
                    name="Square",
                    description="A public meeting place",
                )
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
                "actions": {
                    "study": {
                        "label": "Study",
                        "conditions": [
                            {"attribute": "energy", "op": "gte", "value": 20}
                        ],
                        "costs": [
                            {"attribute": "energy", "op": "add", "value": -20}
                        ],
                        "success_effects": [
                            {"attribute": "progress", "op": "add", "value": 10}
                        ],
                        "failure_effects": [
                            {"attribute": "progress", "op": "add", "value": 2}
                        ],
                        "success_percent": success_percent,
                        "minutes": 60,
                    },
                    "transfer": {
                        "label": "Transfer energy",
                        "requires_target": True,
                        "same_location": True,
                        "success_effects": [
                            {
                                "role": "actor",
                                "attribute": "energy",
                                "op": "transfer",
                                "value": 10,
                            }
                        ],
                        "minutes": 15,
                    },
                    "donate": {
                        "label": "Donate to faction",
                        "requires_target": True,
                        "success_effects": [
                            {
                                "role": "actor",
                                "attribute": "energy",
                                "op": "transfer",
                                "value": 5,
                            }
                        ],
                        "minutes": 10,
                    },
                    "self_focus": {
                        "label": "Focus on self",
                        "requires_target": True,
                        "distinct_target": False,
                        "success_effects": [
                            {
                                "role": "target",
                                "attribute": "progress",
                                "op": "add",
                                "value": 5,
                            }
                        ],
                        "minutes": 5,
                    },
                },
            },
        ),
    )


def make_state(
    *,
    energy: int = 40,
    progress: int = 0,
    npc_energy: int = 30,
    cached_npc_location: str = "elsewhere",
) -> WorldState:
    return WorldState(
        turn_index=3,
        day_index=1,
        minute_of_day=480,
        current_location_id="square",
        entity_attributes={
            "character:player": {"energy": energy, "progress": progress},
            "character:npc-1": {"energy": npc_energy},
            "faction:guild": {"energy": 25},
        },
        # Deliberately stale: validation must resolve presence from schedule / travel.
        npc_presence=[
            NPCPresenceRecord(
                character_id="npc-1",
                location_id=cached_npc_location,
                activity="stale cached value",
            )
        ],
    )


def make_request(
    rule_id: str,
    *,
    target: bool = False,
    target_ref: EntityRef | None = None,
) -> ActionRequest:
    target_refs = (
        [target_ref]
        if target_ref is not None
        else ([EntityRef(kind="character", id="npc-1")] if target else [])
    )
    return ActionRequest(
        action_id="action-003",
        intent=f"Execute rule {rule_id}",
        actor_ref=EntityRef(kind="character", id="player"),
        target_refs=target_refs,
        requested_by="player",
        expected_turn_index=3,
        rule_version=1,
    )


def make_proposal(request: ActionRequest, rule_id: str) -> ActionProposal:
    return ActionProposal(
        proposal_id="proposal-003",
        action_id=request.action_id,
        action_kind="player.rule",
        target_refs=list(request.target_refs),
        payload={"kind": "rule", "rule_id": rule_id},
    )


def make_validated_context(
    world: WorldDefinition,
    state: WorldState,
    request: ActionRequest,
    proposal: ActionProposal,
):
    context = build_action_validation_context(world, state)
    preconditions = validate_action_preconditions(context, request, proposal)
    assert preconditions.is_valid, preconditions.model_dump(mode="json")
    return context, preconditions


@dataclass(frozen=True)
class PlainExecutionContext:
    world: WorldDefinition
    state: WorldState


def test_rule_handler_applies_success_to_private_candidate_only() -> None:
    world = make_world()
    original = make_state()
    before = original.model_dump(mode="json")
    request = make_request("study")
    proposal = make_proposal(request, "study")
    context, preconditions = make_validated_context(world, original, request, proposal)

    result = ActionExecutor().execute(context, request, proposal, preconditions)

    assert result.status == "accepted"
    assert result.outcome == "success"
    assert result.consumed_minutes == 60
    assert result.candidate_state.entity_attributes["character:player"] == {
        "energy": 20,
        "progress": 10,
    }
    assert result.candidate_state is not context.state
    assert result.candidate_state.events == context.state.events
    assert result.candidate_state.minute_of_day == context.state.minute_of_day
    assert result.candidate_state.world_time == context.state.world_time
    assert original.model_dump(mode="json") == before
    assert context.state.model_dump(mode="json") == before


def test_rule_failure_is_accepted_and_still_applies_cost_and_failure_effects() -> None:
    world = make_world(success_percent=0)
    original = make_state()
    request = make_request("study")
    proposal = make_proposal(request, "study")
    context, preconditions = make_validated_context(world, original, request, proposal)

    result = ActionExecutor().execute(context, request, proposal, preconditions)

    assert result.status == "accepted"
    assert result.outcome == "failure"
    assert result.consumed_minutes == 60
    assert result.candidate_state.entity_attributes["character:player"] == {
        "energy": 20,
        "progress": 2,
    }
    assert original.entity_attributes["character:player"] == {
        "energy": 40,
        "progress": 0,
    }


def test_condition_failure_is_blocked_without_cost_time_or_mutation() -> None:
    world = make_world()
    original = make_state(energy=10)
    request = make_request("study")
    proposal = make_proposal(request, "study")
    context, preconditions = make_validated_context(world, original, request, proposal)

    result = ActionExecutor().execute(context, request, proposal, preconditions)

    assert result.status == "blocked"
    assert result.outcome is None
    assert result.reason_code == "condition_failed"
    assert result.consumed_minutes == 0
    assert result.candidate_state.model_dump(mode="json") == context.state.model_dump(
        mode="json"
    )
    assert result.candidate_state is not context.state
    assert original.entity_attributes["character:player"]["energy"] == 10


def test_invalid_effect_sequence_rolls_back_costs_atomically() -> None:
    world = make_world()
    original = make_state(progress=95)
    request = make_request("study")
    proposal = make_proposal(request, "study")
    context, preconditions = make_validated_context(world, original, request, proposal)

    result = ActionExecutor().execute(context, request, proposal, preconditions)

    assert result.status == "blocked"
    assert result.reason_code == "rule_execution_blocked"
    assert result.consumed_minutes == 0
    assert result.candidate_state.entity_attributes["character:player"] == {
        "energy": 40,
        "progress": 95,
    }
    assert original.entity_attributes["character:player"] == {
        "energy": 40,
        "progress": 95,
    }


def test_same_location_uses_authoritative_presence_not_cached_worldstate_presence() -> None:
    world = make_world()
    original = make_state(cached_npc_location="elsewhere")
    request = make_request("transfer", target=True)
    proposal = make_proposal(request, "transfer")
    context, preconditions = make_validated_context(world, original, request, proposal)

    assert context.npc_presence_by_id["npc-1"].location_id == "square"

    result = ActionExecutor().execute(context, request, proposal, preconditions)

    assert result.status == "accepted"
    assert result.outcome == "success"
    assert result.consumed_minutes == 15
    assert result.candidate_state.entity_attributes["character:player"]["energy"] == 30
    assert result.candidate_state.entity_attributes["character:npc-1"]["energy"] == 40
    # The handler changes only mechanics attributes; it neither rewrites the cache nor time.
    assert result.candidate_state.npc_presence[0].location_id == "elsewhere"
    assert result.candidate_state.minute_of_day == original.minute_of_day
    assert original.entity_attributes["character:player"]["energy"] == 40
    assert original.entity_attributes["character:npc-1"]["energy"] == 30


def test_rule_handler_can_target_a_faction_mechanics_entity() -> None:
    world = make_world()
    original = make_state()
    request = make_request(
        "donate",
        target_ref=EntityRef(kind="faction", id="guild"),
    )
    proposal = make_proposal(request, "donate")
    context, preconditions = make_validated_context(world, original, request, proposal)

    result = ActionExecutor().execute(context, request, proposal, preconditions)

    assert result.status == "accepted"
    assert result.outcome == "success"
    assert result.consumed_minutes == 10
    assert result.candidate_state.entity_attributes["character:player"]["energy"] == 35
    assert result.candidate_state.entity_attributes["faction:guild"]["energy"] == 30
    assert original.entity_attributes["character:player"]["energy"] == 40
    assert original.entity_attributes["faction:guild"]["energy"] == 25


def test_rule_handler_honors_versioned_self_target_policy_from_preconditions() -> None:
    world = make_world()
    original = make_state()
    request = make_request(
        "self_focus",
        target_ref=EntityRef(kind="character", id="player"),
    )
    proposal = make_proposal(request, "self_focus")
    context, preconditions = make_validated_context(world, original, request, proposal)

    result = ActionExecutor().execute(context, request, proposal, preconditions)

    assert result.status == "accepted"
    assert result.outcome == "success"
    assert result.candidate_state.entity_attributes["character:player"]["progress"] == 5
    assert original.entity_attributes["character:player"]["progress"] == 0


def test_same_location_rule_fails_closed_without_authoritative_presence_context() -> None:
    world = make_world()
    original = make_state(cached_npc_location="square")
    request = make_request("transfer", target=True)
    proposal = make_proposal(request, "transfer")
    context, preconditions = make_validated_context(world, original, request, proposal)
    plain_context = PlainExecutionContext(world=context.world, state=context.state)

    result = RulePackageActionHandler().handle(
        plain_context, request, proposal, preconditions
    )

    assert result.status == "blocked"
    assert result.reason_code == "presence_context_required"
    assert result.consumed_minutes == 0
    assert result.candidate_state.model_dump(mode="json") == context.state.model_dump(
        mode="json"
    )


def test_executor_returns_precondition_issue_code_without_dispatch() -> None:
    world = make_world()
    state = make_state()
    request = make_request("study")
    proposal = make_proposal(request, "study")
    context = build_action_validation_context(world, state)
    invalid = ActionPreconditionResult(
        action_id=request.action_id,
        proposal_id=proposal.proposal_id,
        issues=[
            ActionPreconditionIssue(
                code="actor_unresolved",
                field="request.actor_ref",
                message="The actor cannot be resolved.",
            )
        ],
    )

    result = ActionExecutor().execute(context, request, proposal, invalid)

    assert result.status == "blocked"
    assert result.reason_code == "actor_unresolved"
    assert result.consumed_minutes == 0
    assert result.candidate_state.model_dump(mode="json") == context.state.model_dump(
        mode="json"
    )


def test_unimplemented_payload_kind_is_blocked_until_its_handler_task() -> None:
    world = make_world()
    state = make_state()
    request = ActionRequest(
        action_id="interaction-003",
        intent="Talk to the companion",
        actor_ref=EntityRef(kind="character", id="npc-1"),
        requested_by="npc",
        expected_turn_index=3,
    )
    proposal = ActionProposal(
        proposal_id="interaction-proposal-003",
        action_id=request.action_id,
        action_kind="npc.interaction",
        payload={
            "kind": "interaction",
            "interaction_kind": "conversation",
            "summary": "Start a conversation",
        },
    )
    context = build_action_validation_context(world, state)
    preconditions = ActionPreconditionResult(
        action_id=request.action_id,
        proposal_id=proposal.proposal_id,
    )

    result = ActionExecutor().execute(context, request, proposal, preconditions)

    assert result.status == "blocked"
    assert result.reason_code == "handler_unavailable"
    assert result.consumed_minutes == 0
    assert result.candidate_state.model_dump(mode="json") == context.state.model_dump(
        mode="json"
    )


def test_rule_action_seed_is_deterministic_for_the_same_trusted_request(monkeypatch) -> None:
    import hashlib

    from app.services import action_executor as action_executor_module

    seeds: list[int] = []
    original_execute_action = action_executor_module.execute_action

    def capture_seed(package, current, rule_request, *, seed):
        seeds.append(seed)
        return original_execute_action(
            package, current, rule_request, seed=seed
        )

    monkeypatch.setattr(action_executor_module, "execute_action", capture_seed)

    world = make_world(success_percent=50)
    original = make_state()
    request = make_request("study")
    proposal = make_proposal(request, "study")
    context, preconditions = make_validated_context(world, original, request, proposal)
    executor = ActionExecutor()

    first = executor.execute(context, request, proposal, preconditions)
    second = executor.execute(context, request, proposal, preconditions)

    expected_seed_material = (
        f"{world.id}:{request.expected_turn_index + 1}:{proposal.payload.rule_id}"
    ).encode("utf-8")
    expected_seed = int.from_bytes(
        hashlib.sha256(expected_seed_material).digest()[:8], "big"
    )

    assert seeds == [expected_seed, expected_seed]
    assert first.model_dump(mode="json") == second.model_dump(mode="json")


def test_executor_rejects_cross_request_proposal_correlation() -> None:
    world = make_world()
    state = make_state()
    request = make_request("study")
    proposal = make_proposal(request, "study").model_copy(
        update={"action_id": "different-action"}
    )
    context = build_action_validation_context(world, state)
    preconditions = ActionPreconditionResult(
        action_id=request.action_id,
        proposal_id=proposal.proposal_id,
    )

    with pytest.raises(ValueError, match="action_id"):
        ActionExecutor().execute(context, request, proposal, preconditions)



class WrongCorrelationHandler:
    def handle(self, context, request, proposal, precondition_result):
        wrong_preconditions = ActionPreconditionResult(
            action_id="wrong-action",
            proposal_id="wrong-proposal",
        )
        return ActionExecutionResult(
            action_id="wrong-action",
            proposal_id="wrong-proposal",
            precondition_result=wrong_preconditions,
            status="blocked",
            reason_code="handler_blocked",
            candidate_state=context.state.model_copy(deep=True),
        )


def test_executor_rejects_handler_result_with_wrong_correlation() -> None:
    world = make_world()
    state = make_state()
    request = make_request("study")
    proposal = make_proposal(request, "study")
    context, preconditions = make_validated_context(world, state, request, proposal)
    executor = ActionExecutor(handlers={"rule": WrongCorrelationHandler()})

    with pytest.raises(ValueError, match="handler result action_id"):
        executor.execute(context, request, proposal, preconditions)



def test_rule_package_v1_preserves_legacy_importance_and_rejects_undefined_parameters() -> None:
    world = make_world()
    state = make_state()
    request = make_request("study")
    legacy = RuleActionProposal(
        action_id="study",
        summary="按既有玩家规则执行学习行动。",
        importance=4,
    )
    proposal = adapt_rule_action_proposal(
        legacy, request, build_legacy_entity_catalog(world)
    )
    assert isinstance(proposal.payload, RuleActionPayload)
    assert proposal.payload.parameters == [ActionParameter(key="importance", value=4)]
    context, preconditions = make_validated_context(world, state, request, proposal)

    accepted = ActionExecutor().execute(context, request, proposal, preconditions)

    assert accepted.status == "accepted"
    assert accepted.outcome == "success"
    assert accepted.candidate_state.entity_attributes["character:player"] == {
        "energy": 20,
        "progress": 10,
    }

    unsupported = make_proposal(request, "study").model_copy(
        update={
            "payload": RuleActionPayload(
                rule_id="study",
                parameters=[ActionParameter(key="difficulty", value="hard")],
            )
        }
    )
    unsupported_context = build_action_validation_context(world, state)
    unsupported_preconditions = ActionPreconditionResult(
        action_id=request.action_id,
        proposal_id=unsupported.proposal_id,
    )
    blocked = ActionExecutor().execute(
        unsupported_context, request, unsupported, unsupported_preconditions
    )

    assert blocked.status == "blocked"
    assert blocked.reason_code == "rule_parameters_unsupported"
    assert blocked.candidate_state.model_dump(mode="json") == (
        unsupported_context.state.model_dump(mode="json")
    )


def test_rule_package_v1_rejects_unsupported_participants() -> None:
    world = make_world()
    state = make_state()
    participant = EntityRef(kind="character", id="npc-1")
    request = ActionRequest(
        action_id="action-with-participant",
        intent="Execute a rule with an unsupported participant",
        actor_ref=EntityRef(kind="character", id="player"),
        participant_refs=[participant],
        requested_by="player",
        expected_turn_index=3,
        rule_version=1,
    )
    proposal = ActionProposal(
        proposal_id="proposal-with-participant",
        action_id=request.action_id,
        action_kind="player.rule",
        participant_refs=[participant],
        payload={"kind": "rule", "rule_id": "study"},
    )
    context = build_action_validation_context(world, state)
    preconditions = ActionPreconditionResult(
        action_id=request.action_id,
        proposal_id=proposal.proposal_id,
    )

    result = ActionExecutor().execute(context, request, proposal, preconditions)

    assert result.status == "blocked"
    assert result.reason_code == "rule_participants_unsupported"
    assert result.consumed_minutes == 0
    assert result.candidate_state.model_dump(mode="json") == context.state.model_dump(
        mode="json"
    )


def test_rule_handler_sanitizes_invalid_saved_attributes_on_private_candidate() -> None:
    world = make_world()
    original = make_state(energy=101)
    request = make_request("study")
    proposal = make_proposal(request, "study")
    context, preconditions = make_validated_context(world, original, request, proposal)

    result = ActionExecutor().execute(context, request, proposal, preconditions)

    assert result.status == "accepted"
    assert result.outcome == "success"
    assert result.candidate_state.entity_attributes["character:player"] == {
        "energy": 20,
        "progress": 10,
    }
    assert any("energy 无效，已恢复默认值" in warning for warning in result.warnings)
    assert original.entity_attributes["character:player"]["energy"] == 101
    assert context.state.entity_attributes["character:player"]["energy"] == 101


def test_rule_handler_materializes_legacy_attribute_defaults_on_private_candidate() -> None:
    world = make_world()
    original = WorldState(
        turn_index=3,
        day_index=1,
        minute_of_day=480,
        current_location_id="square",
    )
    request = make_request("study")
    proposal = make_proposal(request, "study")
    context, preconditions = make_validated_context(world, original, request, proposal)

    result = ActionExecutor().execute(context, request, proposal, preconditions)

    assert result.status == "accepted"
    assert result.candidate_state.entity_attributes["character:player"] == {
        "energy": 20,
        "progress": 10,
    }
    # Empty saved state uses the package default, not make_state's balances.
    assert result.candidate_state.entity_attributes["character:npc-1"] == {
        "energy": 40,
        "progress": 0,
    }
    assert result.candidate_state.entity_attributes["faction:guild"] == {
        "energy": 40,
        "progress": 0,
    }
    assert original.entity_attributes == {}


def test_rule_action_request_accepts_maximum_type_qualified_entity_key() -> None:
    from app.services.rule_engine import RuleActionRequest

    key = f"{'k' * 48}:{'i' * 96}"
    assert len(key) == 145
    request = RuleActionRequest(rule_id="study", actor_id=key, target_id=key)
    assert request.actor_id == key
    assert request.target_id == key


class MutatingHandler:
    def handle(self, context, request, proposal, precondition_result):
        context.state.turn_index += 1
        return ActionExecutionResult(
            action_id=request.action_id,
            proposal_id=proposal.proposal_id,
            precondition_result=precondition_result,
            status="blocked",
            reason_code="mutated",
            candidate_state=context.state.model_copy(deep=True),
        )


def test_executor_rejects_handler_that_mutates_supplied_context_state() -> None:
    world = make_world()
    state = make_state()
    request = make_request("study")
    proposal = make_proposal(request, "study")
    context, preconditions = make_validated_context(world, state, request, proposal)
    executor = ActionExecutor(handlers={"rule": MutatingHandler()})

    with pytest.raises(ValueError, match="handler mutated the supplied context state"):
        executor.execute(context, request, proposal, preconditions)


class ChangedBlockedCandidateHandler:
    def handle(self, context, request, proposal, precondition_result):
        candidate = context.state.model_copy(deep=True)
        candidate.turn_index += 1
        return ActionExecutionResult(
            action_id=request.action_id,
            proposal_id=proposal.proposal_id,
            precondition_result=precondition_result,
            status="blocked",
            reason_code="changed_candidate",
            candidate_state=candidate,
        )


def test_executor_rejects_blocked_handler_result_that_changes_candidate_state() -> None:
    world = make_world()
    state = make_state()
    request = make_request("study")
    proposal = make_proposal(request, "study")
    context, preconditions = make_validated_context(world, state, request, proposal)
    executor = ActionExecutor(handlers={"rule": ChangedBlockedCandidateHandler()})

    with pytest.raises(ValueError, match="blocked handler result changed the candidate state"):
        executor.execute(context, request, proposal, preconditions)
