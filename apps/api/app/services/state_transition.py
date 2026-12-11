from __future__ import annotations

import re
from hashlib import sha256
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from app.compat.legacy_entities import (
    validate_extension_entity_states,
)
from app.domain.actions import ActionRequest, ActionProposal
from app.domain.entities import EntityRef
from app.services.rule_engine import (
    RuleError, RulePackage, GradedActionRule, DirectedContestActionRule, MechanicsState, EntityState as MechanicsEntityState,
    RuleActionRequest, execute_action, resolve_objective_check, resolve_objective_work,
    resolve_objective_contest, read_contest_counters, resolve_present_gate,
    resolve_allocation_gate, is_v2_check, v2_check_inputs, check_replay_identity,
    protected_layered_keys, validate_layered_values,
    ReviewedCompositionActionRule,
    ReviewedEvolutionActionRule, ReviewedProductionActionRule,
)
from app.services.world_profile import resolve_world_profile
from app.services.inventory_transition import (
    bind_inventory_groups, inventory_proposal_json, settle_inventory_group,
)
from app.services.actor_evidence import fresh_plan_evidence
from app.services.flag_transition import bind_flag_groups, flag_proposal_json, settle_flag_group
from app.schemas import (
    EVENT_REFERENCE_FIELDS,
    FactionStateRecord,
    FactionActionProposal,
    NPCActionProposal,
    NPCPlanProposal,
    NPCInteractionProposal,
    NPCRelationshipChangeProposal,
    SimulationDecisionRecord,
    NPCMemoryRecord,
    NPCRelationshipRecord,
    NPCGoalRecord,
    NPCPlanRecord,
    NPCPlanStepRecord,
    NPCTravelRecord,
    WorldTaskRecord,
    RelationshipRecord,
    StateDelta,
    WorldDefinition,
    WorldEventRecord,
    WorldState,
    NPCPresenceRecord,
    NplCompositionObservation,
)

MAX_WORLD_EVENTS = 200
MAX_NPC_MEMORIES = 500
MAX_WORLD_TASKS = 100
MAX_INVENTORY_ITEMS = 100
MAX_WORLD_FLAGS = 200
CURRENT_WORLD_STATE_SCHEMA_VERSION = 20
STORY_THREAD_SCHEMA_VERSION = 14
PROGRESS_CHECKPOINT_SCHEMA_VERSION = 15
EVOLUTION_CHECKPOINT_SCHEMA_VERSION = 16
COMPOSITION_CHECKPOINT_SCHEMA_VERSION = 17
NPL_PROGRAM_INSTANCE_SCHEMA_VERSION = 18
NPL_EVENT_RELATION_SCHEMA_VERSION = 19
DIRECTOR_COOLDOWN_SCHEMA_VERSION = 20
_ID_PATTERN = re.compile(r"[^a-zA-Z0-9_-]+")


def _safe_id(value: str) -> str:
    return _ID_PATTERN.sub("-", value.strip()).strip("-_")[:64]


def _accepted_action_event_fields(request: ActionRequest) -> dict[str, object]:
    """Copy identity metadata only from the backend-bound accepted request.

    Callers invoke this after ActionExecutor accepts the action and the facade
    verifies its candidate snapshot. Legacy proposals and derived events do
    not pass through this helper.
    """
    return {
        "actor_ref": request.actor_ref,
        "target_refs": list(request.target_refs),
        "source_action_id": request.action_id,
    }



def _validated_rule_package(world: WorldDefinition) -> RulePackage | None:
    return resolve_world_profile(world.world_bible).rule_package


def _composition_recipe_digest(world, package, rule_id):
    from app.services.ure_composition_review import composition_review_digest
    return composition_review_digest(world, rule_id)


def _composition_activity_id(state, world, rule_id, actor_key, scope, attempt_id):
    """One in-flight activity per (scope, actor, recipe digest).

    Delegates to the single trusted derivation so F2 and F3 always agree by
    construction. A new explicit invocation with no unfinished activity starts a
    fresh one from the authorized attempt identity; an unfinished one is resumed.
    """
    from app.services.ure_composition_trusted import resolve_activity_id
    return resolve_activity_id(state, world, rule_id, actor_key, scope, attempt_id)


def _composition_prior(state, activity_id):
    """The cursor a new chunk continues from (empty for a fresh activity)."""
    if activity_id is None:
        return ()
    from app.services.ure_composition_checkpoint import decode_activities
    entry = decode_activities(state).get(activity_id)
    return () if entry is None else tuple(entry.cursor)


def _commit_composition_cursor(state, world, recomputed, activity_id, rule_id,
                               actor_key, scope, package, turn_index=None, *, dynamic_recipe=None):
    """Persist the resumable activity cursor in the SAME F3 transaction."""
    from app.services.ure_composition_checkpoint import (
        ActivityCheckpoint, decode_activities, encode_activities, upsert_activity,
    )
    if activity_id is None:
        return
    entries = decode_activities(state)
    prior = entries.get(activity_id)
    recipe_digest = (dynamic_recipe.structure_digest if dynamic_recipe is not None
                     else _composition_recipe_digest(world, package, rule_id))
    from app.services.ure_composition_trusted import _review_revision
    entry = ActivityCheckpoint(
        activity_id=activity_id, world_id=world.id, scope=scope,
        actor_key=actor_key, source_rule_id=rule_id,
        review_revision=(dynamic_recipe.dependency_digest if dynamic_recipe is not None else _review_revision(world)),
        recipe_id=recomputed.composed.result.recipe_id,
        recipe_digest=recipe_digest,
        dependency_digest=(dynamic_recipe.dependency_digest if dynamic_recipe is not None else recipe_digest),
        status=recomputed.status,
        cursor=tuple(recomputed.cursor_after),
        decisions=tuple(recomputed.composed.branch_decisions),
        skipped=tuple(recomputed.composed.skipped),
        continuation=_continuation_from_cursor(recomputed.cursor_after),
        windows=tuple(recomputed.composed.node_windows),
        baseline_minute=(prior.baseline_minute if prior is not None
                         else recomputed.baseline_minute),
        elapsed_minutes=((prior.elapsed_minutes if prior is not None else 0)
                         + recomputed.elapsed_minutes),
        turn_index=(recomputed.baseline_state.turn_index + 1
                    if turn_index is None else turn_index),
        pending_decision=None,
        stop_reason=recomputed.composed.stop_reason[:240],
    )
    entries[activity_id] = entry
    encode_activities(entries, state, pinned=(activity_id,))


def _continuation_from_cursor(cursor):
    """Per-node settled instance counts derived from the canonical cursor."""
    counts = {}
    for key in cursor:
        node_id = key.split("#", 1)[0]
        counts[node_id] = counts.get(node_id, 0) + 1
    return tuple(sorted(counts.items()))


def _composition_trace(recomputed, activity_id):
    """Bounded public correlation for the accepted parent event."""
    from app.services.ure_composition_receipts import composition_event_trace
    composed = recomputed.composed
    from app.services.ure_composition_receipts import CompositionAuditBundle
    # Build a temporary bundle-shaped view purely for the public trace; no
    # private baseline or receipts leak because the trace is derived fields only.
    trace = (f"【URE Composition-v2；status={recomputed.status}；"
             f"outcome={recomputed.outcome}；nodes={len(composed.receipts)}；"
             f"minutes={recomputed.elapsed_minutes}；"
             f"cursor={len(recomputed.cursor_after)}")
    parts = [trace]
    for receipt in composed.receipts:
        if receipt.operation in ("check", "contest") and receipt.family_commitment:
            grade = receipt.grade or receipt.outcome or "-"
            parts.append(f"{receipt.node_id}:{receipt.family}:{grade}:"
                         f"{receipt.family_commitment[:16]}")
    return "；".join(parts) + "】"


def _append_composition_child_events(
    state, recomputed, request, *, event_id, actor, participants, known_by,
    event_location_id, world_time, day_index, minute_of_day, importance,
):
    """Append exactly one trusted child event per accepted audited instance.

    The parent is the reserved backend-only ``turn-N-composition-v2-<digest>``
    event. Each accepted Check/Contest instance owns one deterministic child id
    under it, carries the family-derived bounded summary from the typed receipt,
    and is causally linked to the parent through the existing
    ``caused_by_event_ids``/``source_action_id`` evidence fields. No public event
    schema is added, and a skipped/refused instance has no receipt so it produces
    no event.
    """
    if event_id is None:
        return ()
    from app.domain.entities import EntityRef
    child_ids = []
    for receipt in recomputed.composed.receipts:
        if receipt.operation not in ("check", "contest") or receipt.event_id is None:
            continue
        child_id = receipt.event_id
        start = receipt.start_minute
        if start is None:
            child_day, child_minute, child_time = day_index, minute_of_day, world_time
        else:
            child_day = start // 1440 + 1
            child_minute = start % 1440
            child_time = _format_world_time(child_day, child_minute)
        targets = []
        child_participants = list(participants)
        if receipt.target_key:
            kind, identifier = receipt.target_key.split(":", 1)
            targets.append(EntityRef(kind=kind, id=identifier))
            if kind == "character" and identifier not in child_participants:
                child_participants.append(identifier)
        child_participants = list(dict.fromkeys(child_participants))[:12]
        # The audited instance's audience is exactly its participants: the acting
        # character and the reviewed target. It never inherits co-present
        # bystanders of the whole turn window.
        child_known_by = list(child_participants)
        summary = receipt.summary or _composition_trace(recomputed, None)
        state.events.append(WorldEventRecord(
            id=child_id, turn_index=state.turn_index + 1, summary=summary[:500],
            location_id=event_location_id,
            participant_character_ids=child_participants,
            known_by_character_ids=child_known_by,
            event_type="rule_action", world_time=child_time,
            day_index=child_day, minute_of_day=child_minute,
            importance=importance, caused_by_event_ids=[event_id],
            actor_ref=request.actor_ref, target_refs=targets,
            source_action_id=child_id,
        ))
        child_ids.append(child_id)
    return tuple(child_ids)


def migrate_world_state(
    world: WorldDefinition,
    raw_state: dict[str, object] | WorldState,
) -> tuple[WorldState, bool]:
    """Idempotently upgrade legacy JSON snapshots to the current WorldState schema."""
    if isinstance(raw_state, WorldState):
        state = raw_state.model_copy(deep=True)
        source_version = state.schema_version
        had_entity_states = True
        had_story_threads = source_version >= STORY_THREAD_SCHEMA_VERSION
        had_progress_checkpoints = source_version >= PROGRESS_CHECKPOINT_SCHEMA_VERSION
        had_evolution_checkpoints = source_version >= EVOLUTION_CHECKPOINT_SCHEMA_VERSION
        had_composition_checkpoints = (
            source_version >= COMPOSITION_CHECKPOINT_SCHEMA_VERSION)
        had_npl_program_instances = source_version >= NPL_PROGRAM_INSTANCE_SCHEMA_VERSION
        had_npl_event_relations = source_version >= NPL_EVENT_RELATION_SCHEMA_VERSION
        had_director_policy = source_version >= DIRECTOR_COOLDOWN_SCHEMA_VERSION
        if source_version < STORY_THREAD_SCHEMA_VERSION:
            # A same-named key in a legacy snapshot was an ignored extension,
            # not an accepted F7 thread record. Never promote it during upgrade.
            state.story_threads = []
        if source_version < PROGRESS_CHECKPOINT_SCHEMA_VERSION:
            state.ure_progress_checkpoints_json = None
        if source_version < EVOLUTION_CHECKPOINT_SCHEMA_VERSION:
            state.ure_evolution_checkpoints_json = None
        if source_version < COMPOSITION_CHECKPOINT_SCHEMA_VERSION:
            # A v16 snapshot that self-claims this previously unknown field is
            # not an authoritative resumable cursor. Drop it on upgrade.
            state.ure_composition_checkpoints_json = None
        if source_version < NPL_PROGRAM_INSTANCE_SCHEMA_VERSION:
            # A pre-v18 snapshot cannot promote a same-named extra into an
            # F7-linked process identity or waiting cursor.
            state.npl_program_instances = []
        if source_version < NPL_EVENT_RELATION_SCHEMA_VERSION:
            # A pre-v19 snapshot cannot promote an unknown event-relation ledger.
            state.npl_event_relations = []
        if source_version < DIRECTOR_COOLDOWN_SCHEMA_VERSION:
            state.director_last_intervention_minute = 0
            state.director_last_intervention_turn = 0
            state.director_cooldown_until_minute = 0
    else:
        if not isinstance(raw_state, dict):
            raise ValueError("WorldState snapshot must be a JSON object")
        source_version = raw_state.get("schema_version", 1)
        if type(source_version) is not int:
            raise ValueError("WorldState schema_version must be an integer")
        had_entity_states = "entity_states" in raw_state
        had_story_threads = (
            source_version >= STORY_THREAD_SCHEMA_VERSION and "story_threads" in raw_state
        )
        had_progress_checkpoints = (
            source_version >= PROGRESS_CHECKPOINT_SCHEMA_VERSION
            and "ure_progress_checkpoints_json" in raw_state
        )
        had_evolution_checkpoints = (
            source_version >= EVOLUTION_CHECKPOINT_SCHEMA_VERSION
            and "ure_evolution_checkpoints_json" in raw_state
        )
        had_composition_checkpoints = (
            source_version >= COMPOSITION_CHECKPOINT_SCHEMA_VERSION
            and "ure_composition_checkpoints_json" in raw_state
        )
        had_npl_program_instances = (
            source_version >= NPL_PROGRAM_INSTANCE_SCHEMA_VERSION
            and "npl_program_instances" in raw_state
        )
        had_npl_event_relations = (
            source_version >= NPL_EVENT_RELATION_SCHEMA_VERSION
            and "npl_event_relations" in raw_state
        )
        had_director_policy = (
            source_version >= DIRECTOR_COOLDOWN_SCHEMA_VERSION
            and all(key in raw_state for key in (
                "director_last_intervention_minute", "director_last_intervention_turn",
                "director_cooldown_until_minute",
            ))
        )
        rejected_legacy = set()
        if source_version < STORY_THREAD_SCHEMA_VERSION:
            rejected_legacy.add("story_threads")
        if source_version < PROGRESS_CHECKPOINT_SCHEMA_VERSION:
            rejected_legacy.add("ure_progress_checkpoints_json")
        if source_version < EVOLUTION_CHECKPOINT_SCHEMA_VERSION:
            rejected_legacy.add("ure_evolution_checkpoints_json")
        if source_version < COMPOSITION_CHECKPOINT_SCHEMA_VERSION:
            rejected_legacy.add("ure_composition_checkpoints_json")
        if source_version < NPL_PROGRAM_INSTANCE_SCHEMA_VERSION:
            rejected_legacy.add("npl_program_instances")
        if source_version < NPL_EVENT_RELATION_SCHEMA_VERSION:
            rejected_legacy.add("npl_event_relations")
        if source_version < DIRECTOR_COOLDOWN_SCHEMA_VERSION:
            rejected_legacy.update({"director_last_intervention_minute", "director_last_intervention_turn",
                                    "director_cooldown_until_minute"})
        if rejected_legacy.intersection(raw_state):
            raw_state = {key: value for key, value in raw_state.items()
                         if key not in rejected_legacy}
        if source_version < 13 and isinstance(raw_state.get("events"), list):
            # These keys were not part of the old wire contract. Do not
            # promote ignored legacy extras into authoritative metadata.
            raw_state = {
                **raw_state,
                "events": [
                    {key: value for key, value in event.items() if key not in EVENT_REFERENCE_FIELDS}
                    if isinstance(event, dict) else event
                    for event in raw_state["events"]
                ],
            }
        state = WorldState.model_validate(raw_state)

    if source_version > CURRENT_WORLD_STATE_SCHEMA_VERSION:
        raise ValueError(
            "WorldState was created by a newer Eden version and cannot be downgraded safely"
        )

    migrated = (
        source_version < CURRENT_WORLD_STATE_SCHEMA_VERSION
        or not had_entity_states
        or not had_story_threads
        or not had_progress_checkpoints
        or not had_evolution_checkpoints
        or not had_composition_checkpoints
        or not had_npl_program_instances
        or not had_npl_event_relations
        or not had_director_policy
    )
    for event in state.events:
        if event.sync_legacy_event_refs(legacy_only=source_version < 13):
            migrated = True
    # Pydantic's event validator may already have repaired a stale projection
    # during parsing. Compare the wire fields so that the repository also
    # persists that repair, rather than repeating it on every read.
    if isinstance(raw_state, dict) and source_version == CURRENT_WORLD_STATE_SCHEMA_VERSION:
        raw_events = raw_state.get("events", [])
        for raw_event, event in zip(raw_events, state.events):
            projected = event.model_dump(mode="json", include=EVENT_REFERENCE_FIELDS)
            if not isinstance(raw_event, dict) or any(
                key not in raw_event or raw_event[key] != value
                for key, value in projected.items()
            ):
                migrated = True
                break
    if source_version < 20 and any(row.ref.kind in {"custom_mechanism", "abstract_market"} or
            {"eden_npl3_mechanism_state", "eden_npl3_runtime_definition"} & set(row.components)
            for row in state.entity_states):
        raise ValueError("legacy snapshot cannot supply NPL3 authority")
    state.schema_version = CURRENT_WORLD_STATE_SCHEMA_VERSION
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    validate_extension_entity_states(world, state)
    from app.services.npl_entity_capabilities import validate_lifecycle_snapshot
    validate_lifecycle_snapshot(world, state)
    from app.services.npl_social_information import validate_snapshot as validate_n03_snapshot
    validate_n03_snapshot(world, state)
    from app.services.npl_environment_task import validate_snapshot as validate_n04_snapshot
    validate_n04_snapshot(world, state)
    from app.services.npl_constraints_scheduling import validate_snapshot as validate_n05_snapshot
    validate_n05_snapshot(world, state)
    from app.services.npl_dsl_compiler import validate_snapshot as validate_n06_snapshot
    validate_n06_snapshot(world, state)
    from app.services.npl3_mechanism import validate_snapshot as validate_npl3_snapshot
    validate_npl3_snapshot(world, state)
    return state, migrated


def _ensure_entity_attributes(
    state: WorldState, world: WorldDefinition, package: RulePackage
) -> list[str]:
    """Initialize and sanitize generic attributes without replacing saved values."""
    warnings: list[str] = []
    valid_entities = {
        *(
            EntityRef(kind="character", id=item.id).storage_key
            for item in world.world_bible.characters
        ),
        *(
            EntityRef(kind="faction", id=item.id).storage_key
            for item in world.world_bible.factions
        ),
    }
    retained: dict[str, dict[str, int | bool | str]] = {}
    for entity_id in sorted(valid_entities):
        current = state.entity_attributes.get(entity_id, {})
        values: dict[str, int | bool | str] = {}
        for attribute_id, spec in package.attributes.items():
            value = current.get(attribute_id, spec.default)
            try:
                spec.check(value)
            except RuleError:
                value = spec.default
                warnings.append(f"实体 {entity_id} 的属性 {attribute_id} 无效，已恢复默认值。")
            values[attribute_id] = value
        if values:
            retained[entity_id] = values
    state.entity_attributes = retained
    return warnings[:20]


def _character_id_by_name(world: WorldDefinition, name: str) -> str | None:
    for character in world.world_bible.characters:
        if character.name.strip() == name.strip():
            return character.id
    return None


def _format_world_time(day_index: int, minute_of_day: int) -> str:
    hour, minute = divmod(minute_of_day, 60)
    return f"第 {day_index} 天 {hour:02d}:{minute:02d}"


def resolve_npc_presence(
    world: WorldDefinition,
    day_index: int,
    minute_of_day: int,
    npc_travel: list[NPCTravelRecord] | None = None,
    *, life_state=None,
):
    """Resolve schedule presence, overridden by the latest persistent NPC journey."""
    weekday = (day_index - 1) % 7
    absolute_minute = (day_index - 1) * 1440 + minute_of_day
    locations_by_id = {item.id: item for item in world.world_bible.locations}
    latest_travel: dict[str, NPCTravelRecord] = {}
    for travel in npc_travel or []:
        if travel.departure_absolute_minute > absolute_minute:
            continue
        previous = latest_travel.get(travel.character_id)
        if previous is None or travel.departure_absolute_minute > previous.departure_absolute_minute:
            latest_travel[travel.character_id] = travel

    from app.services.npl3_life import dead_ids
    unavailable=dead_ids(world,life_state,absolute_minute) if life_state is not None else set()
    presence = []
    for character in world.world_bible.characters:
        if character.id in unavailable:
            continue
        travel = latest_travel.get(character.id)
        if travel:
            next_schedule_start: int | None = None
            arrival_day_zero = travel.arrival_absolute_minute // 1440
            for day_zero in range(arrival_day_zero, arrival_day_zero + 8):
                scheduled_weekday = day_zero % 7
                for entry in character.daily_schedule:
                    if entry.weekdays and scheduled_weekday not in entry.weekdays:
                        continue
                    scheduled_start = day_zero * 1440 + entry.start_minute
                    if (
                        entry.location_id in locations_by_id
                        and scheduled_start >= travel.arrival_absolute_minute
                        and scheduled_start > travel.departure_absolute_minute
                        and (next_schedule_start is None or scheduled_start < next_schedule_start)
                    ):
                        next_schedule_start = scheduled_start
            resume_schedule = (
                next_schedule_start is not None
                and absolute_minute >= next_schedule_start
            )
            if not resume_schedule:
                destination = locations_by_id.get(travel.to_location_id)
                if absolute_minute < travel.arrival_absolute_minute:
                    # A traveler is not physically present at either endpoint.
                    continue
                presence.append(NPCPresenceRecord(
                    character_id=character.id,
                    location_id=travel.to_location_id,
                    activity=f"已抵达{destination.name if destination else travel.to_location_id}",
                ))
                continue

        if absolute_minute==480 and world.opening_location_id in locations_by_id and character.id in world.opening_present_ids:
            presence.append(NPCPresenceRecord(character_id=character.id,location_id=world.opening_location_id,activity="开场在场"))
            continue
        matching = [
            entry for entry in character.daily_schedule
            if entry.start_minute <= minute_of_day < entry.end_minute
            and (not entry.weekdays or weekday in entry.weekdays)
            and entry.location_id in locations_by_id
        ]
        if matching:
            entry = sorted(matching, key=lambda item: (item.start_minute, item.id))[0]
            presence.append(NPCPresenceRecord(
                character_id=character.id,
                location_id=entry.location_id,
                activity=entry.activity,
            ))
    return presence


def _resolve_causal_event_ids(
    proposed_ids: list[str],
    source_event_ids: dict[str, str],
    events: list[WorldEventRecord],
    participant_ids: list[str],
    warnings: list[str],
    *,
    evidence_is_trusted: Callable[[WorldEventRecord], bool] | None = None,
    not_after_absolute_minute: int | None = None,
    source_resolver: Callable[[str], WorldEventRecord | None] | None = None,
) -> list[str]:
    """Keep existing, trusted, known causes that do not postdate the event."""
    events_by_id = {event.id: event for event in events}
    participants = set(participant_ids)
    resolved: list[str] = []
    for proposed_id in proposed_ids:
        key = proposed_id.strip()
        event_id = source_event_ids.get(key) or (key if key in events_by_id else None)
        source = (source_resolver(key) if source_resolver is not None
                  else events_by_id.get(event_id) if event_id else None)
        if source is None:
            warnings.append("忽略了不存在的因果来源事件。")
            continue
        if evidence_is_trusted is not None and not evidence_is_trusted(source):
            warnings.append("忽略了未来事件或非本次回合接纳的因果来源事件。")
            continue
        source_absolute_minute = (source.day_index - 1) * 1440 + source.minute_of_day
        if (
            not_after_absolute_minute is not None
            and source_absolute_minute > not_after_absolute_minute
        ):
            warnings.append("忽略了发生时间晚于当前事件的因果来源事件。")
            continue
        if not participants.intersection(source.known_by_character_ids):
            warnings.append("忽略了参与人物均不知情的因果来源事件。")
            continue
        if source.id not in resolved:
            resolved.append(source.id)
    return resolved[:8]


@dataclass(frozen=True)
class ProposalAcceptance:
    """Invocation-local receipt: list ordinal disambiguates even duplicate model IDs."""

    kind: Literal[
        "story_event", "npc_interaction", "faction_action", "rule_action",
        "player_relationship", "inventory_addition", "inventory_removal", "flag_set", "flag_remove",
        "npc_memory", "npc_goal_update", "task_update",
        "npc_plan_creation", "npc_plan_status", "npc_plan_action",
    ]
    proposal_index: int
    event_id: str


@dataclass(frozen=True)
class EventAcceptance(ProposalAcceptance):
    """Actual occurrence and direct source evidence, not an inferred text match."""
    proposal_json: str
    event_json: str
    source_events: tuple[tuple[str, str], ...]
    claims_complete: bool


@dataclass(frozen=True)
class RuleActionAcceptance(ProposalAcceptance):
    """Trusted execution correlation and outcome, not a model-supplied rule ID."""

    rule_id: str
    action_id: str
    execution_proposal_id: str
    proposal_json: str
    outcome: Literal["success", "partial", "failure"]
    event_summary: str
    actor_key: str
    target_keys: tuple[str, ...]
    location_id: str | None
    event_json: str
    attribute_deltas: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class PlayerRelationshipAcceptance(ProposalAcceptance):
    """Receipt for one accepted player-to-character effect, bound to its source occurrence."""

    proposal_json: str
    character_id: str
    source_event_json: str
    score_after: int
    label_after: str
    note_after: str


@dataclass(frozen=True)
class InventoryAcceptance(ProposalAcceptance):
    """Exact source occurrence and settled effect for final narrative reconciliation."""

    proposal_json: str
    source_proposal_index: int
    source_event_json: str
    item_id: str
    after_item_json: str | None


@dataclass(frozen=True)
class FlagAcceptance(ProposalAcceptance):
    """Exact proposal, source occurrence and resulting flag value/absence."""

    proposal_json: str
    source_proposal_index: int
    source_event_json: str
    key: str
    after_value: str | None


@dataclass(frozen=True)
class PostEventAcceptance(ProposalAcceptance):
    """Actual accepted post-event effect; the source may be historical."""

    proposal_json: str
    record_key: tuple[str, ...]
    record_json: str
    source_event_json: str


@dataclass(frozen=True)
class NPCPlanActionAcceptance(PostEventAcceptance):
    """Accepted action event, prerequisite evidence and settled plan/travel."""
    evidence_event_id: str
    evidence_event_json: str
    travel_json: str | None


@dataclass(frozen=True)
class GradedAuditCapture:
    """Private accepted F3 evidence; never a narrative receipt or public schema."""

    request: ActionRequest = field(repr=False)
    proposal: ActionProposal = field(repr=False)
    receipt: object = field(repr=False)
    after_attributes: dict = field(repr=False)
    minutes: int
    event_id: str


@dataclass(frozen=True)
class ContestAuditCapture:
    """Private accepted invocation evidence, not a wire response."""
    request: ActionRequest = field(repr=False)
    proposal: ActionProposal = field(repr=False)
    candidate: object = field(repr=False)
    candidate_state: WorldState = field(repr=False)
    minutes: int
    event_id: str


@dataclass(frozen=True)
class CompositionAuditCapture:
    """Private accepted U10 evidence for one composed turn, not a wire response.

    Carries the *claim* the executor produced. The repository never trusts these
    fields: it re-reads the stored pre-turn state, re-settles the recipe, and
    compares every result before the bundle is written.
    """
    rule_id: str
    activity_id: str
    baseline_minute: int
    status: str
    outcome: str
    minutes: int
    request: ActionRequest = field(repr=False)
    candidate_state: WorldState = field(repr=False)
    budget_minutes: int = 720
    cursor_before: tuple[str, ...] = ()
    event_id: str = ""
    dynamic_recipe: object | None = field(default=None, repr=False)


@dataclass(frozen=True)
class ProposalTransitionOutcome:
    """Internal accepted result with invocation-local event receipts."""

    state: WorldState
    warnings: tuple[str, ...]
    receipts: tuple[ProposalAcceptance, ...]
    status: Literal["accepted", "rejected"]
    dispatch_event_ids: frozenset[str] = frozenset()
    accepted_expiry_events: tuple[str, ...] = ()
    graded_audits: tuple[GradedAuditCapture, ...] = field(default=(), repr=False)
    contest_audits: tuple[ContestAuditCapture, ...] = field(default=(), repr=False)
    composition_audits: tuple[CompositionAuditCapture, ...] = field(default=(), repr=False)



@dataclass(frozen=True)
class SocialSimulationProposal:
    """Bounded internal JEV intent batch, never a candidate WorldState."""

    evaluated_turn: int
    evaluated_day: int
    evaluated_minute: int
    base_digest: str
    decisions: tuple[SimulationDecisionRecord, ...] = ()
    npc_actions: tuple[NPCActionProposal, ...] = ()
    faction_actions: tuple[FactionActionProposal, ...] = ()
    npc_interactions: tuple[NPCInteractionProposal, ...] = ()
    npc_relationship_changes: tuple[NPCRelationshipChangeProposal, ...] = ()
    warnings: tuple[str, ...] = ()
    npc_plan_creations: tuple[NPCPlanProposal, ...] = ()
    npc_opportunity_claims: tuple[ActionProposal, ...] = ()
    npc_recipe_admissions: tuple[NPCPlanProposal, ...] = ()


def _historical_event_rejection(current_state: WorldState) -> str | None:
    """Return the existing historical graph rejection reason, before migration."""
    event_ids = [event.id for event in current_state.events]
    if len(event_ids) != len(set(event_ids)):
        return "当前 WorldState 包含重复的历史事件 ID，已拒绝本次状态转移。"
    events_by_id = {event.id: event for event in current_state.events}
    visiting_event_ids: set[str] = set()
    visited_event_ids: set[str] = set()

    def has_historical_causal_cycle(event_id: str) -> bool:
        if event_id in visiting_event_ids:
            return True
        if event_id in visited_event_ids:
            return False
        visiting_event_ids.add(event_id)
        for cause_id in events_by_id[event_id].caused_by_event_ids:
            if (
                cause_id in events_by_id
                and has_historical_causal_cycle(cause_id)
            ):
                return True
        visiting_event_ids.remove(event_id)
        visited_event_ids.add(event_id)
        return False

    if any(
        has_historical_causal_cycle(event_id)
        for event_id in events_by_id
    ):
        return "当前 WorldState 的历史事件因果关系包含循环，已拒绝本次状态转移。"
    for child_event in current_state.events:
        child_absolute_minute = (
            (child_event.day_index - 1) * 1440 + child_event.minute_of_day
        )
        for parent_event_id in child_event.caused_by_event_ids:
            parent_event = events_by_id.get(parent_event_id)
            if parent_event is None:
                continue
            parent_absolute_minute = (
                (parent_event.day_index - 1) * 1440 + parent_event.minute_of_day
            )
            if parent_absolute_minute > child_absolute_minute:
                return "当前 WorldState 的历史因果边引用了晚于子事件的父事件，已拒绝本次状态转移。"
    return None


def accepted_action_actors(
    state: WorldState, event_type: str, actor_kind: str, turn_index: int,
) -> set[str]:
    """Accepted actor identities, including prior facade calls in this turn."""
    return {
        event.actor_ref.id for event in state.events
        if event.turn_index == turn_index and event.event_type == event_type
        and event.actor_ref is not None and event.actor_ref.kind == actor_kind
    }


def social_proposal_base_digest(state: WorldState) -> str:
    """Bind internal background intents to the exact detached candidate snapshot."""
    return sha256(state.model_dump_json().encode("utf-8")).hexdigest()


