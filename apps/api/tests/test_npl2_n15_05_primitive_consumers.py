"""N15-05: executable positive and fail-closed consumer coverage for all 25 NPL2 primitives.

The matrix delegates to existing end-to-end/service tests only where those tests
assert the named primitive's real downstream effect. Missing negative paths are
exercised here against the owning service and must leave the candidate unchanged.
All fixtures are synthetic; API paths use Fake providers and disposable SQLite.
"""
from inspect import signature

import pytest

import test_director_opportunities as director_tests
import test_external_resource_grant as grant_tests
import test_npl_resource_debit as debit_tests
import test_npl2_capability_registry as registry_tests
import test_npl2_entity_lifecycle as entity_tests
import test_npl2_n03_social_information as social_tests
import test_npl2_n04_environment_task as environment_tests
import test_npl2_n05_constraints_scheduling as scheduling_tests
import test_npl2_resource_capabilities as resource_tests
from test_local_npc_behavior import offline  # register the shared API fixture in this module

from app.services import npl_capability_registry as registry
from app.services import npl_entity_capabilities as entity
from app.services import npl_social_information as social
from app.services import npl_environment_task as environment
from app.services import npl_constraints_scheduling as scheduling
from app.services.state_transition import StateTransitionService


EXPECTED_OPERATIONS = {
    ("resource", "grant"),
    ("resource", "debit"),
    ("resource", "transfer"),
    ("entity", "introduce"),
    ("entity", "depart"),
    ("entity", "state_change"),
    ("social", "relationship_change"),
    ("social", "membership_change"),
    ("social", "authority_change"),
    ("information", "introduce"),
    ("information", "reveal"),
    ("information", "transmit"),
    ("environment", "location_state_change"),
    ("environment", "modifier_apply"),
    ("environment", "modifier_remove"),
    ("opportunity_task", "opportunity_open"),
    ("opportunity_task", "opportunity_close"),
    ("opportunity_task", "task_introduce"),
    ("opportunity_task", "objective_change"),
    ("constraint", "apply"),
    ("constraint", "remove"),
    ("scheduling", "schedule"),
    ("scheduling", "cancel"),
    ("scheduling", "reschedule"),
    ("scheduling", "condition_watch"),
}


def _invoke(request, target, kwargs):
    """Call a proven test body with the real pytest fixtures it declares."""
    call_kwargs = dict(kwargs)
    for fixture_name in ("offline", "monkeypatch"):
        if fixture_name in signature(target).parameters and fixture_name not in call_kwargs:
            call_kwargs[fixture_name] = request.getfixturevalue(fixture_name)
    missing = set(signature(target).parameters) - set(call_kwargs)
    assert not missing, f"missing explicit test arguments for {target.__name__}: {sorted(missing)}"
    target(**call_kwargs)


def _reject_entity_phase_without_matching_review(operation):
    world, initial = entity_tests.fixture()
    state = initial.model_copy(update={"turn_index": initial.turn_index + 1}, deep=True)
    introduce, = entity.proposals_for(world, state)
    introduced, receipt = StateTransitionService.apply_director_entity_lifecycle(
        world, state, introduce,
    )
    assert receipt is not None

    if operation == "state_change":
        stage = entity_tests.advance_with_evidence(introduced, "reviewed-letter-opened")
    elif operation == "depart":
        opened = entity_tests.advance_with_evidence(introduced, "reviewed-letter-opened")
        change, = entity.proposals_for(world, opened)
        changed, changed_receipt = StateTransitionService.apply_director_entity_lifecycle(
            world, opened, change,
        )
        assert changed_receipt is not None
        stage = entity_tests.advance_with_evidence(changed, "reviewed-letter-stored")
    else:
        raise AssertionError(f"unexpected entity phase: {operation}")

    proposal, = entity.proposals_for(world, stage)
    assert proposal.payload.operation == operation
    forged = proposal.model_copy(update={
        "payload": proposal.payload.model_copy(update={"config_digest": "0" * 64}),
    })
    before = stage.model_dump_json()
    assert StateTransitionService.apply_director_entity_lifecycle(
        world, stage, forged,
    ) == (stage, None)
    assert stage.model_dump_json() == before


