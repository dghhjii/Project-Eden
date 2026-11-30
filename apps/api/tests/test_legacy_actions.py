import pytest
from pydantic import ValidationError

from app.compat.legacy_actions import (
    adapt_faction_action_proposal,
    adapt_npc_action_proposal,
    adapt_npc_interaction_proposal,
    adapt_rule_action_proposal,
)
from app.domain.actions import (
    ActionProposal,
    ActionRequest,
    GroupOperationActionPayload,
    InteractionActionPayload,
    PlanStepActionPayload,
    RuleActionPayload,
)
from app.domain.entities import EntityCatalog, EntityDefinition, EntityRef
from app.schemas import (
    FactionActionProposal,
    NPCActionProposal,
    NPCInteractionProposal,
    RuleActionProposal,
)


def make_catalog(*extra_refs: EntityRef) -> EntityCatalog:
    refs = [
        EntityRef(kind="character", id="lyra"),
        EntityRef(kind="character", id="mira"),
        EntityRef(kind="character", id="noah"),
        EntityRef(kind="faction", id="archive-guild"),
        EntityRef(kind="faction", id="harbor-union"),
        EntityRef(kind="location", id="harbor"),
        EntityRef(kind="location", id="archive"),
        EntityRef(kind="location", id="engineering"),
        EntityRef(kind="device", id="reactor"),
        *extra_refs,
    ]
    unique = {ref.storage_key: ref for ref in refs}
    return EntityCatalog(
        definitions=[
            EntityDefinition(ref=ref, name=f"{ref.kind}:{ref.id}")
            for ref in unique.values()
        ]
    )


def make_request(
    *,
    actor_ref: EntityRef,
    requested_by: str,
    target_refs: list[EntityRef] | None = None,
    participant_refs: list[EntityRef] | None = None,
    location_ref: EntityRef | None = None,
    evidence_event_ids: list[str] | None = None,
    action_id: str = "turn-4-action-001",
    rule_version: int | None = None,
) -> ActionRequest:
    return ActionRequest(
        action_id=action_id,
        intent="执行一个经过可信上下文绑定的行动",
        actor_ref=actor_ref,
        target_refs=target_refs or [],
        participant_refs=participant_refs or [],
        location_ref=location_ref,
        requested_by=requested_by,
        evidence_event_ids=evidence_event_ids or [],
        expected_turn_index=4,
        rule_version=rule_version,
    )


def parameter_values(payload) -> dict[str, object]:
    return {item.key: item.value for item in payload.parameters}


def test_player_rule_action_adapter_preserves_rule_id_and_resolves_qualified_target() -> None:
    catalog = make_catalog()
    legacy = RuleActionProposal(
        action_id="inspect_reactor",
        target_entity_id="device:reactor",
        location_id="engineering",
        summary="检查反应堆的异常读数。",
        importance=3,
    )
    request = make_request(
        actor_ref=EntityRef(kind="character", id="lyra"),
        requested_by="player",
        target_refs=[EntityRef(kind="device", id="reactor")],
        location_ref=EntityRef(kind="location", id="engineering"),
        rule_version=1,
    )
    original = legacy.model_dump()

    adapted = adapt_rule_action_proposal(legacy, request, catalog)

    assert isinstance(adapted.payload, RuleActionPayload)
    assert adapted.action_id == request.action_id
    assert adapted.action_kind == "player.rule"
    assert adapted.target_refs == request.target_refs
    assert adapted.location_ref == request.location_ref
    assert adapted.payload.rule_id == "inspect_reactor"
    assert parameter_values(adapted.payload) == {"importance": 3}
    assert adapted.decision_metadata.source == "legacy_adapter"
    assert legacy.model_dump() == original


