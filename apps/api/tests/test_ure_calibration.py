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


SPACE = CalibrationSpace("fixture", "skill", "ordinary", 1, Quantity(1, 1, "point"), "fixture-scale")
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
    assert result.status == "underdetermined"
    assert result.underdetermined_keys == ("a", "b")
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
    assert result.status == "underdetermined"
    assert result.underdetermined_keys == ("missing",)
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
                    {"scale_version": 2}, {"reference_scale": "different"}, {"quantum": Quantity(1, 1, "kg")}):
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


# These use the real existing WorldDefinition / WorldProfile / RulePackage
# and EntityRef implementations from the accepted U01 anchor, not stubs.
from collections import Counter
from app.schemas import WorldDefinition
from app.services.ure_calibration import (
    prepare_initialization, approved_initial_values, CohortBand,
    CohortDistribution, cohort_distribution_digest, cohort_member_candidate,
)
from test_world_bible import make_legacy_world


REVISION = sha256(b"synthetic review revision").hexdigest()
SEED = "reviewed-initialization-seed"
FRACTIONAL = replace(SPACE, quantum=Quantity(25, 100, "point"))
CHAR = "character:alpha"
FACTION = "faction:alpha"


def calibration_world():
    payload = make_legacy_world()
    payload["id"] = SPACE.world_id
    payload["world_bible"] = {
        "characters": [{"id": "alpha", "name": "Alpha"}],
        "factions": [{"id": "alpha", "name": "Guild", "goal": "fictional"}],
        "mechanics": {
            "version": 1,
            "attributes": {
                "aptitude": {"label": "Ability", "kind": "integer", "default": 4,
                             "minimum": 0, "maximum": 100, "unit": "point"},
                "other": {"label": "Other", "kind": "integer", "default": 4,
                          "minimum": 0, "maximum": 100, "unit": "point"},
                "gear": {"label": "Gear", "kind": "label", "default": "none",
                         "allowed": ["none", "tool"]},
            },
        },
    }
    return WorldDefinition.model_validate(payload)


def initialization_args(world=None, *, space=FRACTIONAL, critical=False):
    world = world if world is not None else calibration_world()
    variables = (var(CHAR, template=Template("reviewed-a", 6, 6),
                     critical=critical, space=space),
                 var(FACTION, template=Template("reviewed-f", 3, 3), space=space))
    return (world, space, "aptitude", variables, (), SOURCE)


def prep(args, *, revision=REVISION, seed=SEED, **kwargs):
    return prepare_initialization(*args, source_revision=revision, initialization_seed=seed, **kwargs)


def materialize(candidate, args, *, revision=REVISION, seed=SEED, **kwargs):
    return approved_initial_values(candidate, *args, source_revision=revision,
                                   initialization_seed=seed, **kwargs)


def test_real_rule_package_adapter_inverse_quantization_and_canonical_identity():
    args = initialization_args()
    world = args[0]
    before = world.model_dump_json()
    candidate = prep(args)
    assert candidate.result.status == "optimal"
    assert candidate.result.values[0].value == Quantity(150, 100, "point")
    assert materialize(candidate, args) == {CHAR: {"aptitude": 6}, FACTION: {"aptitude": 3}}
    assert world.model_dump_json() == before
    # Different exact Quantity representation, same integer tick.
    assert FRACTIONAL.ticks(Quantity(15, 10, "point")) == 6
    with pytest.raises(ValueError):
        FRACTIONAL.ticks(Quantity(151, 100, "point"))
    with pytest.raises(ValueError):
        FRACTIONAL.ticks(Quantity(150, 100, "other"))
    reversed_args = (*args[:3], tuple(reversed(args[3])), args[4], args[5])
    assert prep(reversed_args) == candidate


@pytest.mark.parametrize("bad_key", ["alpha", "character:unknown", "location:alpha", "character:Alpha"])
def test_real_adapter_rejects_unbound_entities(bad_key):
    args = initialization_args()
    bad = (*args[:3], (var(bad_key, space=FRACTIONAL),), args[4], args[5])
    with pytest.raises(ValueError):
        prep(bad)


@pytest.mark.parametrize("attribute_id", ["missing", "gear"])
def test_real_adapter_rejects_unknown_or_categorical_attribute(attribute_id):
    args = initialization_args()
    with pytest.raises(ValueError):
        prep((*args[:2], attribute_id, *args[3:]))


def test_real_adapter_rejects_bounds_unit_and_world_mismatches():
    args = initialization_args()
    with pytest.raises(ValueError):
        prep((*args[:3], (var(CHAR, 99, 101, space=FRACTIONAL),), args[4], args[5]))
    for space in (replace(FRACTIONAL, world_id="different"),
                  replace(FRACTIONAL, quantum=Quantity(1, 1, "other"))):
        with pytest.raises(ValueError):
            prep(initialization_args(space=space))


