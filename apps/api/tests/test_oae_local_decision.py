"""OAE local decisions exercise the existing scheduler and F3 bridge."""
import asyncio
from app.services.oae_local_decision import select_local_organization_actions
from app.services.oae_organization import CONFIG
from app.services.social_transition import run_jev_social_simulation
from app.services.jev_simulation import build_social_decision_batch
from test_oae_organization import configured


class Disabled:
    configured = False

    async def evaluate(self, *args):
        raise AssertionError("local organization must not call JEV")


def test_local_reform_is_real_and_not_repeated_by_model():
    world, state = configured()
    before = state.model_dump_json()
    groups = select_local_organization_actions(world, state)
    assert len(groups) == 1 and groups[0].action_type == "internal_reform"
    assert groups[0].actor_character_ids == ["mira"]
    assert state.model_dump_json() == before
    _, questions, _ = build_social_decision_batch(world, state)
    assert "faction_guild" not in questions
    previous = state.model_copy(deep=True, update={"day_index": 1, "turn_index": 3})
    result, warnings = asyncio.run(run_jev_social_simulation(
        world, previous, state, 4, jev_client=Disabled()))
    assert result.faction_states[0].cohesion == 64, warnings
    assert any(e.event_type == "faction_action" and e.turn_index == 4 for e in result.events)
    assert select_local_organization_actions(world, result) == ()


def test_wait_for_unknown_evidence_or_high_cost():
    world, state = configured()
    assert select_local_organization_actions(world, state, trigger_event_ids=frozenset({"unrelated"})) == ()
    state.events[0].known_by_character_ids = ["worker"]
    assert select_local_organization_actions(world, state) == ()
    state.events[0].known_by_character_ids = ["mira"]
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["decision"] = {"action_cost": 1000}
    assert select_local_organization_actions(world, state) == ()


def test_bilateral_trade_requires_mutual_authority_and_conserves_resources():
    from app.schemas import WorldFaction, FactionStateRecord
    from test_jev_simulation import make_world, make_state
    world, state = make_world(), make_state()
    world.world_bible.factions[0].resources.append("情报")
    world.world_bible.factions.append(WorldFaction(
        id="academy", name="学院", goal="经营", resources=["资金", "情报"]))
    worker = world.world_bible.characters[2]
    worker.faction_ids = ["academy"]
    worker.simulation_tier = "supporting"
    state.faction_states[0].resource_levels = {"资金": 80, "情报": 20}
    state.faction_states.append(FactionStateRecord(faction_id="academy",
        member_character_ids=["worker"], resource_levels={"资金": 20, "情报": 80}))
    state.events[0].known_by_character_ids = ["mira", "worker"]
    world.world_bible.mechanics[CONFIG] = {"organizations": {
        fid: {"offices": {"merchant": {"title": "经办者", "actions": ["trade"]}},
              "assignments": {actor: "merchant"}}
        for fid, actor in (("guild", "mira"), ("academy", "worker"))
    }}
    groups = select_local_organization_actions(world, state)
    assert len(groups) == 1 and groups[0].action_type == "trade"
    assert groups[0].faction_id == "academy"
    previous = state.model_copy(deep=True, update={"day_index": 1, "turn_index": 3})
    result, warnings = asyncio.run(run_jev_social_simulation(
        world, previous, state, 4, jev_client=Disabled()))
    rows = {row.faction_id: row for row in result.faction_states}
    assert rows["guild"].resource_levels == {"资金": 79, "情报": 21}, warnings
    assert rows["academy"].resource_levels == {"资金": 21, "情报": 79}
    state.events[0].known_by_character_ids = ["mira"]
    assert select_local_organization_actions(world, state) == ()
    state.events[0].known_by_character_ids = ["mira", "worker"]
    world.world_bible.mechanics[CONFIG]["organizations"]["academy"]["offices"]["merchant"]["actions"] = []
    assert select_local_organization_actions(world, state) == ()