def test_player_rule_action_adapter_defers_self_target_authorization_to_rule_validator() -> None:
    catalog = make_catalog()
    actor = EntityRef(kind="character", id="lyra")
    legacy = RuleActionProposal(
        action_id="self_check",
        target_entity_id="character:lyra",
        summary="检查自身状态。",
    )
    request = make_request(
        actor_ref=actor,
        requested_by="player",
        target_refs=[actor],
        rule_version=1,
    )

    adapted = adapt_rule_action_proposal(legacy, request, catalog)

    assert adapted.action_kind == "player.rule"
    assert adapted.target_refs == [actor]
    assert adapted.payload.rule_id == "self_check"
    # Conversion does not authorize the action. F2.3 resolves the actual
    # RulePackage and rejects it unless distinct_target=False.


def test_player_rule_action_adapter_resolves_unique_unqualified_target_id() -> None:
    catalog = make_catalog()
    legacy = RuleActionProposal(
        action_id="inspect_reactor",
        target_entity_id="reactor",
        summary="检查设备。",
    )
    request = make_request(
        actor_ref=EntityRef(kind="character", id="lyra"),
        requested_by="player",
        rule_version=1,
        target_refs=[EntityRef(kind="device", id="reactor")],
    )

    adapted = adapt_rule_action_proposal(legacy, request, catalog)

    assert adapted.target_refs == [EntityRef(kind="device", id="reactor")]


def test_player_rule_action_adapter_rejects_ambiguous_or_unknown_targets() -> None:
    catalog = make_catalog(
        EntityRef(kind="device", id="shared"),
        EntityRef(kind="character", id="shared"),
    )
    ambiguous = RuleActionProposal(
        action_id="inspect",
        target_entity_id="shared",
        summary="检查目标。",
    )
    request = make_request(
        actor_ref=EntityRef(kind="character", id="lyra"),
        requested_by="player",
        rule_version=1,
        target_refs=[EntityRef(kind="device", id="shared")],
    )
    with pytest.raises(ValueError, match="ambiguous"):
        adapt_rule_action_proposal(ambiguous, request, catalog)

    unknown = RuleActionProposal(
        action_id="inspect",
        target_entity_id="device:missing",
        summary="检查目标。",
    )
    with pytest.raises(ValueError, match="unknown target"):
        adapt_rule_action_proposal(unknown, request, catalog)


def test_player_rule_action_adapter_rejects_wrong_source_actor_location_and_rule_version() -> None:
    catalog = make_catalog()
    legacy = RuleActionProposal(
        action_id="inspect_reactor",
        location_id="engineering",
        summary="检查反应堆。",
    )
    actor = EntityRef(kind="character", id="lyra")
    location = EntityRef(kind="location", id="engineering")

    with pytest.raises(ValueError, match="requested_by"):
        adapt_rule_action_proposal(
            legacy,
            make_request(actor_ref=actor, requested_by="npc", location_ref=location),
            catalog,
        )

    with pytest.raises(ValueError, match="location"):
        adapt_rule_action_proposal(
            legacy,
            make_request(
                actor_ref=actor,
                requested_by="player",
                rule_version=1,
                location_ref=EntityRef(kind="location", id="harbor"),
            ),
            catalog,
        )

    with pytest.raises(ValueError, match="rule version"):
        adapt_rule_action_proposal(
            legacy,
            make_request(
                actor_ref=actor,
                requested_by="player",
                location_ref=location,
                rule_version=2,
            ),
            catalog,
        )


