"""U06 independent tests, using real existing RulePackage/Work/U01 math."""
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256
from itertools import product
import random

import pytest

from app.services.objective_work import compute_work
from app.services.rule_engine import RulePackage
from app.services.ure_math import Quantity
from app.services.ure_progress import (
    ProgressIdentity, ProgressPlan, ProgressRate, ProgressRequest, ProgressCheckpoint,
    begin_progress, compute_progress, verify_progress_candidate, legacy_progress_rate,
    MAX_ABSOLUTE_MINUTE,
)

BINDING = sha256(b"approved fictional output-scale and rate mapping").hexdigest()
IDENTITY = ProgressIdentity("world", "saved", "fixture-save", "character:worker", "fictional-project")


def package(rate=2, *, minutes=720, inputs=True):
    return RulePackage.model_validate({
        "version": 1,
        "attributes": {
            "progress": {"label": "Progress", "kind": "integer", "default": 0,
                         "minimum": 0, "maximum": 1000, "unit": "tick"},
            "energy": {"label": "Effort", "kind": "integer", "default": 100,
                       "minimum": 0, "maximum": 10000, "unit": "effort"},
            "material": {"label": "Material", "kind": "integer", "default": 100,
                         "minimum": 0, "maximum": 10000, "unit": "piece"},
        },
        "actions": {"project": {"label": "Work", "minutes": minutes, "objective_work": {
            "kind": "progress", "profile_version": "fiction-v1", "output_attribute": "progress",
            "output_unit": "tick", "base_rate": rate,
            "inputs": ([{"attribute": "energy", "unit": "effort", "amount": 2},
                        {"attribute": "material", "unit": "piece", "amount": 3}] if inputs else []),
            "parameter_source": "reviewed_setting", "source_note": "Fictional reviewed constants",
            "public_trace": True,
        }}},
    })


def plan(*targets, scale=100, identity=IDENTITY):
    return ProgressPlan(identity, "project", targets or (100,), scale, BINDING)


def request(start=0, duration=10, *, attempt="a", actor=720, capacity=720, interruption=720,
            eligible=True):
    return ProgressRequest(attempt, start, duration, actor, capacity, interruption, eligible)


def values(progress=0, energy=100, material=100):
    return {"progress": progress, "energy": energy, "material": material}


def rate(mantissa, scale=1, unit="tick", binding=BINDING):
    return ProgressRate(Quantity(mantissa, scale, unit), binding)


def step(p, policy, current, speed, req, checkpoint=None):
    if checkpoint is None:
        checkpoint = begin_progress(p, policy, current, created_minute=req.start_minute)
    return compute_progress(p, policy, checkpoint, current, speed, req)


@pytest.mark.parametrize("base", [0, 1, 3, 7])
def test_integer_work_parity_with_actual_v1_solver(base):
    p = package(base)
    spec = p.actions["project"].objective_work
    policy = plan(30)
    speed = legacy_progress_rate(spec, BINDING)
    for progress, energy, material, minutes in product((0, 29, 30), (0, 5, 100), (1, 10), (1, 8)):
        current = values(progress, energy, material)
        legacy = compute_work(spec, current, output_max=30, requested_minutes=minutes)
        actual = step(p, policy, current, speed, request(duration=minutes))
        assert actual.after == legacy.after
        assert actual.minutes == legacy.minutes
        assert actual.gain_ticks == dict(legacy.after)["progress"]-progress
        assert actual.checkpoint_after.carry == 0


def test_fractional_progress_carries_and_spends_exact_per_minute():
    p, policy = package(), plan(20)
    current = values()
    a = step(p, policy, current, rate(25, 100), request(duration=3))
    assert (a.status, a.minutes, a.gain_ticks, a.checkpoint_after.carry) == ("ongoing", 3, 0, 75)
    assert dict(a.after) == values(0, 94, 91)
    b = step(p, policy, dict(a.after), rate(25, 100),
             request(start=3, duration=1, attempt="b"), a.checkpoint_after)
    assert b.gain_ticks == 1 and b.checkpoint_after.carry == 0
    joined = step(p, policy, current, rate(25, 100), request(duration=4))
    assert joined.after == b.after and joined.checkpoint_after.last_end_minute == b.end_minute
    assert joined.checkpoint_after.carry == b.checkpoint_after.carry


