"""F5-C: invocation-local extraction candidates bound to supplied source units.

This verifies literal occurrence coordinates, not entity identity, factual
meaning, relations, canon, or semantic completeness. No persistent schema.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.compilation_source import (
    CompilationSourceInput, MAX_EXTRACTION_UNITS,
)

MAX_CANDIDATES_PER_UNIT = 16
MAX_EXTRACTION_CANDIDATES = 128
MAX_MENTION_CHARACTERS = 160

EntityKind = Literal["character", "location", "faction", "event", "time", "relationship"]
InputCoverage = Literal["empty", "whole_source", "sampled"]
ReportCompleteness = Literal["no_source", "not_reported", "partial_reports", "all_units_reported"]


class EntityMentionCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    kind: EntityKind
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    mention: str = Field(min_length=1, max_length=MAX_MENTION_CHARACTERS)

    @model_validator(mode="after")
    def check_span(self):
        if self.char_end - self.char_start != len(self.mention) or not self.mention.strip():
            raise ValueError("invalid literal mention span")
        return self


class UnitExtractionReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    unit_index: int = Field(ge=0, lt=MAX_EXTRACTION_UNITS)
    section_index: int = Field(ge=0)
    unit_start: int = Field(ge=0)
    unit_end: int = Field(gt=0)
    candidates: list[EntityMentionCandidate] = Field(max_length=MAX_CANDIDATES_PER_UNIT)


class ExtractionProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    schema_version: Literal[1]
    reports: list[UnitExtractionReport] = Field(max_length=MAX_EXTRACTION_UNITS)

    @model_validator(mode="after")
    def check_capacity(self):
        if sum(len(report.candidates) for report in self.reports) > MAX_EXTRACTION_CANDIDATES:
            raise ValueError("too many extraction candidates")
        return self


@dataclass(frozen=True)
class BoundUnitCandidates:
    unit_index: int
    section_index: int
    unit_start: int
    unit_end: int
    candidates: tuple[EntityMentionCandidate, ...]


@dataclass(frozen=True)
class BoundExtraction:
    """Backend-derived reporting status; never a declaration of all entities found."""

    input_coverage: InputCoverage
    supplied_unit_count: int
    reports: tuple[BoundUnitCandidates, ...]
    completeness: ReportCompleteness

    @property
    def candidate_count(self) -> int:
        return sum(len(report.candidates) for report in self.reports)


def bind_extraction(source_input: CompilationSourceInput, raw: object | None) -> BoundExtraction:
    """Reject the entire malformed proposal; never repair identity or span guesses.

    None means legacy response/fallback with no extraction report. Explicit
    empty reports are valid but do not prove absence of entities.
    """
    count = len(source_input.units)
    if raw is None:
        return BoundExtraction(source_input.coverage, count, (),
                               "no_source" if not count else "not_reported")
    proposal = ExtractionProposal.model_validate(raw)
    reports: dict[int, BoundUnitCandidates] = {}
    for report in proposal.reports:
        index = report.unit_index
        if index >= count or index in reports:
            raise ValueError("unknown or repeated supplied unit")
        unit = source_input.units[index]
        if (report.section_index, report.unit_start, report.unit_end) != (
            unit.section_index, unit.char_start, unit.char_end
        ):
            raise ValueError("unit identity or coordinates mismatch")
        seen = set()
        for candidate in report.candidates:
            start, end = candidate.char_start, candidate.char_end
            if not unit.char_start <= start < end <= unit.char_end:
                raise ValueError("candidate outside supplied unit")
            if unit.content[start - unit.char_start:end - unit.char_start] != candidate.mention:
                raise ValueError("candidate differs from literal supplied text")
            key = (candidate.kind, start, end)
            if key in seen:
                raise ValueError("duplicate candidate occurrence")
            seen.add(key)
        # Preserve distinct occurrences, even identical spelling. Do not merge.
        reports[index] = BoundUnitCandidates(
            index, unit.section_index, unit.char_start, unit.char_end,
            tuple(sorted(report.candidates, key=lambda item: (item.char_start, item.char_end, item.kind))),
        )
    ordered = tuple(reports[index] for index in sorted(reports))
    completeness: ReportCompleteness = (
        "no_source" if not count else "all_units_reported" if len(ordered) == count
        else "partial_reports"
    )
    return BoundExtraction(source_input.coverage, count, ordered, completeness)
