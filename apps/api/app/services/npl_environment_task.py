"""N04 reviewed environment and task consequences, on the existing game clock.

Configurations are reviewed WorldBible entities. No new scheduler, time source,
resource ledger or unrestricted director mutation. F2 builds detached candidates;
F3 independently verifies and appends the canonical receipt in the usual turn.
"""
from hashlib import sha256
import re
from typing import Literal

from pydantic import Field, StrictInt, StrictStr

from app.domain.actions import ActionProposal, ActionRequest, EnvironmentTaskPayload
from app.domain.entities import ComponentInstance, DomainModel, EntityRef, EntityState
from app.schemas import WorldEventRecord, WorldTaskRecord
from app.services import opportunity_rules as op
from app.services.world_profile import resolve_world_profile

CONFIG = "eden_npl_environment_task"
STATE = "eden_npl_environment_task_state"
KIND = "npl_environment_task"
OPERATIONS = ("location_state_change", "modifier_apply", "modifier_remove",
              "opportunity_close", "task_introduce", "objective_change")
MAX_DEFINITIONS = 8


class EnvironmentTaskConfig(DomainModel):
    operation: Literal["location_state_change", "modifier_apply", "modifier_remove",
                       "opportunity_close", "task_introduce", "objective_change"]
    actor_id: StrictStr = Field(min_length=1, max_length=64)
    source_event_id: StrictStr = Field(min_length=1, max_length=96)
    location_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    rule_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    duration_minutes: StrictInt | None = Field(default=None, ge=1, le=720)
    modifier_id: StrictStr | None = Field(default=None, min_length=1, max_length=48)
    opportunity_id: StrictStr | None = Field(default=None, min_length=1, max_length=48)
    goal_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    goal_status: Literal["active", "suspended"] | None = None
    task_title: StrictStr | None = Field(default=None, min_length=1, max_length=100)


def definitions(world):
    return tuple(e for e in world.world_bible.entities if CONFIG in e.components)


def receipt_id(key):
    return "npl4-" + sha256(key.encode("utf-8")).hexdigest()[:48]


def config_for(world, key):
    entries = [e for e in definitions(world) if e.ref.id == key]
    if len(entries) != 1:
        raise ValueError("N04 requires unique reviewed identity")
    entity = entries[0]
    if (entity.ref.kind != KIND or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", key)
            or entity.attribute_schema
            or set(entity.components) != {CONFIG}
            or entity.components[CONFIG].schema_version != 1
            or entity.provenance.source_kind != "creative_addition"
            or not entity.provenance.note.strip()):
        raise ValueError("N04 unreviewed definition")
    spec = EnvironmentTaskConfig.model_validate(entity.components[CONFIG].data)
    actors = [c for c in world.world_bible.characters if c.id == spec.actor_id]
    if len(actors) != 1:
        raise ValueError("N04 unknown actor")
    common = {"operation", "actor_id", "source_event_id"}
    fields = {
        "location_state_change": {"location_id", "duration_minutes"},
        "modifier_apply": {"location_id", "rule_id", "duration_minutes"},
        "modifier_remove": {"modifier_id"},
        "opportunity_close": {"opportunity_id"},
        "task_introduce": {"location_id", "goal_id", "task_title"},
        "objective_change": {"goal_id", "goal_status"},
    }[spec.operation]
    supplied = {k for k, v in spec.model_dump().items() if v is not None}
    if spec.operation == "task_introduce" and spec.opportunity_id is not None:
        fields.add("opportunity_id")
    if supplied != common | fields:
        raise ValueError("N04 operation parameter mismatch")
    if spec.location_id is not None and sum(
        l.id == spec.location_id for l in world.world_bible.locations
    ) != 1:
        raise ValueError("N04 unknown location")
    if spec.operation == "modifier_apply":
        package = resolve_world_profile(world.world_bible).rule_package
        rule = package.actions.get(spec.rule_id) if package is not None else None
        # Only reviewed ordinary work. Do not interfere with dedicated
        # opportunity/refusal, promotion, contest withdrawal or recipe authority.
        from app.services.rule_engine import ActionRule, GradedActionRule
        from app.services.ure_cohort_initialization import is_cohort_promotion_rule
        if (rule is None or op.is_opportunity_rule(world, spec.rule_id)
                or is_cohort_promotion_rule(world, spec.rule_id)
                or type(rule) not in (ActionRule, GradedActionRule)
                or not (rule.minutes or rule.costs or rule.success_effects
                        or rule.failure_effects or rule.objective_check or rule.objective_work)
                or any(getattr(rule, field, None) is not None for field in (
                    "objective_contest", "objective_work_gate", "objective_allocation_gate",
                ))):
            raise ValueError("N04 modifier cannot intercept protected action")
    if spec.operation == "opportunity_close":
        from app.services.external_resource_grant import paired_keys
        definition, offer, _ = op.config_for(world, spec.opportunity_id)
        if (definition.components[op.CONFIG].schema_version not in {1, 2}
                or spec.opportunity_id in paired_keys(world)
                or offer.mode != "optional" or offer.goal_character_id != spec.actor_id):
            raise ValueError("N04 close requires ordinary unpaired issuer-owned opportunity")
    if spec.operation == "task_introduce" and spec.opportunity_id is not None:
        from app.services.external_resource_grant import paired_keys
        _, offer, _ = op.config_for(world, spec.opportunity_id)
        if (offer.mode != "optional" or offer.goal_character_id != spec.actor_id
                or offer.goal_id != spec.goal_id or offer.location_id != spec.location_id
                or spec.opportunity_id in paired_keys(world)):
            raise ValueError("N04 task offer must be an existing optional scoped F7 opportunity")
    if spec.goal_id is not None and sum(g.id == spec.goal_id for g in actors[0].goals) != 1:
        raise ValueError("N04 unknown owned objective")
    if spec.modifier_id is not None and spec.modifier_id == key:
        raise ValueError("N04 modifier cannot remove itself")
    digest = sha256(entity.model_dump_json().encode("utf-8")).hexdigest()
    return entity, spec, digest


