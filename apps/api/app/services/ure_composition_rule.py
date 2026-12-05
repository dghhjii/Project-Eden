"""URE 2.0 U10 composition rule: one reviewed action drives a whole recipe.

ADR-URE2-012 U10-R01: a Recipe must enter the runtime through a reviewed
configuration, not by a test constructing a graph directly. This module binds a
reviewed composition plan to the existing executor so a single player action can
settle a multi-stage recipe.

The plan is declarative and bounded. It reuses the reviewed sub-plans already
validated by U04/U05/U06/U07/U08/U09 rather than restating their arithmetic, so
there is one authority per solver.

A v2 recipe names an explicit ``rule_id`` per node (distinct from the stage
``node_id``), may carry branch plans, and may resume from a cursor. v1 recipes keep
their frozen legacy shape, where ``node_id`` doubles as the rule id.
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
    """One reviewed stage: which solver, which rule, how long, what it may write."""

    node_id: str
    operation: str
    minutes: int
    writes: tuple[str, ...]
    repeat: int = 1
    time_mode: str | None = None
    interval_source_node_id: str | None = None
    rule_id: str | None = None


@dataclass(frozen=True)
class ReviewedCompositionPlan:
    """A reviewed recipe plus the prepared typed request per stage."""

    recipe_id: str
    stages: tuple[CompositionStage, ...]
    edges: tuple[tuple[str, str], ...]
    requests: dict
    max_total_minutes: int = 720
    branches: tuple = ()
    spec_version: int = 1

    def graph(self):
        nodes = []
        for stage in self.stages:
            kwargs = {}
            if stage.time_mode is not None:
                kwargs["time_mode"] = stage.time_mode
            if stage.interval_source_node_id is not None:
                kwargs["interval_source_node_id"] = stage.interval_source_node_id
            nodes.append(
                RecipeNode(stage.node_id, stage.operation, stage.minutes,
                           StageWrites(stage.writes), stage.repeat, **kwargs))
        return RecipeGraph(COMPOSITION_VERSION, self.recipe_id, tuple(nodes),
                           tuple(self.edges), self.max_total_minutes)

    def rule_id_of(self, node_id):
        """The reviewed rule a stage binds, defaulting to the stage id (v1)."""
        for stage in self.stages:
            if stage.node_id == node_id:
                return stage.rule_id or stage.node_id
        raise ValueError("unknown composition stage")


def prepare_plan(*, recipe_id, stages, edges, requests, max_total_minutes=720,
                 branches=(), spec_version=1):
    """Validate a reviewed plan and its request map before execution."""
    if type(recipe_id) is not str or not recipe_id.strip():
        raise ValueError("composition recipe id required")
    if type(stages) is not tuple or not 1 <= len(stages) <= MAX_NODES:
        raise ValueError("composition stages out of bounds")
    if any(type(item) is not CompositionStage for item in stages):
        raise ValueError("typed composition stages required")
    if spec_version not in (1, 2):
        raise ValueError("unsupported composition spec version")
    ids = [item.node_id for item in stages]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate composition stage id")
    if set(requests) != set(ids):
        raise ValueError("composition request mismatch")
    plan = ReviewedCompositionPlan(recipe_id, stages, tuple(edges), requests,
                                   max_total_minutes, tuple(branches), spec_version)
    # Constructing the graph validates cycles, edges, the time model and
    # parallel write conflicts; branch decidability is proven before anything
    # executes rather than after the first stage refuses.
    graph = plan.graph()
    if plan.branches:
        from app.services.ure_composition_branch import validate_branches
        validate_branches(graph, plan.branches)
    branch_edges = tuple(
        (branch.condition.source_node_id, target)
        for branch in plan.branches
        for target in (*branch.when_true, *branch.when_false))
    edges = tuple(dict.fromkeys((*graph.edges, *branch_edges)))
    if edges != graph.edges:
        graph = RecipeGraph(graph.version, graph.recipe_id, graph.nodes,
                            edges, graph.max_total_minutes)
    graph.order()
    graph.validate_time_model()
    graph.parallel_groups(plan.branches)
    return plan


def settle_composition(plan, initial, *, world=None, failure_policy="atomic",
                       checkpoint_scope=None, interval_start_minute=None,
                       resume=None, budget_minutes=None, allow_chunking=None,
                       review_receipt=None, composition_event_id=None,
                       activity_id=None):
    """Execute a reviewed composition against the authoritative state.

    Returns the detached candidate; F3 remains the only writer. ``world`` is
    required as soon as the recipe names a U04/U05/U06 stage, because those
    solvers bind to the reviewed definition. A stage that refuses stops the
    composition, so no partial write is presented as success.

    ``interval_start_minute`` is the authoritative absolute game minute the
    recipe begins at. F3 supplies it so evolution stages continue the persisted
    U09 carry; a detached solver test omits it and keeps stateless integration.

    ``resume``/``budget_minutes`` add lawful multi-turn chunking: a paused chunk
    reports its exact cursor so the next explicit resume continues rather than
    re-running settled nodes.
    """
    if type(plan) is not ReviewedCompositionPlan:
        raise ValueError("reviewed composition plan required")
    if type(initial) is not WorldState:
        raise ValueError("authoritative composition state required")
    graph = plan.graph()
    graph.validate_time_model()
    rule_ids = {stage.node_id: (stage.rule_id or stage.node_id)
                for stage in plan.stages}
    composed = compose_states(graph, initial, plan.requests,
                              failure_policy=failure_policy, world=world,
                              branches=plan.branches,
                              checkpoint_scope=checkpoint_scope,
                              interval_start_minute=interval_start_minute,
                              resume=resume, budget_minutes=budget_minutes,
                              allow_chunking=allow_chunking,
                              rule_ids=rule_ids, review_receipt=review_receipt,
                              composition_event_id=composition_event_id,
                              activity_id=activity_id)
    return composed