def test_rate_scale_changes_use_same_exact_carry_grid():
    p, policy = package(), plan(20)
    a = step(p, policy, values(), rate(1, 10), request(duration=3))
    b = step(p, policy, dict(a.after), rate(7, 100),
             request(start=3, duration=10, attempt="b"), a.checkpoint_after)
    assert b.gain_ticks == 1 and b.checkpoint_after.carry == 0
    assert dict(b.after) == values(1, 74, 61)


def test_multiple_stages_stop_and_discard_explicit_excess_at_boundary():
    p, policy = package(), plan(2, 5)
    a = step(p, policy, values(), rate(175, 100), request(duration=20))
    assert (a.status, a.stage_index, a.stage_target, a.minutes, a.gain_ticks) == ("stage_complete", 0, 2, 2, 2)
    assert a.clipped_subticks == 150 and a.checkpoint_after.carry == 0
    b = step(p, policy, dict(a.after), rate(175, 100),
             request(start=2, duration=20, attempt="b"), a.checkpoint_after)
    assert (b.status, b.stage_index, b.minutes, b.gain_ticks) == ("complete", 1, 2, 3)
    assert b.clipped_subticks == 50 and b.checkpoint_after.carry == 0
    assert dict(b.after) == values(5, 92, 88)
    c = step(p, policy, dict(b.after), rate(175, 100),
             request(start=4, attempt="c"), b.checkpoint_after)
    assert c.status == "blocked" and c.limits == ("project_complete",)
    assert c.before == c.after and c.checkpoint_before == c.checkpoint_after


def test_interruption_pause_resume_does_not_integrate_idle_gap():
    p, policy = package(), plan(100)
    a = step(p, policy, values(), rate(5, 10), request(duration=10, interruption=3))
    assert a.minutes == 3 and a.limits == ("interruption",)
    paused = step(p, policy, dict(a.after), rate(5, 10),
                  request(start=3, interruption=0, attempt="pause"), a.checkpoint_after)
    assert paused.status == "blocked" and paused.minutes == 0
    assert paused.checkpoint_after == a.checkpoint_after
    b = step(p, policy, dict(paused.after), rate(5, 10),
             request(start=83, duration=1, attempt="resume"), paused.checkpoint_after)
    assert b.gain_ticks == 1 and b.checkpoint_after.carry == 0
    assert b.end_minute == 84 and dict(b.after) == values(2, 92, 88)


@pytest.mark.parametrize("limiter,kwargs,initial,expected", [
    ("requested_time", {"duration": 2}, values(), 2),
    ("actor_time", {"actor": 2}, values(), 2),
    ("capacity", {"capacity": 2}, values(), 2),
    ("interruption", {"interruption": 2}, values(), 2),
    ("resource:energy", {}, values(0, 5, 100), 2),
    ("resource:material", {}, values(0, 100, 7), 2),
])
def test_bottlenecks_and_conservation(limiter, kwargs, initial, expected):
    a = step(package(), plan(), initial, rate(15, 10), request(**kwargs))
    assert a.minutes == expected and limiter in a.limits
    assert dict(a.after) == values(3, initial["energy"]-4, initial["material"]-6)


def test_rule_time_and_all_tied_bottlenecks_are_reported():
    p, policy = package(minutes=2), plan(3)
    a = step(p, policy, values(0, 4, 6), rate(15, 10),
             request(duration=2, actor=2, capacity=2, interruption=2))
    assert a.minutes == 2 and a.status == "complete"
    assert set(a.limits) == {"requested_time", "rule_time", "actor_time", "capacity",
                             "interruption", "stage_target", "resource:energy", "resource:material"}


