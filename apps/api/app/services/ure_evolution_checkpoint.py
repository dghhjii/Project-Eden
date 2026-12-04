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
# A duration is not an interval identity: two accepted turns may legitimately
# settle the same number of minutes. Version 2 entries therefore record the
# authoritative absolute interval (game-clock minutes) instead of "last minute
# count", so a repeated duration is accepted when the intervals are adjacent and
# a real overlap is still refused. Version 1 stays readable for old saves.
INTERVAL_VERSION = 2


def _read(state):
    """Read the carry table, failing closed on a *present but malformed* document.

    A missing/empty slot is legal legacy data and means "no carry". A payload
    that exists but cannot be parsed into the expected shape is corruption: the
    remainder it holds would otherwise be silently reset to zero and re-spent.
    Such a document raises ``ValueError`` so F3 rejects the whole turn instead of
    charging an interval twice.
    """
    raw = getattr(state, "ure_evolution_checkpoints_json", None)
    if not raw:
        return {}
    try:
        document = json.loads(raw)
    except (TypeError, ValueError) as error:
        raise ValueError("invalid evolution checkpoint document") from error
    if type(document) is not dict:
        raise ValueError("invalid evolution checkpoint document")
    entries = document.get(CARRY_KEY)
    if entries is None:
        return {}
    if type(entries) is not dict:
        raise ValueError("invalid evolution carry table")
    return entries


def _write(state, entries):
    raw = getattr(state, "ure_evolution_checkpoints_json", None)
    document = {}
    if raw:
        try:
            document = json.loads(raw)
        except (TypeError, ValueError) as error:
            # Never overwrite a corrupt document with a partial carry table: that
            # would erase an unknown amount of already-settled remainder.
            raise ValueError("invalid evolution checkpoint document") from error
        if type(document) is not dict:
            raise ValueError("invalid evolution checkpoint document")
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
        raise ValueError("invalid evolution carry entry")
    return carry, scale


def read_interval(state, owner, attribute):
    """Return the recorded absolute interval, or ``None`` for legacy entries.

    A version 1 entry records only ``last_minute`` (a duration witness). That
    value must never be reinterpreted as an absolute game-clock minute, so this
    returns ``None`` unless the entry is an explicit version 2 interval.
    """
    entry = _read(state).get(f"{owner}|{attribute}")
    if type(entry) is not dict or entry.get("interval_version") != INTERVAL_VERSION:
        return None
    start = entry.get("interval_start_minute")
    end = entry.get("interval_end_minute")
    if type(start) is not int or type(end) is not int or start < 0 or end < start:
        raise ValueError("invalid evolution interval metadata")
    return start, end


def store_carry(state, owner, attribute, carry, carry_scale, *, last_minute=None,
                interval=None):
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
    if interval is not None:
        if (type(interval) is not tuple or len(interval) != 2
                or any(type(item) is not int for item in interval)
                or interval[0] < 0 or interval[1] < interval[0]):
            raise ValueError("invalid evolution interval metadata")
        entry["interval_version"] = INTERVAL_VERSION
        entry["interval_start_minute"] = interval[0]
        entry["interval_end_minute"] = interval[1]
    elif last_minute is not None:
        # Legacy callers keep the duration witness; it is never an absolute time.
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


def reviewed_evolution_request(spec, *, current, minutes):
    """Build the typed U09 request for one reviewed evolution interval.

    ``spec`` is the reviewed ``EvolutionSpec``; the rate is
    ``rate_ticks_per_minute / rate_scale`` in the reviewed unit, so a fractional
    reviewed rate produces real carry instead of being rounded to whole ticks.
    The carry grid is the solver's own tick-rate denominator, never hardcoded.
    """
    from app.services.ure_evolution import EvolutionRequest, _tick_rate
    from app.services.ure_math import Quantity

    rate_scale = getattr(spec, "rate_scale", 1)
    rate = Quantity(spec.rate_ticks_per_minute, rate_scale, spec.unit)
    tick = _tick_rate(rate, Quantity(current, 1, spec.unit))
    return EvolutionRequest(
        f"{spec.attribute}:{spec.owner_key}",
        Quantity(current, 1, spec.unit),
        Quantity(spec.lower_ticks, 1, spec.unit),
        Quantity(spec.upper_ticks, 1, spec.unit),
        rate, spec.direction, minutes, 0, tick.scale, 1)


