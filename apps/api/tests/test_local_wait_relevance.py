"""F6 local wait and narrowly scoped event wake-up; synthetic fixtures only."""
import asyncio
from types import SimpleNamespace

import pytest

from app.compat.legacy_runtime import runtime_metadata_from_legacy_state
from app.schemas import WorldEventRecord
from app.services import jev_simulation
from app.services.event_dispatcher import EventDispatcher
from app.services.state_transition import StateTransitionService
from test_local_first_social import FakeJev, due
from test_local_npc_behavior import fixture, at_boundary, offline


class Disabled:
    configured = False

    async def evaluate(self, *args):
        pytest.fail("disabled provider called")


def propose(world, previous, state, fake):
    runtime = runtime_metadata_from_legacy_state(state)
    result = asyncio.run(jev_simulation.propose_jev_social_simulation(
        world, previous, state, state.turn_index, runtime_metadata=runtime, jev_client=fake))
    return result, runtime


@pytest.mark.parametrize("defect", ["missing", "private", "commitment"])
def test_opted_in_wait_cannot_be_overridden_by_legacy_start(defect, monkeypatch):
    world, previous, state = due()
    for snapshot in (previous, state):
        if defect == "commitment":
            snapshot.npc_plans[0].steps[0].status = "in_progress"
        else:
            for plan in snapshot.npc_plans:
                plan.last_event_id = "unavailable"
            if defect == "private":
                snapshot.events.append(WorldEventRecord(id="unavailable", summary="私密", turn_index=3,
                                                        day_index=2, minute_of_day=500,
                                                        known_by_character_ids=["hero"]))
    fake = FakeJev()
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
                        lambda *a, **k: SimpleNamespace(allowed=True, estimated_cost_usd=0.001))
    proposal, runtime = propose(world, previous, state, fake)
    assert proposal is not None
    assert not proposal.npc_actions
    assert len(fake.calls) == 1 and runtime.total_calls == 1
    assert "execute_current_step" not in fake.calls[0]["npc_mira"]["criteria"]
    assert all(d.selected_option != "execute_current_step" for d in proposal.decisions)


def test_legacy_unprofiled_start_compatibility():
    world, _, state = due()
    world.world_bible.characters[1].psychology = None
    for plan in state.npc_plans:
        plan.last_event_id = "unavailable"
    _, questions, metadata = jev_simulation.build_social_decision_batch(world, state)
    assert "execute_current_step" in questions["npc_mira"]["criteria"]
    assert metadata["npc_mira"]["autonomous_plan_action"]["source_event_id"] == "market-dispute"


def test_wait_accepts_watermark_only():
    world, previous, state = due()
    for snapshot in (previous, state):
        for plan in snapshot.npc_plans:
            plan.last_event_id = "missing"
    before = state.model_dump_json()
    proposal, runtime = propose(world, previous, state, Disabled())
    assert proposal is not None and not proposal.npc_actions and not proposal.decisions
    assert state.model_dump_json() == before and runtime.total_calls == 0
    accepted, warnings = StateTransitionService.apply_social_proposal(world, state, proposal)
    assert not warnings
    assert accepted.last_jev_evaluation_turn == state.turn_index
    assert accepted.last_jev_evaluation_day == state.day_index
    assert accepted.events == state.events and accepted.npc_plans == state.npc_plans
    assert accepted.minute_of_day == state.minute_of_day
    assert propose(world, state, accepted, Disabled())[0] is None


def major(tier, related, *, scene=True, known=True):
    world, previous = fixture()
    world.world_bible.factions = []
    previous.faction_states = []
    world.world_bible.characters[1].simulation_tier = tier
    previous.current_location_id = "port" if scene else None
    state = previous.model_copy(deep=True)
    state.turn_index += 1
    state.events.append(WorldEventRecord(
        id="new", turn_index=state.turn_index, day_index=2, minute_of_day=540,
        summary="测试事件", importance=4, known_by_character_ids=["mira"] if known else ["hero"],
        caused_by_event_ids=["market-dispute"] if related else [],
    ))
    return world, previous, state


@pytest.mark.parametrize("tier", ["core", "supporting"])
def test_related_major_event_starts_only_matching_plan(tier):
    world, previous, state = major(tier, True)
    proposal, _ = propose(world, previous, state, Disabled())
    assert proposal is not None
    assert [a.plan_id for a in proposal.npc_actions] == ["inspect"]


@pytest.mark.parametrize("tier", ["core", "supporting"])
def test_unrelated_major_event_never_starts(tier):
    world, previous, state = major(tier, False)
    proposal, _ = propose(world, previous, state, Disabled())
    if tier == "core":
        assert proposal is None
    else:
        assert proposal is not None and not proposal.npc_actions


def test_core_unknown_event_and_offscene_wait():
    world, previous, state = major("core", True, known=False)
    assert propose(world, previous, state, Disabled())[0] is None
    world, previous, state = major("core", True, scene=False)
    proposal, _ = propose(world, previous, state, Disabled())
    assert proposal is not None and not proposal.npc_actions


def test_real_ephemeral_wait(offline):
    world, state = fixture()
    at_boundary(world, state)
    for plan in state.npc_plans:
        plan.last_event_id = "missing"
    response = offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                            "world_state": state.model_dump(mode="json"), "player_action": "看看"})
    assert response.status_code == 200, response.text
    result = response.json()["world_state"]
    assert result["turn_index"] == 5 and result["last_jev_evaluation_turn"] == 5
    assert result["model_usage_total_calls"] == 0 and not result["simulation_decisions"]
    assert not any(e["event_type"] == "npc_action" for e in result["events"])
    assert all(p["steps"][0]["status"] == "pending" for p in result["npc_plans"])
