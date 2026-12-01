"""F6 local-first social admission and shared physical reservations (fake only)."""
import asyncio
from types import SimpleNamespace

import pytest

from app.compat.legacy_runtime import runtime_metadata_from_legacy_state
from app.schemas import NPCPlanRecord, NPCGoalRecord
from app.services import jev_simulation
from app.services.jev_client import JevResult
from app.services.state_transition import StateTransitionService
from test_local_npc_behavior import fixture, at_boundary, offline


class FakeJev:
    configured = True
    model = "mock-jev"

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    async def evaluate(self, payload, questions):
        self.calls.append(questions)
        if self.fail:
            raise RuntimeError("synthetic outage")
        return JevResult(
            answers={key: {"type": "choice", "choice": "internal_reform" if key.startswith("faction_") else "execute_current_step",
                           "confidence": 0.99} for key in questions},
            model=self.model, usage={"input_tokens": 10, "output_tokens": 2},
        )


def due():
    world, state = fixture()
    previous = state.model_copy(deep=True)
    state.turn_index = previous.turn_index + 1
    state.day_index += 1
    return world, previous, state


@pytest.mark.parametrize("mode", ["success", "denied", "error", "empty"])
def test_local_reservation_survives_enabled_port(mode, monkeypatch):
    world, previous, state = due()
    if mode == "empty":
        world.world_bible.factions = []
        state.faction_states = []
        previous.faction_states = []
    fake = FakeJev(fail=mode == "error")
    runtime = runtime_metadata_from_legacy_state(state)
    before = state.model_dump_json()
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
                        lambda *a, **k: SimpleNamespace(allowed=mode != "denied", estimated_cost_usd=0.001))
    proposal = asyncio.run(jev_simulation.propose_jev_social_simulation(
        world, previous, state, state.turn_index, runtime_metadata=runtime, jev_client=fake))
    assert state.model_dump_json() == before
    assert proposal is not None
    assert len(proposal.npc_actions) == 1
    assert proposal.npc_actions[0].id.startswith("local-pbe-")
    assert proposal.npc_actions[0].plan_id == "inspect"
    assert not proposal.faction_actions  # conflicting physical participant
    assert len(fake.calls) == (1 if mode in {"success", "error"} else 0)
    assert runtime.total_calls == len(fake.calls)
    assert all("npc_mira" not in questions for questions in fake.calls)
    accepted, warnings = StateTransitionService.apply_social_proposal(world, state, proposal)
    assert accepted.npc_plans[0].steps[0].status == "in_progress"
    assert accepted.npc_plans[1].steps[0].status == "pending"
    assert accepted.last_jev_evaluation_turn == state.turn_index
    assert len([e for e in accepted.events if e.event_type == "npc_action"]) == 1
    assert accepted.minute_of_day == state.minute_of_day
    assert not asyncio.run(jev_simulation.propose_jev_social_simulation(
        world, state, accepted, state.turn_index, runtime_metadata=runtime, jev_client=fake))


def test_other_actor_can_use_remaining_model_slot(monkeypatch):
    world, previous, state = due()
    other = world.world_bible.characters[1].model_copy(deep=True)
    other.id, other.name, other.psychology = "noah", "诺亚", None
    other.faction_ids = []
    world.world_bible.characters.append(other)
    for snapshot in (previous, state):
        snapshot.events[0].known_by_character_ids.append(other.id)
        snapshot.npc_goals.append(NPCGoalRecord(character_id=other.id, goal_id="g1"))
        plan = snapshot.npc_plans[0].model_copy(deep=True)
        plan.id, plan.character_id = "other-plan", other.id
        snapshot.npc_plans.append(plan)
    fake = FakeJev()
    runtime = runtime_metadata_from_legacy_state(state)
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
                        lambda *a, **k: SimpleNamespace(allowed=True, estimated_cost_usd=0.001))
    proposal = asyncio.run(jev_simulation.propose_jev_social_simulation(
        world, previous, state, state.turn_index, runtime_metadata=runtime, jev_client=fake))
    assert len(fake.calls) == 1
    assert "execute_current_step" in fake.calls[0]["npc_noah"]["criteria"]
    assert [(a.character_id, a.plan_id) for a in proposal.npc_actions] == [
        ("mira", "inspect"), ("noah", "other-plan")]
    accepted, warnings = StateTransitionService.apply_social_proposal(world, state, proposal)
    assert accepted.npc_plans[0].steps[0].status == "in_progress"
    assert accepted.npc_plans[2].steps[0].status == "in_progress"


def test_real_ephemeral_local_first(offline, monkeypatch):
    world, state = fixture()
    at_boundary(world, state)
    fake = FakeJev()
    monkeypatch.setattr(jev_simulation, "JevClient", lambda: fake)
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
                        lambda *a, **k: SimpleNamespace(allowed=True, estimated_cost_usd=0.001))
    response = offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                            "world_state": state.model_dump(mode="json"), "player_action": "看看"})
    assert response.status_code == 200, response.text
    result = response.json()["world_state"]
    assert result["npc_plans"][0]["steps"][0]["status"] == "in_progress"
    assert result["npc_plans"][1]["steps"][0]["status"] == "pending"
    assert len(fake.calls) == 1
    assert "npc_mira" not in fake.calls[0]
    assert result["model_usage_total_calls"] == 1
    assert len([e for e in result["events"] if e["event_type"] == "npc_action"]) == 1