def _reject_information_introduction_without_actor_evidence():
    world, state = social_tests.setup()
    social_tests.contract(world, "n15-rumor", "introduce", "n15-rumor-source")
    before = state.model_dump_json()
    assert social.proposals_for(world, state) == ()
    assert state.model_dump_json() == before


def _reject_information_reveal_without_actor_evidence():
    world, state = social_tests.setup()
    social_tests.contract(world, "n15-rumor", "introduce", "n15-introduce-source")
    social_tests.contract(
        world, "n15-reveal", "reveal", "n15-reveal-source", target="hero",
        subject=social._receipt("npl_social_info:n15-rumor", "n15-introduce-source"),
    )
    state.events.append(social_tests.interaction(state, "n15-introduce-source"))
    introduced, receipt = social_tests.settle(world, state)
    assert receipt.id == social._receipt("npl_social_info:n15-rumor", "n15-introduce-source")
    next_state = introduced.model_copy(deep=True)
    next_state.turn_index += 1
    before = next_state.model_dump_json()
    assert social.proposals_for(world, next_state) == ()
    assert next_state.model_dump_json() == before


def _reject_location_change_without_owner_evidence():
    world, initial, _ = environment_tests.prepare()
    environment_tests.contract(
        world, "n15-location", "location_state_change", "n15-location-source",
        location_id="port", duration_minutes=30,
    )
    stage = environment_tests.initial_stage(world, initial)
    stage.events.append(environment_tests.accepted_actor_event(
        stage, "n15-location-source", actor="worker",
    ))
    before = stage.model_dump_json()
    assert environment.proposals_for(world, stage) == ()
    assert stage.model_dump_json() == before


def _reject_opportunity_close_without_owner_evidence():
    world, initial, _ = environment_tests.prepare()
    environment_tests.configure(world, goal="g2")
    environment_tests.contract(
        world, "n15-close", "opportunity_close", "n15-close-source",
        opportunity_id="slot",
    )
    stage = environment_tests.initial_stage(world, initial)
    entity_ref, spec, _ = environment_tests.op.config_for(world, "slot")
    opening_id = environment_tests.op.event_id("slot", stage.turn_index)
    opening = environment_tests.ActionProposal(
        action_id=opening_id, proposal_id=opening_id, action_kind="system.opportunity_open",
        target_refs=[entity_ref.ref],
        location_ref=environment_tests.EntityRef(kind="location", id=spec.location_id),
        payload=environment_tests.OpportunityOpenPayload(
            opportunity_id="slot",
            base_digest=environment_tests.op.snapshot_digest(stage),
        ),
    )
    opened, receipt = StateTransitionService.apply_director_opportunity(world, stage, opening)
    assert receipt is not None and environment_tests.op.claim_available(world, opened, "slot")
    later = opened.model_copy(deep=True)
    later.turn_index += 1
    later.events.append(environment_tests.accepted_actor_event(
        later, "n15-close-source", actor="worker",
    ))
    before = later.model_dump_json()
    assert environment.proposals_for(world, later) == ()
    assert later.model_dump_json() == before


def _reject_objective_change_without_owner_evidence():
    world, initial, _ = environment_tests.prepare()
    environment_tests.contract(
        world, "n15-objective", "objective_change", "n15-objective-source",
        goal_id="g1", goal_status="suspended",
    )
    stage = environment_tests.initial_stage(world, initial)
    stage.events.append(environment_tests.accepted_actor_event(
        stage, "n15-objective-source", actor="worker",
    ))
    before = stage.model_dump_json()
    assert environment.proposals_for(world, stage) == ()
    assert stage.model_dump_json() == before


