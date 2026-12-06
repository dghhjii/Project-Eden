"""NPL2 N15-13: URE2 resource-conflict and conservation boundaries.

Use the real URE2 production adapter and composition state executor. The cases
prove that parallel peers cannot claim the same stock, sequential consumers
re-read the live balance instead of reusing the original snapshot, and genuinely
independent resource flows can still settle together. No provider or database is
needed: WorldState is synthetic and every replay identity is test-scoped.
"""
import pytest

from app.schemas import WorldState
from app.services.ure_composition import (
    COMPOSITION_VERSION,
    RecipeGraph,
    RecipeNode,
    StageWrites,
)
from app.services.ure_composition_states import compose_states
from app.services.ure_production_adapter import (
    ProductionPlan,
    build_replay_identity,
    plan_digest,
)


OWNER = "character:hero"
WORLD_ID = "npl2-n15-13-resource-conflict"
SCOPE = ("saved", "npl2-n15-13-resource-conflict")


def _plan(input_key: str, output_key: str) -> ProductionPlan:
    return ProductionPlan(
        conversion_ref=f"{input_key}-to-{output_key}",
        minutes_per_batch=2,
        input_key=input_key,
        input_unit=input_key,
        input_per_batch=2,
        output_key=output_key,
        output_unit=output_key,
        grades=(("standard", 10_000, 3),),
    )


def _request(plan: ProductionPlan, attempt_id: str):
    identity = build_replay_identity(
        world_id=WORLD_ID,
        scope=SCOPE,
        attempt_id=attempt_id,
        actor_key=OWNER,
        plan=plan,
        snapshot_digest="a" * 64,
        configuration_digest=plan_digest(plan),
    )
    return plan, identity, 1


def _node(node_id: str, *writes: str) -> RecipeNode:
    return RecipeNode(
        node_id=node_id,
        operation="production",
        minutes=2,
        writes=StageWrites(tuple(writes)),
    )


def _graph(nodes, edges=()) -> RecipeGraph:
    return RecipeGraph(
        COMPOSITION_VERSION,
        "n15-13-resource-conflict",
        tuple(nodes),
        tuple(edges),
        60,
    )


def _state(**balances) -> WorldState:
    return WorldState(entity_attributes={OWNER: dict(balances)})


def test_parallel_producers_cannot_claim_the_same_input_stock():
    """Distinct outputs do not make a shared input safe to spend in parallel."""
    initial = _state(ore=2, iron=0, steel=0)
    before = initial.model_dump(mode="json")
    iron_plan = _plan("ore", "iron")
    steel_plan = _plan("ore", "steel")
    graph = _graph(
        (
            _node("make_iron", "ore", "iron"),
            _node("make_steel", "ore", "steel"),
        )
    )

    with pytest.raises(
        ValueError, match="parallel composition write conflict on ore"
    ):
        compose_states(
            graph,
            initial,
            {
                "make_iron": _request(iron_plan, "parallel-iron"),
                "make_steel": _request(steel_plan, "parallel-steel"),
            },
        )

    assert initial.model_dump(mode="json") == before


def test_sequential_producer_rechecks_stock_and_atomic_recipe_rolls_back():
    """The second stage must see the first debit, not the opening inventory."""
    initial = _state(ore=2, iron=0, steel=0)
    before = initial.model_dump(mode="json")
    iron_plan = _plan("ore", "iron")
    steel_plan = _plan("ore", "steel")
    graph = _graph(
        (
            _node("make_iron", "ore", "iron"),
            _node("make_steel", "ore", "steel"),
        ),
        edges=(("make_iron", "make_steel"),),
    )

    composed = compose_states(
        graph,
        initial,
        {
            "make_iron": _request(iron_plan, "sequential-iron"),
            "make_steel": _request(steel_plan, "sequential-steel"),
        },
        failure_policy="atomic",
    )

    assert composed.stopped is True
    assert composed.stop_reason == "production stage refused: blocked"
    assert composed.lineage == ()
    assert composed.receipts == ()
    assert composed.candidate_state.model_dump(mode="json") == before
    assert initial.model_dump(mode="json") == before


def test_parallel_producers_with_disjoint_stocks_both_settle():
    """The conflict guard must preserve legal parallel production."""
    initial = _state(ore=2, iron=0, clay=2, tile=0)
    ore_plan = _plan("ore", "iron")
    clay_plan = _plan("clay", "tile")
    graph = _graph(
        (
            _node("make_iron", "ore", "iron"),
            _node("make_tile", "clay", "tile"),
        )
    )

    composed = compose_states(
        graph,
        initial,
        {
            "make_iron": _request(ore_plan, "disjoint-iron"),
            "make_tile": _request(clay_plan, "disjoint-tile"),
        },
    )

    values = composed.candidate_state.entity_attributes[OWNER]
    assert composed.completed is True
    assert values == {"ore": 0, "iron": 3, "clay": 0, "tile": 3}
    assert {node_id for node_id, _ in composed.lineage} == {
        "make_iron", "make_tile"
    }
    assert len(composed.receipts) == 2
    assert initial.entity_attributes[OWNER] == {
        "ore": 2, "iron": 0, "clay": 2, "tile": 0
    }