def test_oae_reviewed_recipe_requires_current_office_and_exact_template():
    from types import SimpleNamespace
    from app.services.ure_npc_recipe import _oae_template_payload
    world, state = configured()
    org = world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["recipe_templates"] = {"g1": ["prepare", "produce"]}
    plan = SimpleNamespace(goal_id="g1", character_id="mira")
    payload = _oae_template_payload(world, state, plan)
    assert [n["capability_id"] for n in payload["nodes"]] == ["prepare", "produce"]
    assert payload["edges"] == [["s0", "s1"]]
    assert _oae_template_payload(world, state, plan) == payload
    org["offices"]["manager"]["actions"] = []
    assert _oae_template_payload(world, state, plan) is None


def governance_case(benefit=60):
    from test_local_npc_behavior import fixture
    from test_npl2_n03_social_information import contract
    from app.schemas import NPCScheduleEntry
    world, state = fixture()
    state.npc_plans = []
    state.current_location_id = "port"
    worker = world.world_bible.characters[2]
    worker.simulation_tier = "supporting"
    worker.daily_schedule = [NPCScheduleEntry(
        id="duty", start_minute=0, end_minute=1440, location_id="port", activity="工作")]
    state.events[0].known_by_character_ids = ["mira", "worker"]
    world.world_bible.mechanics[CONFIG] = {"organizations": {"guild": {
        "offices": {"manager": {"title": "主管", "actions": ["internal_reform"]}},
        "assignments": {"mira": "manager"},
        "governance_intents": {"join": {"evidence_event_id": "market-dispute",
                                         "target_benefit": benefit, "leader_benefit": 60}}
    }}}
    contract(world, "join", "membership_change", "turn-5-faction-action-join",
             faction="guild", consent="turn-4-npc-interaction-consent-join")
    return world, state


def test_independent_consent_and_review_reach_real_n03_without_model():
    from app.services.state_transition import StateTransitionService
    from app.services import npl_social_information as n03
    from app.services.oae_local_decision import select_local_governance_consents
    from app.services.oae_organization import organization_roster
    world, state = governance_case()
    consent, = select_local_governance_consents(world, state)
    assert consent.actor_character_id == "worker"
    previous = state.model_copy(deep=True, update={"turn_index": 3})
    class Forbidden:
        configured = True
        async def evaluate(self, *args):
            raise AssertionError("reviewed governance must not invoke JEV")
    after, warnings = asyncio.run(run_jev_social_simulation(
        world, previous, state, 4, jev_client=Forbidden()))
    assert any(e.id == "turn-4-npc-interaction-consent-join" for e in after.events), warnings
    assert "worker" not in organization_roster(world, after, "guild")[0]
    later = after.model_copy(deep=True, update={"turn_index": 5})
    approved, warnings = asyncio.run(run_jev_social_simulation(
        world, after, later, 5, jev_client=Forbidden()))
    assert any(e.id == "turn-5-faction-action-join" for e in approved.events), warnings
    proposal, = n03.proposals_for(world, approved)
    settled, event = StateTransitionService.apply_reviewed_social_information(world, approved, proposal)
    assert event is not None
    assert "worker" in organization_roster(world, settled, "guild")[0]
    assert n03.proposals_for(world, settled) == ()


def test_unprofitable_consent_is_refused_and_model_cannot_copy_id():
    from app.services.oae_local_decision import select_local_governance_consents
    from app.services.state_transition import StateTransitionService
    from app.schemas import StateDelta, NPCInteractionProposal
    world, state = governance_case(-80)
    assert select_local_governance_consents(world, state) == ()
    before = state.model_copy(deep=True, update={"turn_index": 3})
    attempted = StateDelta(time_advance_minutes=0, npc_interactions=[NPCInteractionProposal(
        id="consent-join", actor_character_id="worker", target_character_id="mira",
        location_id="port", interaction_type="cooperation", summary="冒充同意",
        caused_by_event_ids=["market-dispute"])])
    result = StateTransitionService.apply_with_outcome(world, before, attempted, 4)
    assert not any(e.id == "turn-4-npc-interaction-consent-join" for e in result.state.events)
    world, state = governance_case()
    state.events[0].known_by_character_ids = ["mira"]
    assert select_local_governance_consents(world, state) == ()


