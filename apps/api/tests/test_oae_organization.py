"""OAE-01 policy checks using real WorldDefinition and WorldState fixtures."""
import pytest

from app.schemas import WorldFaction, FactionStateRecord
from app.services.oae_organization import CONFIG, policies, permitted
from test_jev_simulation import make_world, make_state


def configured():
    world, state = make_world(), make_state()
    world.world_bible.characters[2].faction_ids = ["guild"]
    state.faction_states[0].member_character_ids.append("worker")
    world.world_bible.mechanics[CONFIG] = {
        "version": 1,
        "organizations": {"guild": {
            "offices": {"manager": {"title": "管理者", "actions": ["internal_reform"]}},
            "assignments": {"mira": "manager"},
        }},
    }
    return world, state


def test_explicit_office_and_actual_membership_required():
    world, state = configured()
    assert permitted(world, state, "guild", "mira", "internal_reform")
    assert not permitted(world, state, "guild", "mira", "trade")
    assert not permitted(world, state, "guild", "worker", "internal_reform")
    state.faction_states[0].member_character_ids.remove("mira")
    assert not permitted(world, state, "guild", "mira", "internal_reform")


def test_hierarchy_is_not_authority_and_cycles_rejected():
    world, state = configured()
    world.world_bible.factions.append(WorldFaction(id="department", name="部门", goal="经营"))
    state.faction_states.append(FactionStateRecord(faction_id="department", member_character_ids=["mira"]))
    organizations = world.world_bible.mechanics[CONFIG]["organizations"]
    organizations["department"] = {"kind": "department", "parent_id": "guild"}
    assert policies(world)["department"].parent_id == "guild"
    assert not permitted(world, state, "department", "mira", "internal_reform")
    organizations["guild"]["parent_id"] = "department"
    with pytest.raises(ValueError):
        policies(world)
    assert not permitted(world, state, "guild", "mira", "internal_reform")


def test_legacy_and_invalid_policy():
    world, state = make_world(), make_state()
    assert permitted(world, state, "guild", "mira", "trade")
    world, state = configured()
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["assignments"]["hero"] = "manager"
    with pytest.raises(ValueError):
        policies(world)
    assert not permitted(world, state, "guild", "mira", "internal_reform")


def test_scene_power_does_not_grant_office_or_leak_hidden_support():
    from app.services.oae_organization import power_profile, perceived_power
    from app.schemas import NPCRelationshipRecord
    world, state = configured()
    org = world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["offices"]["manager"]["rank"] = 80
    org["strength_attributes"] = {"internal_reform": "cultivation"}
    org["controlled_resources"] = {"internal_reform": "资金"}
    state.entity_attributes = {"character:worker": {"cultivation": 1000000}}
    state.npc_relationships = [NPCRelationshipRecord(
        source_character_id="mira", target_character_id="worker", trust=70, respect=90,
    )]
    p = power_profile(world, state, "guild", "worker", "internal_reform")
    assert p["strength"] == 1000000 and p["support"] == 160
    assert not p["authorized"] and p["controlled_resource"] is None
    manager = power_profile(world, state, "guild", "mira", "internal_reform")
    assert manager["office_rank"] == 80 and manager["controlled_resource"] == 48
    observed = perceived_power(world, state, "guild", "hero", "worker", "internal_reform")
    assert all(value is None for value in observed.values())


def test_direct_f2_group_handler_cannot_bypass_configured_office():
    from test_group_operation_handler import make_case
    from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
    from app.services.action_executor import ActionExecutor
    context, request, proposal = make_case()
    world, state = context.world, context.state
    state.faction_states[0].member_character_ids = ["member"]
    world.world_bible.mechanics[CONFIG] = {"organizations": {"a": {
        "offices": {"manager": {"title": "经理", "actions": ["internal_reform"]}},
        "assignments": {"member": "manager"},
    }}}
    check = validate_action_preconditions(build_action_validation_context(world, state), request, proposal)
    assert "group_oae_authority_required" in {issue.code for issue in check.issues}
    before = state.model_dump_json()
    result = ActionExecutor().execute(build_action_validation_context(world, state), request, proposal, check)
    assert result.status == "blocked" and state.model_dump_json() == before
    world.world_bible.mechanics[CONFIG]["organizations"]["a"]["offices"]["manager"]["actions"].append("trade")
    check = validate_action_preconditions(build_action_validation_context(world, state), request, proposal)
    assert check.is_valid, check.issues


