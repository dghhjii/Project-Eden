"""Independent rational oracle and actual legacy U02-v2 overlap."""
from dataclasses import FrozenInstanceError
from fractions import Fraction
from itertools import permutations

import pytest

from app.services.mixed_attributes import compose_layered_capability
from app.services.ure_contest_factor_projection import (
    ExactFactorProjection,
    project_factor_ticks,
)
from app.services.world_profile import resolve_world_profile
from test_mixed_attributes import layered_mechanics, layered_world


MAX = 10**9


def factors(values):
    return tuple((f"factor:{i}", value) for i, value in enumerate(values))


def oracle(base, gear, selected, cap):
    exact = Fraction(base)
    for ticks in gear:
        exact += ticks
    for _, bp in selected:
        exact *= Fraction(bp, 10_000)
    return exact, exact.__floor__(), min(cap, exact.__floor__())


@pytest.mark.parametrize("count", range(6))
@pytest.mark.parametrize("base,gear,cap", [
    (0, (), MAX), (1, (), MAX), (MAX, (MAX,)*4, MAX),
    (79, (20, 10), 50), (1, (1, 1, 1, 1), MAX),
])
@pytest.mark.parametrize("pattern", [
    (10_000,)*5, (20_000,)*5, (0, 20_000, 1, 9999, 20000),
    (1,)*5, (5001, 17003, 9999, 12345, 7777),
])
def test_fraction_oracle(count, base, gear, cap, pattern):
    selected = factors(pattern[:count])
    expected, floor, effective = oracle(base, gear, selected, cap)
    result = project_factor_ticks(base_ticks=base, equipment_ticks=gear,
                                  factors_bp=selected, cap_ticks=cap)
    assert type(result) is ExactFactorProjection
    assert all(type(v) is int for v in (
        result.numerator, result.denominator, result.floor_ticks, result.capability_ticks))
    assert result.denominator == 10_000**count
    assert Fraction(result.numerator, result.denominator) == expected
    assert result.numerator == expected * result.denominator
    assert (result.floor_ticks, result.capability_ticks) == (floor, effective)


def test_no_intermediate_floor_cap_or_fraction_reduction():
    # Early floor: floor(3/2)*2 = 2, but the exact product is 3.
    assert project_factor_ticks(base_ticks=3, equipment_ticks=(),
        factors_bp=factors((5000, 20000)), cap_ticks=10) == ExactFactorProjection(
            300_000_000, 100_000_000, 3, 3)
    # Early cap at 5 would produce floor(5/2)=2 rather than 5.
    assert project_factor_ticks(base_ticks=10, equipment_ticks=(),
        factors_bp=factors((20000, 5000)), cap_ticks=5) == ExactFactorProjection(
            1_000_000_000, 100_000_000, 10, 5)
    tiny = project_factor_ticks(base_ticks=1, equipment_ticks=(),
                               factors_bp=factors((1,)*5), cap_ticks=MAX)
    assert tiny == ExactFactorProjection(1, 10**20, 0, 0)
    assert project_factor_ticks(base_ticks=MAX, equipment_ticks=(MAX,)*4,
        factors_bp=factors((20000,)*5), cap_ticks=MAX) == ExactFactorProjection(
            5 * MAX * 20000**5, 10**20, 160 * MAX, MAX)
    assert project_factor_ticks(base_ticks=3, equipment_ticks=(2, 2),
        factors_bp=(), cap_ticks=6) == ExactFactorProjection(7, 1, 7, 6)
    with pytest.raises(FrozenInstanceError):
        tiny.numerator = 0


@pytest.mark.parametrize("zero", [False, True])
def test_permutation_invariance(zero):
    selected = factors((5001, 12500, 1, 0 if zero else 19999, 10000))
    gear = (0, 11, 11, 27)
    expected = project_factor_ticks(base_ticks=101, equipment_ticks=gear,
                                    factors_bp=selected, cap_ticks=MAX)
    for ordered in permutations(selected):
        assert project_factor_ticks(base_ticks=101, equipment_ticks=gear[::-1],
                                    factors_bp=ordered, cap_ticks=MAX) == expected


class IntSubclass(int):
    pass


class TupleSubclass(tuple):
    pass


class StringSubclass(str):
    pass


