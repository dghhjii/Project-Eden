from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable

from pydantic import ConfigDict, Field, StrictInt, StrictStr, computed_field, model_validator

from app.domain.actions import ActionProposal, ActionRequest
from app.domain.entities import DomainModel, EntityRef
from app.schemas import WorldDefinition, WorldState


class ActionPreconditionIssue(DomainModel):
    """Stable, serializable description of one failed action precondition."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    code: StrictStr = Field(min_length=1, max_length=80)
    field: StrictStr = Field(min_length=1, max_length=128)
    subject_ref: EntityRef | None = None
    message: StrictStr = Field(min_length=1, max_length=240)


class ActionPreconditionResult(DomainModel):
    """Precondition outcome; validity is derived exclusively from its issues."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    action_id: StrictStr = Field(min_length=1, max_length=96)
    proposal_id: StrictStr = Field(min_length=1, max_length=96)
    issues: list[ActionPreconditionIssue] = Field(default_factory=list, max_length=128)

    @model_validator(mode="before")
    @classmethod
    def discard_serialized_computed_fields(cls, value):
        # Computed fields are emitted for observability, but must be re-derived
        # from issues when a serialized result is validated again.
        if isinstance(value, dict):
            value = dict(value)
            value.pop("is_valid", None)
            value.pop("ready", None)
        return value

    @computed_field
    @property
    def is_valid(self) -> bool:
        return not self.issues

    @computed_field
    @property
    def ready(self) -> bool:
        return self.is_valid


class ActionExecutionResult(DomainModel):
    """Non-persistent result of one typed handler operating on a private snapshot.

    "accepted" means the handler applied the action to "candidate_state" only.
    It is not a committed or authoritative WorldState. "blocked" must leave the
    candidate snapshot unchanged and consume neither time nor effects. Handlers
    must deep-copy the supplied context state and must never mutate it in place.
    """

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    action_id: StrictStr = Field(min_length=1, max_length=96)
    proposal_id: StrictStr = Field(min_length=1, max_length=96)
    precondition_result: ActionPreconditionResult
    status: Literal["accepted", "blocked"]
    outcome: Literal["success", "partial", "failure"] | None = None
    reason_code: StrictStr | None = Field(default=None, min_length=1, max_length=80)
    warnings: tuple[StrictStr, ...] = Field(default_factory=tuple, max_length=32)
    consumed_minutes: StrictInt = Field(default=0, ge=0)
    candidate_state: WorldState
    # Invocation-local proof only. Existing wire/state/save serialization is unchanged.
    objective_replay_commitment: StrictStr | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$", exclude=True)

    graded_receipt: object | None = Field(default=None, exclude=True)
    contest_receipt: object | None = Field(default=None, exclude=True)
    # U10 composition aggregate receipt: a distinct settlement authority, never
    # combined with the standalone graded/contest receipts on one action.
    composition_receipt: object | None = Field(default=None, exclude=True)
    # U07 V2: invocation-local production witness, distinct from composition.
    # F3 independently recomputes the exact solver result before committing.
    production_receipt: object | None = Field(default=None, exclude=True)

    @model_validator(mode="after")
    def validate_execution_result(self) -> ActionExecutionResult:
        if self.precondition_result.action_id != self.action_id:
            raise ValueError("precondition result action_id does not match execution result")
        if self.precondition_result.proposal_id != self.proposal_id:
            raise ValueError("precondition result proposal_id does not match execution result")

        if self.status == "accepted" and not self.precondition_result.is_valid:
            raise ValueError("an action with failed preconditions cannot be accepted")

        authorities = [a for a in (self.graded_receipt, self.contest_receipt,
                                   self.composition_receipt, self.production_receipt) if a is not None]
        if self.production_receipt is not None:
            from app.services.ure_production_batches import ProductionResult

            if type(self.production_receipt) is not ProductionResult:
                raise ValueError("typed production receipt required")
            if len(authorities) != 1 or self.objective_replay_commitment is not None:
                raise ValueError("multiple settlement authorities")
        if self.outcome == "partial" and not authorities:
            raise ValueError("partial outcome requires an exact objective receipt")
        if self.contest_receipt is not None and (
                self.graded_receipt is not None or self.composition_receipt is not None
                or self.objective_replay_commitment is not None):
            raise ValueError("multiple settlement authorities")
        if self.composition_receipt is not None and (
                self.graded_receipt is not None
                or self.objective_replay_commitment is not None):
            raise ValueError("multiple settlement authorities")
        if self.status == "blocked":
            if (self.objective_replay_commitment is not None or self.graded_receipt is not None
                    or self.contest_receipt is not None or self.composition_receipt is not None
                    or self.production_receipt is not None):
                raise ValueError("a blocked action cannot carry an objective replay receipt")
            if self.consumed_minutes != 0:
                raise ValueError("a blocked action cannot consume time")
            if self.outcome is not None:
                raise ValueError("a blocked action cannot have a success or failure outcome")
            if self.reason_code is None:
                raise ValueError("a blocked action requires a stable reason_code")

        return self


@runtime_checkable
class ActionExecutionContext(Protocol):
    """Read-only view of the trusted world and current state supplied to handlers."""

    @property
    def world(self) -> WorldDefinition: ...

    @property
    def state(self) -> WorldState: ...


@runtime_checkable
class ActionHandler(Protocol):
    """Minimal structural contract shared by all typed action handlers.

    Implementations receive already-correlated requests and precondition results.
    They must not access SQLite or model providers, and must return a private
    candidate-state snapshot rather than mutating "context.state".
    """

    def handle(
        self,
        context: ActionExecutionContext,
        request: ActionRequest,
        proposal: ActionProposal,
        precondition_result: ActionPreconditionResult,
    ) -> ActionExecutionResult: ...