def _retain_transition_events(
    state: WorldState, turn_index: int, protected_v2_ids: frozenset[str] | set[str] = frozenset(),
) -> set[str]:
    """Bounded ledger; retain accepted current-turn v2 replay evidence first."""
    current_action_ids = {
        event.id for event in state.events
        if event.turn_index == turn_index
        and event.event_type in {"npc_action", "faction_action"}
        and event.actor_ref is not None
    }
    protected_v2 = {event.id for event in state.events
                    if event.id in protected_v2_ids and event.turn_index == turn_index
                    and event.event_type == "rule_action"}
    from app.services.npl_constraints_scheduling import retained_n10_fire_ids
    fire_pins = retained_n10_fire_ids(state)
    if len(state.events) > MAX_WORLD_EVENTS and (current_action_ids or protected_v2 or fire_pins):
        # The current v2 rule-action limit is one. Preserve its accepted proof
        # before filling the remaining slots with existing action identities.
        keep = set(protected_v2) | fire_pins
        remaining = MAX_WORLD_EVENTS - len(keep)
        if remaining:
            keep.update([
                event.id for event in state.events if event.id in current_action_ids
                and event.id not in keep
            ][-remaining:])
        remaining = MAX_WORLD_EVENTS - len(keep)
        if remaining:
            keep.update([
                event.id for event in state.events if event.id not in keep
            ][-remaining:])
        state.events = [event for event in state.events if event.id in keep]
    else:
        state.events = state.events[-MAX_WORLD_EVENTS:]
    retained_event_ids = {event.id for event in state.events}
    state.npl_event_relations = [
        row for row in state.npl_event_relations
        if row.source_event_id in retained_event_ids
        and row.target_event_id in retained_event_ids
    ]
    for event in state.events:
        event.caused_by_event_ids = [
            event_id for event_id in event.caused_by_event_ids
            if event_id in retained_event_ids
        ]
    return retained_event_ids


def _prune_retained_evidence(state: WorldState, retained: set[str]) -> None:
    """The ordinary F3 reference pruning contract, also used by N05 appends."""
    state.npl_event_relations = [
        row for row in state.npl_event_relations
        if row.source_event_id in retained and row.target_event_id in retained
    ]
    state.npc_memories = [m for m in state.npc_memories if m.source_event_id in retained][-MAX_NPC_MEMORIES:]
    for row in (*state.npc_goals, *state.npc_plans, *state.faction_states,
                *state.faction_relations, *state.npc_relationships):
        if row.last_event_id and row.last_event_id not in retained:
            row.last_event_id = ""
    for plan in state.npc_plans:
        for step in plan.steps:
            if step.last_event_id and step.last_event_id not in retained:
                step.last_event_id = ""
    for task in state.tasks:
        task.related_event_ids = [key for key in task.related_event_ids if key in retained]
    for travel in state.npc_travel:
        if travel.departure_event_id and travel.departure_event_id not in retained:
            travel.departure_event_id = ""
        if travel.arrival_event_id and travel.arrival_event_id not in retained:
            travel.arrival_event_id = ""
    for relationship in state.relationships:
        relationship.evidence_event_ids = [key for key in relationship.evidence_event_ids if key in retained]