@pytest.mark.parametrize("field,value", [
    ("base_ticks", True), ("base_ticks", -1), ("base_ticks", MAX+1),
    ("base_ticks", 1.0), ("base_ticks", "1"), ("base_ticks", None),
    ("base_ticks", IntSubclass(1)),
    ("cap_ticks", False), ("cap_ticks", 0), ("cap_ticks", -1),
    ("cap_ticks", MAX+1), ("cap_ticks", 1.0), ("cap_ticks", IntSubclass(1)),
    ("equipment_ticks", []), ("equipment_ticks", None), ("equipment_ticks", (0,)*5),
    ("equipment_ticks", TupleSubclass((1,))), ("equipment_ticks", (True,)),
    ("equipment_ticks", (-1,)), ("equipment_ticks", (MAX+1,)),
    ("equipment_ticks", (1.0,)), ("equipment_ticks", (IntSubclass(1),)),
    ("factors_bp", []), ("factors_bp", None),
    ("factors_bp", TupleSubclass((("x", 1),))),
    ("factors_bp", factors((0,)*6)),
    ("factors_bp", (("x", 0), ("x", 1))),
    ("factors_bp", (["x", 1],)), ("factors_bp", (("x",),)),
    ("factors_bp", (("x", 1, 2),)), ("factors_bp", ("x",)),
    ("factors_bp", (TupleSubclass(("x", 1)),)),
    ("factors_bp", (("", 1),)), ("factors_bp", (("x"*65, 1),)),
    ("factors_bp", (("x\n", 1),)), ("factors_bp", ((" x", 1),)),
    ("factors_bp", (("x.y", 1),)), ("factors_bp", (("条件", 1),)),
    ("factors_bp", ((1, 1),)), ("factors_bp", ((StringSubclass("x"), 1),)),
    ("factors_bp", (("x", True),)), ("factors_bp", (("x", -1),)),
    ("factors_bp", (("x", 20001),)), ("factors_bp", (("x", 1.0),)),
    ("factors_bp", (("x", IntSubclass(1)),)),
])
def test_invalid_operands(field, value):
    kwargs = dict(base_ticks=1, equipment_ticks=(0,),
                  factors_bp=(("zero", 0),), cap_ticks=MAX)
    kwargs[field] = value
    with pytest.raises(ValueError):
        project_factor_ticks(**kwargs)


@pytest.mark.parametrize("bad", [
    ("invalid", True), ("invalid", -1), ("invalid", 20001),
    ("invalid", 1.0), ("invalid", None), ("zero", 1),
    ("", 1), ("bad key", 1), ("invalid",), ["invalid", 1],
])
@pytest.mark.parametrize("zero_first", [True, False])
def test_zero_does_not_hide_invalid_operand(bad, zero_first):
    zero = ("zero", 0)
    pair = (zero, bad) if zero_first else (bad, zero)
    with pytest.raises(ValueError):
        project_factor_ticks(base_ticks=0, equipment_ticks=(),
                             factors_bp=pair, cap_ticks=1)


def test_factor_identity_boundary_and_explicit_selection():
    selected = (("A"*64, 20000), ("a_:-09", 10000))
    assert project_factor_ticks(base_ticks=11, equipment_ticks=(),
        factors_bp=selected, cap_ticks=MAX).capability_ticks == 22
    # No implicit morale/organization/etc; omitted modifiers are not applied.
    assert project_factor_ticks(base_ticks=11, equipment_ticks=(),
        factors_bp=(), cap_ticks=MAX).capability_ticks == 11


@pytest.mark.parametrize("conditions", [(), ("readiness",), ("readiness", "focus")])
@pytest.mark.parametrize("base,readiness,focus,location,cap,gear", [
    (80, 8000, 10000, "harbor", 500, "tool"),
    (1, 5001, 5001, "archive", 500, "none"),
    (80, 0, 20000, "harbor", 500, "tool"),
    (80, 20000, 20000, "harbor", 5, "tool"),
    (0, 10000, 10000, "archive", 500, "none"),
])
def test_actual_u02_v2_representable_overlap(conditions, base, readiness, focus,
                                             location, cap, gear):
    world = layered_world()
    package = resolve_world_profile(world.world_bible).rule_package
    assert package is not None
    original = package.actions["practice"].objective_check.layered_attributes
    spec = original.model_copy(update={"condition_attributes": list(conditions),
                                       "capability_cap": cap})
    attribute = package.attributes["aptitude"]
    values = layered_mechanics(package, aptitude=base, readiness=readiness,
                               focus=focus, gear_slot=gear).entities["character:lyra"].attributes
    # Genuine reviewed v2 gear/gate/scale/environment resolution, then compare
    # its actual operands with the opt-in exact arithmetic. Not a v3 consumer.
    actual = compose_layered_capability(spec, base, scale=attribute.attribute_scale,
                                        unit=attribute.unit, values=values, location_id=location)
    selected = (*actual.conditions_bp, ("environment:" + location, actual.environment_bp))
    result = project_factor_ticks(base_ticks=base,
        equipment_ticks=tuple(ticks for _, _, ticks in actual.equipment),
        factors_bp=selected, cap_ticks=cap)
    quantum = attribute.attribute_scale.quantum(attribute.unit)
    assert Fraction(result.numerator, result.denominator) * Fraction(
        quantum.mantissa, quantum.scale) == Fraction(actual.exact.mantissa, actual.exact.scale)
    assert result.capability_ticks == actual.capability
    assert result.floor_ticks == Fraction(result.numerator, result.denominator).__floor__()
    assert actual.effective == attribute.attribute_scale.quantity(result.capability_ticks, attribute.unit)
