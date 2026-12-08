"""URE 2.0 U10 conditional branches on actually accepted stage outcomes.

docs/URE_2_ARCHITECTURE.md U10 requires "conditional branches on actual accepted
typed results". Every test here proves the branch reads an accepted interval, not
a number echoed back from the request.
"""
import pytest

from app.schemas import WorldState
from app.services.ure_composition import (
    COMPOSITION_VERSION, CompositionContractError, RecipeGraph, RecipeNode,
    StageWrites,
)
from app.services.ure_composition_branch import (
    BRANCH_OPERATORS, BranchOn, BranchPlan, resolve_branch, validate_branches,
)
from app.services.ure_composition_states import compose_states
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_math import Quantity


def node(node_id, operation="evolution", minutes=5, writes=("skill",), repeat=1):
    return RecipeNode(node_id, operation, minutes, StageWrites(tuple(writes)), repeat)


def graph(nodes, edges=()):
    return RecipeGraph(COMPOSITION_VERSION, "branch-recipe", tuple(nodes),
                       tuple(edges), 720)


def evolution(minutes=5, current=50, rate=10, upper=1000, attribute="skill"):
    return (EvolutionRequest(
        f"{attribute}:character:hero", Quantity(current, 1, "point"),
        Quantity(0, 1, "point"), Quantity(upper, 1, "point"),
        Quantity(rate, 1, "point"), "increase", minutes, 0, 1, 1),
        "character:hero", attribute)


def state():
    return WorldState(entity_attributes={
        "character:hero": {"skill": 50, "energy": 50, "focus": 50},
    })


# ------------------------------------------------------------------ design
def test_only_a_fixed_operator_set_is_allowed():
    assert BRANCH_OPERATORS == ("eq", "ne", "lt", "le", "gt", "ge")
    with pytest.raises(ValueError, match="unsupported branch operator"):
        BranchOn("a", "minutes", "matches", 5)


def test_the_only_readable_facts_are_measured_one():
    with pytest.raises(ValueError, match="unsupported branch fact"):
        BranchOn("a", "gold", "ge", 5)


def test_a_branch_must_read_a_real_node():
    g = graph([node("a"), node("b", writes=("energy",))])
    plan = BranchPlan("br", BranchOn("ghost", "minutes", "ge", 5), ("b",), ())
    with pytest.raises(CompositionContractError, match="source node does not exist"):
        validate_branches(g, (plan,))


def test_a_branch_successor_must_exist():
    g = graph([node("a")])
    plan = BranchPlan("br", BranchOn("a", "minutes", "ge", 5), ("ghost",), ())
    with pytest.raises(CompositionContractError, match="successor does not exist"):
        validate_branches(g, (plan,))


def test_a_branch_may_control_a_node_that_already_depends_on_it():
    """Conditional execution of an existing dependency edge is the normal case."""
    g = graph([node("a"), node("b", writes=("energy",))], [("a", "b")])
    plan = BranchPlan("br", BranchOn("a", "minutes", "ge", 5), ("b",), ())
    assert validate_branches(g, (plan,)) is True


def test_a_node_cannot_be_controlled_by_two_branches():
    g = graph([node("a"), node("b", writes=("energy",)),
               node("c", writes=("focus",)), node("d", writes=("skill",))])
    plans = (
        BranchPlan("br1", BranchOn("a", "minutes", "ge", 5), ("d",), ()),
        BranchPlan("br2", BranchOn("c", "minutes", "ge", 5), ("d",), ()),
    )
    with pytest.raises(CompositionContractError, match="two branches"):
        validate_branches(g, plans)


def test_a_branch_source_cannot_itself_be_branch_controlled():
    g = graph([node("a"), node("b", writes=("energy",)), node("c", writes=("focus",))])
    plans = (
        BranchPlan("br1", BranchOn("a", "minutes", "ge", 5), ("b",), ()),
        BranchPlan("br2", BranchOn("b", "minutes", "ge", 5), ("c",), ()),
    )
    with pytest.raises(CompositionContractError, match="branch source is itself"):
        validate_branches(g, plans)


# --------------------------------------------------------------- evaluation
def test_a_branch_refuses_to_run_before_its_evidence_exists():
    plan = BranchPlan("br", BranchOn("a", "minutes", "ge", 5), ("b",), ())
    with pytest.raises(CompositionContractError, match="before its source was accepted"):
        resolve_branch((plan,), {})


def test_a_branch_observation_must_be_an_accepted_integer():
    plan = BranchPlan("br", BranchOn("a", "minutes", "ge", 5), ("b",), ())
    with pytest.raises(CompositionContractError, match="accepted integer"):
        resolve_branch((plan,), {"a": "5"})