def validate_definitions(world):
    entries = definitions(world)
    if len(entries) > MAX_DEFINITIONS:
        raise ValueError("N04 reviewed definition capacity exceeded")
    sources = set()
    removals = set()
    task_offers = set()
    for entry in entries:
        _, spec, _ = config_for(world, entry.ref.id)
        if spec.source_event_id in sources:
            raise ValueError("N04 duplicate reviewed source")
        sources.add(spec.source_event_id)
        if spec.operation == "task_introduce" and spec.opportunity_id is not None:
            if spec.opportunity_id in task_offers:
                raise ValueError("N04 duplicate task offer")
            task_offers.add(spec.opportunity_id)
        if spec.operation == "modifier_remove":
            _, original, _ = config_for(world, spec.modifier_id)
            if (original.operation != "modifier_apply" or original.actor_id != spec.actor_id
                    or spec.modifier_id in removals):
                raise ValueError("N04 removal must belong to the original modifier issuer")
            removals.add(spec.modifier_id)


def _audience(world, spec):
    if spec.operation in OPERATIONS[:3]:
        player = op.protagonist(world)
        if player is None:
            raise ValueError("N04 missing protagonist")
        return list(dict.fromkeys([spec.actor_id, player.id]))
    if spec.operation == "opportunity_close":
        _, offer, _ = op.config_for(world, spec.opportunity_id)
        return op.opening_audience(world, offer)
    return [spec.actor_id]


def _row(world, state, key):
    entity, spec, digest = config_for(world, key)
    rows = [e for e in state.entity_states if e.ref == entity.ref]
    if not rows:
        return None
    if len(rows) != 1:
        raise ValueError("N04 duplicate durable state")
    row = rows[0]
    component = row.components.get(STATE)
    if (row.attributes or row.location_ref is not None or set(row.components) != {STATE}
            or component is None or component.schema_version != 1):
        raise ValueError("N04 invalid durable component")
    data = component.data
    if (set(data) != {"digest", "source", "receipt", "turn", "minute"}
            or data["digest"] != digest or data["source"] != spec.source_event_id
            or data["receipt"] != receipt_id(key)
            or type(data["turn"]) is not int or not 1 <= data["turn"] <= state.turn_index
            or type(data["minute"]) is not int or not 0 <= data["minute"] <= op.clock(state)):
        raise ValueError("N04 invalid durable receipt")
    matches = [e for e in state.events if e.id == data["receipt"]]
    if (len(matches) > 1 or (not matches and not op._pruned_occurrence(state, data["turn"]))
            or (matches and (matches[0].actor_ref != op.SYSTEM
                             or matches[0].source_action_id != data["receipt"]
                             or matches[0].target_refs != [entity.ref]
                             or matches[0].event_type != "story_event"
                             or matches[0].known_by_character_ids != _audience(world, spec)
                             or matches[0].caused_by_event_ids != (
                                 [data["source"]] if any(e.id == data["source"] for e in state.events) else [])
                             or matches[0].turn_index != data["turn"]
                             or (matches[0].day_index-1)*1440+matches[0].minute_of_day != data["minute"]))):
        raise ValueError("N04 inconsistent accepted occurrence")
    return data


