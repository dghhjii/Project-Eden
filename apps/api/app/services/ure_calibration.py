"""URE 2.0 U03: detached, bounded evidence calibration on a reviewed grid.

No schema, live attribute store, RNG, or permission. Callers MUST rebind
canonical identities, source revision, reviewed flags and approved templates
at the F5 review boundary. Results are proposals, never state writes.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Literal

from app.domain.source_provenance import SourceSpan
from app.services.compilation_source import CompilationSourceInput
from app.services.ure_math import Quantity, MAX_MANTISSA

CALIBRATION_VERSION = 1
MAX_VARIABLES = 64
MAX_CONSTRAINTS = 128
MAX_GRID_WIDTH = 128
MAX_SEARCH_NODES = 20_000
MAX_TICK = MAX_MANTISSA
LOW_CONFIDENCE = 7_000


def _integer(value: int, low: int, high: int) -> None:
    if type(value) is not int or not low <= value <= high:
        raise ValueError("invalid calibration integer")


def _identity(value: str) -> None:
    if type(value) is not str or not 1 <= len(value) <= 160 or not value.isprintable() or not value.strip():
        raise ValueError("invalid calibration identity")


def _interval(lo: int, hi: int, minimum: int, maximum: int) -> None:
    _integer(lo, minimum, maximum)
    _integer(hi, lo, maximum)


@dataclass(frozen=True)
class CalibrationSpace:
    """Exactly one world/channel/context/reference scale per graph."""
    world_id: str
    channel: str
    context: str
    scale_version: int
    quantum: Quantity

    def __post_init__(self):
        for value in (self.world_id, self.channel, self.context):
            _identity(value)
        _integer(self.scale_version, 1, 2**31 - 1)
        if not isinstance(self.quantum, Quantity) or self.quantum.mantissa == 0:
            raise ValueError("positive U01 quantum required")

    def quantity(self, tick: int) -> Quantity:
        _integer(tick, 0, MAX_MANTISSA // self.quantum.mantissa)
        return Quantity(tick * self.quantum.mantissa, self.quantum.scale, self.quantum.unit)


@dataclass(frozen=True)
class Template:
    """Approved archetype reference, not evidence of an individual fact."""
    reference: str
    lower: int
    upper: int

    def __post_init__(self):
        _identity(self.reference)
        _interval(self.lower, self.upper, 0, MAX_TICK)


@dataclass(frozen=True)
class Variable:
    key: str
    space: CalibrationSpace
    lower: int
    upper: int
    template: Template | None = None
    critical: bool = False

    def __post_init__(self):
        _identity(self.key)
        if not isinstance(self.space, CalibrationSpace):
            raise ValueError("typed calibration space required")
        _interval(self.lower, self.upper, 0, MAX_TICK)
        if self.upper - self.lower > MAX_GRID_WIDTH:
            raise ValueError("calibration grid too wide")
        self.space.quantity(self.upper)
        if self.template is not None and (
            not isinstance(self.template, Template)
            or not self.lower <= self.template.lower <= self.template.upper <= self.upper
        ):
            raise ValueError("template outside approved bounds")
        if type(self.critical) is not bool:
            raise ValueError("invalid critical flag")


@dataclass(frozen=True)
class Evidence:
    """F5 literal source reference, or an approved curated-rule reference.

    reviewed is supplied only by trusted review code, never copied from a
    model proposal. Literal binding does NOT establish semantic entailment.
    """
    reference: str
    space: CalibrationSpace
    kind: Literal["fact", "feat", "claim", "rumor", "curated"]
    confidence_bp: int
    reviewed: bool = False
    span: SourceSpan | None = None
    excerpt_sha256: str | None = None

    def __post_init__(self):
        _identity(self.reference)
        if not isinstance(self.space, CalibrationSpace):
            raise ValueError("typed evidence space required")
        if self.kind not in ("fact", "feat", "claim", "rumor", "curated"):
            raise ValueError("unsupported evidence kind")
        _integer(self.confidence_bp, 1, 10_000)
        if type(self.reviewed) is not bool:
            raise ValueError("invalid reviewed flag")
        if self.kind == "curated":
            if not self.reviewed or self.span is not None or self.excerpt_sha256 is not None:
                raise ValueError("curated evidence requires trusted review, not a source claim")
        elif (
            not isinstance(self.span, SourceSpan)
            or self.span.char_end - self.span.char_start > 360
            or type(self.excerpt_sha256) is not str
            or not re.fullmatch(r"[0-9a-f]{64}", self.excerpt_sha256)
        ):
            raise ValueError("bounded literal source span and digest required")


def bind_literal_evidence(evidence: Evidence, source: CompilationSourceInput) -> None:
    """Verify exact retained F5 coordinates/digest; never search unsupplied text."""
    if not isinstance(evidence, Evidence) or not isinstance(source, CompilationSourceInput):
        raise ValueError("typed F5 evidence and manifest required")
    if evidence.kind == "curated":
        return
    span = evidence.span
    if span is None:
        raise ValueError("missing source span")
    units = [u for u in source.units if u.char_start <= span.char_start < span.char_end <= u.char_end]
    if len(units) != 1:
        raise ValueError("evidence outside supplied F5 manifest")
    unit = units[0]
    excerpt = unit.content[span.char_start-unit.char_start:span.char_end-unit.char_start]
    if not excerpt.strip() or sha256(excerpt.encode("utf-8")).hexdigest() != evidence.excerpt_sha256:
        raise ValueError("calibration evidence digest mismatch")


@dataclass(frozen=True)
class Constraint:
    """lower <= left - right <= upper (right=None means absolute left)."""
    evidence: Evidence
    left: str
    right: str | None
    lower: int | None
    upper: int | None
    hard: bool = False

    def __post_init__(self):
        if not isinstance(self.evidence, Evidence):
            raise ValueError("typed evidence required")
        _identity(self.left)
        if self.right is not None:
            _identity(self.right)
            if self.left == self.right:
                raise ValueError("self comparison")
        if self.lower is None and self.upper is None:
            raise ValueError("empty constraint")
        for bound in (self.lower, self.upper):
            if bound is not None:
                _integer(bound, 0 if self.right is None else -MAX_TICK, MAX_TICK)
        if self.lower is not None and self.upper is not None and self.lower > self.upper:
            raise ValueError("reversed constraint interval")
        if type(self.hard) is not bool or self.hard and (
            not self.evidence.reviewed or self.evidence.kind not in ("fact", "curated")
        ):
            raise ValueError("only reviewed explicit facts or curated rules may be hard")


@dataclass(frozen=True)
class CalibratedValue:
    key: str
    value: Quantity
    optimal_lower: Quantity
    optimal_upper: Quantity
    evidence_refs: tuple[str, ...]
    template_ref: str | None
    confidence_bp: int | None
    inferred: bool
    review_required: bool


@dataclass(frozen=True)
class Residual:
    evidence_ref: str
    violation_ticks: int
    hard: bool


@dataclass(frozen=True)
class CalibrationResult:
    status: Literal["optimal", "review_required", "infeasible", "budget_exhausted"]
    space: CalibrationSpace
    values: tuple[CalibratedValue, ...] = ()
    residuals: tuple[Residual, ...] = ()
    objective: int | None = None
    visited_nodes: int = 0
    affected_keys: tuple[str, ...] = ()
    version: int = CALIBRATION_VERSION


def _violation(lo: int, hi: int, lower: int | None, upper: int | None) -> int:
    # Minimum hinge penalty over the possible difference interval [lo, hi].
    return max(0, 0 if lower is None else lower - hi, 0 if upper is None else lo - upper)


def _range(box: dict[str, tuple[int, int]], constraint: Constraint) -> tuple[int, int]:
    a, b = box[constraint.left]
    if constraint.right is None:
        return a, b
    c, d = box[constraint.right]
    return a-d, b-c


def _lower_bound(box, variables, constraints) -> int | None:
    total = 0
    for c in constraints:
        residual = _violation(*_range(box, c), c.lower, c.upper)
        if c.hard:
            if residual:
                return None
        else:
            total += c.evidence.confidence_bp * residual
    for v in variables:
        if v.template:
            total += _violation(*box[v.key], v.template.lower, v.template.upper)
    return total


def _components(variables, constraints):
    neighbors = {v.key: set() for v in variables}
    for c in constraints:
        if c.right is not None:
            neighbors[c.left].add(c.right)
            neighbors[c.right].add(c.left)
    pending = set(neighbors)
    while pending:
        frontier = [min(pending)]
        keys = set()
        while frontier:
            key = frontier.pop()
            if key not in keys:
                keys.add(key)
                frontier.extend(sorted(neighbors[key] - keys))
        pending.difference_update(keys)
        yield (
            tuple(v for v in variables if v.key in keys),
            tuple(c for c in constraints if c.left in keys),
        )


def _solve_component(variables, constraints, budget):
    # Branch-and-bound over finite integer boxes. A lower bound ignores
    # correlations, so it is admissible. Equal optima remain searchable
    # to compute the actual coordinate-wise range of optimal solutions.
    stack = [{v.key: (v.lower, v.upper) for v in variables}]
    keys = tuple(v.key for v in variables)
    best = None
    choice = None
    mins = maxs = None
    visited = 0
    while stack:
        if visited >= budget:
            return "budget_exhausted", None, None, None, None, visited
        box = stack.pop()
        visited += 1
        bound = _lower_bound(box, variables, constraints)
        if bound is None or best is not None and bound > best:
            continue
        split = max(keys, key=lambda k: box[k][1] - box[k][0])
        lo, hi = box[split]
        if lo != hi:
            middle = (lo + hi) // 2
            stack.append({**box, split: (middle+1, hi)})
            stack.append({**box, split: (lo, middle)})
            continue
        candidate = tuple(box[k][0] for k in keys)
        if best is None or bound < best:
            best, choice, mins, maxs = bound, candidate, candidate, candidate
        elif bound == best:
            choice = min(choice, candidate)
            mins = tuple(min(a,b) for a,b in zip(mins, candidate))
            maxs = tuple(max(a,b) for a,b in zip(maxs, candidate))
    if best is None:
        return "infeasible", None, None, None, None, visited
    return "optimal", best, choice, mins, maxs, visited


def calibrate(
    space: CalibrationSpace,
    variables: tuple[Variable, ...],
    constraints: tuple[Constraint, ...],
    source: CompilationSourceInput,
    *,
    max_search_nodes: int = MAX_SEARCH_NODES,
) -> CalibrationResult:
    """Exact, deterministic weighted hinge minimization on a bounded grid.

    Hard constraints are mandatory; template interval penalty is 1 per
    tick, soft violation weight is confidence_bp. Tie-break is lexicographic
    by stable key. No incumbent is returned on exhaustion; no numeric result
    on infeasibility. Independent components avoid combinatorial products.
    """
    _integer(max_search_nodes, 1, MAX_SEARCH_NODES)
    if not isinstance(space, CalibrationSpace) or not isinstance(source, CompilationSourceInput):
        raise ValueError("typed space and source required")
    if (
        type(variables) is not tuple or not 1 <= len(variables) <= MAX_VARIABLES
        or type(constraints) is not tuple or len(constraints) > MAX_CONSTRAINTS
        or any(not isinstance(v, Variable) or v.space != space for v in variables)
        or any(not isinstance(c, Constraint) or c.evidence.space != space for c in constraints)
    ):
        raise ValueError("invalid or incompatible calibration graph")
    variables = tuple(sorted(variables, key=lambda v: v.key))
    constraints = tuple(sorted(constraints, key=lambda c: c.evidence.reference))
    keys = {v.key for v in variables}
    if len(keys) != len(variables):
        raise ValueError("duplicate entity attribute identity")
    references = set()
    signatures = set()
    for c in constraints:
        e = c.evidence
        if c.left not in keys or c.right is not None and c.right not in keys:
            raise ValueError("unknown calibration variable")
        # Prevent repeating the same literal constraint under multiple IDs.
        # One literal may legitimately support different constraints.
        locator = (e.span.char_start, e.span.char_end, e.excerpt_sha256) if e.span else ("curated", e.reference)
        left, right, lower, upper = c.left, c.right, c.lower, c.upper
        if right is not None and right < left:
            left, right = right, left
            lower, upper = (-upper if upper is not None else None), (-lower if lower is not None else None)
        signature = (locator, left, right, lower, upper)
        if e.reference in references or signature in signatures:
            raise ValueError("duplicate calibration evidence")
        references.add(e.reference)
        signatures.add(signature)
        bind_literal_evidence(e, source)

    chosen, lower, upper = {}, {}, {}
    objective, visited = 0, 0
    for vv, cc in _components(variables, constraints):
        status, score, choice, mins, maxs, count = _solve_component(vv, cc, max_search_nodes-visited)
        visited += count
        if status != "optimal":
            return CalibrationResult(status, space, visited_nodes=visited, affected_keys=tuple(v.key for v in vv))
        objective += score
        for v, x, lo, hi in zip(vv, choice, mins, maxs):
            chosen[v.key], lower[v.key], upper[v.key] = x, lo, hi

    points = {k: (x, x) for k, x in chosen.items()}
    residuals = tuple(
        Residual(c.evidence.reference, _violation(*_range(points, c), c.lower, c.upper), c.hard)
        for c in constraints
    )
    by_reference = {r.evidence_ref: r for r in residuals}
    # A comparison links the uncertainty and evidence of its entire component.
    # An exact optimum selected by a prior is still inferred, not an explicit
    # source fact. Only direct reviewed absolute equality removes this flag.
    component_evidence = {
        v.key: cc
        for vv, cc in _components(variables, constraints)
        for v in vv
    }
    values = []
    for v in variables:
        relevant = component_evidence[v.key]
        confidence = min((c.evidence.confidence_bp for c in relevant), default=None)
        inferred = not any(
            c.hard and c.left == v.key and c.right is None
            and c.lower is not None and c.lower == c.upper
            for c in relevant
        )
        review = (
            v.critical
            or (not relevant and v.template is None)
            or bool(relevant) and (
                lower[v.key] != upper[v.key]
                or any(not c.evidence.reviewed or c.evidence.confidence_bp < LOW_CONFIDENCE
                       or c.evidence.kind in ("claim", "rumor")
                       or by_reference[c.evidence.reference].violation_ticks
                       for c in relevant)
            )
        )
        values.append(CalibratedValue(
            v.key, space.quantity(chosen[v.key]), space.quantity(lower[v.key]), space.quantity(upper[v.key]),
            tuple(c.evidence.reference for c in relevant),
            v.template.reference if v.template else None, confidence, inferred, review,
        ))
    affected = tuple(v.key for v in values if v.review_required)
    return CalibrationResult(
        "review_required" if affected else "optimal", space, tuple(values), residuals,
        objective, visited, affected,
    )