def test_npc_plan_step_adapter_preserves_status_progress_travel_and_evidence() -> None:
    catalog = make_catalog()
    legacy = NPCActionProposal(
        id="lyra-map-step-2",
        character_id="lyra",
        plan_id="map-investigation",
        step_id="question-mira",
        action_type="conversation",
        status="completed",
        progress=100,
        summary="莉雅向米拉核实了星图副本的去向。",
        source_event_id="opening-event",
        travel_minutes=75,
    )
    request = make_request(
        actor_ref=EntityRef(kind="character", id="lyra"),
        requested_by="npc",
        target_refs=[EntityRef(kind="character", id="mira")],
        location_ref=EntityRef(kind="location", id="archive"),
        evidence_event_ids=["opening-event"],
    )

    adapted = adapt_npc_action_proposal(legacy, request, catalog)

    assert isinstance(adapted.payload, PlanStepActionPayload)
    assert adapted.action_kind == "npc.plan_step"
    assert adapted.target_refs == request.target_refs
    assert adapted.location_ref == request.location_ref
    assert adapted.payload.plan_id == "map-investigation"
    assert adapted.payload.step_id == "question-mira"
    assert adapted.payload.operation_kind == "conversation"
    assert parameter_values(adapted.payload) == {
        "legacy_proposal_id": "lyra-map-step-2",
        "source_event_id": "opening-event",
        "status": "completed",
        "progress": 100,
        "travel_minutes": 75,
    }
    assert adapted.decision_metadata.source == "legacy_adapter"


def test_npc_plan_step_adapter_requires_matching_actor_and_authorized_evidence() -> None:
    catalog = make_catalog()
    legacy = NPCActionProposal(
        id="lyra-map-step-1",
        character_id="lyra",
        plan_id="map-investigation",
        step_id="inspect",
        action_type="investigate",
        summary="检查港口记录。",
        source_event_id="private-event",
    )
    with pytest.raises(ValueError, match="actor"):
        adapt_npc_action_proposal(
            legacy,
            make_request(
                actor_ref=EntityRef(kind="character", id="mira"),
                requested_by="npc",
                evidence_event_ids=["private-event"],
            ),
            catalog,
        )

    with pytest.raises(ValueError, match="evidence"):
        adapt_npc_action_proposal(
            legacy,
            make_request(
                actor_ref=EntityRef(kind="character", id="lyra"),
                requested_by="npc",
            ),
            catalog,
        )


def test_npc_plan_step_adapter_accepts_player_source_for_protagonist_plan() -> None:
    catalog = make_catalog()
    legacy = NPCActionProposal(
        id="lyra-player-plan-step",
        character_id="lyra",
        plan_id="map-investigation",
        step_id="inspect",
        action_type="investigate",
        summary="莉雅推进自己的调查计划。",
        source_event_id="opening-event",
    )
    request = make_request(
        actor_ref=EntityRef(kind="character", id="lyra"),
        requested_by="player",
        evidence_event_ids=["opening-event"],
    )

    adapted = adapt_npc_action_proposal(legacy, request, catalog)

    assert isinstance(adapted.payload, PlanStepActionPayload)
    assert adapted.action_kind == "npc.plan_step"
    assert adapted.action_id == request.action_id


def test_npc_plan_step_adapter_rejects_untrusted_extra_participants() -> None:
    catalog = make_catalog()
    legacy = NPCActionProposal(
        id="lyra-step",
        character_id="lyra",
        plan_id="plan",
        step_id="step",
        action_type="investigate",
        summary="调查。",
        source_event_id="opening-event",
    )
    request = make_request(
        actor_ref=EntityRef(kind="character", id="lyra"),
        requested_by="npc",
        participant_refs=[EntityRef(kind="character", id="mira")],
        evidence_event_ids=["opening-event"],
    )
    with pytest.raises(ValueError, match="extra participants"):
        adapt_npc_action_proposal(legacy, request, catalog)


def test_npc_interaction_adapter_preserves_actor_target_location_and_causes() -> None:
    catalog = make_catalog()
    legacy = NPCInteractionProposal(
        id="lyra-mira-conversation",
        actor_character_id="lyra",
        target_character_id="mira",
        location_id="harbor",
        interaction_type="conversation",
        summary="莉雅与米拉讨论了共同知晓的港口异常。",
        caused_by_event_ids=["opening-event"],
        importance=4,
    )
    request = make_request(
        actor_ref=EntityRef(kind="character", id="lyra"),
        requested_by="npc",
        target_refs=[EntityRef(kind="character", id="mira")],
        location_ref=EntityRef(kind="location", id="harbor"),
        evidence_event_ids=["opening-event"],
    )

    adapted = adapt_npc_interaction_proposal(legacy, request, catalog)

    assert isinstance(adapted.payload, InteractionActionPayload)
    assert adapted.action_kind == "npc.interaction"
    assert adapted.target_refs == [EntityRef(kind="character", id="mira")]
    assert adapted.location_ref == EntityRef(kind="location", id="harbor")
    assert adapted.payload.interaction_kind == "conversation"
    assert adapted.payload.summary == legacy.summary
    assert adapted.payload.caused_by_event_ids == ["opening-event"]
    assert parameter_values(adapted.payload) == {
        "legacy_proposal_id": "lyra-mira-conversation",
        "importance": 4,
    }


