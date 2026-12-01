"""F5-F: review candidates, not a contradiction detector or canon editor.

A model may propose an opposed pair and explicit uncertainty questions. Each
side carries its own F5-E receipt; neither literal evidence nor the model's
direction establishes semantic support, identity, or an actual contradiction.
Legacy story conflicts and free-text questions retain their existing meanings.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.schemas import Provenance, SourceKind, WorldDefinition
from app.services.compilation_source import CompilationSourceInput
from app.services.source_evidence import ProvenanceBinding, RecordPath, classify_provenance

MAX_CONFLICT_CANDIDATES = 16
MAX_UNCERTAINTY_CANDIDATES = 20
ReviewStatus = Literal["not_reported", "invalid", "reported"]
Direction = Literal["affirm", "deny"]
Reason = Literal["explicit_unknown", "insufficient_evidence", "needs_review"]


class _StrictProposal(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class _ProvenanceProposal(_StrictProposal):
    source_kind: SourceKind
    source_excerpt: str = Field(default="", max_length=360)
    note: str = Field(default="", max_length=500)
    # Keep malformed/null evidence explicit, so F5-E never rescues it by search.
    evidence: Any = None


class _SideProposal(_StrictProposal):
    direction: Direction
    proposition: str = Field(min_length=1, max_length=400)
    provenance: _ProvenanceProposal

    @model_validator(mode="after")
    def nonblank(self):
        if not self.proposition.strip():
            raise ValueError("blank proposition")
        return self


class _ConflictProposal(_StrictProposal):
    question: str = Field(min_length=1, max_length=240)
    sides: list[_SideProposal] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def opposed_directions(self):
        if not self.question.strip() or {side.direction for side in self.sides} != {"affirm", "deny"}:
            raise ValueError("requires a question and two proposed opposite directions")
        if self.sides[0].proposition.strip() == self.sides[1].proposition.strip():
            raise ValueError("identical propositions are not a proposed opposed pair")
        return self


class _UnknownProposal(_StrictProposal):
    question: str = Field(min_length=1, max_length=240)
    reason: Reason
    provenance: _ProvenanceProposal

    @model_validator(mode="after")
    def nonblank(self):
        if not self.question.strip():
            raise ValueError("blank question")
        return self


class _ReviewProposal(_StrictProposal):
    schema_version: Literal[1]
    conflicts: list[_ConflictProposal] = Field(max_length=MAX_CONFLICT_CANDIDATES)
    unknowns: list[_UnknownProposal] = Field(max_length=MAX_UNCERTAINTY_CANDIDATES)

    @model_validator(mode="before")
    @classmethod
    def strict_version(cls, value):
        if isinstance(value, dict) and type(value.get("schema_version")) is not int:
            raise ValueError("schema_version must be an integer")
        return value


@dataclass(frozen=True)
class ReviewSide:
    direction: Direction
    proposition: str
    provenance: ProvenanceBinding
    note: str


@dataclass(frozen=True)
class ConflictCandidate:
    question: str
    sides: tuple[ReviewSide, ReviewSide]
    status: Literal["unresolved"] = "unresolved"
    opposition: Literal["model_proposed_not_verified"] = "model_proposed_not_verified"


@dataclass(frozen=True)
class UncertaintyCandidate:
    question: str
    declared_reason: Reason
    reason: Reason
    provenance: ProvenanceBinding
    note: str
    status: Literal["unresolved"] = "unresolved"


@dataclass(frozen=True)
class WorldReviewCandidates:
    report_status: ReviewStatus
    input_coverage: Literal["empty", "whole_source", "sampled"]
    input_gap: Literal["no_source", "partial_source", "none"]
    conflicts: tuple[ConflictCandidate, ...] = ()
    unknowns: tuple[UncertaintyCandidate, ...] = ()
    # These describe the legacy draft, not the novel or extraction completeness.
    legacy_story_conflict_count: int = 0
    legacy_question_count: int = 0
    empty_draft_sections: tuple[str, ...] = ()


def take_review_proposal(world_payload: dict) -> tuple[bool, object]:
    """Strip only the optional transient report before the old schema sees it."""
    if not isinstance(world_payload, dict):
        return False, None
    bible = world_payload.get("world_bible")
    if not isinstance(bible, dict) or "review_candidates" not in bible:
        return False, None
    return True, bible.pop("review_candidates")


def _classify(raw: _ProvenanceProposal, source: CompilationSourceInput, path: RecordPath):
    provenance = Provenance(source_kind=raw.source_kind, source_excerpt=raw.source_excerpt,
                            note=raw.note)
    binding = classify_provenance(
        provenance, source, path, explicit="evidence" in raw.model_fields_set,
        proposal=raw.evidence)
    return binding, provenance.note


def build_world_review_candidates(
    source: CompilationSourceInput, draft: WorldDefinition | None,
    *, reported: bool = False, raw: object = None,
) -> WorldReviewCandidates:
    """Bound optional report; invalid reports never change the playable draft.

    No search of omitted input, extraction/group completeness inference, or
    auto-resolution. Backend coverage is separate from the model's questions.
    Draft counts refer to pre-normalization fields; fallback has no model draft.
    """
    bible = draft.world_bible if draft is not None else None
    metadata = dict(
        input_coverage=source.coverage,
        input_gap={"empty": "no_source", "sampled": "partial_source", "whole_source": "none"}[source.coverage],
        legacy_story_conflict_count=len(bible.conflicts) if bible is not None else 0,
        legacy_question_count=len(bible.unresolved_questions) if bible is not None else 0,
        empty_draft_sections=tuple(
            key for key in ("rules", "history", "factions", "conflicts")
            if bible is not None and not getattr(bible, key)),
    )
    if not reported:
        return WorldReviewCandidates("not_reported", **metadata)
    try:
        proposal = _ReviewProposal.model_validate(raw)
    except ValidationError:
        return WorldReviewCandidates("invalid", **metadata)

    conflicts = []
    unknowns = []
    base = ("world_bible", "review_candidates")
    for index, item in enumerate(proposal.conflicts):
        sides = []
        for ordinal, side in enumerate(item.sides):
            binding, note = _classify(side.provenance, source,
                                      (*base, "conflicts", index, "sides", ordinal))
            sides.append(ReviewSide(side.direction, side.proposition, binding, note))
        conflicts.append(ConflictCandidate(item.question, (sides[0], sides[1])))
    for index, item in enumerate(proposal.unknowns):
        binding, note = _classify(item.provenance, source, (*base, "unknowns", index))
        reason = item.reason
        # "Explicit unknown" is still only a model allegation. Without a
        # source-fact literal receipt it cannot even qualify as that candidate.
        if reason == "explicit_unknown" and (
            binding.classified_kind != "source_fact" or binding.occurrence is None
        ):
            reason = "insufficient_evidence"
        unknowns.append(UncertaintyCandidate(item.question, item.reason, reason, binding, note))
    return WorldReviewCandidates("reported", conflicts=tuple(conflicts),
                                 unknowns=tuple(unknowns), **metadata)