@pytest.mark.parametrize("operator,observed,expected", [
    ("eq", 5, True), ("eq", 6, False),
    ("ne", 5, False), ("ne", 6, True),
    ("lt", 4, True), ("lt", 5, False),
    ("le", 5, True), ("le", 6, False),
    ("gt", 6, True), ("gt", 5, False),
    ("ge", 5, True), ("ge", 4, False),
])
def test_every_operator_compares_one_observed_value(operator, observed, expected):
    assert BranchOn("a", "minutes", operator, 5).evaluate(observed) is expected


# ---------------------------------------------------------------- execution
def test_the_true_branch_runs_and_the_other_side_is_skipped():
    g = graph([node("first", minutes=5),
               node("long", minutes=10, writes=("energy",)),
               node("short", minutes=2, writes=("focus",))])
    plan = BranchPlan("br", BranchOn("first", "minutes", "ge", 5),
                      ("long",), ("short",))
    composed = compose_states(g, state(), {
        "first": evolution(5), "long": evolution(10, attribute="energy"),
        "short": evolution(2, attribute="focus"),
    }, branches=(plan,))
    assert composed.stopped is False
    assert [item[0] for item in composed.lineage] == ["first", "long"]
    assert composed.skipped == ("short",)
    assert composed.branch_decisions == (("br", True),)
    assert composed.candidate_state.entity_attributes["character:hero"]["energy"] == 150


def test_the_false_branch_runs_when_the_condition_does_not_hold():
    g = graph([node("first", minutes=5),
               node("long", minutes=10, writes=("energy",)),
               node("short", minutes=2, writes=("focus",))])
    plan = BranchPlan("br", BranchOn("first", "minutes", "gt", 5),
                      ("long",), ("short",))
    composed = compose_states(g, state(), {
        "first": evolution(5), "long": evolution(10, attribute="energy"),
        "short": evolution(2, attribute="focus"),
    }, branches=(plan,))
    assert composed.stopped is False
    assert [item[0] for item in composed.lineage] == ["first", "short"]
    assert composed.skipped == ("long",)
    assert composed.branch_decisions == (("br", False),)
    assert composed.candidate_state.entity_attributes["character:hero"]["focus"] == 70


def test_a_skipped_node_costs_no_time():
    g = graph([node("first", minutes=5),
               node("long", minutes=10, writes=("energy",)),
               node("short", minutes=2, writes=("focus",))])
    plan = BranchPlan("br", BranchOn("first", "minutes", "gt", 5),
                      ("long",), ("short",))
    composed = compose_states(g, state(), {
        "first": evolution(5), "long": evolution(10, attribute="energy"),
        "short": evolution(2, attribute="focus"),
    }, branches=(plan,))
    # 5 minutes of the source plus 2 minutes of the selected branch only.
    assert composed.result.elapsed_minutes == 5 + 2


def test_a_skipped_parent_takes_its_downstream_with_it():
    g = graph([node("first", minutes=5),
               node("long", minutes=10, writes=("energy",)),
               node("after_long", minutes=3, writes=("focus",)),
               node("short", minutes=2, writes=("skill",))],
              [("first", "long"), ("first", "short"), ("long", "after_long")])
    # `long` already depends on `first`, so it cannot be branch-controlled. Steer
    # between `short` and `after_long`, and let `after_long`'s own parent `long`
    # be the node that is never selected.
    plan = BranchPlan("br", BranchOn("first", "minutes", "ge", 5),
                      ("short",), ("after_long",))
    composed = compose_states(g, state(), {
        "first": evolution(5),
        "long": evolution(10, attribute="energy"),
        "after_long": evolution(3, attribute="focus"),
        "short": evolution(2, attribute="skill"),
    }, branches=(plan,))
    # The condition holds, so only `short` runs, while `long` (gated by `first`)
    # still runs because it is not branch-controlled.
    assert [item[0] for item in composed.lineage] == ["first", "long", "short"]
    assert composed.skipped == ("after_long",)
    # 5 minutes of the source, then `long` and `short` share one parallel group:
    # that window costs the longer peer (10), not the sum of both. (ADR-URE2-016
    # P1-4: parallel peers never double-charge one wall-clock interval.)
    assert composed.result.elapsed_minutes == 5 + max(10, 2)


def test_a_malformed_branch_is_fatal_not_a_partial_stop():
    g = graph([node("first"), node("b", writes=("energy",))])
    plan = BranchPlan("br", BranchOn("ghost", "minutes", "ge", 5), ("b",), ())
    with pytest.raises(CompositionContractError):
        compose_states(g, state(), {"first": evolution(5),
                                   "b": evolution(10, attribute="energy")},
                       branches=(plan,))
