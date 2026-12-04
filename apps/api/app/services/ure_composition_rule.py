"""URE 2.0 U10 composition rule: one reviewed action drives a whole recipe.

ADR-URE2-012 U10-R01: a Recipe must enter the runtime through a reviewed
configuration, not by a test constructing a graph directly. This module binds a
reviewed composition plan to the existing executor so a single player action can
settle a multi-stage recipe.

The plan is declarative and bounded. It reuses the reviewed sub-plans already
validated by U07/U08/U09 rather than restating their arithmetic, so there is one
authority per solver.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.schemas import WorldState
from app.services.ure_composition import (
    COMPOSITION_VERSION, MAX_NODES, RecipeGraph, RecipeNode, StageWrites,
)
from app.services.ure_composition_states import ComposedState, compose_states


@dataclass(frozen=True)
class CompositionStage:
    """One reviewed stage: which solver, how long, what it may write."""

    node_id: str
    operation: str
    minutes: int
    writes: tuple[str, ...]
    repeat: int = 1


@dataclass(frozen=True)
class ReviewedCompositionPlan:
    """A reviewed recipe plus the prepared typed request per stage."""

    recipe_id: str
    stages: tuple[CompositionStage, ...]
    edges: tuple[tuple[str, str], ...]
    requests: dict
    max_total_minutes: int = 720

    def graph(self):
        nodes = tuple(
            RecipeNode(stage.node_id, stage.operation, stage.minutes,
                       StageWrites(stage.writes), stage.repeat)
            for stage in self.stages)
        return RecipeGraph(COMPOSITION_VERSION, self.recipe_id, nodes,
                           tuple(self.edges), self.max_total_minutes)


def prepare_plan(*, recipe_id, stages, edges, requests, max_total_minutes=720):
    """Validate a reviewed plan and its request map before execution."""
    if type(recipe_id) is not str or not recipe_id.strip():
        raise ValueError("composition recipe id required")
    if type(stages) is not tuple or not 1 <= len(stages) <= MAX_NODES:
        raise ValueError("composition stages out of bounds")
    if any(type(item) is not CompositionStage for item in stages):
        raise ValueError("typed composition stages required")
    ids = [item.node_id for item in stages]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate composition stage id")
    if set(requests) != set(ids):
        raise ValueError("composition request mismatch")
    plan = ReviewedCompositionPlan(recipe_id, stages, tuple(edges), requests,
                                   max_total_minutes)
    # Constructing the graph validates cycles, edges and parallel write conflicts.
    plan.graph().parallel_groups()
    return plan


def settle_composition(plan, initial):
    """Execute a reviewed composition against the authoritative state.

    Returns the detached candidate; F3 remains the only writer. A stage that
    refuses stops the composition, so no partial write is presented as success.
    """
    if type(plan) is not ReviewedCompositionPlan:
        raise ValueError("reviewed composition plan required")
    if type(initial) is not WorldState:
        raise ValueError("authoritative composition state required")
    graph = plan.graph()
    composed = compose_states(graph, initial, plan.requests)
    return composed
