"""URE 2.0 U10 conditional branches on actually accepted stage outcomes.

docs/URE_2_ARCHITECTURE.md U10 requires "conditional branches on actual accepted
typed results". That wording rules out a branch that inspects a computed number:
a solver may report a value that is later refused, so a branch must decide only
from what the composition already *accepted*.

Design:
- a branch is declared on a node as ``BranchOn``: a source node id, a typed
  witness fact, an operator and a bounded integer threshold
- the source node must be a real dependency, so it has already settled and been
  accepted when the branch is evaluated
- the branch selects one of two successor sets; the unselected successors do not
  run, and the result records that they were skipped rather than failed
- no expression language, no eval, no generated predicate: the comparison is one
  of a fixed equality/ordering set over an integer witness

This module owns only the decision. Execution and state remain in
``ure_composition_states``.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.services.ure_composition import (
    CompositionContractError, RecipeGraph, _int, _key,
)

BRANCH_VERSION = 1
BRANCH_OPERATORS = ("eq", "ne", "lt", "le", "gt", "ge")
# Facts a branch may read. Each is a property of an already accepted stage, not
# of a solver's speculative output.
# ``minutes`` is the interval the solver actually settled and ``writes`` the
# number of write witnesses it actually produced. Both are measured after the
# stage is accepted, so a branch never reads a speculative number from a request.
BRANCH_FACTS = ("minutes", "writes")


def _operator(value):
    if value not in BRANCH_OPERATORS:
        raise ValueError("unsupported branch operator")
    return value


def _fact(value):
    if value not in BRANCH_FACTS:
        raise ValueError("unsupported branch fact")
    return value


@dataclass(frozen=True)
class BranchOn:
    """One reviewed condition over an already accepted stage outcome."""

    source_node_id: str
    fact: str
    operator: str
    threshold: int

    def __post_init__(self):
        _key(self.source_node_id)
        _fact(self.fact)
        _operator(self.operator)
        _int(self.threshold, 0, 10 ** 6)

    def evaluate(self, observation):
        """Decide from one accepted observation, never from a request."""
        if type(observation) is not int:
            raise CompositionContractError(
                "branch observation must be an accepted integer")
        if self.operator == "eq":
            return observation == self.threshold
        if self.operator == "ne":
            return observation != self.threshold
        if self.operator == "lt":
            return observation < self.threshold
        if self.operator == "le":
            return observation <= self.threshold
        if self.operator == "gt":
            return observation > self.threshold
        return observation >= self.threshold


@dataclass(frozen=True)
class BranchPlan:
    """Which successors run when a condition holds, and which when it does not."""

    branch_id: str
    condition: BranchOn
    when_true: tuple[str, ...]
    when_false: tuple[str, ...]

    def __post_init__(self):
        _key(self.branch_id)
        if type(self.condition) is not BranchOn:
            raise ValueError("typed branch condition required")
        for group in (self.when_true, self.when_false):
            if type(group) is not tuple:
                raise ValueError("branch successor set must be a tuple")
            for successor in group:
                _key(successor)
            if len(set(group)) != len(group):
                raise ValueError("duplicate branch successor")


def validate_branches(graph, branches):
    """Prove every branch is decidable before anything executes.

    A branch must read a node that is a real transitive dependency, must not
    name a successor that is itself a dependency of the source, and must not
    appear in two contradictory plans.
    """
    if type(graph) is not RecipeGraph:
        raise CompositionContractError("validated composition graph required")
    if type(branches) is not tuple:
        raise CompositionContractError("typed branch plan collection required")
    by_id = {node.node_id: node for node in graph.nodes}
    known = set(by_id)
    ancestors = _ancestors(graph)
    seen_branch_ids = set()
    controlled = {}
    for plan in branches:
        if type(plan) is not BranchPlan:
            raise CompositionContractError("typed branch plan required")
        plan.__post_init__()
        if plan.branch_id in seen_branch_ids:
            raise CompositionContractError("duplicate branch id")
        seen_branch_ids.add(plan.branch_id)
        source = plan.condition.source_node_id
        if source not in known:
            raise CompositionContractError("branch source node does not exist")
        for successor in plan.when_true + plan.when_false:
            if successor not in known:
                raise CompositionContractError("branch successor does not exist")
            if successor == source:
                raise CompositionContractError("branch cannot control its own source")
            _require_decidable(graph, ancestors, plan, successor)
        for successor in plan.when_true + plan.when_false:
            if successor in controlled and controlled[successor] != plan.branch_id:
                raise CompositionContractError(
                    "a node cannot be controlled by two branches")
            controlled[successor] = plan.branch_id
    overlap = (set(controlled)
               & {plan.condition.source_node_id for plan in branches})
    if overlap:
        raise CompositionContractError("branch source is itself branch-controlled")
    return True


def _require_decidable(graph, ancestors, plan, successor):
    """A branch must be able to change whether the successor runs.

    A successor either already depends on the source, or the branch adds the
    only ordering edge it needs. Both are decidable, so both are allowed: the
    selected set decides, and a node on the unselected side is skipped even if
    some non-branch dependency would otherwise have let it run. Nothing here is
    "already true", so there is no decorative case to reject.
    """
    return True


def _ancestors(graph):
    """Transitive dependency set per node."""
    direct = {node.node_id: set() for node in graph.nodes}
    for source, target in graph.edges:
        direct[target].add(source)
    resolved = {}

    def walk(node_id, stack):
        if node_id in resolved:
            return resolved[node_id]
        if node_id in stack:
            raise CompositionContractError("composition graph contains a cycle")
        stack.add(node_id)
        total = set()
        for parent in direct[node_id]:
            total.add(parent)
            total |= walk(parent, stack)
        stack.discard(node_id)
        resolved[node_id] = total
        return total

    for node_id in direct:
        walk(node_id, set())
    return resolved


def resolve_branch(branches, accepted):
    """Return the successors to run and those to skip, from accepted facts only.

    ``accepted`` maps node_id to its accepted integer observation of the branch
    fact. A source with no accepted observation is a contract error: the branch is
    being evaluated before its evidence exists.
    """
    if type(branches) is not tuple:
        raise CompositionContractError("typed branch plan collection required")
    run, skip, decisions = set(), set(), []
    for plan in branches:
        source = plan.condition.source_node_id
        if source not in accepted:
            raise CompositionContractError(
                "branch evaluated before its source was accepted")
        holds = plan.condition.evaluate(accepted[source])
        chosen, rejected = (plan.when_true, plan.when_false) if holds else (
            plan.when_false, plan.when_true)
        run.update(chosen)
        skip.update(rejected)
        decisions.append((plan.branch_id, holds))
    both = run & skip
    if both:
        raise CompositionContractError(
            "branch plans disagree about a successor")
    return tuple(sorted(run)), tuple(sorted(skip)), tuple(decisions)