def validate_snapshot(world, state):
    validate_definitions(world)
    owned = {e.ref.storage_key for e in definitions(world)}
    for stored in state.entity_states:
        if STATE in stored.components and stored.ref.storage_key not in owned:
            raise ValueError("N04 state has no reviewed definition")
        component = stored.components.get(op.STATE)
        if stored.ref.kind == "opportunity" and component is not None and component.schema_version == 6:
            _, offer, _ = op.config_for(world, stored.ref.id)
            op.read_record(world, state, stored.ref.id, offer)
    for entity in definitions(world):
        data = _row(world, state, entity.ref.id)
        if data is None and any(e.id == receipt_id(entity.ref.id) for e in state.events):
            raise ValueError("N04 orphan receipt")
        if data is not None:
            _, spec, _ = config_for(world, entity.ref.id)
            if spec.operation == "opportunity_close":
                _, offer, _ = op.config_for(world, spec.opportunity_id)
                record = op.read_record(world, state, spec.opportunity_id, offer)
                if (record is None or op.closed_turn(record) != data["turn"]
                        or record.close_receipt_id != data["receipt"]):
                    raise ValueError("N04 closure receipt lacks canonical closed opportunity")
            if spec.operation == "modifier_remove":
                original = _row(world, state, spec.modifier_id)
                if (original is None or original["turn"] > data["turn"]
                        or original["minute"] > data["minute"]):
                    raise ValueError("N04 removal without prior accepted modifier")


def _live(world, state, key, spec):
    row = _row(world, state, key)
    if row is None or not row["minute"] <= op.clock(state) < row["minute"] + spec.duration_minutes:
        return False
    if spec.operation == "modifier_apply":
        for e in definitions(world):
            _, removal, _ = config_for(world, e.ref.id)
            if removal.operation == "modifier_remove" and removal.modifier_id == key:
                removed = _row(world, state, e.ref.id)
                if removed is not None:
                    if removed["turn"] < row["turn"] or removed["minute"] < row["minute"]:
                        raise ValueError("N04 removal predates application")
                    return False
    return True


def location_available(world, state, location_id, *, private_owner=None):
    """Entry restrictions apply to normal travel; only trusted space entry binds an owner."""
    try:
        from app.services.npl3_spaces import private_location_owner
        owner=private_location_owner(world,location_id)
        if owner is not None and private_owner!=owner:
            return False
        for e in definitions(world):
            _, spec, _ = config_for(world, e.ref.id)
            if (spec.operation == "location_state_change" and spec.location_id == location_id
                    and _live(world, state, e.ref.id, spec)):
                return False
        return True
    except (ValueError, TypeError, KeyError):
        return False


def rule_available(world, state, rule_id, location_id):
    try:
        for e in definitions(world):
            _, spec, _ = config_for(world, e.ref.id)
            if (spec.operation == "modifier_apply" and spec.rule_id == rule_id
                    and spec.location_id == location_id and _live(world, state, e.ref.id, spec)):
                return False
        return True
    except (ValueError, TypeError, KeyError):
        return False


def task_offer_available(world, state, opportunity_id):
    """An N04 task-linked offer cannot appear before its actual open task."""
    try:
        for entity in definitions(world):
            _, spec, _ = config_for(world, entity.ref.id)
            if spec.operation != "task_introduce" or spec.opportunity_id != opportunity_id:
                continue
            row = _row(world, state, entity.ref.id)
            tasks = [t for t in state.tasks if t.id == receipt_id(entity.ref.id)]
            if (row is None or len(tasks) != 1
                    or tasks[0].status not in {"open", "in_progress"}
                    or tasks[0].owner_character_ids != [spec.actor_id]
                    or tasks[0].goal_character_id != spec.actor_id
                    or tasks[0].goal_id != spec.goal_id
                    or tasks[0].location_id != spec.location_id):
                return False
        return True
    except (ValueError, TypeError, KeyError):
        return False


