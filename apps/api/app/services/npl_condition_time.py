"""NPL2 N07-A: bounded private clock predicates on the existing game clock.

This is a read-only local evaluator, not the public N06 AST, a scheduler,
an authorization receipt, or an alternate clock. Only TRUE can satisfy a
future guard; the owning consumer still validates snapshot and authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from operator import eq, ne, lt, le, gt, ge
from typing import Literal

from pydantic import ConfigDict, Field, StrictInt
from app.domain.entities import DomainModel
from app.schemas import WorldState
from app.services.opportunity_rules import clock

MAX_DEPTH = 6
MAX_WIDTH = 8
MAX_NODES = 64
MAX_DAY = 1_000_000_000


class Truth(Enum):
    TRUE = "true"
    FALSE = "false"
    UNKNOWN = "unknown"


class ClockComparison(DomainModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    kind: Literal["game_time"]
    op: Literal["eq", "ne", "lt", "lte", "gt", "gte"]
    day_index: StrictInt = Field(ge=1, le=MAX_DAY)
    minute_of_day: StrictInt = Field(ge=0, le=1439)


@dataclass(frozen=True)
class ClockGroup:
    kind: Literal["and", "or"]
    children: tuple[ClockNode, ...]


@dataclass(frozen=True)
class ClockNot:
    child: ClockNode


ClockNode = ClockComparison | ClockGroup | ClockNot


@dataclass(frozen=True)
class ClockCondition:
    version: int
    root: ClockNode


def _visit(depth, budget):
    budget[0] += 1
    if depth > MAX_DEPTH or budget[0] > MAX_NODES:
        raise ValueError("clock condition complexity exceeds bound")


def _parse(raw, depth, budget):
    _visit(depth, budget)
    if type(raw) is not dict:
        raise ValueError("typed clock node required")
    kind = raw.get("kind")
    if kind == "game_time":
        return ClockComparison.model_validate(raw)
    if kind in ("and", "or"):
        if (set(raw) != {"kind", "children"} or type(raw["children"]) is not list
                or not 1 <= len(raw["children"]) <= MAX_WIDTH):
            raise ValueError("invalid clock group")
        return ClockGroup(kind, tuple(_parse(child, depth + 1, budget)
                                     for child in raw["children"]))
    if kind == "not" and set(raw) == {"kind", "child"}:
        return ClockNot(_parse(raw["child"], depth + 1, budget))
    raise ValueError("unsupported clock condition")


def parse_clock_condition(raw: dict) -> ClockCondition:
    """Validate every branch before returning a bounded immutable local predicate."""
    if (type(raw) is not dict or set(raw) != {"version", "root"}
            or type(raw["version"]) is not int or raw["version"] != 1):
        raise ValueError("explicit clock condition v1 required")
    return ClockCondition(1, _parse(raw["root"], 1, [0]))


_COMPARE = {"eq": eq, "ne": ne, "lt": lt, "lte": le, "gt": gt, "gte": ge}


def _evaluate(node, minute, depth, budget):
    _visit(depth, budget)
    if type(node) is ClockComparison:
        # Validate even internally constructed or copied typed objects.
        leaf = ClockComparison.model_validate(node.model_dump(mode="python"))
        if minute is None:
            return Truth.UNKNOWN
        target = (leaf.day_index - 1) * 1440 + leaf.minute_of_day
        return Truth.TRUE if _COMPARE[leaf.op](minute, target) else Truth.FALSE
    if type(node) is ClockNot:
        value = _evaluate(node.child, minute, depth + 1, budget)
        return {Truth.TRUE: Truth.FALSE, Truth.FALSE: Truth.TRUE,
                Truth.UNKNOWN: Truth.UNKNOWN}[value]
    if (type(node) is not ClockGroup or node.kind not in ("and", "or")
            or type(node.children) is not tuple or not 1 <= len(node.children) <= MAX_WIDTH):
        raise ValueError("invalid typed clock condition")
    # No short-circuit around validation of another branch.
    values = tuple(_evaluate(child, minute, depth + 1, budget) for child in node.children)
    if node.kind == "and":
        if Truth.FALSE in values:
            return Truth.FALSE
        return Truth.UNKNOWN if Truth.UNKNOWN in values else Truth.TRUE
    if Truth.TRUE in values:
        return Truth.TRUE
    return Truth.UNKNOWN if Truth.UNKNOWN in values else Truth.FALSE


def evaluate_clock_condition(condition: ClockCondition, state: WorldState | None) -> Truth:
    """Read authoritative numeric game time; missing context is never permission."""
    if (type(condition) is not ClockCondition or type(condition.version) is not int
            or condition.version != 1):
        raise ValueError("validated clock condition v1 required")
    if state is None:
        minute = None
    else:
        if (type(state) is not WorldState or type(state.day_index) is not int
                or state.day_index < 1 or type(state.minute_of_day) is not int
                or not 0 <= state.minute_of_day <= 1439):
            raise ValueError("invalid game clock snapshot")
        minute = clock(state)
    return _evaluate(condition.root, minute, 1, [0])
