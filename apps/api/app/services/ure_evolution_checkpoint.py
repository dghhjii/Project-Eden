"""URE 2.0 U09 carry persistence: chunked evolution integrates across saves.

ADR-URE2-012 names this as an explicit gap: advancing an attribute and clamping
to a bound does not prove that a fractional remainder survives a save/reload, nor
that the same interval is not settled twice.

The carry is stored in the existing WorldState runtime slot rather than a new
schema field, because the ruling forbids a WorldState version bump. The slot is a
bounded JSON document keyed by owner+attribute, so two different evolutions
cannot collide.
"""
from __future__ import annotations

from dataclasses import dataclass
import json

from app.schemas import WorldState

CARRY_KEY = "ure:evolution:carry"
MAX_ENTRIES = 64


def _read(state):
    raw = getattr(state, "ure_evolution_checkpoints_json", None)
    if not raw:
        return {}
    try:
        document = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if type(document) is not dict:
        return {}
    entries = document.get(CARRY_KEY)
    return entries if type(entries) is dict else {}


def _write(state, entries):
    raw = getattr(state, "ure_evolution_checkpoints_json", None)
    document = {}
    if raw:
        try:
            document = json.loads(raw)
        except (TypeError, ValueError):
            document = {}
        if type(document) is not dict:
            document = {}
    if entries:
        document[CARRY_KEY] = entries
    else:
        document.pop(CARRY_KEY, None)
    payload = json.dumps(document, sort_keys=True, separators=(",", ":"))
    state.ure_evolution_checkpoints_json = payload if document else None


def read_carry(state, owner, attribute):
    """Return the retained (carry, carry_scale) for one evolution target."""
    entries = _read(state)
    entry = entries.get(f"{owner}|{attribute}")
    if type(entry) is not dict:
        return 0, 1
    carry = entry.get("carry")
    scale = entry.get("carry_scale")
    if type(carry) is not int or type(scale) is not int or scale < 1:
        return 0, 1
    return carry, scale


def store_carry(state, owner, attribute, carry, carry_scale, *, last_minute=None):
    """Persist the remainder so a later chunk integrates from the same fraction."""
    if type(carry) is not int or carry < 0:
        raise ValueError("invalid evolution carry")
    if type(carry_scale) is not int or carry_scale < 1:
        raise ValueError("invalid evolution carry scale")
    entries = _read(state)
    key = f"{owner}|{attribute}"
    if key not in entries and len(entries) >= MAX_ENTRIES:
        raise ValueError("evolution carry table is full")
    entry = {"carry": carry, "carry_scale": carry_scale}
    if last_minute is not None:
        if type(last_minute) is not int or last_minute < 0:
            raise ValueError("invalid evolution minute witness")
        entry["last_minute"] = last_minute
    entries[key] = entry
    _write(state, entries)


def clear_carry(state, owner, attribute):
    entries = _read(state)
    entries.pop(f"{owner}|{attribute}", None)
    _write(state, entries)


@dataclass(frozen=True)
class SettledInterval:
    """One legal evolution chunk and its exact retained remainder."""

    owner: str
    attribute: str
    before: int
    after: int
    minutes: int
    carry: int
    carry_scale: int


def apply_chunk(state, owner, attribute, request, *, settle):
    """Settle one chunk against the persisted carry, then store the new one.

    ``settle`` is the reviewed ``settle_evolution`` function, so this helper does
    not reimplement any arithmetic. A repeated interval for the same target is
    rejected by comparing the recorded last minute.
    """
    carry, carry_scale = read_carry(state, owner, attribute)
    current = state.entity_attributes.get(owner, {}).get(attribute)
    if type(current) is not int:
        raise ValueError("evolution target attribute missing")

    from app.services.ure_evolution import EvolutionRequest
    from app.services.ure_math import Quantity

    # The solver requires carry_scale to equal the *tick* rate scale, which is
    # the reduced grid of rate/current, not the raw request scale.
    from app.services.ure_evolution import _tick_rate
    target_scale = _tick_rate(
        request.rate_per_minute,
        Quantity(current * request.current.scale, request.current.scale,
                 request.current.unit)).scale
    if carry_scale != target_scale:
        if carry_scale and target_scale % carry_scale == 0:
            carry = carry * (target_scale // carry_scale)
        carry_scale = target_scale
    if carry >= carry_scale:
        carry = 0

    # Rebind current onto the request's own quantum so the bounds stay
    # comparable; the solver requires identical scale for value and bounds.
    quantum = request.current.scale
    rebound = EvolutionRequest(
        request.activity_key,
        Quantity(current * quantum, quantum, request.current.unit),
        request.lower, request.upper,
        request.rate_per_minute, request.direction, request.requested_minutes,
        carry, carry_scale, request.formula_version)

    last = _read(state).get(f"{owner}|{attribute}", {}).get("last_minute")
    if type(last) is int and request.requested_minutes and last >= request.requested_minutes:
        raise ValueError("evolution interval already settled")

    settlement = settle(None, state, rebound, owner=owner, attribute=attribute)
    result = settlement.result
    candidate = settlement.candidate_state
    store_carry(candidate, owner, attribute, result.carry, result.carry_scale,
                last_minute=result.minutes)
    before = current
    after = candidate.entity_attributes[owner][attribute]
    return candidate, SettledInterval(
        owner, attribute, before, after, result.minutes,
        result.carry, result.carry_scale)
