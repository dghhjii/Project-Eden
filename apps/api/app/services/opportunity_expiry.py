"""F3-derived shared expiry from the existing accepted clock; not a model action."""
from app.domain.entities import ComponentInstance
from app.schemas import WorldEventRecord
from app.services.opportunity_rules import (
    CONFIG, STATE, MAX_DEFINITIONS, SYSTEM, CompetitiveOpportunityConfig,
    ExpiredOpportunityRecord, clock, config_for, definitions, event_id,
    expiry_event_id, expiry_summary, expired_turn, is_active, opening_audience,
    player_declined_turn, read_record,
)
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION, STORY_THREAD_SCHEMA_VERSION


def crossing_candidate(world, previous, after):
    """Return one detached terminal candidate and its exact occurrence, or none.

    Require the actual prior opening retained in both snapshots. Never infer an
    expiry from the clock of an already expired restored slot.
    """
    if (not STORY_THREAD_SCHEMA_VERSION <= previous.schema_version <= CURRENT_WORLD_STATE_SCHEMA_VERSION
            or not STORY_THREAD_SCHEMA_VERSION <= after.schema_version <= CURRENT_WORLD_STATE_SCHEMA_VERSION
            or after.turn_index != previous.turn_index + 1
            or not 0 < clock(after) - clock(previous) <= 720
            or not 1 <= len(definitions(world)) <= MAX_DEFINITIONS
            or not any(e.components[CONFIG].schema_version in {3, 4} for e in definitions(world))):
        return None
    try:
        active = []
        for item in definitions(world):
            _, spec, _ = config_for(world, item.ref.id)
            before = read_record(world, previous, item.ref.id, spec)
            if before is not None and is_active(before, previous):
                active.append((item, spec, before))
        if len(active) != 1:
            return None
        entity, spec, before = active[0]
        key = entity.ref.id
        if (not isinstance(spec, CompetitiveOpportunityConfig) or spec.mode != "optional"
                or not clock(previous) < before.deadline_minute <= clock(after)):
            return None
        current = read_record(world, after, key, spec)
        if current != before:
            return None
        _, _, rule = config_for(world, key)
        opening_id = event_id(key, before.opened_turn)
        old_open = [e for e in previous.events if e.id == opening_id]
        new_open = [e for e in after.events if e.id == opening_id]
        if (len(old_open) != 1 or new_open != old_open
                or old_open[0].summary != f"现在可以选择：{rule.label}。"):
            return None
        occurrence = expiry_event_id(key, after.turn_index)
        if len(occurrence) > 96 or any(e.id == occurrence for e in after.events):
            return None
        from app.services.state_transition import _format_world_time
        day, minute = divmod(before.deadline_minute, 1440)
        audience = opening_audience(world, spec)
        record = ExpiredOpportunityRecord(
            opened_turn=before.opened_turn, opened_minute=before.opened_minute,
            deadline_minute=before.deadline_minute, expired_turn=after.turn_index,
            crossed_from_minute=clock(previous), crossed_to_minute=clock(after),
            player_declined_turn=player_declined_turn(before),
        )
        candidate = after.model_copy(deep=True)
        stored = next(e for e in candidate.entity_states if e.ref == entity.ref)
        stored.components[STATE] = ComponentInstance(type_id=STATE, schema_version=5,
                                                      data=record.model_dump(mode="json"))
        event = WorldEventRecord(
            id=occurrence, turn_index=after.turn_index, event_type="story_event",
            summary=expiry_summary(entity), location_id=spec.location_id,
            known_by_character_ids=audience, participant_character_ids=[],
            caused_by_event_ids=[opening_id], importance=2, day_index=day+1,
            minute_of_day=minute, world_time=_format_world_time(day+1, minute),
            actor_ref=SYSTEM, target_refs=[entity.ref], source_action_id=occurrence,
        )
        candidate.events.append(event)
        return candidate, event.id
    except (ValueError, TypeError, KeyError, StopIteration):
        return None


def confirmed_expiry(world, previous, primary, final, accepted_events):
    """Consume exact invocation-local F3 occurrence, never replay old history."""
    if (final.turn_index != previous.turn_index + 1 or primary.turn_index != final.turn_index
            or clock(final) != clock(primary)):
        return None
    fresh = []
    for item in definitions(world):
        try:
            _, spec, _ = config_for(world, item.ref.id)
            if not isinstance(spec, CompetitiveOpportunityConfig):
                continue
            record = read_record(world, final, item.ref.id, spec)
            if record is None or expired_turn(record) != final.turn_index:
                continue
            fresh.append((item, spec, record))
        except (ValueError, TypeError, KeyError):
            continue
    if len(fresh) != 1 or len(accepted_events) != 1:
        return None
    item, spec, record = fresh[0]
    key = item.ref.id
    try:
        before = read_record(world, previous, key, spec)
        primary_record = read_record(world, primary, key, spec)
        if (before is None or not is_active(before, previous) or primary_record != record
                or (before.opened_turn, before.opened_minute, before.deadline_minute, player_declined_turn(before))
                != (record.opened_turn, record.opened_minute, record.deadline_minute, player_declined_turn(record))
                or record.crossed_from_minute != clock(previous) or record.crossed_to_minute != clock(primary)):
            return None
        source = event_id(key, before.opened_turn)
        opening = [e for e in previous.events if e.id == source]
        _, _, rule = config_for(world, key)
        if len(opening) != 1 or opening[0].summary != f"现在可以选择：{rule.label}。":
            return None
        for snapshot in (primary, final):
            retained = [e for e in snapshot.events if e.id == source]
            if retained and retained != opening:
                return None
        occurrence = expiry_event_id(key, final.turn_index)
        rows = [e for e in final.events if e.id == occurrence]
        primary_rows = [e for e in primary.events if e.id == occurrence]
        if (len(rows) != 1 or rows != primary_rows or rows[0].model_dump_json() != accepted_events[0]
                or any(e.id == occurrence for e in previous.events)):
            return None
        return rows[0]
    except (ValueError, TypeError, KeyError):
        return None
