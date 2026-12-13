from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, PrivateAttr, SecretStr, StrictBool, StrictInt, StrictStr, model_validator, model_serializer, ConfigDict

from app.domain.entities import EntityDefinition, EntityRef, EntityState, LEGACY_ENTITY_KINDS

from app.domain.source_provenance import SourceSpan
from app.domain.psychology import PsychologyProfile

SourceKind = Literal["source_fact", "inference", "creative_addition"]


class Provenance(BaseModel):
    source_kind: SourceKind = "creative_addition"
    source_excerpt: str = Field(default="", max_length=360)
    note: str = Field(default="", max_length=500)
    source_span: SourceSpan | None = None


class Choice(BaseModel):
    id: str = ""
    label: str
    intent: str = "neutral"


class WorldRule(BaseModel):
    id: str = ""
    title: str
    category: str = "general"
    description: str
    consequence: str = ""
    provenance: Provenance = Field(default_factory=Provenance)


class HistoricalEvent(BaseModel):
    id: str = ""
    time_label: str = "时间未明确"
    title: str
    description: str
    participants: list[str] = Field(default_factory=list)
    impact: str = ""
    provenance: Provenance = Field(default_factory=Provenance)


class WorldLocation(BaseModel):
    id: str = ""
    name: str
    description: str
    atmosphere: str = ""
    key_features: list[str] = Field(default_factory=list)
    location_level: Literal["world","region","city","building","floor","room"] | None = None
    parent_location_id: str | None = Field(default=None,max_length=64)
    connections: list[str] = Field(default_factory=list,max_length=32)
    provenance: Provenance = Field(default_factory=Provenance)

    @model_serializer(mode="wrap")
    def _serialize_location(self, handler):
        data = handler(self)
        # Preserve the exact pre-WCS canonical shape for old audit digests.
        # Never omit a meaningful hierarchy or connection.
        for key in ("location_level", "parent_location_id", "connections"):
            if data.get(key) is None or data.get(key) == []:
                data.pop(key, None)
        return data



class WorldFaction(BaseModel):
    id: str = ""
    name: str
    goal: str
    leader: str = ""
    methods: str = ""
    resources: list[str] = Field(default_factory=list)
    relations: list[str] = Field(default_factory=list)
    provenance: Provenance = Field(default_factory=Provenance)


class NPCScheduleEntry(BaseModel):
    id: str = Field(default="", max_length=64)
    start_minute: int = Field(ge=0, le=1439)
    end_minute: int = Field(ge=1, le=1440)
    location_id: str = Field(min_length=1, max_length=64)
    activity: str = Field(min_length=1, max_length=120)
    weekdays: list[int] = Field(default_factory=list, max_length=7)


class NPCPresenceRecord(BaseModel):
    character_id: str
    location_id: str
    activity: str


class NPCGoalDefinition(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=400)
    success_condition: str = Field(default="", max_length=240)
    priority: int = Field(default=2, ge=1, le=5)
    provenance: Provenance = Field(default_factory=Provenance)


class CharacterProfile(BaseModel):
    id: str = ""
    name: str
    role: str = ""
    appearance: str = ""
    personality: list[str] = Field(default_factory=list)
    motivation: str = ""
    secret: str = ""
    knowledge_boundaries: list[str] = Field(default_factory=list)
    relationships: list[str] = Field(default_factory=list)
    faction_ids: list[str] = Field(default_factory=list, max_length=8)
    simulation_tier: Literal["core", "supporting", "background"] = "core"
    psychology: PsychologyProfile | None = None
    goals: list[NPCGoalDefinition] = Field(default_factory=list, max_length=8)
    daily_schedule: list[NPCScheduleEntry] = Field(default_factory=list, max_length=24)
    provenance: Provenance = Field(default_factory=Provenance)


class WorldConflict(BaseModel):
    id: str = ""
    title: str
    description: str
    sides: list[str] = Field(default_factory=list)
    stakes: str = ""
    provenance: Provenance = Field(default_factory=Provenance)


class StoryHook(BaseModel):
    id: str = ""
    title: str
    description: str
    entry_point: str = ""
    provenance: Provenance = Field(default_factory=Provenance)


class StoryAnchorLink(BaseModel):
    """Explicit static theme association, never an accepted event or cause."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["story_hook", "conflict"]
    anchor_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    character_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    goal_id: str = Field(min_length=1, max_length=64)


class StoryResultCondition(BaseModel):
    """Owner-qualified terminal goal predicate; no executable expressions."""
    character_id: str = Field(min_length=1, max_length=64)
    goal_id: str = Field(min_length=1, max_length=64)
    status: Literal["completed", "failed", "abandoned"]


class StoryResultRule(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    # Explicitly player-facing text, not a private goal or evidence description.
    title: str = Field(min_length=1, max_length=120)
    scope: Literal["branch", "global"]
    conditions: list[StoryResultCondition] = Field(min_length=2, max_length=8)

    @model_validator(mode="after")
    def unique_goals(self) -> StoryResultRule:
        keys = [(item.character_id, item.goal_id) for item in self.conditions]
        if len(keys) != len(set(keys)):
            raise ValueError("story result predicates must reference distinct goals")
        return self


class StoryResult(BaseModel):
    """Backend-derived player-facing projection, never a StateDelta proposal."""
    rule_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=120)
    scope: Literal["branch", "global"]
    outcome: Literal["completed", "failed", "abandoned", "mixed"]
    resolved_turn: int = Field(ge=1)


class WorldBible(BaseModel):
    genre: str = "未明确"
    era: str = "未明确"
    tone: str = "待由故事确定"
    central_premise: str = ""
    rules: list[WorldRule] = Field(default_factory=list)
    history: list[HistoricalEvent] = Field(default_factory=list)
    locations: list[WorldLocation] = Field(default_factory=list)
    factions: list[WorldFaction] = Field(default_factory=list)
    characters: list[CharacterProfile] = Field(default_factory=list)
    # Additional non-legacy entity kinds; character / faction / location stay in their canonical fields.
    entities: list[EntityDefinition] = Field(default_factory=list, max_length=2_000)
    conflicts: list[WorldConflict] = Field(default_factory=list)
    story_hooks: list[StoryHook] = Field(default_factory=list)
    # Empty means no configured branch/global result, including older worlds.
    story_result_rules: list[StoryResultRule] = Field(default_factory=list, max_length=16)
    story_anchor_links: list[StoryAnchorLink] = Field(default_factory=list, max_length=32)
    # Strictly validated by the local rule interpreter; never executable code.
    mechanics: dict[str, Any] = Field(default_factory=dict)
    unresolved_questions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_entity_ownership(self) -> WorldBible:
        seen: set[str] = set()
        legacy_groups = (
            ("character", self.characters),
            ("faction", self.factions),
            ("location", self.locations),
        )
        for kind, records in legacy_groups:
            # Preserve legacy WorldBible readability; the compatibility catalog
            # reports ambiguous duplicate IDs when a typed entity view is required.
            seen.update(
                f"{kind}:{record.id}" for record in records if record.id
            )

        for entity in self.entities:
            if entity.ref.kind in LEGACY_ENTITY_KINDS:
                raise ValueError(
                    f"WorldBible.entities cannot redefine legacy entity kind '{entity.ref.kind}'"
                )
            key = entity.ref.storage_key
            if key in seen:
                raise ValueError(f"WorldBible contains duplicate entity reference: {key}")
            seen.add(key)

        rule_ids = [rule.id for rule in self.story_result_rules]
        if len(rule_ids) != len(set(rule_ids)):
            raise ValueError("duplicate story result rule identity")
        goal_keys = [
            (character.id, goal.id)
            for character in self.characters for goal in character.goals
        ]
        anchor_keys = [
            (kind, record.id)
            for kind, records in (("story_hook", self.story_hooks), ("conflict", self.conflicts))
            for record in records
        ]
        links = [(link.kind, link.anchor_id, link.character_id, link.goal_id)
                 for link in self.story_anchor_links]
        if len(links) != len(set(links)):
            raise ValueError("duplicate story anchor link")
        for kind, anchor, owner, goal in links:
            if (anchor_keys.count((kind, anchor)) != 1
                    or goal_keys.count((owner, goal)) != 1
                    or sum(c.id == owner for c in self.characters) != 1):
                raise ValueError("story anchor link references an unknown or ambiguous definition")
        for rule in self.story_result_rules:
            if any(goal_keys.count((item.character_id, item.goal_id)) != 1
                   or sum(c.id == item.character_id for c in self.characters) != 1
                   for item in rule.conditions):
                raise ValueError("story result rule references an unknown or ambiguous goal")

        if len(seen) > 2_000:
            raise ValueError("WorldBible exceeds the 2,000 entity catalog limit")
        return self


class ReviewedInitialRelation(BaseModel):
    """Explicit review-authored initialization, never a model-set live state."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["player","npc","faction"]
    source_id: str = Field(min_length=1,max_length=64)
    target_id: str = Field(min_length=1,max_length=64)
    label: str = Field(min_length=1,max_length=40)
    score: StrictInt = Field(default=0,ge=-100,le=100)
    note: str = Field(default="",max_length=240)