class StateTransitionService:
    """Own deterministic acceptance of game-state changes.

    The legacy delta entry point is the migration seam for existing callers.
    It validates proposals through the existing handlers and accepts effects once;
    it is not an API for directly persisting an ActionExecutionResult candidate.
    """

    @staticmethod
    def apply_director_opportunity(world: WorldDefinition, current_state: WorldState, proposal):
        """Accept one exact same-revision system opening, not a new turn.

        The only caller is the post-social local director. No model StateDelta,
        new clock, knowledge propagation, recursive dispatch or persistence here.
        """
        from app.domain.actions import ActionRequest, OpportunityOpenPayload
        from app.services.action_executor import ActionExecutor
        from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
        from app.services.opportunity_rules import (
            SYSTEM, config_for, event_id, protagonist, snapshot_digest, canonical_opening_event,
        )
        from app.services.npl_capability_registry import dispatch_standalone
        from app.services.director_policy import director_cooldown_active, record_director_intervention
        if (not isinstance(proposal.payload, OpportunityOpenPayload)
                or director_cooldown_active(current_state)):
            return current_state, None
        if (proposal.payload.base_digest != snapshot_digest(current_state)
                or _historical_event_rejection(current_state) is not None):
            return current_state, None
        key = proposal.payload.opportunity_id
        try:
            entity, spec, rule = config_for(world, key)
            player = protagonist(world)
            occurrence = event_id(key, current_state.turn_index)
            request = ActionRequest(
                action_id=occurrence, intent="open configured optional opportunity",
                actor_ref=SYSTEM, target_refs=[entity.ref],
                location_ref=EntityRef(kind="location", id=spec.location_id),
                requested_by="system", expected_turn_index=current_state.turn_index,
            )
            context = build_action_validation_context(world, current_state)
            checks = validate_action_preconditions(context, request, proposal)
            result = ActionExecutor().execute(context, request, proposal, checks)
            if result.status != "accepted" or result.outcome != "success" or result.consumed_minutes:
                return current_state, None
            expected = dispatch_standalone(world, current_state, request, proposal)
            if result.candidate_state != expected or player is None:
                return current_state, None
            event = canonical_opening_event(world, current_state, key)
            expected.events.append(event)
            record_director_intervention(expected)
            validate_extension_entity_states(world, expected)
            from app.services.npl_entity_capabilities import validate_lifecycle_snapshot
            validate_lifecycle_snapshot(world, expected)
            if len(expected.events) > MAX_WORLD_EVENTS or _historical_event_rejection(expected) is not None:
                return current_state, None
            return expected, event
        except (ValueError, TypeError, KeyError):
            return current_state, None

    @staticmethod
    def apply_reviewed_constraint_schedule(world: WorldDefinition, current_state: WorldState, proposal):
        """F3 commits only the independently recomputed N05 stage and exact receipt."""
        from app.domain.actions import ConstraintSchedulePayload
        from app.services.action_executor import ActionExecutor
        from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
        from app.services.npl_constraints_scheduling import request_for, candidate, canonical_event, validate_snapshot
        if (not isinstance(proposal.payload, ConstraintSchedulePayload)
                or _historical_event_rejection(current_state) is not None):
            return current_state, None
        try:
            request = request_for(world, current_state, proposal)
            context = build_action_validation_context(world, current_state)
            checks = validate_action_preconditions(context, request, proposal)
            result = ActionExecutor().execute(context, request, proposal, checks)
            expected = candidate(world, current_state, proposal)
            if (not checks.is_valid or result.status != "accepted"
                    or result.outcome != "success" or result.consumed_minutes
                    or result.candidate_state != expected):
                return current_state, None
            event = canonical_event(world, current_state, proposal)
            expected.events.append(event)
            if len(expected.events) > MAX_WORLD_EVENTS:
                # Reuse the canonical bounded ledger; never evict an
                # already accepted occurrence in this invocation to make
                # room for a new scheduled effect.
                current_ids = {e.id for e in expected.events if e.turn_index == expected.turn_index}
                protected_rules = {e.id for e in expected.events
                                   if e.turn_index == expected.turn_index and e.event_type == "rule_action"}
                retained = _retain_transition_events(expected, expected.turn_index, protected_rules)
                if not current_ids.issubset(retained):
                    return current_state, None
                _prune_retained_evidence(expected, retained)
                # Existing lifecycle/closure authority must survive this
                # extra bounded retention operation unchanged.
                migrate_world_state(world, expected)
                from app.services import opportunity_rules
                for entity in opportunity_rules.definitions(world):
                    if any(row.ref == entity.ref for row in expected.entity_states):
                        _, spec, _ = opportunity_rules.config_for(world, entity.ref.id)
                        opportunity_rules.read_record(world, expected, entity.ref.id, spec)
            validate_extension_entity_states(world, expected)
            validate_snapshot(world, expected)
            if len(expected.events) > MAX_WORLD_EVENTS or _historical_event_rejection(expected) is not None:
                return current_state, None
            return expected, next(e for e in expected.events if e.id == event.id)
        except (ValueError, TypeError, KeyError, StopIteration):
            return current_state, None

    @staticmethod
    def apply_director_dynamic_recipe(
        world: WorldDefinition, current_state: WorldState, candidate: WorldState,
        receipt_ids: tuple[str, ...],
    ):
        """Stamp one N13 accepted composition as one Director intervention.

        N08 has already recomputed every primitive through its owning F3
        handler on detached state. This final F3 seam verifies the exact new
        receipt set and records one policy cooldown for the complete recipe.
        """
        from app.services.director_policy import (
            director_cooldown_active, record_director_intervention,
        )
        from app.services.npl_social_information import validate_snapshot as validate_n03_snapshot
        from app.services.npl_environment_task import validate_snapshot as validate_n04_snapshot
        from app.services.npl_constraints_scheduling import validate_snapshot as validate_n05_snapshot
        from app.services.npl_dsl_compiler import validate_snapshot as validate_n06_snapshot
        if (not isinstance(candidate, WorldState)
                or director_cooldown_active(current_state)
                or candidate.turn_index != current_state.turn_index
                or type(receipt_ids) is not tuple or not receipt_ids
                or any(type(value) is not str or not value for value in receipt_ids)
                or len(receipt_ids) != len(set(receipt_ids))
                or _historical_event_rejection(current_state) is not None):
            return current_state, ()
        prior_ids = {event.id for event in current_state.events}
        new_events = tuple(event for event in candidate.events if event.id not in prior_ids)
        if (len(new_events) != len(receipt_ids)
                or {event.id for event in new_events} != set(receipt_ids)
                or any(event.id in prior_ids for event in new_events)
                or len(candidate.events) > MAX_WORLD_EVENTS
                or _historical_event_rejection(candidate) is not None):
            return current_state, ()
        expected = candidate.model_copy(deep=True)
        record_director_intervention(expected)
        try:
            validate_extension_entity_states(world, expected)
            # N13 composes independently owned N03/N04/N05 effects. Each
            # owner validates its own durable state and receipt invariants;
            # N06 validates the program-definition boundary, not those
            # runtime records, so all four validators are required here.
            validate_n03_snapshot(world, expected)
            validate_n04_snapshot(world, expected)
            validate_n05_snapshot(world, expected)
            validate_n06_snapshot(world, expected)
        except (ValueError, TypeError, KeyError):
            return current_state, ()
        if _historical_event_rejection(expected) is not None:
            return current_state, ()
        return expected, new_events

    @staticmethod
    def apply_reviewed_environment_task(world: WorldDefinition, current_state: WorldState, proposal):
        """Recompute the exact N04 detached result before accepting its receipt."""
        from app.domain.actions import EnvironmentTaskPayload
        from app.services.action_executor import ActionExecutor
        from app.services.action_preconditions import (
            build_action_validation_context, validate_action_preconditions,
        )
        from app.services.npl_environment_task import (
            request_for, candidate, canonical_event, validate_snapshot,
        )
        if (not isinstance(proposal.payload, EnvironmentTaskPayload)
                or _historical_event_rejection(current_state) is not None):
            return current_state, None
        try:
            request = request_for(world, current_state, proposal)
            context = build_action_validation_context(world, current_state)
            checks = validate_action_preconditions(context, request, proposal)
            result = ActionExecutor().execute(context, request, proposal, checks)
            expected = candidate(world, current_state, proposal)
            if (not checks.is_valid or result.status != "accepted"
                    or result.outcome != "success" or result.consumed_minutes
                    or result.candidate_state != expected):
                return current_state, None
            event = canonical_event(world, current_state, proposal)
            expected.events.append(event)
            # N04 environment consequences are natural simulation effects,
            # not Director interventions; they must not start the N12 cooldown.
            validate_extension_entity_states(world, expected)
            validate_snapshot(world, expected)
            if len(expected.events) > MAX_WORLD_EVENTS or _historical_event_rejection(expected) is not None:
                return current_state, None
            return expected, event
        except (ValueError, TypeError, KeyError):
            return current_state, None

    @staticmethod
    def apply_oae2_authority(world,previous_state,current_state,*,player_action=None):
        from app.services.oae2_authority import autonomous_candidate,parse_command,settle
        from app.services.oae2_lifecycle import _player
        if (_historical_event_rejection(current_state) is not None
                or current_state.turn_index!=previous_state.turn_index+1):
            return current_state,None
        try:
            if player_action is None:
                candidate=autonomous_candidate(world,previous_state,current_state)
                if candidate is None:
                    return current_state,None
                actor,command=candidate
            else:
                actor,command=_player(world),parse_command(player_action)
                if actor is None or command is None:
                    return current_state,None
            expected,event=settle(world,current_state,actor,command)
            validate_extension_entity_states(world,expected)
            if _historical_event_rejection(expected) is not None:
                return current_state,None
            return expected,event
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            return current_state,None

    @staticmethod
    def apply_oae2_order_opportunity(world,previous_state,current_state):
        from app.services.oae2_order_opportunity import candidate_state
        from app.services.npl3_orders import validate_snapshot as validate_orders
        if _historical_event_rejection(current_state) is not None:
            return current_state,None
        try:
            expected,event=candidate_state(world,previous_state,current_state)
            if event is not None:
                validate_orders(world,expected)
                validate_extension_entity_states(world,expected)
                if _historical_event_rejection(expected) is not None:
                    return current_state,None
            return expected,event
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            return current_state,None

    @staticmethod
    def apply_oae2_opportunity(world,previous_state,current_state,*,scope):
        from app.services.oae2_opportunity import candidate_state
        if _historical_event_rejection(current_state) is not None:
            return current_state,None
        try:
            expected,event=candidate_state(world,previous_state,current_state,scope=scope)
            if event is not None:
                validate_extension_entity_states(world,expected)
                if _historical_event_rejection(expected) is not None:
                    return current_state,None
            return expected,event
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            return current_state,None

    @staticmethod
    def apply_oae2_campaign(world,previous_state,current_state,*,scope):
        from app.services.oae2_campaign import candidate_state
        if _historical_event_rejection(current_state) is not None:
            return current_state,None
        try:
            expected,event=candidate_state(world,previous_state,current_state,scope=scope)
            if event is not None:
                validate_extension_entity_states(world,expected)
                if _historical_event_rejection(expected) is not None:
                    return current_state,None
            return expected,event
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            return current_state,None

    @staticmethod
    def apply_urs_capital(world,previous_state,current_state):
        from app.services.urs_capital import apply_due,validate_continuation
        from app.services.rule_engine import RuleError
        try:
            out,event=apply_due(world,previous_state,current_state)
            if event is not None:
                validate_extension_entity_states(world,out)
                validate_continuation(world,previous_state,out)
                if _historical_event_rejection(out) is not None:
                    return current_state,None
            return out,event
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration,RuleError):
            return current_state,None

    @staticmethod
    def apply_urs_rights(world,previous_state,current_state,*,player_action=None):
        from app.services.urs_transactions import autonomous_candidate,parse_command,settle,validate_continuation
        from app.services.oae2_lifecycle import _player
        from app.services.rule_engine import RuleError
        if current_state.turn_index != previous_state.turn_index+1 or _historical_event_rejection(current_state) is not None:
            return current_state,None
        try:
            if player_action is None:
                candidate=autonomous_candidate(world,previous_state,current_state)
                if candidate is None:
                    return current_state,None
                actor,command=candidate
            else:
                actor,command=_player(world),parse_command(player_action)
                if command is None or actor is None:
                    return current_state,None
            expected,event=settle(world,current_state,actor,command,autonomous=player_action is None)
            validate_extension_entity_states(world,expected)
            validate_continuation(world,previous_state,expected)
            if _historical_event_rejection(expected) is not None:
                return current_state,None
            return expected,event
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration,RuleError):
            return current_state,None

    @staticmethod
    def apply_oae2_governance(world,previous_state,current_state,*,scope,player_action=None):
        from app.services.oae2_governance import autonomous_candidate,parse_command,settle
        from app.services.oae2_lifecycle import _player
        if _historical_event_rejection(current_state) is not None:
            return current_state,None
        try:
            if current_state.turn_index!=previous_state.turn_index+1:
                return current_state,None
            if player_action is None:
                candidate=autonomous_candidate(world,previous_state,current_state)
                if candidate is None:
                    return current_state,None
                actor,command=candidate
            else:
                command=parse_command(player_action)
                if command is None:
                    return current_state,None
                actor=_player(world)
                if actor is None:
                    return current_state,None
            expected,event=settle(world,current_state,actor,command,scope=scope,autonomous=player_action is None)
            validate_extension_entity_states(world,expected)
            from app.services.urs_governance import validate_continuation as validate_rights_governance
            validate_rights_governance(world,previous_state,expected)
            if _historical_event_rejection(expected) is not None:
                return current_state,None
            return expected,event
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            return current_state,None

    @staticmethod
    def apply_oae2_politics(world,previous_state,current_state,proposal,*,scope):
        from app.services.oae2_politics import candidate_state
        if _historical_event_rejection(current_state) is not None:
            return current_state,None
        try:
            expected,event=candidate_state(world,previous_state,current_state,proposal,scope=scope)
            validate_extension_entity_states(world,expected)
            if _historical_event_rejection(expected) is not None:
                return current_state,None
            return expected,event
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            return current_state,None

    @staticmethod
    def apply_oae2_membership(world,previous_state,current_state,*,player_action=None):
        from app.services.oae2_membership import autonomous_candidate,parse_command,settle,_player
        try:
            if current_state.turn_index!=previous_state.turn_index+1:
                return current_state,None
            if player_action is None:
                candidate=autonomous_candidate(world,previous_state,current_state)
                if candidate is None:
                    return current_state,None
                actor,command=candidate
            else:
                command=parse_command(player_action)
                if command is None:
                    return current_state,None
                actor=_player(world)
            expected,event=settle(world,current_state,actor,command,autonomous=player_action is None)
            validate_extension_entity_states(world,expected)
            if _historical_event_rejection(expected) is not None:
                return current_state,None
            return expected,event
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            return current_state,None

    @staticmethod
    def apply_oae2_lifecycle(world,previous_state,current_state,*,player_action=None):
        from app.services.oae2_lifecycle import autonomous_candidate,parse_command,settle,_player
        try:
            if current_state.turn_index!=previous_state.turn_index+1:
                return current_state,None
            if player_action is None:
                candidate=autonomous_candidate(world,previous_state,current_state)
                if candidate is None:
                    return current_state,None
                actor,command=candidate
            else:
                command=parse_command(player_action)
                if command is None:
                    return current_state,None
                actor=_player(world)
            expected,event=settle(world,current_state,actor,command,autonomous=player_action is None)
            validate_extension_entity_states(world,expected)
            from app.services.urs_foundation import validate_continuation as validate_formation
            validate_formation(world,previous_state,expected)
            if _historical_event_rejection(expected) is not None:
                return current_state,None
            return expected,event
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            return current_state,None

    @staticmethod
    def apply_oae_player_command(world, current_state, player_action, *, scope):
        from app.services.oae_management import parse_command, settle_command, approval_proposal, organization_view
        command = parse_command(player_action)
        if command is None:
            return current_state, None
        try:
            # Preserve the existing primary F3 lifecycle and canonical turn revision.
            approval = approval_proposal(world, current_state, command)
            if command[1].startswith("审批 ") and approval is None:
                return current_state, None
            delta = StateDelta(time_advance_minutes=0, faction_actions=[approval] if approval else [])
            baseline = StateTransitionService.apply_with_outcome(
                world, current_state, delta, current_state.turn_index + 1,
                player_action=player_action, replay_scope=scope)
            if baseline.status != "accepted":
                return current_state, None
            if approval is not None:
                from app.services import npl_social_information as n03
                legal = [p for p in n03.proposals_for(world, baseline.state)
                         if p.payload.definition_id == command[1].split(" ", 1)[1]]
                if len(legal) != 1:
                    return current_state, None
                settled, receipt = StateTransitionService.apply_reviewed_social_information(
                    world, baseline.state, legal[0])
                if receipt is None:
                    return current_state, None
                view = organization_view(world, settled, command[0])
            else:
                settled, view = settle_command(world, baseline.state, command)
            if _historical_event_rejection(settled) is not None:
                return current_state, None
            return settled, view
        except (ValueError, TypeError, KeyError, AttributeError):
            return current_state, None

    @staticmethod
    def apply_npl3_family_resolutions(world, previous_state, current_state):
        from app.services.npl3_spawn import PENDING,resolve_pending
        from app.services.npl3_mechanism import validate_snapshot
        if not any(PENDING in r.components for r in current_state.entity_states):
            return current_state
        if _historical_event_rejection(current_state) is not None:
            return current_state
        try:
            result = resolve_pending(world, previous_state, current_state)
            if result is not current_state:
                validate_snapshot(world,result)
                validate_extension_entity_states(world,result)
                if _historical_event_rejection(result) is not None:
                    return current_state
            return result
        except (ValueError, TypeError, KeyError, StopIteration):
            return current_state

    @staticmethod
    def apply_npl3_period_observations(world, previous_state, current_state):
        from app.services.npl3_mechanism import observe_periods
        if _historical_event_rejection(current_state) is not None:
            return current_state
        try:
            result = observe_periods(world, previous_state, current_state)
            if result is not current_state:
                validate_extension_entity_states(world, result)
            return result
        except (ValueError, TypeError, KeyError, StopIteration):
            return current_state

    @staticmethod
    def apply_npl3_occurrence(world, previous_state, current_state, proposal, *, manual=None, receipts=(), scope=("ephemeral","ephemeral")):
        from app.services.npl3_mechanism import candidate_state
        if _historical_event_rejection(current_state) is not None:
            return current_state, None
        try:
            expected, event = candidate_state(world, previous_state, current_state, proposal, manual=manual, receipts=receipts, scope=scope)
            validate_extension_entity_states(world, expected)
            if _historical_event_rejection(expected) is not None:
                return current_state, None
            return expected, event
        except (ValueError, TypeError, KeyError, StopIteration):
            return current_state, None

    @staticmethod
    def apply_npl3_command(world, current_state, player_action, *, scope):
        from app.services.npl3_mechanism import (
            parse_command, parse_edit, parse_configuration, parse_transfer, parse_copy,
            control, apply_due, upsert, transfer, copy_definition,
        )
        try:
            from app.services.npl3_life import dead, revival_command
            if dead(world,current_state) and not revival_command(world,current_state,player_action):
                return current_state,None
            command = parse_command(player_action)
            from app.services.npl3_configuration import resolve as resolve_mechanism_offer
            edit = (resolve_mechanism_offer(world,current_state,player_action,scope)
                    or parse_configuration(player_action) or parse_edit(player_action))
            gift = parse_transfer(player_action)
            copy = parse_copy(player_action)
            if command is None and edit is None and gift is None and copy is None:
                return current_state, None
            if edit is None and gift is None and copy is None:
                key, action = command
                control(world, current_state, key, "查看")
            baseline = StateTransitionService.apply_with_outcome(world, current_state,
                StateDelta(time_advance_minutes=0), current_state.turn_index+1,
                player_action=player_action, replay_scope=scope)
            if baseline.status != "accepted":
                return current_state, None
            state = baseline.state
            if gift is not None or copy is not None:
                state, view = transfer(world, state, *gift) if gift is not None else copy_definition(world, state, *copy)
                validate_extension_entity_states(world, state)
                return state, view
            if edit is not None:
                state, view = upsert(world, state, edit)
                validate_extension_entity_states(world, state)
                return state, view
            if action == "使用":
                from app.services.npl3_mechanism import configs
                if configs(world,current_state)[key][1].authority=="system_action":
                    from app.services.npl31_actions import execute
                    state=execute(world,current_state,state,key,scope=scope)
                else:
                    state = apply_due(world, current_state, state, manual=key, scope=scope)
                if not any(e.id.startswith("npl3-") and e.turn_index == state.turn_index
                           and e.actor_ref == EntityRef(kind="custom_mechanism", id=key) for e in state.events):
                    return current_state, None
            state, view = control(world, state, key, action)
            validate_extension_entity_states(world, state)
            from app.services.npl3_mechanism import validate_snapshot
            validate_snapshot(world, state)
            return state, view
        except (ValueError, TypeError, KeyError, StopIteration):
            return current_state, None

    @staticmethod
    def apply_ame_market_periods(world,previous_state,current_state,*,legacy=False):
        from app.services.ame_market import candidate_state,validate_continuation
        if _historical_event_rejection(current_state) is not None:
            return current_state
        try:
            expected=candidate_state(world,previous_state,current_state,legacy=legacy)
            if expected is current_state or expected==current_state:
                return current_state
            validate_extension_entity_states(world,expected)
            validate_continuation(world,previous_state,expected,legacy=legacy)
            if _historical_event_rejection(expected) is not None:
                return current_state
            return expected
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            return current_state

    @staticmethod
    def apply_oae_operating_shift(world, previous_state, current_state, proposal, *, scope):
        """Trusted recurring URE settlement; recompute before accepting facts."""
        from app.services.oae_operations import candidate_state
        if _historical_event_rejection(current_state) is not None:
            return current_state, None
        try:
            expected, event = candidate_state(world, previous_state, current_state, proposal, scope=scope)
            validate_extension_entity_states(world, expected)
            from app.services.npl_social_information import validate_snapshot
            validate_snapshot(world, expected)
            if len(expected.events) > MAX_WORLD_EVENTS or _historical_event_rejection(expected) is not None:
                return current_state, None
            return expected, event
        except (ValueError, TypeError, KeyError, AttributeError):
            return current_state, None

    @staticmethod
    def apply_reviewed_social_information(world: WorldDefinition, current_state: WorldState, proposal):
        """F3 independently recomputes an accepted actor consequence before append."""
        from app.domain.actions import SocialInformationPayload
        from app.services.action_executor import ActionExecutor
        from app.services.action_preconditions import (
            build_action_validation_context, validate_action_preconditions,
        )
        from app.services.npl_social_information import (
            request_for, candidate, canonical_event, validate_snapshot,
        )
        if (not isinstance(proposal.payload, SocialInformationPayload)
                or _historical_event_rejection(current_state) is not None):
            return current_state, None
        try:
            request = request_for(world, current_state, proposal)
            context = build_action_validation_context(world, current_state)
            checks = validate_action_preconditions(context, request, proposal)
            result = ActionExecutor().execute(context, request, proposal, checks)
            expected = candidate(world, current_state, proposal)
            if (not checks.is_valid or result.status != "accepted"
                    or result.outcome != "success" or result.consumed_minutes
                    or result.candidate_state != expected):
                return current_state, None
            occurrence = canonical_event(world, current_state, proposal)
            expected.events.append(occurrence)
            validate_extension_entity_states(world, expected)
            validate_snapshot(world, expected)
            if (len(expected.events) > MAX_WORLD_EVENTS
                    or _historical_event_rejection(expected) is not None):
                return current_state, None
            return expected, occurrence
        except (ValueError, TypeError, KeyError):
            return current_state, None

    @staticmethod
    def apply_director_entity_lifecycle(world: WorldDefinition, current_state: WorldState, proposal):
        """Independently reconstruct the reviewed lifecycle and its accepted event."""
        from app.domain.actions import EntityLifecyclePayload
        from app.services.action_executor import ActionExecutor
        from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
        from app.services.npl_entity_capabilities import request_for, candidate, canonical_event
        from app.services.director_policy import director_cooldown_active, record_director_intervention
        if (not isinstance(proposal.payload, EntityLifecyclePayload)
                or director_cooldown_active(current_state)
                or _historical_event_rejection(current_state) is not None):
            return current_state, None
        try:
            request = request_for(world, current_state, proposal)
            context = build_action_validation_context(world, current_state)
            checks = validate_action_preconditions(context, request, proposal)
            result = ActionExecutor().execute(context, request, proposal, checks)
            expected = candidate(world, current_state, proposal)
            if (not checks.is_valid or result.status != "accepted" or result.outcome != "success"
                    or result.consumed_minutes or result.candidate_state != expected):
                return current_state, None
            event = canonical_event(world, current_state, proposal)
            expected.events.append(event)
            validate_extension_entity_states(world, expected)
            if len(expected.events) > MAX_WORLD_EVENTS or _historical_event_rejection(expected) is not None:
                return current_state, None
            return expected, event
        except (ValueError, TypeError, KeyError):
            return current_state, None

    @staticmethod
    def apply_director_resource_grant(world: WorldDefinition, current_state: WorldState, proposal):
        """Accept one same-revision external effect atomically with its occurrence."""
        from app.domain.actions import ResourceGrantPayload
        from app.services.action_executor import ActionExecutor
        from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
        from app.services.external_resource_grant import grant_request, canonical_event
        from app.services.npl_capability_registry import dispatch_standalone
        from app.services.director_policy import director_cooldown_active, record_director_intervention
        if (not isinstance(proposal.payload, ResourceGrantPayload)
                or director_cooldown_active(current_state)
                or _historical_event_rejection(current_state) is not None):
            return current_state, None
        try:
            request = grant_request(world, current_state, proposal)
            context = build_action_validation_context(world, current_state)
            checks = validate_action_preconditions(context, request, proposal)
            result = ActionExecutor().execute(context, request, proposal, checks)
            expected = dispatch_standalone(world, current_state, request, proposal)
            if (result.status != "accepted" or result.outcome != "success"
                    or result.consumed_minutes or result.candidate_state != expected):
                return current_state, None
            event = canonical_event(world, current_state, proposal.payload.grant_id)
            expected.events.append(event)
            record_director_intervention(expected)
            validate_extension_entity_states(world, expected)
            if len(expected.events) > MAX_WORLD_EVENTS or _historical_event_rejection(expected) is not None:
                return current_state, None
            return expected, event
        except (ValueError, TypeError, KeyError):
            return current_state, None

    @staticmethod
    def apply_director_external_pair(world: WorldDefinition, current_state: WorldState, proposal):
        """One F2/F3 admission; both canonical occurrences or neither."""
        from app.domain.actions import ExternalPairPayload
        from app.services.action_executor import ActionExecutor
        from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
        from app.services.external_pair import request_for, candidate, settled_candidate
        from app.services.director_policy import director_cooldown_active, record_director_intervention
        if (not isinstance(proposal.payload, ExternalPairPayload)
                or director_cooldown_active(current_state)
                or _historical_event_rejection(current_state) is not None):
            return current_state, ()
        try:
            request = request_for(world, current_state, proposal)
            context = build_action_validation_context(world, current_state)
            checks = validate_action_preconditions(context, request, proposal)
            result = ActionExecutor().execute(context, request, proposal, checks)
            if (result.status != "accepted" or result.outcome != "success"
                    or result.consumed_minutes or result.candidate_state != candidate(world, current_state, proposal)):
                return current_state, ()
            expected, events = settled_candidate(world, current_state, proposal)
            record_director_intervention(expected)
            validate_extension_entity_states(world, expected)
            if len(expected.events) > MAX_WORLD_EVENTS or _historical_event_rejection(expected) is not None:
                return current_state, ()
            return expected, events
        except (ValueError, TypeError, KeyError):
            return current_state, ()

    @staticmethod
    def apply_npc_opportunity_claim(world: WorldDefinition, current_state: WorldState, proposal):
        """Accept one exact local NPC application via F2 and F3."""
        from app.domain.actions import OpportunityNpcClaimPayload
        from app.services.action_executor import ActionExecutor
        from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
        from app.services.local_opportunity_behavior import (
            npc_claim_candidate, claim_request, select_local_opportunity_claims,
        )
        from app.services.opportunity_rules import config_for, opening_audience
        if (not isinstance(proposal.payload, OpportunityNpcClaimPayload)
                or _historical_event_rejection(current_state) is not None
                or select_local_opportunity_claims(world, current_state) != (proposal,)):
            return current_state, None
        try:
            request = claim_request(world, current_state, proposal)
            context = build_action_validation_context(world, current_state)
            checks = validate_action_preconditions(context, request, proposal)
            result = ActionExecutor().execute(context, request, proposal, checks)
            expected = npc_claim_candidate(world, current_state, proposal.payload.opportunity_id)
            if (result.status != "accepted" or result.outcome != "success"
                    or result.consumed_minutes or result.candidate_state != expected):
                return current_state, None
            entity, spec, _ = config_for(world, proposal.payload.opportunity_id)
            actor = next(c for c in world.world_bible.characters if c.id == spec.goal_character_id)
            event = WorldEventRecord(
                id=request.action_id, turn_index=current_state.turn_index, event_type="npc_action",
                summary=f"{actor.name}已领取机会“{entity.name}”。"[:500],
                location_id=spec.location_id, participant_character_ids=[actor.id],
                known_by_character_ids=opening_audience(world, spec),
                caused_by_event_ids=[proposal.payload.opening_event_id], importance=2,
                world_time=current_state.world_time, day_index=current_state.day_index,
                minute_of_day=current_state.minute_of_day, **_accepted_action_event_fields(request),
            )
            expected.events.append(event)
            validate_extension_entity_states(world, expected)
            if len(expected.events) > MAX_WORLD_EVENTS or _historical_event_rejection(expected) is not None:
                return current_state, None
            return expected, event
        except (ValueError, TypeError, KeyError, StopIteration):
            return current_state, None

    @staticmethod
    def apply_social_proposal(
        world: WorldDefinition, current_state: WorldState,
        proposal: SocialSimulationProposal, *, previous_state: WorldState | None = None,
        accepted_npc_claim_events: list[str] | None = None,
    ) -> tuple[WorldState, list[str]]:
        """Accept a bounded same-turn intent batch; only this service writes world facts."""
        from app.services.npl3_spawn import project_world
        world=project_world(world,current_state)
        if (
            proposal.base_digest != social_proposal_base_digest(current_state)
            or proposal.evaluated_turn != current_state.turn_index
            or proposal.evaluated_day != current_state.day_index
            or proposal.evaluated_minute != current_state.minute_of_day
            or current_state.last_jev_evaluation_turn >= proposal.evaluated_turn
            or any(
                decision.evaluated_turn != proposal.evaluated_turn
                or decision.evaluated_day != proposal.evaluated_day
                for decision in proposal.decisions
            )
        ):
            return current_state.model_copy(deep=True), [
                *proposal.warnings, "已忽略过期或重复的 JEV 后台提议。"
            ]

        rejection = _historical_event_rejection(current_state)
        if rejection is not None:
            return current_state.model_copy(deep=True), [*proposal.warnings, rejection]

        state, _ = migrate_world_state(world, current_state)
        warnings = list(proposal.warnings)
        from app.services.ure_npc_recipe import is_recipe_plan, validate_recipe_creation
        approved_recipes = tuple(p for p in proposal.npc_recipe_admissions
                                 if p in proposal.npc_plan_creations and validate_recipe_creation(world, state, p))
        if len(approved_recipes) > 1:
            approved_recipes = ()
        from app.services.oae_local_decision import select_local_governance_consents
        legal_consents = select_local_governance_consents(world, state, local_actions=proposal.npc_actions)
        approved_consents = tuple(p for p in proposal.npc_interactions if p in legal_consents)
        if (
            proposal.npc_actions or proposal.faction_actions
            or proposal.npc_interactions or proposal.npc_relationship_changes
            or proposal.npc_plan_creations
        ):
            # Preserve existing same-turn trusted NPC relationship policy and
            # all ActionExecutor / source-event checks. No second clock advance.
            state, action_warnings = StateTransitionService.apply_legacy_delta(
                world, state, StateDelta(
                    time_advance_minutes=0,
                    npc_plan_creations=list(proposal.npc_plan_creations),
                    npc_actions=list(proposal.npc_actions),
                    faction_actions=list(proposal.faction_actions),
                    npc_interactions=list(proposal.npc_interactions),
                    npc_relationship_changes=list(proposal.npc_relationship_changes),
                ), proposal.evaluated_turn, allow_npc_relationship_changes=True,
                **({"_npc_recipe_admissions": approved_recipes} if approved_recipes else {}),
                **({"_oae_local_consents": approved_consents} if approved_consents else {}),
            )
            warnings.extend(action_warnings)
        # Recheck original intent, then bind the same action to the actual
        # post-F6 snapshot; another accepted physical action may disqualify it.
        if (proposal.npc_opportunity_claims and previous_state is not None
                and previous_state.turn_index + 1 == current_state.turn_index
                and previous_state.day_index < current_state.day_index):
            from app.services.local_opportunity_behavior import select_local_opportunity_claims
            original = select_local_opportunity_claims(world, current_state)
            if (len(original) == 1 and proposal.npc_opportunity_claims == original
                    and sum(e.id == original[0].payload.opening_event_id for e in previous_state.events) == 1
                    and any(e.id == original[0].payload.opening_event_id and e in previous_state.events
                            for e in current_state.events)):
                fresh = select_local_opportunity_claims(world, state)
                if (len(fresh) == 1 and fresh[0].action_id == original[0].action_id
                        and fresh[0].target_refs == original[0].target_refs
                        and fresh[0].payload.opening_event_id == original[0].payload.opening_event_id):
                    state, accepted_claim = StateTransitionService.apply_npc_opportunity_claim(world, state, fresh[0])
                    if accepted_claim is not None and accepted_npc_claim_events is not None:
                        # Actual F3 acceptance, not a model proposal or inferred historical receipt.
                        accepted_npc_claim_events.append(accepted_claim.model_dump_json())
        # Evaluation bookkeeping describes an attempted decision, not an
        # accepted action. Keep it even when individual proposals are blocked.
        state.last_jev_evaluation_day = proposal.evaluated_day
        state.last_jev_evaluation_turn = proposal.evaluated_turn
        state.simulation_decisions = (
            state.simulation_decisions
            + [item.model_copy(deep=True) for item in proposal.decisions]
        )[-300:]
        return state, warnings

    @staticmethod
    def project_story_result(world: WorldDefinition, accepted_state: WorldState):
        """Read-only F3 result selection after accepted thread reconciliation."""
        from app.services.story_results import project_story_result
        return project_story_result(world, accepted_state)

    @staticmethod
    def apply_story_thread_reconciliation(
        world: WorldDefinition,
        previous_state: WorldState,
        candidate_state: WorldState,
        delta: StateDelta,
        receipts: tuple[ProposalAcceptance, ...],
        primary_event_ids: frozenset[str],
        accepted_event_ids: frozenset[str],
        *,
        defer_npl_reconciliation: bool = False,
    ) -> tuple[WorldState, tuple[str, ...]]:
        """F3-authorized, same-transaction persistence of derived thread lifecycle.

        The turn coordinator may defer only the cross-record WorldState check
        until N09 has projected the matching process lifecycle. F7 lineage is
        still validated here; the final WorldState is validated by N09 before
        the accepted turn is returned.
        """
        from app.services.story_threads import (
            _stable_id, reconcile_persistent_story_threads, summarize_thread_relations,
        )
        from app.services.npl_multi_event import (
            reconcile_event_relations, validate_event_relation_transition,
        )
        previous, _ = migrate_world_state(world, previous_state)
        candidate, _ = migrate_world_state(world, candidate_state)
        if candidate.turn_index != previous.turn_index + 1:
            return candidate, ()
        try:
            records, warnings = reconcile_persistent_story_threads(
                world, previous, candidate, delta, receipts,
                primary_event_ids, accepted_event_ids,
            )
            StateTransitionService._validate_story_thread_lineage(
                world, previous, candidate, records, _stable_id, summarize_thread_relations,
                delta, receipts, primary_event_ids, accepted_event_ids,
            )
            updated = candidate.model_copy(update={"story_threads": list(records)}, deep=True)
            relations = reconcile_event_relations(
                world, previous, updated, delta, receipts,
                primary_event_ids, accepted_event_ids,
            )
            updated = updated.model_copy(update={"npl_event_relations": list(relations)}, deep=True)
            validate_event_relation_transition(
                world, previous, updated, delta, receipts,
                primary_event_ids, accepted_event_ids,
            )
            if defer_npl_reconciliation and updated.npl_program_instances:
                # Validate every ordinary WorldState invariant while temporarily
                # excluding only the N09 projection that is about to be reconciled
                # against these exact F7 records in the same F3 transaction.
                without_npl = updated.model_copy(
                    update={"npl_program_instances": []}, deep=True,
                )
                validated = WorldState.model_validate(without_npl.model_dump(mode="python"))
                updated = validated.model_copy(
                    update={"npl_program_instances": list(updated.npl_program_instances)},
                    deep=True,
                )
            else:
                updated = WorldState.model_validate(updated.model_dump(mode="python"))
            return updated, warnings
        except (ValueError, TypeError):
            preserved = candidate.model_copy(
                update={
                    "story_threads": list(previous.story_threads),
                    "npl_event_relations": list(previous.npl_event_relations),
                }, deep=True,
            )
            return preserved, ("持久剧情线程状态转移未通过 F3 校验，本回合未写入线程变更。",)

    @staticmethod
    def apply_npl_program_instance_reconciliation(
        world: WorldDefinition,
        previous_state: WorldState,
        candidate_state: WorldState,
        observations: tuple[NplCompositionObservation, ...],
    ) -> tuple[WorldState, tuple[str, ...]]:
        """F3-authorized N09 process lifecycle, linked to accepted F7 threads."""
        from app.services.npl_program_lifecycle import (
            reconcile_program_instances, validate_program_instance_transition,
        )
        previous, _ = migrate_world_state(world, previous_state)
        candidate, _ = migrate_world_state(world, candidate_state)
        if candidate.turn_index != previous.turn_index + 1:
            return candidate, ()
        records, warnings = reconcile_program_instances(
            world, previous, candidate, observations,
        )
        validate_program_instance_transition(
            world, previous, candidate, records, observations,
        )
        updated = candidate.model_copy(
            update={"npl_program_instances": list(records)}, deep=True,
        )
        return WorldState.model_validate(updated.model_dump(mode="python")), warnings

    @staticmethod
    def apply_npl_program_execution_patches(
        world: WorldDefinition,
        previous_state: WorldState,
        candidate_state: WorldState,
        patches: tuple,
    ) -> WorldState:
        """F3-owned N10 cursor consumption and monotone execution ledger."""
        from app.services.npl_program_scheduler import apply_execution_patches
        previous, _ = migrate_world_state(world, previous_state)
        candidate, _ = migrate_world_state(world, candidate_state)
        if candidate.turn_index != previous.turn_index + 1:
            return candidate
        return apply_execution_patches(world, previous, candidate, patches)

    @staticmethod
    def _validate_story_thread_lineage(
        world: WorldDefinition,
        previous_state: WorldState,
        candidate_state: WorldState,
        records: tuple,
        stable_id,
        summarize_relations,
        delta: StateDelta,
        receipts: tuple[ProposalAcceptance, ...],
        primary_event_ids: frozenset[str],
        accepted_event_ids: frozenset[str],
    ) -> None:
        from collections import Counter
        from app.services.accepted_effects import accepted_effect_links
        from app.services.story_graph import build_story_graph

        if len(records) > 128:
            raise ValueError("story-thread capacity exceeded")
        previous = {item.id: item for item in previous_state.story_threads}
        current = {item.id: item for item in records}
        if len(current) != len(records):
            raise ValueError("duplicate thread identity")
        if not set(previous).issubset(current):
            raise ValueError("persisted story-thread history cannot be deleted")
        definitions = Counter(
            (character.id, goal.id)
            for character in world.world_bible.characters for goal in character.goals
        )
        state_goals = Counter(
            (goal.character_id, goal.goal_id) for goal in candidate_state.npc_goals
        )
        events = {event.id: event for event in candidate_state.events}
        graph_relations = summarize_relations(build_story_graph(world, candidate_state))
        links = accepted_effect_links(
            previous_state, candidate_state, delta, receipts, primary_event_ids,
        )
        accepted_goal_effects = {
            (link.goal_key, link.event_id)
            for link in links if link.goal_key is not None and link.is_final_record
        }
        accepted_goal_updates = {
            (link.goal_key, link.event_id)
            for link in links
            if link.kind == "npc_goal_update" and link.goal_key is not None and link.is_final_record
        }
        terminal = {"resolved", "failed", "abandoned", "merged", "split"}
        current_turn = candidate_state.turn_index

        def owner_knows(key, event_id):
            event = events.get(event_id)
            return event is not None and key[0] in event.known_by_character_ids

        for item in records:
            if (item.created_turn > item.updated_turn or item.updated_turn > current_turn
                    or item.last_progress_turn > item.updated_turn):
                raise ValueError("thread revision outside accepted timeline")
            keys = tuple((goal.character_id, goal.goal_id) for goal in item.goal_keys)
            if (len(keys) != len(set(keys)) or keys != tuple(sorted(keys))
                    or any(definitions[key] != 1 or state_goals[key] != 1 for key in keys)):
                raise ValueError("thread references an unknown, ambiguous or unordered goal")
            old = previous.get(item.id)
            if old is not None:
                if (old.lineage_kind != item.lineage_kind
                        or old.goal_keys != item.goal_keys
                        or old.parent_thread_ids != item.parent_thread_ids
                        or old.created_turn != item.created_turn
                        or old.evidence_event_ids != item.evidence_event_ids
                        or not set(old.child_thread_ids).issubset(set(item.child_thread_ids))
                        or item.updated_turn < old.updated_turn
                        or item.last_progress_turn < old.last_progress_turn):
                    raise ValueError("immutable thread identity/evidence/lineage was rewritten")
                if old.state in terminal and item != old:
                    raise ValueError("terminal or superseded thread cannot be reopened or rewritten")
                if item.state in {"merged", "split"} and old.state not in terminal:
                    if item.updated_turn != current_turn:
                        raise ValueError("lineage parent transition must occur in the current F3 turn")
                continue

            if (item.created_turn != current_turn or item.updated_turn != current_turn
                    or not item.evidence_event_ids
                    or any(event_id not in events for event_id in item.evidence_event_ids)):
                raise ValueError("new thread lineage must cite retained current F3 evidence")
            if item.last_progress_event_id and item.last_progress_event_id not in events:
                raise ValueError("new thread progress must cite retained accepted evidence")

            if item.lineage_kind == "goal":
                if (len(keys) != 1 or item.parent_thread_ids
                        or item.id != stable_id("goal-thread", *keys[0])):
                    raise ValueError("invalid goal-rooted thread identity")
                key = keys[0]
                if not any(
                    owner_knows(key, event_id)
                    and ((key, event_id) in accepted_goal_effects or event_id in accepted_event_ids)
                    for event_id in item.evidence_event_ids
                ):
                    raise ValueError("goal root lacks a current owner-known F3-accepted effect")
            elif item.lineage_kind == "merge":
                if len(keys) != 2 or len(item.parent_thread_ids) != 2:
                    raise ValueError("merge requires exactly two goal and parent identities")
                if item.parent_thread_ids != sorted(item.parent_thread_ids):
                    raise ValueError("merge parent identities must be canonically ordered")
                expected = stable_id("story-thread-merge", *item.parent_thread_ids, *item.evidence_event_ids)
                if item.id != expected or len(item.evidence_event_ids) != 1:
                    raise ValueError("merge identity/evidence is not deterministic")
                parents = [current.get(key) for key in item.parent_thread_ids]
                parent_keys = []
                for parent in parents:
                    if (parent is None or parent.lineage_kind not in {"goal", "split"}
                            or len(parent.goal_keys) != 1 or parent.state != "merged"
                            or parent.child_thread_ids != [item.id]
                            or parent.updated_turn != current_turn):
                        raise ValueError("merge parent transition is not a current one-goal leaf")
                    old_parent = previous.get(parent.id)
                    if old_parent is not None:
                        if old_parent.state in terminal or old_parent.child_thread_ids:
                            raise ValueError("merge cannot supersede an already terminal or linked parent")
                    elif parent.lineage_kind != "goal" or parent.created_turn != current_turn:
                        raise ValueError("new merge parents must be current F3 goal roots")
                    parent_keys.extend(
                        (goal.character_id, goal.goal_id) for goal in parent.goal_keys
                    )
                if len(set(parent_keys)) != 2 or set(parent_keys) != set(keys):
                    raise ValueError("merge goals must equal the exact union of its two parents")
                shared_id = item.evidence_event_ids[0]
                shared = events.get(shared_id)
                owners = {owner for owner, _ in keys}
                if (shared_id not in accepted_event_ids or shared is None
                        or not owners.issubset(set(shared.known_by_character_ids))
                        or any((key, shared_id) not in accepted_goal_updates for key in keys)
                        or not any(
                            relation.kind == "shared_occurrence"
                            and relation.goal_keys == keys
                            and relation.evidence_event_ids == (shared_id,)
                            for relation in graph_relations
                        )):
                    raise ValueError("merge lacks a current F3-accepted jointly-known shared occurrence")
            elif item.lineage_kind == "split":
                if len(keys) != 1 or len(item.parent_thread_ids) != 1 or len(item.evidence_event_ids) != 2:
                    raise ValueError("split requires one parent and source/child evidence")
                parent_id = item.parent_thread_ids[0]
                parent = current.get(parent_id)
                old_parent = previous.get(parent_id)
                if (parent is None or old_parent is None or old_parent.lineage_kind != "merge"
                        or old_parent.state in terminal or old_parent.child_thread_ids
                        or parent.lineage_kind != "merge" or parent.state != "split"
                        or parent.goal_keys != old_parent.goal_keys
                        or parent.updated_turn != current_turn):
                    raise ValueError("split requires the exact previously persisted active merge parent")
                key = keys[0]
                parent_keys = tuple((goal.character_id, goal.goal_id) for goal in parent.goal_keys)
                if key not in parent_keys:
                    raise ValueError("split child goal must belong to its exact merge parent")
                source_id, child_id = item.evidence_event_ids
                expected = stable_id("story-thread-split", parent.id, key[0], key[1], source_id, child_id)
                source, child = events.get(source_id), events.get(child_id)
                if (item.id != expected or source_id not in old_parent.evidence_event_ids
                        or child_id not in accepted_event_ids
                        or (key, child_id) not in accepted_goal_updates
                        or source is None or child is None
                        or source_id not in child.caused_by_event_ids):
                    raise ValueError("split identity lacks its persisted source or accepted child event")
                owners = {owner for owner, _ in parent_keys}
                if (len(owners) != 2
                        or not owners.issubset(set(source.known_by_character_ids))
                        or not owners.issubset(set(child.known_by_character_ids))):
                    raise ValueError("split evidence is not jointly known by all goal owners")
                children = [current.get(child_key) for child_key in parent.child_thread_ids]
                child_by_goal = {
                    (child_row.goal_keys[0].character_id, child_row.goal_keys[0].goal_id): child_row
                    for child_row in children
                    if child_row is not None and child_row.lineage_kind == "split"
                    and len(child_row.goal_keys) == 1 and len(child_row.evidence_event_ids) == 2
                }
                if (len(parent.child_thread_ids) != 2 or set(child_by_goal) != set(parent_keys)
                        or len(child_by_goal) != 2
                        or any(child_row.created_turn != current_turn for child_row in child_by_goal.values())):
                    raise ValueError("split children must partition the exact merge parent goals")
                ordered_children = tuple(child_by_goal[key].evidence_event_ids[1] for key in sorted(parent_keys))
                if not any(
                    relation.kind == "recorded_causal_fork"
                    and relation.goal_keys == tuple(sorted(parent_keys))
                    and relation.evidence_event_ids == (source_id, *ordered_children)
                    for relation in graph_relations
                ):
                    raise ValueError("split lacks the exact jointly-known direct causal fork")

        for item in records:
            for parent_id in item.parent_thread_ids:
                parent = current.get(parent_id)
                if parent is None or item.id not in parent.child_thread_ids:
                    raise ValueError("missing reciprocal parent thread")
            for child_id in item.child_thread_ids:
                child = current.get(child_id)
                if child is None or item.id not in child.parent_thread_ids:
                    raise ValueError("missing reciprocal child thread")
        visiting, visited = set(), set()

        def visit(thread_id: str) -> None:
            if thread_id in visiting:
                raise ValueError("cyclic thread lineage")
            if thread_id in visited:
                return
            visiting.add(thread_id)
            for child_id in current[thread_id].child_thread_ids:
                visit(child_id)
            visiting.remove(thread_id)
            visited.add(thread_id)

        for thread_id in current:
            visit(thread_id)

    @staticmethod
    def apply_npc_recipe_turn(world, current_state, plan_id, *, scope):
        """F3 independently rebinds and recomputes a selected accepted F6 plan."""
        from app.services.npl3_spawn import project_world
        world=project_world(world,current_state)
        from app.services.action_executor import execute_npc_recipe
        from app.services.ure_dynamic_recipe import bind_dynamic_recipe, settle_dynamic_recipe
        from app.services.ure_npc_recipe import accepted_recipe_plan
        from app.services.ure_composition_receipts import composition_parent_event_id
        try:
            if _historical_event_rejection(current_state) is not None:
                raise ValueError("invalid historical event graph")
            plan, payload = accepted_recipe_plan(world, current_state, plan_id)
            binding = bind_dynamic_recipe(world, current_state, payload, scope=scope,
                actor_key="character:" + plan.character_id, npc_plan_id=plan_id)
            parent = composition_parent_event_id(world.id, binding.rule_id,
                current_state.turn_index + 1, binding.actor_key)
            request, claimed_binding, claimed = execute_npc_recipe(world, current_state.model_copy(deep=True),
                plan_id, scope=scope)
            recomputed = settle_dynamic_recipe(world, current_state, binding,
                attempt_id=parent, composition_event_id=parent)
            if (claimed_binding != binding or claimed != recomputed or not recomputed.accepted
                    or request.requested_by != "npc" or request.action_id != parent
                    or request.actor_ref.storage_key != binding.actor_key
                    or request.evidence_event_ids != [plan.last_event_id]):
                raise ValueError("NPC recipe execution does not match authority")
            state, warnings = project_npc_recipe_execution(world, current_state, binding, recomputed, parent)
            capture = CompositionAuditCapture(rule_id=binding.rule_id, activity_id=recomputed.activity_id,
                baseline_minute=recomputed.baseline_minute, status=recomputed.status,
                outcome=recomputed.outcome, minutes=recomputed.elapsed_minutes, request=request,
                candidate_state=recomputed.candidate_state, event_id=parent, dynamic_recipe=binding)
            return ProposalTransitionOutcome(state, tuple(warnings), (), "accepted",
                frozenset({parent}), composition_audits=(capture,) if scope[0] == "saved" else ())
        except (ValueError, TypeError, KeyError, AttributeError):
            return ProposalTransitionOutcome(current_state.model_copy(deep=True),
                ("NPC 数学组合未通过本地权威结算。",), (), "rejected")

    @staticmethod
    def apply_with_outcome(
        world: WorldDefinition, current_state: WorldState,
        delta: StateDelta, turn_index: int, *, player_action: str | None = None,
        replay_scope: tuple[str, str] | None = None,
        contest_review=None, contest_rule_id: str | None = None,
        contest_disengage: bool = False,
        world_review=None, dynamic_recipe=None, recipe_planning_only=False,
        n08_player_plan=None,
    ) -> ProposalTransitionOutcome:
        """Return detached state and exact proposal-to-event acceptance receipts."""
        if turn_index != current_state.turn_index + 1:
            return ProposalTransitionOutcome(
                current_state.model_copy(deep=True),
                ("状态转移的目标回合编号与当前状态不连续。",), (), "rejected",
            )
        if recipe_planning_only:
            # Planning is never a simulation turn. The HTTP preview owns F4 usage.
            return ProposalTransitionOutcome(current_state.model_copy(deep=True), (), (), "rejected")
        receipts: list[ProposalAcceptance] = []
        dispatch_ids: set[str] = set()
        expiry_events: list[str] = []
        graded_audits: list[GradedAuditCapture] = []
        contest_audits: list[ContestAuditCapture] = []
        composition_audits: list[CompositionAuditCapture] = []
        state, warnings = StateTransitionService.apply_legacy_delta(
            world, current_state, delta, turn_index, _proposal_receipts=receipts,
            _dispatch_event_ids=dispatch_ids, _player_action=player_action,
            _accepted_expiry_events=expiry_events, _replay_scope=replay_scope,
            _graded_audits=graded_audits, _contest_audits=contest_audits,
            _composition_audits=composition_audits,
            _contest_review=contest_review, _contest_rule_id=contest_rule_id,
            _contest_disengage=contest_disengage,
            _world_review=world_review,
            **({"_n08_player_plan": n08_player_plan} if n08_player_plan is not None else {}),
            **({"_dynamic_recipe": dynamic_recipe} if dynamic_recipe is not None else {}),
        )
        # A saved Progress Work candidate is part of the selected action's
        # authoritative settlement. If F3 cannot independently reproduce it,
        # reject the entire saved turn so append_turn cannot persist a narrative
        # fallback, turn count, elapsed time, or partial state.
        saved_progress_rejection_warnings = {
            "U06 进度存档候选无效，未接受。",
            "U06 保存进度候选与 F3 权威结算不一致，整回合拒绝。",
        }
        if (replay_scope is not None and replay_scope[0] == "saved"
                and any(item in saved_progress_rejection_warnings for item in warnings)):
            return ProposalTransitionOutcome(
                current_state.model_copy(deep=True), tuple(warnings), (), "rejected",
            )
        prior_ids = {event.id for event in current_state.events}
        retained_ids = {event.id for event in state.events
                        if event.turn_index == turn_index and event.id not in prior_ids}
        retained_historical_ids = {
            event.id for event in state.events
            if event.id in prior_ids and event.turn_index <= current_state.turn_index
        }
        saved_scope = replay_scope is not None and replay_scope[0] == "saved"
        if dynamic_recipe is not None:
            from app.services.ure_composition_receipts import composition_parent_event_id
            parent = composition_parent_event_id(world.id, dynamic_recipe.rule_id, turn_index, dynamic_recipe.actor_key)
            if parent not in retained_ids or not any(r.event_id == parent for r in receipts):
                return ProposalTransitionOutcome(current_state.model_copy(deep=True), tuple(warnings), (), "rejected")
        if (state.turn_index != turn_index or len(graded_audits) > 1
                or any(a.event_id not in retained_ids for a in graded_audits)
                or len(contest_audits) > 1 or any(a.event_id not in retained_ids for a in contest_audits)
                or len(composition_audits) > 1
                or any(a.event_id not in retained_ids for a in composition_audits)
                or (contest_rule_id is not None and saved_scope and len(contest_audits) != 1)):
            return ProposalTransitionOutcome(
                current_state.model_copy(deep=True), tuple(warnings), (), "rejected",
            )
        return ProposalTransitionOutcome(
            state, tuple(warnings),
            tuple(receipt for receipt in receipts if receipt.event_id in retained_ids
                  or (isinstance(receipt, PostEventAcceptance)
                      and receipt.event_id in retained_historical_ids)),
            "accepted", frozenset(dispatch_ids), tuple(expiry_events),
            tuple(graded_audits), tuple(contest_audits), tuple(composition_audits),
        )


    @staticmethod
    def apply_legacy_delta(
        world: WorldDefinition,
        current_state: WorldState,
        delta: StateDelta,
        turn_index: int,
        allow_npc_relationship_changes: bool = False,
        *,
        _proposal_receipts: list[ProposalAcceptance] | None = None,
        _dispatch_event_ids: set[str] | None = None,
        _player_action: str | None = None,
        _accepted_expiry_events: list[str] | None = None,
        _replay_scope: tuple[str, str] | None = None,
        _graded_audits: list[GradedAuditCapture] | None = None,
        _contest_audits: list[ContestAuditCapture] | None = None,
        _composition_audits: list[CompositionAuditCapture] | None = None,
        _contest_review=None, _contest_rule_id: str | None = None,
        _contest_disengage: bool = False,
        _world_review=None, _dynamic_recipe=None,
        _npc_recipe_admissions=(), _n08_player_plan=None, _oae_local_consents=(),
    ) -> tuple[WorldState, list[str]]:
        """Validate model-proposed state changes, then apply them deterministically."""
        from app.services.npl3_spawn import project_world
        world=project_world(world,current_state)
        from app.services.npl3_life import dead, revival_command
        if (turn_index>current_state.turn_index and dead(world,current_state)
                and not (delta==StateDelta(time_advance_minutes=0)
                         and revival_command(world,current_state,_player_action or ""))):
            return current_state.model_copy(deep=True), ["生命已终止；仅允许已授权复活或存档恢复。"]
        rejection = _historical_event_rejection(current_state)
        if rejection is not None:
            return current_state.model_copy(deep=True), [rejection]
        from app.services.ure_cohort_initialization import validate_cohort_snapshot
        try:
            validate_cohort_snapshot(world, current_state)
        except (ValueError, TypeError, KeyError):
            return current_state.model_copy(deep=True), ["群体分配快照无效，拒绝本回合，未重置成员。"]
        # N08's structured entry is an internal, detached candidate path.
        # A legacy/model delta must never independently settle its reserved
        # transfer even when a different caller bypasses the coordinator.
        if delta.rule_actions or _n08_player_plan is not None:
            from app.services.npl_composition_executor import validate_player_entry_delta
            try:
                validate_player_entry_delta(world, current_state, delta, _n08_player_plan)
            except (ValueError, TypeError, KeyError):
                return current_state.model_copy(deep=True), ["剧情组合行动缺少有效的玩家授权，未执行。"]
        state, _ = migrate_world_state(world, current_state)
        warnings: list[str] = []
        rule_package = _validated_rule_package(world)
        if _dynamic_recipe is not None:
            try:
                from app.services.ure_dynamic_recipe import extend_package, rebind_dynamic_recipe
                _dynamic_recipe = rebind_dynamic_recipe(world, current_state, _dynamic_recipe)
                if (_dynamic_recipe.scope != _replay_scope or _player_action != _dynamic_recipe.rule.label
                        or len(delta.rule_actions) != 1 or delta.rule_actions[0].action_id != _dynamic_recipe.rule_id
                        or delta != StateDelta(time_advance_minutes=0, rule_actions=delta.rule_actions)):
                    raise ValueError("dynamic recipe requires an isolated explicit action")
                rule_package = extend_package(rule_package, _dynamic_recipe)
            except (ValueError, TypeError, KeyError):
                return current_state.model_copy(deep=True), ["组合方案已失效，未执行。"]
        composed_transition_ids: set[str] = set()
        v2_event_ids: set[str] = set()
        if rule_package is None:
            warnings.append("世界规则包格式无效，本回合已停用通用规则行动。")
        else:
            # Contest counters have already been materialized when the world
            # was initialized. Reject corrupt opt-in snapshots before legacy
            # sanitation can reset an in-progress or exhausted match.
            contests = [r.objective_contest for r in rule_package.actions.values()
                        if r.objective_contest is not None]
            if contests:
                actors = [c for c in world.world_bible.characters
                          if c.name == world.protagonist_name]
                try:
                    if len(actors) != 1:
                        raise RuleError("invalid contest actor identity")
                    actor_key = f"character:{actors[0].id}"
                    for contest in contests:
                        targets = [c for c in world.world_bible.characters
                                   if c.id == contest.target_character_id]
                        if len(targets) != 1 or contest.target_key == actor_key:
                            raise RuleError("invalid contest target identity")
                        for key in (actor_key, contest.target_key):
                            read_contest_counters(rule_package, contest,
                                                  current_state.entity_attributes.get(key, {}))
                except (RuleError, ValueError, TypeError):
                    return current_state.model_copy(deep=True), ["竞赛快照计数或身份无效，拒绝本回合，未重置计数。"]
            gates = [gate for rule in rule_package.actions.values()
                     for gate in (rule.objective_work_gate, rule.objective_allocation_gate)
                     if gate is not None]
            if gates:
                actors = [c for c in world.world_bible.characters
                          if c.name == world.protagonist_name]
                try:
                    if len(actors) != 1:
                        raise RuleError("invalid gated actor")
                    values = current_state.entity_attributes.get(f"character:{actors[0].id}", {})
                    gate_keys = {gate.capability_attribute for gate in gates}
                    for gate in gates:
                        resolve_present_gate(rule_package, gate, values)
                    # The legacy initializer may repair ordinary attributes.
                    # For this opt-in composition it must not replenish a
                    # damaged input or reset an upstream qualification check.
                    protected = set(gate_keys)
                    for rule_id, rule in rule_package.actions.items():
                        effects = [*rule.costs, *rule.success_effects, *rule.failure_effects]
                        feeds_gate = rule.objective_check is not None and any(
                            effect.attribute in gate_keys for effect in effects)
                        if feeds_gate:
                            composed_transition_ids.add(rule_id)
                            protected.add(rule.objective_check.capability_attribute)
                        if feeds_gate or rule.objective_work_gate is not None or rule.objective_allocation_gate is not None:
                            protected.update(item.attribute for item in [*rule.conditions, *effects])
                            if rule.objective_work is not None:
                                protected.add(rule.objective_work.output_attribute)
                                protected.update(item.attribute for item in rule.objective_work.inputs)
                    for key in protected:
                        if key in values:
                            rule_package.attributes[key].check(values[key])
                except (RuleError, ValueError, TypeError, KeyError):
                    return current_state.model_copy(deep=True), ["客观门槛快照无效，拒绝本回合，未重置数值。"]
            from app.services.external_resource_grant import validate_debit_snapshot
            try:
                validate_debit_snapshot(world, current_state)
            except (ValueError, TypeError, KeyError):
                return current_state.model_copy(deep=True), ["外部损耗所需原始资源快照无效，拒绝本回合。"]
            # The opt-in v2 contract cannot silently replenish or reset its
            # input/cost/effect counters through the legacy initializer.
            checks_v2 = [r for r in rule_package.actions.values() if is_v2_check(r)]
            if checks_v2 or protected_layered_keys(rule_package):
                try:
                    actors = [c for c in world.world_bible.characters if c.name == world.protagonist_name]
                    if len(actors) != 1:
                        raise RuleError("invalid v2 check actor")
                    values = current_state.entity_attributes.get(f"character:{actors[0].id}", {})
                    if protected_layered_keys(rule_package):
                        # No sanitation of any materialized protected entity,
                        # including non-player characters and factions.
                        entity_keys = {
                            *(f"character:{item.id}" for item in world.world_bible.characters),
                            *(f"faction:{item.id}" for item in world.world_bible.factions),
                        }
                        for key in sorted(entity_keys):
                            validate_layered_values(
                                rule_package, current_state.entity_attributes.get(key, {}))
                    for check_rule in checks_v2:
                        v2_check_inputs(rule_package, check_rule, values)
                    # Same-turn internal social acceptance receives the already
                    # accepted primary snapshot. Preserve its canonical v2
                    # occurrence, not arbitrary story prose or prior-turn events.
                    if allow_npc_relationship_changes and current_state.turn_index == turn_index:
                        configured_ids = {
                            f"turn-{turn_index}-rule-{_safe_id(rule_id)}"[:96]
                            for rule_id, rule in rule_package.actions.items()
                            if is_v2_check(rule) or isinstance(rule, DirectedContestActionRule)
                        }
                        v2_event_ids.update(
                            event.id for event in current_state.events
                            if event.turn_index == turn_index and event.id in configured_ids
                            and event.event_type == "rule_action" and event.source_action_id == event.id
                            and event.actor_ref == EntityRef(kind="character", id=actors[0].id)
                            and ("【URE Check-v2/" in event.summary or "【URE Check-graded-v1；" in event.summary
                                 or "【URE Contest-v2；" in event.summary)
                            and event.summary.endswith("】")
                        )
                except (ValueError, TypeError, KeyError):
                    return current_state.model_copy(deep=True), ["新版检定原始数值无效，拒绝本回合，未重置数值。"]
            warnings.extend(_ensure_entity_attributes(state, world, rule_package))
        rule_action_elapsed = 0
        objective_work_attempt = False
        contest_attempt = False
        directed_attempt = False
        allocation_attempt = False
        composed_transition_attempt = False
        composition_attempt = False
        evolution_attempt = False
        multi_production_attempt = False
        v2_check_attempt = False
        location_ids = {item.id for item in world.world_bible.locations}
        character_ids = {item.id for item in world.world_bible.characters}
        faction_definitions = {item.id: item for item in world.world_bible.factions}
        faction_members_by_id = {
            faction.id: {
                character.id
                for character in world.world_bible.characters
                if faction.id in character.faction_ids
            }
            for faction in world.world_bible.factions
        }
        static_faction_members_by_id = {
            faction_id: frozenset(members)
            for faction_id, members in faction_members_by_id.items()
        }
        # N03 reviewed membership is an accepted durable state transition.
        # Preserve it during legacy F3 normalization rather than overwriting
        # the authoritative member roster with static WorldBible affiliation.
        from app.services.npl_social_information import reviewed_member, dynamic_member
        from app.services.oae_organization import policies as oae_policies, organization_roster
        configured_organizations = oae_policies(world)
        for faction_id, members in faction_members_by_id.items():
            if faction_id in configured_organizations:
                faction_members_by_id[faction_id], _ = organization_roster(world, state, faction_id)
                continue
            for character_id in sorted(character_ids - members):
                if reviewed_member(world, state, faction_id, character_id):
                    members.add(character_id)
        faction_states_by_id = {item.faction_id: item for item in state.faction_states}
        for faction_id, faction in faction_definitions.items():
            members = sorted(faction_members_by_id[faction_id])
            allowed_resources = list(dict.fromkeys(
                resource.strip() for resource in faction.resources if resource.strip()
            ))[:12]
            record = faction_states_by_id.get(faction_id)
            if record is None:
                record = FactionStateRecord(
                    faction_id=faction_id,
                    member_character_ids=members,
                    resource_levels={resource: 50 for resource in allowed_resources},
                )
                state.faction_states.append(record)
                faction_states_by_id[faction_id] = record
            else:
                record.member_character_ids = members
                record.resource_levels = {
                    resource: min(100, max(0, value))
                    for resource, value in record.resource_levels.items()
                    if resource in allowed_resources
                }
                for resource in allowed_resources:
                    record.resource_levels.setdefault(resource, 50)
        state.faction_states = [
            item for item in state.faction_states if item.faction_id in faction_definitions
        ][:50]
        goal_definitions = {
            (character.id, goal.id): goal
            for character in world.world_bible.characters
            for goal in character.goals
        }
        goal_records = {
            (record.character_id, record.goal_id): record
            for record in state.npc_goals
        }
        for goal_key in goal_definitions:
            if goal_key not in goal_records:
                record = NPCGoalRecord(character_id=goal_key[0], goal_id=goal_key[1])
                state.npc_goals.append(record)
                goal_records[goal_key] = record

        start_presence = resolve_npc_presence(
            world,
            current_state.day_index,
            current_state.minute_of_day,
            current_state.npc_travel, life_state=current_state,
        )
        start_presence_by_id = {item.character_id: item for item in start_presence}
        characters_by_id = {item.id: item for item in world.world_bible.characters}
        locations_by_id = {item.id: item for item in world.world_bible.locations}
        source_event_ids: dict[str, str] = {event.id: event.id for event in state.events}
        existing_event_ids = {event.id for event in state.events}
        initial_event_ids = set(existing_event_ids)

        # Declare tokens for every occurrence before any settlement. Rejected
        # proposals still reserve their identities; canonical IDs are not
        # interchangeable with another proposal's raw alias. Rule IDs identify
        # definitions, not events, so only their canonical event IDs are reserved.
        declared_tokens: dict[str, set[tuple[str, int]]] = {}
        occurrence_tokens: dict[tuple[str, int], tuple[str, ...]] = {}
        occurrence_canonical: dict[tuple[str, int], str] = {}
        accepted_occurrences: dict[tuple[str, int], str] = {}
        accepted_occurrence_by_id: dict[str, tuple[str, int]] = {}
        declaration_actors=[c.id for c in world.world_bible.characters if c.name==world.protagonist_name]
        for kind, prefix, proposals in (
            ("story_event", "", delta.events),
            ("npc_interaction", "npc-interaction-", delta.npc_interactions),
            ("faction_action", "faction-action-", delta.faction_actions),
            ("npc_plan_action", "npc-action-", delta.npc_actions),
            ("rule_action", "rule-", delta.rule_actions),
        ):
            for index, item in enumerate(proposals):
                alias = item.action_id if kind == "rule_action" else item.id.strip()
                canonical = f"turn-{turn_index}-{prefix}{_safe_id(alias)}"[:96]
                # URE v2 composition owns a different backend-only canonical
                # receipt ID. Reserve that actual identity before settlement,
                # not the legacy rule ID that the executor never emits.
                if kind=="rule_action" and rule_package is not None and len(declaration_actors)==1:
                    rule=rule_package.actions.get(alias)
                    if isinstance(rule,ReviewedCompositionActionRule) and rule.reviewed_composition.version==2:
                        from app.services.ure_composition_receipts import composition_parent_event_id
                        canonical=composition_parent_event_id(world.id,alias,turn_index,"character:"+declaration_actors[0])
                occurrence = (kind, index)
                tokens = (canonical,) if kind == "rule_action" else (alias, canonical)
                occurrence_tokens[occurrence] = tokens
                occurrence_canonical[occurrence] = canonical
                for token in tokens:
                    declared_tokens.setdefault(token, set()).add(occurrence)

        def unique_occurrence(occurrence):
            return all(
                len(declared_tokens[token]) == 1 and token not in initial_event_ids
                for token in occurrence_tokens[occurrence]
            )

        def bind_occurrence(kind, index, event):
            occurrence = (kind, index)
            accepted_occurrences[occurrence] = event.id
            accepted_occurrence_by_id[event.id] = occurrence

        def resolve_post_event_source(raw_key: str, *, report: bool = True) -> WorldEventRecord | None:
            key = raw_key.strip()
            owners = declared_tokens.get(key, set())
            occurrence = next(iter(owners)) if len(owners) == 1 else None
            resolved = key
            if occurrence is not None:
                resolved = accepted_occurrences.get(occurrence, "")
            elif not owners:
                occurrence = accepted_occurrence_by_id.get(key)
            if occurrence is not None and unique_occurrence(occurrence) and not resolved:
                # A unique declared proposal may have failed its own settlement
                # or not yet reached its phase. That is not an alias collision.
                if report:
                    warnings.append("接受后副作用的来源事件尚未接纳。")
                return None
            if (not key or len(owners) > 1 or
                (occurrence is not None and (
                    not unique_occurrence(occurrence)
                    or resolved != occurrence_canonical[occurrence]
                    or accepted_occurrences.get(occurrence) != resolved
                    or any(event.id in occurrence_tokens[occurrence] and event.id != resolved
                           for event in state.events)
                ))):
                if report:
                    warnings.append("接受后副作用的来源事件别名冲突或不明确。")
                return None
            matches = [event for event in state.events if event.id == resolved]
            return matches[0] if len(matches) == 1 else None

        def record_event_acceptance(kind, index, proposal, event, causes, known_claims=()):
            # Bind independently of receipt collection: legacy/JEV callers must
            # obey the same evidence rules even when no narrative is produced.
            requested = [resolve_post_event_source(key, report=False) for key in causes]
            complete = (
                all(source is not None for source in requested)
                and {source.id for source in requested if source is not None}
                    == set(event.caused_by_event_ids)
                and set(known_claims).issubset(event.known_by_character_ids)
            )
            parent_ids = set(event.caused_by_event_ids)
            sources = tuple((parent.id, parent.model_dump_json())
                            for parent in state.events if parent.id in parent_ids)
            bind_occurrence(kind, index, event)
            if _proposal_receipts is not None:
                _proposal_receipts.append(EventAcceptance(
                    kind=kind, proposal_index=index, event_id=event.id,
                    proposal_json=proposal.model_dump_json(), event_json=event.model_dump_json(),
                    source_events=sources, claims_complete=complete,
                ))

        # Never resolve player relationship sources through the shared mutable alias
        # map: only the exact occurrences actually accepted in this invocation qualify.
        player_relationship_sources: list[tuple[str, WorldEventRecord]] = []

        def is_trusted_evidence(event: WorldEventRecord) -> bool:
            # Historical evidence belongs to the authoritative input snapshot.
            # Only events newly accepted by this invocation may use the exact
            # application-turn exception. An external future record is not evidence.
            if event.id in initial_event_ids:
                return event.turn_index <= current_state.turn_index
            return event.turn_index == turn_index

        def lifecycle_evidence_is_eligible(event: WorldEventRecord | None) -> bool:
            # Historical records must already have occurred in the input
            # snapshot; only newly accepted occurrences may use the advanced
            # clock. Matching turn numbers alone do not establish eligibility.
            if event is None or not is_trusted_evidence(event):
                return False
            clock = current_state if event.id in initial_event_ids else state
            return (event.day_index, event.minute_of_day) <= (clock.day_index, clock.minute_of_day)

        def reject_untrusted_evidence(event: WorldEventRecord | None) -> bool:
            if event is not None and not is_trusted_evidence(event):
                warnings.append("忽略了未来事件或非本次回合接纳的事件证据。")
                return True
            return False

        existing_memory_keys = {
            (memory.character_id, memory.source_event_id, memory.content)
            for memory in state.npc_memories
        }
        interaction_labels = {
            "conversation": "交谈",
            "cooperation": "合作",
            "conflict": "冲突",
            "exchange": "交换信息",
            "support": "支持",
            "other": "互动",
        }

        # NPC interactions happen at the start-of-turn world time. The model only
        # proposes them; the backend resolves presence, witnesses and private memories.
        from app.compat.legacy_actions import adapt_npc_interaction_proposal
        from app.domain.actions import ActionRequest
        from app.services.action_executor import ActionExecutor
        from app.services.action_preconditions import (
            build_action_validation_context, validate_action_preconditions,
        )

        interaction_executor = ActionExecutor()
        protagonist_matches = [
            item.id for item in world.world_bible.characters
            if item.name.strip() == world.protagonist_name.strip()
        ]
        protagonist_id = protagonist_matches[0] if len(protagonist_matches) == 1 else None
        # F2.3 treats the protagonist's current_location_id as authoritative.
        # Keep this interaction-only view separate from NPC schedule presence so
        # player identity does not leak into NPC plans or group-action resolution.
        interaction_presence = [
            item for item in start_presence if item.character_id != protagonist_id
        ]
        if protagonist_id is not None and state.current_location_id in location_ids:
            interaction_presence.append(NPCPresenceRecord(
                character_id=protagonist_id,
                location_id=state.current_location_id,
                activity="protagonist_current_location",
            ))
        interaction_presence_by_id = {
            item.character_id: item for item in interaction_presence
        }
        for proposal_index, proposal in enumerate(delta.npc_interactions):
            actor_id = proposal.actor_character_id.strip()
            target_id = proposal.target_character_id.strip()
            if actor_id not in character_ids or target_id not in character_ids or dead(world,state,actor_id) or dead(world,state,target_id):
                warnings.append("忽略了引用未知或死亡人物的 NPC 互动。")
                continue
            if actor_id == target_id:
                warnings.append("忽略了人物与自己互动的提议。")
                continue
            if proposal.location_id not in location_ids:
                warnings.append("忽略了发生地点无效的 NPC 互动。")
                continue
            actor_presence = interaction_presence_by_id.get(actor_id)
            target_presence = interaction_presence_by_id.get(target_id)
            if (
                actor_presence is None
                or target_presence is None
                or actor_presence.location_id != target_presence.location_id
                or actor_presence.location_id != proposal.location_id
            ):
                warnings.append("忽略了不在同一地点同时在场的 NPC 互动。")
                continue

            proposed_id = proposal.id.strip()
            safe_id = _safe_id(proposed_id)
            if not safe_id:
                warnings.append("忽略了缺少有效 ID 的 NPC 互动。")
                continue
            event_id = f"turn-{turn_index}-npc-interaction-{safe_id}"[:96]
            from app.services.oae_organization import reviewed_consent_interaction_allowed
            if not reviewed_consent_interaction_allowed(world, event_id, actor_id, target_id,
                    proposal.interaction_type, protagonist_id):
                warnings.append("组织同意事件必须由指定人物自主合作并绑定审核对象。")
                continue
            from app.services.oae_local_decision import reserved_local_consent
            if reserved_local_consent(world, event_id) and proposal not in _oae_local_consents:
                warnings.append("组织意愿必须通过独立本地利益判断，拒绝未经授权的同意事件。")
                continue
            if event_id in existing_event_ids:
                warnings.append("忽略了重复的 NPC 互动事件。")
                continue

            summary = proposal.summary.strip()[:500]
            if not summary:
                warnings.append("忽略了内容为空的 NPC 互动。")
                continue

            participant_ids = [actor_id, target_id]
            accepted_same_turn_event_ids = frozenset(
                event.id for event in state.events
                if event.id not in initial_event_ids and event.turn_index == turn_index
            )
            selected_cause_ids = [
                source.id if (source := resolve_post_event_source(item, report=False)) is not None
                else item.strip()
                for item in proposal.caused_by_event_ids
            ]
            events_by_id = {event.id: event for event in state.events}
            if any(
                event_id in events_by_id
                and events_by_id[event_id].turn_index > state.turn_index
                and event_id not in accepted_same_turn_event_ids
                for event_id in selected_cause_ids
            ):
                warnings.append("NPC 互动不能引用未来事件。")
                continue

            # Resolve model-selected causes against current event knowledge first.
            # The resulting canonical IDs, not the raw proposal IDs, become the
            # trusted evidence supplied to the typed interaction handler.
            cause_event_ids = _resolve_causal_event_ids(
                proposal.caused_by_event_ids,
                source_event_ids,
                state.events,
                participant_ids,
                warnings,
                evidence_is_trusted=is_trusted_evidence,
                not_after_absolute_minute=(state.day_index - 1) * 1440 + state.minute_of_day,
                source_resolver=resolve_post_event_source,
            )
            if proposal.caused_by_event_ids and not cause_event_ids:
                warnings.append("因缺少有效的知情前因，已拒绝该 NPC 互动。")
                continue

            is_player_actor = protagonist_id is not None and actor_id == protagonist_id
            action_request: ActionRequest | None = None
            if not is_player_actor:
                try:
                    context = build_action_validation_context(
                        world,
                        state,
                        accepted_same_turn_event_ids=accepted_same_turn_event_ids,
                        application_turn_index=turn_index if accepted_same_turn_event_ids else None,
                    )
                    request = ActionRequest(
                        action_id=event_id,
                        intent=summary,
                        actor_ref=EntityRef(kind="character", id=actor_id),
                        target_refs=[EntityRef(kind="character", id=target_id)],
                        location_ref=EntityRef(kind="location", id=proposal.location_id),
                        requested_by="npc",
                        expected_turn_index=state.turn_index,
                        evidence_event_ids=cause_event_ids,
                    )
                    canonical_proposal = proposal.model_copy(update={
                        "caused_by_event_ids": cause_event_ids,
                        "summary": summary,
                    })
                    candidate_proposal = adapt_npc_interaction_proposal(
                        canonical_proposal, request, context.entity_catalog,
                    )
                    preconditions = validate_action_preconditions(
                        context, request, candidate_proposal,
                    )
                    result = interaction_executor.execute(
                        context, request, candidate_proposal, preconditions,
                    )
                except (ValueError, TypeError) as exc:
                    warnings.append(f"NPC 互动无法绑定可信上下文，已拒绝该互动：{str(exc)[:120]}。")
                    continue

                if result.status == "blocked":
                    legacy_warning_by_code = {
                        "npc_interaction_target_count": "NPC 互动必须且只能指定一名不同的人物。",
                        "npc_interaction_target_kind_invalid": "NPC 互动只能以人物作为目标。",
                        "npc_interaction_self_target": "忽略了人物与自己互动的提议。",
                        "npc_interaction_participants_unsupported": "当前 NPC 互动只支持一名发起者和一名目标。",
                        "npc_interaction_location_required": "忽略了发生地点无效的 NPC 互动。",
                        "npc_interaction_causes_invalid": "因缺少有效的知情前因，已拒绝该 NPC 互动。",
                        "npc_interaction_kind_unsupported": "NPC 互动类型不受当前规则支持，已拒绝该互动。",
                        "evidence_event_future": "NPC 互动不能引用未来事件。",
                        "evidence_event_unresolved": "因缺少有效的知情前因，已拒绝该 NPC 互动。",
                        "evidence_not_known": "因缺少有效的知情前因，已拒绝该 NPC 互动。",
                        "npc_interaction_summary_invalid": "忽略了内容为空的 NPC 互动。",
                        "npc_interaction_parameters_invalid": "NPC 互动包含无效元数据，已拒绝该互动。",
                    }
                    warnings.append(
                        result.warnings[0] if result.warnings
                        else legacy_warning_by_code.get(
                            result.reason_code or "",
                            f"NPC 互动未通过统一行动校验（{result.reason_code or 'unknown'}），已拒绝该互动。",
                        )
                    )
                    continue

                if (
                    result.candidate_state.model_dump(mode="json")
                    != context.state.model_dump(mode="json")
                ):
                    warnings.append("NPC 互动处理器返回了超出事件提议范围的候选状态，已拒绝该互动。")
                    continue
                action_request = request

            location = locations_by_id[proposal.location_id]
            actor = characters_by_id[actor_id]
            target = characters_by_id[target_id]
            known_by = [actor_id, target_id]
            known_by.extend(
                item.character_id
                for item in interaction_presence
                if item.location_id == proposal.location_id
                and item.character_id not in known_by
            )
            known_by = list(dict.fromkeys(known_by))[:12]
            # The non-protagonist path uses the accepted ActionRequest. The
            # protagonist compatibility path uses only the canonical protagonist
            # identity and the already validated, co-present target.
            event_action_fields = (
                _accepted_action_event_fields(action_request)
                if action_request is not None
                else {
                    "actor_ref": EntityRef(kind="character", id=protagonist_id),
                    "target_refs": [EntityRef(kind="character", id=target_id)],
                }
            )
            event = WorldEventRecord(
                id=event_id,
                turn_index=turn_index,
                summary=summary,
                location_id=proposal.location_id,
                participant_character_ids=participant_ids,
                known_by_character_ids=known_by,
                event_type="npc_interaction",
                world_time=current_state.world_time,
                day_index=current_state.day_index,
                minute_of_day=current_state.minute_of_day,
                caused_by_event_ids=cause_event_ids,
                importance=proposal.importance,
                **event_action_fields,
            )
            state.events.append(event)
            record_event_acceptance("npc_interaction", proposal_index, proposal, event,
                                    proposal.caused_by_event_ids)
            player_relationship_sources.append((proposed_id, event))
            existing_event_ids.add(event_id)
            source_event_ids[proposed_id] = event_id
            source_event_ids[event_id] = event_id

            interaction_label = interaction_labels.get(proposal.interaction_type, "互动")
            for witness_id in known_by:
                if witness_id == actor_id:
                    memory_text = f"我与{target.name}在{location.name}进行了{interaction_label}：{summary}"
                elif witness_id == target_id:
                    memory_text = f"我与{actor.name}在{location.name}进行了{interaction_label}：{summary}"
                else:
                    memory_text = f"我在{location.name}目睹了{actor.name}与{target.name}的互动：{summary}"
                memory_key = (witness_id, event_id, memory_text[:500])
                if memory_key in existing_memory_keys:
                    continue
                state.npc_memories.append(NPCMemoryRecord(
                    id=f"memory-{turn_index}-{_safe_id(witness_id)}-{len(state.npc_memories) + 1}"[:96],
                    character_id=witness_id,
                    content=memory_text[:500],
                    source_event_id=event_id,
                    turn_index=turn_index,
                    importance=proposal.importance,
                ))
                existing_memory_keys.add(memory_key)

        # Faction actions are bounded, evidence-backed world events. A faction can
        # act only through its defined members and resources; no omniscient faction AI.
        processed_faction_ids = (
            accepted_action_actors(current_state, "faction_action", "faction", turn_index)
            if turn_index == current_state.turn_index else set()
        )
        faction_relation_by_pair = {
            tuple(sorted((item.faction_a_id, item.faction_b_id))): item
            for item in state.faction_relations
            if item.faction_a_id != item.faction_b_id
        }
        action_types_requiring_target = {
            "diplomacy", "trade", "intelligence", "sabotage", "conflict"
        }
        for proposal_index, proposal in enumerate(delta.faction_actions):
            faction_id = proposal.faction_id.strip()
            faction = faction_definitions.get(faction_id)
            faction_state = faction_states_by_id.get(faction_id)
            if faction is None or faction_state is None:
                warnings.append("忽略了引用未知势力的行动。")
                continue
            if faction_id in processed_faction_ids:
                warnings.append("同一势力每回合最多执行一个行动。")
                continue

            actor_ids = list(dict.fromkeys(
                character_id.strip() for character_id in proposal.actor_character_ids
                if character_id.strip()
            ))
            if (
                not actor_ids
                or any(character_id not in character_ids or dead(world,state,character_id) for character_id in actor_ids)
                or any(
                    character_id not in faction_members_by_id[faction_id]
                    or (faction_id not in configured_organizations
                        and character_id not in static_faction_members_by_id[faction_id]
                        and not dynamic_member(world, state, faction_id, character_id))
                    for character_id in actor_ids
                )
            ):
                warnings.append("势力行动者必须是该势力中已定义的人物成员。")
                continue

            from app.services.oae_organization import permitted as oae_permitted
            if faction_id in configured_organizations and protagonist_id in actor_ids:
                from app.services.oae_management import parse_command, approval_proposal
                command = parse_command(_player_action or "")
                approved = approval_proposal(world, current_state, command) if command else None
                if approved != proposal:
                    warnings.append("组织玩家代表的批准必须来自明确的本地审批命令。")
                    continue
            if not all(oae_permitted(world, state, faction_id, actor_id, proposal.action_type)
                       for actor_id in actor_ids):
                warnings.append("组织行动缺少明确职位权限。")
                continue

            target_faction_id = (proposal.target_faction_id or "").strip() or None
            from app.services.oae2_lifecycle import retired as retired_organization
            if target_faction_id and (
                target_faction_id not in faction_definitions or target_faction_id == faction_id
                or retired_organization(state,target_faction_id)
            ):
                warnings.append("忽略了无效或指向自身的目标势力。")
                continue
            if proposal.action_type in action_types_requiring_target and not target_faction_id:
                warnings.append("该类势力行动必须指定有效的目标势力。")
                continue

            target_ids = list(dict.fromkeys(
                character_id.strip() for character_id in proposal.target_character_ids
                if character_id.strip()
            ))
            if target_ids and not target_faction_id:
                from app.services.oae_organization import internal_target_allowed
                if not internal_target_allowed(world, faction_id, proposal.action_type,
                        f"turn-{turn_index}-faction-action-{_safe_id(proposal.id)}"[:96],
                        actor_ids, target_ids):
                    warnings.append("指定目标人物时必须同时指定目标势力，或绑定已审核的组织内部改革。")
                    continue
            if target_faction_id and any(
                character_id not in character_ids
                or character_id not in faction_members_by_id[target_faction_id]
                for character_id in target_ids
            ):
                warnings.append("目标人物必须属于指定的目标势力。")
                continue

            location_id = (proposal.location_id or "").strip() or None
            if location_id and location_id not in location_ids:
                warnings.append("势力行动引用了不存在的地点。")
                continue
            participant_ids = list(dict.fromkeys(actor_ids + target_ids))
            if location_id and any(
                character_id not in start_presence_by_id
                or start_presence_by_id[character_id].location_id != location_id
                for character_id in participant_ids
            ):
                warnings.append("势力行动的所有现场参与者必须同时位于指定地点。")
                continue

            source_event = resolve_post_event_source(proposal.source_event_id)
            source_event_id = source_event.id if source_event is not None else ""
            if (
                source_event is None
                or any(character_id not in source_event.known_by_character_ids for character_id in actor_ids)
            ):
                warnings.append("势力行动必须依据所有行动者都已知晓的真实事件。")
                continue

            safe_id = _safe_id(proposal.id)
            if not safe_id:
                warnings.append("忽略了缺少有效 ID 的势力行动。")
                continue
            event_id = f"turn-{turn_index}-faction-action-{safe_id}"[:96]
            if event_id in existing_event_ids:
                warnings.append("忽略了重复的势力行动事件。")
                continue

            summary = proposal.summary.strip()[:500]
            if not summary:
                warnings.append("忽略了内容为空的势力行动。")
                continue

            target_faction_state = (
                faction_states_by_id.get(target_faction_id) if target_faction_id else None
            )
            target_faction = (
                faction_definitions.get(target_faction_id) if target_faction_id else None
            )
            relation_pair: tuple[str, str] | None = (
                tuple(sorted((faction_id, target_faction_id)))
                if target_faction_id else None
            )
            relation_record = faction_relation_by_pair.get(relation_pair) if relation_pair else None

            cause_event_ids = _resolve_causal_event_ids(
                [proposal.source_event_id],
                source_event_ids,
                state.events,
                participant_ids,
                warnings,
                evidence_is_trusted=is_trusted_evidence,
                not_after_absolute_minute=(state.day_index - 1) * 1440 + state.minute_of_day,
                source_resolver=resolve_post_event_source,
            )
            if not cause_event_ids:
                warnings.append("因缺少有效的知情前因，已拒绝该势力行动。")
                continue

            # Only events newly accepted earlier in this facade invocation may use
            # the narrow same-turn evidence allowance. Pre-existing future events
            # remain outside this trusted set and are still rejected by F2.3.
            accepted_same_turn_event_ids = frozenset(
                event.id for event in state.events
                if event.id not in initial_event_ids and event.turn_index == turn_index
            )
            from app.compat.legacy_actions import adapt_faction_action_proposal
            from app.domain.actions import ActionRequest
            from app.services.action_executor import ActionExecutor
            from app.services.action_preconditions import (
                build_action_validation_context, validate_action_preconditions,
            )

            try:
                context = build_action_validation_context(
                    world,
                    state,
                    accepted_same_turn_event_ids=accepted_same_turn_event_ids,
                    application_turn_index=turn_index if accepted_same_turn_event_ids else None,
                )
                request = ActionRequest(
                    action_id=event_id,
                    intent=summary,
                    actor_ref=EntityRef(kind="faction", id=faction_id),
                    target_refs=[
                        *([EntityRef(kind="faction", id=target_faction_id)] if target_faction_id else []),
                        *[EntityRef(kind="character", id=item) for item in target_ids],
                    ],
                    participant_refs=[EntityRef(kind="character", id=item) for item in actor_ids],
                    location_ref=EntityRef(kind="location", id=location_id) if location_id else None,
                    requested_by="group",
                    expected_turn_index=state.turn_index,
                    evidence_event_ids=[source_event_id],
                )
                canonical_proposal = proposal.model_copy(update={"source_event_id": source_event_id})
                candidate_proposal = adapt_faction_action_proposal(
                    canonical_proposal, request, context.entity_catalog,
                )
                preconditions = validate_action_preconditions(context, request, candidate_proposal)
            except (ValueError, TypeError) as exc:
                message = str(exc)
                if "legacy resource" in message or "resource delta" in message:
                    warnings.append("势力行动的资源名称或变化幅度无效，已拒绝整个行动。")
                else:
                    warnings.append(f"势力行动无法绑定可信上下文，已拒绝该行动：{message[:120]}。")
                continue

            result = ActionExecutor().execute(context, request, candidate_proposal, preconditions)
            if result.status == "blocked":
                legacy_warning_by_code = {
                    "group_representative_not_member": "势力行动者必须是该势力中已定义的人物成员。",
                    "group_target_faction_required": "该类势力行动必须指定有效的目标势力。",
                    "group_target_member_requires_target_faction": "指定目标人物时必须同时指定目标势力。",
                    "group_target_member_not_in_target_faction": "目标人物必须属于指定的目标势力。",
                    "group_target_faction_self": "忽略了无效或指向自身的目标势力。",
                    "group_target_state_missing": "目标势力尚无可用的权威状态。",
                    "evidence_event_future": "势力行动不能依据未来事件。",
                    "evidence_not_known": "势力行动必须依据所有行动者都已知晓的真实事件。",
                    "evidence_event_unresolved": "势力行动必须依据所有行动者都已知晓的真实事件。",
                    "group_source_evidence_required": "因缺少有效的知情前因，已拒绝该势力行动。",
                }
                warning = (
                    result.warnings[0] if result.warnings
                    else legacy_warning_by_code.get(
                        result.reason_code or "", "势力行动未通过统一行动校验，已拒绝该行动。"
                    )
                )
                warnings.append(warning)
                continue

            candidate_state = result.candidate_state
            context_state_dump = context.state.model_dump(mode="json")
            candidate_state_dump = candidate_state.model_dump(mode="json")
            for allowed_field in ("faction_states", "faction_relations"):
                candidate_state_dump[allowed_field] = context_state_dump[allowed_field]
            if candidate_state_dump != context_state_dump:
                warnings.append("势力行动处理器返回了超出组织数值结算范围的候选状态，已拒绝该行动。")
                continue

            candidate_factions_by_id = {
                item.faction_id: item for item in candidate_state.faction_states
            }
            candidate_actor_state = candidate_factions_by_id.get(faction_id)
            candidate_target_state = (
                candidate_factions_by_id.get(target_faction_id) if target_faction_id else None
            )
            candidate_relations_by_pair = {
                tuple(sorted((item.faction_a_id, item.faction_b_id))): item
                for item in candidate_state.faction_relations
                if item.faction_a_id != item.faction_b_id
            }
            candidate_relation = (
                candidate_relations_by_pair.get(relation_pair) if relation_pair else None
            )
            if (
                candidate_actor_state is None
                or (target_faction_id is not None and proposal.target_resource_deltas and candidate_target_state is None)
                or (relation_pair is not None and candidate_relation is None)
            ):
                warnings.append("势力行动候选状态缺少必要的权威记录，已拒绝该行动。")
                continue

            known_by = list(participant_ids)
            if location_id:
                known_by.extend(
                    item.character_id
                    for item in start_presence
                    if item.location_id == location_id and item.character_id not in known_by
                )
            known_by = list(dict.fromkeys(known_by))[:12]
            location_name = locations_by_id[location_id].name if location_id else "未指定地点"
            faction_name = faction.name
            target_name = faction_definitions[target_faction_id].name if target_faction_id else ""
            event = WorldEventRecord(
                id=event_id,
                turn_index=turn_index,
                summary=summary,
                location_id=location_id,
                participant_character_ids=participant_ids,
                known_by_character_ids=known_by,
                event_type="faction_action",
                world_time=current_state.world_time,
                day_index=current_state.day_index,
                minute_of_day=current_state.minute_of_day,
                caused_by_event_ids=cause_event_ids,
                importance=3,
                **_accepted_action_event_fields(request),
            )
            state.events.append(event)
            record_event_acceptance("faction_action", proposal_index, proposal, event,
                                    [proposal.source_event_id])
            existing_event_ids.add(event_id)
            source_event_ids[proposal.id.strip()] = event_id
            source_event_ids[event_id] = event_id

            # Accept only the handler's faction numeric candidate. Keep the live
            # FactionStateRecord / FactionRelationRecord objects stable so the facade
            # indexes used by subsequent actions cannot become stale.
            faction_state.influence = candidate_actor_state.influence
            faction_state.cohesion = candidate_actor_state.cohesion
            faction_state.resource_levels = dict(candidate_actor_state.resource_levels)
            if target_faction_state is not None and candidate_target_state is not None:
                target_faction_state.resource_levels = dict(candidate_target_state.resource_levels)
                if proposal.target_resource_deltas:
                    target_faction_state.last_event_id = event_id
                    target_faction_state.last_updated_turn = turn_index
            faction_state.last_event_id = event_id
            faction_state.last_updated_turn = turn_index

            if relation_pair is not None and target_faction_id and candidate_relation is not None:
                if relation_record is None:
                    relation_record = candidate_relation.model_copy(deep=True)
                    state.faction_relations.append(relation_record)
                    faction_relation_by_pair[relation_pair] = relation_record
                else:
                    relation_record.score = candidate_relation.score
                    relation_record.label = candidate_relation.label
                relation_record.last_event_id = event_id
                relation_record.last_updated_turn = turn_index

            for witness_id in known_by:
                witness = characters_by_id[witness_id]
                if witness_id in participant_ids:
                    memory_text = f"我参与了{faction_name}的行动：{summary}"
                else:
                    memory_text = f"我在{location_name}目睹了{faction_name}的行动：{summary}"
                if target_name:
                    memory_text = f"{memory_text}（涉及{target_name}）"
                memory_key = (witness_id, event_id, memory_text[:500])
                if memory_key in existing_memory_keys:
                    continue
                state.npc_memories.append(NPCMemoryRecord(
                    id=f"memory-{turn_index}-{_safe_id(witness_id)}-faction-{len(state.npc_memories) + 1}"[:96],
                    character_id=witness_id,
                    content=memory_text[:500],
                    source_event_id=event_id,
                    turn_index=turn_index,
                    importance=3,
                ))
                existing_memory_keys.add(memory_key)
            processed_faction_ids.add(faction_id)


        # Only the player-controlled protagonist may initiate this first integrated action type.
        if delta.rule_actions:
            protagonist_id = _character_id_by_name(world, world.protagonist_name)
            if rule_package is None or not rule_package.actions:
                warnings.append("当前世界没有可执行的通用行动规则。")
            elif protagonist_id is None:
                warnings.append("找不到玩家控制的主角，已拒绝通用行动。")
            else:
                # Local imports keep the legacy facade -> shared validator dependency
                # acyclic. Only this payload is delegated in the first F2.4-D slice.
                from app.compat.legacy_actions import adapt_rule_action_proposal
                from app.domain.actions import ActionRequest
                from app.services.action_executor import ActionExecutor, RulePackageActionHandler
                from app.services.action_preconditions import (
                    build_action_validation_context, validate_action_preconditions,
                )

                # Keep the legacy facade's type-qualified target contract.
                known_entities = {
                    ref.storage_key: ref
                    for ref in (
                        *[EntityRef(kind="character", id=item) for item in sorted(character_ids)],
                        *[EntityRef(kind="faction", id=item) for item in sorted(faction_definitions)],
                    )
                }
                executor = ActionExecutor(handlers={
                    "rule": RulePackageActionHandler(execution_turn_index=turn_index, replay_scope=_replay_scope,
                        contest_review=_contest_review or _world_review,
                        contest_rule_id=_contest_rule_id,
                        contest_disengage=_contest_disengage, player_action=_player_action,
                        **({"dynamic_recipe": _dynamic_recipe} if _dynamic_recipe is not None else {})),
                })
                from app.services.opportunity_rules import (
                    is_opportunity_rule, is_claim_rule, is_decline_rule, match_opportunity_rule, opportunity_rule_candidate,
                )
                base_rule_package = rule_package
                from app.services.npl3_modifiers import project_package, verify_modified_ordinary
                for proposal_index, proposal in enumerate(delta.rule_actions):
                    rule_package = base_rule_package
                    try:
                        if _dynamic_recipe is None:
                            rule_package = project_package(world, state, base_rule_package, protagonist_id, proposal.action_id)
                            if rule_package != project_package(world, current_state, base_rule_package, protagonist_id, proposal.action_id):
                                raise ValueError("modifier input changed during model projection")
                    except (ValueError, TypeError, KeyError, StopIteration):
                        warnings.append("机制参数修正无效，未接受通用行动。")
                        continue
                    modified_rule = rule_package is not base_rule_package
                    from app.services.npl3_effects import ability_rule_available
                    if not ability_rule_available(world,state,protagonist_id,proposal.action_id):
                        warnings.append("尚未获得已审核的行动能力。")
                        continue
                    opportunity_claim = is_opportunity_rule(world, proposal.action_id)
                    from app.services.ure_cohort_initialization import is_cohort_promotion_rule, promotion_candidate, cohort_ledger
                    cohort_promotion = is_cohort_promotion_rule(world, proposal.action_id)
                    expected_promotion = None
                    objective_rule = rule_package.actions.get(proposal.action_id)
                    graded_attempt = isinstance(objective_rule, GradedActionRule)
                    directed_attempt = isinstance(objective_rule, DirectedContestActionRule)
                    objective_report = None
                    work_report = None
                    contest_report = None
                    allocation_report = None
                    composition_attempt = isinstance(
                        objective_rule, ReviewedCompositionActionRule)
                    evolution_attempt = isinstance(
                        objective_rule, ReviewedEvolutionActionRule)
                    multi_production_attempt = (isinstance(objective_rule, ReviewedProductionActionRule)
                                                and objective_rule.reviewed_production.version == 2)
                    production_recomputed = None
                    if multi_production_attempt:
                        label = objective_rule.label.strip()
                        from app.services.ure_production_adapter import reviewed_plan
                        try:
                            plan = reviewed_plan(objective_rule.reviewed_production, rule_package.attributes)
                            actor_key = f"character:{protagonist_id}"
                            original = current_state.entity_attributes.get(actor_key, {})
                            projected = state.entity_attributes.get(actor_key, {})
                            keys = set(plan.world_keys()) | {c.attribute for c in objective_rule.conditions}
                            if (not label or (_player_action or "").strip() != label
                                    or proposal.summary.strip() != label or opportunity_claim or cohort_promotion
                                    or proposal.target_entity_id
                                    or sum(r.label.strip().casefold() == label.casefold()
                                           for r in rule_package.actions.values()) != 1
                                    or any(k not in original or original[k] != projected.get(k) for k in keys)):
                                raise RuleError("explicit multi-production action and live inventory required")
                        except (ValueError, TypeError, KeyError):
                            warnings.append("多资源生产需要玩家明确选择及有效库存。")
                            continue
                    authoritative_baseline = None
                    composition_recomputed = None
                    evolution_recomputed = None
                    v2_replay_identity = None
                    v2_trace = None
                    if objective_rule is not None and (objective_rule.objective_check is not None
                                                       or objective_rule.objective_work is not None
                                                       or objective_rule.objective_contest is not None
                                                       or objective_rule.objective_allocation_gate is not None
                                                       or directed_attempt):
                        # Explicit player intent and actor-only public checks; a
                        # model proposal cannot initiate or choose the result.
                        label = objective_rule.label.strip()
                        expected_player_label = label
                        if directed_attempt and _contest_disengage:
                            from app.services.ure_contest_disengagement import withdrawal_identity
                            expected_player_label = withdrawal_identity(rule_package)[1]
                        gated_claim = objective_rule.objective_allocation_gate is not None
                        if ((opportunity_claim and not gated_claim)
                                or (gated_claim and not is_claim_rule(world, proposal.action_id))
                                or not label or (_player_action or "").strip() != expected_player_label
                                or proposal.summary.strip() != label
                                or sum(r.label.strip().casefold() == label.casefold()
                                       for r in rule_package.actions.values()) != 1):
                            warnings.append("客观检定需要玩家明确选择已配置的行动。")
                            continue
                        objective_work_attempt = objective_rule.objective_work is not None
                        contest_attempt = objective_rule.objective_contest is not None
                        allocation_attempt = gated_claim
                        composed_transition_attempt = proposal.action_id in composed_transition_ids
                        v2_check_attempt = is_v2_check(objective_rule)
                        try:
                            if directed_attempt and (_contest_rule_id != proposal.action_id
                                    or _contest_audits is None
                                    or (_contest_review is None
                                        and (_replay_scope is None
                                             or _replay_scope[0] != "ephemeral"))
                                    or opportunity_claim or cohort_promotion
                                    or current_state.entity_attributes != state.entity_attributes
                                    or current_state.faction_states != state.faction_states
                                    or current_state.entity_states != state.entity_states
                                    or current_state.npc_travel != state.npc_travel
                                    or current_state.current_location_id != state.current_location_id
                                    or current_state.turn_index != state.turn_index
                                    or current_state.day_index != state.day_index
                                    or current_state.minute_of_day != state.minute_of_day):
                                raise RuleError("directed contest requires original reviewed structured snapshot")
                            if cohort_promotion:
                                if (opportunity_claim or not v2_check_attempt
                                        or cohort_ledger(world, current_state) != cohort_ledger(world, state)):
                                    raise RuleError("cohort promotion snapshot changed")
                                expected_promotion = promotion_candidate(world, state, proposal.action_id, turn_index)
                            if gated_claim:
                                actor_key = f"character:{protagonist_id}"
                                allocation_report = resolve_allocation_gate(
                                    rule_package, proposal.action_id, objective_rule,
                                    current_state.entity_attributes.get(actor_key, {}))
                                projected_gate = resolve_allocation_gate(
                                    rule_package, proposal.action_id, objective_rule,
                                    state.entity_attributes.get(actor_key, {}))
                                if (allocation_report is None or not allocation_report.success
                                        or allocation_report != projected_gate):
                                    raise RuleError("allocation gate not met or snapshot changed")
                            if graded_attempt:
                                actor_key = f"character:{protagonist_id}"
                                if (cohort_promotion or opportunity_claim
                                        or current_state.entity_attributes.get(actor_key) != state.entity_attributes.get(actor_key)
                                        or current_state.current_location_id != state.current_location_id
                                        or current_state.turn_index != state.turn_index
                                        or current_state.day_index != state.day_index
                                        or current_state.minute_of_day != state.minute_of_day):
                                    raise RuleError("graded original snapshot changed")
                            else:
                                # Inspect original attributes before legacy sanitation can
                                # replace a corrupt input with the configured default.
                                objective_report = resolve_objective_check(
                                    rule_package, objective_rule,
                                    current_state.entity_attributes.get(f"character:{protagonist_id}", {}),
                                    location_id=current_state.current_location_id,
                                )
                                projected_report = resolve_objective_check(
                                    rule_package, objective_rule,
                                    state.entity_attributes.get(f"character:{protagonist_id}", {}),
                                    location_id=state.current_location_id,
                                )
                                if objective_rule.objective_check is not None and (
                                        objective_report is None or projected_report is None
                                        or objective_report.capability != projected_report.capability):
                                    raise RuleError("objective snapshot changed")
                                if v2_check_attempt:
                                    actor_key = f"character:{protagonist_id}"
                                    if (v2_check_inputs(rule_package, objective_rule,
                                                       current_state.entity_attributes.get(actor_key, {}))
                                            != v2_check_inputs(rule_package, objective_rule,
                                                               state.entity_attributes.get(actor_key, {}))
                                            or state.current_location_id != current_state.current_location_id
                                            or objective_report != projected_report):
                                        raise RuleError("v2 check snapshot changed")
                            if objective_work_attempt:
                                actor_key = f"character:{protagonist_id}"
                                original_values = current_state.entity_attributes.get(actor_key, {})
                                projected_values = state.entity_attributes.get(actor_key, {})
                                work_report = resolve_objective_work(rule_package, objective_rule, original_values)
                                projected_work = resolve_objective_work(rule_package, objective_rule, projected_values)
                                if (work_report is None or projected_work is None
                                        or work_report.before != projected_work.before
                                        or work_report.after != projected_work.after
                                        or work_report.minutes != projected_work.minutes
                                        or work_report.entry_gate != projected_work.entry_gate):
                                    raise RuleError("objective work snapshot changed")
                                for condition in objective_rule.conditions:
                                    attr = rule_package.attributes[condition.attribute]
                                    before = original_values.get(condition.attribute, attr.default)
                                    attr.check(before)
                                    if projected_values.get(condition.attribute, attr.default) != before:
                                        raise RuleError("objective work condition changed")
                                    if work_report.entry_gate is not None:
                                        passed = (
                                            before == condition.value if condition.op == "eq" else
                                            before != condition.value if condition.op == "ne" else
                                            before >= condition.value if condition.op == "gte" else
                                            before <= condition.value
                                        )
                                        if not passed:
                                            raise RuleError("gated work condition failed")
                            if contest_attempt:
                                spec = objective_rule.objective_contest
                                actor_key = f"character:{protagonist_id}"
                                target_key = (proposal.target_entity_id or "").strip()
                                if (target_key != spec.target_key or target_key == actor_key
                                        or spec.target_character_id not in character_ids):
                                    raise RuleError("contest target mismatch")
                                if (not current_state.current_location_id
                                        or state.current_location_id != current_state.current_location_id
                                        or not any(p.character_id == spec.target_character_id
                                                   and p.location_id == current_state.current_location_id
                                                   for p in start_presence)):
                                    raise RuleError("contest counterpart not co-present at start")
                                # Original snapshot is mandatory for both sides;
                                # never accept a sanitized/reset contest counter.
                                contest_report = resolve_objective_contest(
                                    rule_package, objective_rule,
                                    current_state.entity_attributes.get(actor_key, {}),
                                    current_state.entity_attributes.get(target_key, {}),
                                    target_key=target_key)
                                projected_contest = resolve_objective_contest(
                                    rule_package, objective_rule,
                                    state.entity_attributes.get(actor_key, {}),
                                    state.entity_attributes.get(target_key, {}),
                                    target_key=target_key)
                                if contest_report != projected_contest:
                                    raise RuleError("contest snapshot changed")
                                for condition in objective_rule.conditions:
                                    key = actor_key if condition.role == "actor" else target_key
                                    attr = rule_package.attributes[condition.attribute]
                                    before = current_state.entity_attributes.get(key, {}).get(condition.attribute, attr.default)
                                    attr.check(before)
                                    if state.entity_attributes.get(key, {}).get(condition.attribute, attr.default) != before:
                                        raise RuleError("contest condition changed")
                                    passed = (
                                        before == condition.value if condition.op == "eq" else
                                        before != condition.value if condition.op == "ne" else
                                        before >= condition.value if condition.op == "gte" else
                                        before <= condition.value
                                    )
                                    if not passed:
                                        raise RuleError("contest condition failed")
                        except (RuleError, ValueError, TypeError):
                            warnings.append("客观推演数值、身份或单位无效，未执行。")
                            continue
                    opportunity_decline = is_decline_rule(world, proposal.action_id)
                    if opportunity_claim:
                        matched = match_opportunity_rule(world, _player_action or "")
                        if (matched is None or matched[0] != proposal.action_id
                                or (opportunity_decline and proposal.summary != matched[1].label)):
                            warnings.append("只有玩家明确选择该机会，才能领取或拒绝。")
                            continue
                    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", proposal.action_id):
                        warnings.append("通用行动 ID 格式无效。")
                        continue
                    target_id = proposal.target_entity_id.strip() if proposal.target_entity_id else None
                    if target_id == "":
                        target_id = None
                    if target_id is not None and target_id not in known_entities:
                        warnings.append("通用行动引用了不存在的人物或势力。")
                        continue
                    if target_id is not None and target_id.startswith('character:') and dead(world,state,target_id.split(':',1)[1]):
                        warnings.append('通用行动目标已死亡。')
                        continue
                    actor_location_id = state.current_location_id if state.current_location_id in location_ids else None
                    if proposal.location_id and proposal.location_id not in location_ids:
                        warnings.append("通用行动引用了不存在的地点。")
                        continue
                    if proposal.location_id and proposal.location_id != actor_location_id:
                        warnings.append("玩家必须位于通用行动指定的地点。")
                        continue
                    event_id = f"turn-{turn_index}-rule-{_safe_id(proposal.action_id)}"[:96]
                    composition_parent = None
                    if (composition_attempt
                            and objective_rule.reviewed_composition.version == 2):
                        # Reserved backend-only namespace for a composed v2 turn.
                        # The id is derived from the turn identity, so ordinary
                        # narration can never mint or collide with it.
                        from app.services.ure_composition_receipts import (
                            composition_parent_event_id,
                        )
                        event_id = composition_parent_event_id(
                            world.id, proposal.action_id, turn_index,
                            f"character:{protagonist_id}")
                        composition_parent = event_id
                    if event_id in existing_event_ids:
                        warnings.append("重复的通用行动事件已被忽略。")
                        continue
                    # Capture the actual actor account before F2; only accepted
                    # F3 writes become numeric event feedback.
                    rule_before_values = dict(state.entity_attributes.get(f"character:{protagonist_id}", {}))
                    # The one-rule-per-turn contract is unchanged; settlement sees
                    # the current private snapshot before the facade advances time.
                    try:
                        if v2_check_attempt and not graded_attempt:
                            v2_replay_identity = check_replay_identity(
                                rule_package, proposal.action_id,
                                current_state.entity_attributes.get(f"character:{protagonist_id}", {}),
                                current_state.current_location_id, world_id=world.id,
                                scope=_replay_scope, attempt_id=event_id,
                                actor_key=f"character:{protagonist_id}",
                            )
                        if composition_attempt or evolution_attempt or multi_production_attempt:
                            # ADR-URE2-016: capture the authoritative baseline
                            # before any injectable F2 executor runs. The verifier
                            # below recomputes from this detached copy, never from
                            # the executor's context, result or metadata.
                            authoritative_baseline = (current_state if _dynamic_recipe is not None else state).model_copy(deep=True)
                        context = build_action_validation_context(world, current_state if directed_attempt or _dynamic_recipe is not None else state)
                        if directed_attempt:
                            from app.services.ure_contest_public_runtime import bind_public_contest, build_directed_action_pair
                            binding = bind_public_contest(world, current_state, _contest_review,
                                                         _replay_scope, proposal.action_id)
                            request, candidate_proposal = build_directed_action_pair(
                                world, current_state, binding, proposal, context)
                        else:
                            request = ActionRequest(
                                action_id=event_id,
                                intent=proposal.summary.strip() or proposal.action_id,
                                actor_ref=EntityRef(kind="character", id=protagonist_id),
                                target_refs=[known_entities[target_id]] if target_id else [],
                                location_ref=EntityRef(kind="location", id=proposal.location_id or actor_location_id)
                                if proposal.location_id or (graded_attempt and actor_location_id) else None,
                                requested_by="player",
                                expected_turn_index=state.turn_index,
                                rule_version=rule_package.version,
                            )
                            candidate_proposal = adapt_rule_action_proposal(
                                proposal, request, context.entity_catalog,
                            )
                        preconditions = validate_action_preconditions(
                            context, request, candidate_proposal,
                            **({"dynamic_recipe": _dynamic_recipe} if _dynamic_recipe is not None else {}),
                        )
                        result = executor.execute(context, request, candidate_proposal, preconditions)
                    except (ImportError, ValueError, TypeError) as exc:
                        warnings.append("对抗行动未执行。" if directed_attempt else f"通用行动未执行：{str(exc)[:120]}。")
                        continue
                    if result.status == "blocked":
                        # Preserve legacy reason strings for shared preconditions;
                        # engine-level blocked reasons are already carried in warnings.
                        reasons = {
                            "rule_not_found": "unknown_rule",
                            "rule_target_required": "unknown_target",
                            "rule_target_unexpected": "unexpected_target",
                            "rule_target_must_be_distinct": "same_entity",
                            "rule_same_location_required": "not_co_present",
                        }
                        reason = result.warnings[-1] if result.warnings else (
                            reasons.get(result.reason_code, result.reason_code) or "blocked"
                        )
                        warnings.append(f"通用行动未执行：{reason[:120]}。")
                        continue
                    if result.outcome not in (("success", "partial", "failure") if graded_attempt or directed_attempt
                                              else ("success", "partial", "failure") if composition_attempt or multi_production_attempt
                                              else ("success", "failure")):
                        warnings.append("通用行动未执行：缺少有效结算结果。")
                        continue
                    if modified_rule and objective_report is None and work_report is None:
                        try:
                            verify_modified_ordinary(world,context,rule_package,request,candidate_proposal,result,turn_index)
                        except (ValueError,TypeError,KeyError):
                            warnings.append("机制修正行动未通过独立权威结算。")
                            continue
                    from app.services.npl_resource_capabilities import is_registered_transfer, verify_transfer_candidate
                    if is_registered_transfer(world, rule_package, proposal.action_id, objective_rule):
                        try:
                            if result.outcome != "success" or result.consumed_minutes != objective_rule.minutes:
                                raise ValueError("transfer outcome or time mismatch")
                            verify_transfer_candidate(world, context.state, request, candidate_proposal,
                                                      rule_package, result.candidate_state)
                        except (ValueError, TypeError, KeyError):
                            warnings.append("资源转移未通过权威守恒及权限检查，未接受。")
                            continue
                    composition_activity_id = None
                    composition_budget = 720
                    composition_cursor_before = ()
                    if composition_attempt or evolution_attempt:
                        # ADR-URE2-016: the reviewed settlement is recomputed from
                        # the detached pre-execution baseline and the exact
                        # reviewed configuration. The injected F2 result is only a
                        # claim: its candidate state, outcome, interval and
                        # checkpoints must all agree with this recomputation, or
                        # nothing is accepted and nothing is persisted.
                        from app.services.ure_composition_trusted import (
                            PER_TURN_BUDGET_MINUTES, settle_reviewed_composition,
                            settle_reviewed_evolution,
                        )
                        try:
                            if authoritative_baseline is None:
                                raise RuleError("reviewed baseline missing")
                            if composition_attempt:
                                # The trusted settlement derives the in-flight
                                # activity identity itself, so F2 and F3 agree by
                                # construction rather than by caller cooperation.
                                composition_budget = PER_TURN_BUDGET_MINUTES
                                if _dynamic_recipe is not None:
                                    from app.services.ure_dynamic_recipe import settle_dynamic_recipe
                                    composition_recomputed = settle_dynamic_recipe(world, authoritative_baseline,
                                        _dynamic_recipe, attempt_id=event_id, composition_event_id=composition_parent)
                                else:
                                    composition_cursor_before = _composition_prior(
                                        authoritative_baseline,
                                        _composition_activity_id(
                                            authoritative_baseline, world,
                                            proposal.action_id,
                                            request.actor_ref.storage_key, _replay_scope,
                                            event_id))
                                    composition_recomputed = settle_reviewed_composition(
                                        world, rule_package, authoritative_baseline,
                                        proposal.action_id,
                                        actor_key=request.actor_ref.storage_key,
                                        replay_scope=_replay_scope,
                                        attempt_id=event_id,
                                        budget_minutes=composition_budget,
                                        review_receipt=_world_review,
                                        composition_event_id=composition_parent,
                                    )
                                composition_activity_id = (
                                    composition_recomputed.activity_id)
                                recomputed = composition_recomputed
                            else:
                                evolution_recomputed = settle_reviewed_evolution(
                                    rule_package, authoritative_baseline,
                                    proposal.action_id,
                                    owner_key=objective_rule.reviewed_evolution.owner_key,
                                    absolute_start_minute=(authoritative_baseline.day_index - 1) * 1440
                                    + authoritative_baseline.minute_of_day,
                                    replay_scope=_replay_scope,
                                    attempt_id=event_id,
                                )
                                recomputed = evolution_recomputed
                        except (ImportError, ValueError, TypeError, KeyError):
                            warnings.append(
                                "组合行动权威重算失败，未接受。"
                                if composition_attempt
                                else "进化行动权威重算失败，未接受。")
                            continue
                        if not recomputed.accepted:
                            # A stopped/rolled-back recipe, or a wholly
                            # ineffective interval, is refused here even when an
                            # injected F2 claimed accepted/success.
                            warnings.append(
                                "组合行动权威重算未产生有效效果，未接受。"
                                if composition_attempt
                                else "进化行动权威重算未产生有效效果，未接受。")
                            continue
                        recomputed_state = recomputed.candidate_state
                        mismatched = [
                            field for field in type(authoritative_baseline).model_fields
                            if getattr(result.candidate_state, field)
                            != getattr(recomputed_state, field)
                        ]
                        # "The recipe executed" is not "it succeeded". A lawful
                        # partial/failure/ongoing result is accepted as long as it
                        # exactly matches the independent recomputation; a stopped
                        # or wholly ineffective recipe was already refused above.
                        expected_outcome = ("success", "partial", "failure") \
                            if composition_attempt else ("success",)
                        if (not preconditions.is_valid
                                or result.outcome not in expected_outcome
                                or (composition_attempt
                                    and result.outcome != recomputed.outcome)
                                or (not composition_attempt
                                    and result.outcome != "success")
                                or result.consumed_minutes != recomputed.elapsed_minutes
                                or mismatched):
                            warnings.append(
                                "组合行动候选与独立重算的权威效果/时间不一致，未接受。")
                            continue
                    if multi_production_attempt:
                        from app.services.ure_production_adapter import recompute_multi_action
                        from app.services.ure_production_batches import ProductionResult
                        try:
                            (production_recomputed, expected_outcome, expected_minutes,
                             expected_receipt) = recompute_multi_action(
                                world, authoritative_baseline, rule_package, objective_rule,
                                actor_key=request.actor_ref.storage_key, scope=_replay_scope,
                                attempt_id=event_id)
                            if (not preconditions.is_valid or result.candidate_state != production_recomputed
                                    or result.outcome != expected_outcome
                                    or result.consumed_minutes != expected_minutes
                                    or type(result.production_receipt) is not ProductionResult
                                    or result.production_receipt != expected_receipt
                                    or result.graded_receipt is not None
                                    or result.contest_receipt is not None
                                    or result.composition_receipt is not None
                                    or result.objective_replay_commitment is not None):
                                raise RuleError("multi-resource production authoritative settlement mismatch")
                        except (ValueError, TypeError, KeyError):
                            warnings.append("多资源生产候选与权威结算不一致，未接受。")
                            continue
                    if directed_attempt:
                        from app.services.ure_contest_public_runtime import (
                            bind_public_contest, contest_action_outcome, contest_event_label, contest_event_summary,
                        )
                        try:
                            from app.services.ure_contest_settlement import verify_reviewed_contest
                            binding = bind_public_contest(world, current_state, _contest_review,
                                                         _replay_scope, proposal.action_id)
                            from app.services.ure_contest_disengagement import verify_disengagement
                            verify = verify_disengagement if _contest_disengage else verify_reviewed_contest
                            detached, directed_receipt = verify(
                                result.contest_receipt, result.candidate_state, world, current_state,
                                binding, request, candidate_proposal, scope=_replay_scope)
                            if (not preconditions.is_valid
                                    or result.outcome != contest_action_outcome(directed_receipt)
                                    or result.consumed_minutes != directed_receipt.result.minutes
                                    or detached.entity_attributes != result.candidate_state.entity_attributes):
                                raise RuleError("directed contest authoritative settlement mismatch")
                        except (ImportError, ValueError, TypeError, KeyError):
                            warnings.append("对抗候选与权威结算不一致，未接受。")
                            continue
                    if graded_attempt:
                        from app.services.ure_check_settlement import (
                            settle_graded_action, outcome_for_grade, graded_event_summary,
                        )
                        from app.services.ure_check_runtime import RuntimeGradedReceipt
                        try:
                            pure, receipt = settle_graded_action(
                                world, current_state, request, candidate_proposal, scope=_replay_scope)
                            actor_key = request.actor_ref.storage_key
                            expected = state.model_copy(deep=True)
                            expected.entity_attributes[actor_key] = dict(pure.state.entities[actor_key].attributes)
                            if (not preconditions.is_valid
                                    or type(result.graded_receipt) is not RuntimeGradedReceipt
                                    or result.graded_receipt != receipt
                                    or result.outcome != outcome_for_grade(receipt.receipt.grade)
                                    or result.consumed_minutes != pure.minutes
                                    or result.candidate_state != expected):
                                raise RuleError("graded authoritative settlement mismatch")
                            v2_trace = graded_event_summary(receipt, pure.minutes)
                        except (ValueError, TypeError, KeyError):
                            warnings.append("多等级检定候选与权威结算不一致，未接受。")
                            continue
                    if objective_report is not None or allocation_report is not None:
                        # A checked state transition (including a gated claim)
                        # must match the exact detached rule effects, not just
                        # an asserted success/failure and duration.
                        actor_key = f"character:{protagonist_id}"
                        try:
                            pure = execute_action(
                                rule_package,
                                MechanicsState(entities={actor_key: MechanicsEntityState(
                                    attributes=dict(state.entity_attributes[actor_key]),
                                    location_id=actor_location_id)}),
                                RuleActionRequest(rule_id=proposal.action_id, actor_id=actor_key),
                                seed=0,
                                **({"replay_identity": v2_replay_identity} if v2_replay_identity else {}),
                            )
                            expected_attributes = {key: dict(values) for key, values in state.entity_attributes.items()}
                            expected_attributes[actor_key] = dict(pure.state.entities[actor_key].attributes)
                            if (not preconditions.is_valid or pure.status == "blocked"
                                    or result.outcome != pure.status
                                    or result.consumed_minutes != pure.minutes
                                    or result.candidate_state.entity_attributes != expected_attributes
                                    or (objective_report is not None and not v2_check_attempt and pure.status != (
                                        "success" if objective_report.success else "failure"))):
                                raise RuleError("checked transition mismatch")
                            if v2_check_attempt:
                                if (pure.replay is None or v2_replay_identity is None
                                        or result.objective_replay_commitment != pure.replay.commitment()):
                                    raise RuleError("v2 authoritative replay receipt mismatch")
                                v2_trace = objective_report.public_summary(v2_replay_identity, pure.replay)
                        except (ValueError, TypeError, KeyError):
                            warnings.append("客观检定或分配候选与权威数值结算不一致，未接受。")
                            continue
                    saved_progress = None
                    if (work_report is not None and objective_rule.objective_work.kind == "progress"
                            and _replay_scope is not None and _replay_scope[0] == "saved"
                            and _player_action is not None
                            and _player_action.strip() == objective_rule.label.strip()):
                        try:
                            from app.services.ure_progress_saved_consumer import prepare_saved_progress_candidate
                            saved_progress = prepare_saved_progress_candidate(
                                world, state, request, candidate_proposal, scope=_replay_scope,
                            )
                        except (ImportError, ValueError, TypeError, KeyError):
                            warnings.append("U06 进度存档候选无效，未接受。")
                            continue
                    if work_report is not None:
                        expected_attributes = {key: dict(values) for key, values in state.entity_attributes.items()}
                        expected_attributes[f"character:{protagonist_id}"].update(dict(work_report.after))
                        saved_progress_mismatch = (
                            saved_progress is not None and (
                                saved_progress.status == "blocked"
                                or saved_progress.elapsed_minutes != result.consumed_minutes
                                or result.candidate_state.ure_progress_checkpoints_json
                                   != saved_progress.state.ure_progress_checkpoints_json
                            )
                        )
                        if (not work_report.executed or result.outcome != "success"
                                or (work_report.entry_gate is not None and not preconditions.is_valid)
                                or result.consumed_minutes != work_report.minutes
                                or result.candidate_state.entity_attributes != expected_attributes
                                or saved_progress_mismatch):
                            if saved_progress_mismatch:
                                warnings.append("U06 保存进度候选与 F3 权威结算不一致，整回合拒绝。")
                            else:
                                warnings.append("客观工作候选与权威资源/时间/进度存档结算不一致，未接受。")
                            continue
                    if contest_report is not None:
                        expected_attributes = {key: dict(values) for key, values in state.entity_attributes.items()}
                        spec = contest_report.spec
                        for key, counters in (
                            (f"character:{protagonist_id}", contest_report.actor_after),
                            (spec.target_key, contest_report.target_after),
                        ):
                            expected_attributes[key].update(counters.attributes(spec))
                        if (not preconditions.is_valid or not contest_report.executed or result.outcome != "success"
                                or result.consumed_minutes != contest_report.rounds
                                or result.candidate_state.entity_attributes != expected_attributes):
                            warnings.append("客观竞赛候选与权威积分/额度/时间结算不一致，未接受。")
                            continue
                    # F3 independently revalidates the exact cohort promotion.
                    # Accept only the computed ledger; unrelated extension writes
                    # or a forged individual cannot pass candidate comparison.
                    if cohort_promotion:
                        if (expected_promotion is None or result.outcome != "success"
                                or result.candidate_state.entity_states != expected_promotion.entity_states):
                            warnings.append("群体成员提升候选与权威分配不一致，未接受。")
                            continue
                        state.entity_states = expected_promotion.entity_states
                    # F3 independently revalidates the exact single-slot change.
                    # No unrelated extension state can be copied from a handler.
                    if opportunity_claim:
                        try:
                            expected_claim = opportunity_rule_candidate(world, state, proposal.action_id, turn_index)
                        except (ValueError, TypeError):
                            warnings.append("机会已不可领取。")
                            continue
                        if (result.outcome != "success" or
                                result.candidate_state.entity_states != expected_claim.entity_states
                                or (opportunity_decline and (
                                    result.candidate_state.entity_attributes != state.entity_attributes
                                    or result.consumed_minutes != 0))):
                            warnings.append("机会结算结果不一致。")
                            continue
                        state.entity_states = expected_claim.entity_states
                    # Only RulePackage attributes and the validated claim component
                    # are accepted here. F3 owns the actual occurrence and clock.
                    if directed_attempt and _contest_disengage:
                        state.entity_states = detached.entity_states
                    if composition_attempt:
                        # ADR-URE2-016: copy only the fields the trusted
                        # recomputation produced. The candidate is never the
                        # source, so a tampered unrelated field cannot leak in
                        # even if it survived the comparison above.
                        from app.services.ure_composition_trusted import (
                            AUTHORITATIVE_FIELDS,
                        )
                        resolved = composition_recomputed.candidate_state
                        for field in AUTHORITATIVE_FIELDS:
                            setattr(state, field, getattr(resolved, field))
                        # A pause/ongoing result commits its legal completed chunk
                        # cursor in the SAME transaction as the state and clock, so
                        # the next explicit resume continues from the exact cursor.
                        _commit_composition_cursor(
                            state, world, composition_recomputed,
                            composition_activity_id, proposal.action_id,
                            request.actor_ref.storage_key, _replay_scope,
                            rule_package, turn_index, dynamic_recipe=_dynamic_recipe)
                        rule_action_elapsed = max(
                            rule_action_elapsed,
                            composition_recomputed.elapsed_minutes)
                    elif evolution_attempt:
                        # The U09 carry must be persisted in the same session
                        # snapshot as the attribute it produced. Copying only
                        # entity_attributes (the old behaviour) discarded the
                        # remainder and let a stale fraction be re-spent.
                        from app.services.ure_composition_trusted import (
                            AUTHORITATIVE_FIELDS,
                        )
                        resolved = evolution_recomputed.candidate_state
                        for field in AUTHORITATIVE_FIELDS:
                            setattr(state, field, getattr(resolved, field))
                        rule_action_elapsed = max(
                            rule_action_elapsed, evolution_recomputed.minutes)
                    else:
                        state.entity_attributes = (production_recomputed.entity_attributes if multi_production_attempt
                                                   else result.candidate_state.entity_attributes)
                        if saved_progress is not None:
                            # F3 copies the checkpoint only after independent recomputation above.
                            state.ure_progress_checkpoints_json = saved_progress.state.ure_progress_checkpoints_json
                        rule_action_elapsed = max(rule_action_elapsed, result.consumed_minutes)

                    actor = characters_by_id[protagonist_id]
                    target_character_id = target_id.removeprefix("character:") if target_id and target_id.startswith("character:") else None
                    target_faction_id = target_id.removeprefix("faction:") if target_id and target_id.startswith("faction:") else None
                    participants = [protagonist_id]
                    if target_character_id and target_character_id in character_ids:
                        participants.append(target_character_id)
                    if directed_attempt:
                        participants.extend(ref.id for ref in request.participant_refs if ref.kind == "character")
                    participants = list(dict.fromkeys(participants))[:12]
                    event_location_id = proposal.location_id or actor_location_id
                    known_by = list(participants)
                    if event_location_id and not opportunity_decline:
                        known_by.extend(item.character_id for item in start_presence if item.location_id == event_location_id)
                    known_by = list(dict.fromkeys(known_by))[:12]
                    target_name = (
                        characters_by_id[target_character_id].name if target_character_id in characters_by_id else
                        faction_definitions[target_faction_id].name if target_faction_id in faction_definitions else ""
                    )
                    result_label = {"success": "行动成功", "partial": "行动部分达成",
                                    "failure": "行动未达成预期"}[result.outcome]
                    if cohort_promotion:
                        result_label = f"已识别第{len(cohort_ledger(world, current_state).members) + 1}名群体成员"
                    if contest_report is not None:
                        result_label = "竞赛区间已结算"
                    if directed_attempt:
                        result_label = contest_event_label(directed_receipt)
                    summary = f"{actor.name}尝试{proposal.summary.strip()[:240]}"
                    if target_name:
                        summary += f"（目标：{target_name}）"
                    summary += f"，{result_label}。"
                    if composition_attempt:
                        # The accepted parent event carries the bounded composition
                        # summary derived from the actual receipts, never free text.
                        trace = _composition_trace(
                            composition_recomputed, composition_activity_id)
                        summary = summary[:500 - len(trace)] + trace
                    if directed_attempt:
                        trace = contest_event_summary(directed_receipt)
                        summary = summary[:500 - len(trace)] + trace
                    if contest_report is not None:
                        trace = contest_report.public_summary()
                        summary = summary[:500 - len(trace)] + trace
                    if work_report is not None:
                        trace = work_report.public_summary()
                        summary = summary[:500 - len(trace)] + trace
                    if graded_attempt or objective_report is not None:
                        trace = v2_trace if v2_check_attempt else objective_report.public_summary()
                        summary = summary[:500 - len(trace)] + trace
                    from app.services.ure_public_receipts import accepted_trace
                    public_trace=accepted_trace(objective_rule,rule_before_values,
                        state.entity_attributes.get(request.actor_ref.storage_key,{}),
                        result.consumed_minutes,result.outcome,
                        production=expected_receipt if multi_production_attempt else None)
                    if public_trace:
                        summary=summary[:500-len(public_trace)]+public_trace
                    state.events.append(WorldEventRecord(
                        id=event_id, turn_index=turn_index, summary=summary[:500],
                        location_id=event_location_id, participant_character_ids=participants,
                        known_by_character_ids=known_by, event_type="rule_action",
                        world_time=current_state.world_time, day_index=current_state.day_index,
                        minute_of_day=current_state.minute_of_day, importance=proposal.importance,
                        **_accepted_action_event_fields(request),
                    ))
                    parent_event = state.events[-1]
                    bind_occurrence("rule_action", proposal_index, parent_event)
                    if (graded_attempt and _graded_audits is not None
                            and _replay_scope is not None and _replay_scope[0] == "saved"):
                        _graded_audits.append(GradedAuditCapture(
                            request.model_copy(deep=True), candidate_proposal.model_copy(deep=True),
                            receipt, dict(pure.state.entities[actor_key].attributes),
                            pure.minutes, event_id,
                        ))
                    if (directed_attempt and _contest_audits is not None
                            and _replay_scope is not None and _replay_scope[0] == "saved"):
                        _contest_audits.append(ContestAuditCapture(request.model_copy(deep=True),
                            candidate_proposal.model_copy(deep=True), directed_receipt, detached,
                            directed_receipt.result.minutes, event_id))
                    composition_spec_version = (
                        objective_rule.reviewed_composition.version
                        if composition_attempt else None)
                    if (composition_attempt and composition_spec_version == 2
                            and _composition_audits is not None
                            and _replay_scope is not None and _replay_scope[0] == "saved"):
                        _composition_audits.append(CompositionAuditCapture(
                            rule_id=proposal.action_id,
                            activity_id=composition_activity_id,
                            baseline_minute=composition_recomputed.baseline_minute,
                            status=composition_recomputed.status,
                            outcome=composition_recomputed.outcome,
                            minutes=composition_recomputed.elapsed_minutes,
                            request=request.model_copy(deep=True),
                            candidate_state=composition_recomputed.candidate_state.model_copy(deep=True),
                            budget_minutes=composition_budget,
                            cursor_before=composition_cursor_before,
                            event_id=event_id, dynamic_recipe=_dynamic_recipe,
                        ))
                    if composition_parent is not None:
                        # One trusted child event per accepted audited instance.
                        # Skipped/refused/rolled-back instances have no receipt and
                        # therefore produce no event.
                        children = _append_composition_child_events(
                            state, composition_recomputed, request,
                            event_id=composition_parent,
                            actor=actor, participants=participants, known_by=known_by,
                            event_location_id=event_location_id,
                            world_time=current_state.world_time,
                            day_index=current_state.day_index,
                            minute_of_day=current_state.minute_of_day,
                            importance=proposal.importance)
                        existing_event_ids.update(children)
                    if v2_check_attempt or directed_attempt or composition_parent is not None:
                        v2_event_ids.add(event_id)
                        if composition_parent is not None:
                            v2_event_ids.update(
                                receipt.event_id for receipt in
                                composition_recomputed.composed.receipts
                                if receipt.event_id is not None)
                    if _proposal_receipts is not None:
                        _proposal_receipts.append(RuleActionAcceptance(
                            kind="rule_action", proposal_index=proposal_index, event_id=event_id,
                            rule_id=proposal.action_id, action_id=result.action_id,
                            execution_proposal_id=result.proposal_id,
                            proposal_json=proposal.model_dump_json(), outcome=result.outcome,
                            event_summary=summary[:500], actor_key=request.actor_ref.storage_key,
                            target_keys=tuple(ref.storage_key for ref in request.target_refs),
                            location_id=event_location_id, event_json=parent_event.model_dump_json(),
                            attribute_deltas=tuple((key, after-rule_before_values[key])
                                for key, after in sorted(state.entity_attributes.get(request.actor_ref.storage_key, {}).items())
                                if type(after) is int and type(rule_before_values.get(key)) is int and after != rule_before_values[key]),
                        ))
                    existing_event_ids.add(event_id)
                    source_event_ids[event_id] = event_id
                    for witness_id in known_by:
                        memory_text = (
                            f"我尝试{proposal.summary.strip()[:220]}，{result_label}。"
                            if witness_id == protagonist_id else
                            f"我目睹了{actor.name}尝试{proposal.summary.strip()[:220]}，{result_label}。"
                        )
                        memory_key = (witness_id, event_id, memory_text[:500])
                        if memory_key in existing_memory_keys:
                            continue
                        state.npc_memories.append(NPCMemoryRecord(
                            id=f"memory-{turn_index}-{_safe_id(witness_id)}-rule-{len(state.npc_memories) + 1}"[:96],
                            character_id=witness_id, content=memory_text[:500], source_event_id=event_id,
                            turn_index=turn_index, importance=proposal.importance,
                        ))
                        existing_memory_keys.add(memory_key)
                rule_package = base_rule_package

        previous_absolute_minutes = (state.day_index - 1) * 1440 + state.minute_of_day
        requested_elapsed = max(0, min(delta.time_advance_minutes, 720))
        # Explicit reviewed work owns the action interval; a model cannot add
        # unused time to partial work or advance a blocked attempt. A reviewed
        # composition/evolution settlement is such explicit work: charging the
        # model's requested minutes instead would report a duration the U09
        # interval witness does not record.
        elapsed = (min(rule_action_elapsed, 720)
                   if (objective_work_attempt or contest_attempt or directed_attempt
                       or allocation_attempt or composed_transition_attempt
                       or v2_check_attempt or composition_attempt
                       or evolution_attempt or multi_production_attempt)
                   else max(requested_elapsed, min(rule_action_elapsed, 720)))
        absolute_minutes = previous_absolute_minutes + elapsed
        state.day_index = absolute_minutes // 1440 + 1
        state.minute_of_day = absolute_minutes % 1440
        state.world_time = _format_world_time(state.day_index, state.minute_of_day)
        state.schema_version = CURRENT_WORLD_STATE_SCHEMA_VERSION

        # Generate small, deterministic off-screen events when NPCs begin scheduled work.
        # Witnesses are resolved at the exact event time; only they receive private memories.
        if absolute_minutes > previous_absolute_minutes:
            existing_schedule_ids = {event.id for event in state.events}
            existing_memory_keys = {
                (memory.character_id, memory.source_event_id, memory.content)
                for memory in state.npc_memories
            }
            first_day_zero = previous_absolute_minutes // 1440
            last_day_zero = absolute_minutes // 1440
            locations_by_id = {location.id: location for location in world.world_bible.locations}

            for character in world.world_bible.characters:
                for entry in character.daily_schedule:
                    for day_zero in range(first_day_zero, last_day_zero + 1):
                        event_absolute = day_zero * 1440 + entry.start_minute
                        if not previous_absolute_minutes < event_absolute <= absolute_minutes:
                            continue
                        day_index = day_zero + 1
                        weekday = day_zero % 7
                        if entry.weekdays and weekday not in entry.weekdays:
                            continue

                        witnesses_at_time = resolve_npc_presence(
                            world, day_index, entry.start_minute, state.npc_travel,life_state=state
                        )
                        actor_presence = next(
                            (item for item in witnesses_at_time if item.character_id == character.id),
                            None,
                        )
                        if (
                            actor_presence is None
                            or actor_presence.location_id != entry.location_id
                            or actor_presence.activity != entry.activity
                        ):
                            continue

                        event_id = (
                            f"schedule-d{day_index}-{_safe_id(character.id)[:24]}-"
                            f"{_safe_id(entry.id)[:24]}"
                        )[:96]
                        if event_id in existing_schedule_ids:
                            continue

                        location = locations_by_id.get(entry.location_id)
                        location_name = location.name if location else entry.location_id
                        known_by = list(dict.fromkeys(
                            item.character_id for item in witnesses_at_time
                            if item.location_id == entry.location_id
                        ))
                        if character.id not in known_by:
                            known_by.insert(0, character.id)

                        summary = f"{character.name}开始{entry.activity}。"
                        hour, minute = divmod(entry.start_minute, 60)
                        timestamp = f"第 {day_index} 天 {hour:02d}:{minute:02d}"
                        event = WorldEventRecord(
                            id=event_id,
                            turn_index=turn_index,
                            summary=summary,
                            location_id=entry.location_id,
                            participant_character_ids=[character.id],
                            known_by_character_ids=known_by,
                            event_type="npc_schedule",
                            world_time=timestamp,
                            day_index=day_index,
                            minute_of_day=entry.start_minute,
                            importance=1,
                            actor_ref=EntityRef(kind="character", id=character.id),
                        )
                        state.events.append(event)
                        existing_schedule_ids.add(event_id)
                        for witness_id in known_by:
                            witness_memory = (
                                f"{timestamp}，我开始{entry.activity}。"
                                if witness_id == character.id
                                else f"{timestamp}，我在{location_name}看到{character.name}{entry.activity}。"
                            )
                            memory_key = (witness_id, event_id, witness_memory)
                            if memory_key in existing_memory_keys:
                                continue
                            state.npc_memories.append(NPCMemoryRecord(
                                id=f"memory-{turn_index}-{witness_id}-{len(state.npc_memories) + 1}"[:96],
                                character_id=witness_id,
                                content=witness_memory[:500],
                                source_event_id=event_id,
                                turn_index=turn_index,
                                importance=1,
                            ))
                            existing_memory_keys.add(memory_key)

        # Complete journeys only when the world clock crosses their recorded arrival time.
        # Arrival is an event known to the traveler, not an instantaneous model-authored teleport.
        for travel in state.npc_travel:
            if (
                travel.status != "traveling"
                or not previous_absolute_minutes < travel.arrival_absolute_minute <= absolute_minutes
            ):
                continue
            arrival_event_id = (
                f"travel-arrival-{_safe_id(travel.character_id)[:16]}-"
                f"{_safe_id(travel.plan_id)[:16]}-{_safe_id(travel.step_id)[:16]}"
            )[:96]
            arrival_day = travel.arrival_absolute_minute // 1440 + 1
            arrival_minute = travel.arrival_absolute_minute % 1440
            if arrival_event_id not in existing_event_ids:
                destination = locations_by_id.get(travel.to_location_id)
                character = characters_by_id.get(travel.character_id)
                character_name = character.name if character else travel.character_id
                destination_name = destination.name if destination else travel.to_location_id
                # NPCTravelRecord is an accepted backend-owned journey record.
                # Do not infer arrival identity from legacy event participants or
                # summaries. Only a matching typed departure can carry action lineage.
                arrival_event_fields: dict[str, object] = {}
                if travel.character_id in character_ids:
                    arrival_event_fields["actor_ref"] = EntityRef(
                        kind="character", id=travel.character_id
                    )
                departure_event = next(
                    (item for item in state.events if item.id == travel.departure_event_id),
                    None,
                )
                expected_departure_actor = EntityRef(
                    kind="character", id=travel.character_id
                )
                if (
                    departure_event is not None
                    and departure_event.event_type == "npc_action"
                    and departure_event.turn_index == travel.created_turn
                    and departure_event.actor_ref == expected_departure_actor
                    and departure_event.source_action_id == departure_event.id
                ):
                    arrival_event_fields["source_action_id"] = departure_event.source_action_id
                event = WorldEventRecord(
                    id=arrival_event_id,
                    turn_index=turn_index,
                    summary=f"{character_name}抵达{destination_name}。",
                    location_id=travel.to_location_id,
                    participant_character_ids=[travel.character_id],
                    known_by_character_ids=[travel.character_id],
                    event_type="npc_arrival",
                    world_time=_format_world_time(arrival_day, arrival_minute),
                    day_index=arrival_day,
                    minute_of_day=arrival_minute,
                    caused_by_event_ids=(
                        [travel.departure_event_id] if travel.departure_event_id else []
                    ),
                    importance=2,
                    **arrival_event_fields,
                )
                state.events.append(event)
                existing_event_ids.add(arrival_event_id)
                source_event_ids[arrival_event_id] = arrival_event_id
                memory_text = f"我记得自己抵达了{destination_name}，准备继续执行计划。"
                memory_key = (travel.character_id, arrival_event_id, memory_text)
                if memory_key not in existing_memory_keys:
                    state.npc_memories.append(NPCMemoryRecord(
                        id=f"memory-arrival-{_safe_id(travel.character_id)}-{turn_index}"[:96],
                        character_id=travel.character_id,
                        content=memory_text[:500],
                        source_event_id=arrival_event_id,
                        turn_index=turn_index,
                        importance=2,
                    ))
                    existing_memory_keys.add(memory_key)

            travel.status = "arrived"
            travel.arrival_event_id = arrival_event_id
            plan = next((item for item in state.npc_plans if item.id == travel.plan_id), None)
            if plan:
                step = next((item for item in plan.steps if item.id == travel.step_id), None)
                if step and step.status != "completed":
                    step.status = "completed"
                    step.progress = 100
                    step.last_event_id = arrival_event_id
                    step.updated_turn = turn_index
                plan.last_event_id = arrival_event_id
                plan.updated_turn = turn_index
                if (
                    plan.status == "active"
                    and plan.steps
                    and all(item.status == "completed" for item in plan.steps)
                ):
                    plan.status = "completed"
                    plan.current_step_id = ""
                else:
                    plan.current_step_id = next(
                        (
                            item.id for item in plan.steps
                            if item.status not in {"completed", "cancelled"}
                        ),
                        "",
                    )

        if delta.current_location_id:
            location_id = delta.current_location_id.strip()
            from app.services.npl_environment_task import location_available
            from app.services.npl3_spaces import private_location_owner
            if (location_id in location_ids and (
                location_id == state.current_location_id
                or (private_location_owner(world,state.current_location_id) is None
                    and location_available(world, state, location_id))
            )):
                state.current_location_id = location_id
                if location_id not in state.explored_location_ids:
                    state.explored_location_ids.append(location_id)
            elif location_id in location_ids:
                warnings.append("地点当前暂时停止进入，当前地点未改变。")
            else:
                warnings.append("忽略了不存在的地点 ID，当前地点未改变。")

        from app.services.npl3_spaces import private_location_owner
        for location_id in delta.explored_location_ids:
            value = location_id.strip()
            if value in location_ids and private_location_owner(world,value) is None:
                if value not in state.explored_location_ids:
                    state.explored_location_ids.append(value)
            else:
                warnings.append("忽略了不存在的已探索地点 ID。")

        existing_event_ids = {event.id for event in state.events}
        source_event_ids.update({event.id: event.id for event in state.events})
        # Generic story-event knowledge is scoped from the post-transition
        # world position, not from the model's known_by_character_ids claim.
        event_presence = resolve_npc_presence(
            world, state.day_index, state.minute_of_day, state.npc_travel,life_state=state
        )
        if protagonist_id is not None and state.current_location_id in location_ids:
            event_presence = [
                item for item in event_presence
                if item.character_id != protagonist_id
            ]
            event_presence.append(NPCPresenceRecord(
                character_id=protagonist_id,
                location_id=state.current_location_id,
                activity="protagonist_current_location",
            ))
        inventory_groups, invalid_inventory_groups, inventory_warnings = bind_inventory_groups(
            delta, turn_index, _safe_id,
        )
        warnings.extend(inventory_warnings)
        flag_groups, invalid_flag_groups, flag_warnings = bind_flag_groups(delta)
        warnings.extend(flag_warnings)
        declared_source_ids = [
            item.id.strip() for item in (
                *delta.events, *delta.npc_interactions,
                *delta.npc_actions, *delta.faction_actions,
            )
        ]
        # A relationship explicitly linked to a structured inventory/flag
        # source is an effect of that action, not a later independent write.
        # Resolve legacy source omission against *declared* occurrences, so a
        # rejected sibling cannot make the remaining source appear unique.
        mixed_relationship_groups: dict[int, list[int]] = {
            i: [] for i, item in enumerate(delta.events)
            if item.inventory_effects or item.flag_effects
        }
        mixed_relationship_indices: set[int] = set()
        invalid_mixed_relationship_groups: set[int] = set()
        for change_index, change in enumerate(delta.relationship_changes):
            target = change.character_id.strip()
            key = change.source_event_id
            if key is None:
                if not protagonist_id or target == protagonist_id:
                    continue
                pair = {protagonist_id, target}
                story_matches = [
                    i for i, item in enumerate(delta.events)
                    if pair.issubset(item.participant_character_ids)
                ]
                interaction_matches = sum(
                    pair == {item.actor_character_id.strip(), item.target_character_id.strip()}
                    for item in delta.npc_interactions
                )
                matches = [i for i in story_matches if i in mixed_relationship_groups]
                ambiguous = len(story_matches) + interaction_matches != 1 or bool(delta.rule_actions)
            else:
                source_key = key.strip()
                matches = [
                    i for i in mixed_relationship_groups
                    if source_key in {
                        delta.events[i].id.strip(),
                        f"turn-{turn_index}-{_safe_id(delta.events[i].id)}"[:96],
                    }
                ]
                ambiguous = len(matches) != 1 or source_key in initial_event_ids
            if not matches:
                continue
            mixed_relationship_indices.add(change_index)
            for i in matches:
                mixed_relationship_groups[i].append(change_index)
                if ambiguous:
                    invalid_mixed_relationship_groups.add(i)

        from app.services.director_system_context import (
            REPORT_PREFIX, lifecycle_report_candidates, accepted_report_proposal, unbound_completed_finance,
            unsettled_completed_finance,
        )
        report_candidates = []
        report_consumed = False
        if any(proposal.id.strip().startswith(REPORT_PREFIX) for proposal in delta.events):
            from app.services.event_semantics import retained_event_semantics
            report_candidates = lifecycle_report_candidates(
                world, current_state, retained_event_semantics(world, current_state),
            )

        for index, proposal in enumerate(delta.events, start=1):
            proposed_id = proposal.id.strip()
            safe_id = _safe_id(proposed_id)
            from app.services.opportunity_rules import reserved_competition_event
            from app.services.external_resource_grant import reserved_event as reserved_grant_event
            occurrence_id = f"turn-{turn_index}-{safe_id}"[:96]
            if reserved_grant_event(world, occurrence_id):
                warnings.append("忽略了模型伪造的外部补给事件。")
                continue
            if reserved_competition_event(world, occurrence_id, turn_index):
                warnings.append("忽略了模型伪造的共享机会行动事件。")
                continue
            from app.services.ure_composition_receipts import is_composition_event_id
            if is_composition_event_id(occurrence_id):
                # The reserved composition parent/child namespace is backend-only;
                # model-authored story text can never mint or collide with it.
                warnings.append("忽略了模型伪造的组合行动事件。")
                continue
            if unbound_completed_finance(world, proposal.summary):
                warnings.append("未绑定审核货币单位的完成性支付声明未获接纳。")
                continue
            if unsettled_completed_finance(world,proposal.summary):
                # An ordinary story event is not a cash-transfer handler. Its
                # inventory/flag links cannot prove a money settlement either.
                warnings.append("剧情付款声明缺少本地交易结算回执，未获接纳。")
                continue
            if not safe_id:
                warnings.append("忽略了缺少有效 ID 的世界事件。")
                continue
            if proposed_id in source_event_ids:
                warnings.append("忽略了重复的世界事件 ID。")
                continue
            if proposal.location_id and proposal.location_id not in location_ids:
                warnings.append("忽略了引用不存在地点的世界事件。")
                continue

            declared_participants = list(dict.fromkeys(
                character_id
                for character_id in proposal.participant_character_ids
                if character_id in character_ids
            ))
            if proposal.location_id:
                present_at_event = {
                    item.character_id for item in event_presence
                    if item.location_id == proposal.location_id
                }
                participants = [
                    character_id for character_id in declared_participants
                    if character_id in present_at_event
                ]
            else:
                # Locationless events may describe non-spatial or remote facts.
                # They can name participants, but cannot add inferred witnesses.
                participants = list(declared_participants)
            # Additional knowledge is granted only to characters the backend can
            # verify at the event location and event time. Model-authored
            # knowledge claims never grant remote characters access to an event.
            known_by = list(participants)
            if proposal.location_id:
                known_by.extend(
                    item.character_id for item in event_presence
                    if item.location_id == proposal.location_id
                    and item.character_id not in known_by
                )
            known_by = list(dict.fromkeys(known_by))[:12]
            proposed_known_by = list(dict.fromkeys(
                character_id
                for character_id in proposal.known_by_character_ids
                if character_id in character_ids
            ))
            if len(declared_participants) != len(set(proposal.participant_character_ids)):
                warnings.append("世界事件中的未知人物参与者已被过滤。")
            if len(participants) != len(declared_participants):
                warnings.append("世界事件中的非现场参与者已被过滤。")
            if len(proposed_known_by) != len(set(proposal.known_by_character_ids)):
                warnings.append("世界事件中的未知知情人物已被过滤。")
            if set(proposed_known_by) - set(known_by):
                warnings.append("世界事件中的非参与者或非现场目击者知情声明已被忽略。")

            cause_event_ids = _resolve_causal_event_ids(
                proposal.caused_by_event_ids,
                source_event_ids,
                state.events,
                participants,
                warnings,
                evidence_is_trusted=is_trusted_evidence,
                not_after_absolute_minute=(state.day_index - 1) * 1440 + state.minute_of_day,
                source_resolver=resolve_post_event_source,
            )
            is_native_report = proposed_id.startswith(REPORT_PREFIX)
            if is_native_report:
                # A voluntary report is a distinct accepted story occurrence,
                # not a retroactive change to the native receipt audience.
                # Require the exact pre-turn candidate AND actual post-clock
                # co-presence, and reject any additional inventory/flag effect.
                if (report_consumed or proposal.location_id != state.current_location_id
                        or not accepted_report_proposal(proposal, report_candidates,
                                                        participants, cause_event_ids)
                        or not set(proposal.participant_character_ids).issubset(
                            {p.character_id for p in event_presence if p.location_id == proposal.location_id})
                        or proposed_id in initial_event_ids):
                    warnings.append("组织情况报告未通过本地来源或在场校验。")
                    continue
                known_by = list(proposal.known_by_character_ids)

            record_id = f"turn-{turn_index}-{safe_id}"[:96]
            suffix = 2
            base_id = record_id
            while record_id in existing_event_ids:
                record_id = f"{base_id[:88]}-{suffix}"
                suffix += 1

            event = WorldEventRecord(
                id=record_id,
                turn_index=turn_index,
                summary=proposal.summary.strip()[:500],
                location_id=proposal.location_id,
                participant_character_ids=participants,
                known_by_character_ids=known_by,
                event_type="story_event",
                world_time=state.world_time,
                day_index=state.day_index,
                minute_of_day=state.minute_of_day,
                caused_by_event_ids=cause_event_ids,
                importance=proposal.importance,
            )
            if index - 1 in invalid_flag_groups or (
                proposal.flag_effects and index - 1 in invalid_inventory_groups
            ):
                warnings.append("共享行动的标记或物品声明不一致；整组未接纳。")
                continue
            if proposal.inventory_effects or proposal.flag_effects:
                # One structured story action owns all its declared inventory
                # and flag effects. Prepare both before committing either.
                expected_causes = {
                    source.id if (source := resolve_post_event_source(key, report=False)) is not None
                    else None
                    for key in proposal.caused_by_event_ids
                }
                if (
                    index - 1 in invalid_inventory_groups
                    or turn_index != current_state.turn_index + 1
                    or not protagonist_id or not protagonist_id.strip()
                    or len(protagonist_id) > 64
                    or not proposal.location_id
                    or proposal.location_id != state.current_location_id
                    or protagonist_id not in participants
                    or set(proposal.participant_character_ids) != set(participants)
                    or not set(participants).issubset(known_by)
                    or not event.summary
                    or not unique_occurrence(("story_event", index - 1))
                    or declared_source_ids.count(proposed_id) != 1
                    or sum(_safe_id(item.id) == safe_id for item in delta.events) != 1
                    or proposed_id in initial_event_ids
                    or record_id != base_id
                    or (record_id != proposed_id and record_id in declared_source_ids)
                    or expected_causes != set(cause_event_ids)
                    or any(
                        declared_source_ids.count(key.strip()) > 1
                        or (key.strip() in declared_source_ids and key.strip() in existing_event_ids)
                        for key in proposal.caused_by_event_ids
                    )
                    or delta.rule_actions
                    or (proposal.inventory_effects and any(
                        item.acquired_turn > current_state.turn_index for item in current_state.inventory
                    ))
                ):
                    warnings.append("行动来源无效、重复、过期或缺少实际在场及因果证据；整组未接纳。")
                    continue
                if index - 1 in invalid_mixed_relationship_groups:
                    warnings.append("共享行动的玩家关系来源不唯一；整组未接纳。")
                    continue
                candidate_inventory, inventory_settlements = state.inventory, []
                candidate_flags, flag_settlements = state.flags, []
                candidate_relationships = state.relationships
                relationship_settlements: list[tuple[int, RelationshipRecord]] = []
                relationship_indices = mixed_relationship_groups[index - 1]
                if relationship_indices:
                    candidate_relationships = [item.model_copy(deep=True) for item in state.relationships]
                    seen_targets: set[str] = set()
                    for change_index in relationship_indices:
                        change = delta.relationship_changes[change_index]
                        target = change.character_id.strip()
                        pair = {protagonist_id, target}
                        prior_records = [item for item in current_state.relationships
                                         if item.character_id == target]
                        records = [item for item in candidate_relationships if item.character_id == target]
                        if (
                            target not in character_ids or target == protagonist_id
                            or target in seen_targets
                            or not pair.issubset(participants) or not pair.issubset(known_by)
                            or len(prior_records) > 1 or len(records) > 1
                            or any(item.last_updated_turn >= turn_index for item in prior_records)
                            or (records and record_id in records[0].evidence_event_ids)
                            or (not records and len(candidate_relationships) >= 100)
                        ):
                            break
                        record = records[0] if records else RelationshipRecord(character_id=target)
                        if not records:
                            candidate_relationships.append(record)
                        record.score = max(-100, min(100, record.score + change.score_delta))
                        if change.label.strip():
                            record.label = change.label.strip()[:40]
                        if change.note.strip():
                            record.note = change.note.strip()[:240]
                        record.last_updated_turn = turn_index
                        record.evidence_event_ids = list(dict.fromkeys(
                            [*record.evidence_event_ids, record_id]
                        ))[-16:]
                        seen_targets.add(target)
                        relationship_settlements.append((change_index, record))
                    if len(relationship_settlements) != len(relationship_indices):
                        warnings.append("共享行动的玩家关系目标、重复结算或容量校验失败；整组未接纳。")
                        continue
                if proposal.inventory_effects:
                    settled_group = settle_inventory_group(
                        proposal, inventory_groups[index - 1], state.inventory,
                        owner_id=protagonist_id, turn_index=turn_index,
                        normalize_id=_safe_id, maximum_items=MAX_INVENTORY_ITEMS,
                    )
                    if settled_group is None:
                        warnings.append("物品行动的增减项目、数量、名称或库存容量校验失败；整组未接纳。")
                        continue
                    candidate_inventory, inventory_settlements = settled_group
                if proposal.flag_effects:
                    settled_flags = settle_flag_group(
                        proposal, flag_groups[index - 1], state.flags, maximum_flags=MAX_WORLD_FLAGS,
                    )
                    if settled_flags is None:
                        warnings.append("世界标记行动的键、值、删除或容量校验失败；整组未接纳。")
                        continue
                    candidate_flags, flag_settlements = settled_flags
                event.inventory_effects = [item.record for item in inventory_settlements]
                event.flag_effects = [item.record for item in flag_settlements]
                state.inventory = candidate_inventory
                state.flags = candidate_flags
                state.relationships = candidate_relationships
                if _proposal_receipts is not None:
                    for change_index, record in relationship_settlements:
                        change = delta.relationship_changes[change_index]
                        _proposal_receipts.append(PlayerRelationshipAcceptance(
                            kind="player_relationship", proposal_index=change_index,
                            event_id=event.id, proposal_json=change.model_dump_json(),
                            character_id=record.character_id, source_event_json=event.model_dump_json(),
                            score_after=record.score, label_after=record.label, note_after=record.note,
                        ))
                    for settlement in inventory_settlements:
                        effect = settlement.bound
                        _proposal_receipts.append(InventoryAcceptance(
                            kind=effect.kind, proposal_index=effect.proposal_index,
                            event_id=event.id, proposal_json=inventory_proposal_json(effect.proposal),
                            source_proposal_index=index - 1, source_event_json=event.model_dump_json(),
                            item_id=effect.item_id, after_item_json=settlement.after_item_json,
                        ))
                    for settlement in flag_settlements:
                        effect = settlement.bound
                        _proposal_receipts.append(FlagAcceptance(
                            kind=effect.kind, proposal_index=effect.proposal_index,
                            event_id=event.id, proposal_json=flag_proposal_json(effect.proposal),
                            source_proposal_index=index - 1, source_event_json=event.model_dump_json(),
                            key=effect.key, after_value=settlement.record.after_value,
                        ))
            state.events.append(event)
            if is_native_report:
                report_consumed = True
            record_event_acceptance("story_event", index - 1, proposal, event,
                                    proposal.caused_by_event_ids, proposal.known_by_character_ids)
            player_relationship_sources.append((proposed_id, event))
            existing_event_ids.add(record_id)
            source_event_ids[proposed_id] = record_id

        def record_post_effect(kind, index, proposal, source, key, record):
            if _proposal_receipts is not None:
                _proposal_receipts.append(PostEventAcceptance(
                    kind=kind, proposal_index=index, event_id=source.id,
                    proposal_json=proposal.model_dump_json(), record_key=key,
                    record_json=record.model_dump_json(), source_event_json=source.model_dump_json(),
                ))

        goal_status_transitions = {
            "active": {"active", "suspended", "completed", "failed", "abandoned"},
            "suspended": {"suspended", "active", "completed", "failed", "abandoned"},
            "completed": set(),
            "failed": set(),
            "abandoned": set(),
        }
        def apply_goal_update(proposal, records, *, report=True, proposal_index=None):
            def report_warning(message):
                if report:
                    warnings.append(message)

            character_id = proposal.character_id.strip()
            goal_id = proposal.goal_id.strip()
            goal_key = (character_id, goal_id)
            from app.services.oae2_campaign import is_campaign_plan
            if any(is_campaign_plan(p) and p.status=="active" and (p.character_id,p.goal_id)==goal_key
                   for p in state.npc_plans):
                report_warning("政治计划绑定的目标仅由已接受的政治行动推进。")
                return False
            if character_id not in character_ids or goal_key not in goal_definitions:
                report_warning("忽略了引用未知人物或未知人物目标的进度更新。")
                return False
            source_event = resolve_post_event_source(proposal.source_event_id, report=report)
            source_event_id = source_event.id if source_event is not None else ""
            if source_event is not None and not is_trusted_evidence(source_event):
                report_warning("忽略了未来事件或非本次回合接纳的事件证据。")
                return False
            if source_event is not None:
                source_absolute_minute = (
                    (source_event.day_index - 1) * 1440 + source_event.minute_of_day
                )
                current_absolute_minute = (state.day_index - 1) * 1440 + state.minute_of_day
                if source_absolute_minute > current_absolute_minute:
                    report_warning("NPC 目标进度不能引用尚未发生的未来事件。")
                    return False
            if source_event is None or character_id not in source_event.known_by_character_ids:
                report_warning("忽略了人物并不知情的目标进度证据。")
                return False
            if (
                sum((item.character_id, item.goal_id) == goal_key for item in state.npc_goals) != 1
                or any((item.character_id, item.goal_id) == goal_key
                       and item.last_updated_turn > current_state.turn_index
                       for item in current_state.npc_goals)
            ):
                report_warning("忽略了目标记录不唯一或超出当前版本的进度更新。")
                return False
            record = records[goal_key]
            if record.status in {"completed", "failed", "abandoned"}:
                report_warning("已完成、已失败或已放弃的人物目标不能重新开启。")
                return False
            if proposal.status == "abandoned" and (
                source_event.id not in accepted_occurrence_by_id
                or source_event.event_type != "npc_action"
                or source_event.actor_ref is None
                or source_event.actor_ref.kind != "character"
                or source_event.actor_ref.id != character_id
                or not source_event.source_action_id
            ):
                report_warning("放弃人物目标必须由目标所有者本回合已接受的 NPC 行动明确支持。")
                return False
            if proposal.status not in goal_status_transitions[record.status]:
                report_warning("忽略了不允许的人物目标状态转换。")
                return False
            if proposal.progress < record.progress:
                report_warning("人物目标进度不能倒退。")
                return False
            if proposal.status == "completed" and proposal.progress != 100:
                report_warning("完成的人物目标必须达到 100% 进度。")
                return False
            if proposal.progress == 100 and proposal.status != "completed":
                report_warning("目标达到 100% 时必须标记为完成。")
                return False
            record.status = proposal.status
            record.progress = proposal.progress
            if proposal.current_step.strip():
                record.current_step = proposal.current_step.strip()[:240]
            record.last_event_id = source_event_id
            record.last_updated_turn = turn_index
            if proposal_index is not None:
                record_post_effect("npc_goal_update", proposal_index, proposal, source_event, goal_key, record)
            return True

        # Commit evidence-backed goal updates before plan creation. Preserve
        # per-goal proposal order: once a goal needs a later NPC action event,
        # defer its remaining updates until that action phase has actually run.
        # Other goals remain independent. A plan is judged on the accepted
        # goal state at its creation, not on a speculative later action result.
        later_action_sources = {
            key for item in delta.npc_actions for key in (
                item.id.strip(), f"turn-{turn_index}-npc-action-{_safe_id(item.id.strip())}"[:96]
            )
        }
        deferred_goal_keys: set[tuple[str, str]] = set()
        deferred_goal_indices: list[int] = []
        for proposal_index, proposal in enumerate(delta.npc_goal_updates):
            key = (proposal.character_id.strip(), proposal.goal_id.strip())
            source_key = proposal.source_event_id.strip()
            if key in deferred_goal_keys or (
                source_key in later_action_sources
                and resolve_post_event_source(source_key, report=False) is None
            ):
                deferred_goal_keys.add(key)
                deferred_goal_indices.append(proposal_index)
                continue
            apply_goal_update(proposal, goal_records, proposal_index=proposal_index)

        def valid_plan_record(plan):
            return (
                plan is not None
                and sum(item.id == plan.id for item in state.npc_plans) == 1
                and len({item.id for item in plan.steps}) == len(plan.steps)
                and not any(
                    item.id == plan.id and (
                        item.created_turn > current_state.turn_index
                        or item.updated_turn > current_state.turn_index
                        or any(step.created_turn > current_state.turn_index
                               or step.updated_turn > current_state.turn_index for step in item.steps)
                    ) for item in current_state.npc_plans
                )
            )

        def record_plan_action(index, proposal, event, source, plan, departure=None):
            if _proposal_receipts is not None:
                _proposal_receipts.append(NPCPlanActionAcceptance(
                    kind="npc_plan_action", proposal_index=index, event_id=event.id,
                    proposal_json=proposal.model_dump_json(), record_key=(plan.id,),
                    record_json=plan.model_dump_json(), source_event_json=event.model_dump_json(),
                    evidence_event_id=source.id, evidence_event_json=source.model_dump_json(),
                    travel_json=departure.model_dump_json() if departure is not None else None,
                ))

        # Plans are character-owned, evidence-backed and immutable in structure once created.
        plans_by_id = {plan.id: plan for plan in state.npc_plans}
        for proposal_index, update in enumerate(delta.npc_plan_status_updates):
            plan = plans_by_id.get(update.plan_id.strip())
            from app.services.oae2_campaign import is_campaign_plan
            if plan is not None and is_campaign_plan(plan):
                warnings.append("政治计划状态仅由实际治理反馈更新。")
                continue
            if not valid_plan_record(plan):
                warnings.append("忽略了引用不存在、重复或超前版本的 NPC 计划状态更新。")
                continue
            source_event = resolve_post_event_source(update.source_event_id)
            source_event_id = source_event.id if source_event is not None else ""
            if reject_untrusted_evidence(source_event):
                continue
            if source_event is not None:
                source_absolute_minute = (
                    (source_event.day_index - 1) * 1440 + source_event.minute_of_day
                )
                current_absolute_minute = (state.day_index - 1) * 1440 + state.minute_of_day
                if source_absolute_minute > current_absolute_minute:
                    warnings.append("NPC 计划状态更新不能引用尚未发生的未来事件。")
                    continue
            if source_event is None or plan.character_id not in source_event.known_by_character_ids:
                warnings.append("NPC 计划状态只能由计划所有者已知的事件支持。")
                continue
            allowed_transitions = {
                "active": {"paused", "abandoned"},
                "paused": {"active", "abandoned"},
                "completed": set(),
                "abandoned": set(),
            }
            if update.status not in allowed_transitions[plan.status]:
                warnings.append("忽略了不允许的 NPC 计划状态转换。")
                continue
            # Opted-in NPC plan interruption/resumption needs new relevant
            # evidence. Replaying the last receipt or an unrelated known event
            # must not toggle commitment. In-flight physical travel is unchanged.
            owner = characters_by_id.get(plan.character_id)
            if owner is not None and owner.psychology is not None and owner.name != world.protagonist_name:
                anchor = resolve_post_event_source(plan.last_event_id, report=False)
                if (not lifecycle_evidence_is_eligible(anchor)
                        or not lifecycle_evidence_is_eligible(source_event)
                        or not fresh_plan_evidence(source_event, anchor, plan.character_id, plan.updated_turn)):
                    warnings.append("NPC 计划中断或恢复需要新的相关已知事件。")
                    continue
            plan.status = update.status
            plan.status_reason = update.reason.strip()[:240]
            plan.last_event_id = source_event_id
            plan.updated_turn = turn_index
            record_post_effect("npc_plan_status", proposal_index, update, source_event, (plan.id,), plan)

        active_plan_goals = {
            (plan.character_id, plan.goal_id)
            for plan in state.npc_plans
            if plan.status in {"active", "paused"}
        }
        from app.services.ure_npc_recipe import is_recipe_plan
        from app.services.oae2_campaign import is_campaign_plan
        for proposal_index, proposal in enumerate(delta.npc_plan_creations):
            if is_campaign_plan(proposal):
                warnings.append("保留的政治计划身份不可由模型创建。")
                continue
            if is_recipe_plan(proposal) and proposal not in _npc_recipe_admissions:
                warnings.append("未授权的数学组合计划已拒绝。")
                continue
            plan_id = _safe_id(proposal.id)
            character_id = proposal.character_id.strip()
            goal_id = proposal.goal_id.strip()
            goal_key = (character_id, goal_id)
            if not plan_id or plan_id != proposal.id.strip() or plan_id in plans_by_id:
                warnings.append("忽略了无效或重复的 NPC 计划 ID。")
                continue
            if character_id not in character_ids or goal_key not in goal_definitions or dead(world,state,character_id):
                warnings.append("忽略了引用未知或死亡人物的 NPC 计划。")
                continue
            goal_record = goal_records.get(goal_key)
            if (
                goal_record is None
                or goal_record.status != "active"
                or sum((item.character_id, item.goal_id) == goal_key for item in state.npc_goals) != 1
                or any((item.character_id, item.goal_id) == goal_key
                       and item.last_updated_turn > current_state.turn_index
                       for item in current_state.npc_goals)
            ):
                warnings.append("只有仍处于进行中的人物目标才能创建自主计划。")
                continue
            if goal_key in active_plan_goals:
                warnings.append("该人物目标已经存在活动计划，拒绝重复创建。")
                continue
            if len(state.npc_plans) >= 50:
                warnings.append("NPC 计划数量已达到存档上限。")
                continue
            source_event = resolve_post_event_source(proposal.source_event_id)
            source_event_id = source_event.id if source_event is not None else ""
            if reject_untrusted_evidence(source_event):
                continue
            if source_event is not None:
                source_absolute_minute = (
                    (source_event.day_index - 1) * 1440 + source_event.minute_of_day
                )
                current_absolute_minute = (state.day_index - 1) * 1440 + state.minute_of_day
                if source_absolute_minute > current_absolute_minute:
                    warnings.append("NPC 计划创建不能引用尚未发生的未来事件。")
                    continue
            if source_event is None or character_id not in source_event.known_by_character_ids:
                warnings.append("忽略了人物并不知情的 NPC 计划证据。")
                continue

            steps: list[NPCPlanStepRecord] = []
            prior_step_ids: set[str] = set()
            invalid_plan = False
            for step in proposal.steps:
                step_id = _safe_id(step.id)
                dependencies = list(dict.fromkeys(step.depends_on_step_ids))
                if (
                    not step_id
                    or step_id != step.id.strip()
                    or any(item.id == step_id for item in steps)
                    or any(dependency not in prior_step_ids for dependency in dependencies)
                ):
                    warnings.append("NPC 计划步骤 ID 无效，或依赖了不存在 / 尚未定义的步骤。")
                    invalid_plan = True
                    break
                if step.location_id and step.location_id not in location_ids:
                    warnings.append("NPC 计划步骤引用了不存在的地点。")
                    invalid_plan = True
                    break
                if step.action_type == "travel" and not step.location_id:
                    warnings.append("跨地点移动步骤必须指定目标地点。")
                    invalid_plan = True
                    break
                if step.target_character_id:
                    if (
                        step.target_character_id not in character_ids
                        or step.target_character_id == character_id
                    ):
                        warnings.append("NPC 计划步骤引用了无效的互动对象。")
                        invalid_plan = True
                        break
                if step.action_type in {"conversation", "exchange"} and not step.target_character_id:
                    warnings.append("交谈或交换信息步骤必须指定目标人物。")
                    invalid_plan = True
                    break
                steps.append(NPCPlanStepRecord(
                    **step.model_dump(),
                    status="pending",
                    progress=0,
                    created_turn=turn_index,
                    updated_turn=turn_index,
                ))
                prior_step_ids.add(step_id)

            if invalid_plan:
                continue
            if len(steps) < 2:
                warnings.append("NPC 自主计划至少需要两个可验证步骤。")
                continue
            plan = NPCPlanRecord(
                id=plan_id,
                character_id=character_id,
                goal_id=goal_id,
                title=proposal.title.strip()[:100],
                rationale=proposal.rationale.strip()[:400],
                status="active",
                steps=steps,
                current_step_id=steps[0].id,
                last_event_id=source_event_id,
                created_turn=turn_index,
                updated_turn=turn_index,
            )
            state.npc_plans.append(plan)
            plans_by_id[plan_id] = plan
            active_plan_goals.add(goal_key)
            record_post_effect("npc_plan_creation", proposal_index, proposal, source_event, (plan.id,), plan)

        # The Story Director may execute at most one validated step per NPC per turn.
        action_presence = resolve_npc_presence(
            world, state.day_index, state.minute_of_day, state.npc_travel,life_state=state
        )
        action_presence_by_id = {item.character_id: item for item in action_presence}
        action_owners_seen = (
            accepted_action_actors(current_state, "npc_action", "character", turn_index)
            if turn_index == current_state.turn_index else set()
        )
        action_memory_keys = {
            (memory.character_id, memory.source_event_id, memory.content)
            for memory in state.npc_memories
        }
        action_events_by_id = {event.id: event for event in state.events}
        from app.compat.legacy_actions import adapt_npc_action_proposal
        from app.domain.actions import ActionRequest
        from app.services.action_executor import ActionExecutor
        from app.services.action_preconditions import (
            build_action_validation_context, validate_action_preconditions,
        )
        from app.services.npc_plan_rules import (
            apply_plan_departure, apply_plan_step_progress, build_plan_departure,
        )

        npc_plan_executor = ActionExecutor()
        for proposal_index, proposal in enumerate(delta.npc_actions):
            action_id = _safe_id(proposal.id)
            character_id = proposal.character_id.strip()
            if (
                not action_id
                or action_id != proposal.id.strip()
                or character_id not in character_ids or dead(world,state,character_id)
            ):
                warnings.append("忽略了包含无效 ID 或未知/死亡人物的 NPC 行动。")
                continue
            if character_id in action_owners_seen:
                warnings.append("每个人物每回合最多执行一个自主行动。")
                continue
            plan = plans_by_id.get(proposal.plan_id.strip())
            if not valid_plan_record(plan) or plan.character_id != character_id or plan.status != "active":
                warnings.append("NPC 行动没有引用该人物拥有的活动计划。")
                continue
            if is_campaign_plan(plan):
                warnings.append("政治计划只能由本地治理消费者执行。")
                continue
            if is_recipe_plan(plan):
                warnings.append("数学组合计划只能由本地求解器执行。")
                continue
            step = next((item for item in plan.steps if item.id == proposal.step_id), None)
            if step is None or step.action_type != proposal.action_type:
                warnings.append("NPC 行动没有匹配到计划中的有效步骤。")
                continue
            if step.status in {"completed", "cancelled"}:
                warnings.append("已完成或已取消的计划步骤不能再次执行。")
                continue
            if any(
                next((item for item in plan.steps if item.id == dependency), None) is None
                or next(item for item in plan.steps if item.id == dependency).status != "completed"
                for dependency in step.depends_on_step_ids
            ):
                warnings.append("NPC 计划步骤的前置步骤尚未完成，拒绝越级行动。")
                continue

            source_event = resolve_post_event_source(proposal.source_event_id)
            source_event_id = source_event.id if source_event is not None else ""
            if source_event is None or character_id not in source_event.known_by_character_ids:
                warnings.append("NPC 行动引用了该人物并不知情的事件。")
                continue
            owner = characters_by_id.get(character_id)
            if owner is not None and owner.psychology is not None and owner.name != world.protagonist_name:
                goal = goal_records.get((character_id, plan.goal_id))
                if (goal is None or goal.status != "active"
                        or sum(g.id == plan.goal_id for g in owner.goals) != 1
                        or sum(g.character_id == character_id and g.goal_id == plan.goal_id
                               for g in state.npc_goals) != 1
                        or any(g.character_id == character_id and g.goal_id == plan.goal_id
                               and g.last_updated_turn > current_state.turn_index
                               for g in current_state.npc_goals)):
                    warnings.append("NPC 行动必须引用仍处于进行中的唯一人物目标。")
                    continue
                if (proposal.status == "completed"
                        and step.action_type in {"investigate", "prepare", "protect"}
                        and not step.target_character_id):
                    anchor = resolve_post_event_source(step.last_event_id, report=False)
                    if (step.status != "in_progress" or step.id != plan.current_step_id
                            or not lifecycle_evidence_is_eligible(anchor)
                            or not lifecycle_evidence_is_eligible(source_event)
                            or not fresh_plan_evidence(source_event, anchor, character_id, step.updated_turn)):
                        warnings.append("NPC 计划步骤完成需要进行中的当前步骤及新的相关已知事件。")
                        continue
            if proposal.progress < step.progress:
                warnings.append("NPC 计划步骤进度不能倒退。")
                continue
            if proposal.status == "completed" and proposal.progress != 100:
                warnings.append("完成的 NPC 计划步骤必须达到 100% 进度。")
                continue
            if proposal.progress == 100 and proposal.status != "completed":
                warnings.append("NPC 计划步骤达到 100% 时必须标记为完成。")
                continue

            actor_presence = action_presence_by_id.get(character_id)
            if actor_presence is None:
                warnings.append("NPC 当前没有可验证的在场位置，不能执行计划步骤。")
                continue
            event_id = f"turn-{turn_index}-npc-action-{action_id}"[:96]
            if event_id in existing_event_ids:
                warnings.append("忽略了重复的 NPC 行动事件。")
                continue
            summary = proposal.summary.strip()[:500]
            if not summary:
                warnings.append("忽略了内容为空的 NPC 行动。")
                continue

            # The only same-turn exception is an event accepted earlier in this
            # exact facade invocation. A pre-existing future event is never trusted.
            accepted_same_turn_event_ids = frozenset(
                event.id for event in state.events
                if event.id not in initial_event_ids and event.turn_index == turn_index
            )
            if (
                source_event.turn_index > state.turn_index
                and source_event_id not in accepted_same_turn_event_ids
            ):
                warnings.append("NPC 行动不能依据未来事件。")
                continue

            is_travel = proposal.action_type == "travel"
            if is_travel:
                if proposal.status != "in_progress" or proposal.progress != 0:
                    warnings.append("移动步骤只能在出发时标记为进行中，抵达后由后端自动完成。")
                    continue
                destination_id = step.location_id
                if (not destination_id or destination_id not in location_ids
                        or private_location_owner(world,destination_id) is not None):
                    warnings.append("移动步骤缺少有效目标地点。")
                    continue
                if actor_presence.location_id == destination_id:
                    warnings.append("NPC 已经位于移动步骤的目标地点，无需重复旅行。")
                    continue
                now_absolute = (state.day_index - 1) * 1440 + state.minute_of_day
                active_journey = next(
                    (
                        item for item in reversed(state.npc_travel)
                        if item.character_id == character_id
                        and item.departure_absolute_minute <= now_absolute < item.arrival_absolute_minute
                    ),
                    None,
                )
                if active_journey:
                    warnings.append("NPC 尚在旅途中，不能再次发起移动。")
                    continue
                request_location_id = destination_id
                action_location_id = actor_presence.location_id
            else:
                action_location_id = step.location_id or actor_presence.location_id
                if (
                    action_location_id not in location_ids
                    or actor_presence.location_id != action_location_id
                ):
                    warnings.append("NPC 不在计划步骤要求的地点，必须先执行有效的移动步骤。")
                    continue
                target_id = step.target_character_id
                if target_id:
                    target_presence = action_presence_by_id.get(target_id)
                    if target_presence is None or target_presence.location_id != action_location_id:
                        warnings.append("计划步骤要求的目标人物当前不在同一地点。")
                        continue
                request_location_id = action_location_id

            protagonist_matches = [
                item.id for item in world.world_bible.characters
                if item.name == world.protagonist_name
            ]
            is_player_character = (
                len(protagonist_matches) == 1 and protagonist_matches[0] == character_id
            )
            candidate_plan = None
            candidate_step = None
            departure = None
            context = None
            request: ActionRequest | None = None

            if is_player_character:
                # The protagonist's plan is a player action, not an NPC action.
                # Keep its legacy settlement path; the NPC-only ActionRequest source
                # contract remains unchanged. The future-event boundary above still
                # applies to this compatibility path.
                candidate_plan = plan.model_copy(deep=True)
                candidate_step = next(
                    item for item in candidate_plan.steps if item.id == step.id
                )
                if is_travel:
                    now_absolute = (state.day_index - 1) * 1440 + state.minute_of_day
                    departure = build_plan_departure(
                        candidate_plan, candidate_step, actor_presence.location_id,
                        destination_id, now_absolute, proposal.travel_minutes,
                    )
                    apply_plan_departure(candidate_plan, candidate_step)
                else:
                    apply_plan_step_progress(
                        candidate_plan, candidate_step, proposal.status, proposal.progress,
                    )
            else:
                try:
                    context = build_action_validation_context(
                        world,
                        state,
                        accepted_same_turn_event_ids=accepted_same_turn_event_ids,
                        application_turn_index=turn_index if accepted_same_turn_event_ids else None,
                    )
                    request = ActionRequest(
                        action_id=event_id,
                        intent=summary,
                        actor_ref=EntityRef(kind="character", id=character_id),
                        target_refs=(
                            [EntityRef(kind="character", id=step.target_character_id)]
                            if step.target_character_id and not is_travel else []
                        ),
                        location_ref=(
                            EntityRef(kind="location", id=request_location_id)
                            if request_location_id else None
                        ),
                        requested_by="npc",
                        expected_turn_index=state.turn_index,
                        evidence_event_ids=[source_event_id],
                    )
                    canonical_proposal = proposal.model_copy(update={
                        "source_event_id": source_event_id,
                        "summary": summary,
                    })
                    candidate_proposal = adapt_npc_action_proposal(
                        canonical_proposal, request, context.entity_catalog,
                    )
                    preconditions = validate_action_preconditions(
                        context, request, candidate_proposal,
                    )
                    result = npc_plan_executor.execute(
                        context, request, candidate_proposal, preconditions,
                    )
                except (ValueError, TypeError) as exc:
                    warnings.append(f"NPC 行动无法绑定可信上下文，已拒绝该行动：{str(exc)[:120]}。")
                    continue

                if result.status == "blocked":
                    legacy_warning_by_code = {
                        "npc_plan_not_found": "NPC 行动没有引用该人物拥有的活动计划。",
                        "npc_plan_actor_mismatch": "NPC 行动没有引用该人物拥有的活动计划。",
                        "npc_plan_not_active": "NPC 行动没有引用该人物拥有的活动计划。",
                        "npc_plan_step_not_found": "NPC 行动没有匹配到计划中的有效步骤。",
                        "npc_plan_step_closed": "已完成或已取消的计划步骤不能再次执行。",
                        "npc_plan_action_type_mismatch": "NPC 行动没有匹配到计划中的有效步骤。",
                        "npc_plan_dependency_missing": "NPC 计划步骤的前置步骤尚未完成，拒绝越级行动。",
                        "npc_plan_dependency_incomplete": "NPC 计划步骤的前置步骤尚未完成，拒绝越级行动。",
                        "npc_plan_progress_regression": "NPC 计划步骤进度不能倒退。",
                        "npc_plan_completion_inconsistent": "NPC 计划步骤的完成状态与进度不一致。",
                        "npc_plan_location_mismatch": "NPC 不在计划步骤要求的地点，必须先执行有效的移动步骤。",
                        "npc_plan_target_mismatch": "计划步骤要求的目标人物当前不在同一地点。",
                        "npc_plan_target_unresolved": "计划步骤要求的目标人物不存在。",
                        "npc_plan_actor_not_present": "NPC 当前没有可验证的在场位置，不能执行计划步骤。",
                        "npc_travel_status_invalid": "移动步骤只能在出发时标记为进行中，抵达后由后端自动完成。",
                        "npc_travel_destination_invalid": "移动步骤缺少有效目标地点。",
                        "npc_travel_duration_invalid": "NPC 移动时长无效，已拒绝该行动。",
                        "npc_travel_already_at_destination": "NPC 已经位于移动步骤的目标地点，无需重复旅行。",
                        "npc_already_traveling": "NPC 尚在旅途中，不能再次发起移动。",
                        "npc_travel_candidate_capacity": "NPC 旅行记录已达到候选状态上限，已拒绝该行动。",
                        "npc_plan_source_evidence_required": "NPC 行动引用了该人物并不知情的事件。",
                        "evidence_event_future": "NPC 行动不能依据未来事件。",
                        "evidence_event_unresolved": "NPC 行动引用了该人物并不知情的事件。",
                        "evidence_not_known": "NPC 行动引用了该人物并不知情的事件。",
                        "npc_plan_summary_required": "忽略了内容为空的 NPC 行动。",
                        "npc_plan_parameters_invalid": "NPC 行动的参数无效，已拒绝该行动。",
                        "npc_plan_parameters_unsupported": "NPC 行动包含不支持的参数，已拒绝该行动。",
                    }
                    warnings.append(
                        result.warnings[0] if result.warnings
                        else legacy_warning_by_code.get(
                            result.reason_code or "",
                            f"NPC 行动未通过统一行动校验（{result.reason_code or 'unknown'}），已拒绝该行动。",
                        )
                    )
                    continue

                candidate_state = result.candidate_state
                candidate_plan = next(
                    (item for item in candidate_state.npc_plans if item.id == plan.id),
                    None,
                )
                candidate_step = (
                    next((item for item in candidate_plan.steps if item.id == step.id), None)
                    if candidate_plan else None
                )
                if candidate_plan is None or candidate_step is None:
                    warnings.append("NPC 计划处理器返回的候选状态缺少目标计划步骤，已拒绝该行动。")
                    continue

                # Only this plan's progress/status/current step and one unaccepted
                # travel departure may differ in the private candidate snapshot.
                expected_candidate = context.state.model_copy(deep=True)
                expected_plan = next(item for item in expected_candidate.npc_plans if item.id == plan.id)
                expected_step = next(item for item in expected_plan.steps if item.id == step.id)
                expected_plan.status = candidate_plan.status
                expected_plan.current_step_id = candidate_plan.current_step_id
                expected_step.status = candidate_step.status
                expected_step.progress = candidate_step.progress
                if is_travel:
                    if len(candidate_state.npc_travel) != len(context.state.npc_travel) + 1:
                        warnings.append("NPC 计划处理器返回了无效的旅行候选记录，已拒绝该行动。")
                        continue
                    departure = candidate_state.npc_travel[-1].model_copy(deep=True)
                    expected_candidate.npc_travel.append(departure.model_copy(deep=True))
                elif candidate_state.npc_travel != context.state.npc_travel:
                    warnings.append("NPC 计划处理器返回了超出计划进度范围的旅行变化，已拒绝该行动。")
                    continue
                if expected_candidate.model_dump(mode="json") != candidate_state.model_dump(mode="json"):
                    warnings.append("NPC 计划处理器返回了超出计划结算范围的候选状态，已拒绝该行动。")
                    continue

            # Typed NPC actions use the exact validated request. The protagonist
            # compatibility path derives roles only from its authoritative plan
            # owner and plan step, never from the model proposal's role fields.
            event_action_fields = (
                _accepted_action_event_fields(request)
                if request is not None
                else {
                    "actor_ref": EntityRef(kind="character", id=plan.character_id),
                    "target_refs": (
                        [EntityRef(kind="character", id=step.target_character_id)]
                        if step.target_character_id and not is_travel else []
                    ),
                }
            )

            if is_travel:
                destination = locations_by_id[destination_id]
                origin = locations_by_id.get(actor_presence.location_id)
                participants = [character_id]
                known_by = [character_id]
                known_by.extend(
                    item.character_id for item in action_presence
                    if item.location_id == actor_presence.location_id
                    and item.character_id not in known_by
                )
                known_by = list(dict.fromkeys(known_by))[:12]
                cause_event_ids = _resolve_causal_event_ids(
                    [source_event_id], source_event_ids, state.events, participants, warnings,
                    evidence_is_trusted=is_trusted_evidence,
                    not_after_absolute_minute=(state.day_index - 1) * 1440 + state.minute_of_day,
                    source_resolver=resolve_post_event_source,
                )
                if not cause_event_ids:
                    warnings.append("移动行动缺少有效且为人物所知的前因。")
                    continue
                action_event = WorldEventRecord(
                    id=event_id,
                    turn_index=turn_index,
                    summary=summary,
                    location_id=actor_presence.location_id,
                    participant_character_ids=participants,
                    known_by_character_ids=known_by,
                    event_type="npc_action",
                    world_time=state.world_time,
                    day_index=state.day_index,
                    minute_of_day=state.minute_of_day,
                    caused_by_event_ids=cause_event_ids,
                    importance=2,
                    **event_action_fields,
                )
                state.events.append(action_event)
                existing_event_ids.add(event_id)
                source_event_ids[proposal.id] = event_id
                source_event_ids[event_id] = event_id
                action_events_by_id[event_id] = action_event

                step.status = candidate_step.status
                step.progress = candidate_step.progress
                plan.status = candidate_plan.status
                plan.current_step_id = candidate_plan.current_step_id
                departure.departure_event_id = event_id
                departure.created_turn = turn_index
                state.npc_travel.append(departure)
                step.last_event_id = event_id
                step.updated_turn = turn_index
                plan.last_event_id = event_id
                plan.updated_turn = turn_index
                for witness_id in known_by:
                    if witness_id == character_id:
                        memory_text = (
                            f"我从{origin.name if origin else actor_presence.location_id}出发，"
                            f"前往{destination.name}。"
                        )
                    else:
                        memory_text = (
                            f"我在{origin.name if origin else actor_presence.location_id}看到"
                            f"{characters_by_id[character_id].name}出发前往{destination.name}。"
                        )
                    memory_key = (witness_id, event_id, memory_text)
                    if memory_key in action_memory_keys:
                        continue
                    state.npc_memories.append(NPCMemoryRecord(
                        id=f"memory-action-{turn_index}-{_safe_id(witness_id)}-{len(state.npc_memories) + 1}"[:96],
                        character_id=witness_id,
                        content=memory_text[:500],
                        source_event_id=event_id,
                        turn_index=turn_index,
                        importance=2,
                    ))
                    action_memory_keys.add(memory_key)
                action_owners_seen.add(character_id)
                bind_occurrence("npc_plan_action", proposal_index, action_event)
                record_plan_action(proposal_index, proposal, action_event, source_event, plan, departure)
                continue

            target_id = step.target_character_id
            participants = [character_id]
            if target_id:
                participants.append(target_id)
            cause_event_ids = _resolve_causal_event_ids(
                [source_event_id], source_event_ids, state.events, participants, warnings,
                evidence_is_trusted=is_trusted_evidence,
                not_after_absolute_minute=(state.day_index - 1) * 1440 + state.minute_of_day,
                source_resolver=resolve_post_event_source,
            )
            if not cause_event_ids:
                warnings.append("NPC 行动缺少有效且为参与人物所知的前因。")
                continue
            known_by = list(participants)
            known_by.extend(
                item.character_id for item in action_presence
                if item.location_id == action_location_id and item.character_id not in known_by
            )
            known_by = list(dict.fromkeys(known_by))[:12]
            action_event = WorldEventRecord(
                id=event_id,
                turn_index=turn_index,
                summary=summary,
                location_id=action_location_id,
                participant_character_ids=participants,
                known_by_character_ids=known_by,
                event_type="npc_action",
                world_time=state.world_time,
                day_index=state.day_index,
                minute_of_day=state.minute_of_day,
                caused_by_event_ids=cause_event_ids,
                importance=2,
                **event_action_fields,
            )
            state.events.append(action_event)
            existing_event_ids.add(event_id)
            source_event_ids[proposal.id] = event_id
            source_event_ids[event_id] = event_id
            action_events_by_id[event_id] = action_event

            step.status = candidate_step.status
            step.progress = candidate_step.progress
            plan.status = candidate_plan.status
            plan.current_step_id = candidate_plan.current_step_id
            step.last_event_id = event_id
            step.updated_turn = turn_index
            plan.last_event_id = event_id
            plan.updated_turn = turn_index

            for witness_id in known_by:
                if witness_id == character_id:
                    memory_text = f"我在{locations_by_id[action_location_id].name}执行了计划步骤：{summary}"
                elif witness_id == target_id:
                    memory_text = f"我与{characters_by_id[character_id].name}在{locations_by_id[action_location_id].name}共同经历了：{summary}"
                else:
                    memory_text = f"我在{locations_by_id[action_location_id].name}目睹{characters_by_id[character_id].name}行动：{summary}"
                memory_key = (witness_id, event_id, memory_text)
                if memory_key in action_memory_keys:
                    continue
                state.npc_memories.append(NPCMemoryRecord(
                    id=f"memory-action-{turn_index}-{_safe_id(witness_id)}-{len(state.npc_memories) + 1}"[:96],
                    character_id=witness_id,
                    content=memory_text[:500],
                    source_event_id=event_id,
                    turn_index=turn_index,
                    importance=2,
                ))
                action_memory_keys.add(memory_key)
            action_owners_seen.add(character_id)
            bind_occurrence("npc_plan_action", proposal_index, action_event)
            record_plan_action(proposal_index, proposal, action_event, source_event, plan)

        existing_memory_keys = {
            (memory.character_id, memory.source_event_id, memory.content)
            for memory in state.npc_memories
        }
        for proposal_index, proposal in enumerate(delta.npc_memories):
            character_id = proposal.character_id.strip()
            if character_id not in character_ids:
                warnings.append("忽略了归属于未知人物的 NPC 记忆。")
                continue
            source_event = resolve_post_event_source(proposal.source_event_id)
            if source_event is None:
                warnings.append("忽略了找不到来源事件的 NPC 记忆。")
                continue
            source_event_id = source_event.id
            if reject_untrusted_evidence(source_event):
                continue
            if source_event is not None:
                source_absolute_minute = (
                    (source_event.day_index - 1) * 1440 + source_event.minute_of_day
                )
                current_absolute_minute = (state.day_index - 1) * 1440 + state.minute_of_day
                if source_absolute_minute > current_absolute_minute:
                    warnings.append("NPC 记忆不能引用尚未发生的未来事件。")
                    continue
            if source_event is None or character_id not in source_event.known_by_character_ids:
                warnings.append("忽略了人物并不知情的事件记忆，避免 NPC 获得全知信息。")
                continue

            content = proposal.content.strip()[:500]
            memory_key = (character_id, source_event_id, content)
            if not content or memory_key in existing_memory_keys:
                continue
            record = NPCMemoryRecord(
                id=f"memory-{turn_index}-{character_id}-{len(state.npc_memories) + 1}"[:96],
                character_id=character_id,
                content=content,
                source_event_id=source_event_id,
                turn_index=turn_index,
                importance=proposal.importance,
            )
            state.npc_memories.append(record)
            existing_memory_keys.add(memory_key)
            record_post_effect("npc_memory", proposal_index, proposal, source_event, memory_key, record)

        # Goal progress and tasks are proposals backed by events the owners know.
        events_by_id = {event.id: event for event in state.events}
        for proposal_index in deferred_goal_indices:
            apply_goal_update(delta.npc_goal_updates[proposal_index], goal_records,
                              proposal_index=proposal_index)

        task_status_transitions = {
            "open": {"open", "in_progress", "blocked", "completed", "cancelled"},
            "in_progress": {"in_progress", "blocked", "completed", "cancelled"},
            "blocked": {"blocked", "in_progress", "completed", "cancelled"},
            "completed": set(),
            "cancelled": set(),
        }
        tasks_by_id = {task.id: task for task in state.tasks}
        for proposal_index, proposal in enumerate(delta.task_updates):
            task_id = _safe_id(proposal.id)
            title = proposal.title.strip()
            if not task_id or not title:
                warnings.append("忽略了缺少有效 ID 或标题的任务。")
                continue
            owners = list(dict.fromkeys(proposal.owner_character_ids))
            if not owners or any(owner_id not in character_ids for owner_id in owners):
                warnings.append("忽略了包含未知人物或无有效负责人的任务。")
                continue
            if proposal.location_id and proposal.location_id not in location_ids:
                warnings.append("忽略了引用未知地点的任务。")
                continue
            if bool(proposal.goal_character_id) != bool(proposal.goal_id):
                warnings.append("忽略了目标归属信息不完整的任务。")
                continue
            if proposal.goal_character_id and (
                proposal.goal_character_id not in owners
                or (proposal.goal_character_id, proposal.goal_id) not in goal_definitions
            ):
                warnings.append("忽略了未关联到负责人有效目标的任务。")
                continue

            source_event = resolve_post_event_source(proposal.source_event_id)
            source_event_id = source_event.id if source_event is not None else ""
            if reject_untrusted_evidence(source_event):
                continue
            if source_event is not None:
                source_absolute_minute = (
                    (source_event.day_index - 1) * 1440 + source_event.minute_of_day
                )
                current_absolute_minute = (state.day_index - 1) * 1440 + state.minute_of_day
                if source_absolute_minute > current_absolute_minute:
                    warnings.append("任务更新不能引用尚未发生的未来事件。")
                    continue
            if source_event is None or not set(owners).issubset(source_event.known_by_character_ids):
                warnings.append("忽略了并非所有任务负责人都知情的任务证据。")
                continue
            if proposal.status == "completed" and proposal.progress != 100:
                warnings.append("完成的任务必须达到 100% 进度。")
                continue
            if proposal.progress == 100 and proposal.status != "completed":
                warnings.append("任务达到 100% 时必须标记为完成。")
                continue

            if (
                sum(item.id == task_id for item in state.tasks) > 1
                or any(item.id == task_id and (
                    item.created_turn > current_state.turn_index or item.updated_turn > current_state.turn_index
                ) for item in current_state.tasks)
            ):
                warnings.append("忽略了任务记录不唯一或超出当前版本的任务更新。")
                continue
            existing = tasks_by_id.get(task_id)
            if existing is None:
                if proposal.status not in {"open", "in_progress"}:
                    warnings.append("新任务必须从开放或进行中状态开始。")
                    continue
                record = WorldTaskRecord(
                    id=task_id,
                    title=title[:100],
                    description=proposal.description.strip()[:400],
                    owner_character_ids=owners,
                    goal_character_id=proposal.goal_character_id,
                    goal_id=proposal.goal_id,
                    location_id=proposal.location_id,
                    status=proposal.status,
                    progress=proposal.progress,
                    related_event_ids=[source_event_id],
                    created_turn=turn_index,
                    updated_turn=turn_index,
                )
                state.tasks.append(record)
                tasks_by_id[task_id] = record
                record_post_effect("task_update", proposal_index, proposal, source_event, (task_id,), record)
                continue

            if existing.status in {"completed", "cancelled"}:
                warnings.append("已完成或已取消的任务不能重新开启。")
                continue
            if (
                owners != existing.owner_character_ids
                or proposal.goal_character_id != existing.goal_character_id
                or proposal.goal_id != existing.goal_id
                or proposal.location_id != existing.location_id
            ):
                warnings.append("任务负责人、关联目标和地点创建后不可直接改写。")
                continue
            if proposal.status not in task_status_transitions[existing.status]:
                warnings.append("忽略了不允许的任务状态转换。")
                continue
            if proposal.progress < existing.progress:
                warnings.append("任务进度不能倒退。")
                continue
            existing.status = proposal.status
            existing.progress = proposal.progress
            if source_event_id not in existing.related_event_ids:
                existing.related_event_ids.append(source_event_id)
                existing.related_event_ids = existing.related_event_ids[-12:]
            existing.updated_turn = turn_index
            record_post_effect("task_update", proposal_index, proposal, source_event, (task_id,), existing)


        npc_relationships_by_pair = {
            (item.source_character_id, item.target_character_id): item
            for item in state.npc_relationships
        }
        characters_by_id = {item.id: item for item in world.world_bible.characters}
        protagonist_ids = {
            item.id for item in world.world_bible.characters
            if item.name == world.protagonist_name
        }
        relationship_change_map = {
            "familiarity_increase": ("familiarity", 3),
            "affinity_increase": ("affinity", 3),
            "affinity_decrease": ("affinity", -3),
            "trust_increase": ("trust", 3),
            "trust_decrease": ("trust", -3),
            "respect_increase": ("respect", 3),
            "respect_decrease": ("respect", -3),
            "tension_increase": ("tension", 3),
            "tension_decrease": ("tension", -3),
            "unchanged": ("", 0),
        }
        if delta.npc_relationship_changes and not allow_npc_relationship_changes:
            warnings.append("NPC-NPC 关系状态只能由 JEV 后台评估更新，已忽略直接修改提议。")
        for proposal in (
            delta.npc_relationship_changes if allow_npc_relationship_changes else []
        ):
            source_id = proposal.source_character_id.strip()
            target_id = proposal.target_character_id.strip()
            source_character = characters_by_id.get(source_id)
            target_character = characters_by_id.get(target_id)
            if source_character is None or target_character is None or dead(world,state,source_id) or dead(world,state,target_id):
                warnings.append("忽略了引用未知或死亡人物的 NPC 关系变化。")
                continue
            if (
                source_id == target_id
                or source_id in protagonist_ids
                or target_id in protagonist_ids
                or source_character.simulation_tier != "supporting"
            ):
                warnings.append("NPC 关系变化必须来自 supporting NPC 对另一名 NPC 的主观判断。")
                continue

            source_event = resolve_post_event_source(proposal.source_event_id)
            if source_event is not None and source_event.id != proposal.source_event_id.strip():
                source_event = None
            if reject_untrusted_evidence(source_event):
                continue
            if source_event is not None:
                source_absolute_minute = (
                    (source_event.day_index - 1) * 1440 + source_event.minute_of_day
                )
                current_absolute_minute = (state.day_index - 1) * 1440 + state.minute_of_day
                if source_absolute_minute > current_absolute_minute:
                    warnings.append("NPC 关系变化不能引用尚未发生的未来互动事件。")
                    continue
            if (
                source_event is None
                or source_event.event_type != "npc_interaction"
                or source_id not in source_event.participant_character_ids
                or target_id not in source_event.participant_character_ids
                or source_id not in source_event.known_by_character_ids
                or target_id not in source_event.known_by_character_ids
                or source_event.turn_index > turn_index
            ):
                warnings.append("NPC 关系变化必须由双方实际参与且双方知情的互动事件支持。")
                continue

            pair = (source_id, target_id)
            existing = npc_relationships_by_pair.get(pair)
            if sum((item.source_character_id, item.target_character_id) == pair
                   for item in state.npc_relationships) > 1:
                warnings.append("忽略了重复记录导致归属不明确的 NPC 关系变化。")
                continue
            if existing and (
                source_event.turn_index <= existing.last_updated_turn
                or source_event.id == existing.last_event_id
            ):
                warnings.append("忽略了重复或过期的 NPC 关系变化。")
                continue
            if not existing and source_event.turn_index <= 0:
                warnings.append("忽略了缺少有效时间顺序的 NPC 关系变化。")
                continue

            dimension, amount = relationship_change_map[proposal.change]
            if existing is None:
                existing = NPCRelationshipRecord(
                    source_character_id=source_id,
                    target_character_id=target_id,
                )
                state.npc_relationships.append(existing)
                npc_relationships_by_pair[pair] = existing

            if dimension:
                limits = {
                    "familiarity": (0, 100),
                    "affinity": (-100, 100),
                    "trust": (-100, 100),
                    "respect": (-100, 100),
                    "tension": (0, 100),
                }
                lower, upper = limits[dimension]
                current_value = getattr(existing, dimension)
                setattr(existing, dimension, max(lower, min(upper, current_value + amount)))
            existing.note = source_event.summary[:240]
            existing.last_event_id = source_event.id
            existing.last_updated_turn = source_event.turn_index

        # A player relationship is an accepted post-event effect, not a free
        # standing edit or an NPC-NPC / faction action. Legacy shape (omitted
        # source) is allowed only when the declared and accepted source is unique.
        relationships = {item.character_id: item for item in state.relationships}
        prior_relationships = list(current_state.relationships)
        declared_source_ids = [
            item.id.strip() for item in (
                *delta.events, *delta.npc_interactions,
                *delta.npc_actions, *delta.faction_actions,
            )
        ]
        applied_relationship_sources: set[tuple[str, str]] = set()
        for proposal_index, change in enumerate(delta.relationship_changes):
            if proposal_index in mixed_relationship_indices:
                # Already accepted or rejected as part of its complete source action.
                continue
            character_id = change.character_id.strip()
            if character_id not in character_ids:
                warnings.append("忽略了归属于未知人物的关系变化。")
                continue
            if protagonist_id is None or character_id == protagonist_id:
                warnings.append("玩家关系变化必须具有明确的主角与不同的有效目标人物。")
                continue
            prior_records = [
                item for item in prior_relationships if item.character_id == character_id
            ]
            if (
                turn_index != current_state.turn_index + 1
                or len(prior_records) > 1
                or any(item.last_updated_turn >= turn_index for item in prior_records)
            ):
                warnings.append("忽略了基于过期、重复或不一致状态的玩家关系变化。")
                continue

            pair = {protagonist_id, character_id}
            raw_source = change.source_event_id
            if raw_source is None:
                declared_matches = sum(
                    pair.issubset(set(item.participant_character_ids))
                    for item in delta.events
                ) + sum(
                    pair == {item.actor_character_id.strip(), item.target_character_id.strip()}
                    for item in delta.npc_interactions
                )
                # Without an explicit link a rejected sibling or a separate
                # rule action could be the intended source. Fail closed.
                if declared_matches != 1 or delta.rule_actions:
                    warnings.append("旧式玩家关系变化缺少唯一的本轮来源事件。")
                    continue
                matches = [
                    (alias, event) for alias, event in player_relationship_sources
                    if pair.issubset(event.participant_character_ids)
                ]
            else:
                key = raw_source.strip()
                if not key or key in initial_event_ids:
                    warnings.append("玩家关系变化不能引用空白或历史来源事件。")
                    continue
                matches = [
                    (alias, event) for alias, event in player_relationship_sources
                    if key in (alias, event.id)
                ]

            if len(matches) != 1:
                warnings.append("玩家关系变化缺少唯一已接纳的本轮来源事件。")
                continue
            alias, source_event = matches[0]
            if (
                resolve_post_event_source(raw_source if raw_source is not None else alias,
                                          report=False) is not source_event
                or declared_source_ids.count(alias) != 1
                or alias in initial_event_ids
                or (raw_source is not None and raw_source.strip() != alias
                    and raw_source.strip() in declared_source_ids)
                or source_event.id in initial_event_ids
                or source_event.turn_index != turn_index
                or not is_trusted_evidence(source_event)
                or not source_event.summary.strip()
                or not pair.issubset(source_event.participant_character_ids)
                or not pair.issubset(source_event.known_by_character_ids)
                or (source_event.day_index - 1) * 1440 + source_event.minute_of_day
                    > (state.day_index - 1) * 1440 + state.minute_of_day
            ):
                warnings.append("玩家关系变化的来源事件无效、重复或不包含双方实际参与和知情证据。")
                continue

            existing = relationships.get(character_id)
            source_key = (character_id, source_event.id)
            if (
                source_key in applied_relationship_sources
                or (existing is not None and source_event.id in existing.evidence_event_ids)
            ):
                warnings.append("已忽略同一来源事件对同一玩家关系的重复结算。")
                continue

            old_score = existing.score if existing else 0
            new_score = max(-100, min(100, old_score + change.score_delta))
            if existing is None:
                if len(state.relationships) >= 100:
                    warnings.append("玩家关系容量不足，未接纳关系变化。")
                    continue
                existing = RelationshipRecord(character_id=character_id)
                state.relationships.append(existing)
                relationships[character_id] = existing
            existing.score = new_score
            if change.label.strip():
                existing.label = change.label.strip()[:40]
            if change.note.strip():
                existing.note = change.note.strip()[:240]
            existing.last_updated_turn = turn_index
            existing.evidence_event_ids = list(dict.fromkeys(
                [*existing.evidence_event_ids, source_event.id]
            ))[-16:]
            applied_relationship_sources.add(source_key)
            if _proposal_receipts is not None:
                _proposal_receipts.append(PlayerRelationshipAcceptance(
                    kind="player_relationship", proposal_index=proposal_index,
                    event_id=source_event.id, proposal_json=change.model_dump_json(),
                    character_id=character_id, source_event_json=source_event.model_dump_json(),
                    score_after=existing.score, label_after=existing.label, note_after=existing.note,
                ))

        state.npc_presence = resolve_npc_presence(
            world, state.day_index, state.minute_of_day, state.npc_travel,life_state=state
        )
        state.turn_index = max(0, turn_index)
        state.explored_location_ids = list(dict.fromkeys(state.explored_location_ids))[-200:]
        # Keep accepted current-turn action identities until the background
        # facade finishes the same turn. A burst of deterministic schedule
        # events must not erase the one-action-per-actor evidence. The rest
        # of the bounded window remains newest-first by existing append order.
        # Derived from this accepted clock only, after all primary effects.
        # No model payload, second clock, extra dispatch or reconstructed receipt.
        from app.services.opportunity_expiry import crossing_candidate
        from app.services.opportunity_rules import config_for, read_record, expired_turn
        expiry = crossing_candidate(world, current_state, state)
        accepted_expiry_id = None
        if expiry is not None:
            candidate, occurrence = expiry
            _retain_transition_events(candidate, turn_index, v2_event_ids)
            try:
                key = next(e.target_refs[0].id for e in candidate.events if e.id == occurrence)
                record = read_record(world, candidate, key, config_for(world, key)[1])
                if expired_turn(record) == turn_index and _historical_event_rejection(candidate) is None:
                    state = candidate
                    accepted_expiry_id = occurrence
            except (ValueError, TypeError, KeyError, StopIteration):
                # If bounded retention cannot support a consistent terminal
                # record, retain the old clock-based closed eligibility only.
                pass
        retained_event_ids = _retain_transition_events(state, turn_index, v2_event_ids)
        if accepted_expiry_id is not None and _accepted_expiry_events is not None:
            _accepted_expiry_events.append(next(e.model_dump_json() for e in state.events
                                                 if e.id == accepted_expiry_id))
        state.npc_memories = [
            memory for memory in state.npc_memories
            if memory.source_event_id in retained_event_ids
        ][-MAX_NPC_MEMORIES:]
        for goal in state.npc_goals:
            if goal.last_event_id and goal.last_event_id not in retained_event_ids:
                goal.last_event_id = ""
        for task in state.tasks:
            task.related_event_ids = [
                event_id for event_id in task.related_event_ids
                if event_id in retained_event_ids
            ]
        for plan in state.npc_plans:
            if plan.last_event_id and plan.last_event_id not in retained_event_ids:
                plan.last_event_id = ""
            for step in plan.steps:
                if step.last_event_id and step.last_event_id not in retained_event_ids:
                    step.last_event_id = ""
        for travel in state.npc_travel:
            if travel.departure_event_id and travel.departure_event_id not in retained_event_ids:
                travel.departure_event_id = ""
            if travel.arrival_event_id and travel.arrival_event_id not in retained_event_ids:
                travel.arrival_event_id = ""
        latest_travel_by_character: dict[str, NPCTravelRecord] = {}
        for travel in state.npc_travel:
            previous = latest_travel_by_character.get(travel.character_id)
            if previous is None or travel.departure_absolute_minute > previous.departure_absolute_minute:
                latest_travel_by_character[travel.character_id] = travel
        state.npc_travel = list(latest_travel_by_character.values())[-100:]
        state.npc_plans = state.npc_plans[-50:]
        state.npc_goals = state.npc_goals[-100:]
        state.tasks = state.tasks[-MAX_WORLD_TASKS:]
        for faction_state in state.faction_states:
            if faction_state.last_event_id and faction_state.last_event_id not in retained_event_ids:
                faction_state.last_event_id = ""
        state.faction_relations = [
            relation for relation in state.faction_relations
            if relation.faction_a_id in faction_definitions
            and relation.faction_b_id in faction_definitions
            and relation.faction_a_id != relation.faction_b_id
        ][-200:]
        for relation in state.faction_relations:
            if relation.last_event_id and relation.last_event_id not in retained_event_ids:
                relation.last_event_id = ""
        state.faction_states = state.faction_states[-50:]
        for relationship in state.relationships:
            relationship.evidence_event_ids = [
                event_id for event_id in relationship.evidence_event_ids
                if event_id in retained_event_ids
            ]
        for relationship in state.npc_relationships:
            if relationship.last_event_id and relationship.last_event_id not in retained_event_ids:
                relationship.last_event_id = ""
        state.npc_relationships = sorted(
            state.npc_relationships,
            key=lambda item: (
                item.last_updated_turn, item.source_character_id, item.target_character_id
            ),
        )[-500:]
        state.model_usage = state.model_usage[-500:]
        state.schema_version = CURRENT_WORLD_STATE_SCHEMA_VERSION
        validate_extension_entity_states(world, state)
        from app.services.npl3_effects import validate_assets
        validate_assets(world,state)
        from app.services.npl3_spaces import validate_snapshot as validate_spaces
        from app.services.npl3_orders import validate_snapshot as validate_orders
        try:
            validate_spaces(world,state)
            validate_orders(world,state)
        except (ValueError, TypeError, KeyError):
            return current_state.model_copy(deep=True), ["机制空间或订单快照无效，拒绝本回合。"]
        if _dispatch_event_ids is not None:
            # Use the actual occurrence bindings, not model aliases or a
            # reconstructed guess from a canonical-looking ID. A retained
            # event may be a fact yet not eligible as fresh dispatch evidence.
            retained = {event.id: event for event in state.events}
            event_receipts = {
                receipt.event_id: receipt for receipt in (_proposal_receipts or ())
                if isinstance(receipt, EventAcceptance)
            }
            for event in state.events:
                if event.id in initial_event_ids or event.turn_index != turn_index:
                    continue
                occurrence = accepted_occurrence_by_id.get(event.id)
                if occurrence is None:
                    if event.event_type not in {"npc_schedule", "npc_arrival"}:
                        continue
                elif (not unique_occurrence(occurrence)
                      or occurrence_canonical[occurrence] != event.id):
                    continue
                receipt = event_receipts.get(event.id)
                if receipt is not None and (
                    not receipt.claims_complete
                    or receipt.event_json != event.model_dump_json()
                    or any(key not in retained or retained[key].model_dump_json() != source
                           for key, source in receipt.source_events)
                ):
                    continue
                _dispatch_event_ids.add(event.id)
        return state, warnings[:30]


