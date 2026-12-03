"""Independent U03 core tests: synthetic evidence, never real worlds or providers."""
from dataclasses import replace
from hashlib import sha256
from itertools import product
import random

import pytest

from app.domain.source_provenance import SourceSpan
from app.services.compilation_source import build_compilation_source_input
from app.services.ure_math import Quantity
from app.services.ure_calibration import (
    CalibrationSpace, Variable, Template, Evidence, Constraint, calibrate,
    bind_literal_evidence, MAX_SEARCH_NODES, MAX_GRID_WIDTH,
)


SPACE = CalibrationSpace("fixture", "skill", "ordinary", 1, Quantity(1, 1, "point"))
SOURCE = build_compilation_source_input("Alpha is stronger than Beta.\nBeta's claim is unverified.")


def curated(ref, weight=10000, space=SPACE):
    return Evidence(ref, space, "curated", weight, True)


def literal(ref="source-a", kind="fact", reviewed=True, weight=10000, space=SPACE):
    excerpt = "Alpha is stronger than Beta."
    return Evidence(ref, space, kind, weight, reviewed,
                    SourceSpan(char_start=0, char_end=len(excerpt)),
                    sha256(excerpt.encode()).hexdigest())


def var(key, lo=0, hi=8, template=None, critical=False, space=SPACE):
    return Variable(key, space, lo, hi, template, critical)


def solve(v, c=(), **kwargs):
    return calibrate(SPACE, tuple(v), tuple(c), SOURCE, **kwargs)


def ticks(result):
    return tuple(v.value.mantissa for v in result.values)


def test_reviewed_difference_and_absolute_bounds():
    variables = (var("beta"), var("alpha"))
    constraints = (
        Constraint(literal(), "alpha", "beta", 2, None, True),
        Constraint(curated("beta-exact"), "beta", None, 4, 4, True),
        Constraint(curated("alpha-exact"), "alpha", None, 6, 6, True),
    )
    result = solve(variables, constraints)
    assert result.status == "optimal"
    assert ticks(result) == (6, 4)
    assert result.objective == 0
    assert all(r.violation_ticks == 0 for r in result.residuals)
    assert result == solve(reversed(variables), reversed(constraints))


def test_infeasible_hard_constraints_publish_no_partial_values():
    result = solve(
        (var("a"), var("b"), var("independent", template=Template("prior", 3, 3))),
        (Constraint(curated("forward"), "a", "b", 1, None, True),
         Constraint(curated("backward"), "b", "a", 1, None, True)),
    )
    assert result.status == "infeasible"
    assert result.values == result.residuals == ()
    assert result.objective is None
    assert result.affected_keys == ("a", "b")


def test_weighted_conflicting_claims_and_review():
    result = solve((var("a", template=Template("prior", 4, 4)),), (
        Constraint(curated("strong", 9000), "a", None, 6, 6),
        Constraint(curated("weak", 2000), "a", None, 2, 2),
    ))
    assert ticks(result) == (6,)
    assert result.objective == 8002
    assert result.status == "review_required"
    assert result.values[0].inferred
    assert {r.evidence_ref: r.violation_ticks for r in result.residuals} == {"strong": 0, "weak": 4}


def test_exact_optimal_envelope_and_stable_tie_break():
    result = solve((var("b", 0, 3), var("a", 0, 3)), (
        Constraint(curated("equality"), "a", "b", 0, 0, True),
    ))
    assert ticks(result) == (0, 0)
    assert result.status == "review_required"
    assert [(v.optimal_lower.mantissa, v.optimal_upper.mantissa) for v in result.values] == [(0, 3), (0, 3)]


def test_independent_templates_are_not_exponential_and_are_inferred():
    variables = tuple(var(f"v{i:02}", 0, 20, Template("ordinary", 9, 11)) for i in range(64))
    result = solve(variables)
    assert result.status == "optimal"
    assert ticks(result) == (9,) * 64
    assert all(v.inferred and v.template_ref == "ordinary" and v.confidence_bp is None
               and v.optimal_upper.mantissa == 11 for v in result.values)
    assert result.visited_nodes < MAX_SEARCH_NODES


def test_missing_and_critical_attributes_require_review():
    result = solve((var("missing"), var("critical", template=Template("prior", 2, 2), critical=True)))
    assert result.status == "review_required"
    assert result.affected_keys == ("critical", "missing")


@pytest.mark.parametrize("kind,reviewed,confidence", [
    ("rumor", True, 10000), ("claim", True, 10000),
    ("fact", False, 10000), ("feat", True, 100),
])
def test_uncertain_source_requires_review(kind, reviewed, confidence):
    result = solve((var("a"),), (
        Constraint(literal(kind=kind, reviewed=reviewed, weight=confidence), "a", None, 2, 2),
    ))
    assert ticks(result) == (2,)
    assert result.status == "review_required"
    assert result.values[0].inferred


@pytest.mark.parametrize("kind,reviewed", [("claim", True), ("rumor", True), ("feat", True), ("fact", False)])
def test_uncertain_evidence_cannot_be_hard(kind, reviewed):
    with pytest.raises(ValueError):
        Constraint(literal(kind=kind, reviewed=reviewed), "a", None, 2, 2, True)