def test_npc_interaction_adapter_rejects_wrong_target_location_or_cause() -> None:
    catalog = make_catalog()
    legacy = NPCInteractionProposal(
        id="lyra-mira-conversation",
        actor_character_id="lyra",
        target_character_id="mira",
        location_id="harbor",
        summary="讨论共同证据。",
        caused_by_event_ids=["opening-event"],
    )
    actor = EntityRef(kind="character", id="lyra")

    with pytest.raises(ValueError, match="targets"):
        adapt_npc_interaction_proposal(
            legacy,
            make_request(
                actor_ref=actor,
                requested_by="npc",
                target_refs=[EntityRef(kind="character", id="noah")],
                location_ref=EntityRef(kind="location", id="harbor"),
                evidence_event_ids=["opening-event"],
            ),
            catalog,
        )

    with pytest.raises(ValueError, match="location"):
        adapt_npc_interaction_proposal(
            legacy,
            make_request(
                actor_ref=actor,
                requested_by="npc",
                target_refs=[EntityRef(kind="character", id="mira")],
                location_ref=EntityRef(kind="location", id="archive"),
                evidence_event_ids=["opening-event"],
            ),
            catalog,
        )

    with pytest.raises(ValueError, match="evidence"):
        adapt_npc_interaction_proposal(
            legacy,
            make_request(
                actor_ref=actor,
                requested_by="npc",
                target_refs=[EntityRef(kind="character", id="mira")],
                location_ref=EntityRef(kind="location", id="harbor"),
            ),
            catalog,
        )


def test_faction_adapter_keeps_group_actor_distinct_from_member_participants() -> None:
    catalog = make_catalog()
    legacy = FactionActionProposal(
        id="archive-trade-001",
        faction_id="archive-guild",
        target_faction_id="harbor-union",
        action_type="trade",
        actor_character_ids=["lyra", "mira"],
        target_character_ids=["noah"],
        location_id="harbor",
        summary="档案公会与港口联盟交换粮食和资金。",
        source_event_id="trade-trigger",
        influence_delta=1,
        cohesion_delta=2,
        resource_deltas={"粮食": -2, "资金": 2},
        target_resource_deltas={"粮食": 2, "资金": -2},
        relation_delta=3,
    )
    request = make_request(
        actor_ref=EntityRef(kind="faction", id="archive-guild"),
        requested_by="group",
        target_refs=[
            EntityRef(kind="faction", id="harbor-union"),
            EntityRef(kind="character", id="noah"),
        ],
        participant_refs=[
            EntityRef(kind="character", id="lyra"),
            EntityRef(kind="character", id="mira"),
        ],
        location_ref=EntityRef(kind="location", id="harbor"),
        evidence_event_ids=["trade-trigger"],
    )

    adapted = adapt_faction_action_proposal(legacy, request, catalog)

    assert isinstance(adapted.payload, GroupOperationActionPayload)
    assert adapted.action_kind == "group.operation"
    assert adapted.action_id == request.action_id
    assert adapted.target_refs == request.target_refs
    assert adapted.participant_refs == request.participant_refs
    assert adapted.payload.operation_kind == "trade"
    assert parameter_values(adapted.payload) == {
        "legacy_proposal_id": "archive-trade-001",
        "source_event_id": "trade-trigger",
        "influence_delta": 1,
        "cohesion_delta": 2,
        "relation_delta": 3,
    }
    assert [
        (item.resource_key, item.amount)
        for item in adapted.payload.resource_deltas
    ] == [("粮食", -2), ("资金", 2)]
    assert [
        (item.resource_key, item.amount)
        for item in adapted.payload.target_resource_deltas
    ] == [("粮食", 2), ("资金", -2)]


