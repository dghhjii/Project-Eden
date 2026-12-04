"""URE 2.0 U10: a repeated stage really executes N times and is billed N times.

`repeat` existed on RecipeNode from the start and was tested only at configuration
level. That is the same blind spot that let a production composition crash the
first time it ran: parsing is not execution. These tests run the repetition.

The contract being pinned:
- each iteration integrates from the value the previous iteration produced, not
  from the original request
- the billed interval is the stage interval times the repetition count
- the lineage records one witness per iteration, so a repeat cannot silently
  collapse into a single settlement
"""
import pytest

from app.schemas import WorldState
from app.services.ure_composition import (
    COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
)
from app.services.ure_composition_states import compose_states
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_math import Quantity


def _graph(repeat):
    return RecipeGraph(COMPOSITION_VERSION, "repeat-recipe",
                       (RecipeNode("train", "evolution", 5,
                                  StageWrites(("skill",)), repeat),), (), 720)


def _request(current):
    return (EvolutionRequest(
        "skill:character:hero", Quantity(current, 1, "point"),
        Quantity(0, 1, "point"), Quantity(1000, 1, "point"),
        Quantity(10, 1, "point"), "increase", 5, 0, 1, 1),
        "character:hero", "skill")


def _state():
    return WorldState(entity_attributes={"character:hero": {"skill": 40}})


@pytest.mark.parametrize("repeat,expected", [(1, 90), (2, 140), (3, 190)])
def test_each_iteration_integrates_from_the_previous_result(repeat, expected):
    """A repeat must chain, not reapply the original request."""
    composed = compose_states(_graph(repeat), _state(), {"train": _request(40)})
    assert composed.stopped is False
    assert composed.candidate_state.entity_attributes["character:hero"]["skill"] \
        == expected


@pytest.mark.parametrize("repeat", [1, 2, 3])
def test_the_billed_interval_is_the_stage_times_the_repeat(repeat):
    composed = compose_states(_graph(repeat), _state(), {"train": _request(40)})
    assert composed.result.elapsed_minutes == 5 * repeat


@pytest.mark.parametrize("repeat", [1, 2, 3])
def test_the_lineage_records_one_witness_per_iteration(repeat):
    composed = compose_states(_graph(repeat), _state(), {"train": _request(40)})
    assert [step[0] for step in composed.lineage] == ["train"] * repeat


def test_a_repeat_stops_billing_once_the_reviewed_ceiling_is_reached():
    """8 ticks of room at 50 ticks per iteration: one minute reaches the bound.

    The solver reports minutes=1 with stop_reason "bound", so the first iteration
    costs one minute and the following iterations integrate from the ceiling and
    cost nothing. The repeat still runs all three times, which is the property
    worth pinning: it must not silently drop the later iterations, and it must not
    bill them either.
    """
    state = WorldState(entity_attributes={"character:hero": {"skill": 40}})
    request = (EvolutionRequest(
        "skill:character:hero", Quantity(40, 1, "point"),
        Quantity(0, 1, "point"), Quantity(48, 1, "point"),
        Quantity(10, 1, "point"), "increase", 5, 0, 1, 1),
        "character:hero", "skill")
    composed = compose_states(_graph(3), state, {"train": request})
    assert composed.stopped is False
    assert composed.candidate_state.entity_attributes["character:hero"]["skill"] == 48
    # All three iterations ran, and only the productive one was billed.
    assert len(composed.lineage) == 3
    assert composed.result.elapsed_minutes == 1
    # The later iterations are recorded as having changed nothing, not as absent.
    assert [witness for _, witness in composed.lineage] == [
        "evolution:changed", "evolution:noop", "evolution:noop"]
