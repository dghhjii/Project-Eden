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
