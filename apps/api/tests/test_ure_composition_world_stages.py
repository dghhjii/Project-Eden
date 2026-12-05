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
    COMPOSITION_OPERATIONS, COMPOSITION_VERSION, CompositionContractError,
    RecipeGraph, RecipeNode, StageWrites,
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


def test_a_contest_stage_refuses_a_synthetic_unreviewed_binding():
    """A contest node now settles, but only with a genuine F5-reviewed binding.

    The synthetic ``ContestBinding`` in this fixture is not an F5 review receipt,
    so the adapter must fail closed rather than settle an unaudited contest. The
    real reviewed path (a stored receipt or the in-world review record) is proven
    in the composition module matrix; this test pins that a bare binding is not
    accepted and that the authoritative state is untouched.
    """
    from app.services.ure_composition_states import compose_states

    world, state, request, declared = contest_inputs()
    snapshot = state.model_dump(mode="json")
    g = graph([node("duel", "contest", 5, declared)])
    composed = compose_states(g, state, {"duel": request}, world=world,
                              checkpoint_scope=("saved", "synthetic-settlement"))
    # The synthetic binding does not carry a confirmed review, so it is refused
    # as a lawful stop, not settled and not mutated in place.
    assert composed.stopped is True
    assert composed.receipts == ()
    assert state.model_dump(mode="json") == snapshot


def test_an_ephemeral_contest_stage_without_a_reviewed_record_is_refused():
    """A stateless contest still requires the reserved in-world review record.

    The synthetic ``ContestBinding`` in this fixture is not a reviewed record, so
    the ephemeral path must fail closed exactly like the saved one. This replaces
    the old blanket "contest needs a saved scope" refusal: the v2 stateless path
    is now real, but it may only use an actual reviewed world.
    """
    world, state, request, declared = contest_inputs()
    ephemeral = (request[0], request[1], request[2], ("ephemeral", "ephemeral"), False)
    g = graph([node("duel", "contest", 5, declared)])
    snapshot = state.model_dump(mode="json")
    composed = compose_states(g, state, {"duel": ephemeral}, world=world,
                              checkpoint_scope=("ephemeral", "ephemeral"))
    assert composed.stopped is True
    assert composed.receipts == ()
    assert state.model_dump(mode="json") == snapshot