def _reject_constraint_apply_without_owner_evidence():
    world, initial = environment_tests.rule_fixture()
    scheduling_tests.start(world, "n15-restriction", "apply")
    stage = environment_tests.initial_stage(world, initial)
    stage.events.append(environment_tests.accepted_actor_event(
        stage, "start-source", actor="worker",
    ))
    before = stage.model_dump_json()
    assert scheduling.proposals_for(world, stage) == ()
    assert stage.model_dump_json() == before


def _reject_constraint_remove_without_owner_evidence():
    world, initial = environment_tests.rule_fixture()
    scheduling_tests.start(world, "n15-restriction", "apply")
    scheduling_tests.contract(
        world, "n15-release", "remove", "n15-release-source",
        target_id="n15-restriction",
    )
    stage = environment_tests.initial_stage(world, initial)
    stage.events.append(environment_tests.accepted_actor_event(stage, "start-source"))
    active = scheduling_tests.settle(world, stage, "n15-restriction")
    later = scheduling_tests.advance(world, active)
    later.events.append(environment_tests.accepted_actor_event(
        later, "n15-release-source", actor="worker",
    ))
    before = later.model_dump_json()
    assert scheduling.proposals_for(world, later) == ()
    assert later.model_dump_json() == before


def _reject_schedule_control_without_owner_evidence(operation):
    world, initial = environment_tests.rule_fixture()
    scheduling_tests.start(world, "n15-meeting")
    stage = environment_tests.initial_stage(world, initial)
    stage.events.append(environment_tests.accepted_actor_event(stage, "start-source"))
    pending = scheduling_tests.settle(world, stage, "n15-meeting")
    later = scheduling_tests.advance(world, pending)
    extra = {"target_id": "n15-meeting"}
    if operation == "reschedule":
        extra["delay_minutes"] = 40
    scheduling_tests.contract(
        world, "n15-control", operation, "n15-control-source", **extra,
    )
    later.events.append(environment_tests.accepted_actor_event(
        later, "n15-control-source", actor="worker",
    ))
    before = later.model_dump_json()
    assert scheduling.proposals_for(world, later) == ()
    assert later.model_dump_json() == before