def test_faction_adapter_requires_group_actor_members_and_shared_evidence() -> None:
    catalog = make_catalog()
    legacy = FactionActionProposal(
        id="archive-reform",
        faction_id="archive-guild",
        action_type="internal_reform",
        actor_character_ids=["lyra"],
        summary="调整内部职责。",
        source_event_id="reform-trigger",
    )
    with pytest.raises(ValueError, match="requested_by"):
        adapt_faction_action_proposal(
            legacy,
            make_request(
                actor_ref=EntityRef(kind="faction", id="archive-guild"),
                requested_by="npc",
                participant_refs=[EntityRef(kind="character", id="lyra")],
                evidence_event_ids=["reform-trigger"],
            ),
            catalog,
        )

    with pytest.raises(ValueError, match="evidence"):
        adapt_faction_action_proposal(
            legacy,
            make_request(
                actor_ref=EntityRef(kind="faction", id="archive-guild"),
                requested_by="group",
                participant_refs=[EntityRef(kind="character", id="lyra")],
            ),
            catalog,
        )


def test_faction_adapter_canonicalizes_duplicate_member_ids_and_rejects_bad_resource_keys() -> None:
    catalog = make_catalog()
    legacy = FactionActionProposal(
        id="archive-reform",
        faction_id="archive-guild",
        action_type="internal_reform",
        actor_character_ids=["lyra", "lyra", " "],
        summary="调整内部职责。",
        source_event_id="reform-trigger",
        resource_deltas={" ": 1},
    )
    request = make_request(
        actor_ref=EntityRef(kind="faction", id="archive-guild"),
        requested_by="group",
        participant_refs=[EntityRef(kind="character", id="lyra")],
        evidence_event_ids=["reform-trigger"],
    )
    with pytest.raises(ValueError, match="resource keys"):
        adapt_faction_action_proposal(legacy, request, catalog)


def test_adapters_generate_stable_ids_and_never_mutate_legacy_proposals() -> None:
    catalog = make_catalog()
    legacy = NPCInteractionProposal(
        id="stable-id",
        actor_character_id="lyra",
        target_character_id="mira",
        location_id="harbor",
        summary="讨论共同证据。",
        caused_by_event_ids=["opening-event"],
    )
    request = make_request(
        actor_ref=EntityRef(kind="character", id="lyra"),
        requested_by="npc",
        target_refs=[EntityRef(kind="character", id="mira")],
        location_ref=EntityRef(kind="location", id="harbor"),
        evidence_event_ids=["opening-event"],
    )
    before = legacy.model_dump()

    first = adapt_npc_interaction_proposal(legacy, request, catalog)
    second = adapt_npc_interaction_proposal(legacy, request, catalog)

    assert first.proposal_id == second.proposal_id
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert legacy.model_dump() == before


def test_action_proposal_validation_rejects_unrequested_target_participant_and_location() -> None:
    request = make_request(
        actor_ref=EntityRef(kind="character", id="lyra"),
        requested_by="player",
        target_refs=[EntityRef(kind="device", id="reactor")],
        participant_refs=[EntityRef(kind="character", id="mira")],
        location_ref=EntityRef(kind="location", id="engineering"),
    )

    base = {
        "proposal_id": "proposal-injection",
        "action_id": request.action_id,
        "action_kind": "rule.inspect",
        "payload": {"kind": "rule", "rule_id": "inspect"},
    }
    with pytest.raises(ValueError, match="unrequested target"):
        ActionProposal.model_validate({
            **base,
            "target_refs": [{"kind": "character", "id": "noah"}],
        }).validate_for_request(request)

    with pytest.raises(ValueError, match="unrequested participant"):
        ActionProposal.model_validate({
            **base,
            "participant_refs": [{"kind": "character", "id": "noah"}],
        }).validate_for_request(request)

    with pytest.raises(ValueError, match="unrequested location"):
        ActionProposal.model_validate({
            **base,
            "location_ref": {"kind": "location", "id": "harbor"},
        }).validate_for_request(request)