class ReviewedInitialAccount(BaseModel):
    """Explicitly reviewed opening balance; never an in-turn transfer."""
    model_config = ConfigDict(extra="forbid")
    entity_kind: Literal["character","faction"]
    entity_id: str = Field(min_length=1,max_length=64)
    attribute_id: str = Field(min_length=1,max_length=64)
    value: StrictInt
    note: str = Field(default="",max_length=240)


class WorldDefinition(BaseModel):
    id: str
    title: str
    tagline: str
    premise: str
    setting: str
    protagonist_name: str
    protagonist_role: str
    opening_narration: str
    opening_line: str
    opening_location_id: str | None = Field(default=None,max_length=64)
    opening_speaker_id: str | None = Field(default=None,max_length=64)
    opening_present_ids: list[str] = Field(default_factory=list,max_length=5)
    initial_relations: list[ReviewedInitialRelation] = Field(default_factory=list,max_length=128)
    initial_accounts: list[ReviewedInitialAccount] = Field(default_factory=list,max_length=256)
    choices: list[Choice] = Field(default_factory=list)
    # Default keeps saves created before World Bible support readable.
    world_bible: WorldBible = Field(default_factory=WorldBible)

    @model_serializer(mode="wrap")
    def _serialize_world(self, handler):
        data = handler(self)
        # Neutral WCS additions must not change confirmed legacy world hashes
        # or invalidate archived URE proofs. Meaningful new values stay bound.
        for key in ("opening_location_id", "opening_speaker_id", "opening_present_ids", "initial_relations", "initial_accounts"):
            if data.get(key) is None or data.get(key) == []:
                data.pop(key, None)
        return data


SceneMood = Literal["mystery", "warm", "tension", "somber", "serene"]
SceneTransition = Literal["cut", "fade", "dissolve"]
SceneSlot = Literal["far_left", "left", "center", "right", "far_right"]
CharacterExpression = Literal["neutral", "smile", "serious", "surprised", "sad", "angry", "thinking"]


class SceneCharacterPlan(BaseModel):
    character_id: str = Field(min_length=1, max_length=64)
    slot: SceneSlot = "center"
    expression: CharacterExpression = "neutral"
    emphasis: bool = False


class ScenePlan(BaseModel):
    background_location_id: str | None = Field(default=None, max_length=64)
    mood: SceneMood = "mystery"
    transition: SceneTransition = "fade"
    characters: list[SceneCharacterPlan] = Field(default_factory=list, max_length=5)


class StoryTurn(BaseModel):
    chapter: str
    narration: str
    speaker_name: str
    speaker_role: str
    dialogue: str
    choices: list[Choice] = Field(default_factory=list)
    scene: ScenePlan = Field(default_factory=ScenePlan)
    story_result: StoryResult | None = None


class CacheMetrics(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cached_input_tokens: int = 0
    cache_hit_ratio: float = 0.0
    usage_reported: bool = False
    estimated_cost_usd: float | None = Field(default=None, ge=0)
    budget_blocked: bool = False


class ModelUsageRecord(BaseModel):
    id: str = Field(min_length=1, max_length=96)
    turn_index: int = Field(ge=0)
    provider: Literal["primary", "jev"]
    task_type: Literal["story_turn", "action_routing", "social_simulation", "director_selection", "recipe_planning"]
    model: str = Field(default="unknown", max_length=120)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    cached_input_tokens: int = Field(default=0, ge=0)
    usage_reported: bool = True
    estimated_cost_usd: float | None = Field(default=None, ge=0)
    cost_source: Literal["reported_usage", "preflight_estimate", "unavailable"] = "unavailable"


class WorldCompileRequest(BaseModel):
    prompt: str = Field(default="", max_length=6_000)
    source_text: str = Field(default="", max_length=2_000_000)
    source_name: str = Field(default="", max_length=240)


class WorldCompileResponse(BaseModel):
    world: WorldDefinition
    model: str
    cache: CacheMetrics


class InventoryEffectLink(BaseModel):
    """An explicit item/operation declaration in one proposed story action."""

    item_id: str = Field(min_length=1, max_length=64)
    operation: Literal["add", "remove"]
    quantity: int | None = Field(default=None, ge=1, le=99)


class InventoryEffectRecord(BaseModel):
    """Backend-settled player inventory evidence, stored on its accepted event."""

    item_id: str = Field(min_length=1, max_length=64)
    operation: Literal["add", "remove"]
    owner_character_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=80)
    before_quantity: int = Field(ge=0, le=99)
    after_quantity: int = Field(ge=0, le=99)

    @model_validator(mode="after")
    def validate_settled_quantity(self) -> InventoryEffectRecord:
        if self.operation == "add" and self.after_quantity <= self.before_quantity:
            raise ValueError("accepted inventory addition must increase quantity")
        if self.operation == "remove" and not (self.before_quantity > 0 and self.after_quantity == 0):
            raise ValueError("accepted inventory removal must remove an existing stack")
        return self


class WorldFlagEffectLink(BaseModel):
    """Structured declaration of a proposed world flag change."""
    key: str = Field(min_length=1, max_length=64)
    operation: Literal["set", "remove"]
    value: str | None = Field(default=None, max_length=300)


class WorldFlagEffectRecord(BaseModel):
    """Backend-settled before/after values on the accepted source event."""
    key: str = Field(min_length=1, max_length=64)
    operation: Literal["set", "remove"]
    before_value: str | None = None
    after_value: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def validate_values(self) -> WorldFlagEffectRecord:
        if self.operation == "set" and self.after_value is None:
            raise ValueError("accepted flag set requires a value")
        if self.operation == "remove" and (self.before_value is None or self.after_value is not None):
            raise ValueError("accepted flag removal requires an existing value and absence afterward")
        return self


