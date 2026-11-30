import math

import pytest
from pydantic import ValidationError

from app.domain.actions import (
    ActionDecisionMetadata,
    ActionValidationPolicy,
    ActionParameter,
    ActionProposal,
    ActionRequest,
    GroupOperationActionPayload,
    InteractionActionPayload,
    PlanStepActionPayload,
    RuleActionPayload,
)
from app.domain.entities import EntityRef


def make_request(**overrides) -> ActionRequest:
    data = {
        "action_id": "act-001",
        "intent": "检查空间站反应堆的异常读数",
        "actor_ref": {"kind": "crew_member", "id": "pilot"},
        "target_refs": [{"kind": "device", "id": "reactor"}],
        "participant_refs": [{"kind": "android", "id": "unit-7"}],
        "location_ref": {"kind": "location", "id": "engineering"},
        "requested_by": "player",
        "evidence_event_ids": ["event-001"],
        "expected_turn_index": 7,
        "rule_version": 1,
    }
    data.update(overrides)
    return ActionRequest.model_validate(data)


def make_proposal(**overrides) -> ActionProposal:
    data = {
        "proposal_id": "proposal-001",
        "action_id": "act-001",
        "action_kind": "rule.inspect_reactor",
        "target_refs": [{"kind": "device", "id": "reactor"}],
        "participant_refs": [{"kind": "android", "id": "unit-7"}],
        "location_ref": {"kind": "location", "id": "engineering"},
        "payload": {
            "kind": "rule",
            "rule_id": "inspect_reactor",
            "parameters": [{"key": "depth", "value": 2}],
        },
        "rationale": "检查目标设备的状态。",
        "decision_metadata": {
            "source": "decision_model",
            "confidence": 0.92,
            "route_reason": "structured candidate",
        },
    }
    data.update(overrides)
    return ActionProposal.model_validate(data)


def test_action_request_keeps_trusted_context_and_is_genre_neutral() -> None:
    request = make_request()

    assert request.actor_ref == EntityRef(kind="crew_member", id="pilot")
    assert request.target_refs == [EntityRef(kind="device", id="reactor")]
    assert request.location_ref == EntityRef(kind="location", id="engineering")
    assert request.requested_by == "player"
    assert request.evidence_event_ids == ["event-001"]
    assert request.expected_turn_index == 7
    assert request.rule_version == 1


@pytest.mark.parametrize(
    ("actor_kind", "target_kind", "participant_kind"),
    [
        ("student", "club", "teacher"),
        ("wizard", "artifact", "familiar"),
        ("android", "starship", "crew_member"),
        ("employee", "building", "manager"),
        ("survivor", "shelter", "medic"),
    ],
)
def test_action_request_supports_different_genre_entity_kinds(
    actor_kind: str, target_kind: str, participant_kind: str
) -> None:
    request = make_request(
        actor_ref={"kind": actor_kind, "id": "actor"},
        target_refs=[{"kind": target_kind, "id": "target"}],
        participant_refs=[{"kind": participant_kind, "id": "participant"}],
    )

    assert request.actor_ref.kind == actor_kind
    assert request.target_refs[0].kind == target_kind
    assert request.participant_refs[0].kind == participant_kind


def test_action_request_rejects_duplicate_targets_and_actor_participants_but_allows_versioned_player_self_target() -> None:
    with pytest.raises(ValidationError, match="distinct"):
        make_request(
            target_refs=[
                {"kind": "device", "id": "reactor"},
                {"kind": "device", "id": "reactor"},
            ]
        )

    with pytest.raises(ValidationError, match="distinct"):
        make_request(
            participant_refs=[{"kind": "crew_member", "id": "pilot"}]
        )

    # Actor-as-target is a valid trusted request shape for a versioned player
    # RulePackage action. The proposal still needs a backend-built policy.
    self_target = make_request(
        target_refs=[{"kind": "crew_member", "id": "pilot"}],
        participant_refs=[],
    )
    assert self_target.target_refs == [self_target.actor_ref]

    with pytest.raises(ValidationError, match="distinct"):
        make_request(
            requested_by="npc",
            actor_ref={"kind": "crew_member", "id": "pilot"},
            target_refs=[{"kind": "crew_member", "id": "pilot"}],
            participant_refs=[],
        )

    with pytest.raises(ValidationError, match="rule_version"):
        make_request(
            rule_version=None,
            target_refs=[{"kind": "crew_member", "id": "pilot"}],
            participant_refs=[],
        )