def test_reviewed_digest_bound_to_exact_inputs_not_merely_same_result():
    args = initialization_args(critical=True)
    candidate = prep(args)
    assert candidate.result.status == "review_required"
    with pytest.raises(ValueError):
        materialize(candidate, args)
    assert materialize(candidate, args, reviewed_digest=candidate.candidate_digest)[CHAR]["aptitude"] == 6
    for changes in ({"revision": "0"*64}, {"seed": "changed"}):
        with pytest.raises(ValueError):
            materialize(candidate, args, reviewed_digest=candidate.candidate_digest, **changes)
    variants = (
        (*args[:2], "other", *args[3:]),
        initialization_args(space=replace(FRACTIONAL, reference_scale="revised"), critical=True),
        (*args[:5], build_compilation_source_input("different source")),
    )
    for changed in variants:
        with pytest.raises(ValueError):
            materialize(candidate, changed, reviewed_digest=candidate.candidate_digest)
    world = calibration_world()
    world.world_bible.mechanics["attributes"]["aptitude"]["maximum"] = 99
    with pytest.raises(ValueError):
        materialize(candidate, initialization_args(world, critical=True),
                    reviewed_digest=candidate.candidate_digest)
    forged_value = replace(candidate.result.values[0], value=Quantity(175, 100, "point"))
    forged = replace(candidate, result=replace(candidate.result, values=(forged_value, *candidate.result.values[1:])))
    with pytest.raises(ValueError):
        materialize(forged, args, reviewed_digest=candidate.candidate_digest)


@pytest.mark.parametrize("case", ["underdetermined", "infeasible", "budget_exhausted"])
def test_unresolved_initialization_never_materializes(case):
    args = initialization_args()
    world, space, attribute, _, _, source = args
    variables = (var(CHAR, space=space),)
    constraints = ()
    budget = MAX_SEARCH_NODES
    if case == "infeasible":
        constraints = (Constraint(curated("a", space=space), CHAR, None, 2, 2, True),
                       Constraint(curated("b", space=space), CHAR, None, 3, 3, True))
    if case == "budget_exhausted":
        budget = 1
    args = (world, space, attribute, variables, constraints, source)
    candidate = prep(args, max_search_nodes=budget)
    assert candidate.result.status == case
    with pytest.raises(ValueError):
        materialize(candidate, args, reviewed_digest=candidate.candidate_digest, max_search_nodes=budget)


def test_actual_f5_manifest_binding_in_adapter():
    args = initialization_args()
    evidence = literal(space=FRACTIONAL)
    constraints = (Constraint(evidence, CHAR, FACTION, 2, None, True),)
    args = (*args[:4], constraints, args[5])
    candidate = prep(args)
    assert materialize(candidate, args)[CHAR]["aptitude"] == 6
    with pytest.raises(ValueError):
        prep((*args[:5], build_compilation_source_input("forged source")))


def histogram():
    return CohortDistribution(FRACTIONAL, "aptitude", "fictional-cohort", "approved-histogram",
                              REVISION, SEED, (CohortBand(3, 6500), CohortBand(5, 3000), CohortBand(8, 500)))


def test_cohort_exact_quota_lazy_order_and_identity():
    world = calibration_world()
    distribution = histogram()
    digest = cohort_distribution_digest(world, FRACTIONAL, distribution)
    def member(i):
        return cohort_member_candidate(world, FRACTIONAL, distribution, i, approved_digest=digest)
    # A 10k fictional cohort is represented by 3 bands; single promotion
    # uses only the requested ordinal, no saved state or global RNG.
    one = member(9876)
    assert one == member(9876)
    assert one.inferred and FRACTIONAL.ticks(one.value) == one.tick
    observed = [member(i) for i in range(distribution.size)]
    assert Counter(v.tick for v in observed) == {3: 6500, 5: 3000, 8: 500}
    assert len({v.member_key for v in observed}) == 10000
    assert observed[9876] == one
    other = replace(distribution, attribute_id="other")
    other_digest = cohort_distribution_digest(world, FRACTIONAL, other)
    assert cohort_member_candidate(world, FRACTIONAL, other, 9876, approved_digest=other_digest).member_key == one.member_key


def test_cohort_prior_facts_and_stale_config_fail_closed():
    world = calibration_world()
    distribution = histogram()
    digest = cohort_distribution_digest(world, FRACTIONAL, distribution)
    member = cohort_member_candidate(world, FRACTIONAL, distribution, 11, approved_digest=digest)
    assert cohort_member_candidate(world, FRACTIONAL, distribution, 11,
                                   approved_digest=digest, prior_member=member,
                                   prior_fact_tick=member.tick) == member
    for kwargs in ({"prior_fact_tick": member.tick + 1}, {"prior_member": replace(member, ordinal=12)},
                   {"prior_fact_tick": True}):
        with pytest.raises(ValueError):
            cohort_member_candidate(world, FRACTIONAL, distribution, 11, approved_digest=digest, **kwargs)
    for ordinal in (-1, 10000, True):
        with pytest.raises(ValueError):
            cohort_member_candidate(world, FRACTIONAL, distribution, ordinal, approved_digest=digest)
    changed = replace(distribution, initialization_seed="revised")
    with pytest.raises(ValueError):
        cohort_member_candidate(world, FRACTIONAL, changed, 11, approved_digest=digest)
    with pytest.raises(ValueError):
        cohort_member_candidate(world, FRACTIONAL, changed, 11,
                               approved_digest=cohort_distribution_digest(world, FRACTIONAL, changed),
                               prior_member=member)
    for bands in ((CohortBand(1, 10000), CohortBand(2, 1)),
                  (CohortBand(2, 1), CohortBand(1, 1)), (CohortBand(2, 1), CohortBand(2, 1))):
        with pytest.raises(ValueError):
            replace(distribution, bands=bands)
    with pytest.raises(ValueError):
        cohort_distribution_digest(world, FRACTIONAL, replace(distribution, bands=(CohortBand(101, 1),)))