def objective_available(world, state, actor_id, goal_id):
    """Only explicit N04-managed suspended objectives block legacy plan steps."""
    try:
        for entity in definitions(world):
            _, spec, _ = config_for(world, entity.ref.id)
            if (spec.operation == "objective_change" and spec.actor_id == actor_id
                    and spec.goal_id == goal_id and _row(world, state, entity.ref.id) is not None):
                goals = [g for g in state.npc_goals if g.character_id == actor_id and g.goal_id == goal_id]
                return len(goals) == 1 and goals[0].status == "active"
        return True
    except (ValueError, TypeError, KeyError):
        return False


def _bound(world, state, key):
    from app.services.npl_capability_registry import require_enabled
    validate_definitions(world)
    entity, spec, digest = config_for(world, key)
    family = "environment" if spec.operation in OPERATIONS[:3] else "opportunity_task"
    require_enabled(family, spec.operation, 1)
    if (len(state.events) >= 200 or len(state.entity_states) >= 2000
            or _row(world, state, key) is not None
            or any(e.id == receipt_id(key) for e in state.events)):
        raise ValueError("N04 capacity or replay refused")
    events = [e for e in state.events if e.id == spec.source_event_id]
    if len(events) != 1:
        raise ValueError("N04 source unavailable")
    source = events[0]
    if (source.turn_index != state.turn_index or source.source_action_id != source.id
            or source.event_type not in {"npc_action", "rule_action", "npc_interaction"}
            or source.actor_ref != EntityRef(kind="character", id=spec.actor_id)
            or spec.actor_id not in source.known_by_character_ids
            or (source.day_index-1)*1440+source.minute_of_day > op.clock(state)):
        raise ValueError("N04 source is not an accepted actor-owned action")
    player = op.protagonist(world)
    if spec.operation in OPERATIONS[:3] and (
        player is None or player.id not in source.known_by_character_ids
    ):
        raise ValueError("N04 environmental effect requires player-known evidence")
    if spec.operation == "location_state_change":
        if not location_available(world, state, spec.location_id):
            raise ValueError("N04 location already closed")
    if spec.operation == "modifier_apply":
        if not rule_available(world, state, spec.rule_id, spec.location_id):
            raise ValueError("N04 overlapping modifier")
    if spec.operation == "modifier_remove":
        _, original, _ = config_for(world, spec.modifier_id)
        if not _live(world, state, spec.modifier_id, original):
            raise ValueError("N04 modifier is not live")
    if spec.operation == "opportunity_close":
        _, offer, _ = op.config_for(world, spec.opportunity_id)
        row = op.read_record(world, state, spec.opportunity_id, offer)
        if row is None or not op.is_active(row, state) or row.opened_turn >= state.turn_index:
            raise ValueError("N04 only an existing active opportunity may be closed")
    if spec.operation in {"task_introduce", "objective_change"}:
        goals = [g for g in state.npc_goals
                 if g.character_id == spec.actor_id and g.goal_id == spec.goal_id]
        if len(goals) != 1 or goals[0].status not in {"active", "suspended"}:
            raise ValueError("N04 terminal or unknown objective")
        if spec.operation == "objective_change" and goals[0].status == spec.goal_status:
            raise ValueError("N04 no-op objective change")
        if spec.operation == "task_introduce" and (
            goals[0].status != "active" or len(state.tasks) >= 100
            or any(t.id == receipt_id(key) for t in state.tasks)
        ):
            raise ValueError("N04 task already exists or cannot start")
    return entity, spec, digest, source


def proposals_for(world, state):
    if len(definitions(world)) > MAX_DEFINITIONS:
        return ()
    output = []
    for e in definitions(world):
        try:
            entity, spec, digest, source = _bound(world, state, e.ref.id)
            rid = receipt_id(entity.ref.id)
            output.append(ActionProposal(
                action_id=rid, proposal_id=rid, action_kind="system.environment_task",
                target_refs=[entity.ref], payload=EnvironmentTaskPayload(
                    definition_id=entity.ref.id, operation=spec.operation,
                    source_event_id=source.id, base_digest=op.snapshot_digest(state),
                    config_digest=digest,
                ),
            ))
        except (ValueError, TypeError, KeyError):
            continue
    return tuple(sorted(output, key=lambda p: p.action_id))


