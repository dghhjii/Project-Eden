"""URE-03: bounded, fictional score contests, not a combat simulator.

Two anonymous sides compete for an authored game-point objective. No personnel,
injuries, weapons, tactics, physical effects, NPC consent inference or scheduling.
Only public contest counters and contest-specific credits can be changed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from app.services.objective_resolution import BASIS_POINTS, MAX_CHECK_VALUE


class ContestSideSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    cohort_count: StrictInt = Field(ge=1, le=10000)
    participation_cap: StrictInt = Field(ge=0, le=10000)
    points_per_round: StrictInt = Field(ge=0, le=1000)
    compatibility_bp: StrictInt = Field(ge=0, le=10000)
    credit_cost: StrictInt = Field(ge=0, le=1000)
    readiness_debit_bp: StrictInt = Field(default=0, ge=0, le=BASIS_POINTS)

    @property
    def directed_points(self) -> int:
        return self.points_at_readiness(BASIS_POINTS)

    def points_at_readiness(self, readiness_bp: int) -> int:
        participation_bp = min(self.cohort_count * readiness_bp, self.participation_cap * BASIS_POINTS)
        return participation_bp * self.points_per_round * self.compatibility_bp // (BASIS_POINTS ** 2)


class ObjectiveContestSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    formula_version: Literal[1] = 1
    profile_version: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    target_character_id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    score_attribute: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    credit_attribute: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    readiness_attribute: str | None = Field(default=None, min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    objective_points: StrictInt = Field(gt=0, le=MAX_CHECK_VALUE)
    actor: ContestSideSpec
    target: ContestSideSpec
    round_budget: StrictInt = Field(gt=0, le=60)
    parameter_source: Literal["curated_default", "reviewed_setting"]
    source_note: str = Field(min_length=1, max_length=120)
    public_trace: StrictBool
    preauthorized_fixture: StrictBool

    @model_validator(mode="after")
    def validate_scope(self):
        if (self.score_attribute == self.credit_attribute or not self.public_trace
                or not self.preauthorized_fixture or not self.source_note.strip()):
            raise ValueError("contest requires distinct public counters and reviewed fixture permission")
        if self.readiness_attribute in {self.score_attribute, self.credit_attribute}:
            raise ValueError("contest readiness requires a distinct attribute")
        if self.readiness_attribute is None and (self.actor.readiness_debit_bp or self.target.readiness_debit_bp):
            raise ValueError("directed game-counter effect requires a readiness attribute")
        return self

    @property
    def counter_keys(self) -> tuple[str, ...]:
        return (self.score_attribute, self.credit_attribute, *(
            (self.readiness_attribute,) if self.readiness_attribute is not None else ()))

    @property
    def target_key(self) -> str:
        return f"character:{self.target_character_id}"


@dataclass(frozen=True)
class ContestCounters:
    score: int
    credits: int
    readiness_bp: int | None = None

    def attributes(self, spec: ObjectiveContestSpec) -> dict[str, int]:
        values = {spec.score_attribute: self.score, spec.credit_attribute: self.credits}
        if spec.readiness_attribute is not None:
            if self.readiness_bp is None:
                raise ValueError("missing contest readiness")
            values[spec.readiness_attribute] = self.readiness_bp
        return values


@dataclass(frozen=True)
class ContestResult:
    spec: ObjectiveContestSpec
    actor_before: ContestCounters
    target_before: ContestCounters
    actor_after: ContestCounters
    target_after: ContestCounters
    rounds: int
    outcome: Literal["actor_objective", "target_objective", "mutual_objective",
                     "stalemate", "ongoing", "already_terminal"]

    @property
    def executed(self) -> bool:
        return self.rounds > 0

    def public_summary(self) -> str:
        source = "设计默认" if self.spec.parameter_source == "curated_default" else "审核设定"
        readiness = (
            f"准备度={self.actor_before.readiness_bp}→{self.actor_after.readiness_bp}/"
            f"{self.target_before.readiness_bp}→{self.target_after.readiness_bp}bp；"
            if self.spec.readiness_attribute is not None else ""
        )
        return (
            f"【URE Contest-v1/{self.spec.profile_version}；{source}；目标={self.spec.objective_points}；"
            f"双方满准备度每轮潜在积分={self.spec.actor.directed_points}/{self.spec.target.directed_points}；"
            f"积分={self.actor_before.score}→{self.actor_after.score}/"
            f"{self.target_before.score}→{self.target_after.score}；"
            f"专用额度={self.actor_before.credits}→{self.actor_after.credits}/"
            f"{self.target_before.credits}→{self.target_after.credits}；"
            f"{readiness}轮次={self.rounds}/{self.spec.round_budget}；{self.outcome}】"
        )


def compute_contest(spec: ObjectiveContestSpec, actor: ContestCounters,
                    target: ContestCounters) -> ContestResult:
    """Simultaneous scoring from the same round snapshot; bounded, no random winner."""
    spec = ObjectiveContestSpec.model_validate(spec.model_dump())
    goal = spec.objective_points
    for side in (actor, target):
        if (type(side.score) is not int or not 0 <= side.score <= goal
                or type(side.credits) is not int or not 0 <= side.credits <= MAX_CHECK_VALUE):
            raise ValueError("invalid contest counters")
        if spec.readiness_attribute is None:
            if side.readiness_bp is not None:
                raise ValueError("unexpected readiness")
        elif type(side.readiness_bp) is not int or not 0 <= side.readiness_bp <= BASIS_POINTS:
            raise ValueError("invalid contest readiness")

    def available(side_spec: ContestSideSpec, counters: ContestCounters) -> int:
        readiness = BASIS_POINTS if counters.readiness_bp is None else counters.readiness_bp
        return side_spec.points_at_readiness(readiness) if counters.credits >= side_spec.credit_cost else 0

    def advance(counters: ContestCounters, side_spec: ContestSideSpec,
                own_points: int, other_points: int, other_spec: ContestSideSpec) -> ContestCounters:
        readiness = counters.readiness_bp
        if readiness is not None and other_points:
            readiness = max(0, readiness - other_spec.readiness_debit_bp)
        return ContestCounters(min(goal, counters.score + own_points),
                               counters.credits - side_spec.credit_cost if own_points else counters.credits,
                               readiness)

    a, b = actor, target
    rounds = 0
    outcome = "ongoing"
    if a.score == goal or b.score == goal:
        outcome = "already_terminal"
    else:
        for _ in range(spec.round_budget):
            da = available(spec.actor, a)
            db = available(spec.target, b)
            if da == db == 0:
                outcome = "stalemate"
                break
            a, b = (
                advance(a, spec.actor, da, db, spec.target),
                advance(b, spec.target, db, da, spec.actor),
            )
            rounds += 1
            if a.score == goal and b.score == goal:
                outcome = "mutual_objective"
                break
            if a.score == goal:
                outcome = "actor_objective"
                break
            if b.score == goal:
                outcome = "target_objective"
                break
        else:
            # Exhaustion at the last round is still a real stalemate, not a winner.
            if not available(spec.actor, a) and not available(spec.target, b):
                outcome = "stalemate"
    return ContestResult(spec, actor, target, a, b, rounds, outcome)
