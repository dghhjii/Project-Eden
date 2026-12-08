"""N05: reviewed, bounded game-clock constraints and deferred effects.

An immutable reviewed definition binds a source action and an ordinary rule.
Schedule/watch creates a pending instance; cancellation/rescheduling are distinct
owner-authorized operations. F3 accepts each receipt once in the existing turn
transaction. No wall-clock timer, provider or separate state writer.
"""
import re
from hashlib import sha256
from typing import Literal

from pydantic import Field, StrictInt, StrictStr

from app.domain.actions import ActionProposal, ActionRequest, ConstraintSchedulePayload
from app.domain.entities import ComponentInstance, DomainModel, EntityRef, EntityState
from app.schemas import WorldEventRecord
from app.services import opportunity_rules as op
from app.services.world_profile import resolve_world_profile

CONFIG = "eden_npl_constraint_schedule"
STATE = "eden_npl_constraint_schedule_state"
KIND = "npl_constraint_schedule"
MAX_DEFINITIONS = 12
START = {"apply", "schedule", "condition_watch"}
CONTROL = {"remove", "cancel", "reschedule"}


class Config(DomainModel):
    operation: Literal["apply", "remove", "schedule", "cancel", "reschedule", "condition_watch"]
    actor_id: StrictStr = Field(min_length=1, max_length=64)
    source_event_id: StrictStr = Field(min_length=1, max_length=96)
    rule_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    location_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    duration_minutes: StrictInt | None = Field(default=None, ge=1, le=720)
    delay_minutes: StrictInt | None = Field(default=None, ge=1, le=1440)
    target_id: StrictStr | None = Field(default=None, min_length=1, max_length=48)
    goal_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    goal_status: Literal["active", "suspended", "completed", "failed", "abandoned"] | None = None


class Receipt(DomainModel):
    digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    turn: StrictInt = Field(ge=1)
    minute: StrictInt = Field(ge=0)


class Instance(Receipt):
    due: StrictInt = Field(ge=0)
    status: Literal["pending", "active", "canceled", "removed", "expired"]
    fired_turn: StrictInt | None = Field(default=None, ge=1)
    fired_minute: StrictInt | None = Field(default=None, ge=0)
    fired_source_id: StrictStr | None = Field(default=None, min_length=1, max_length=96)
    finished_turn: StrictInt | None = Field(default=None, ge=1)
    finished_minute: StrictInt | None = Field(default=None, ge=0)


def definitions(world):
    return tuple(e for e in world.world_bible.entities if CONFIG in e.components)


def occurrence(key, stage="accept"):
    return "npl5-" + sha256((key+"|"+stage).encode()).hexdigest()[:48]


def retained_n10_fire_ids(state):
    """Bounded FIRE pins backed by N10 history and the N05 durable record.

    Only the canonical FIRE occurrence of a fired schedule can occupy a pin.
    Ordinary events and other receipt families are not pinned by this policy.
    """
    recorded = {key for process in state.npl_program_instances
                for key in process.execution_receipt_ids}
    by_id = {event.id: event for event in state.events}
    pins = set()
    for row in state.entity_states:
        if row.ref.kind != KIND or STATE not in row.components:
            continue
        rid = occurrence(row.ref.id, "fire")
        if rid not in recorded or rid not in by_id:
            continue
        try:
            data = Instance.model_validate(row.components[STATE].data)
        except (ValueError, TypeError):
            continue
        event = by_id[rid]
        if (data.fired_turn is not None and data.fired_minute is not None
                and event.turn_index == data.fired_turn
                and (event.day_index - 1) * 1440 + event.minute_of_day == data.fired_minute
                and event.source_action_id == rid and event.event_type == "story_event"
                and event.actor_ref == op.SYSTEM and event.target_refs == [row.ref]):
            pins.add(rid)
    if len(pins) > MAX_DEFINITIONS:
        raise ValueError("N10 FIRE retention capacity exceeded")
    return pins


