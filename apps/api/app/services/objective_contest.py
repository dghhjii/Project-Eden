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

    @property
    def directed_points(self) -> int:
        return min(self.cohort_count, self.participation_cap) * self.points_per_round * self.compatibility_bp // BASIS_POINTS


class ObjectiveContestSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    formula_version: Literal[1] = 1
    profile_version: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    target_character_id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    score_attribute: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    credit_attribute: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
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
        return self

    @property
    def target_key(self) -> str:
        return f"character:{self.target_character_id}"


@dataclass(frozen=True)
class ContestCounters:
    score: int
    credits: int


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
        return (
            f"【URE Contest-v1/{self.spec.profile_version}；{source}；目标={self.spec.objective_points}；"
            f"双方每轮积分={self.spec.actor.directed_points}/{self.spec.target.directed_points}；"
            f"积分={self.actor_before.score}→{self.actor_after.score}/"
            f"{self.target_before.score}→{self.target_after.score}；"
            f"专用额度={self.actor_before.credits}→{self.actor_after.credits}/"
            f"{self.target_before.credits}→{self.target_after.credits}；"
            f"轮次={self.rounds}/{self.spec.round_budget}；{self.outcome}】"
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
    a, b = actor, target
    rounds = 0
    outcome = "ongoing"
    if a.score == goal or b.score == goal:
        outcome = "already_terminal"
    else:
        for _ in range(spec.round_budget):
            da = spec.actor.directed_points if a.credits >= spec.actor.credit_cost else 0
            db = spec.target.directed_points if b.credits >= spec.target.credit_cost else 0
            if da == db == 0:
                outcome = "stalemate"
                break
            a, b = (
                ContestCounters(min(goal, a.score + da), a.credits - spec.actor.credit_cost if da else a.credits),
                ContestCounters(min(goal, b.score + db), b.credits - spec.target.credit_cost if db else b.credits),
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
            if ((not spec.actor.directed_points or a.credits < spec.actor.credit_cost)
                    and (not spec.target.directed_points or b.credits < spec.target.credit_cost)):
                outcome = "stalemate"
    return ContestResult(spec, actor, target, a, b, rounds, outcome)