def test_reviewed_oae_template_reaches_actual_ure_math_and_rebinds_office():
    from app.services.ure_npc_recipe import accepted_recipe_plan
    from app.services.state_transition import StateTransitionService
    from test_local_npc_planner import due, propose
    from test_ure2_u11_recipe_consumers import configure_npc_recipe
    world, previous, state = due()
    configure_npc_recipe(world, previous, state)
    # Explicit reviewed goal mapping replaces keyword-driven recipe discovery.
    previous.tasks[0].title = state.tasks[0].title = "开展生产"
    org = {"offices": {"manager": {"title": "经理", "actions": ["internal_reform"]}},
           "assignments": {"mira": "manager"}, "recipe_templates": {"g1": ["smelt", "train"]}}
    world.world_bible.mechanics[CONFIG] = {"organizations": {"guild": org}}
    batch, runtime = propose(world, previous, state, Disabled())
    assert runtime.total_calls == 0
    plan, = batch.npc_plan_creations
    assert plan.rationale.startswith("u11-recipe:oae-")
    accepted, warnings = StateTransitionService.apply_social_proposal(world, state, batch)
    assert accepted.npc_plans[0].id == plan.id, warnings
    old = accepted.entity_attributes["character:mira"]
    assert old == state.entity_attributes["character:mira"]
    outcome = StateTransitionService.apply_npc_recipe_turn(
        world, accepted, plan.id, scope=("ephemeral", "ephemeral"))
    assert outcome.status == "accepted", outcome.warnings
    assert outcome.state.entity_attributes["character:mira"] == {
        **old, "ore": old["ore"] - 2, "iron": old["iron"] + 10, "skill": old["skill"] + 50}
    assert outcome.state.entity_attributes["character:hero"] == accepted.entity_attributes["character:hero"]
    assert outcome.state.npc_plans[0].status == "completed"
    org["offices"]["manager"]["actions"] = []
    import pytest
    with pytest.raises(ValueError):
        accepted_recipe_plan(world, accepted, plan.id)


def test_oae_envelope_preserves_strict_rule_package():
    from app.services.world_profile import resolve_world_profile
    world, state = configured()
    assert resolve_world_profile(world.world_bible).rule_package is not None
    world.world_bible.mechanics["unknown_extension"] = {}
    assert resolve_world_profile(world.world_bible).rule_package is None
    del world.world_bible.mechanics["unknown_extension"]
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["unknown_key"] = True
    assert resolve_world_profile(world.world_bible).rule_package is None


def test_normalization_retains_reviewed_oae_extension_and_rule_package():
    from app.services.world_compiler import _normalize_world
    from app.services.world_profile import resolve_world_profile
    from test_local_npc_planner import setup
    from test_ure2_u11_recipe_consumers import configure_npc_recipe
    world, state = setup()
    configure_npc_recipe(world, state)
    world.world_bible.mechanics[CONFIG] = {"organizations": {"guild": {
        "offices": {"manager": {"title": "主管", "actions": ["internal_reform"]}},
        "assignments": {"mira": "manager"},
        "recipe_templates": {"g1": {"capabilities": ["smelt", "train"], "edges": []}}
    }}}
    original = world.world_bible.mechanics[CONFIG].copy()
    normalized = _normalize_world(world)
    assert normalized.world_bible.mechanics[CONFIG] == original
    assert set(resolve_world_profile(normalized.world_bible).rule_package.actions) == {"smelt", "train"}