def config_for(world, key):
    rows = [e for e in definitions(world) if e.ref.id == key]
    if len(rows) != 1:
        raise ValueError("N05 unique reviewed definition required")
    entity = rows[0]
    if (entity.ref.kind != KIND or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", key)
            or entity.attribute_schema or set(entity.components) != {CONFIG}
            or entity.components[CONFIG].schema_version != 1
            or entity.provenance.source_kind != "creative_addition"
            or not entity.provenance.note.strip()):
        raise ValueError("N05 unreviewed definition")
    spec = Config.model_validate(entity.components[CONFIG].data)
    actors = [c for c in world.world_bible.characters if c.id == spec.actor_id]
    if len(actors) != 1 or op.protagonist(world) is None:
        raise ValueError("N05 unknown owner")
    fields = {
        "apply": {"rule_id", "location_id", "duration_minutes"},
        "schedule": {"rule_id", "location_id", "duration_minutes", "delay_minutes"},
        "condition_watch": {"rule_id", "location_id", "duration_minutes", "delay_minutes",
                            "goal_id", "goal_status"},
        "remove": {"target_id"}, "cancel": {"target_id"},
        "reschedule": {"target_id", "delay_minutes"},
    }[spec.operation]
    if {k for k,v in spec.model_dump().items() if v is not None} != fields | {
        "operation", "actor_id", "source_event_id",
    }:
        raise ValueError("N05 incompatible operation parameters")
    if spec.operation in START:
        from app.services.rule_engine import ActionRule, GradedActionRule
        from app.services.ure_cohort_initialization import is_cohort_promotion_rule
        package = resolve_world_profile(world.world_bible).rule_package
        rule = package.actions.get(spec.rule_id) if package else None
        if (rule is None or type(rule) not in (ActionRule, GradedActionRule)
                or op.is_opportunity_rule(world, spec.rule_id)
                or any(op.decline_rule_id(e.ref.id) == spec.rule_id for e in op.definitions(world))
                or is_cohort_promotion_rule(world, spec.rule_id)
                or any(getattr(rule, k, None) is not None for k in (
                    "objective_contest", "objective_work_gate", "objective_allocation_gate"))
                or not (rule.minutes or rule.costs or rule.success_effects or rule.failure_effects
                        or rule.objective_check or rule.objective_work)):
            raise ValueError("N05 cannot restrict dedicated authority or no-op")
        if sum(l.id == spec.location_id for l in world.world_bible.locations) != 1:
            raise ValueError("N05 unknown location")
    if spec.goal_id is not None and sum(g.id == spec.goal_id for g in actors[0].goals) != 1:
        raise ValueError("N05 watch needs an owner-qualified goal")
    return entity, spec, sha256(entity.model_dump_json().encode()).hexdigest()


def validate_definitions(world):
    rows = definitions(world)
    if len(rows) > MAX_DEFINITIONS:
        raise ValueError("N05 definition capacity")
    sources = set()
    controls = set()
    for entity in rows:
        _, spec, _ = config_for(world, entity.ref.id)
        if spec.source_event_id in sources:
            raise ValueError("N05 duplicate source")
        sources.add(spec.source_event_id)
        if spec.operation in CONTROL:
            _, target, _ = config_for(world, spec.target_id)
            permitted = START if spec.operation == "remove" else {"schedule", "condition_watch"}
            if (spec.target_id == entity.ref.id or target.operation not in permitted
                    or target.actor_id != spec.actor_id
                    or (spec.target_id, spec.operation) in controls
                    or (spec.operation == "reschedule" and target.operation != "schedule")):
                raise ValueError("N05 invalid control ownership or type")
            controls.add((spec.target_id, spec.operation))


def _receipt(world, state, key, stage, turn, minute, *, watched_source=None):
    rid = occurrence(key, stage)
    rows = [e for e in state.events if e.id == rid]
    entity, spec, _ = config_for(world, key)
    audience = list(dict.fromkeys([spec.actor_id, op.protagonist(world).id]))
    retained = {e.id for e in state.events}
    causes = []
    if stage == "accept":
        causes.append(spec.source_event_id)
        if spec.operation in CONTROL:
            causes.append(occurrence(spec.target_id))
    else:
        if watched_source is not None:
            causes.append(watched_source)
        causes.append(occurrence(key))
    expected_causes = [cause for cause in dict.fromkeys(causes) if cause in retained]
    if (len(rows) > 1 or (not rows and not op._pruned_occurrence(state, turn))
            or (rows and (rows[0].event_type != "story_event"
                          or rows[0].source_action_id != rid
                          or rows[0].actor_ref != op.SYSTEM
                          or rows[0].target_refs != [entity.ref]
                          or rows[0].known_by_character_ids != audience
                          or rows[0].caused_by_event_ids != expected_causes
                          or rows[0].turn_index != turn
                          or (rows[0].day_index-1)*1440+rows[0].minute_of_day != minute))):
        raise ValueError("N05 inconsistent accepted receipt")


