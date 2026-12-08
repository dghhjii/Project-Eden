"""URE 2.0 U09 interval identity and reviewed fractional rates.

ADR-URE2-016 authorizes two additive extensions so a real reviewed composition
can continue a fractional carry across accepted turns:

- ``apply_chunk`` accepts an optional authoritative absolute interval start, so a
  duration is no longer mistaken for an interval identity
- ``EvolutionSpec`` accepts an optional ``rate_scale``, so the reviewed rate can
  be genuinely fractional instead of being a whole number of ticks per minute

Both are additive. The tests below pin the new behaviour *and* the legacy one, so
an old caller and an old save keep working exactly as before.
"""
import json

import pytest

from app.schemas import WorldState
from app.services.rule_engine import RulePackage
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_evolution_checkpoint import (
    CARRY_KEY, apply_chunk, read_carry, read_interval, reviewed_evolution_request,
    store_carry,
)
from app.services.ure_evolution_consumer import settle_evolution
from app.services.ure_math import Quantity


def state(value=50):
    return WorldState(entity_attributes={"character:hero": {"craft": value}})


def half_rate(minutes=1):
    """0.5 tick/minute: the smallest reviewed rate that leaves a real carry."""
    return EvolutionRequest(
        "craft:character:hero", Quantity(50, 1, "tick"), Quantity(0, 1, "tick"),
        Quantity(1000, 1, "tick"), Quantity(5, 10, "tick"), "increase",
        minutes, 0, 10, 1)


# --- legacy behaviour -------------------------------------------------------

def test_legacy_caller_keeps_the_duration_witness():
    candidate, interval = apply_chunk(
        state(), "character:hero", "craft", half_rate(), settle=settle_evolution)
    entry = json.loads(candidate.ure_evolution_checkpoints_json)[CARRY_KEY][
        "character:hero|craft"]
    assert entry == {"carry": 5, "carry_scale": 10, "last_minute": 1}
    # A duration witness is never reinterpreted as an absolute interval.
    assert read_interval(candidate, "character:hero", "craft") is None
    assert interval.minutes == 1


def test_legacy_repeated_duration_is_still_refused():
    """The old guard still protects legacy callers that pass no absolute time."""
    first, _ = apply_chunk(
        state(), "character:hero", "craft", half_rate(), settle=settle_evolution)
    with pytest.raises(ValueError, match="already settled"):
        apply_chunk(first, "character:hero", "craft", half_rate(),
                    settle=settle_evolution)


def test_a_v1_document_keeps_its_last_minute_field():
    s = state()
    store_carry(s, "character:hero", "craft", 4, 10, last_minute=3)
    assert read_interval(s, "character:hero", "craft") is None
    assert read_carry(s, "character:hero", "craft") == (4, 10)


# --- absolute interval identity ---------------------------------------------

def test_adjacent_equal_duration_intervals_are_accepted():
    first, i1 = apply_chunk(state(), "character:hero", "craft", half_rate(),
                            settle=settle_evolution, interval_start_minute=0)
    second, i2 = apply_chunk(first, "character:hero", "craft", half_rate(),
                             settle=settle_evolution, interval_start_minute=1)
    # First interval: no whole tick, 5/10 in carry. Second: one whole tick.
    assert (i1.after, i1.carry) == (50, 5)
    assert (i2.before, i2.after, i2.carry) == (50, 51, 0)
    assert read_interval(second, "character:hero", "craft") == (1, 2)


def test_an_overlapping_interval_is_refused():
    first, _ = apply_chunk(state(), "character:hero", "craft", half_rate(minutes=3),
                           settle=settle_evolution, interval_start_minute=10)
    # [10, 13) is booked, so a window starting inside it is a real overlap.
    with pytest.raises(ValueError, match="overlaps"):
        apply_chunk(first, "character:hero", "craft", half_rate(),
                    settle=settle_evolution, interval_start_minute=11)


def test_an_exact_replay_is_refused_as_already_settled():
    first, _ = apply_chunk(state(), "character:hero", "craft", half_rate(),
                           settle=settle_evolution, interval_start_minute=10)
    with pytest.raises(ValueError, match="already settled"):
        apply_chunk(first, "character:hero", "craft", half_rate(),
                    settle=settle_evolution, interval_start_minute=10)


def test_a_stale_interval_is_refused():
    first, _ = apply_chunk(state(), "character:hero", "craft", half_rate(),
                           settle=settle_evolution, interval_start_minute=10)
    with pytest.raises(ValueError, match="overlaps"):
        apply_chunk(first, "character:hero", "craft", half_rate(),
                    settle=settle_evolution, interval_start_minute=5)


def test_the_recorded_end_comes_from_the_used_duration_not_the_request():
    """A bound-clipped interval records the minutes the solver actually used."""
    s = WorldState(entity_attributes={"character:hero": {"craft": 999}})
    request = EvolutionRequest(
        "craft:character:hero", Quantity(999, 1, "tick"), Quantity(0, 1, "tick"),
        Quantity(1000, 1, "tick"), Quantity(10, 1, "tick"), "increase",
        30, 0, 1, 1)
    candidate, interval = apply_chunk(
        s, "character:hero", "craft", request, settle=settle_evolution,
        interval_start_minute=100)
    assert interval.minutes == 1
    assert read_interval(candidate, "character:hero", "craft") == (100, 101)