def test_action_request_validates_location_and_evidence_references() -> None:
    with pytest.raises(ValidationError, match="location"):
        make_request(location_ref={"kind": "device", "id": "reactor"})

    with pytest.raises(ValidationError, match="unique"):
        make_request(evidence_event_ids=["event-001", "event-001"])

    with pytest.raises(ValidationError, match="1 to 96"):
        make_request(evidence_event_ids=[" "])

    with pytest.raises(ValidationError, match="1 to 96"):
        make_request(evidence_event_ids=["x" * 97])


def test_action_request_rejects_blank_intent_and_invalid_ids() -> None:
    with pytest.raises(ValidationError, match="blank"):
        make_request(intent="   ")

    with pytest.raises(ValidationError, match="action_id"):
        make_request(action_id="bad action id")

    with pytest.raises(ValidationError):
        make_request(expected_turn_index=-1)

    with pytest.raises(ValidationError):
        make_request(rule_version=0)


def test_action_request_rejects_untrusted_extra_fields() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        make_request(payload={"kind": "rule", "rule_id": "inspect"})


@pytest.mark.parametrize(
    ("payload", "expected_type"),
    [
        (
            {
                "kind": "rule",
                "rule_id": "inspect_reactor",
                "parameters": [{"key": "depth", "value": 2}],
            },
            RuleActionPayload,
        ),
        (
            {
                "kind": "interaction",
                "interaction_kind": "conversation",
                "summary": "询问值班员",
            },
            InteractionActionPayload,
        ),
        (
            {
                "kind": "plan_step",
                "plan_id": "pilot-investigation",
                "step_id": "inspect-console",
                "operation_kind": "investigate",
                "parameters": [{"key": "focus", "value": "console"}],
            },
            PlanStepActionPayload,
        ),
        (
            {
                "kind": "group_operation",
                "operation_kind": "trade",
                "summary": "交换能源",
                "parameters": [
                    {"key": "amount", "value": 10},
                    {
                        "key": "resource_ref",
                        "value": {"kind": "resource", "id": "energy"},
                    },
                ],
            },
            GroupOperationActionPayload,
        ),
    ],
)
def test_action_proposal_uses_discriminated_typed_payloads(payload, expected_type) -> None:
    proposal = make_proposal(payload=payload)

    assert isinstance(proposal.payload, expected_type)
    assert proposal.action_kind == "rule.inspect_reactor"


def test_action_proposal_round_trips_typed_payload_without_losing_refs() -> None:
    proposal = make_proposal(
        payload={
            "kind": "group_operation",
            "operation_kind": "trade",
            "summary": "转移能源",
            "parameters": [
                {
                    "key": "resource_ref",
                    "value": {"kind": "resource", "id": "energy"},
                },
                {"key": "amount", "value": 12.5},
            ],
        }
    )

    restored = ActionProposal.model_validate(proposal.model_dump(mode="json"))

    assert restored == proposal
    assert restored.payload.parameters[0].value == EntityRef(
        kind="resource", id="energy"
    )


def test_action_proposal_rejects_unknown_or_untyped_payloads() -> None:
    with pytest.raises(ValidationError):
        make_proposal(payload={"kind": "execute_python", "code": "print(1)"})

    with pytest.raises(ValidationError):
        make_proposal(
            payload={
                "kind": "rule",
                "rule_id": "inspect_reactor",
                "untyped_payload": {"arbitrary": "data"},
            }
        )


def test_action_proposal_rejects_trusted_fields_from_model_output() -> None:
    with pytest.raises(ValidationError, match="actor_ref"):
        make_proposal(
            actor_ref={"kind": "character", "id": "spoofed-actor"}
        )

    with pytest.raises(ValidationError, match="evidence_event_ids"):
        make_proposal(evidence_event_ids=["invented-event"])

    with pytest.raises(ValidationError, match="requested_by"):
        make_proposal(requested_by="player")

    with pytest.raises(ValidationError, match="expected_turn_index"):
        make_proposal(expected_turn_index=7)

    with pytest.raises(ValidationError, match="rule_version"):
        make_proposal(rule_version=1)


def test_action_proposal_correlation_and_actor_binding_are_checked() -> None:
    request = make_request()
    proposal = make_proposal()

    assert proposal.validate_for_request(request) is proposal

    mismatched = make_proposal(action_id="another-action")
    with pytest.raises(ValueError, match="does not match"):
        mismatched.validate_for_request(request)

    actor_spoof = make_proposal(
        target_refs=[{"kind": "crew_member", "id": "pilot"}],
        participant_refs=[],
    )
    with pytest.raises(ValueError, match="trusted actor"):
        actor_spoof.validate_for_request(request)


