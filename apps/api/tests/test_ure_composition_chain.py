"""URE 2.0 U10 end-to-end: production -> allocation -> evolution in one recipe.

ADR-URE2-012 requires exactly this chain: node B must read what node A produced,
and node C must read what B changed. Concatenating three independent settlements
against one snapshot would not satisfy it, so the assertions here check that the
later stages observe the earlier effects.

The chain is executed inside one composition, not by calling the turn API three
times.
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


def node(node_id, operation, minutes, writes):
    return RecipeNode(node_id, operation, minutes, StageWrites(tuple(writes)), 1)


def graph(nodes, edges):
    return RecipeGraph(COMPOSITION_VERSION, "craft-chain", tuple(nodes),
                       tuple(edges), 720)


def evolution(minutes=5, rate=10, upper=1000):
    return (EvolutionRequest(
        "skill:character:hero", Quantity(50, 1, "point"),
        Quantity(0, 1, "point"), Quantity(upper, 1, "point"),
        Quantity(rate, 1, "point"), "increase", minutes, 0, 1, 1),
        "character:hero", "skill")


def allocation(claims, stock, capacity):
    request = AllocationRequest(
        "material", Quantity(stock, 1, "material"),
        Quantity(capacity, 1, "material"), tuple(claims), "max_min", 1)
    return (request, "character:hero")


def claim(key, demand):
    return AllocationClaim(key, demand, demand, 0, True, 0)


def test_production_allocation_evolution_read_each_others_state():
    g = graph(
        [node("make", "allocation", 10, ("material",)),
         node("split", "allocation", 1, ("material",)),
         node("grow", "evolution", 5, ("skill",))],
        [("make", "split"), ("split", "grow")])
    initial = WorldState(entity_attributes={
        "character:hero": {"material": 100, "skill": 50},
        "character:mira": {"material": 0},
    })
    composed = compose_states(g, initial, {
        # 100 material granted to mira, holder debited by the same amount.
        "make": allocation((claim("character:mira", 40),), 100, 100),
        # A second stage draws on what remains: the holder now has 60.
        "split": allocation((claim("character:mira", 30),), 60, 60),
        "grow": evolution(),
    })
    final = composed.candidate_state.entity_attributes
    # mira received 40 then 30: the second stage saw the first stage's state.
    assert final["character:mira"]["material"] == 70
    # The holder paid 40 and then 30, so it holds 30, not 100.
    assert final["character:hero"]["material"] == 30
    # Evolution ran after both and started from the initial 50.
    assert final["character:hero"]["skill"] == 100
    assert [step[0] for step in composed.lineage] == ["make", "split", "grow"]


def test_a_later_stage_cannot_spend_the_same_stock_twice():
    # Two sequential stages each try to grant 100 from a 100 holder.
    g = graph(
        [node("first", "allocation", 1, ("material",)),
         node("second", "allocation", 1, ("material",))],
        [("first", "second")])
    initial = WorldState(entity_attributes={
        "character:hero": {"material": 100},
        "character:mira": {"material": 0},
    })
    with pytest.raises(ValueError, match="overdrew"):
        compose_states(g, initial, {
            "first": allocation((claim("character:mira", 100),), 100, 100),
            "second": allocation((claim("character:mira", 100),), 100, 100),
        })


def test_evolution_after_allocation_sees_the_final_holder_value():
    g = graph(
        [node("split", "allocation", 1, ("material",)),
         node("grow", "evolution", 5, ("skill",))],
        [("split", "grow")])
    initial = WorldState(entity_attributes={
        "character:hero": {"material": 100, "skill": 50},
        "character:mira": {"material": 0},
    })
    composed = compose_states(g, initial, {
        "split": allocation((claim("character:mira", 60),), 100, 100),
        "grow": evolution(minutes=5, rate=10),
    })
    final = composed.candidate_state.entity_attributes
    assert final["character:hero"]["material"] == 40
    assert final["character:hero"]["skill"] == 100


def test_initial_state_survives_the_whole_chain():
    g = graph(
        [node("make", "allocation", 1, ("material",)),
         node("grow", "evolution", 5, ("skill",))],
        [("make", "grow")])
    initial = WorldState(entity_attributes={
        "character:hero": {"material": 100, "skill": 50},
        "character:mira": {"material": 0},
    })
    snapshot = initial.model_dump(mode="json")
    compose_states(g, initial, {
        "make": allocation((claim("character:mira", 40),), 100, 100),
        "grow": evolution(),
    })
    assert initial.model_dump(mode="json") == snapshot


def test_chain_is_deterministic_across_runs():
    def run():
        g = graph(
            [node("make", "allocation", 1, ("material",)),
             node("grow", "evolution", 5, ("skill",))],
            [("make", "grow")])
        initial = WorldState(entity_attributes={
            "character:hero": {"material": 100, "skill": 50},
            "character:mira": {"material": 0},
        })
        return compose_states(g, initial, {
            "make": allocation((claim("character:mira", 40),), 100, 100),
            "grow": evolution(),
        }).candidate_state.model_dump(mode="json")

    assert run() == run()
