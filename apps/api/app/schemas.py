from pydantic import BaseModel, Field


class Choice(BaseModel):
    id: str
    label: str
    intent: str = "neutral"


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
    prompt: str = ""
    source_text: str = ""
    source_name: str = ""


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