def test_a_zero_minute_interval_does_not_consume_an_interval_identity():
    s = state()
    request = half_rate(minutes=0)
    candidate, interval = apply_chunk(
        s, "character:hero", "craft", request, settle=settle_evolution,
        interval_start_minute=5)
    assert interval.minutes == 0
    assert read_interval(candidate, "character:hero", "craft") is None


def test_a_legacy_entry_binds_only_the_new_interval():
    """An old v1 entry keeps its carry and gains the current interval only."""
    s = state()
    store_carry(s, "character:hero", "craft", 3, 10, last_minute=4)
    candidate, interval = apply_chunk(
        s, "character:hero", "craft", half_rate(), settle=settle_evolution,
        interval_start_minute=20)
    # The 3/10 remainder was not reset; 3 + 5 = 8, so still no whole tick.
    assert interval.after == 50
    assert read_carry(candidate, "character:hero", "craft") == (8, 10)
    assert read_interval(candidate, "character:hero", "craft") == (20, 21)


def test_malformed_interval_metadata_fails_closed():
    s = state()
    s.ure_evolution_checkpoints_json = json.dumps({CARRY_KEY: {
        "character:hero|craft": {
            "carry": 3, "carry_scale": 10, "interval_version": 2,
            "interval_start_minute": 5, "interval_end_minute": 2}}})
    with pytest.raises(ValueError, match="invalid evolution interval"):
        read_interval(s, "character:hero", "craft")


def test_unrelated_document_fields_and_entries_survive():
    s = state()
    s.ure_evolution_checkpoints_json = json.dumps({
        CARRY_KEY: {"faction:guild|craft": {"carry": 1, "carry_scale": 10}},
        "other:module": {"kept": True}})
    candidate, _ = apply_chunk(s, "character:hero", "craft", half_rate(),
                               settle=settle_evolution, interval_start_minute=0)
    document = json.loads(candidate.ure_evolution_checkpoints_json)
    assert document["other:module"] == {"kept": True}
    assert document[CARRY_KEY]["faction:guild|craft"] == {
        "carry": 1, "carry_scale": 10}


# --- reviewed fractional rate ------------------------------------------------

def _package(evolution):
    return RulePackage.model_validate({
        "version": 1,
        "attributes": {"craft": {"label": "c", "kind": "integer", "default": 50,
                                 "minimum": 0, "maximum": 1000, "unit": "tick"}},
        "actions": {"practice": {"label": "Practice", "minutes": 1,
                                 "reviewed_evolution": evolution}},
    })


def test_an_absent_rate_scale_means_the_historical_integer_rate():
    pkg = _package({
        "version": 1, "owner_key": "character:hero", "attribute": "craft",
        "unit": "tick", "lower_ticks": 0, "upper_ticks": 1000,
        "rate_ticks_per_minute": 10, "direction": "increase"})
    spec = pkg.actions["practice"].reviewed_evolution
    assert spec.rate_scale == 1
    request = reviewed_evolution_request(spec, current=50, minutes=5)
    settlement = settle_evolution(None, state(), request,
                                  owner="character:hero", attribute="craft")
    assert settlement.candidate_state.entity_attributes["character:hero"]["craft"] == 100
    assert settlement.result.carry == 0


def test_a_fractional_reviewed_rate_produces_a_real_carry():
    pkg = _package({
        "version": 1, "owner_key": "character:hero", "attribute": "craft",
        "unit": "tick", "lower_ticks": 0, "upper_ticks": 1000,
        "rate_ticks_per_minute": 5, "rate_scale": 10, "direction": "increase"})
    spec = pkg.actions["practice"].reviewed_evolution
    assert spec.rate_scale == 10
    request = reviewed_evolution_request(spec, current=50, minutes=1)
    # The carry grid is the solver's own tick-rate denominator, not hardcoded 1.
    assert (request.carry_scale, request.rate_per_minute.scale) == (10, 10)
    settlement = settle_evolution(None, state(), request,
                                  owner="character:hero", attribute="craft")
    assert settlement.candidate_state.entity_attributes["character:hero"]["craft"] == 50
    assert settlement.result.carry == 5


@pytest.mark.parametrize("scale", [3, 7, 20])
def test_an_unsupported_rate_scale_is_rejected_at_load(scale):
    with pytest.raises(Exception, match="supported power of ten"):
        _package({
            "version": 1, "owner_key": "character:hero", "attribute": "craft",
            "unit": "tick", "lower_ticks": 0, "upper_ticks": 1000,
            "rate_ticks_per_minute": 5, "rate_scale": scale,
            "direction": "increase"})


def test_a_scale_beyond_the_quantity_contract_is_rejected_at_load():
    """10**17 exceeds the U01 scale range, so it cannot be a reviewed rate."""
    with pytest.raises(Exception):
        _package({
            "version": 1, "owner_key": "character:hero", "attribute": "craft",
            "unit": "tick", "lower_ticks": 0, "upper_ticks": 1000,
            "rate_ticks_per_minute": 5, "rate_scale": 10 ** 17,
            "direction": "increase"})


@pytest.mark.parametrize("scale", [1, 10, 1000, 10 ** 16])
def test_a_supported_rate_scale_is_accepted_at_load(scale):
    pkg = _package({
        "version": 1, "owner_key": "character:hero", "attribute": "craft",
        "unit": "tick", "lower_ticks": 0, "upper_ticks": 1000,
        "rate_ticks_per_minute": 5, "rate_scale": scale,
        "direction": "increase"})
    assert pkg.actions["practice"].reviewed_evolution.rate_scale == scale
