"""URE 2.0 U10 rule binding: a reviewed recipe is prepared and validated once.

ADR-URE2-012 U10-R01 requires the Recipe to enter through a reviewed
configuration. This proves the plan layer validates what it should - bounds,
duplicates, cycles, parallel write conflicts, request coverage - before any
settlement happens.
"""
import pytest

from app.schemas import WorldState
from app.services.ure_allocation import AllocationClaim, AllocationRequest
from app.services.ure_composition import RecipeGraph
from app.services.ure_composition_rule import (
    CompositionStage, ReviewedCompositionPlan, prepare_plan, settle_composition,
)
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_math import Quantity


def allocation_request(stock=100, demand=40):
    claim = AllocationClaim("character:mira", demand, demand, 0, True, 0)
    return (AllocationRequest("material", Quantity(stock, 1, "material"),
                              Quantity(stock, 1, "material"), (claim,),
                              "max_min", 1),
            "character:hero")


def evolution_request(minutes=5, rate=10):
    return (EvolutionRequest(
        "skill:character:hero", Quantity(50, 1, "point"),
        Quantity(0, 1, "point"), Quantity(1000, 1, "point"),
        Quantity(rate, 1, "point"), "increase", minutes, 0, 1, 1),
        "character:hero", "skill")


def stage(node_id, operation, minutes=5, writes=("material",), repeat=1):
    return CompositionStage(node_id, operation, minutes, tuple(writes), repeat)


def state():
    return WorldState(entity_attributes={
        "character:hero": {"material": 100, "skill": 50},
        "character:mira": {"material": 0},
    })


def test_valid_plan_prepares_and_settles():
    plan = prepare_plan(
        recipe_id="make-and-grow",
        stages=(stage("split", "allocation", 1), stage("grow", "evolution", 5, ("skill",))),
        edges=(("split", "grow"),),
        requests={"split": allocation_request(), "grow": evolution_request()},
    )
    assert type(plan) is ReviewedCompositionPlan
    assert isinstance(plan.graph(), RecipeGraph)
    composed = settle_composition(plan, state())
    final = composed.candidate_state.entity_attributes
    assert final["character:mira"]["material"] == 40
    assert final["character:hero"]["material"] == 60
    assert final["character:hero"]["skill"] == 100


def test_missing_request_is_rejected_before_settlement():
    with pytest.raises(ValueError, match="composition request mismatch"):
        prepare_plan(recipe_id="r", stages=(stage("a", "allocation", 1),),
                     edges=(), requests={})


def test_duplicate_stage_id_is_rejected():
    with pytest.raises(ValueError, match="duplicate composition stage id"):
        prepare_plan(recipe_id="r",
                     stages=(stage("a", "allocation", 1), stage("a", "evolution", 5, ("skill",))),
                     edges=(),
                     requests={"a": allocation_request()})


def test_cycle_is_rejected_at_prepare_time():
    with pytest.raises(ValueError, match="cycle"):
        prepare_plan(
            recipe_id="r",
            stages=(stage("a", "allocation", 1), stage("b", "allocation", 1)),
            edges=(("a", "b"), ("b", "a")),
            requests={"a": allocation_request(), "b": allocation_request()})


def test_parallel_write_conflict_is_rejected_at_prepare_time():
    with pytest.raises(ValueError, match="write conflict"):
        prepare_plan(
            recipe_id="r",
            stages=(stage("a", "allocation", 1, ("material",)),
                    stage("b", "allocation", 1, ("material",))),
            edges=(),
            requests={"a": allocation_request(), "b": allocation_request()})


def test_empty_recipe_id_is_rejected():
    with pytest.raises(ValueError, match="recipe id required"):
        prepare_plan(recipe_id="  ", stages=(stage("a", "allocation", 1),),
                     edges=(), requests={"a": allocation_request()})


def test_wrong_plan_or_state_type_is_rejected():
    plan = prepare_plan(recipe_id="r", stages=(stage("a", "allocation", 1),),
                        edges=(), requests={"a": allocation_request()})
    with pytest.raises(ValueError, match="reviewed composition plan required"):
        settle_composition({"not": "plan"}, state())
    with pytest.raises(ValueError, match="authoritative composition state required"):
        settle_composition(plan, {"not": "state"})


def test_declared_writes_must_be_disjoint_only_within_a_parallel_group():
    # Sequence may reuse a key because the stages cannot overlap.
    plan = prepare_plan(
        recipe_id="r",
        stages=(stage("a", "allocation", 1, ("material",)),
                stage("b", "allocation", 1, ("material",))),
        edges=(("a", "b"),),
        requests={"a": allocation_request(), "b": allocation_request()})
    assert plan.graph().parallel_groups() == (("a",), ("b",))