def row_for(world, state, key):
    entity, spec, digest = config_for(world, key)
    rows = [e for e in state.entity_states if e.ref == entity.ref]
    if not rows:
        return None
    if len(rows) != 1:
        raise ValueError("N05 duplicate durable identity")
    row = rows[0]
    c = row.components.get(STATE)
    if (row.attributes or row.location_ref is not None or set(row.components) != {STATE}
            or c is None or c.schema_version != 1):
        raise ValueError("N05 invalid record shape")
    data = (Instance if spec.operation in START else Receipt).model_validate(c.data)
    if data.digest != digest or data.turn > state.turn_index or data.minute > op.clock(state):
        raise ValueError("N05 stale or forged record")
    _receipt(world, state, key, "accept", data.turn, data.minute)
    return data


def validate_snapshot(world, state):
    validate_definitions(world)
    defs = definitions(world)
    owned = {e.ref.storage_key for e in defs}
    for row in state.entity_states:
        if STATE in row.components and row.ref.storage_key not in owned:
            raise ValueError("N05 unowned durable state")
    records = {e.ref.id: row_for(world, state, e.ref.id) for e in defs}
    for e in defs:
        key = e.ref.id
        _, spec, _ = config_for(world, key)
        data = records[key]
        if data is None:
            if any(event.id in {occurrence(key), occurrence(key, "fire"), occurrence(key, "expire")}
                   for event in state.events):
                raise ValueError("N05 orphan accepted receipt")
            continue
        if spec.operation in CONTROL:
            if any(event.id in {occurrence(key, "fire"), occurrence(key, "expire")}
                   for event in state.events):
                raise ValueError("N05 control cannot fire")
            target = records[spec.target_id]
            if target is None or (data.turn, data.minute) < (target.turn, target.minute):
                raise ValueError("N05 control without earlier instance")
            if spec.operation == "cancel" and target.status != "canceled":
                raise ValueError("N05 cancellation mismatch")
            if spec.operation == "remove" and target.status != "removed":
                raise ValueError("N05 removal mismatch")
            continue
        controls = [(config_for(world, k)[1], r) for k,r in records.items()
                    if r is not None and config_for(world, k)[1].target_id == key]
        rescheduled = [(s,r) for s,r in controls if s.operation == "reschedule"]
        expected_due = data.minute + (spec.delay_minutes or 0)
        if rescheduled:
            change, receipt = rescheduled[0]
            if (receipt.minute >= expected_due
                    or (data.finished_minute is not None and receipt.minute > data.finished_minute)
                    or (data.fired_minute is not None and receipt.minute > data.fired_minute)):
                raise ValueError("N05 reschedule after due")
            expected_due = receipt.minute + change.delay_minutes
        if data.due != expected_due:
            raise ValueError("N05 due time substitution")
        fired = data.fired_turn is not None
        finished = data.finished_turn is not None
        if (fired != (data.fired_minute is not None)
                or finished != (data.finished_minute is not None)
                or (fired and not (data.turn <= data.fired_turn <= state.turn_index
                                   and data.minute <= data.fired_minute <= op.clock(state)))
                or (finished and not (data.turn <= data.finished_turn <= state.turn_index
                                      and data.minute <= data.finished_minute <= op.clock(state)))):
            raise ValueError("N05 invalid lifecycle chronology")
        if (data.fired_source_id is not None) != (fired and spec.operation == "condition_watch"):
            raise ValueError("N05 inconsistent watch source")
        if fired and finished and (data.finished_turn,data.finished_minute) < (data.fired_turn,data.fired_minute):
            raise ValueError("N05 finish precedes trigger")
        if data.fired_source_id is not None:
            sources = [e for e in state.events if e.id == data.fired_source_id]
            if (len(sources)>1 or (sources and (
                    sources[0].turn_index != data.fired_turn
                    or sources[0].actor_ref != EntityRef(kind="character",id=spec.actor_id)
                    or sources[0].source_action_id != sources[0].id
                    or sources[0].event_type not in {"npc_action","rule_action","npc_interaction"}
                    or not {spec.actor_id,op.protagonist(world).id}.issubset(sources[0].known_by_character_ids)))):
                raise ValueError("N05 invalid retained watch source")
        if spec.operation == "apply":
            if not fired or (data.fired_turn, data.fired_minute) != (data.turn, data.minute):
                raise ValueError("N05 immediate constraint not applied")
        elif fired:
            if ((spec.operation == "schedule" and data.fired_minute < data.due)
                    or (spec.operation == "condition_watch" and data.fired_minute >= data.due)
                    or (rescheduled and data.fired_minute < rescheduled[0][1].minute)):
                raise ValueError("N05 premature/late trigger")
            _receipt(world, state, key, "fire", data.fired_turn, data.fired_minute,
                     watched_source=data.fired_source_id)
        for stage, present in (("fire", fired and spec.operation != "apply"),
                               ("expire", data.status == "expired")):
            if not present and any(event.id == occurrence(key, stage) for event in state.events):
                raise ValueError("N05 orphan lifecycle receipt")
        if data.status == "pending" and (fired or finished):
            raise ValueError("N05 pending instance has terminal history")
        if data.status == "active" and (not fired or finished):
            raise ValueError("N05 active instance missing fire")
        if data.status in {"canceled", "removed"}:
            operation = "cancel" if data.status == "canceled" else "remove"
            receipts = [r for s,r in controls if s.operation == operation]
            if (len(receipts) != 1 or not finished
                    or (data.finished_turn, data.finished_minute) != (receipts[0].turn, receipts[0].minute)
                    or (operation == "cancel" and (fired or data.finished_minute >= data.due))
                    or (operation == "remove" and (
                        not fired or not data.fired_minute <= data.finished_minute < data.fired_minute + spec.duration_minutes))):
                raise ValueError("N05 invalid control receipt")
        elif data.status == "expired":
            if (not finished or (fired and data.finished_minute < data.fired_minute + spec.duration_minutes)
                    or (not fired and (spec.operation != "condition_watch"
                                       or data.finished_minute < data.due))):
                raise ValueError("N05 invalid expiry")
            _receipt(world, state, key, "expire", data.finished_turn, data.finished_minute)


