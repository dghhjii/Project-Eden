"""URE 2.0 U10 partial policy: atomic vs completed_groups.

ADR-URE2-015 section 4. The recipe still yields exactly one candidate for a
single F3 commit. ``completed_groups`` keeps the last lawfully finished group;
it never writes per node, and a forged or conservation-breaking stage is fatal
under both policies.
"""
import pytest

from app.schemas import WorldState
from app.services.ure_allocation import AllocationClaim, AllocationRequest
from app.services.ure_composition import (
    COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
)
from app.services.ure_composition_states import compose_states
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_math import Quantity


def node(node_id, operation="evolution", minutes=5, writes=("skill",), repeat=1):
    return RecipeNode(node_id, operation, minutes, StageWrites(tuple(writes)), repeat)


def graph(nodes, edges=()):
    return RecipeGraph(COMPOSITION_VERSION, "partial-recipe", tuple(nodes),
                       tuple(edges), 720)


def evolution(current, *, minutes=5, rate=10, upper=1000, attribute="skill",
              owner="character:hero"):
    return (EvolutionRequest(
        f"{attribute}:{owner}", Quantity(current, 1, "point"),
        Quantity(0, 1, "point"), Quantity(upper, 1, "point"),
        Quantity(rate, 1, "point"), "increase", minutes, 0, 1, 1),
        owner, attribute)


def refused_evolution():
    """A lawful refusal: the named owner has no live attribute to evolve.

    This is a business-level rejection, not a forged write, so it is the case
    the partial policy is actually about.
    """
    return evolution(0, owner="character:ghost")


def allocation(stock, demand):
    claim = AllocationClaim("character:mira", demand, demand, 0, True, 0)
    return (AllocationRequest("material", Quantity(stock, 1, "material"),
                              Quantity(stock, 1, "material"), (claim,),
                              "max_min", 1),
            "character:hero")


def state():
    return WorldState(entity_attributes={
        "character:hero": {"material": 100, "skill": 50},
        "character:mira": {"material": 0, "skill": 0},
    })


def test_all_stages_succeed_under_both_policies():
    g = graph([node("a", writes=("skill",)), node("b", writes=("skill",))],
              [("a", "b")])
    for policy in ("atomic", "completed_groups"):
        composed = compose_states(g, state(), {
            "a": evolution(50), "b": evolution(100)}, failure_policy=policy)
        assert composed.stopped is False
        assert composed.partial is False
        assert composed.candidate_state.entity_attributes["character:hero"]["skill"] == 150


def test_atomic_discards_everything_when_a_later_stage_refuses():
    g = graph([node("ok", writes=("skill",)),
               node("bad", writes=("skill",))],
              [("ok", "bad")])
    composed = compose_states(g, state(), {
        "ok": evolution(50),
        "bad": refused_evolution(),
    }, failure_policy="atomic")
    assert composed.stopped is True
    assert composed.partial is False
    # Whole recipe rolled back: the original skill survives.
    assert composed.candidate_state.entity_attributes["character:hero"]["skill"] == 50
    assert composed.lineage == ()


def test_completed_groups_keeps_the_finished_group():
    g = graph([node("ok", writes=("skill",)),
               node("bad", writes=("skill",))],
              [("ok", "bad")])
    composed = compose_states(g, state(), {
        "ok": evolution(50),
        "bad": refused_evolution(),
    }, failure_policy="completed_groups")
    assert composed.stopped is True
    assert composed.partial is True
    # The first group's lawful result is retained: 50 + 50 = 100.
    assert composed.candidate_state.entity_attributes["character:hero"]["skill"] == 100
    assert [item[0] for item in composed.lineage] == ["ok"]


def test_completed_groups_does_not_write_a_failed_group():
    g = graph([node("ok", writes=("skill",)),
               node("bad", writes=("skill",))],
              [("ok", "bad")])
    composed = compose_states(g, state(), {
        "ok": evolution(50),
        "bad": refused_evolution(),
    }, failure_policy="completed_groups")
    # The failed node must leave no witness of its own.
    assert "bad" not in [item[0] for item in composed.lineage]


def test_partial_result_reports_the_stop_reason():
    g = graph([node("ok", writes=("skill",)),
               node("bad", writes=("skill",))], [("ok", "bad")])
    composed = compose_states(g, state(), {
        "ok": evolution(50), "bad": refused_evolution(),
    }, failure_policy="completed_groups")
    assert composed.stop_reason
    assert composed.failure_policy == "completed_groups"
    assert composed.result.stopped is True
    assert composed.result.stop_reason == composed.stop_reason


def test_a_conservation_violation_is_fatal_under_both_policies():
    """Overdrawing stock is never a lawful partial outcome."""
    g = graph([node("first", "allocation", 1, ("material",)),
               node("second", "allocation", 1, ("material",))],
              [("first", "second")])
    for policy in ("atomic", "completed_groups"):
        with pytest.raises(ValueError):
            compose_states(g, state(), {
                "first": allocation(100, 100),
                "second": allocation(100, 100),
            }, failure_policy=policy)


def test_undeclared_write_is_fatal_under_both_policies():
    g = graph([node("sneaky", "evolution", 5, ("nothing",))])
    for policy in ("atomic", "completed_groups"):
        with pytest.raises(ValueError, match="undeclared keys"):
            compose_states(g, state(), {"sneaky": evolution(50)},
                           failure_policy=policy)


def test_undeclared_write_is_fatal_even_in_a_sequential_chain():
    """The declaration is a contract for sequential nodes too."""
    g = graph([node("first", "evolution", 5, ("skill",)),
               node("sneaky", "evolution", 5, ("nothing",))],
              [("first", "sneaky")])
    with pytest.raises(ValueError, match="undeclared keys"):
        compose_states(g, state(), {
            "first": evolution(50), "sneaky": evolution(60)})


def test_unsupported_policy_is_rejected():
    g = graph([node("a")])
    with pytest.raises(ValueError, match="unsupported composition failure policy"):
        compose_states(g, state(), {"a": evolution(50)}, failure_policy="sometimes")


def test_default_policy_is_atomic():
    g = graph([node("ok", writes=("skill",)),
               node("bad", writes=("skill",))], [("ok", "bad")])
    composed = compose_states(g, state(), {
        "ok": evolution(50), "bad": refused_evolution()})
    assert composed.failure_policy == "atomic"
    assert composed.partial is False
    assert composed.candidate_state.entity_attributes["character:hero"]["skill"] == 50