def test_action_proposal_validates_action_kind_location_and_decision_metadata() -> None:
    with pytest.raises(ValidationError, match="action_kind"):
        make_proposal(action_kind="Rule.Execute")

    with pytest.raises(ValidationError, match="location"):
        make_proposal(location_ref={"kind": "device", "id": "reactor"})

    with pytest.raises(ValidationError):
        make_proposal(decision_metadata={"confidence": 1.1})

    with pytest.raises(ValidationError):
        make_proposal(decision_metadata={"confidence": -0.1})


def test_action_parameters_are_bounded_typed_and_unique() -> None:
    parameter = ActionParameter(
        key="target_ref",
        value=EntityRef(kind="device", id="reactor"),
    )
    assert parameter.value.storage_key == "device:reactor"

    with pytest.raises(ValidationError):
        ActionParameter(key="Invalid Key", value=1)

    with pytest.raises(ValidationError):
        ActionParameter(key="nested", value={"arbitrary": "object"})

    with pytest.raises(ValidationError):
        ActionParameter(key="array", value=[1, 2])

    with pytest.raises(ValidationError):
        ActionParameter(key="non_finite", value=math.nan)

    with pytest.raises(ValidationError):
        ActionParameter(key="blank", value="   ")

    with pytest.raises(ValidationError):
        RuleActionPayload(
            rule_id="inspect_reactor",
            parameters=[
                ActionParameter(key="depth", value=1),
                ActionParameter(key="depth", value=2),
            ],
        )


def test_action_proposal_rejects_duplicate_target_and_participant_refs() -> None:
    with pytest.raises(ValidationError, match="distinct"):
        make_proposal(
            target_refs=[
                {"kind": "device", "id": "reactor"},
                {"kind": "device", "id": "reactor"},
            ]
        )

    with pytest.raises(ValidationError, match="distinct"):
        make_proposal(
            participant_refs=[{"kind": "device", "id": "reactor"}]
        )



def test_action_decision_metadata_is_separate_from_action_payload() -> None:
    metadata = ActionDecisionMetadata(
        source="decision_model",
        confidence=0.75,
        route_reason="ambiguous intent requires structured interpretation",
    )
    proposal = make_proposal(decision_metadata=metadata.model_dump())

    assert proposal.decision_metadata.source == "decision_model"
    assert proposal.decision_metadata.confidence == 0.75
    assert "decision_metadata" not in proposal.payload.model_dump()



def test_decision_confidence_accepts_json_integer_and_rejects_non_finite_values() -> None:
    assert ActionDecisionMetadata(confidence=1).confidence == 1

    with pytest.raises(ValidationError):
        ActionDecisionMetadata(confidence=math.nan)


def test_rule_action_payload_preserves_existing_rule_id_identifier_compatibility() -> None:
    payload = RuleActionPayload(rule_id="LegacyAction_2")
    assert payload.rule_id == "LegacyAction_2"



def test_domain_action_request_is_distinct_from_rule_mechanics_request() -> None:
    from app.services.rule_engine import ActionRequest as RuleMechanicsRequest

    assert ActionRequest is not RuleMechanicsRequest

def test_action_proposal_self_target_requires_an_exact_trusted_rule_policy() -> None:
    request = make_request(
        actor_ref={"kind": "character", "id": "pilot"},
        target_refs=[{"kind": "character", "id": "pilot"}],
        participant_refs=[],
    )
    proposal = make_proposal(
        action_kind="player.rule",
        target_refs=[{"kind": "character", "id": "pilot"}],
        participant_refs=[],
        payload={"kind": "rule", "rule_id": "self_check"},
    )

    with pytest.raises(ValueError, match="trusted actor"):
        proposal.validate_for_request(request)

    policy = ActionValidationPolicy(
        rule_package_version=1,
        self_target_rule_id="self_check",
    )
    assert proposal.validate_for_request(request, policy=policy) is proposal
    assert proposal.validate_candidate_for_request(request) is proposal

    unrequested_target_request = make_request(
        actor_ref={"kind": "character", "id": "pilot"},
        target_refs=[],
        participant_refs=[],
    )
    with pytest.raises(ValueError, match="unrequested target"):
        proposal.validate_candidate_for_request(unrequested_target_request)

    wrong_rule = make_proposal(
        action_kind="player.rule",
        target_refs=[{"kind": "character", "id": "pilot"}],
        participant_refs=[],
        payload={"kind": "rule", "rule_id": "other_rule"},
    )
    with pytest.raises(ValueError, match="trusted actor"):
        wrong_rule.validate_for_request(request, policy=policy)

    wrong_version = make_request(
        actor_ref={"kind": "character", "id": "pilot"},
        rule_version=2,
        target_refs=[{"kind": "character", "id": "pilot"}],
        participant_refs=[],
    )
    with pytest.raises(ValueError, match="trusted actor"):
        proposal.validate_for_request(wrong_version, policy=policy)
