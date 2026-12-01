"""F5-D: deterministic, non-authoritative grouping of bound source occurrences.

A spelling bucket is not an entity. Even a unique draft name or literal alias
marker cannot establish identity, and no transitive identity merge is made.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from itertools import combinations
from typing import Literal

from app.domain.entities import EntityRef
from app.schemas import WorldDefinition
from app.services.compilation_source import CompilationSourceInput
from app.services.entity_extraction import (
    BoundExtraction, EntityKind, InputCoverage, ReportCompleteness,
    MAX_EXTRACTION_CANDIDATES, MAX_CANDIDATES_PER_UNIT,
)

MAX_DRAFT_RECORDS = 2_000
MAX_DRAFT_REFS_PER_GROUP = 8
MAX_ALIAS_SUGGESTIONS = 128
_NAME_KINDS = frozenset({"character", "location", "faction"})
_ALIAS_MARKERS = {"（又名": "）", "（别名": "）", "(also known as ": ")", "(aka ": ")"}

DraftMatch = Literal["none", "unique_name_candidate", "ambiguous_name", "capacity_exceeded"]
AliasReason = Literal["literal_alias_marker", "normalized_spelling"]


@dataclass(frozen=True)
class MentionOccurrence:
    unit_index: int
    section_index: int
    unit_start: int
    unit_end: int
    char_start: int
    char_end: int
    kind: EntityKind
    mention: str


@dataclass(frozen=True)
class MentionGroup:
    # Invocation-local grouping index, not an EntityRef or canonical ID.
    group_index: int
    kind: EntityKind
    literal_name: str
    occurrences: tuple[MentionOccurrence, ...]
    draft_match: DraftMatch
    draft_refs: tuple[EntityRef, ...]
    draft_match_count: int
    identity_status: Literal["unresolved"] = "unresolved"


@dataclass(frozen=True)
class AliasSuggestion:
    left_group: int
    right_group: int
    reason: AliasReason
    # For a literal marker, retain the exact two supporting occurrences.
    # Normalized spelling has no source assertion; no synthetic span.
    marker_occurrences: tuple[MentionOccurrence, ...] = ()
    identity_status: Literal["unresolved"] = "unresolved"


@dataclass(frozen=True)
class EntityCandidateGroups:
    input_coverage: InputCoverage
    completeness: ReportCompleteness
    supplied_unit_count: int
    reported_unit_count: int
    groups: tuple[MentionGroup, ...]
    alias_suggestions: tuple[AliasSuggestion, ...]
    omitted_alias_suggestions: int

    @property
    def occurrence_count(self) -> int:
        return sum(len(group.occurrences) for group in self.groups)


def _spelling(text: str) -> str:
    # Only a candidate-search key, never an equality or identity key.
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _draft_names(world: WorldDefinition, keys: set[tuple[str, str]]):
    """Read normalized preview records only, not a canon catalog.

    Avoid partial uniqueness claims when the preview exceeds the scan cap.
    Legacy character/location/faction have no authoritative alias fields.
    """
    bible = world.world_bible
    collections = (("character", bible.characters), ("location", bible.locations),
                   ("faction", bible.factions))
    if sum(len(items) for _, items in collections) > MAX_DRAFT_RECORDS:
        return None
    matches: dict[tuple[str, str], list[EntityRef]] = {}
    for kind, items in collections:
        for item in items:
            key = (kind, item.name)
            if key in keys:
                matches.setdefault(key, []).append(EntityRef(kind=kind, id=item.id))
    return matches


def group_bound_extraction(source_input: CompilationSourceInput, extraction: BoundExtraction,
                           preview: WorldDefinition) -> EntityCandidateGroups:
    """Group literal occurrences and suggest links without resolving identity.

    Actual compiler passes the same manifest used to bind the extraction.
    Keep every occurrence. Bound work by F5-C's 128 candidates; suggestions
    have a separate cap and explicit omitted count.
    """
    if (extraction.supplied_unit_count != len(source_input.units)
            or extraction.input_coverage != source_input.coverage
            or extraction.candidate_count > MAX_EXTRACTION_CANDIDATES):
        raise ValueError("extraction does not match grouping input")
    count = len(source_input.units)
    reported = len(extraction.reports)
    expected_completeness = (
        "no_source" if not count else "all_units_reported" if reported == count
        else "partial_reports"
    )
    if extraction.completeness != expected_completeness and not (
        count and not reported and extraction.completeness == "not_reported"
    ):
        raise ValueError("inconsistent extraction reporting status")
    buckets: dict[tuple[EntityKind, str], list[MentionOccurrence]] = {}
    unit_occurrences: dict[int, list[MentionOccurrence]] = {}
    seen_units = set()
    for report in sorted(extraction.reports, key=lambda item: item.unit_index):
        index = report.unit_index
        if not 0 <= index < len(source_input.units) or index in seen_units:
            raise ValueError("invalid bound unit")
        seen_units.add(index)
        if len(report.candidates) > MAX_CANDIDATES_PER_UNIT:
            raise ValueError("bound unit exceeds candidate capacity")
        unit = source_input.units[index]
        if (report.section_index, report.unit_start, report.unit_end) != (
            unit.section_index, unit.char_start, unit.char_end
        ):
            raise ValueError("stale bound unit")
        seen_mentions = set()
        for candidate in sorted(report.candidates, key=lambda item: (
            item.char_start, item.char_end, item.kind,
        )):
            start, end = candidate.char_start, candidate.char_end
            key = (candidate.kind, start, end)
            if (key in seen_mentions or not unit.char_start <= start < end <= unit.char_end
                    or unit.content[start-unit.char_start:end-unit.char_start] != candidate.mention):
                raise ValueError("stale bound mention")
            seen_mentions.add(key)
            occurrence = MentionOccurrence(index, unit.section_index, unit.char_start,
                                           unit.char_end, start, end, candidate.kind, candidate.mention)
            buckets.setdefault((candidate.kind, candidate.mention), []).append(occurrence)
            unit_occurrences.setdefault(index, []).append(occurrence)

    names = _draft_names(preview, set(buckets)) if buckets else {}
    groups = []
    group_ids = {}
    for key, occurrences in buckets.items():
        kind, literal = key
        refs = [] if names is None else names.get(key, [])
        refs = sorted(refs, key=lambda ref: ref.storage_key)
        match: DraftMatch = (
            "capacity_exceeded" if names is None and kind in _NAME_KINDS
            else "unique_name_candidate" if len(refs) == 1
            else "ambiguous_name" if len(refs) > 1 else "none"
        )
        group_ids[key] = len(groups)
        groups.append(MentionGroup(len(groups), kind, literal, tuple(occurrences),
                                   match, tuple(refs[:MAX_DRAFT_REFS_PER_GROUP]), len(refs)))

    # Direct literal syntax only, within one supplied unit. No search across
    # omitted gaps, no fuzzy/transitive identity merge, no interpretation of
    # negation/quotation/reliability here. Keep the first source-ordered marker
    # for a pair; all underlying occurrences remain in groups.
    explicit: dict[tuple[int, int], AliasSuggestion] = {}
    for index, occurrences in unit_occurrences.items():
        unit = source_input.units[index]
        for left, right in combinations(occurrences, 2):
            if left.kind != right.kind or left.kind not in _NAME_KINDS or left.mention == right.mention:
                continue
            if left.char_end > right.char_start:
                continue
            gap = unit.content[left.char_end-unit.char_start:right.char_start-unit.char_start]
            closing = _ALIAS_MARKERS.get(gap)
            if closing is None or unit.content[right.char_end-unit.char_start:right.char_end-unit.char_start+1] != closing:
                continue
            pair = tuple(sorted((group_ids[(left.kind, left.mention)], group_ids[(right.kind, right.mention)])))
            explicit.setdefault(pair, AliasSuggestion(*pair, "literal_alias_marker", (left, right)))

    suggestions = list(explicit.values())
    spelling_keys = [_spelling(group.literal_name) for group in groups]
    for left, right in combinations(groups, 2):
        pair = (left.group_index, right.group_index)
        if (pair not in explicit and left.kind == right.kind and left.kind in _NAME_KINDS
                and spelling_keys[left.group_index] == spelling_keys[right.group_index]):
            suggestions.append(AliasSuggestion(*pair, "normalized_spelling"))
    return EntityCandidateGroups(
        extraction.input_coverage, extraction.completeness, extraction.supplied_unit_count,
        len(extraction.reports), tuple(groups), tuple(suggestions[:MAX_ALIAS_SUGGESTIONS]),
        max(0, len(suggestions) - MAX_ALIAS_SUGGESTIONS),
    )