def rule_available(world, state, rule_id, location_id):
    """Finite restriction on a single ordinary rule at the reviewed location."""
    if not definitions(world):
        return True
    try:
        validate_snapshot(world, state)
        for e in definitions(world):
            _, spec, _ = config_for(world, e.ref.id)
            if spec.operation in START and (spec.rule_id, spec.location_id) == (rule_id, location_id):
                row = row_for(world, state, e.ref.id)
                if (row is not None and row.status == "active"
                        and row.fired_minute <= op.clock(state) < row.fired_minute+spec.duration_minutes):
                    return False
        return True
    except (ValueError, TypeError, KeyError):
        return False


def _source(world, state, spec):
    rows = [e for e in state.events if e.id == spec.source_event_id]
    if len(rows) != 1:
        raise ValueError("N05 source unavailable")
    source = rows[0]
    if (source.turn_index != state.turn_index or source.source_action_id != source.id
            or source.event_type not in {"npc_action", "rule_action", "npc_interaction"}
            or source.actor_ref != EntityRef(kind="character", id=spec.actor_id)
            or not {spec.actor_id, op.protagonist(world).id}.issubset(source.known_by_character_ids)
            or (source.day_index-1)*1440+source.minute_of_day > op.clock(state)):
        raise ValueError("N05 source is not accepted and player-known")
    return source


