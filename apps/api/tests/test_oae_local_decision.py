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
