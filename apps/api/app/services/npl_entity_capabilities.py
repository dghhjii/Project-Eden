"""N02 finite reviewed extension-item lifecycle, using the existing entity catalog.

Definitions are authored before play. Runtime cannot create a new definition,
change a character's motives, grant assets, or delete historical identities.
"""
from hashlib import sha256
from typing import Literal
from pydantic import StrictStr, Field
from app.domain.entities import DomainModel, EntityRef, EntityState, ComponentInstance
from app.domain.actions import ActionRequest, ActionProposal, EntityLifecyclePayload
from app.schemas import WorldEventRecord
from app.services import opportunity_rules as op

CONFIG = "eden_npl_item_lifecycle"
STATE = "eden_npl_item_lifecycle_state"
OPERATIONS = ("introduce", "state_change", "depart")


class ItemLifecycleConfig(DomainModel):
    mode: Literal["optional", "no_intervention"]
    location_id: StrictStr = Field(min_length=1, max_length=64)
    source_event_id: StrictStr = Field(min_length=1, max_length=96)
    changed_event_id: StrictStr = Field(min_length=1, max_length=96)
    departure_event_id: StrictStr = Field(min_length=1, max_length=96)
    not_before_turn: int = Field(ge=1, strict=True)


def definitions(world):
    return tuple(e for e in world.world_bible.entities if CONFIG in e.components)


def config_for(world, key):
    entries = [e for e in definitions(world) if e.ref.id == key]
    if len(entries) != 1:
        raise ValueError("unique authored lifecycle definition required")
    entity = entries[0]
    if (entity.ref.kind != "item" or entity.attribute_schema
            or set(entity.components) != {CONFIG}
            or not entity.provenance.note.strip()
            or entity.provenance.source_kind != "creative_addition"
            or entity.components[CONFIG].schema_version != 1):
        raise ValueError("only bounded reviewed ordinary items supported")
    spec = ItemLifecycleConfig.model_validate(entity.components[CONFIG].data)
    if len({spec.source_event_id, spec.changed_event_id, spec.departure_event_id}) != 3:
        raise ValueError("distinct causal sources required")
    if sum(x.id == spec.location_id for x in world.world_bible.locations) != 1:
        raise ValueError("unknown lifecycle location")
    digest = sha256(entity.model_dump_json().encode("utf-8")).hexdigest()
    return entity, spec, digest


def _identity(key, operation):
    return "npl-item-" + sha256(f"{key}:{operation}".encode()).hexdigest()[:48]


def _record(world, state, key):
    entity, spec, digest = config_for(world, key)
    rows = [row for row in state.entity_states if row.ref == entity.ref]
    if not rows:
        return None
    if len(rows) != 1:
        raise ValueError("duplicate lifecycle record")
    row = rows[0]
    component = row.components.get(STATE)
    if (row.attributes or set(row.components) != {STATE} or component is None
            or component.schema_version != 1
            or row.location_ref != EntityRef(kind="location", id=spec.location_id)):
        raise ValueError("invalid lifecycle record")
    data = component.data
    if (set(data) != {"phase", "config_digest", "accepted_turn"}
            or data["phase"] not in OPERATIONS or data["config_digest"] != digest
            or type(data["accepted_turn"]) is not int
            or not 1 <= data["accepted_turn"] <= state.turn_index):
        raise ValueError("invalid lifecycle chronology")
    return row


def available(world, state, key):
    """Actual action-target availability; departed items retain identity, not presence."""
    row = _record(world, state, key)
    return row is not None and row.components[STATE].data["phase"] != "depart"


def visible_items(world, state):
    """Actual scoped read consumer. Unintroduced and departed items never appear."""
    result = []
    if len(definitions(world)) > 8:
        return ()
    for entity in definitions(world):
        _, spec, _ = config_for(world, entity.ref.id)
        if spec.location_id == state.current_location_id and available(world, state, entity.ref.id):
            result.append(entity.ref)
    return tuple(sorted(result, key=lambda ref: ref.storage_key))


def validate_lifecycle_snapshot(world, state):
    """Saved/API restoration must not silently repair forged lifecycle records."""
    if len(definitions(world)) > 8:
        raise ValueError("too many lifecycle definitions")
    for entity in definitions(world):
        row = _record(world, state, entity.ref.id)
        if row is None:
            if any(event.id in {_identity(entity.ref.id, operation) for operation in OPERATIONS}
                   for event in state.events):
                raise ValueError("lifecycle receipt without durable entity record")
            continue
        phase = row.components[STATE].data["phase"]
        # Retention may prune older event receipts. The durable record remains
        # authoritative: never resurrect a departed item because an event fell
        # out of the bounded history. Validate each receipt still retained.
        present = {event.id: event for event in state.events}
        path = OPERATIONS[:OPERATIONS.index(phase) + 1]
        for operation in path:
            occurrence = _identity(entity.ref.id, operation)
            event = present.get(occurrence)
            if event is not None and (event.target_refs != [entity.ref]
                    or event.source_action_id != occurrence
                    or event.turn_index > row.components[STATE].data["accepted_turn"]):
                raise ValueError("lifecycle retained evidence mismatch")
        for operation in OPERATIONS[len(path):]:
            if _identity(entity.ref.id, operation) in present:
                raise ValueError("lifecycle event without accepted state advancement")


def validate_lifecycle_definitions(world):
    """Review gate; model cannot invent identities or free-form attributes."""
    entries = definitions(world)
    if len(entries) > 8:
        raise ValueError("too many lifecycle entities")
    event_ids = []
    for entity in entries:
        _, spec, _ = config_for(world, entity.ref.id)
        event_ids.extend((spec.source_event_id, spec.changed_event_id, spec.departure_event_id))
    if len(set(event_ids)) != len(event_ids):
        raise ValueError("shared lifecycle evidence ids are not allowed")