def test_real_f3_reviewed_join_appointment_revocation_departure_and_reload():
    from app.schemas import NPCScheduleEntry, NPCInteractionProposal, FactionActionProposal, StateDelta
    from app.services.state_transition import StateTransitionService, migrate_world_state
    from app.services import npl_social_information as n03
    from app.services.oae_organization import organization_roster
    from test_local_npc_behavior import fixture
    from test_npl2_n03_social_information import contract

    world, state = fixture()
    state.current_location_id = "port"
    world.world_bible.characters[2].daily_schedule = [NPCScheduleEntry(
        id="worker-duty", start_minute=0, end_minute=1440,
        location_id="port", activity="工作",
    )]
    world.world_bible.mechanics[CONFIG] = {"organizations": {"guild": {
        "offices": {
            "manager": {"title": "管理者", "actions": ["internal_reform"], "rank": 80},
            "delegate": {"title": "受托人", "actions": ["mobilization"], "rank": 30},
        },
        "assignments": {"mira": "manager"},
    }}}
    steps = [
        ("join", "membership_change", {}),
        ("appoint", "authority_change", {"office_id": "delegate"}),
        ("revoke", "authority_change", {"revoke_office": True}),
        ("reappoint", "authority_change", {"office_id": "delegate"}),
        ("leave", "membership_change", {"membership_mode": "leave"}),
        ("rejoin", "membership_change", {}),
    ]
    for turn, (name, operation, fields) in enumerate(steps, 5):
        definition = contract(
            world, name, operation, f"turn-{turn}-faction-action-{name}",
            faction="guild", consent=f"turn-{turn}-npc-interaction-consent-{name}",
        )
        definition.components[n03.CONFIG].data.update(fields)
    for turn, (name, _, _) in enumerate(steps, 5):
        consent_id = f"turn-{turn}-npc-interaction-consent-{name}"
        decision_id = f"turn-{turn}-faction-action-{name}"
        delta = StateDelta(
            time_advance_minutes=0,
            npc_interactions=[NPCInteractionProposal(
                id="consent-" + name, actor_character_id="worker", target_character_id="mira",
                location_id="port", interaction_type="cooperation", summary="本人自主同意组织变更",
            )],
            faction_actions=[FactionActionProposal(
                id=name, faction_id="guild", action_type="internal_reform",
                actor_character_ids=["mira"], target_character_ids=["worker"],
                location_id="port", summary="组织正式审核该变更", source_event_id=consent_id,
            )],
        )
        if name == "join":
            # A generic unrelated conversation cannot impersonate reviewed consent.
            bad = delta.model_copy(deep=True)
            bad.npc_interactions[0].interaction_type = "conversation"
            rejected = StateTransitionService.apply_with_outcome(world, state, bad, turn)
            assert not any(e.id in {consent_id, decision_id} for e in rejected.state.events)
        outcome = StateTransitionService.apply_with_outcome(world, state, delta, turn)
        assert outcome.status == "accepted", outcome.warnings
        accepted_ids = {e.id for e in outcome.state.events}
        assert {consent_id, decision_id}.issubset(accepted_ids), outcome.warnings
        proposal, = n03.proposals_for(world, outcome.state)
        before = outcome.state.model_dump_json()
        state, event = StateTransitionService.apply_reviewed_social_information(world, outcome.state, proposal)
        assert event is not None and outcome.state.model_dump_json() == before
        assert n03.proposals_for(world, state) == ()
        state, _ = migrate_world_state(world, state.model_dump(mode="json"))
        members, offices = organization_roster(world, state, "guild")
        assert ("worker" in members) == (name != "leave")
        assert permitted(world, state, "guild", "worker", "mobilization") == (
            name in {"appoint", "reappoint"})
        assert not permitted(world, state, "guild", "worker", "internal_reform")
        assert ("worker" in offices) == (name in {"appoint", "reappoint"})
        assert "worker" in state.faction_states[0].member_character_ids if name != "leave" else (
            "worker" not in state.faction_states[0].member_character_ids)