def _exact_carry_grid(request, current, carry, carry_scale):
    """Put the persisted remainder and the reviewed rate on one exact grid.

    The solver requires ``carry_scale`` to equal the tick-rate denominator of the
    request. Different reviewed rates for the same target can use different
    denominators, so the remainder has to be re-expressed before integration.
    The only lossless way to do that with powers of ten is to refine the *rate*
    onto the coarsest common grid: ``rate.mantissa / rate.scale`` is unchanged,
    while its tick denominator (rate scale over the current quantum) becomes a
    multiple of the old carry denominator. The remainder is then multiplied by an
    exact integer, never divided or truncated.

    Returns ``(rate, carry, tick_scale)``. If the required grid exceeds the U01
    fixed-point contract, this raises and the caller keeps the original state;
    a valid remainder is never silently reset to zero.
    """
    from app.services.ure_evolution import _tick_rate
    from app.services.ure_math import MAX_MANTISSA, MAX_SCALE, Quantity

    rate = request.rate_per_minute
    quantum = request.current.scale
    scaled_current = Quantity(current * quantum, quantum, rate.unit)
    target_scale = _tick_rate(rate, scaled_current).scale
    if carry_scale == target_scale:
        return rate, carry, target_scale
    grid = max(carry_scale, target_scale)
    required = max(rate.scale, grid * quantum)
    if required > MAX_SCALE:
        raise ValueError(
            f"evolution carry precision {carry_scale} exceeds the fixed-point "
            f"scale limit {MAX_SCALE}")
    if required % rate.scale:
        raise ValueError("evolution carry precision is not representable")
    factor = required // rate.scale
    mantissa = rate.mantissa * factor
    if mantissa > MAX_MANTISSA:
        raise ValueError(
            f"evolution rate {rate.mantissa}/{rate.scale} exceeds the mantissa "
            f"limit {MAX_MANTISSA} when refined to {required}")
    refined = Quantity(mantissa, required, rate.unit)
    tick_scale = _tick_rate(refined, scaled_current).scale
    if tick_scale % carry_scale or tick_scale < carry_scale:
        raise ValueError("evolution carry precision is not representable")
    return refined, carry * (tick_scale // carry_scale), tick_scale


def apply_chunk(state, owner, attribute, request, *, settle,
                interval_start_minute=None):
    """Settle one chunk against the persisted carry, then store the new one.

    ``settle`` is the reviewed ``settle_evolution`` function, so this helper does
    not reimplement any arithmetic.

    ``interval_start_minute`` is the authoritative absolute game-clock minute at
    which this chunk begins. It is optional so every existing caller keeps the
    legacy duration-witness behaviour. When supplied, the interval is identified
    by its absolute position instead of by its length: an adjacent interval of
    the same length is accepted, an overlapping or stale one is refused, and the
    recorded end is derived from the minutes the solver actually used.

    There is exactly one interval identity per ``owner|attribute`` and no
    continuation mode: a settlement that would reuse any already integrated
    minute of the same target is refused. Two stages that evolve the same target
    over one shared window therefore fail closed instead of double-crediting it.
    """
    if interval_start_minute is not None:
        if type(interval_start_minute) is not int or interval_start_minute < 0:
            raise ValueError("invalid evolution interval start")
        previous = read_interval(state, owner, attribute)
        if previous is not None and interval_start_minute < previous[1]:
            # Equal durations at adjacent positions are fine; reusing a booked
            # minute is not, whether it is an exact replay or a partial overlap.
            if interval_start_minute == previous[0]:
                raise ValueError("evolution interval already settled")
            raise ValueError("evolution interval overlaps an accepted interval")
    else:
        previous = None

    carry, carry_scale = read_carry(state, owner, attribute)
    current = state.entity_attributes.get(owner, {}).get(attribute)
    if type(current) is not int:
        raise ValueError("evolution target attribute missing")

    from app.services.ure_evolution import EvolutionRequest
    from app.services.ure_math import Quantity

    rate, carry, carry_scale = _exact_carry_grid(
        request, current, carry, carry_scale)
    if carry >= carry_scale:
        raise ValueError("invalid evolution carry for its precision grid")

    # Rebind current onto the request's own quantum so the bounds stay
    # comparable; the solver requires identical scale for value and bounds.
    quantum = request.current.scale
    rebound = EvolutionRequest(
        request.activity_key,
        Quantity(current * quantum, quantum, request.current.unit),
        request.lower, request.upper,
        rate, request.direction, request.requested_minutes,
        carry, carry_scale, request.formula_version)

    if interval_start_minute is None:
        last = _read(state).get(f"{owner}|{attribute}", {}).get("last_minute")
        if type(last) is int and request.requested_minutes and last >= request.requested_minutes:
            raise ValueError("evolution interval already settled")

    settlement = settle(None, state, rebound, owner=owner, attribute=attribute)
    result = settlement.result
    candidate = settlement.candidate_state
    if interval_start_minute is None:
        store_carry(candidate, owner, attribute, result.carry, result.carry_scale,
                    last_minute=result.minutes)
    elif result.minutes > 0:
        # Only an interval that actually used time advances the witness; a
        # zero-minute chunk must not consume an interval identity.
        store_carry(candidate, owner, attribute, result.carry, result.carry_scale,
                    interval=(interval_start_minute,
                              interval_start_minute + result.minutes))
    before = current
    after = candidate.entity_attributes[owner][attribute]
    return candidate, SettledInterval(
        owner, attribute, before, after, result.minutes,
        result.carry, result.carry_scale)