def capacity_available(world, state):
    """Use existing F7 shared intervention capacity, including damaged records."""
    from app.services import external_resource_grant as grant
    if grant.blocks_opportunity_opening(world, state):
        return False
    try:
        for entry in op.definitions(world):
            _, spec, _ = op.config_for(world, entry.ref.id)
            record = op.read_record(world, state, entry.ref.id, spec)
            if record is not None and (
                op.is_active(record, state)
                or (op.clock(state) - record.opened_minute) < grant.COOLDOWN_MINUTES
            ):
                return False
    except (ValueError, TypeError, KeyError):
        return False
    # Item effects use the same single-intervention turn, not an extra budget.
    return not any(event.turn_index == state.turn_index
                   and event.id.startswith("npl-item-") for event in state.events)


def _bound(world, state, key, operation):
    from app.services.npl_capability_registry import require_enabled
    require_enabled("entity", operation, 1)
    entity, spec, digest = config_for(world, key)
    if (spec.mode != "optional" or state.turn_index < spec.not_before_turn
            or state.current_location_id != spec.location_id
            or len(state.events) >= 200 or not capacity_available(world, state)):
        raise ValueError("lifecycle scope or capacity unavailable")
    previous = _record(world, state, key)
    phase = previous.components[STATE].data["phase"] if previous else None
    if (phase, operation) not in ((None, "introduce"), ("introduce", "state_change"),
                                  ("state_change", "depart")):
        raise ValueError("invalid lifecycle transition")
    if previous is None and len(state.entity_states) >= 2000:
        raise ValueError("entity capacity exceeded")
    if previous and previous.components[STATE].data["accepted_turn"] >= state.turn_index:
        raise ValueError("one transition per turn")
    source = {"introduce": spec.source_event_id, "state_change": spec.changed_event_id,
              "depart": spec.departure_event_id}[operation]
    player = op.protagonist(world)
    matches = [e for e in state.events if e.id == source]
    if (player is None or len(matches) != 1 or matches[0].turn_index >= state.turn_index
            or matches[0].location_id != spec.location_id
            or player.id not in matches[0].known_by_character_ids):
        raise ValueError("missing prior scoped causal evidence")
    if previous and matches[0].turn_index < previous.components[STATE].data["accepted_turn"]:
        raise ValueError("causal evidence predates previous transition")
    occurrence = _identity(key, operation)
    if any(e.id == occurrence for e in state.events):
        raise ValueError("lifecycle replay")
    return entity, spec, digest, previous, source, occurrence, player


def proposals_for(world, state):
    if len(definitions(world)) > 8:
        return ()
    result = []
    for entity in definitions(world):
        for operation in OPERATIONS:
            try:
                item, spec, digest, _, _, occurrence, _ = _bound(world, state, entity.ref.id, operation)
                result.append(ActionProposal(
                    action_id=occurrence, proposal_id=occurrence, action_kind="system.entity_lifecycle",
                    target_refs=[item.ref], location_ref=EntityRef(kind="location", id=spec.location_id),
                    payload=EntityLifecyclePayload(entity_id=item.ref.id, operation=operation,
                        base_digest=op.snapshot_digest(state), config_digest=digest)))
            except (ValueError, TypeError, KeyError):
                continue
    return tuple(sorted(result, key=lambda proposal: proposal.action_id))


def request_for(world, state, proposal):
    if not isinstance(proposal.payload, EntityLifecyclePayload) or proposal not in proposals_for(world, state):
        raise ValueError("invalid lifecycle proposal")
    return ActionRequest(action_id=proposal.action_id, intent="apply reviewed item lifecycle",
        actor_ref=op.SYSTEM, requested_by="system", target_refs=proposal.target_refs,
        location_ref=proposal.location_ref, expected_turn_index=state.turn_index)


def validate_binding(world, state, request, proposal):
    try:
        return request == request_for(world, state, proposal)
    except (ValueError, TypeError, KeyError):
        return False


def candidate(world, state, proposal):
    request_for(world, state, proposal)
    payload = proposal.payload
    entity, spec, digest, previous, _, _, _ = _bound(world, state, payload.entity_id, payload.operation)
    result = state.model_copy(deep=True)
    row = EntityState(ref=entity.ref, location_ref=EntityRef(kind="location", id=spec.location_id),
        components={STATE: ComponentInstance(type_id=STATE, data={
            "phase": payload.operation, "config_digest": digest, "accepted_turn": state.turn_index})})
    if previous is None:
        result.entity_states.append(row)
    else:
        result.entity_states = [row if item.ref == entity.ref else item for item in result.entity_states]
    return result


def canonical_event(world, state, proposal):
    request_for(world, state, proposal)
    payload = proposal.payload
    entity, spec, _, _, source, occurrence, player = _bound(world, state, payload.entity_id, payload.operation)
    label = {"introduce": "出现", "state_change": "状态变化", "depart": "退出"}[payload.operation]
    return WorldEventRecord(id=occurrence, source_action_id=occurrence,
        turn_index=state.turn_index, event_type="story_event", summary=f"{entity.name}：{label}"[:500],
        location_id=spec.location_id, known_by_character_ids=[player.id], participant_character_ids=[],
        importance=1, world_time=state.world_time, day_index=state.day_index,
        minute_of_day=state.minute_of_day, actor_ref=op.SYSTEM, target_refs=[entity.ref],
        caused_by_event_ids=[source])