def test_reviewed_graph_uses_existing_ure_admission_without_model():
    from app.services.ure_npc_recipe import accepted_recipe_plan
    from app.services.state_transition import StateTransitionService
    from test_local_npc_planner import due, propose
    from test_ure2_u11_recipe_consumers import configure_npc_recipe
    world, previous, state = due()
    configure_npc_recipe(world, previous, state)
    world.world_bible.mechanics[CONFIG] = {"organizations": {"guild": {
        "offices": {"manager": {"title": "主管", "actions": ["internal_reform"]}},
        "assignments": {"mira": "manager"},
        "recipe_templates": {"g1": {"capabilities": ["smelt", "train"], "edges": []}}
    }}}
    batch, runtime = propose(world, previous, state, Disabled())
    assert runtime.total_calls == 0
    plan, = batch.npc_plan_creations
    assert plan.rationale.startswith("u11-recipe:oae-")
    accepted, warnings = StateTransitionService.apply_social_proposal(world, state, batch)
    _, payload = accepted_recipe_plan(world, accepted, plan.id)
    assert payload["edges"] == []
    outcome = StateTransitionService.apply_npc_recipe_turn(
        world, accepted, plan.id, scope=("ephemeral", "ephemeral"))
    assert outcome.status == "accepted", outcome.warnings
    assert outcome.state.npc_plans[0].status == "completed"


def test_creative_recipe_uses_primary_only_for_reviewed_unmapped_goal(monkeypatch):
    import json
    from types import SimpleNamespace
    from app.services import ure_npc_recipe
    from app.services.state_transition import StateTransitionService
    from test_local_npc_planner import due, propose
    from test_ure2_u11_recipe_consumers import configure_npc_recipe, graph
    world, previous, state = due()
    configure_npc_recipe(world, previous, state)
    org = {"offices": {"manager": {"title": "主管", "actions": ["internal_reform"]}},
           "assignments": {"mira": "manager"}, "creative_recipe_goals": ["g1"]}
    world.world_bible.mechanics[CONFIG] = {"organizations": {"guild": org}}
    calls = []
    class Primary:
        configured = True
        model = "fake-primary"
        async def complete(self, messages, *, max_tokens):
            calls.append(messages)
            assert max_tokens == ure_npc_recipe.NPC_RECIPE_OUTPUT_TOKENS
            return SimpleNamespace(content=json.dumps(graph()), model=self.model,
                usage={"prompt_tokens": 100, "completion_tokens": 30})
    monkeypatch.setattr(ure_npc_recipe, "OpenAICompatibleClient", Primary)
    class ForbiddenJev:
        configured = True
        async def evaluate(self, *args):
            raise AssertionError("OAE creative proposal must not be a JEV call")
    batch, runtime = propose(world, previous, state, ForbiddenJev())
    assert len(calls) == 1 and runtime.total_calls == 1
    assert runtime.usage_ledger[0].provider == "primary"
    plan, = batch.npc_plan_creations
    assert plan.rationale.startswith("u11-recipe:oae-ai-")
    accepted, warnings = StateTransitionService.apply_social_proposal(world, state, batch)
    assert accepted.npc_plans[0].id == plan.id, warnings
    outcome = StateTransitionService.apply_npc_recipe_turn(
        world, accepted, plan.id, scope=("ephemeral", "ephemeral"))
    assert outcome.status == "accepted", outcome.warnings
    # A reviewed local graph suppresses all creative primary calls.
    del org["creative_recipe_goals"]
    org["recipe_templates"] = {"g1": ["smelt", "train"]}
    batch, runtime = propose(world, previous, state, Disabled())
    assert len(calls) == 1 and runtime.total_calls == 0
    assert batch.npc_plan_creations[0].rationale.startswith("u11-recipe:oae-")