def project_npc_recipe_execution(world, baseline, binding, recomputed, event_id, *, integrated=True):
    """Shared deterministic projection for F3 and SQLite independent replay.

    No model delta is accepted. The ordinary F3 clock/lifecycle facade runs
    once; the trusted solver owns all mechanical effects and the exact plan
    completion record. Goal progress is deliberately not inferred.
    """
    from app.services.npl3_spawn import project_world
    world=project_world(world,baseline)
    from app.services.ure_npc_recipe import accepted_recipe_plan
    from app.services.ure_composition_trusted import AUTHORITATIVE_FIELDS
    from app.services.ure_composition_receipts import composition_parent_event_id
    plan, payload = accepted_recipe_plan(world, baseline, binding.npc_plan_id)
    index = baseline.turn_index + 1
    if (payload != binding.payload or not recomputed.accepted
            or recomputed.status != "completed"
            or event_id != composition_parent_event_id(world.id, binding.rule_id, index, binding.actor_key)
            or event_id in {e.id for e in baseline.events}):
        raise ValueError("NPC recipe projection not authorized")
    state, warnings = StateTransitionService.apply_legacy_delta(
        world, baseline, StateDelta(time_advance_minutes=recomputed.elapsed_minutes), index)
    if (state.turn_index != index or
            (state.day_index - 1) * 1440 + state.minute_of_day !=
            recomputed.baseline_minute + recomputed.elapsed_minutes):
        raise ValueError("NPC recipe clock rejected")
    matching = [p for p in state.npc_plans if p.id == plan.id]
    if len(matching) != 1 or matching[0] != plan:
        raise ValueError("NPC plan changed during the execution interval")
    if state.entity_attributes != baseline.entity_attributes:
        raise ValueError("unrelated mechanical effect during NPC recipe clock advance")
    for field_name in AUTHORITATIVE_FIELDS:
        setattr(state, field_name, getattr(recomputed.candidate_state, field_name))
    package = resolve_world_profile(world.world_bible).rule_package
    _commit_composition_cursor(state, world, recomputed, recomputed.activity_id,
        binding.rule_id, binding.actor_key, binding.scope, package, index, dynamic_recipe=binding)
    finished = plan.model_copy(deep=True)
    finished.status = "completed"
    finished.status_reason = "本地数学结算完成；未自动推定目标达成。"
    finished.current_step_id = ""
    finished.last_event_id = event_id
    finished.updated_turn = index
    for step in finished.steps:
        step.status = "completed"
        step.progress = 100
        step.updated_turn = index
        step.last_event_id = event_id
    state.npc_plans = [finished if p.id == plan.id else p for p in state.npc_plans]
    state.events = [*state.events, WorldEventRecord(
        id=event_id, turn_index=index,
        summary=("NPC 已执行数学组合。" + _composition_trace(recomputed, recomputed.activity_id))[:500],
        actor_ref=EntityRef(kind="character", id=plan.character_id),
        source_action_id=event_id, location_id=plan.steps[0].location_id,
        participant_character_ids=[plan.character_id], known_by_character_ids=[plan.character_id],
        caused_by_event_ids=[plan.last_event_id], event_type="rule_action",
        world_time=baseline.world_time, day_index=baseline.day_index,
        minute_of_day=baseline.minute_of_day, importance=2)][-MAX_WORLD_EVENTS:]
    if plan.last_event_id not in {e.id for e in state.events}:
        raise ValueError("NPC recipe source evidence would be evicted")
    from app.services.npl3_growth import capture_growth
    growth_receipts=capture_growth(baseline,state,state.events[-1],binding.actor_key)
    if integrated:
        from app.services.world_integration import settle_recipe_wait
        state,tail_warnings=settle_recipe_wait(world,baseline,state,scope=binding.scope,
            receipts=growth_receipts,event_id=event_id)
        return state,[*warnings,*tail_warnings]
    # Historical v4 audit replay retains the original accepted projection.
    from app.services.oae_operations import apply_due
    state = apply_due(world, baseline, state, scope=binding.scope)
    from app.services.npl3_mechanism import apply_due as apply_mechanisms
    state = apply_mechanisms(world, baseline, state, scope=binding.scope,receipts=growth_receipts)
    # The NPC recipe fast path shares the same accepted clock and SQLite replay.
    state = StateTransitionService.apply_ame_market_periods(world,baseline,state,legacy=True)
    return state, warnings
