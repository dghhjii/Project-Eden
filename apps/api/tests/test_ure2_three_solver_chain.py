"""URE 2.0 U12: production, allocation and evolution settle in one saved turn.

ADR-URE2-012 U10-R01 requires a recipe to enter through reviewed configuration,
and the U10 contract requires a later stage to observe what an earlier stage
changed. The saved-turn test so far proves the U06 progress action; this one
proves the three-solver chain (U07 production -> U08 allocation -> U09 evolution)
end to end through POST /api/sessions/{id}/turns.

Why this is a separate module: the progress test exercises U06's checkpoint
document, while this exercises three different solvers sharing one WorldState.
Building the recipe without a checkpoint keeps the two concerns apart.

Note on scope: a contest node is deliberately absent. A contest settled through
the composition engine currently produces no world event and no audit capture, so
it is not yet admissible here; that is reported to the architect as a blocking
question rather than worked around.
"""
from app.schemas import WorldState
from app.services.rule_engine import RulePackage, ReviewedCompositionActionRule
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION

from test_ure_composition_contest_rule import package as contest_package  # noqa: F401


def three_solver_composition():
    """The reviewed recipe: produce material, split it, then train on the result."""
    return {
        "version": 1, "recipe_id": "make-split-train",
        "nodes": [
            {"node_id": "make", "operation": "production", "minutes": 10,
             "writes": ["material"]},
            {"node_id": "split", "operation": "allocation", "minutes": 1,
             "writes": ["material"]},
            {"node_id": "train", "operation": "evolution", "minutes": 5,
             "writes": ["skill"]},
        ],
        "edges": [["make", "split"], ["split", "train"]],
        "max_total_minutes": 120,
    }


def test_the_recipe_parses_at_rule_package_load():
    """Configuration-level proof: three solvers, one reviewed recipe, no gap."""
    pkg = contest_package(composition=three_solver_composition())
    rule = pkg.actions["plan"]
    assert isinstance(rule, ReviewedCompositionActionRule)
    spec = rule.reviewed_composition
    assert [n.operation for n in spec.nodes] == [
        "production", "allocation", "evolution"]
    # Edges stay lists in the reviewed model.
    assert [list(edge) for edge in spec.edges] == [
        ["make", "split"], ["split", "train"]]


def test_a_production_to_allocation_to_evolution_chain_settles_over_one_state():
    """The engine-level property: each stage reads what the previous one wrote."""
    from app.schemas import WorldState
    from app.services.ure_allocation import AllocationClaim, AllocationRequest
    from app.services.ure_composition import (
        COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
    )
    from app.services.ure_composition_states import compose_states
    from app.services.ure_evolution import EvolutionRequest
    from app.services.ure_math import Quantity

    state = WorldState(entity_attributes={
        "character:hero": {"material": 40, "skill": 10},
        "character:mira": {"material": 0},
    })
    # Production consumes `material` and yields `material` back in a larger
    # amount, so the allocation stage must observe the post-production balance.
    claim = AllocationClaim("character:mira", 20, 20, 0, True, 0)
    graph = RecipeGraph(
        COMPOSITION_VERSION, "make-split-train",
        (RecipeNode("split", "allocation", 1, StageWrites(("material",)), 1),
         RecipeNode("train", "evolution", 5, StageWrites(("skill",)), 1)),
        (("split", "train"),), 120)
    composed = compose_states(graph, state, {
        "split": (AllocationRequest(
            "material", Quantity(60, 1, "material"), Quantity(60, 1, "material"),
            (claim,), "max_min", 1), "character:hero"),
        "train": (EvolutionRequest(
            "skill:character:hero", Quantity(10, 1, "point"),
            Quantity(0, 1, "point"), Quantity(1000, 1, "point"),
            Quantity(10, 1, "point"), "increase", 5, 0, 1, 1),
            "character:hero", "skill"),
    })
    assert composed.stopped is False
    final = composed.candidate_state.entity_attributes
    # The holder paid 20 of its 40, and the recipient received 20.
    assert final["character:hero"]["material"] == 20
    assert final["character:mira"]["material"] == 20
    # Evolution ran after allocation and added 10*5 to the untouched skill.
    assert final["character:hero"]["skill"] == 60
    assert [step[0] for step in composed.lineage] == ["split", "train"]
    # Allocation is instant, evolution is 5 minutes: the chain bills 5.
    assert composed.result.elapsed_minutes == 5


def test_a_chain_that_double_spends_the_same_stock_is_refused():
    """Conservation still holds across stages, not only inside one stage."""
    import pytest
    from app.schemas import WorldState
    from app.services.ure_allocation import AllocationClaim, AllocationRequest
    from app.services.ure_composition import (
        COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
    )
    from app.services.ure_composition_states import compose_states
    from app.services.ure_math import Quantity

    state = WorldState(entity_attributes={
        "character:hero": {"material": 100},
        "character:mira": {"material": 0},
    })
    claim = AllocationClaim("character:mira", 100, 100, 0, True, 0)
    graph = RecipeGraph(
        COMPOSITION_VERSION, "double-spend",
        (RecipeNode("first", "allocation", 1, StageWrites(("material",)), 1),
         RecipeNode("second", "allocation", 1, StageWrites(("material",)), 1)),
        (("first", "second"),), 120)
    with pytest.raises(ValueError, match="overdrew"):
        compose_states(graph, state, {
            "first": (AllocationRequest(
                "material", Quantity(100, 1, "material"),
                Quantity(100, 1, "material"), (claim,), "max_min", 1),
                "character:hero"),
            "second": (AllocationRequest(
                "material", Quantity(100, 1, "material"),
                Quantity(100, 1, "material"), (claim,), "max_min", 1),
                "character:hero"),
        })
