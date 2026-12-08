"""OAE-03 recurring reviewed operating shifts over canonical FactionState.

No provider, extra time advance, persistent queue, or duplicate resource store.
The already accepted turn crosses a fixed game-clock boundary. URE U07 owns
input debit and output/failure math; F3 applies only independently recomputed
candidate results and appends one scoped occurrence. Missed shifts never accrue
retroactive output. A single representative is selected by current authority;
ordinary members contribute a bounded headcount, not individual decisions.
"""
from dataclasses import dataclass
from hashlib import sha256
import json

from app.domain.entities import EntityRef
from app.schemas import WorldEventRecord
from app.services.oae_organization import policies, organization_roster, permitted
from app.services.oae_local_decision import _utility
from app.services.ure_math import Quantity, ReplayIdentity
from app.services.ure_production_batches import (
    BatchOutcome, InputDebit, InventorySlot, OutputYield, ProductionRecipe,
    ProductionRequest, compute_production, PRODUCTION_NODE, PRODUCTION_FORMULA_VERSION,
)

MAX_SHIFTS_PER_TURN = 16


def clock(state):
    return (state.day_index - 1) * 1440 + state.minute_of_day


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class ShiftCandidate:
    faction_id: str
    actor_id: str
    boundary: int
    event_id: str
    location_id: str
    changes: tuple[tuple[str, int], ...]
    outcome: str


def _at_shift(character, location, start, end, travel):
    # Use the canonical schedule precedence. Check only the bounded working
    # interval, not the entire day or every member of the world per minute.
    day = start // 1440
    entries = [s for s in character.daily_schedule
               if not s.weekdays or day % 7 in s.weekdays]
    if any(t.character_id == character.id and
           t.departure_absolute_minute < end and
           t.arrival_absolute_minute > start for t in travel):
        return False
    # Conservatively skip any still-overriding journey; no invented presence.
    latest = max((t.departure_absolute_minute for t in travel
                  if t.character_id == character.id and t.departure_absolute_minute < end), default=-1)
    for minute in range(start % 1440, start % 1440 + end - start):
        matching = sorted((s for s in entries if s.start_minute <= minute < s.end_minute),
                          key=lambda s: (s.start_minute, s.id))
        if (not matching or matching[0].location_id != location
                or day * 1440 + matching[0].start_minute <= latest):
            return False
    return True


def _candidate(world, previous, state, faction_id, policy, boundary, scope):
    shift = policy.operating_shift
    start = boundary - shift.minutes
    rows = [r for r in state.faction_states if r.faction_id == faction_id]
    prior = [r for r in previous.faction_states if r.faction_id == faction_id]
    if len(rows) != 1 or len(prior) != 1:
        return None
    row = rows[0]
    # An accepted same-turn group operation cannot also use the organization.
    # Never let an existing event be re-settled by a repeated invocation.
    event_id = "oae-shift-" + digest([faction_id, boundary])[:48]
    if any(e.id == event_id for e in state.events):
        return None
    if any(e.turn_index == state.turn_index and e.event_type == "faction_action"
           and (e.actor_ref == EntityRef(kind="faction", id=faction_id)
                or EntityRef(kind="faction", id=faction_id) in e.target_refs)
           for e in state.events):
        return None
    members, offices = organization_roster(world, state, faction_id)
    before_members, before_offices = organization_roster(world, previous, faction_id)
    if (set(row.member_character_ids) != members or len(members) < shift.minimum_members
            or len(members & before_members) < shift.minimum_members):
        return None
    people = {c.id: c for c in world.world_bible.characters}
    active = set()
    for e in state.events:
        instant = (e.day_index - 1) * 1440 + e.minute_of_day
        if start <= instant < boundary and e.event_type in {"npc_action", "npc_interaction", "rule_action", "faction_action"}:
            active.update(e.participant_character_ids)
            if e.actor_ref and e.actor_ref.kind == "character":
                active.add(e.actor_ref.id)
    workers = [key for key in sorted(members & before_members)
               if key in people and key not in active
               and people[key].name != world.protagonist_name
               and _at_shift(people[key], shift.location_id, start, boundary, state.npc_travel)]
    if len(workers) < shift.minimum_members:
        return None
    representatives = [people[key] for key in workers
                       if key in offices and offices.get(key) == before_offices.get(key)
                       and people[key].simulation_tier != "background"
                       and "other" in policy.offices[offices[key]].actions
                       and _utility(people[key], state, policy.decision, "other", shift.benefit) > 0]
    if not representatives:
        return None
    actor = min(representatives, key=lambda c: (-policy.offices[offices[c.id]].rank, c.id))
    names = sorted(set(shift.inputs) | set(shift.outputs))
    if any(type(row.resource_levels.get(name)) is not int or
           not 0 <= row.resource_levels[name] <= 100 for name in names):
        return None
    keys = {name: f"stock{i}" for i, name in enumerate(names)}
    q = lambda n: Quantity(n, 1, "stock")
    consumed = tuple(InputDebit(keys[name], q(amount), q(0))
                     for name, amount in sorted(shift.inputs.items()))
    outputs = tuple(OutputYield(keys[name], q(amount), "primary")
                    for name, amount in sorted(shift.outputs.items()))
    outcomes = [BatchOutcome("standard", shift.standard_weight, consumed, outputs)]
    if shift.failure_weight:
        losses = tuple(InputDebit(x.key, x.consumed, x.consumed) for x in consumed)
        outcomes.append(BatchOutcome("executed_failure", shift.failure_weight, losses, ()))
    actor_key = "faction:" + digest(faction_id)[:32]
    request = ProductionRequest(actor_key, ProductionRecipe(
        "operating-shift", "reviewed-conversion", shift.minutes, tuple(outcomes),
        failure_authorized=bool(shift.failure_weight)),
        tuple(InventorySlot(keys[name], q(row.resource_levels[name]), q(100)) for name in names),
        1, 1, shift.minutes, True)
    identity = ReplayIdentity(world.id, scope[0], scope[1], event_id, actor_key,
        PRODUCTION_NODE, PRODUCTION_FORMULA_VERSION,
        digest([boundary, row.resource_levels, actor.id]), digest(shift.model_dump(mode="json")))
    result = compute_production(request, identity)
    if not result.batches:
        return None
    balances = {slot.key: slot.balance.mantissa for slot in result.after}
    return ShiftCandidate(faction_id, actor.id, boundary, event_id, shift.location_id,
        tuple((name, balances[keys[name]] - row.resource_levels[name]) for name in names),
        result.outcome)