@pytest.mark.parametrize("speed,req,initial,reason", [
    (rate(0), request(), values(), "zero_rate"),
    (rate(1), request(eligible=False), values(), "entry_gate"),
    (rate(1), request(actor=0), values(), "actor_time"),
    (rate(1), request(capacity=0), values(), "capacity"),
    (rate(1), request(interruption=0), values(), "interruption"),
    (rate(1), request(), values(0, 1, 100), "resource:energy"),
    (rate(1), request(), values(0, 100, 2), "resource:material"),
])
def test_blocked_never_consumes_time_material_or_carry(speed, req, initial, reason):
    a = step(package(), plan(), initial, speed, req)
    assert a.status == "blocked" and reason in a.limits
    assert a.before == a.after and a.minutes == 0 and a.gain_ticks == 0
    assert a.checkpoint_after == a.checkpoint_before


def test_no_progress_without_material_even_when_fraction_is_near_completion():
    p, policy = package(), plan(100)
    a = step(p, policy, values(0, 2, 3), rate(99, 100), request(duration=1))
    assert a.checkpoint_after.carry == 99
    blocked = step(p, policy, dict(a.after), rate(99, 100),
                   request(start=1, attempt="b"), a.checkpoint_after)
    assert blocked.status == "blocked" and blocked.checkpoint_after.carry == 99
    assert blocked.after == a.after


def test_replay_requires_exact_original_inputs_and_no_overlap():
    p, policy = package(), plan()
    initial = values()
    checkpoint = begin_progress(p, policy, initial, created_minute=5)
    req = request(start=5, duration=3)
    speed = rate(15, 10)
    a = compute_progress(p, policy, checkpoint, initial, speed, req)
    assert a == compute_progress(p, policy, checkpoint, dict(reversed(tuple(initial.items()))), speed, req)
    assert verify_progress_candidate(a, p, policy, checkpoint, initial, speed, req) == a
    for forged in (replace(a, minutes=4), replace(a, commitment="0"*64),
                   replace(a, checkpoint_after=replace(a.checkpoint_after, carry=0))):
        with pytest.raises(ValueError):
            verify_progress_candidate(forged, p, policy, checkpoint, initial, speed, req)
    with pytest.raises(ValueError):
        compute_progress(p, policy, a.checkpoint_after, dict(a.after), speed,
                         request(start=7, attempt="b"))
    with pytest.raises(ValueError):
        compute_progress(p, policy, a.checkpoint_after, dict(a.after), speed, request(start=8))
    with pytest.raises(ValueError):
        compute_progress(p, policy, checkpoint, dict(a.after), speed, req)


def test_checkpoint_binds_configuration_scope_and_rate_mapping():
    p, policy = package(), plan()
    initial = values()
    cp = begin_progress(p, policy, initial, created_minute=0)
    for changed in (replace(policy, stage_targets=(99,)), replace(policy, carry_scale=1000),
                    replace(policy, identity=replace(IDENTITY, world_id="different")),
                    replace(policy, identity=replace(IDENTITY, scope_id="other")),
                    replace(policy, rate_binding="0"*64)):
        with pytest.raises(ValueError):
            compute_progress(p, changed, cp, initial, rate(1), request())
    for changed_package in (package(3), package(minutes=9)):
        with pytest.raises(ValueError):
            compute_progress(changed_package, policy, cp, initial, rate(1), request())
    for changed_rate in (rate(1, unit="other"), rate(1, 1000), rate(1, binding="0"*64),
                         rate(1000000001)):
        with pytest.raises(ValueError):
            compute_progress(p, policy, cp, initial, changed_rate, request())
    for changed_cp in (replace(cp, carry=100), replace(cp, configuration_digest="0"*64),
                       replace(cp, identity=replace(IDENTITY, project_id="different"))):
        with pytest.raises(ValueError):
            compute_progress(p, policy, changed_cp, initial, rate(1), request())