def request_for(world, state, proposal):
    if not isinstance(proposal.payload, EnvironmentTaskPayload) or proposal not in proposals_for(world, state):
        raise ValueError("N04 exact reviewed binding unavailable")
    return ActionRequest(
        action_id=proposal.action_id, intent="apply reviewed environment/task consequence",
        actor_ref=op.SYSTEM, requested_by="system", target_refs=proposal.target_refs,
        expected_turn_index=state.turn_index, evidence_event_ids=[proposal.payload.source_event_id],
    )


def validate_binding(world, state, request, proposal):
    try:
        return request == request_for(world, state, proposal)
    except (ValueError, TypeError, KeyError):
        return False


def candidate(world, state, proposal):
    request_for(world, state, proposal)
    entity, spec, digest, source = _bound(world, state, proposal.payload.definition_id)
    result = state.model_copy(deep=True)
    rid = receipt_id(entity.ref.id)
    result.entity_states.append(EntityState(
        ref=entity.ref, components={STATE: ComponentInstance(type_id=STATE, data={
            "digest": digest, "source": source.id, "receipt": rid,
            "turn": state.turn_index, "minute": op.clock(state),
        })},
    ))
    if spec.operation == "task_introduce":
        result.tasks.append(WorldTaskRecord(
            id=rid, title=spec.task_title, owner_character_ids=[spec.actor_id],
            goal_character_id=spec.actor_id, goal_id=spec.goal_id, location_id=spec.location_id,
            status="open", progress=0, related_event_ids=[source.id, rid],
            created_turn=state.turn_index, updated_turn=state.turn_index,
        ))
    elif spec.operation == "objective_change":
        goal = next(g for g in result.npc_goals
                    if g.character_id == spec.actor_id and g.goal_id == spec.goal_id)
        goal.status = spec.goal_status
        goal.last_event_id = rid
        goal.last_updated_turn = state.turn_index
    elif spec.operation == "opportunity_close":
        _, offer, _ = op.config_for(world, spec.opportunity_id)
        old = op.read_record(world, state, spec.opportunity_id, offer)
        closed = op.ClosedOpportunityRecord(
            **old.model_dump(), closed_turn=state.turn_index, close_receipt_id=rid,
        )
        stored = next(e for e in result.entity_states
                      if e.ref == EntityRef(kind="opportunity", id=spec.opportunity_id))
        stored.components[op.STATE] = ComponentInstance(
            type_id=op.STATE, schema_version=6, data=closed.model_dump(mode="json"),
        )
    return result


def canonical_event(world, state, proposal):
    request_for(world, state, proposal)
    entity, spec, _, source = _bound(world, state, proposal.payload.definition_id)
    rid = receipt_id(entity.ref.id)
    label = {
        "location_state_change": "地点暂时停止进入",
        "modifier_apply": "环境条件暂时影响行动",
        "modifier_remove": "环境条件限制已解除",
        "opportunity_close": "发布者已关闭尚未领取的机会",
        "task_introduce": "负责人提出新任务（未完成）",
        "objective_change": "目标所有者调整目标状态",
    }[spec.operation]
    audience = _audience(world, spec)
    return WorldEventRecord(
        id=rid, source_action_id=rid, turn_index=state.turn_index,
        event_type="story_event", summary=label, importance=2,
        world_time=state.world_time, day_index=state.day_index, minute_of_day=state.minute_of_day,
        location_id=source.location_id, actor_ref=op.SYSTEM, target_refs=[entity.ref],
        caused_by_event_ids=[source.id], known_by_character_ids=audience,
    )


def closed_receipt_valid(world, state, opportunity_id, closed_turn, rid, opened_minute, deadline_minute):
    for entity in definitions(world):
        _, spec, _ = config_for(world, entity.ref.id)
        if spec.operation == "opportunity_close" and spec.opportunity_id == opportunity_id:
            row = _row(world, state, entity.ref.id)
            if (row is not None and row["turn"] == closed_turn and row["receipt"] == rid
                    and opened_minute <= row["minute"] < deadline_minute):
                return True
    return False
