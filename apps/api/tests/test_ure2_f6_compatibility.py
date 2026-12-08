"""URE 2.0 U12: a URE2 recipe does not disturb F6 NPC plans.

U12 requires F6 compatibility. The NPC planner never executes actions itself, so
the meaningful compatibility property is the other direction: running a reviewed
composition must not alter the NPC plan surface that F6 owns.

The tests build a state that really carries plans, goals and an active step, then
run a composition and require those surfaces to survive untouched - including the
case where the recipe is refused, which must roll back without leaving a partial
mutation behind.
"""
import pytest

from app.schemas import WorldState
from app.services.ure_composition import (
    COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
)
from app.services.ure_composition_states import compose_states
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_math import Quantity


def _npc_plan(step_id="step-1"):
    return {
        "id": "plan-1", "character_id": "mira", "goal_id": "goal-1",
        "title": "Inventory audit",
        "rationale": "The guild asked for a count.",
        "status": "active", "steps": [
            {"id": "step-1", "title": "count crates", "status": "in_progress"},
            {"id": "step-2", "title": "report back", "status": "pending"},
        ],
        "current_step_id": step_id, "created_turn": 1, "updated_turn": 1,
    }


def _state():
    return WorldState(
        entity_attributes={
            "character:hero": {"skill": 40},
            "character:mira": {"skill": 20},
        },
        npc_plans=[_npc_plan()],
        npc_goals=[{
            "character_id": "mira", "goal_id": "goal-1",
            "status": "active", "progress": 30, "current_step": "count crates",
            "last_updated_turn": 1,
        }],
    )


def _graph():
    return RecipeGraph(COMPOSITION_VERSION, "npc-safe",
                       (RecipeNode("train", "evolution", 5,
                                  StageWrites(("skill",)), 1),), (), 60)


def _repeat_graph():
    """The same stage, repeated: three iterations of the same reviewed interval."""
    return RecipeGraph(COMPOSITION_VERSION, "npc-safe-repeat",
                       (RecipeNode("train", "evolution", 5,
                                  StageWrites(("skill",)), 3),), (), 60)


def _request(current=40, owner="character:hero"):
    return (EvolutionRequest(
        f"skill:{owner}", Quantity(current, 1, "point"),
        Quantity(0, 1, "point"), Quantity(1000, 1, "point"),
        Quantity(10, 1, "point"), "increase", 5, 0, 1, 1),
        owner, "skill")


def test_a_composition_leaves_npc_plans_and_goals_untouched():
    state = _state()
    plans_before = [p.model_dump(mode="json") for p in state.npc_plans]
    goals_before = [g.model_dump(mode="json") for g in state.npc_goals]

    composed = compose_states(_graph(), state, {"train": _request()})
    assert composed.stopped is False
    final = composed.candidate_state

    assert [p.model_dump(mode="json") for p in final.npc_plans] == plans_before
    assert [g.model_dump(mode="json") for g in final.npc_goals] == goals_before
    # The recipe still did its own work.
    assert final.entity_attributes["character:hero"]["skill"] == 90


def test_the_initial_state_keeps_its_plans_after_a_composition():
    """The engine must not mutate its input, including the plan surface."""
    state = _state()
    snapshot = state.model_dump(mode="json")
    compose_states(_graph(), state, {"train": _request()})
    assert state.model_dump(mode="json") == snapshot


def test_a_refused_composition_rolls_back_without_touching_plans():
    """Atomic rollback must restore the plan surface, not only attributes."""
    state = _state()
    snapshot = state.model_dump(mode="json")
    # The owner has no live attribute, so the stage is lawfully refused.
    composed = compose_states(_graph(), state, {
        "train": _request(owner="character:ghost")})
    assert composed.stopped is True
    assert composed.candidate_state.model_dump(mode="json") == snapshot
    assert [p.model_dump(mode="json") for p in composed.candidate_state.npc_plans] == \
        [p.model_dump(mode="json") for p in state.npc_plans]


def test_a_parallel_group_cannot_merge_plan_changes():
    """A planned-stage mutation is refused rather than silently dropped."""
    from app.services.ure_composition_states import _assert_parallel_mergeable

    state = _state()
    mutated = state.model_copy(deep=True)
    plan = mutated.npc_plans[0]
    mutated.npc_plans[0] = plan.model_copy(update={"status": "completed"})
    # The plan surface changed; the merge helper must report it rather than
    # accept a group where one peer's plan edit would vanish.
    with pytest.raises(ValueError):
        _assert_parallel_mergeable(state, mutated)