def test_legacy_world_does_not_invent_a_typed_reference_scale():
    from app.services.ure_calibration import space_from_reviewed_attribute
    with pytest.raises(ValueError):
        space_from_reviewed_attribute(calibration_world(), "aptitude")


def test_actual_u02_b_typed_scale_bridge_on_integrated_tree():
    """Runs against the real shared U02-B types, never a mock or copied schema."""
    from app.services import rule_engine
    from app.services.world_profile import resolve_world_profile
    from app.services.ure_calibration import space_from_reviewed_attribute
    if not hasattr(rule_engine, "resolve_attribute_space"):
        pytest.skip("U02-B not present on isolated U01-anchored branch; mandatory integration test")
    world = calibration_world()
    world.world_bible.mechanics["attributes"]["aptitude"]["attribute_scale"] = {
        "version": 1, "dimension": "world_capability", "channel": "skill",
        "context": "ordinary", "scale_version": 1, "quantum_mantissa": 25,
        "quantum_scale": 100, "reference_ticks": 4, "source_note": "reviewed fictional scale",
    }
    space = space_from_reviewed_attribute(world, "aptitude")
    package = resolve_world_profile(world.world_bible).rule_package
    bridge = rule_engine.resolve_attribute_space(package, "aptitude", world.id)
    assert space.quantum == bridge.quantum
    assert (space.channel, space.context, space.scale_version) == bridge.definition.identity
    args = initialization_args(world, space=space)
    candidate = prep(args)
    assert materialize(candidate, args)[CHAR] == {"aptitude": 6}
    for v in candidate.result.values:
        assert space.ticks(v.value) == bridge.ticks_from_quantity(v.value)
    # Same visible unit, channel, context, version and quantum; changed
    # reviewed reference anchor is still a different complete scale.
    revised = world.model_copy(deep=True)
    revised.world_bible.mechanics["attributes"]["aptitude"]["attribute_scale"]["reference_ticks"] = 5
    changed = space_from_reviewed_attribute(revised, "aptitude")
    assert changed.reference_scale != space.reference_scale
    with pytest.raises(ValueError):
        prep(initialization_args(revised, space=space))
    with pytest.raises(ValueError):
        materialize(candidate, initialization_args(revised, space=changed))
    wrong = replace(space, quantum=Quantity(1, 1, "point"))
    with pytest.raises(ValueError):
        prep(initialization_args(world, space=wrong))


def test_cohort_existing_entity_requires_matching_prior_binding():
    from app.schemas import CharacterProfile
    world = calibration_world()
    distribution = histogram()
    digest = cohort_distribution_digest(world, FRACTIONAL, distribution)
    first = cohort_member_candidate(world, FRACTIONAL, distribution, 11, approved_digest=digest)
    world.world_bible.characters.append(CharacterProfile(
        id=first.member_key.split(":", 1)[1], name="Previously introduced fictional member"))
    with pytest.raises(ValueError):
        cohort_member_candidate(world, FRACTIONAL, distribution, 11, approved_digest=digest)
    assert cohort_member_candidate(world, FRACTIONAL, distribution, 11, approved_digest=digest,
                                   prior_member=first) == first


def test_cohort_identity_survives_real_f5_normalization_and_scene_schema():
    from app.schemas import CharacterProfile, SceneCharacterPlan
    from app.services.world_compiler import normalize_world
    from app.domain.entities import EntityRef
    world = calibration_world()
    distribution = histogram()
    digest = cohort_distribution_digest(world, FRACTIONAL, distribution)
    member = cohort_member_candidate(world, FRACTIONAL, distribution, 0, approved_digest=digest)
    character_id = member.member_key.split(":", 1)[1]
    assert len(character_id) <= 48
    assert EntityRef(kind="character", id=character_id).storage_key == member.member_key
    assert SceneCharacterPlan(character_id=character_id, slot="left").character_id == character_id
    world.world_bible.characters.append(CharacterProfile(id=character_id, name="Synthetic member"))
    normalized = normalize_world(world)
    assert any(c.id == character_id for c in normalized.world_bible.characters)