POSITIVE_CASES = [
    pytest.param(("resource", "grant"), grant_tests.test_actual_rule_blocked_then_grant_then_later_consumer,
                 {"mode": "optional", "inject": False}, id="resource-grant"),
    pytest.param(("resource", "debit"), debit_tests.test_npl01_actual_loss_and_later_action,
                 {"genre": "historical-fiction", "resource": "grain", "label": "粮食",
                  "consumer": "领取口粮", "selection": "local"}, id="resource-debit"),
    pytest.param(("resource", "transfer"), resource_tests.test_transfer_real_f2_conservation_and_exact_candidate,
                 {}, id="resource-transfer"),
    pytest.param(("entity", "introduce"), entity_tests.test_actual_saved_ephemeral_introduction_and_item_visibility,
                 {}, id="entity-introduce"),
    pytest.param(("entity", "depart"), entity_tests.test_all_three_reviewed_entity_phases_and_fail_closed_replay,
                 {}, id="entity-depart"),
    pytest.param(("entity", "state_change"), entity_tests.test_all_three_reviewed_entity_phases_and_fail_closed_replay,
                 {}, id="entity-state-change"),
    pytest.param(("social", "relationship_change"),
                 social_tests.test_actual_f2_f3_relationship_change_is_familiarity_not_forced_loyalty,
                 {}, id="social-relationship-change"),
    pytest.param(("social", "membership_change"),
                 social_tests.test_group_membership_needs_independent_actor_consent_and_office_delegation,
                 {}, id="social-membership-change"),
    pytest.param(("social", "authority_change"),
                 social_tests.test_group_membership_needs_independent_actor_consent_and_office_delegation,
                 {}, id="social-authority-change"),
    pytest.param(("information", "introduce"),
                 social_tests.test_information_claim_is_private_then_revealed_and_transmitted_by_accepted_choices,
                 {}, id="information-introduce"),
    pytest.param(("information", "reveal"),
                 social_tests.test_information_claim_is_private_then_revealed_and_transmitted_by_accepted_choices,
                 {}, id="information-reveal"),
    pytest.param(("information", "transmit"),
                 social_tests.test_information_claim_is_private_then_revealed_and_transmitted_by_accepted_choices,
                 {}, id="information-transmit"),
    pytest.param(("environment", "location_state_change"),
                 environment_tests.test_location_closure_blocks_real_movement_then_expires_without_rewriting_clock,
                 {}, id="environment-location-state-change"),
    pytest.param(("environment", "modifier_apply"),
                 environment_tests.test_modifier_blocks_real_f2_then_owner_removes_or_game_clock_expires,
                 {"remove": False}, id="environment-modifier-apply"),
    pytest.param(("environment", "modifier_remove"),
                 environment_tests.test_modifier_blocks_real_f2_then_owner_removes_or_game_clock_expires,
                 {"remove": True}, id="environment-modifier-remove"),
    pytest.param(("opportunity_task", "opportunity_open"),
                 director_tests.test_open_claim_and_retry_actual_apis,
                 {}, id="opportunity-open"),
    pytest.param(("opportunity_task", "opportunity_close"),
                 environment_tests.test_opportunity_close_is_neither_player_refusal_nor_expiry,
                 {}, id="opportunity-close"),
    pytest.param(("opportunity_task", "task_introduce"),
                 environment_tests.test_task_and_owned_objective_actual_consumers_and_terminal_guard,
                 {}, id="task-introduce"),
    pytest.param(("opportunity_task", "objective_change"),
                 environment_tests.test_task_and_owned_objective_actual_consumers_and_terminal_guard,
                 {}, id="objective-change"),
    pytest.param(("constraint", "apply"),
                 scheduling_tests.test_direct_constraint_remove_restores_actual_f2_and_f8_eligibility,
                 {}, id="constraint-apply"),
    pytest.param(("constraint", "remove"),
                 scheduling_tests.test_direct_constraint_remove_restores_actual_f2_and_f8_eligibility,
                 {}, id="constraint-remove"),
    pytest.param(("scheduling", "schedule"),
                 scheduling_tests.test_schedule_exact_due_and_control_without_rewriting_history,
                 {"control": "none"}, id="schedule"),
    pytest.param(("scheduling", "cancel"),
                 scheduling_tests.test_schedule_exact_due_and_control_without_rewriting_history,
                 {"control": "cancel"}, id="cancel"),
    pytest.param(("scheduling", "reschedule"),
                 scheduling_tests.test_schedule_exact_due_and_control_without_rewriting_history,
                 {"control": "reschedule"}, id="reschedule"),
    pytest.param(("scheduling", "condition_watch"),
                 scheduling_tests.test_watch_only_fresh_owner_evidence_before_deadline,
                 {"mode": "trigger"}, id="condition-watch"),
]


