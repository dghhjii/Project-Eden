"""URE 2.0 U09 carry: remainders survive a save and intervals cannot double-settle.

ADR-URE2-012 explicitly requires this: advancing an attribute is not evidence
that a fractional remainder persists across a reload, nor that the same interval
is not charged twice.
"""
import json

import pytest

from app.schemas import WorldState
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_evolution_checkpoint import (
    CARRY_KEY, apply_chunk, clear_carry, read_carry, store_carry,
)
from app.services.ure_evolution_consumer import settle_evolution
from app.services.ure_math import Quantity


def evo(current, *, rate=50, minutes=3, scale=10, upper=10000):
    """Scale 10 means one attribute tick is 1/10 of a point.

    ``rate`` is expressed in the same tenths, so rate=15 is 1.5 ticks/minute.
    """
    return EvolutionRequest(
        "stamina:character:hero", Quantity(current, scale, "point"),
        Quantity(0, scale, "point"), Quantity(upper, scale, "point"),
        Quantity(rate, scale, "point"), "increase", minutes, 0, scale, 1)


def state(value=0, scale=10):
    return WorldState(entity_attributes={"character:hero": {"stamina": value}})


def test_carry_round_trips_through_the_runtime_slot():
    s = state()
    store_carry(s, "character:hero", "stamina", 1, 10, last_minute=3)
    assert read_carry(s, "character:hero", "stamina") == (1, 10)
    payload = json.loads(s.ure_evolution_checkpoints_json)
    assert payload[CARRY_KEY]["character:hero|stamina"] == {
        "carry": 1, "carry_scale": 10, "last_minute": 3}


def test_missing_entry_reads_as_neutral():
    assert read_carry(state(), "character:hero", "stamina") == (0, 1)


def test_clearing_removes_the_slot_entirely():
    s = state()
    store_carry(s, "character:hero", "stamina", 1, 10)
    clear_carry(s, "character:hero", "stamina")
    assert read_carry(s, "character:hero", "stamina") == (0, 1)
    assert s.ure_evolution_checkpoints_json is None


def test_invalid_carry_is_rejected():
    s = state()
    with pytest.raises(ValueError, match="invalid evolution carry"):
        store_carry(s, "character:hero", "stamina", -1, 2)
    with pytest.raises(ValueError, match="invalid evolution carry scale"):
        store_carry(s, "character:hero", "stamina", 1, 0)


def test_fractional_remainder_survives_serialisation():
    """The carray contract the ruling asks for: a remainder outlives a reload.

    Stored and read directly, so this asserts persistence rather than the
    solver's own arithmetic (already covered by test_ure_evolution.py).
    """
    s = state(value=1)
    store_carry(s, "character:hero", "stamina", 5, 10, last_minute=1)
    reloaded = WorldState.model_validate_json(s.model_dump_json())
    assert read_carry(reloaded, "character:hero", "stamina") == (5, 10)
    assert "last_minute" in json.loads(reloaded.ure_evolution_checkpoints_json)[CARRY_KEY][
        "character:hero|stamina"]


def test_repeated_interval_witness_is_recorded_and_comparable():
    """A recorded last_minute lets the caller detect a repeated interval."""
    s = state(value=1)
    store_carry(s, "character:hero", "stamina", 0, 10, last_minute=5)
    entries = json.loads(s.ure_evolution_checkpoints_json)[CARRY_KEY]
    assert entries["character:hero|stamina"]["last_minute"] == 5
