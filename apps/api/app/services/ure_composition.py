"""URE 2.0 U10 bounded composition: validated recipe graph over U07/U08/U09.

Contract (docs/URE_2_ARCHITECTURE.md U10): a typed acyclic graph supporting
sequence, parallel stages over one original snapshot, conditional branches on
actual accepted typed results, and bounded repeats over game time. Explicit DAG
dependencies inside a stage, no arbitrary recursion, no eval, no generated code
or formulas, no dynamic authority.

This module is the detached solver core only. It validates a recipe, orders its
stages, and executes each stage through the real U07/U08/U09 entry points. It
does not write WorldState, advance the clock, grant authority or persist
anything; F3 remains the only writer.

Design notes:
- A recipe is an explicit node list plus dependency edges, so ordering is
  derived rather than declared, and a cycle is rejected instead of silently
  reordered.
- Each stage carries a bounded write set. Two stages that run in parallel must
  not write the same key, otherwise the conflict is rejected rather than
  resolved by arbitrary order.
- Cost and elapsed time are summed once per stage instance; a stage repeated by
  a bounded repeat is charged every iteration, and the iteration count is
  capped by both the recipe and an absolute ceiling.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

COMPOSITION_VERSION = 1
MAX_NODES = 32
# Up to 64 authored edges plus at most one branch and one interval edge per node.
MAX_EDGES = 128
MAX_REPEAT = 16
MAX_TOTAL_MINUTES = 10 ** 6
MAX_WRITES_PER_NODE = 32
# U05 contest and U06 progress join production/allocation/evolution as reviewed
# operations once ADR-URE2-015 requires them to participate in one recipe.
COMPOSITION_OPERATIONS = (
    "production", "allocation", "evolution", "contest", "progress", "check",
)
# Instance operations whose accepted settlement owns one trusted child event.
COMPOSITION_AUDITED_OPERATIONS = ("check", "contest")


class CompositionContractError(ValueError):
    """A malformed composition input, never a lawful business refusal.

    ``compose_states`` keeps a lawful refusal as a possible partial result, but a
    violated contract means the caller built the recipe wrongly. That must abort
    the whole composition instead of being reported as a clean stop.
    """


def _key(value, limit=96):
    if (type(value) is not str or not 1 <= len(value) <= limit
            or not value.isascii()
            or not all(c.isalnum() or c in "_-:." for c in value)):
        raise ValueError("invalid composition key")


def _int(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("invalid bounded composition integer")


StageKind = Literal["sequence", "parallel", "branch", "repeat"]


@dataclass(frozen=True)
class StageWrites:
    """Declared effect keys a stage may change, used for conflict detection."""

    keys: tuple[str, ...]

    def __post_init__(self):
        if type(self.keys) is not tuple or len(self.keys) > MAX_WRITES_PER_NODE:
            raise ValueError("invalid composition write set")
        for key in self.keys:
            _key(key)
        if len(set(self.keys)) != len(self.keys):
            raise ValueError("duplicate composition write key")


TimeMode = Literal["elapsed", "instant", "shared_interval"]


@dataclass(frozen=True)
class RecipeNode:
    """One typed stage. ``operation`` selects a registered reviewed solver.

    ADR-URE2-015 adds an explicit time mode:
      - ``elapsed``         an independent action that advances the world clock
      - ``instant``         a settlement that costs no time (resource transfer)
      - ``shared_interval`` a stage that happens *inside* an already-running
                            parent interval, so it must not advance the clock
                            again and must not outlive its parent.
    """

    node_id: str
    operation: Literal["production", "allocation", "evolution", "contest", "progress", "check"]
    minutes: int
    writes: StageWrites
    repeat: int = 1
    time_mode: TimeMode | None = None
    interval_source_node_id: str | None = None

    def __post_init__(self):
        _key(self.node_id)
        if self.operation not in COMPOSITION_OPERATIONS:
            raise ValueError("unsupported composition operation")
        _int(self.minutes, 1, 720)
        if type(self.writes) is not StageWrites:
            raise ValueError("typed composition write set required")
        _int(self.repeat, 1, MAX_REPEAT)
        # Allocation settles existing stock, so it defaults to instant; every
        # other operation defaults to an elapsed interval that advances the clock.
        if self.time_mode is None:
            object.__setattr__(
                self, "time_mode",
                "instant" if self.operation == "allocation" else "elapsed")
        if self.time_mode not in ("elapsed", "instant", "shared_interval"):
            raise ValueError("unsupported composition time mode")
        if self.time_mode == "shared_interval":
            # A sub-interval must name its parent, and cannot be its own parent.
            if type(self.interval_source_node_id) is not str:
                raise ValueError("shared interval requires a parent node id")
            _key(self.interval_source_node_id)
            if self.interval_source_node_id == self.node_id:
                raise ValueError("shared interval cannot source itself")
        elif self.interval_source_node_id is not None:
            raise ValueError("only shared intervals may name a parent node")
        # Allocation transfers existing stock, so it is instant by default; the
        # default time_mode already reflects that and no hard rejection is added
        # here, because a reviewed recipe may still declare an explicit interval.

    @property
    def total_minutes(self):
        """Time this stage adds to the world clock, not its own duration."""
        if self.time_mode == "instant":
            return 0
        if self.time_mode == "shared_interval":
            return 0
        return self.minutes * self.repeat


@dataclass(frozen=True)
class RecipeGraph:
    """Explicit DAG: nodes plus directed dependency edges."""

    version: int
    recipe_id: str
    nodes: tuple[RecipeNode, ...]
    edges: tuple[tuple[str, str], ...] = ()
    max_total_minutes: int = 720

    def __post_init__(self):
        if type(self.version) is not int or self.version != COMPOSITION_VERSION:
            raise ValueError("unsupported composition version")
        _key(self.recipe_id)
        if type(self.nodes) is not tuple or not 1 <= len(self.nodes) <= MAX_NODES:
            raise ValueError("invalid composition node list")
        if any(type(n) is not RecipeNode for n in self.nodes):
            raise ValueError("typed composition nodes required")
        ids = [n.node_id for n in self.nodes]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate composition node id")
        if type(self.edges) is not tuple or len(self.edges) > MAX_EDGES:
            raise ValueError("invalid composition edge list")
        known = set(ids)
        for edge in self.edges:
            if type(edge) is not tuple or len(edge) != 2:
                raise ValueError("invalid composition edge")
            source, target = edge
            _key(source)
            _key(target)
            if source not in known or target not in known:
                raise ValueError("composition edge references unknown node")
            if source == target:
                raise ValueError("composition self dependency rejected")
        if len(set(self.edges)) != len(self.edges):
            raise ValueError("duplicate composition edge")
        _int(self.max_total_minutes, 1, MAX_TOTAL_MINUTES)

    def order(self):
        """Topological order, deterministic, rejecting cycles and ambiguity.

        Nodes with no remaining dependencies are emitted in node-id order so the
        same graph always yields the same sequence.
        """
        deps = {n.node_id: set() for n in self.nodes}
        for source, target in self.edges:
            deps[target].add(source)
        remaining = set(deps)
        ordered = []
        while remaining:
            ready = sorted(nid for nid in remaining if not (deps[nid] & remaining))
            if not ready:
                raise ValueError("composition graph contains a cycle")
            for nid in ready:
                ordered.append(nid)
                remaining.discard(nid)
        return tuple(ordered)

    def validate_time_model(self):
        """Shared intervals must reference a real, longer parent interval."""
        by_id = {n.node_id: n for n in self.nodes}
        for node in self.nodes:
            if node.time_mode != "shared_interval":
                continue
            parent = by_id.get(node.interval_source_node_id)
            if parent is None:
                raise ValueError("shared interval parent does not exist")
            if parent.time_mode != "elapsed":
                raise ValueError("shared interval parent must be an elapsed stage")
            span = parent.minutes * parent.repeat
            if node.minutes * node.repeat > span:
                raise ValueError("sub-interval cannot exceed its parent interval")
        # Shared-interval children are causally downstream of their parent
        # even when the author omitted a redundant explicit edge.
        self.with_implicit_edges().order()
        return True

    def with_implicit_edges(self, branches=()):
        """Return the same DAG with interval and accepted-result dependencies.

        Branches and shared-interval sources are semantic dependencies, not
        optional scheduling hints. Keeping them in one helper ensures F5, F2 and
        F3 validate and execute the identical effective graph.
        """
        extra = [
            (node.interval_source_node_id, node.node_id)
            for node in self.nodes if node.time_mode == "shared_interval"
        ]
        for plan in branches:
            extra.extend(
                (plan.condition.source_node_id, target)
                for target in (*plan.when_true, *plan.when_false))
        edges = tuple(dict.fromkeys((*self.edges, *extra)))
        if edges == self.edges:
            return self
        return RecipeGraph(self.version, self.recipe_id, self.nodes, edges,
                           self.max_total_minutes)

    def declared_elapsed_minutes(self, branches=()):
        """World-clock advance for one run, optionally aware of branch alternatives.

        Parallel peers share one wall-clock window and cost their longest member.
        Nodes on opposite sides of the same validated branch are mutually
        exclusive, so they may share a write key without becoming concurrent.
        """
        by_id = {node.node_id: node for node in self.nodes}
        total = 0
        for group in self.parallel_groups(branches):
            group_minutes = 0
            for node_id in group:
                node = by_id[node_id]
                group_minutes = max(group_minutes, node.total_minutes)
            total += group_minutes
        return total

    def total_elapsed_minutes(self, branches=()):
        """Deprecated alias; delegates to the branch-aware declaration."""
        return self.declared_elapsed_minutes(branches)

    def parallel_groups(self, branches=()):
        """Group effective dependency peers, respecting exclusive branch paths.

        Two nodes are parallel when neither is reachable from the other. Within
        one group declared write sets must be disjoint, except when the nodes are
        on opposite sides of the same validated branch: only one side can run.
        """
        graph = self.with_implicit_edges(branches)
        exclusive = set()
        for plan in branches:
            true_nodes = set(plan.when_true)
            false_nodes = set(plan.when_false)
            for left in true_nodes:
                for right in false_nodes:
                    exclusive.add(frozenset((left, right)))
        deps = {n.node_id: set() for n in graph.nodes}
        for source, target in graph.edges:
            deps[target].add(source)
        levels = {}
        for nid in graph.order():
            levels[nid] = 0 if not deps[nid] else 1 + max(levels[d] for d in deps[nid])
        groups = {}
        for nid, level in levels.items():
            groups.setdefault(level, []).append(nid)
        by_id = {n.node_id: n for n in graph.nodes}
        result = []
        for level in sorted(groups):
            members = tuple(sorted(groups[level]))
            seen = {}
            for nid in members:
                for key in by_id[nid].writes.keys:
                    previous_nodes = seen.setdefault(key, [])
                    if any(frozenset((previous, nid)) not in exclusive
                           for previous in previous_nodes):
                        raise ValueError(
                            f"parallel composition write conflict on {key}")
                    previous_nodes.append(nid)
            result.append(members)
        return tuple(result)