NEGATIVE_CASES = [
    pytest.param(("resource", "grant"), grant_tests.test_opt_in_and_forged_model_occurrence_do_not_grant,
                 {}, id="resource-grant"),
    pytest.param(("resource", "debit"), debit_tests.test_npl01_rejects_unsupported_loss,
                 {"defect": "missing_consumer"}, id="resource-debit"),
    pytest.param(("resource", "transfer"), resource_tests.test_transfer_rejects_without_mutation,
                 {"fault": "insufficient"}, id="resource-transfer"),
    pytest.param(("entity", "introduce"),
                 entity_tests.test_invalid_authored_state_and_review_scope_rejected_without_repair,
                 {}, id="entity-introduce"),
    pytest.param(("entity", "depart"), _reject_entity_phase_without_matching_review,
                 {"operation": "depart"}, id="entity-depart"),
    pytest.param(("entity", "state_change"), _reject_entity_phase_without_matching_review,
                 {"operation": "state_change"}, id="entity-state-change"),
    pytest.param(("social", "relationship_change"),
                 social_tests.test_n03_f3_rejects_forged_f2_candidate_without_any_partial_writes,
                 {}, id="social-relationship-change"),
    pytest.param(("social", "membership_change"),
                 social_tests.test_n03_faction_permission_cannot_be_granted_by_director_claim,
                 {"fault": "missing_consent"}, id="social-membership-change"),
    pytest.param(("social", "authority_change"),
                 social_tests.test_dynamic_group_representative_permission_uses_two_accepted_roles,
                 {}, id="social-authority-change"),
    pytest.param(("information", "introduce"), _reject_information_introduction_without_actor_evidence,
                 {}, id="information-introduce"),
    pytest.param(("information", "reveal"), _reject_information_reveal_without_actor_evidence,
                 {}, id="information-reveal"),
    pytest.param(("information", "transmit"),
                 social_tests.test_n03_rejects_untrusted_actor_or_information_forgery_without_writes,
                 {"fault": "wrong_recipient"}, id="information-transmit"),
    pytest.param(("environment", "location_state_change"),
                 _reject_location_change_without_owner_evidence, {}, id="location-state-change"),
    pytest.param(("environment", "modifier_apply"),
                 environment_tests.test_n04_environment_authority_rejects_bad_evidence,
                 {"fault": "wrong_actor"}, id="modifier-apply"),
    pytest.param(("environment", "modifier_remove"),
                 environment_tests.test_n04_wrong_modifier_owner_and_overlap_never_grant_removal,
                 {}, id="modifier-remove"),
    pytest.param(("opportunity_task", "opportunity_open"),
                 director_tests.test_stale_candidate_and_wrong_target_cannot_settle,
                 {}, id="opportunity-open"),
    pytest.param(("opportunity_task", "opportunity_close"),
                 _reject_opportunity_close_without_owner_evidence, {}, id="opportunity-close"),
    pytest.param(("opportunity_task", "task_introduce"),
                 environment_tests.test_n04_tampered_f2_result_is_rejected_without_partial_task,
                 {}, id="task-introduce"),
    pytest.param(("opportunity_task", "objective_change"),
                 _reject_objective_change_without_owner_evidence, {}, id="objective-change"),
    pytest.param(("constraint", "apply"),
                 _reject_constraint_apply_without_owner_evidence, {}, id="constraint-apply"),
    pytest.param(("constraint", "remove"),
                 _reject_constraint_remove_without_owner_evidence, {}, id="constraint-remove"),
    pytest.param(("scheduling", "schedule"),
                 scheduling_tests.test_persisted_schedule_cannot_be_rewritten_or_fabricated,
                 {"fault": "due"}, id="schedule"),
    pytest.param(("scheduling", "cancel"),
                 _reject_schedule_control_without_owner_evidence,
                 {"operation": "cancel"}, id="cancel"),
    pytest.param(("scheduling", "reschedule"),
                 _reject_schedule_control_without_owner_evidence,
                 {"operation": "reschedule"}, id="reschedule"),
    pytest.param(("scheduling", "condition_watch"),
                 scheduling_tests.test_watch_only_fresh_owner_evidence_before_deadline,
                 {"mode": "wrong_actor"}, id="condition-watch"),
]


def test_n15_05_cases_cover_exact_live_registry():
    assert len(registry.CAPABILITIES) == 25
    assert set(registry.CAPABILITIES) == EXPECTED_OPERATIONS
    assert {operation for operation, _, _ in POSITIVE_CASES} == EXPECTED_OPERATIONS
    assert {operation for operation, _, _ in NEGATIVE_CASES} == EXPECTED_OPERATIONS


@pytest.mark.parametrize("operation,target,kwargs", POSITIVE_CASES)
def test_each_registered_primitive_reaches_its_positive_consumer(request, operation, target, kwargs):
    _invoke(request, target, kwargs)


@pytest.mark.parametrize("operation,target,kwargs", NEGATIVE_CASES)
def test_each_registered_primitive_fails_closed_at_its_negative_consumer(request, operation, target, kwargs):
    _invoke(request, target, kwargs)
