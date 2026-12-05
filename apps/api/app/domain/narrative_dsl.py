"""NPL2 N06: data-only V2 narrative AST. V1 remains in narrative_program.py.

Flat, bounded node tables avoid recursive input parsing and unbounded expansion.
References are names of reviewed capabilities, never executable expressions.
N07 owns condition evaluation; N08 owns atomic composition execution.
"""
from typing import Annotated, Literal
from pydantic import Field, StrictInt, StrictStr
from app.domain.entities import DomainModel, EntityRef

ID = Annotated[StrictStr, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")]
EventID = Annotated[StrictStr, Field(min_length=1, max_length=96)]
Digest = Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]
MAX_NODES = 32
MAX_CONDITIONS = 32
MAX_DEPTH = 8
MAX_EXPANSION = 128


class CapabilityRef(DomainModel):
    family: Literal["resource","entity","social","information","environment",
                    "opportunity_task","constraint","scheduling"]
    operation: ID
    version: StrictInt = Field(ge=1, le=5)
    # Exactly one of an entity definition and an ordinary reviewed rule.
    definition: EntityRef | None = None
    rule_id: ID | None = None
    target: EntityRef | None = None
    paired_opening_id: ID | None = None


class Effect(DomainModel):
    kind: Literal["effect"]
    id: ID
    capability: CapabilityRef


class Sequence(DomainModel):
    kind: Literal["sequence"]
    id: ID
    children: list[ID] = Field(min_length=1, max_length=8)


class Parallel(DomainModel):
    kind: Literal["parallel"]
    id: ID
    required: list[ID] = Field(min_length=2, max_length=8)
    optional: list[ID] = Field(default_factory=list, max_length=8)


class Branch(DomainModel):
    kind: Literal["branch"]
    id: ID
    condition: ID
    then: ID
    otherwise: ID | None = None


class Delay(DomainModel):
    kind: Literal["delay"]
    id: ID
    minutes: StrictInt = Field(ge=1, le=10080)
    child: ID


class Repeat(DomainModel):
    kind: Literal["repeat"]
    id: ID
    maximum: StrictInt = Field(ge=1, le=8)
    interval_minutes: StrictInt = Field(ge=1, le=1440)
    stop_when: ID
    child: ID


class Nested(DomainModel):
    kind: Literal["nested"]
    id: ID
    program_id: ID
    version: StrictInt = Field(ge=2, le=2)
    dependency_digest: Digest


Node = Annotated[Effect | Sequence | Parallel | Branch | Delay | Repeat | Nested,
                 Field(discriminator="kind")]


class Numeric(DomainModel):
    kind: Literal["numeric"]
    id: ID
    owner: EntityRef
    attribute: ID
    unit: StrictStr = Field(min_length=1, max_length=48)
    comparison: Literal["eq","ne","lt","le","gt","ge"]
    value: StrictInt = Field(ge=-1000000000, le=1000000000)


class GameTime(DomainModel):
    kind: Literal["game_time"]
    id: ID
    comparison: Literal["lt","le","gt","ge"]
    minute: StrictInt = Field(ge=0, le=52560000)


class EntityCondition(DomainModel):
    kind: Literal["entity"]
    id: ID
    entity: EntityRef
    predicate: Literal["exists","available","at_location"]
    location: EntityRef | None = None


class Social(DomainModel):
    kind: Literal["social"]
    id: ID
    actor: EntityRef
    target: EntityRef
    predicate: Literal["member","representative","familiarity_at_least"]
    threshold: StrictInt | None = Field(default=None, ge=0, le=100)


class Knowledge(DomainModel):
    kind: Literal["knowledge"]
    id: ID
    actor: EntityRef
    event_id: EventID


class Environment(DomainModel):
    kind: Literal["environment"]
    id: ID
    location: EntityRef
    predicate: Literal["entry_available","rule_available"]
    rule_id: ID | None = None


class Objective(DomainModel):
    kind: Literal["objective"]
    id: ID
    owner: EntityRef
    goal_id: ID | None = None
    task_id: EventID | None = None
    status: Literal["active","suspended","completed","failed","abandoned",
                    "open","in_progress","blocked","cancelled"]


class Causal(DomainModel):
    kind: Literal["causal"]
    id: ID
    event_id: EventID


class All(DomainModel):
    kind: Literal["and"]
    id: ID
    children: list[ID] = Field(min_length=2, max_length=8)


class AnyOf(DomainModel):
    kind: Literal["or"]
    id: ID
    children: list[ID] = Field(min_length=2, max_length=8)


class Not(DomainModel):
    kind: Literal["not"]
    id: ID
    child: ID


Condition = Annotated[Numeric | GameTime | EntityCondition | Social | Knowledge |
                      Environment | Objective | Causal | All | AnyOf | Not,
                      Field(discriminator="kind")]


class ProgramBudget(DomainModel):
    effects: StrictInt = Field(ge=1, le=MAX_EXPANSION)
    horizon_minutes: StrictInt = Field(ge=1, le=10080)


class ProgramThreadGoalRef(DomainModel):
    """Explicit reviewed association to one F7 goal-rooted story thread."""

    character_id: ID
    goal_id: ID


class ProgramDefinition(DomainModel):
    schema_version: StrictInt = Field(ge=2, le=2)
    program_id: ID
    root: ID
    nodes: list[Node] = Field(min_length=1, max_length=MAX_NODES)
    conditions: list[Condition] = Field(default_factory=list, max_length=MAX_CONDITIONS)
    trigger: ID | None = None
    stop_when: ID | None = None
    # N09 only persists a process when its reviewed F7 goal/thread owner is explicit.
    thread_goal: ProgramThreadGoalRef | None = None
    scope: list[EntityRef] = Field(min_length=1, max_length=16)
    audience: list[EntityRef] = Field(min_length=1, max_length=16)
    budget: ProgramBudget
    provenance: StrictStr = Field(min_length=1, max_length=240)
    # Opt-in is part of reviewed mechanics. None preserves legacy V2 fingerprints.
    execution_mode: Literal["atomic_stage"] | None = None


def parse_program(raw):
    """Version discriminator never coerces bool, string, float or future versions."""
    from app.domain.narrative_program import NarrativeProgram
    if not isinstance(raw, dict) or type(raw.get("schema_version")) is not int:
        raise ValueError("explicit integer narrative version required")
    if raw["schema_version"] == 1:
        return NarrativeProgram.model_validate(raw)
    if raw["schema_version"] == 2:
        return ProgramDefinition.model_validate(raw)
    raise ValueError("unsupported narrative version")