def test_literal_binding_and_mismatch():
    bind_literal_evidence(literal(), SOURCE)
    with pytest.raises(ValueError):
        bind_literal_evidence(replace(literal(), excerpt_sha256="0"*64), SOURCE)
    with pytest.raises(ValueError):
        bind_literal_evidence(literal(), build_compilation_source_input("Different source."))
    with pytest.raises(ValueError):
        bind_literal_evidence(replace(literal(), span=SourceSpan(char_start=1, char_end=4)), SOURCE)


def test_duplicate_or_reversed_duplicate_evidence_rejected():
    a = Constraint(literal(), "a", "b", 1, None)
    b = Constraint(replace(literal(), reference="duplicate"), "b", "a", None, -1)
    with pytest.raises(ValueError):
        solve((var("a"), var("b")), (a, b))
    with pytest.raises(ValueError):
        solve((var("a"), var("b")), (a, a))


def test_graph_rejects_cross_channel_context_world_scale_and_unknown_identity():
    for changes in ({"channel": "magic"}, {"context": "injured"}, {"world_id": "other"},
                    {"scale_version": 2}, {"quantum": Quantity(1, 1, "kg")}):
        foreign = replace(SPACE, **changes)
        with pytest.raises(ValueError):
            solve((var("a", space=foreign),))
        with pytest.raises(ValueError):
            solve((var("a"),), (Constraint(curated("cross", space=foreign), "a", None, 0, 0),))
    with pytest.raises(ValueError):
        solve((var("a"),), (Constraint(curated("unknown"), "b", None, 0, 0),))
    with pytest.raises(ValueError):
        solve((var("a"), var("a")))


def test_grid_and_quantity_bounds():
    with pytest.raises(ValueError):
        var("a", 0, MAX_GRID_WIDTH + 1)
    with pytest.raises(ValueError):
        var("a", True, 3)
    with pytest.raises(ValueError):
        var("a", template=Template("outside", 9, 9))
    with pytest.raises(ValueError):
        replace(SPACE, quantum=Quantity(0, 1, "point"))
    for budget in (0, MAX_SEARCH_NODES + 1, True):
        with pytest.raises(ValueError):
            solve((var("a"),), max_search_nodes=budget)


def test_budget_exhaustion_returns_no_incumbent():
    result = solve((var("a"), var("b")), (
        Constraint(curated("link"), "a", "b", 0, 0),
    ), max_search_nodes=1)
    assert result.status == "budget_exhausted"
    assert result.visited_nodes == 1
    assert result.objective is None and result.values == () and result.residuals == ()


def test_small_graphs_agree_with_exhaustive_reference():
    rng = random.Random(237)
    for _ in range(40):
        variables = tuple(var(k, 0, 4, Template("prior", 2, 2)) for k in ("a", "b", "c"))
        constraints = tuple(
            Constraint(curated(f"r{i}", rng.randint(1, 10000)), left, right,
                       rng.randint(-2, 2), None, rng.choice((False, True)))
            for i, (left, right) in enumerate((("a", "b"), ("b", "c"), ("c", "a")))
        )
        feasible = []
        for vector in product(range(5), repeat=3):
            values = dict(zip(("a", "b", "c"), vector))
            violations = [max(0, c.lower - (values[c.left]-values[c.right])) for c in constraints]
            if any(c.hard and v for c, v in zip(constraints, violations)):
                continue
            score = sum(abs(x-2) for x in vector) + sum(
                c.evidence.confidence_bp*v for c, v in zip(constraints, violations) if not c.hard
            )
            feasible.append((score, vector))
        actual = solve(variables, constraints)
        if not feasible:
            assert actual.status == "infeasible"
            assert actual.values == ()
            continue
        optimum = min(s for s, _ in feasible)
        best = [v for s, v in feasible if s == optimum]
        assert actual.objective == optimum
        assert ticks(actual) == min(best)
        assert tuple(v.optimal_lower.mantissa for v in actual.values) == tuple(map(min, zip(*best)))
        assert tuple(v.optimal_upper.mantissa for v in actual.values) == tuple(map(max, zip(*best)))
        assert actual == solve(reversed(variables), reversed(constraints))


def test_linked_uncertainty_is_not_hidden_by_a_reviewed_hard_relation():
    variables = (var("a", template=Template("prior-a", 2, 2)), var("b"))
    constraints = (
        Constraint(curated("hard-relation"), "a", "b", 0, 0, True),
        Constraint(literal(kind="claim", reviewed=False, weight=5000), "b", None, 4, 4),
    )
    result = solve(variables, constraints)
    assert ticks(result) == (4, 4)
    assert result.status == "review_required"
    assert result.affected_keys == ("a", "b")
    assert all(v.inferred and v.confidence_bp == 5000 for v in result.values)
    assert all(v.evidence_refs == ("hard-relation", "source-a") for v in result.values)


def test_hard_comparison_does_not_turn_template_value_into_canon():
    result = solve((var("a", template=Template("prior", 4, 4)), var("b")), (
        Constraint(curated("anchor"), "b", None, 2, 2, True),
        Constraint(curated("relation"), "a", "b", 2, None, True),
    ))
    assert ticks(result) == (4, 2)
    assert result.status == "optimal"
    assert result.values[0].inferred
    assert not result.values[1].inferred