def test_action_proposal_rejects_non_catalog_references_before_legacy_adaptation() -> None:
    catalog = make_catalog()
    legacy = NPCInteractionProposal(
        id="unknown-target",
        actor_character_id="lyra",
        target_character_id="noah",
        location_id="harbor",
        summary="讨论共同证据。",
    )
    request = make_request(
        actor_ref=EntityRef(kind="character", id="lyra"),
        requested_by="npc",
        target_refs=[EntityRef(kind="character", id="noah")],
        location_ref=EntityRef(kind="location", id="harbor"),
    )
    reduced_catalog = EntityCatalog(
        definitions=[
            definition for definition in catalog.definitions
            if definition.ref != EntityRef(kind="character", id="noah")
        ]
    )

    with pytest.raises(ValueError, match="outside the world catalog"):
        adapt_npc_interaction_proposal(legacy, request, reduced_catalog)


def test_group_operation_resource_delta_payload_is_strict_and_unique() -> None:
    with pytest.raises(ValidationError, match="unique"):
        GroupOperationActionPayload(
            operation_kind="trade",
            summary="交换资源。",
            resource_deltas=[
                {"resource_key": "粮食", "amount": -1},
                {"resource_key": "粮食", "amount": 1},
            ],
        )



def test_faction_adapter_normalizes_resource_keys_like_legacy_state_engine() -> None:
    catalog = make_catalog()
    legacy = FactionActionProposal(
        id="archive-resource-update",
        faction_id="archive-guild",
        action_type="internal_reform",
        actor_character_ids=["lyra"],
        summary="调整资源记录。",
        source_event_id="reform-trigger",
        resource_deltas={" 粮食 ": 2},
    )
    request = make_request(
        actor_ref=EntityRef(kind="faction", id="archive-guild"),
        requested_by="group",
        participant_refs=[EntityRef(kind="character", id="lyra")],
        evidence_event_ids=["reform-trigger"],
    )

    adapted = adapt_faction_action_proposal(legacy, request, catalog)

    assert [
        (item.resource_key, item.amount)
        for item in adapted.payload.resource_deltas
    ] == [("粮食", 2)]



def test_player_rule_action_adapter_rejects_whitespace_only_explicit_location() -> None:
    catalog = make_catalog()
    legacy = RuleActionProposal(
        action_id="inspect_reactor",
        location_id=" ",
        summary="检查设备。",
    )
    request = make_request(
        actor_ref=EntityRef(kind="character", id="lyra"),
        requested_by="player",
        rule_version=1,
    )

    with pytest.raises(ValueError, match="whitespace"):
        adapt_rule_action_proposal(legacy, request, catalog)



def test_faction_adapter_preserves_blank_optional_location_as_unset() -> None:
    catalog = make_catalog()
    legacy = FactionActionProposal(
        id="archive-internal-reform",
        faction_id="archive-guild",
        action_type="internal_reform",
        actor_character_ids=["lyra"],
        location_id=" ",
        summary="调整内部职责。",
        source_event_id="reform-trigger",
    )
    request = make_request(
        actor_ref=EntityRef(kind="faction", id="archive-guild"),
        requested_by="group",
        participant_refs=[EntityRef(kind="character", id="lyra")],
        location_ref=None,
        evidence_event_ids=["reform-trigger"],
    )

    adapted = adapt_faction_action_proposal(legacy, request, catalog)

    assert adapted.location_ref is None
