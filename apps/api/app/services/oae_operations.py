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
PAUSE_PREFIX = 'eden.oae.pause.'


def pause_key(faction_id):
    return PAUSE_PREFIX + digest(faction_id)[:40]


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
    if previous.flags.get(pause_key(faction_id)) == "paused" or state.flags.get(pause_key(faction_id)) == "paused":
        return None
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
        # A preceding OAE receipt at its ending boundary still owns its work
        # interval; prevent one member serving two overlapping organizations.
        if e.id.startswith("oae-shift-") and e.actor_ref and e.actor_ref.kind == "faction":
            other = policies(world).get(e.actor_ref.id)
            if other and other.operating_shift and instant > start and instant - other.operating_shift.minutes < boundary:
                active.update(e.participant_character_ids)
        if start <= instant < boundary and e.event_type in {"npc_action", "npc_interaction", "rule_action", "faction_action"}:
            active.update(e.participant_character_ids)
            if e.actor_ref and e.actor_ref.kind == "character":
                active.add(e.actor_ref.id)
    from app.services.npl3_life import dead_ids
    unavailable=dead_ids(world,previous)|dead_ids(world,state)
    workers = [key for key in sorted(members & before_members)
               if key in people and key not in active and key not in unavailable
               and people[key].name != world.protagonist_name
               and _at_shift(people[key], shift.location_id, start, boundary, state.npc_travel)]
    if len(workers) < shift.minimum_members:
        return None
    from app.services.oae2_authority import operation_allowed
    representatives = [people[key] for key in workers
                       if key in offices and offices.get(key) == before_offices.get(key)
                       and people[key].simulation_tier != "background"
                       and "other" in policy.offices[offices[key]].actions
                       and operation_allowed(world,state,faction_id,key,"other",debits=shift.inputs)
                       and operation_allowed(world,previous,faction_id,key,"other",debits=shift.inputs)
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
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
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
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    if proposal not in proposals_for(world, previous, state, scope=scope):
        raise ValueError("OAE shift is not due or eligible")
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
    # Only a physically present player with actual management authority
    # receives an immediate report; otherwise the receipt remains private.
    audience = [proposal.actor_id]
    players = [c.id for c in world.world_bible.characters if c.name == world.protagonist_name]
    if (len(players) == 1 and state.current_location_id == proposal.location_id
            and clock(state) == proposal.boundary
            and permitted(world, state, proposal.faction_id, players[0], "internal_reform")):
        audience.append(players[0])
    event = WorldEventRecord(id=proposal.event_id, turn_index=state.turn_index,
        summary=(f"{names[proposal.faction_id]}经营班次"
                 + ("完成" if proposal.outcome == "success" else "失败")
                 + f"：{details}。")[:500],
        event_type="faction_action", actor_ref=EntityRef(kind="faction", id=proposal.faction_id),
        location_id=proposal.location_id, participant_character_ids=[proposal.actor_id],
        known_by_character_ids=audience, source_action_id=proposal.event_id,
        day_index=day + 1, minute_of_day=minute, world_time=f"第 {day+1} 天 {hour:02d}:{mm:02d}",
        importance=2)
    append_receipt(expected, event)
    return expected, event


def append_receipt(state, event):
    """Reuse F3 reference pruning, never evict a current-turn accepted fact.
    A saturated history may discard an old unpinned event to make room; this
    prevents recurring production from permanently stopping at 200 events.
    """
    from app.services.state_transition import MAX_WORLD_EVENTS, _prune_retained_evidence
    from app.services.npl_constraints_scheduling import retained_n10_fire_ids
    if len(state.events) >= MAX_WORLD_EVENTS:
        pinned = set(retained_n10_fire_ids(state))
        pinned.update(e.id for e in state.events if e.turn_index >= state.turn_index)
        pinned.update(key for e in state.events if e.turn_index >= state.turn_index for key in e.caused_by_event_ids)
        pinned.update(event.caused_by_event_ids)
        pinned.update(p.last_event_id for p in state.npc_plans if p.status in {"active", "paused"})
        pinned.update(step.last_event_id for p in state.npc_plans if p.status in {"active", "paused"} for step in p.steps)
        old = next((e for e in state.events if e.id not in pinned), None)
        if old is None:
            raise ValueError("OAE receipt capacity exhausted")
        state.events = [e for e in state.events if e.id != old.id]
        for e in state.events:
            e.caused_by_event_ids = [key for key in e.caused_by_event_ids if key != old.id]
        _prune_retained_evidence(state, {e.id for e in state.events} | {event.id})
    state.events.append(event)


def apply_due(world, previous, state, *, scope):
    from app.services.state_transition import StateTransitionService
    for proposal in proposals_for(world, previous, state, scope=scope):
        updated, occurrence = StateTransitionService.apply_oae_operating_shift(
            world, previous, state, proposal, scope=scope)
        if occurrence is not None:
            state = updated
    return state