def test_real_rule_validation_and_materialized_bounds():
    p, policy = package(), plan()
    for invalid in ({"progress": 0, "energy": 3}, {**values(), "other": 1},
                    values(0, True, 100), values(0, 10001, 100), values(101)):
        with pytest.raises(ValueError):
            begin_progress(p, policy, invalid, created_minute=0)
    with pytest.raises(ValueError):
        begin_progress(p, plan(1001), values(), created_minute=0)
    with pytest.raises(ValueError):
        begin_progress(p, replace(policy, rule_id="missing"), values(), created_minute=0)
    changed = p.model_dump()
    changed["attributes"]["energy"]["unit"] = "other"
    with pytest.raises(ValueError):
        RulePackage.model_validate(changed)


@pytest.mark.parametrize("targets", [(), (0,), (3, 3), (4, 3), (True,), tuple(range(1, 34))])
def test_invalid_stage_plan(targets):
    with pytest.raises(ValueError):
        ProgressPlan(IDENTITY, "project", targets, 100, BINDING)


def test_invalid_types_and_clock_overflow():
    with pytest.raises(ValueError):
        replace(IDENTITY, actor_key="worker")
    with pytest.raises(ValueError):
        replace(IDENTITY, scope_kind="ephemeral")
    with pytest.raises(ValueError):
        replace(plan(), carry_scale=3)
    with pytest.raises(ValueError):
        request(duration=True)
    with pytest.raises(ValueError):
        request(actor=-1)
    with pytest.raises(ValueError):
        request(eligible=1)
    with pytest.raises(ValueError):
        step(package(), plan(), values(), rate(1), request(start=MAX_ABSOLUTE_MINUTE, duration=1))


def test_no_input_recipe_and_valid_ephemeral_identity():
    p = package(inputs=False)
    policy = plan(2, identity=ProgressIdentity("world", "ephemeral", "ephemeral",
                                             "faction:builders", "construction"))
    a = step(p, policy, {"progress": 0}, rate(1), request())
    assert a.status == "complete" and a.minutes == 2 and dict(a.after) == {"progress": 2}


def test_exact_fraction_reference_and_split_invariance_before_stage_boundary():
    rng = random.Random(607)
    p, policy = package(inputs=False), plan(1000)
    for i in range(40):
        ticks = rng.randint(1, 125)
        first = rng.randint(1, 20)
        second = rng.randint(1, 20)
        speed = rate(ticks, 100)
        a = step(p, policy, {"progress": 0}, speed, request(duration=first))
        b = step(p, policy, dict(a.after), speed,
                 request(start=first, duration=second, attempt=f"b{i}"), a.checkpoint_after)
        total = step(p, policy, {"progress": 0}, speed, request(duration=first+second))
        expected = Fraction(ticks*(first+second), 100)
        actual = dict(b.after)["progress"] + Fraction(b.checkpoint_after.carry, 100)
        assert actual == expected
        assert total.after == b.after and total.checkpoint_after.carry == b.checkpoint_after.carry
        assert total.minutes == a.minutes+b.minutes


def test_split_invariance_at_stage_boundary_with_resource_debits():
    p, policy = package(), plan(5)
    speed = rate(75, 100)
    joined = step(p, policy, values(), speed, request(duration=20))
    a = step(p, policy, values(), speed, request(duration=4))
    b = step(p, policy, dict(a.after), speed,
             request(start=4, duration=16, attempt="b"), a.checkpoint_after)
    assert joined.status == b.status == "complete"
    assert joined.after == b.after and joined.minutes == a.minutes+b.minutes == 7
    assert joined.clipped_subticks == b.clipped_subticks == 25
    assert joined.checkpoint_after.carry == b.checkpoint_after.carry == 0