def _watch_source(world, state, spec):
    goals = [g for g in state.npc_goals if (g.character_id,g.goal_id) == (spec.actor_id,spec.goal_id)]
    if len(goals) != 1 or goals[0].status != spec.goal_status:
        return None
    goal = goals[0]
    if goal.last_updated_turn != state.turn_index:
        return None
    rows = [e for e in state.events if e.id == goal.last_event_id]
    if (len(rows) != 1 or rows[0].turn_index != state.turn_index
            or rows[0].source_action_id != rows[0].id
            or rows[0].actor_ref != EntityRef(kind="character", id=spec.actor_id)
            or rows[0].event_type not in {"npc_action", "rule_action", "npc_interaction"}
            or not {spec.actor_id,op.protagonist(world).id}.issubset(rows[0].known_by_character_ids)):
        return None
    return rows[0]


def _bound(world, state, key, stage):
    from app.services.npl_capability_registry import require_enabled
    entity, spec, digest = config_for(world, key)
    require_enabled("constraint" if spec.operation in {"apply","remove"} else "scheduling",
                    spec.operation, 1)
    if any(e.id == occurrence(key,stage) for e in state.events):
        raise ValueError("N05 receipt capacity or replay")
    now = op.clock(state)
    record = row_for(world,state,key)
    if stage == "accept":
        if record is not None or len(state.entity_states) >= 2000:
            raise ValueError("N05 already accepted or state capacity")
        source = _source(world,state,spec)
        if spec.operation in CONTROL:
            target = row_for(world,state,spec.target_id)
            _, original, _ = config_for(world,spec.target_id)
            if target is None:
                raise ValueError("N05 target not accepted")
            if spec.operation == "remove":
                if target.status != "active" or now >= target.fired_minute+original.duration_minutes:
                    raise ValueError("N05 target not live")
            elif target.status != "pending" or now >= target.due:
                raise ValueError("N05 pending instance already due or closed")
        elif spec.operation == "apply" and not rule_available(world,state,spec.rule_id,spec.location_id):
            raise ValueError("N05 overlapping live restriction")
        return entity,spec,digest,source
    if not isinstance(record, Instance):
        raise ValueError("N05 instance unavailable")
    if stage == "expire":
        watch_due = (record.status == "pending" and spec.operation == "condition_watch"
                     and now >= record.due)
        active_due = (record.status == "active"
                      and now >= record.fired_minute + spec.duration_minutes)
        if not (watch_due or active_due):
            raise ValueError("N05 not expired")
        return entity,spec,digest,None
    if record.status != "pending":
        raise ValueError("N05 not pending")
    if stage != "fire":
        raise ValueError("N05 invalid stage")
    if spec.operation == "schedule" and now >= record.due:
        source = None
    elif spec.operation == "condition_watch" and now < record.due:
        source = _watch_source(world,state,spec)
        if source is None or (record.turn,record.minute) >= (state.turn_index,now):
            raise ValueError("N05 no newly accepted watched condition")
    else:
        raise ValueError("N05 not due")
    # Independent scheduled restrictions combine as an intersection of
    # eligibility; neither can erase or extend the other's duration.
    return entity,spec,digest,source


def proposals_for(world,state):
    if not definitions(world):
        return ()
    try:
        validate_snapshot(world, state)
    except (ValueError, TypeError, KeyError):
        return ()
    output = []
    # Index only freshly changed owner-qualified goal dependencies at this
    # accepted turn boundary. A watch never polls every character, nor
    # repeatedly evaluates an unchanged historical condition.
    changed_goals = {(g.character_id,g.goal_id,g.status)
                     for g in state.npc_goals if g.last_updated_turn == state.turn_index}
    for entry in definitions(world):
        _, spec, _ = config_for(world, entry.ref.id)
        for stage in ("expire","fire","accept"):
            if (stage == "fire" and spec.operation == "condition_watch"
                    and (spec.actor_id,spec.goal_id,spec.goal_status) not in changed_goals):
                continue
            try:
                entity,spec,digest,source = _bound(world,state,entry.ref.id,stage)
                rid = occurrence(entity.ref.id,stage)
                output.append(ActionProposal(
                    action_id=rid, proposal_id=rid, action_kind="system.constraint_schedule",
                    target_refs=[entity.ref], payload=ConstraintSchedulePayload(
                        definition_id=entity.ref.id, stage=stage, operation=spec.operation,
                        source_event_id=source.id if source else None,
                        base_digest=op.snapshot_digest(state), config_digest=digest,
                    )))
            except (ValueError,TypeError,KeyError):
                continue
    priority = {"expire":0,"fire":1,"accept":2}
    return tuple(sorted(output,key=lambda p:(priority[p.payload.stage],p.action_id)))


