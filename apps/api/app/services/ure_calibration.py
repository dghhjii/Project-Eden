"""URE 2.0 U03: detached, bounded evidence calibration on a reviewed grid.

No schema, live attribute store, RNG, or permission. Callers MUST rebind
canonical identities, source revision, reviewed flags and approved templates
at the F5 review boundary. Results are proposals, never state writes.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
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
    reference_scale: str

    def __post_init__(self):
        if (type(self.world_id) is not str or not 1 <= len(self.world_id) <= 256
                or not self.world_id.strip() or not self.world_id.isprintable()):
            raise ValueError("invalid calibration world identity")
        for value in (self.channel, self.context, self.reference_scale):
            _identity(value)
        _integer(self.scale_version, 1, 2**31 - 1)
        if not isinstance(self.quantum, Quantity) or self.quantum.mantissa == 0:
            raise ValueError("positive U01 quantum required")

    def quantity(self, tick: int) -> Quantity:
        _integer(tick, 0, MAX_MANTISSA // self.quantum.mantissa)
        return Quantity(tick * self.quantum.mantissa, self.quantum.scale, self.quantum.unit)

    def ticks(self, quantity: Quantity) -> int:
        """Exact inverse quantization; never round or convert a foreign unit."""
        if not isinstance(quantity, Quantity) or quantity.unit != self.quantum.unit:
            raise ValueError("incompatible calibration unit")
        tick, remainder = divmod(quantity.mantissa * self.quantum.scale,
                                 quantity.scale * self.quantum.mantissa)
        if remainder:
            raise ValueError("quantity is off the approved tick grid")
        _integer(tick, 0, MAX_TICK)
        self.quantity(tick)
        return tick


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
    status: Literal["optimal", "review_required", "underdetermined", "infeasible", "budget_exhausted"]
    space: CalibrationSpace
    values: tuple[CalibratedValue, ...] = ()
    residuals: tuple[Residual, ...] = ()
    objective: int | None = None
    visited_nodes: int = 0
    affected_keys: tuple[str, ...] = ()
    version: int = CALIBRATION_VERSION
    underdetermined_keys: tuple[str, ...] = ()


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
    underdetermined = []
    for v in variables:
        relevant = component_evidence[v.key]
        # A grid boundary/tie-break is not evidence. Unsupported variables and
        # ambiguous values without a template require a revised constraint or
        # reviewed template, not an approval of an arbitrary chosen endpoint.
        if v.template is None and (not relevant or lower[v.key] != upper[v.key]):
            underdetermined.append(v.key)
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
        "underdetermined" if underdetermined else "review_required" if affected else "optimal",
        space, tuple(values), residuals, objective, visited, affected,
        underdetermined_keys=tuple(underdetermined),
    )


# U03 independent adapter, frozen against U02-A v1. This is a backend-only
# proposal/review interface, never a public request schema or persistence API.
INITIALIZATION_INTERFACE_VERSION = 1
MAX_COHORT_MEMBERS = 10_000
MAX_COHORT_BANDS = 64


def _revision(value: str) -> None:
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("expected backend-owned source revision SHA-256")


def _digest(material) -> str:
    def encode(value):
        if isinstance(value, SourceSpan):
            return value.model_dump(mode="json")
        raise TypeError("unsupported digest input")
    return sha256(json.dumps(material, sort_keys=True, ensure_ascii=True,
                             separators=(",", ":"), default=encode).encode("ascii")).hexdigest()


def _reviewed_spec(world, attribute_id: str):
    # Use the existing U01 RulePackage resolver, not a new shared U02 import.
    from app.schemas import WorldDefinition
    from app.services.world_profile import resolve_world_profile

    if not isinstance(world, WorldDefinition):
        raise ValueError("typed world required")
    if type(attribute_id) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", attribute_id):
        raise ValueError("invalid reviewed attribute id")
    package = resolve_world_profile(world.world_bible).rule_package
    spec = package.attributes.get(attribute_id) if package is not None else None
    if (spec is None or spec.kind != "integer" or spec.unit is None
            or spec.minimum is None or spec.maximum is None
            or not 0 <= spec.minimum <= spec.maximum <= MAX_TICK):
        raise ValueError("calibration needs a bounded compatible reviewed integer attribute")
    return spec


def _space_from_typed_spec(world_id: str, spec) -> CalibrationSpace:
    # U02-B additive TypedAttributeSpec.attribute_scale is obtained only
    # from the *real validated* RulePackage above. No child import of
    # NumericScale/NumericAttributeSpace or fallback to a model-supplied dict.
    definition = getattr(spec, "attribute_scale", None)
    if definition is None:
        raise ValueError("reviewed U02-B typed reference scale required")
    return CalibrationSpace(
        world_id, definition.channel, definition.context, definition.scale_version,
        definition.quantum(spec.unit),
        "u02-scale-v1:" + _digest(definition.model_dump(mode="json")),
    )


def space_from_reviewed_attribute(world, attribute_id: str) -> CalibrationSpace:
    """Build from U02-B's validated complete NumericScale, not merely its unit.

    This uses the controller's additive actual field at integration; the
    U01-only child has no typed attribute_scale and rejects this operation.
    Controller may cross-check the result against resolve_attribute_space.
    """
    spec = _reviewed_spec(world, attribute_id)
    return _space_from_typed_spec(world.id, spec)


def _bound_spec(world, space: CalibrationSpace, attribute_id: str):
    spec = _reviewed_spec(world, attribute_id)
    if not isinstance(space, CalibrationSpace) or world.id != space.world_id:
        raise ValueError("calibration world mismatch")
    if spec.unit != space.quantum.unit:
        raise ValueError("calibration unit mismatch")
    if getattr(spec, "attribute_scale", None) is not None:
        if _space_from_typed_spec(world.id, spec) != space:
            raise ValueError("calibration space does not match reviewed complete scale")
    return spec


def _canonical_entities(world) -> set[str]:
    from app.domain.entities import EntityRef

    keys = [
        EntityRef(kind=kind, id=item.id).storage_key
        for kind, records in (("character", world.world_bible.characters),
                              ("faction", world.world_bible.factions))
        for item in records
    ]
    if len(set(keys)) != len(keys):
        raise ValueError("ambiguous canonical entity identity")
    return set(keys)


@dataclass(frozen=True)
class InitializationCandidate:
    """Detached review record; result intervals are not a second live store."""
    attribute_id: str
    source_revision: str
    initialization_seed: str
    input_digest: str
    candidate_digest: str
    result: CalibrationResult
    version: int = INITIALIZATION_INTERFACE_VERSION


def prepare_initialization(
    world, space: CalibrationSpace, attribute_id: str,
    variables: tuple[Variable, ...], constraints: tuple[Constraint, ...],
    source: CompilationSourceInput, *,
    source_revision: str, initialization_seed: str,
    max_search_nodes: int = MAX_SEARCH_NODES,
) -> InitializationCandidate:
    """Bind real reviewed RulePackage keys and canonical WorldBible identities.

    Caller supplies *trusted* world, scale/context, source revision, reviewed
    evidence and approved templates. This cannot authenticate reviewer intent
    or unsupplied source text. The manifest and exact candidate are digested.
    Raw saved attributes are integer ticks, not Quantity.mantissa or floats.
    """
    _revision(source_revision)
    _identity(initialization_seed)
    spec = _bound_spec(world, space, attribute_id)
    entities = _canonical_entities(world)
    if (type(variables) is not tuple or not 1 <= len(variables) <= MAX_VARIABLES
            or any(not isinstance(v, Variable) or v.key not in entities
                   or v.space != space or v.lower < spec.minimum or v.upper > spec.maximum
                   for v in variables)):
        raise ValueError("calibration variable is not bound to reviewed entity/attribute bounds")
    result = calibrate(space, variables, constraints, source, max_search_nodes=max_search_nodes)
    # Bind all trusted inputs, even if a changed input yields the same optimum.
    inputs = _digest([
        "eden/ure2/u03/init", INITIALIZATION_INTERFACE_VERSION, attribute_id,
        spec.model_dump(mode="json"), asdict(space), source_revision, initialization_seed,
        source.model_dump(mode="json"), max_search_nodes,
        [asdict(v) for v in sorted(variables, key=lambda v: v.key)],
        [asdict(c) for c in sorted(constraints, key=lambda c: c.evidence.reference)],
    ])
    digest = _digest([inputs, asdict(result)])
    return InitializationCandidate(attribute_id, source_revision, initialization_seed,
                                   inputs, digest, result)


def approved_initial_values(
    candidate: InitializationCandidate, world, space: CalibrationSpace, attribute_id: str,
    variables: tuple[Variable, ...], constraints: tuple[Constraint, ...],
    source: CompilationSourceInput, *, source_revision: str, initialization_seed: str,
    reviewed_digest: str | None = None, max_search_nodes: int = MAX_SEARCH_NODES,
) -> dict[str, dict[str, int]]:
    """Recompute against trusted reviewed config; return only new-save raw ticks.

    An exact reviewed_digest must come from the trusted review transaction,
    not from the candidate/model or a public request. It is correlation,
    not a signature or permission. Ordinary optimal candidates require no
    individual review; underdetermined/conflicting/exhausted ones cannot be
    approved until their inputs are resolved. Never merges into live state.
    """
    actual = prepare_initialization(
        world, space, attribute_id, variables, constraints, source,
        source_revision=source_revision, initialization_seed=initialization_seed,
        max_search_nodes=max_search_nodes)
    if not isinstance(candidate, InitializationCandidate) or candidate != actual:
        raise ValueError("stale or altered initialization candidate")
    if actual.result.status not in ("optimal", "review_required"):
        raise ValueError("calibration cannot be materialized")
    if (actual.result.status == "review_required" and reviewed_digest != actual.candidate_digest
            or reviewed_digest is not None and reviewed_digest != actual.candidate_digest):
        raise ValueError("matching trusted review is required")
    spec = _bound_spec(world, space, attribute_id)
    output = {}
    for value in actual.result.values:
        tick = space.ticks(value.value)
        lo = space.ticks(value.optimal_lower)
        hi = space.ticks(value.optimal_upper)
        for amount in (lo, tick, hi):
            spec.check(amount)
        if not lo <= tick <= hi:
            raise ValueError("invalid optimal interval")
        output[value.key] = {attribute_id: tick}
    return output


@dataclass(frozen=True)
class CohortBand:
    tick: int
    count: int

    def __post_init__(self):
        _integer(self.tick, 0, MAX_TICK)
        _integer(self.count, 1, MAX_COHORT_MEMBERS)


@dataclass(frozen=True)
class CohortDistribution:
    """Approved immutable histogram, not a population simulator or saved ledger."""
    space: CalibrationSpace
    attribute_id: str
    cohort_id: str
    template_ref: str
    source_revision: str
    initialization_seed: str
    bands: tuple[CohortBand, ...]

    def __post_init__(self):
        if not isinstance(self.space, CalibrationSpace):
            raise ValueError("typed cohort space required")
        for item in (self.attribute_id, self.cohort_id, self.template_ref, self.initialization_seed):
            _identity(item)
        _revision(self.source_revision)
        if (type(self.bands) is not tuple or not 1 <= len(self.bands) <= MAX_COHORT_BANDS
                or any(not isinstance(b, CohortBand) for b in self.bands)
                or tuple(sorted({b.tick for b in self.bands})) != tuple(b.tick for b in self.bands)):
            raise ValueError("cohort bands must have unique ascending ticks")
        _integer(self.size, 1, MAX_COHORT_MEMBERS)
        for band in self.bands:
            self.space.quantity(band.tick)

    @property
    def size(self) -> int:
        return sum(b.count for b in self.bands)


@dataclass(frozen=True)
class CohortMemberCandidate:
    member_key: str
    ordinal: int
    attribute_id: str
    tick: int
    value: Quantity
    distribution_digest: str
    template_ref: str
    inferred: bool = True
    version: int = INITIALIZATION_INTERFACE_VERSION


def cohort_distribution_digest(world, space: CalibrationSpace, distribution: CohortDistribution) -> str:
    """Validate real attribute bounds and bind the entire approved histogram."""
    if not isinstance(distribution, CohortDistribution) or distribution.space != space:
        raise ValueError("cohort space mismatch")
    spec = _bound_spec(world, space, distribution.attribute_id)
    for band in distribution.bands:
        spec.check(band.tick)
    return _digest(["eden/ure2/u03/cohort", INITIALIZATION_INTERFACE_VERSION,
                    spec.model_dump(mode="json"), asdict(distribution)])


def cohort_member_candidate(
    world, space: CalibrationSpace, distribution: CohortDistribution, ordinal: int, *,
    approved_digest: str, prior_member: CohortMemberCandidate | None = None,
    prior_fact_tick: int | None = None,
) -> CohortMemberCandidate:
    """O(bands) lazy deterministic assignment with exact histogram quotas.

    World/cohort/ordinal identity is stable across attributes and revisions.
    A seeded rotation of the approved histogram is a permutation, not random
    resampling. Controller must persist the reviewed distribution, allocation
    ordinal and accepted prior facts; cannot reuse ordinals or promote twice.
    Prior conflicts fail closed rather than rewriting established facts.
    """
    digest = cohort_distribution_digest(world, space, distribution)
    if approved_digest != digest:
        raise ValueError("stale or unapproved cohort distribution")
    _integer(ordinal, 0, distribution.size - 1)
    identity = _digest(["eden/ure2/u03/member-v1", space.world_id, distribution.cohort_id, ordinal])
    offset = int(_digest(["eden/ure2/u03/cohort-offset-v1", digest]), 16) % distribution.size
    rank = (ordinal + offset) % distribution.size
    for band in distribution.bands:
        if rank < band.count:
            tick = band.tick
            break
        rank -= band.count
    else:
        raise ValueError("invalid cohort histogram")
    # F5 normalizes character IDs to at most 48 ASCII characters.
    # Keep a 144-bit digest prefix in a 47-character canonical ID; reject
    # any collision against existing identities without a matching binding.
    result = CohortMemberCandidate("character:ure-cohort-" + identity[:36], ordinal,
                                   distribution.attribute_id, tick, space.quantity(tick),
                                   digest, distribution.template_ref)
    if result.member_key in _canonical_entities(world) and prior_member is None:
        raise ValueError("cohort member identity already exists without prior binding")
    if prior_member is not None and (
        not isinstance(prior_member, CohortMemberCandidate) or prior_member != result
    ):
        raise ValueError("prior cohort member conflicts; retain authoritative prior facts")
    if prior_fact_tick is not None and (type(prior_fact_tick) is not int or prior_fact_tick != tick):
        raise ValueError("prior fact conflicts; reviewed allocation required")
    return result
