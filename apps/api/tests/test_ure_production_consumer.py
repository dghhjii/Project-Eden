"""URE 2.0 U07 multi-grade production through the real work consumer.

ADR-URE2-009 acceptance: the U07-enriched solver must be reachable from a real
execution entry, produce legal world changes, respect the settlement contract,
and keep historical configuration byte-identical. Grade selection is
deterministic so a replay reproduces exactly the same output.
"""
import pytest

from app.services.objective_work import (
    GradedOutput, ObjectiveWorkSpec, compute_work,
)
from test_objective_work import work_config


def graded_spec(**overrides):
    raw = work_config("production", graded_outputs=[
        {"grade": "standard", "weight": 6000, "yield_per_batch": 10},
        {"grade": "fine", "weight": 3000, "yield_per_batch": 25},
        {"grade": "superb", "weight": 1000, "yield_per_batch": 60},
    ])
    raw.update(overrides)
    return ObjectiveWorkSpec.model_validate(raw)


def run(spec, *, output=0, energy=20, minutes=12, output_max=1000):
    values = {"progress": output, "energy": energy}
    return compute_work(spec, values, output_max=output_max,
                        requested_minutes=minutes)


def test_historical_config_has_no_graded_outputs():
    spec = ObjectiveWorkSpec.model_validate(work_config("production"))
    assert spec.graded_outputs is None
    result = run(spec)
    # Legacy single-output behaviour: 3 batches * yield 1.
    assert result.batches == 3
    assert result.graded == ()
    assert dict(result.after)["progress"] == 3


def test_graded_outputs_change_real_production_result():
    spec = graded_spec()
    result = run(spec)
    assert result.batches == 3
    assert len(result.graded) == 3
    produced = sum(item["amount"] for item in result.graded)
    assert dict(result.after)["progress"] == produced
    assert produced > 3          # materially more than the legacy yield of 1


def test_graded_selection_is_deterministic_and_replayable():
    spec = graded_spec()
    first = run(spec)
    second = run(spec)
    assert first.graded == second.graded
    assert first.after == second.after


def test_every_batch_lands_on_a_reviewed_grade():
    spec = graded_spec()
    result = run(spec)
    known = {item.grade for item in spec.graded_outputs}
    assert {item["grade"] for item in result.graded} <= known


def test_inputs_and_minutes_follow_the_settlement_contract():
    spec = graded_spec()
    result = run(spec, energy=20, minutes=12)
    # 3 batches * 2 minutes each == 6 minutes, 3 batches * 2 energy == 6.
    assert result.minutes == 6
    assert dict(result.after)["energy"] == 20 - 6


def test_batch_capacity_still_bounds_graded_production():
    spec = graded_spec(requested_batches=5, capacity_batches=2)
    result = run(spec)
    assert result.batches == 2
    assert len(result.graded) == 2


def test_insufficient_input_blocks_graded_production():
    spec = graded_spec()
    result = run(spec, energy=3)
    # Only 1 batch affordable (2 energy each).
    assert result.batches == 1
    assert result.limit == "resource_limit"


def test_zero_minutes_never_produces_graded_output():
    spec = graded_spec()
    result = run(spec, minutes=1)
    assert result.batches == 0
    assert result.graded == ()
    assert dict(result.after)["progress"] == 0


def test_graded_outputs_require_production_kind():
    raw = work_config("progress", graded_outputs=[
        {"grade": "standard", "weight": 10000, "yield_per_batch": 5}])
    with pytest.raises(Exception, match="production work spec"):
        ObjectiveWorkSpec.model_validate(raw)


def test_graded_outputs_are_bounded_and_unique():
    with pytest.raises(Exception, match="one to three"):
        graded_spec(graded_outputs=[])
    with pytest.raises(Exception, match="duplicate graded output"):
        graded_spec(graded_outputs=[
            {"grade": "a", "weight": 5000, "yield_per_batch": 1},
            {"grade": "a", "weight": 5000, "yield_per_batch": 2}])
    with pytest.raises(Exception, match="basis-point sum"):
        graded_spec(graded_outputs=[
            {"grade": "a", "weight": 8000, "yield_per_batch": 1},
            {"grade": "b", "weight": 8000, "yield_per_batch": 2}])


def test_zero_total_weight_is_rejected_at_selection():
    spec = graded_spec(graded_outputs=[
        {"grade": "a", "weight": 0, "yield_per_batch": 5}])
    with pytest.raises(ValueError, match="positive total weight"):
        run(spec)


def test_graded_output_is_a_bounded_typed_record():
    item = GradedOutput(grade="fine", weight=2500, yield_per_batch=30)
    assert (item.grade, item.weight, item.yield_per_batch) == ("fine", 2500, 30)
    with pytest.raises(Exception):
        GradedOutput(grade="bad grade", weight=100, yield_per_batch=1)
    with pytest.raises(Exception):
        GradedOutput(grade="fine", weight=10001, yield_per_batch=1)