def request_for(world,state,proposal):
    if not isinstance(proposal.payload,ConstraintSchedulePayload) or proposal not in proposals_for(world,state):
        raise ValueError("N05 exact reviewed binding unavailable")
    return ActionRequest(
        action_id=proposal.action_id,intent="settle reviewed game-time constraint or schedule",
        actor_ref=op.SYSTEM,requested_by="system",target_refs=proposal.target_refs,
        expected_turn_index=state.turn_index,
        evidence_event_ids=[proposal.payload.source_event_id] if proposal.payload.source_event_id else [],
    )


def validate_binding(world,state,request,proposal):
    try:
        return request == request_for(world,state,proposal)
    except (ValueError,TypeError,KeyError):
        return False


def candidate(world,state,proposal):
    request_for(world,state,proposal)
    key,stage = proposal.payload.definition_id,proposal.payload.stage
    entity,spec,digest,source = _bound(world,state,key,stage)
    out = state.model_copy(deep=True)
    now,turn = op.clock(state),state.turn_index
    def store(ref,data):
        component = ComponentInstance(type_id=STATE,data=data.model_dump(mode="json"))
        existing = next((r for r in out.entity_states if r.ref == ref),None)
        if existing is None:
            out.entity_states.append(EntityState(ref=ref,components={STATE:component}))
        else:
            existing.components[STATE] = component
    if stage == "accept":
        common = dict(digest=digest,turn=turn,minute=now)
        if spec.operation in START:
            immediate = spec.operation == "apply"
            store(entity.ref,Instance(**common,due=now+(spec.delay_minutes or 0),
                status="active" if immediate else "pending",
                fired_turn=turn if immediate else None,fired_minute=now if immediate else None))
        else:
            target = row_for(world,state,spec.target_id)
            target_ref = EntityRef(kind=KIND,id=spec.target_id)
            if spec.operation == "reschedule":
                target.due = now+spec.delay_minutes
            else:
                target.status = "canceled" if spec.operation=="cancel" else "removed"
                target.finished_turn,target.finished_minute = turn,now
            store(target_ref,target)
            store(entity.ref,Receipt(**common))
    else:
        record = row_for(world,state,key)
        if stage == "fire":
            record.status = "active"
            record.fired_turn,record.fired_minute = turn,now
            record.fired_source_id = source.id if source else None
        else:
            record.status = "expired"
            record.finished_turn,record.finished_minute = turn,now
        store(entity.ref,record)
    return out


def canonical_event(world,state,proposal):
    request_for(world,state,proposal)
    key,stage = proposal.payload.definition_id,proposal.payload.stage
    entity,spec,_,source = _bound(world,state,key,stage)
    rid = occurrence(key,stage)
    labels = {"apply":"行动约束已生效","remove":"行动约束已解除","schedule":"已登记游戏时间计划",
              "cancel":"待执行计划已取消","reschedule":"待执行计划已改期","condition_watch":"已登记有限条件观察"}
    causes = [source.id] if source else []
    if stage != "accept" and any(e.id == occurrence(key) for e in state.events):
        causes.append(occurrence(key))
    if stage == "accept" and spec.operation in CONTROL and any(e.id == occurrence(spec.target_id) for e in state.events):
        causes.append(occurrence(spec.target_id))
    return WorldEventRecord(
        id=rid,source_action_id=rid,event_type="story_event",turn_index=state.turn_index,
        summary=("游戏时间计划触发行动约束" if stage=="fire" else "计划或行动约束到期" if stage=="expire" else labels[spec.operation]),
        importance=2,world_time=state.world_time,day_index=state.day_index,minute_of_day=state.minute_of_day,
        actor_ref=op.SYSTEM,target_refs=[entity.ref],caused_by_event_ids=list(dict.fromkeys(causes)),
        location_id=spec.location_id or (source.location_id if source else None),
        known_by_character_ids=list(dict.fromkeys([spec.actor_id,op.protagonist(world).id])),
    )