def test_creative_invalid_capability_is_not_admitted(monkeypatch):
    import json
    from types import SimpleNamespace
    from app.services import ure_npc_recipe
    from test_local_npc_planner import due, propose
    from test_ure2_u11_recipe_consumers import configure_npc_recipe, graph
    world, previous, state = due()
    configure_npc_recipe(world, previous, state)
    world.world_bible.mechanics[CONFIG] = {"organizations": {"guild": {
        "offices": {"manager": {"title": "主管", "actions": ["internal_reform"]}},
        "assignments": {"mira": "manager"}, "creative_recipe_goals": ["g1"]
    }}}
    class Primary:
        configured = True
        model = "fake-primary"
        async def complete(self, messages, *, max_tokens):
            return SimpleNamespace(content=json.dumps(graph("forged")), model=self.model,
                usage={"prompt_tokens": 100, "completion_tokens": 30})
    monkeypatch.setattr(ure_npc_recipe, "OpenAICompatibleClient", Primary)
    batch, runtime = propose(world, previous, state, Disabled())
    assert runtime.total_calls == 1
    assert batch.npc_recipe_admissions == ()
    assert batch.npc_plan_creations[0].steps[0].action_type == "investigate"


def test_f2_cannot_force_configured_counterparty_trade():
    from app.schemas import CharacterProfile
    from app.services.action_executor import ActionExecutor
    from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
    from test_group_operation_handler import make_case
    context, request, proposal = make_case()
    world, state = context.world, context.state
    world.world_bible.characters.append(CharacterProfile(id="buyer", name="Buyer", faction_ids=["b"]))
    state.faction_states[1].member_character_ids = ["buyer"]
    world.world_bible.mechanics[CONFIG] = {"organizations": {"b": {
        "offices": {"merchant": {"title": "经办", "actions": ["trade"]}},
        "assignments": {"buyer": "merchant"}
    }}}
    context = build_action_validation_context(world, state)
    preconditions = validate_action_preconditions(context, request, proposal)
    before = state.model_dump_json()
    result = ActionExecutor().execute(context, request, proposal, preconditions)
    assert result.status == "blocked" and result.reason_code == "group_oae_counterparty_authority_required"
    assert state.model_dump_json() == before


def test_f2_rechecks_counterparty_interest_not_only_its_office():
    from app.schemas import CharacterProfile
    from app.domain.entities import EntityRef
    from app.services.action_executor import ActionExecutor
    from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
    from test_group_operation_handler import make_case
    context, request, proposal = make_case()
    world, state = context.world, context.state
    world.world_bible.characters.append(CharacterProfile(id="buyer", name="Buyer", faction_ids=["b"]))
    state.faction_states[1].member_character_ids = ["buyer"]
    world.world_bible.mechanics[CONFIG] = {"organizations": {"b": {
        "offices": {"merchant": {"title": "经办", "actions": ["trade"]}},
        "assignments": {"buyer": "merchant"}
    }}}
    for event in state.events:
        event.known_by_character_ids.append("buyer")
    target_refs = [*request.target_refs, EntityRef(kind="character", id="buyer")]
    request = request.model_copy(update={"target_refs": target_refs})
    proposal = proposal.model_copy(update={"target_refs": target_refs})
    context = build_action_validation_context(world, state)
    checked = validate_action_preconditions(context, request, proposal)
    assert checked.is_valid, checked.issues
    assert ActionExecutor().execute(context, request, proposal, checked).status == "accepted"
    # Same mandate and shared evidence, but receiving food and giving tools
    # no longer benefits B at its current stock levels.
    state.faction_states[1].resource_levels = {"food": 80, "tools": 20}
    context = build_action_validation_context(world, state)
    checked = validate_action_preconditions(context, request, proposal)
    before = state.model_dump_json()
    result = ActionExecutor().execute(context, request, proposal, checked)
    assert result.status == "blocked" and result.reason_code == "group_oae_counterparty_unwilling"
    assert state.model_dump_json() == before
