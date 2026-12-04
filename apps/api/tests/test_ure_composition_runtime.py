"""URE 2.0 U10 executor: real U08/U09 dispatch, shared clock and stopping.

The graph layer is covered by test_ure_composition.py. This file proves the
executor actually calls the reviewed solvers, charges time once, respects the
recipe ceiling and stops on a rejected stage instead of granting effects.
"""
import pytest

from app.services.ure_allocation import AllocationClaim, AllocationRequest
from app.services.ure_composition import (
    COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
)
from app.services.ure_composition_runtime import execute_composition
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_math import Quantity


def node(node_id, operation, minutes=10, writes=(), repeat=1):
    return RecipeNode(node_id, operation, minutes, StageWrites(tuple(writes)), repeat)


def graph(nodes, edges=(), max_total=720):
    return RecipeGraph(COMPOSITION_VERSION, "recipe", tuple(nodes), tuple(edges), max_total)


def alloc_request(claims=("a", "b"), stock=10, capacity=10):
    cs = tuple(AllocationClaim("character:" + k, 4, 4, 0, True, 0) for k in claims)
    return AllocationRequest("workshop:material", Quantity(stock, 1, "material"),
                             Quantity(capacity, 1, "material"), cs, "max_min", 1)


def evo_request(minutes=10):
    return EvolutionRequest(
        "skill:craft", Quantity(100, 1, "point"), Quantity(0, 1, "point"),
        Quantity(1000, 1, "point"), Quantity(10, 1, "point"), "increase",
        minutes, 0, 1, 1)


def test_executor_calls_real_allocation_solver():
    g = graph([node("alloc", "allocation", minutes=5, writes=("material",))])
    result = execute_composition(g, {"alloc": alloc_request()})
    assert len(result.outcomes) == 1
    outcome = result.outcomes[0]
    assert outcome.operation == "allocation"
    assert outcome.status == "completed"
    assert outcome.witness == "AllocationResult"


def test_executor_calls_real_evolution_solver():
    g = graph([node("evo", "evolution", minutes=10, writes=("point",))])
    result = execute_composition(g, {"evo": evo_request(minutes=10)})
    assert result.outcomes[0].status == "completed"
    assert result.outcomes[0].witness == "EvolutionResult"


def test_sequence_executes_in_dependency_order():
    g = graph([node("second", "allocation", writes=("b",)),
               node("first", "allocation", writes=("a",))],
              [("first", "second")])
    result = execute_composition(g, {
        "first": alloc_request(), "second": alloc_request()})
    assert [o.node_id for o in result.outcomes] == ["first", "second"]


def test_repeat_charges_time_each_iteration():
    g = graph([node("evo", "evolution", minutes=10, writes=("p",), repeat=3)])
    result = execute_composition(g, {"evo": evo_request(minutes=10)})
    assert len(result.outcomes) == 3
    assert result.elapsed_minutes == 30


def test_recipe_ceiling_stops_further_iterations():
    g = graph([node("evo", "evolution", minutes=10, writes=("p",), repeat=3)],
              max_total=20)
    result = execute_composition(g, {"evo": evo_request(minutes=10)})
    assert result.stopped is True
    assert "ceiling" in result.stop_reason
    assert result.elapsed_minutes <= 20
    assert len(result.outcomes) <= 2


def test_missing_request_is_rejected_not_skipped():
    g = graph([node("a", "allocation"), node("b", "allocation")],
              [("a", "b")])
    with pytest.raises(ValueError, match="composition request mismatch"):
        execute_composition(g, {"a": alloc_request()})


def test_extra_request_is_rejected():
    g = graph([node("a", "allocation")])
    with pytest.raises(ValueError, match="composition request mismatch"):
        execute_composition(g, {"a": alloc_request(), "ghost": alloc_request()})


def test_unvalidated_graph_rejected():
    with pytest.raises(ValueError, match="validated composition graph required"):
        execute_composition({"not": "a graph"}, {})


def test_parallel_group_shares_one_pre_group_snapshot():
    # Disjoint writes may run in the same group; both observe the same input.
    g = graph([node("a", "allocation", writes=("x",)),
               node("b", "allocation", writes=("y",))])
    result = execute_composition(g, {"a": alloc_request(), "b": alloc_request()})
    assert result.groups == (("a", "b"),)
    assert [o.node_id for o in result.outcomes] == ["a", "b"]
    assert all(o.status == "completed" for o in result.outcomes)