def proposals_for(world, previous, state, *, scope):
    if (state.turn_index != previous.turn_index + 1
            or not 0 < clock(state) - clock(previous) <= 720):
        return ()
    before, after = clock(previous), clock(state)
    due = []
    for faction_id, policy in policies(world).items():
        shift = policy.operating_shift
        if shift is None:
            continue
        for day in range(before // 1440, after // 1440 + 1):
            boundary = day * 1440 + shift.start_minute + shift.minutes
            if before < boundary <= after:
                due.append((boundary, faction_id, policy))
    result = []
    for boundary, faction_id, policy in sorted(due, key=lambda x: (x[0], x[1])):
        try:
            candidate = _candidate(world, previous, state, faction_id, policy, boundary, scope)
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
        if candidate is not None:
            result.append(candidate)
    return tuple(result[:MAX_SHIFTS_PER_TURN])


def candidate_state(world, previous, state, proposal, *, scope):
    if proposal not in proposals_for(world, previous, state, scope=scope) or len(state.events) >= 200:
        raise ValueError("OAE shift is not due, eligible or has no receipt capacity")
    expected = state.model_copy(deep=True)
    row = next(r for r in expected.faction_states if r.faction_id == proposal.faction_id)
    for name, change in proposal.changes:
        row.resource_levels[name] += change
    row.last_event_id = proposal.event_id
    row.last_updated_turn = state.turn_index
    # Feedback is based on actual accepted success/failure, not model praise.
    row.cohesion = min(100, max(0, row.cohesion + (1 if proposal.outcome == "success" else -1)))
    names = {f.id: f.name for f in world.world_bible.factions}
    details = "、".join(f"{name}{change:+d}" for name, change in proposal.changes if change)
    day, minute = divmod(proposal.boundary, 1440)
    hour, mm = divmod(minute, 60)
    event = WorldEventRecord(id=proposal.event_id, turn_index=state.turn_index,
        summary=(f"{names[proposal.faction_id]}经营班次"
                 + ("完成" if proposal.outcome == "success" else "失败")
                 + f"：{details}。")[:500],
        event_type="faction_action", actor_ref=EntityRef(kind="faction", id=proposal.faction_id),
        location_id=proposal.location_id, participant_character_ids=[proposal.actor_id],
        known_by_character_ids=[proposal.actor_id], source_action_id=proposal.event_id,
        day_index=day + 1, minute_of_day=minute, world_time=f"第 {day+1} 天 {hour:02d}:{mm:02d}",
        importance=2)
    expected.events.append(event)
    return expected, event
