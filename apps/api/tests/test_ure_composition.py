"""URE 2.0 U10 bounded composition graph: ordering and conflict rules.

Detached solver-core evidence only. No WorldState write, no clock advance, no
persistence, no authority. Real U07/U08/U09 execution is covered separately.
"""
import pytest

from app.services.ure_composition import (
    COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
)


def node(node_id, operation="production", minutes=10, writes=(), repeat=1):
    return RecipeNode(node_id, operation, minutes, StageWrites(tuple(writes)), repeat)


def graph(nodes, edges=(), max_total=720, recipe_id="recipe"):
    return RecipeGraph(COMPOSITION_VERSION, recipe_id, tuple(nodes), tuple(edges), max_total)


def test_sequence_orders_by_dependency_not_declaration():
    g = graph([node("c"), node("a"), node("b")],
              [("a", "b"), ("b", "c")])
    assert g.order() == ("a", "b", "c")


def test_independent_nodes_settle_in_stable_id_order():
    g = graph([node("z"), node("m"), node("a")])
    assert g.order() == ("a", "m", "z")


def test_cycle_is_rejected_not_silently_reordered():
    g = graph([node("a"), node("b"), node("c")],
              [("a", "b"), ("b", "c"), ("c", "a")])
    with pytest.raises(ValueError, match="cycle"):
        g.order()


def test_self_dependency_rejected_at_construction():
    with pytest.raises(ValueError, match="self dependency"):
        graph([node("a")], [("a", "a")])


def test_edge_to_unknown_node_rejected():
    with pytest.raises(ValueError, match="unknown node"):
        graph([node("a")], [("a", "ghost")])


def test_duplicate_node_id_rejected():
    with pytest.raises(ValueError, match="duplicate composition node id"):
        graph([node("a"), node("a")])


def test_parallel_group_rejects_overlapping_writes():
    g = graph([node("a", writes=("inv",)), node("b", writes=("inv",))])
    with pytest.raises(ValueError, match="parallel composition write conflict"):
        g.parallel_groups()


def test_parallel_group_allows_disjoint_writes():
    g = graph([node("a", writes=("inv",)), node("b", writes=("gold",))])
    assert g.parallel_groups() == (("a", "b"),)


def test_dependent_stages_may_share_a_write_key():
    # Sequence is lawful: b runs after a, so no simultaneous conflict exists.
    g = graph([node("a", writes=("inv",)), node("b", writes=("inv",))],
              [("a", "b")])
    assert g.parallel_groups() == (("a",), ("b",))


def test_parallel_group_is_level_based():
    g = graph([node("a"), node("b"), node("c")], [("a", "c"), ("b", "c")])
    assert g.parallel_groups() == (("a", "b"), ("c",))


def test_repeat_multiplies_charged_minutes():
    n = node("a", minutes=10, repeat=3)
    assert n.total_minutes == 30


def test_repeat_is_bounded():
    with pytest.raises(ValueError, match="bounded composition integer"):
        node("a", repeat=99)


def test_minutes_must_be_positive_and_bounded():
    with pytest.raises(ValueError):
        node("a", minutes=0)
    with pytest.raises(ValueError):
        node("a", minutes=721)


def test_unsupported_operation_rejected():
    with pytest.raises(ValueError, match="unsupported composition operation"):
        RecipeNode("a", "eval", 10, StageWrites(()))


def test_duplicate_write_key_in_one_stage_rejected():
    with pytest.raises(ValueError, match="duplicate composition write key"):
        StageWrites(("inv", "inv"))


def test_non_ascii_or_empty_key_rejected():
    with pytest.raises(ValueError, match="invalid composition key"):
        node("")
    with pytest.raises(ValueError, match="invalid composition key"):
        node("坏")
    with pytest.raises(ValueError, match="invalid composition key"):
        node("a b")


def test_graph_rejects_wrong_version():
    with pytest.raises(ValueError, match="unsupported composition version"):
        RecipeGraph(2, "recipe", (node("a"),), (), 720)


def test_graph_rejects_empty_node_list():
    with pytest.raises(ValueError, match="invalid composition node list"):
        RecipeGraph(COMPOSITION_VERSION, "recipe", (), (), 720)


def test_graph_rejects_too_many_nodes():
    nodes = tuple(node(f"n{i:02d}") for i in range(33))
    with pytest.raises(ValueError, match="invalid composition node list"):
        RecipeGraph(COMPOSITION_VERSION, "recipe", nodes, (), 720)
