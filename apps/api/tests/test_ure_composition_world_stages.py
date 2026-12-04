"""URE 2.0 U10 composition with the U05 contest and U06 progress solvers.

ADR-URE2-015 requires every reviewed solver to be usable as a composition node.
These two differ from production/allocation/evolution: both bind to a reviewed
``WorldDefinition``, so the composition layer must be handed the real definition
instead of inventing one. A recipe that declares such a stage and then runs
without a world is refused rather than silently skipped.
"""
import pytest

from app.schemas import WorldState
from app.services.ure_composition import (
    COMPOSITION_OPERATIONS, COMPOSITION_VERSION, RecipeGraph, RecipeNode,
    StageWrites,
)
from app.services.ure_composition_states import compose_states

from test_ure_contest_adapter import setup as contest_setup
from test_ure_contest_settlement import reserve as contest_reserve


def node(node_id, operation, minutes=5, writes=("skill",), repeat=1):
    return RecipeNode(node_id, operation, minutes, StageWrites(tuple(writes)), repeat)


def graph(nodes, edges=()):
    return RecipeGraph(COMPOSITION_VERSION, "mixed-recipe", tuple(nodes),
                       tuple(edges), 720)


def contest_inputs():
    """A real reviewed U05 settlement input set, not a synthetic stub."""
    world, state, binding, request, proposal = contest_reserve(contest_setup())
    declared = (binding.actor.credits, *(ch.progress for ch in binding.actor.channels))
    return (world, state,
            (binding, request, proposal, ("saved", "synthetic-settlement"), False),
            declared)


def test_contest_and_progress_are_registered_operations():
    assert "contest" in COMPOSITION_OPERATIONS
    assert "progress" in COMPOSITION_OPERATIONS
    # A node may now be built for either without the old unsupported error.
    assert node("duel", "contest", 2, ("contest_credits",)).operation == "contest"
    assert node("work", "progress", 5, ("craft_progress",)).operation == "progress"


def test_contest_stage_requires_the_reviewed_world_definition():
    """A contest stage cannot run against a bare WorldState."""
    g = graph([node("duel", "contest", 2, ("contest_credits",))])
    with pytest.raises(ValueError, match="requires the reviewed world definition"):
        compose_states(g, WorldState(entity_attributes={"character:lyra": {}}),
                       {"duel": ()})


def test_progress_stage_requires_the_reviewed_world_definition():
    g = graph([node("work", "progress", 5, ("craft_progress",))])
    with pytest.raises(ValueError, match="requires the reviewed world definition"):
        compose_states(g, WorldState(entity_attributes={"character:lyra": {}}),
                       {"work": ()})


def test_a_world_stage_inside_a_recipe_with_world_supplied_still_refuses_a_bad_request():
    """Passing a world does not excuse malformed typed inputs."""
    world, state, request, declared = contest_inputs()
    g = graph([node("duel", "contest", 2, declared)])
    with pytest.raises(ValueError, match="typed settlement inputs"):
        compose_states(g, state, {"duel": ("not", "typed")}, world=world)


def test_contest_stage_settles_and_reports_its_interval():
    world, state, request, declared = contest_inputs()
    binding = request[0]
    g = graph([node("duel", "contest", 5, declared)])
    composed = compose_states(g, state, {"duel": request}, world=world)
    assert composed.stopped is False
    witness = composed.lineage[0][1]
    assert witness.startswith("contest:")
    # A real settlement moves both sides' reviewed counters.
    final = composed.candidate_state.entity_attributes
    assert final[binding.actor.entity_key][binding.actor.credits] != \
        state.entity_attributes[binding.actor.entity_key][binding.actor.credits]


def test_contest_stage_is_deterministic_across_runs():
    world, state, request, declared = contest_inputs()
    g = graph([node("duel", "contest", 5, declared)])
    first = compose_states(g, state, {"duel": request}, world=world)
    second = compose_states(g, state, {"duel": request}, world=world)
    assert first.candidate_state.model_dump(mode="json") == \
        second.candidate_state.model_dump(mode="json")


def test_contest_stage_does_not_mutate_the_authoritative_state():
    world, state, request, declared = contest_inputs()
    binding = request[0]
    snapshot = state.model_dump(mode="json")
    g = graph([node("duel", "contest", 5, declared)])
    compose_states(g, state, {"duel": request}, world=world)
    assert state.model_dump(mode="json") == snapshot