class WorldEventProposal(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    summary: str = Field(min_length=1, max_length=500)
    location_id: str | None = None
    participant_character_ids: list[str] = Field(default_factory=list, max_length=12)
    known_by_character_ids: list[str] = Field(default_factory=list, max_length=12)
    caused_by_event_ids: list[str] = Field(default_factory=list, max_length=8)
    importance: int = Field(default=2, ge=1, le=5)
    inventory_effects: list[InventoryEffectLink] = Field(default_factory=list, max_length=16)
    flag_effects: list[WorldFlagEffectLink] = Field(default_factory=list, max_length=16)


class NPCInteractionProposal(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    actor_character_id: str = Field(min_length=1, max_length=64)
    target_character_id: str = Field(min_length=1, max_length=64)
    location_id: str = Field(min_length=1, max_length=64)
    interaction_type: Literal[
        "conversation", "cooperation", "conflict", "exchange", "support", "other"
    ] = "conversation"
    summary: str = Field(min_length=1, max_length=500)
    caused_by_event_ids: list[str] = Field(default_factory=list, max_length=8)
    importance: int = Field(default=2, ge=1, le=5)


EVENT_REFERENCE_FIELDS = frozenset({
    "actor_ref", "target_refs", "participant_refs", "known_by_refs",
    "location_ref", "source_action_id",
})


def _legacy_event_ref(kind: str, identifier: str | None) -> EntityRef | None:
    if identifier is None:
        return None
    try:
        return EntityRef(kind=kind, id=identifier)
    except ValueError:
        # Older snapshots allowed arbitrary strings. Preserve the original ID
        # in its legacy field instead of inventing or rewriting an identity.
        return None


class WorldEventRecord(BaseModel):
    id: str
    turn_index: int = Field(ge=0)
    summary: str
    location_id: str | None = None
    participant_character_ids: list[str] = Field(default_factory=list)
    known_by_character_ids: list[str] = Field(default_factory=list)
    event_type: Literal[
        "opening_scene", "npc_schedule", "npc_interaction", "npc_action",
        "npc_arrival", "faction_action", "story_event", "rule_action"
    ] = "story_event"
    world_time: str = Field(default="", max_length=120)
    day_index: int = Field(default=1, ge=1)
    minute_of_day: int = Field(default=480, ge=0, le=1439)
    caused_by_event_ids: list[str] = Field(default_factory=list, max_length=8)
    importance: int = Field(default=2, ge=1, le=5)
    # F3-B additive storage contract. Legacy character evidence remains
    # authoritative until F3-C migrates event acceptance and knowledge.
    actor_ref: EntityRef | None = None
    target_refs: list[EntityRef] = Field(default_factory=list)
    participant_refs: list[EntityRef] = Field(default_factory=list)
    known_by_refs: list[EntityRef] = Field(default_factory=list)
    location_ref: EntityRef | None = None
    source_action_id: str | None = None
    # Additive v13 evidence. Old saved events have no fabricated inventory effects.
    inventory_effects: list[InventoryEffectRecord] = Field(default_factory=list, max_length=16)
    flag_effects: list[WorldFlagEffectRecord] = Field(default_factory=list, max_length=16)

    def sync_legacy_event_refs(self, *, legacy_only: bool = False) -> bool:
        """Project existing evidence without granting knowledge or inventing roles."""
        def project(ids: list[str], refs: list[EntityRef]) -> list[EntityRef]:
            values = [
                ref for identifier in ids
                if (ref := _legacy_event_ref("character", identifier)) is not None
            ]
            if not legacy_only:
                values.extend(ref for ref in refs if ref.kind != "character")
            return list({ref.storage_key: ref for ref in values}.values())

        updates = {
            "participant_refs": project(self.participant_character_ids, self.participant_refs),
            "known_by_refs": project(self.known_by_character_ids, self.known_by_refs),
            "location_ref": _legacy_event_ref("location", self.location_id),
        }
        if legacy_only:
            updates.update(actor_ref=None, target_refs=[], source_action_id=None)
        changed = False
        for key, value in updates.items():
            if getattr(self, key) != value:
                setattr(self, key, value)
                changed = True
        return changed

    @model_validator(mode="after")
    def project_legacy_event_refs(self) -> WorldEventRecord:
        self.sync_legacy_event_refs()
        return self


class NPCMemoryProposal(BaseModel):
    character_id: str = Field(min_length=1, max_length=64)
    content: str = Field(min_length=1, max_length=500)
    source_event_id: str = Field(min_length=1, max_length=96)
    importance: int = Field(default=2, ge=1, le=5)


class NPCMemoryRecord(BaseModel):
    id: str
    character_id: str
    content: str
    source_event_id: str
    turn_index: int = Field(ge=0)
    importance: int = Field(default=2, ge=1, le=5)


class RelationshipChange(BaseModel):
    character_id: str = Field(min_length=1, max_length=64)
    score_delta: int = Field(ge=-20, le=20)
    label: str = Field(default="", max_length=40)
    note: str = Field(default="", max_length=240)
    # Legacy omission can be resolved only from a unique accepted current source.
    source_event_id: str | None = Field(default=None, max_length=96)


class NPCRelationshipChangeProposal(BaseModel):
    source_character_id: str = Field(min_length=1, max_length=64)
    target_character_id: str = Field(min_length=1, max_length=64)
    change: Literal[
        "familiarity_increase",
        "affinity_increase", "affinity_decrease",
        "trust_increase", "trust_decrease",
        "respect_increase", "respect_decrease",
        "tension_increase", "tension_decrease",
        "unchanged",
    ]
    source_event_id: str = Field(min_length=1, max_length=96)


class RelationshipRecord(BaseModel):
    character_id: str
    score: int = Field(default=0, ge=-100, le=100)
    label: str = Field(default="", max_length=40)
    note: str = Field(default="", max_length=240)
    last_updated_turn: int = Field(default=0, ge=0)
    # Additive v13 projection: older records retain their score, with no invented evidence.
    evidence_event_ids: list[str] = Field(default_factory=list, max_length=16)


class NPCRelationshipRecord(BaseModel):
    source_character_id: str = Field(min_length=1, max_length=64)
    target_character_id: str = Field(min_length=1, max_length=64)
    familiarity: int = Field(default=0, ge=0, le=100)
    affinity: int = Field(default=0, ge=-100, le=100)
    trust: int = Field(default=0, ge=-100, le=100)
    respect: int = Field(default=0, ge=-100, le=100)
    tension: int = Field(default=0, ge=0, le=100)
    note: str = Field(default="", max_length=240)
    last_event_id: str = Field(default="", max_length=96)
    last_updated_turn: int = Field(default=0, ge=0)


class InventoryAddition(BaseModel):
    item_id: str = Field(default="", max_length=64)
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=240)
    quantity: int = Field(default=1, ge=1, le=99)
    source_event_id: str | None = Field(default=None, max_length=96)


class InventoryRemoval(BaseModel):
    item_id: str = Field(min_length=1, max_length=64)
    source_event_id: str | None = Field(default=None, max_length=96)


class InventoryItem(BaseModel):
    item_id: str
    name: str
    description: str = ""
    quantity: int = Field(default=1, ge=1, le=99)
    acquired_turn: int = Field(default=0, ge=0)


class WorldFlagUpdate(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    value: str = Field(max_length=300)
    source_event_id: str | None = Field(default=None, max_length=96)


class WorldFlagRemoval(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    source_event_id: str | None = Field(default=None, max_length=96)


class RuleActionProposal(BaseModel):
    action_id: str = Field(min_length=1, max_length=64)
    target_entity_id: str | None = Field(default=None, max_length=80)
    location_id: str | None = Field(default=None, max_length=64)
    summary: str = Field(min_length=1, max_length=300)
    importance: int = Field(default=2, ge=1, le=5)


class NPCGoalRecord(BaseModel):
    character_id: str = Field(min_length=1, max_length=64)
    goal_id: str = Field(min_length=1, max_length=64)
    status: Literal["active", "suspended", "completed", "failed", "abandoned"] = "active"
    progress: int = Field(default=0, ge=0, le=100)
    current_step: str = Field(default="", max_length=240)
    last_event_id: str = Field(default="", max_length=96)
    last_updated_turn: int = Field(default=0, ge=0)


class NPCGoalUpdateProposal(BaseModel):
    character_id: str = Field(min_length=1, max_length=64)
    goal_id: str = Field(min_length=1, max_length=64)
    status: Literal["active", "suspended", "completed", "failed", "abandoned"]
    progress: int = Field(ge=0, le=100)
    current_step: str = Field(default="", max_length=240)
    source_event_id: str = Field(min_length=1, max_length=96)


class StoryThreadGoalRef(BaseModel):
    character_id: str = Field(min_length=1, max_length=64)
    goal_id: str = Field(min_length=1, max_length=64)


class NplEventRelationRecord(BaseModel):
    """F3-accepted relation between a prior cause and a goal-changing event."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=96)
    thread_id: str = Field(min_length=1, max_length=96)
    goal: StoryThreadGoalRef
    kind: Literal["reinforce", "inhibit"]
    source_event_id: str = Field(min_length=1, max_length=96)
    target_event_id: str = Field(min_length=1, max_length=96)
    progress_before: int = Field(ge=0, le=100)
    progress_after: int = Field(ge=0, le=100)
    status_before: Literal["active", "suspended", "completed", "failed", "abandoned"]
    status_after: Literal["active", "suspended", "completed", "failed", "abandoned"]
    created_turn: int = Field(ge=1)

    @model_validator(mode="after")
    def direction_matches_actual_change(self):
        progress_direction = (
            1 if self.progress_after > self.progress_before else
            -1 if self.progress_after < self.progress_before else 0
        )
        positive_status = {
            ("suspended", "active"), ("active", "completed"),
            ("suspended", "completed"),
        }
        negative_status = {
            ("active", "suspended"), ("active", "failed"),
            ("active", "abandoned"), ("suspended", "failed"),
            ("suspended", "abandoned"),
        }
        status_pair = (self.status_before, self.status_after)
        status_direction = (1 if status_pair in positive_status else
                            -1 if status_pair in negative_status else 0)
        if progress_direction and status_direction and progress_direction != status_direction:
            raise ValueError("N11 event relation has conflicting goal progress/status direction")
        direction = progress_direction or status_direction
        expected = "reinforce" if direction > 0 else "inhibit" if direction < 0 else None
        if expected is None or self.kind != expected:
            raise ValueError("N11 relation kind must match an actual directional goal-state change")
        if self.source_event_id == self.target_event_id:
            raise ValueError("N11 event relation cannot be self-referential")
        return self


class StoryThreadRecord(BaseModel):
    """Durable director-only thread identity and accepted merge/split lineage."""

    id: str = Field(min_length=1, max_length=96)
    lineage_kind: Literal["goal", "merge", "split"] = "goal"
    goal_keys: list[StoryThreadGoalRef] = Field(min_length=1, max_length=4)
    state: Literal[
        "developing", "stalled", "dormant", "resolving",
        "resolved", "failed", "abandoned", "merged", "split",
    ]
    terminal_outcome: Literal["completed", "failed", "abandoned", "mixed"] | None = None
    parent_thread_ids: list[str] = Field(default_factory=list, max_length=4)
    child_thread_ids: list[str] = Field(default_factory=list, max_length=4)
    evidence_event_ids: list[str] = Field(default_factory=list, max_length=16)
    last_progress_turn: int = Field(default=0, ge=0)
    last_progress_event_id: str = Field(default="", max_length=96)
    created_turn: int = Field(ge=0)
    updated_turn: int = Field(ge=0)


class NplProgramContinuationFrame(BaseModel):
    """Pinned parent edge needed to resume a temporal node inside a composition."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    program_id: StrictStr = Field(min_length=1, max_length=48)
    fingerprint: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    node_id: StrictStr = Field(min_length=1, max_length=48)
    kind: Literal["sequence", "parallel", "branch", "nested", "delay", "repeat"]
    child_id: StrictStr = Field(min_length=1, max_length=48)
    child_index: StrictInt = Field(ge=-1, le=7)


class NplProgramWaitBoundaryRecord(BaseModel):
    """Persisted N08 wait boundary; N10 alone may consume it for due-time execution."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    root_program_id: StrictStr = Field(min_length=1, max_length=48)
    program_id: StrictStr = Field(min_length=1, max_length=48)
    fingerprint: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    node_id: StrictStr = Field(min_length=1, max_length=48)
    child_id: StrictStr = Field(min_length=1, max_length=48)
    kind: Literal["delay", "repeat"]
    due_minute: int = Field(ge=0)
    remaining_iterations: int = Field(ge=0, le=8)
    trial_iterations: Literal[0, 1]
    committed_iterations: Literal[0]
    # Ordered outermost-to-innermost path from the N09 root to this temporal
    # node. Empty is retained for backward-compatible root-only N09 cursors.
    continuation: list[NplProgramContinuationFrame] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def detached_iteration_accounting(self):
        if self.kind == "delay":
            if self.remaining_iterations or self.trial_iterations:
                raise ValueError("Delay cannot account for Repeat iterations")
        elif self.remaining_iterations < 2 or self.trial_iterations != 1:
            raise ValueError("Repeat wait must retain its full uncommitted bound")
        return self


class NplProgramInstanceRecord(BaseModel):
    """N09 durable process identity linked to one canonical F7 StoryThreadRecord."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=96)
    program_id: str = Field(min_length=1, max_length=48)
    program_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    thread_id: str = Field(min_length=1, max_length=96)
    thread_goal: StoryThreadGoalRef
    status: Literal["active", "paused", "terminal"]
    # NPL execution completion is independent of the linked F7 thread lifecycle.
    # A completed NPL program may leave its F7 story thread active for later development.
    execution_status: Literal["active", "completed"] = "active"
    pause_reason: Literal["thread_stalled", "thread_dormant",
                          "definition_changed", "definition_missing"] | None = None
    terminal_outcome: Literal["resolved", "failed", "abandoned", "superseded"] | None = None
    start_event_id: str = Field(min_length=1, max_length=96)
    parent_event_ids: list[str] = Field(min_length=1, max_length=16)
    # N08 waiting discards every speculative prefix, so the initial accepted
    # stage ledger is empty and the full statically bounded effect budget remains.
    completed_stage_keys: list[str] = Field(default_factory=list, max_length=64)
    execution_receipt_ids: list[str] = Field(default_factory=list, max_length=128)
    remaining_effect_budget: int = Field(ge=0, le=128)
    last_transition_event_ids: list[str] = Field(default_factory=list, max_length=16)
    aftermath_event_ids: list[str] = Field(default_factory=list, max_length=16)
    wait_boundary: NplProgramWaitBoundaryRecord | None = None
    created_turn: int = Field(ge=0)
    updated_turn: int = Field(ge=0)


class WorldTaskRecord(BaseModel):
    id: str
    title: str
    description: str = ""
    owner_character_ids: list[str] = Field(default_factory=list)
    goal_character_id: str | None = None
    goal_id: str | None = None
    location_id: str | None = None
    status: Literal["open", "in_progress", "blocked", "completed", "cancelled"] = "open"
    progress: int = Field(default=0, ge=0, le=100)
    related_event_ids: list[str] = Field(default_factory=list, max_length=12)
    created_turn: int = Field(default=0, ge=0)
    updated_turn: int = Field(default=0, ge=0)


class WorldTaskProposal(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=400)
    owner_character_ids: list[str] = Field(min_length=1, max_length=8)
    goal_character_id: str | None = Field(default=None, max_length=64)
    goal_id: str | None = Field(default=None, max_length=64)
    location_id: str | None = Field(default=None, max_length=64)
    status: Literal["open", "in_progress", "blocked", "completed", "cancelled"] = "open"
    progress: int = Field(default=0, ge=0, le=100)
    source_event_id: str = Field(min_length=1, max_length=96)


class NPCPlanStepDefinition(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=300)
    action_type: Literal[
        "travel", "investigate", "conversation", "exchange",
        "prepare", "protect", "other"
    ] = "other"
    location_id: str | None = Field(default=None, max_length=64)
    target_character_id: str | None = Field(default=None, max_length=64)
    depends_on_step_ids: list[str] = Field(default_factory=list, max_length=5)


class NPCPlanStepRecord(NPCPlanStepDefinition):
    status: Literal["pending", "in_progress", "blocked", "completed", "cancelled"] = "pending"
    progress: int = Field(default=0, ge=0, le=100)
    last_event_id: str = Field(default="", max_length=96)
    created_turn: int = Field(default=0, ge=0)
    updated_turn: int = Field(default=0, ge=0)


class NPCPlanRecord(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    character_id: str = Field(min_length=1, max_length=64)
    goal_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=100)
    rationale: str = Field(default="", max_length=400)
    status: Literal["active", "paused", "completed", "abandoned"] = "active"
    status_reason: str = Field(default="", max_length=240)
    steps: list[NPCPlanStepRecord] = Field(min_length=2, max_length=6)
    current_step_id: str = Field(default="", max_length=64)
    last_event_id: str = Field(default="", max_length=96)
    created_turn: int = Field(default=0, ge=0)
    updated_turn: int = Field(default=0, ge=0)


class NPCPlanStatusUpdateProposal(BaseModel):
    plan_id: str = Field(min_length=1, max_length=64)
    status: Literal["active", "paused", "abandoned"]
    reason: str = Field(default="", max_length=240)
    source_event_id: str = Field(min_length=1, max_length=96)


class NPCPlanProposal(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    character_id: str = Field(min_length=1, max_length=64)
    goal_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=100)
    rationale: str = Field(default="", max_length=400)
    steps: list[NPCPlanStepDefinition] = Field(min_length=2, max_length=6)
    source_event_id: str = Field(min_length=1, max_length=96)


class NPCActionProposal(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    character_id: str = Field(min_length=1, max_length=64)
    plan_id: str = Field(min_length=1, max_length=64)
    step_id: str = Field(min_length=1, max_length=64)
    action_type: Literal[
        "travel", "investigate", "conversation", "exchange",
        "prepare", "protect", "other"
    ]
    status: Literal["in_progress", "blocked", "completed"] = "in_progress"
    progress: int = Field(default=0, ge=0, le=100)
    summary: str = Field(min_length=1, max_length=500)
    source_event_id: str = Field(min_length=1, max_length=96)
    travel_minutes: int = Field(default=60, ge=15, le=360)


class NPCTravelRecord(BaseModel):
    character_id: str = Field(min_length=1, max_length=64)
    plan_id: str = Field(min_length=1, max_length=64)
    step_id: str = Field(min_length=1, max_length=64)
    from_location_id: str = Field(min_length=1, max_length=64)
    to_location_id: str = Field(min_length=1, max_length=64)
    departure_absolute_minute: int = Field(ge=0)
    arrival_absolute_minute: int = Field(ge=1)
    status: Literal["traveling", "arrived"] = "traveling"
    departure_event_id: str = Field(default="", max_length=96)
    arrival_event_id: str = Field(default="", max_length=96)
    created_turn: int = Field(default=0, ge=0)


class FactionStateRecord(BaseModel):
    faction_id: str = Field(min_length=1, max_length=64)
    member_character_ids: list[str] = Field(default_factory=list, max_length=100)
    influence: int = Field(default=50, ge=0, le=100)
    cohesion: int = Field(default=50, ge=0, le=100)
    resource_levels: dict[str, int] = Field(default_factory=dict, max_length=12)
    last_event_id: str = Field(default="", max_length=96)
    last_updated_turn: int = Field(default=0, ge=0)


class FactionRelationRecord(BaseModel):
    faction_a_id: str = Field(min_length=1, max_length=64)
    faction_b_id: str = Field(min_length=1, max_length=64)
    score: int = Field(default=0, ge=-100, le=100)
    label: str = Field(default="尚未形成稳定关系", max_length=40)
    last_event_id: str = Field(default="", max_length=96)
    last_updated_turn: int = Field(default=0, ge=0)


class FactionActionProposal(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    faction_id: str = Field(min_length=1, max_length=64)
    target_faction_id: str | None = Field(default=None, max_length=64)
    action_type: Literal[
        "diplomacy", "trade", "intelligence", "sabotage",
        "mobilization", "conflict", "internal_reform", "other"
    ] = "other"
    actor_character_ids: list[str] = Field(min_length=1, max_length=4)
    target_character_ids: list[str] = Field(default_factory=list, max_length=4)
    location_id: str | None = Field(default=None, max_length=64)
    summary: str = Field(min_length=1, max_length=500)
    source_event_id: str = Field(min_length=1, max_length=96)
    influence_delta: int = Field(default=0, ge=-10, le=10)
    cohesion_delta: int = Field(default=0, ge=-10, le=10)
    resource_deltas: dict[str, int] = Field(default_factory=dict, max_length=8)
    target_resource_deltas: dict[str, int] = Field(default_factory=dict, max_length=8)
    relation_delta: int = Field(default=0, ge=-15, le=15)


class SimulationDecisionRecord(BaseModel):
    id: str = Field(min_length=1, max_length=96)
    entity_type: Literal["npc", "faction"]
    entity_id: str = Field(min_length=1, max_length=64)
    decision_type: Literal["npc_intent", "faction_strategy", "npc_relationship"]
    selected_option: str = Field(min_length=1, max_length=64)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    probabilities: dict[str, float] = Field(default_factory=dict, max_length=8)
    source_event_ids: list[str] = Field(default_factory=list, max_length=8)
    evaluated_day: int = Field(default=1, ge=1)
    evaluated_turn: int = Field(default=0, ge=0)


class WorldState(BaseModel):
    schema_version: int = 20
    turn_index: int = Field(default=0, ge=0)
    world_time: str = Field(default="第 1 天 08:00", max_length=120)
    day_index: int = Field(default=1, ge=1)
    minute_of_day: int = Field(default=480, ge=0, le=1439)
    npc_presence: list[NPCPresenceRecord] = Field(default_factory=list, max_length=100)
    current_location_id: str | None = None
    explored_location_ids: list[str] = Field(default_factory=list, max_length=200)
    events: list[WorldEventRecord] = Field(default_factory=list, max_length=200)
    npc_memories: list[NPCMemoryRecord] = Field(default_factory=list, max_length=500)
    npc_goals: list[NPCGoalRecord] = Field(default_factory=list, max_length=100)
    # Canonical durable thread identity/lineage; the detailed graph remains derived.
    story_threads: list[StoryThreadRecord] = Field(default_factory=list, max_length=128)
    # N09 process identity/cursor projection; F7 threads remain canonical story identity.
    npl_program_instances: list[NplProgramInstanceRecord] = Field(default_factory=list, max_length=128)
    # N11 bounded event-to-event effects; references are pruned with their source events.
    npl_event_relations: list[NplEventRelationRecord] = Field(default_factory=list, max_length=256)
    npc_plans: list[NPCPlanRecord] = Field(default_factory=list, max_length=50)
    npc_travel: list[NPCTravelRecord] = Field(default_factory=list, max_length=100)
    faction_states: list[FactionStateRecord] = Field(default_factory=list, max_length=50)
    faction_relations: list[FactionRelationRecord] = Field(default_factory=list, max_length=200)
    simulation_decisions: list[SimulationDecisionRecord] = Field(default_factory=list, max_length=300)
    last_jev_evaluation_day: int = Field(default=0, ge=0)
    last_jev_evaluation_turn: int = Field(default=0, ge=0)
    director_last_intervention_minute: int = Field(default=0, ge=0)
    director_last_intervention_turn: int = Field(default=0, ge=0)
    director_cooldown_until_minute: int = Field(default=0, ge=0)
    tasks: list[WorldTaskRecord] = Field(default_factory=list, max_length=100)
    relationships: list[RelationshipRecord] = Field(default_factory=list, max_length=100)
    npc_relationships: list[NPCRelationshipRecord] = Field(default_factory=list, max_length=500)
    model_usage: list[ModelUsageRecord] = Field(default_factory=list, max_length=500)
    model_usage_total_calls: int = Field(default=0, ge=0)
    total_estimated_cost_usd: float = Field(default=0, ge=0)
    unpriced_model_calls: int = Field(default=0, ge=0)
    budget_enabled: bool = False
    budget_limit_usd: float | None = Field(default=None, ge=0)
    budget_tracking_started_turn: int | None = Field(default=None, ge=0)
    budget_spent_usd: float = Field(default=0, ge=0)
    budget_unpriced_calls: int = Field(default=0, ge=0)
    inventory: list[InventoryItem] = Field(default_factory=list, max_length=100)
    flags: dict[str, str] = Field(default_factory=dict)
    # Generic genre-specific stats, keyed by character:<id> / faction:<id>.
    entity_attributes: dict[str, dict[str, StrictInt | StrictBool | StrictStr]] = Field(
        default_factory=dict, max_length=512
    )
    # Dynamic state for WorldBible.entities only; legacy entity state remains in its existing fields.
    entity_states: list[EntityState] = Field(default_factory=list, max_length=2_000)
    # Canonical U06 checkpoints travel inside the existing atomic WorldState/session snapshot.
    ure_progress_checkpoints_json: str | None = Field(default=None, max_length=263_168)
    # ADR-URE2-015: U09 evolution checkpoints are a separate field with their own
    # encoding, validation, capacity and lifecycle. Sharing the U06 array would
    # conflict at the JSON root type, not merely at a key name.
    ure_evolution_checkpoints_json: str | None = Field(default=None, max_length=65_536)
    # ADR-CODEX-05: U10 resumable composition activity cursor. This is the ONE
    # protected field a reviewed recipe may write; it is scheduling state, never
    # a balance/carry authority and never model-writable. Bounded to 128 KiB.
    ure_composition_checkpoints_json: str | None = Field(default=None, max_length=131_072)


    @model_validator(mode="before")
    @classmethod
    def discard_legacy_world_state_extensions(cls, value: Any) -> Any:
        # A pre-v14 snapshot could contain an ignored story_threads extra;
        # a pre-v15 snapshot could contain an ignored progress-checkpoint extra;
        # a pre-v16 snapshot could contain an ignored evolution-checkpoint extra;
        # a pre-v17 snapshot could contain an ignored composition-checkpoint extra;
        # a pre-v19 snapshot could contain an ignored N11 event-relation extra.
        # Never promote any old unknown key into authoritative saved state.
        if not isinstance(value, dict) or type(value.get("schema_version", 1)) is not int:
            return value
        version = value.get("schema_version", 1)
        rejected = set()
        if version < 14:
            rejected.add("story_threads")
        if version < 15:
            rejected.add("ure_progress_checkpoints_json")
        if version < 16:
            rejected.add("ure_evolution_checkpoints_json")
        if version < 17:
            rejected.add("ure_composition_checkpoints_json")
        if version < 18:
            rejected.add("npl_program_instances")
        if version < 19:
            rejected.add("npl_event_relations")
        if version < 20:
            rejected.update({"director_last_intervention_minute", "director_last_intervention_turn", "director_cooldown_until_minute"})

        if not rejected.intersection(value):
            return value
        return {key: item for key, item in value.items() if key not in rejected}

    @model_validator(mode="after")
    def validate_npl_program_instance_links(self) -> WorldState:
        threads = {item.id: item for item in self.story_threads}
        ids = [item.id for item in self.npl_program_instances]
        pairs = [(item.program_id, item.thread_id) for item in self.npl_program_instances]
        if len(ids) != len(set(ids)) or len(pairs) != len(set(pairs)):
            raise ValueError("WorldState contains duplicate NPL program-instance identity")
        terminal_thread_states = {"resolved", "failed", "abandoned", "merged", "split"}
        for item in self.npl_program_instances:
            thread = threads.get(item.thread_id)
            if thread is None:
                raise ValueError("NPL program instance must reference an existing F7 thread")
            goal = (item.thread_goal.character_id, item.thread_goal.goal_id)
            thread_goals = {(ref.character_id, ref.goal_id) for ref in thread.goal_keys}
            if goal not in thread_goals:
                raise ValueError("NPL program instance thread-goal binding mismatch")
            if (len(item.parent_event_ids) != len(set(item.parent_event_ids))
                    or len(item.completed_stage_keys) != len(set(item.completed_stage_keys))
                    or len(item.execution_receipt_ids) != len(set(item.execution_receipt_ids))
                    or len(item.last_transition_event_ids) != len(set(item.last_transition_event_ids))
                    or len(item.aftermath_event_ids) != len(set(item.aftermath_event_ids))):
                raise ValueError("NPL program instance contains duplicate stage/event references")
            thread_event_refs = set(thread.evidence_event_ids)
            if thread.last_progress_event_id:
                thread_event_refs.add(thread.last_progress_event_id)
            if (item.start_event_id not in item.parent_event_ids
                    or not set(item.parent_event_ids).issubset(set(thread.evidence_event_ids))
                    or not item.last_transition_event_ids
                    or not set(item.last_transition_event_ids).issubset(thread_event_refs)
                    or not set(item.aftermath_event_ids).issubset(thread_event_refs)):
                raise ValueError("NPL program instance event references are not F7 accepted thread evidence")
            if not item.created_turn <= item.updated_turn <= self.turn_index:
                raise ValueError("NPL program instance revision outside accepted timeline")
            if item.wait_boundary is not None and item.wait_boundary.root_program_id != item.program_id:
                raise ValueError("NPL program instance wait boundary root mismatch")
            if (item.status != "terminal" and item.execution_status == "active"
                    and item.wait_boundary is None):
                raise ValueError("active NPL execution must retain its reviewed wait cursor")
            if item.execution_status == "completed" and item.wait_boundary is not None:
                raise ValueError("completed NPL execution cannot retain a wait cursor")
            if item.status == "active":
                if (item.pause_reason is not None or item.terminal_outcome is not None
                        or thread.state not in {"developing", "resolving"}):
                    raise ValueError("active NPL process must map to an active F7 thread")
            elif item.status == "paused":
                if item.terminal_outcome is not None or thread.state in terminal_thread_states:
                    raise ValueError("paused NPL process cannot map to a terminal F7 thread")
                if item.pause_reason not in {"thread_stalled", "thread_dormant",
                                             "definition_changed", "definition_missing"}:
                    raise ValueError("paused NPL process requires an explicit pause reason")
                if (item.pause_reason == "thread_stalled" and thread.state != "stalled"
                        or item.pause_reason == "thread_dormant" and thread.state != "dormant"):
                    raise ValueError("NPL pause reason disagrees with F7 thread state")
            else:
                if (item.terminal_outcome is None or item.pause_reason is not None
                        or thread.state not in terminal_thread_states
                        or item.wait_boundary is not None
                        or not item.aftermath_event_ids):
                    raise ValueError("terminal NPL process requires terminal F7 outcome and aftermath")
                expected_outcome = {
                    "resolved": "resolved",
                    "failed": "failed",
                    "abandoned": "abandoned",
                    "merged": "superseded",
                    "split": "superseded",
                }[thread.state]
                if item.terminal_outcome != expected_outcome:
                    raise ValueError("NPL terminal outcome must match canonical F7 thread state")
                expected_aftermath = (
                    [thread.last_progress_event_id]
                    if thread.last_progress_event_id else list(thread.evidence_event_ids)
                )
                if item.aftermath_event_ids != expected_aftermath:
                    raise ValueError("NPL terminal aftermath must match exact F7 progress evidence")
            if item.status != "terminal" and item.aftermath_event_ids:
                raise ValueError("nonterminal NPL process cannot claim aftermath")
        return self


    @model_validator(mode="after")
    def validate_extension_state_ownership(self) -> WorldState:
        keys = [item.ref.storage_key for item in self.entity_states]
        if len(keys) != len(set(keys)):
            raise ValueError("WorldState contains duplicate extension entity states")
        if any(item.ref.kind in LEGACY_ENTITY_KINDS for item in self.entity_states):
            raise ValueError(
                "WorldState.entity_states is reserved for non-legacy extension entities"
            )
        return self

    @model_validator(mode="after")
    def validate_npl_event_relations(self) -> WorldState:
        relations = self.npl_event_relations
        ids = [item.id for item in relations]
        identities = [(item.thread_id, item.kind, item.source_event_id, item.target_event_id,
                       item.goal.character_id, item.goal.goal_id) for item in relations]
        if len(ids) != len(set(ids)) or len(identities) != len(set(identities)):
            raise ValueError("N11 event relation identities must be unique")
        events = {event.id: event for event in self.events}
        threads = {thread.id: thread for thread in self.story_threads}
        for item in relations:
            source, target = events.get(item.source_event_id), events.get(item.target_event_id)
            thread = threads.get(item.thread_id)
            key = (item.goal.character_id, item.goal.goal_id)
            if (source is None or target is None or thread is None
                    or key not in {(goal.character_id, goal.goal_id) for goal in thread.goal_keys}):
                raise ValueError("N11 event relation must reference retained events and a canonical F7 thread")
            if (item.created_turn > self.turn_index or target.turn_index != item.created_turn
                    or (source.day_index, source.minute_of_day, source.turn_index)
                       >= (target.day_index, target.minute_of_day, target.turn_index)
                    or item.source_event_id not in target.caused_by_event_ids):
                raise ValueError("N11 event relation requires a direct earlier accepted cause")
            if (key[0] not in source.known_by_character_ids
                    or key[0] not in target.known_by_character_ids):
                raise ValueError("N11 event relation evidence must be known by its goal owner")
        per_thread = {}
        for item in relations:
            per_thread[item.thread_id] = per_thread.get(item.thread_id, 0) + 1
        if any(count > 16 for count in per_thread.values()):
            raise ValueError("N11 event relation per-thread capacity exceeded")
        return self

    @model_validator(mode="after")
    def validate_story_thread_lineage(self) -> WorldState:
        records = self.story_threads
        ids = [item.id for item in records]
        if len(ids) != len(set(ids)):
            raise ValueError("WorldState contains duplicate story-thread identities")
        by_id = {item.id: item for item in records}
        terminal = {"resolved", "failed", "abandoned"}
        for item in records:
            if item.id in item.parent_thread_ids or item.id in item.child_thread_ids:
                raise ValueError("Story-thread lineage cannot reference itself")
            if (len(item.parent_thread_ids) != len(set(item.parent_thread_ids))
                    or len(item.child_thread_ids) != len(set(item.child_thread_ids))
                    or len(item.evidence_event_ids) != len(set(item.evidence_event_ids))):
                raise ValueError("Story-thread lineage contains duplicate references")
            goals = [(goal.character_id, goal.goal_id) for goal in item.goal_keys]
            if len(goals) != len(set(goals)) or goals != sorted(goals):
                raise ValueError("Story-thread identity contains duplicate or unordered goal keys")
            if item.parent_thread_ids != sorted(item.parent_thread_ids) or item.child_thread_ids != sorted(item.child_thread_ids):
                raise ValueError("Story-thread lineage references must use canonical ordering")
            if item.lineage_kind == "goal" and (len(goals) != 1 or item.parent_thread_ids):
                raise ValueError("Goal-rooted story threads require one goal and no parents")
            if item.lineage_kind == "merge" and (len(goals) != 2 or len(item.parent_thread_ids) != 2):
                raise ValueError("Merge threads require exactly two goals and two parents")
            if item.lineage_kind == "split" and (len(goals) != 1 or len(item.parent_thread_ids) != 1):
                raise ValueError("Split story threads require one goal and one parent")
            if item.state == "merged":
                if len(item.child_thread_ids) != 1:
                    raise ValueError("A merged parent must retain exactly one merge child")
            elif item.state == "split":
                if len(item.child_thread_ids) != 2:
                    raise ValueError("A split parent must retain exactly two split children")
            elif item.child_thread_ids:
                raise ValueError("Only merged or split threads may retain child identities")
            if item.lineage_kind == "goal" and item.state == "split":
                raise ValueError("A goal-rooted thread cannot be a split parent")
            if item.lineage_kind == "merge" and item.state == "merged":
                raise ValueError("A merge thread cannot be merged into another merge")
            if item.lineage_kind == "split" and item.state == "split":
                raise ValueError("A split child cannot itself be split")
            if item.state == "resolved" and item.terminal_outcome not in {"completed", "mixed"}:
                raise ValueError("Resolved threads require a completed or mixed outcome")
            if item.state == "failed" and item.terminal_outcome != "failed":
                raise ValueError("Failed threads require a failed outcome")
            if item.state == "abandoned" and item.terminal_outcome != "abandoned":
                raise ValueError("Abandoned threads require an abandoned outcome")
            if item.state not in terminal and item.terminal_outcome is not None:
                raise ValueError("Only terminal story threads may retain a terminal outcome")
            if item.state in {"merged", "split"} and item.terminal_outcome is not None:
                raise ValueError("Superseded lineage parents cannot retain a terminal outcome")
            if (item.created_turn > item.updated_turn or item.updated_turn > self.turn_index
                    or item.last_progress_turn > item.updated_turn):
                raise ValueError("Story-thread revision is outside the WorldState timeline")
            parents = [by_id.get(parent_id) for parent_id in item.parent_thread_ids]
            if any(parent is None or item.id not in parent.child_thread_ids for parent in parents):
                raise ValueError("Story-thread parent/child references must be reciprocal")
            children = [by_id.get(child_id) for child_id in item.child_thread_ids]
            if any(child is None or item.id not in child.parent_thread_ids for child in children):
                raise ValueError("Story-thread child/parent references must be reciprocal")
            if item.lineage_kind == "merge":
                parent_keys = []
                for parent in parents:
                    parent_goal_keys = [(goal.character_id, goal.goal_id) for goal in parent.goal_keys]
                    if (parent.lineage_kind not in {"goal", "split"} or len(parent_goal_keys) != 1
                            or parent.state != "merged" or parent.child_thread_ids != [item.id]
                            or parent.updated_turn != item.created_turn):
                        raise ValueError("Merge parents must be distinct one-goal leaves superseded by this merge")
                    parent_keys.extend(parent_goal_keys)
                if len(set(parent_keys)) != 2 or set(parent_keys) != set(goals):
                    raise ValueError("Merge goal identities must equal the exact union of its parents")
            elif item.lineage_kind == "split":
                parent = parents[0]
                parent_keys = [(goal.character_id, goal.goal_id) for goal in parent.goal_keys]
                # Validate the merge parent's complete sibling set, not this split leaf's children.
                children = [by_id.get(child_id) for child_id in parent.child_thread_ids]
                if any(child is None for child in children):
                    raise ValueError("Split parent references an unknown child")
                child_keys = [
                    (child.goal_keys[0].character_id, child.goal_keys[0].goal_id)
                    for child in children if child.lineage_kind == "split" and len(child.goal_keys) == 1
                ]
                if (parent.lineage_kind != "merge" or parent.state != "split"
                        or goals[0] not in parent_keys or len(children) != 2
                        or len(child_keys) != 2 or set(child_keys) != set(parent_keys)
                        or any(child.created_turn != parent.updated_turn for child in children)):
                    raise ValueError("Split children must partition the exact persisted merge parent goals")

        visiting: set[str] = set()
        visited: set[str] = set()
        def visit(thread_id: str) -> None:
            if thread_id in visiting:
                raise ValueError("Story-thread lineage cannot contain cycles")
            if thread_id in visited:
                return
            visiting.add(thread_id)
            for child_id in by_id[thread_id].child_thread_ids:
                visit(child_id)
            visiting.remove(thread_id)
            visited.add(thread_id)
        for thread_id in ids:
            visit(thread_id)
        return self


class StateDelta(BaseModel):
    time_advance_minutes: int = Field(default=15, ge=0, le=720)
    world_time: str | None = Field(default=None, max_length=120)  # legacy compatibility
    current_location_id: str | None = None
    explored_location_ids: list[str] = Field(default_factory=list, max_length=8)
    events: list[WorldEventProposal] = Field(default_factory=list, max_length=8)
    npc_interactions: list[NPCInteractionProposal] = Field(default_factory=list, max_length=4)
    npc_memories: list[NPCMemoryProposal] = Field(default_factory=list, max_length=8)
    npc_goal_updates: list[NPCGoalUpdateProposal] = Field(default_factory=list, max_length=8)
    npc_plan_status_updates: list[NPCPlanStatusUpdateProposal] = Field(default_factory=list, max_length=4)
    npc_plan_creations: list[NPCPlanProposal] = Field(default_factory=list, max_length=4)
    npc_actions: list[NPCActionProposal] = Field(default_factory=list, max_length=4)
    faction_actions: list[FactionActionProposal] = Field(default_factory=list, max_length=4)
    task_updates: list[WorldTaskProposal] = Field(default_factory=list, max_length=8)
    relationship_changes: list[RelationshipChange] = Field(default_factory=list, max_length=8)
    npc_relationship_changes: list[NPCRelationshipChangeProposal] = Field(default_factory=list, max_length=8)
    inventory_additions: list[InventoryAddition] = Field(default_factory=list, max_length=8)
    inventory_removals: list[str | InventoryRemoval] = Field(default_factory=list, max_length=8)
    flags_set: list[WorldFlagUpdate] = Field(default_factory=list, max_length=8)
    flags_remove: list[str | WorldFlagRemoval] = Field(default_factory=list, max_length=8)
    rule_actions: list[RuleActionProposal] = Field(default_factory=list, max_length=1)


class StoryDirectorOutput(BaseModel):
    turn: StoryTurn
    state_delta: StateDelta = Field(default_factory=StateDelta)


class SourceExcerpt(BaseModel):
    chapter_title: str = Field(default="正文", max_length=120)
    chunk_index: int = Field(ge=0)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    content: str = Field(min_length=1, max_length=1_400)


class SourceIndexSummary(BaseModel):
    source_name: str = Field(max_length=240)
    character_count: int = Field(ge=0)
    chapter_count: int = Field(ge=0)
    chunk_count: int = Field(ge=0)
    indexed_at: str


DirectorPreference = Literal["no_intervention"]
DirectorStyle = Literal["natural_simulation", "daily_life", "balanced", "epic", "high_pressure"]


class StructuredActionSelection(BaseModel):
    """A server-recomputed option reference, not a model action or permission."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    action_id: StrictStr = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    revision: StrictInt = Field(ge=0)
    option_id: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")


class StructuredActionTarget(BaseModel):
    """Read-only disclosure of the already authorized fixed counterpart."""
    character_id: str
    name: str


class StructuredFactionActionTarget(BaseModel):
    """Additive fixed faction target; legacy character shape is unchanged."""
    kind: Literal["faction"] = "faction"
    faction_id: str
    name: str


class StructuredActionOption(BaseModel):
    selection: StructuredActionSelection
    label: str
    minutes: int
    target: StructuredActionTarget | StructuredFactionActionTarget | None = None
    minutes_are_limit: Literal[True] | None = None


class ActionOptionsRequest(BaseModel):
    world: WorldDefinition
    world_state: WorldState = Field(default_factory=WorldState)


class ActionOptionsResponse(BaseModel):
    next_page: int | None = None
    revision: int
    options: list[StructuredActionOption] = Field(max_length=18)
    cohort_promotions: list[StructuredActionOption] = Field(default_factory=list, max_length=1)


class PlayerIntentInput(BaseModel):
    # Exactly one input mode. The empty default is only for an ID-only choice.
    player_action: str = Field(default="", max_length=8192)
    structured_action: StructuredActionSelection | None = None
    director_style: DirectorStyle = "balanced"

    @model_validator(mode="after")
    def validate_intent_input(self):
        if len(self.player_action) > 180 and not self.player_action.strip().startswith("机制 配置 "):
            raise ValueError("ordinary player action exceeds 180 characters")
        if self.structured_action is None:
            if not self.player_action:
                raise ValueError("player_action required")
        elif self.player_action != "":
            raise ValueError("structured_action and player_action are mutually exclusive")
        return self


class GameTurnRequest(PlayerIntentInput):
    # Server-attached read-only presentation history. Not an HTTP input,
    # serialized state, model-controlled evidence, or source of new knowledge.
    _accepted_scene_history: tuple[dict[str, Any], ...] = PrivateAttr(default_factory=tuple)
    # Server-only read projection computed on the canonical world before a
    # director-specific rule definition is hidden. Never execution authority.
    _director_preflight_ids: frozenset[str] | None = PrivateAttr(default=None)
    # Server-owned option scope; never accepted from HTTP or model output.
    _action_scope: tuple[Any, ...] | None = PrivateAttr(default=None)
    world: WorldDefinition
    world_state: WorldState = Field(default_factory=WorldState)
    source_context: list[SourceExcerpt] = Field(default_factory=list, max_length=3)
    history: list[str] = Field(default_factory=list)
    # Explicit per-request player opt-in; absent/null means unknown.
    director_preference: DirectorPreference | None = None


class NplWaitObservation(NplProgramWaitBoundaryRecord):
    """Response-only view of a detached wait; not an accepted effect or resume token."""

    resumable: Literal[False] = False


class NplCompositionObservation(BaseModel):
    """One attempted active root in the actual turn; not world state."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    program_id: StrictStr
    status: Literal["accepted", "waiting", "blocked", "no_op"]
    boundary: NplWaitObservation | None = None

    @model_validator(mode="after")
    def waiting_has_boundary(self):
        if (self.status == "waiting") != (self.boundary is not None):
            raise ValueError("Only a waiting composition has a wait boundary")
        if self.boundary is not None and self.boundary.root_program_id != self.program_id:
            raise ValueError("Wait boundary root identity must match the active composition")
        return self


class GameTurnResponse(BaseModel):
    turn: StoryTurn
    world_state: WorldState = Field(default_factory=WorldState)
    state_warnings: list[str] = Field(default_factory=list)
    model: str
    cache: CacheMetrics
    # Read-only URE2-U11 proposal; it does not authorize or execute a world action.
    recipe_proposal: dict[str, Any] | None = None
    # Separate F4 accounting for a read-only preview; not world state authority.
    recipe_usage: dict[str, Any] | None = None
    # Observations of reviewed N08 attempts, never input authority or saved cursors.
    npl_composition_observations: list[NplCompositionObservation] = Field(default_factory=list, max_length=8)
    disposition: Literal["execute", "display", "interact", "preview", "confirm",
                         "need_input", "reject", "unresolved", "unavailable"] = "display"
    reason_code: str | None = None
    execution_status: Literal["accepted", "read_only", "preview", "not_executed", "rejected"] = "accepted"
    provider_attempted: bool = False
    recognized_action: str | None = None
    required_arguments: list[str] = Field(default_factory=list, max_length=24)
    # A read-only suggestion using the existing F8 snapshot/scope identity.
    confirmation_option: StructuredActionOption | None = None


class SessionCreateRequest(BaseModel):
    world: WorldDefinition
    opening_turn: StoryTurn
    title: str | None = None
    source_text: str = Field(default="", max_length=2_000_000)
    source_name: str = Field(default="", max_length=240)


class SessionCreateResponse(BaseModel):
    session_id: str
    world_id: str
    created_at: str
    world_state: WorldState = Field(default_factory=WorldState)
    source_index: SourceIndexSummary | None = None


class SessionSummary(BaseModel):
    session_id: str
    world_id: str
    title: str
    world_title: str
    turn_count: int
    created_at: str
    updated_at: str


class SessionListResponse(BaseModel):
    sessions: list[SessionSummary] = Field(default_factory=list)


class SessionDetail(BaseModel):
    session_id: str
    world_id: str
    title: str
    world: WorldDefinition
    world_state: WorldState = Field(default_factory=WorldState)
    source_index: SourceIndexSummary | None = None
    current_turn: StoryTurn
    history: list[str] = Field(default_factory=list)
    turn_count: int
    created_at: str
    updated_at: str


class SessionTurnRequest(PlayerIntentInput):
    director_preference: DirectorPreference | None = None
    request_id: str | None = Field(
        default=None, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"
    )
    # Optional for existing clients; the shipped UI supplies this for saved turns.
    expected_view_revision: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def require_structured_identity(self):
        if self.structured_action is not None and self.request_id is None:
            raise ValueError("structured saved action requires request_id")
        return self


class SessionTurnResponse(GameTurnResponse):
    session_id: str
    turn_index: int
    rewind_history: list[str] | None = None
    view_revision: str | None = Field(default=None, exclude=True)


class SessionDeleteResponse(BaseModel):
    deleted: bool


class ProviderSettingsRequest(BaseModel):
    base_url: str = Field(min_length=1, max_length=512)
    model: str = Field(min_length=1, max_length=240)
    chat_completions_path: str = Field(default="/chat/completions", max_length=256)
    api_key: SecretStr | None = None


class ProviderSettingsResponse(BaseModel):
    base_url: str = ""
    model: str = ""
    chat_completions_path: str = "/chat/completions"
    api_key_configured: bool = False
    configured: bool = False


class ProviderTestResponse(BaseModel):
    ok: bool
    model: str
    message: str
    cache: CacheMetrics


class JevSettingsRequest(BaseModel):
    enabled: bool = False
    model: Literal["typesafe/jev", "typesafe/jev-1.14.0"] = "typesafe/jev"
    api_key: SecretStr | None = None


class JevSettingsResponse(BaseModel):
    enabled: bool = False
    model: str = "typesafe/jev"
    api_key_configured: bool = False
    api_key_source: Literal["dedicated", "shared_command_code", "missing"] = "missing"
    configured: bool = False
    endpoint: str = "https://api.commandcode.ai/provider/v1/systemone"


class JevTestResponse(BaseModel):
    ok: bool
    model: str
    message: str
    input_tokens: int = 0
    output_tokens: int = 0



class ModelPriceSettings(BaseModel):
    input_usd_per_million: float | None = Field(default=None, ge=0, le=1_000_000)
    cached_input_usd_per_million: float | None = Field(default=None, ge=0, le=1_000_000)
    output_usd_per_million: float | None = Field(default=None, ge=0, le=1_000_000)


class BudgetSettingsRequest(BaseModel):
    enabled: bool = False
    session_budget_usd: float = Field(default=0, ge=0, le=10_000)
    max_primary_output_tokens: int = Field(default=1800, ge=256, le=8192)
    story_reserve_ratio: float = Field(default=0.2, ge=0, le=0.8)
    primary: ModelPriceSettings = Field(default_factory=ModelPriceSettings)
    jev: ModelPriceSettings = Field(default_factory=ModelPriceSettings)


class BudgetSettingsResponse(BudgetSettingsRequest):
    primary_pricing_complete: bool = False
    jev_pricing_complete: bool = False
