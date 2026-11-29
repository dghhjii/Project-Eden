from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, SecretStr


SourceKind = Literal["source_fact", "inference", "creative_addition"]


class Provenance(BaseModel):
    source_kind: SourceKind = "creative_addition"
    source_excerpt: str = Field(default="", max_length=360)
    note: str = Field(default="", max_length=500)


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
    provenance: Provenance = Field(default_factory=Provenance)


class WorldFaction(BaseModel):
    id: str = ""
    name: str
    goal: str
    leader: str = ""
    methods: str = ""
    resources: list[str] = Field(default_factory=list)
    relations: list[str] = Field(default_factory=list)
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
    conflicts: list[WorldConflict] = Field(default_factory=list)
    story_hooks: list[StoryHook] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)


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
    choices: list[Choice] = Field(default_factory=list)
    # Default keeps saves created before World Bible support readable.
    world_bible: WorldBible = Field(default_factory=WorldBible)


class StoryTurn(BaseModel):
    chapter: str
    narration: str
    speaker_name: str
    speaker_role: str
    dialogue: str
    choices: list[Choice] = Field(default_factory=list)


class CacheMetrics(BaseModel):
    input_tokens: int = 0
    cached_input_tokens: int = 0
    cache_hit_ratio: float = 0.0


class WorldCompileRequest(BaseModel):
    prompt: str = Field(default="", max_length=6_000)
    source_text: str = Field(default="", max_length=2_000_000)
    source_name: str = Field(default="", max_length=240)


class WorldCompileResponse(BaseModel):
    world: WorldDefinition
    model: str
    cache: CacheMetrics


class GameTurnRequest(BaseModel):
    world: WorldDefinition
    history: list[str] = Field(default_factory=list)
    player_action: str = Field(min_length=1, max_length=180)


class GameTurnResponse(BaseModel):
    turn: StoryTurn
    model: str
    cache: CacheMetrics


class SessionCreateRequest(BaseModel):
    world: WorldDefinition
    opening_turn: StoryTurn
    title: str | None = None


class SessionCreateResponse(BaseModel):
    session_id: str
    world_id: str
    created_at: str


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
    current_turn: StoryTurn
    history: list[str] = Field(default_factory=list)
    turn_count: int
    created_at: str
    updated_at: str


class SessionTurnRequest(BaseModel):
    player_action: str = Field(min_length=1, max_length=180)


class SessionTurnResponse(GameTurnResponse):
    session_id: str
    turn_index: int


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
