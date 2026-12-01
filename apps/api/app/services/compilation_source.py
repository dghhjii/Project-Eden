"""F5-B: bounded compiler input, not extraction results or source claims.

Coordinates are zero-based half-open Python Unicode code-point indices into
the original request string, before trimming, newline normalization or JSON
serialization. Heading recognition is heuristic, not proof of canon.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from app.services.source_indexer import iter_source_sections

MAX_SOURCE_CHARACTERS = 24_000
MAX_SOURCE_SAMPLE_COUNT = 6
MAX_UNIT_CHARACTERS = 4_000
MAX_EXTRACTION_UNITS = 64


class ExtractionUnit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    section_index: int = Field(ge=0)
    section_start: int = Field(ge=0)
    section_end: int = Field(gt=0)
    heading_end: int | None = None
    # Only show a title if the entire literal heading is included in this unit.
    heading_title: str | None = Field(default=None, max_length=120)
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    content: str = Field(min_length=1, max_length=MAX_UNIT_CHARACTERS)

    @model_validator(mode="after")
    def validate_coordinates(self):
        if not self.section_start <= self.char_start < self.char_end <= self.section_end:
            raise ValueError("unit outside section")
        if self.char_end - self.char_start != len(self.content):
            raise ValueError("unit length differs from coordinate span")
        if self.heading_end is not None and not self.section_start < self.heading_end <= self.section_end:
            raise ValueError("heading outside section")
        if self.heading_title is not None and not (
            self.heading_end is not None and self.char_start == self.section_start
            and self.char_end >= self.heading_end
        ):
            raise ValueError("heading title requires supplied heading")
        return self


class CompilationSourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    schema_version: Literal[1] = 1
    coordinate_system: Literal["unicode_codepoint_half_open"] = "unicode_codepoint_half_open"
    source_characters: int = Field(ge=0)
    units: tuple[ExtractionUnit, ...] = Field(max_length=MAX_EXTRACTION_UNITS)

    @model_validator(mode="after")
    def validate_units(self):
        end = 0
        prior = None
        for unit in self.units:
            if unit.char_start < end or unit.section_end > self.source_characters:
                raise ValueError("unordered, overlapping or out-of-source unit")
            if prior is not None:
                if unit.section_index < prior.section_index:
                    raise ValueError("unordered sections")
                if unit.section_index == prior.section_index:
                    if (unit.section_start, unit.section_end, unit.heading_end) != (
                        prior.section_start, prior.section_end, prior.heading_end
                    ):
                        raise ValueError("inconsistent section coordinates")
                elif unit.section_start < prior.section_end:
                    raise ValueError("overlapping sections")
            end, prior = unit.char_end, unit
        if self.supplied_characters > MAX_SOURCE_CHARACTERS:
            raise ValueError("source input exceeds character budget")
        return self

    @computed_field
    @property
    def supplied_characters(self) -> int:
        return sum(len(unit.content) for unit in self.units)

    @computed_field
    @property
    def coverage(self) -> Literal["empty", "whole_source", "sampled"]:
        if self.source_characters == 0:
            return "empty"
        return "whole_source" if self.supplied_characters == self.source_characters else "sampled"


def _sample_windows(length: int, budget: int) -> list[tuple[int, int]]:
    if length <= budget:
        return [(0, length)] if length else []
    if budget <= 0:
        return []
    count = min(MAX_SOURCE_SAMPLE_COUNT, budget)
    width = budget // count
    if count == 1:
        return [(0, width)]
    last = length - width
    return [
        (start, start + width)
        for i in range(count)
        for start in [i * last // (count - 1)]
    ]


def build_compilation_source_input(source: str) -> CompilationSourceInput:
    """Whole input if it fits both caps; otherwise deterministic distributed samples.

    Sample windows are nonoverlapping and include beginning/end. Split each
    intersection at real detected section boundaries and at the unit limit.
    If many tiny sections exceed the count cap, retain evenly distributed
    units; coverage is computed from the actual retained intervals, not plans.
    """
    windows = _sample_windows(len(source), MAX_SOURCE_CHARACTERS)
    units = []
    window_index = 0
    for section in iter_source_sections(source):
        while window_index < len(windows) and windows[window_index][1] <= section.start:
            window_index += 1
        for start, end in windows[window_index:]:
            if start >= section.end:
                break
            cursor = max(start, section.start)
            stop = min(end, section.end)
            while cursor < stop:
                finish = min(cursor + MAX_UNIT_CHARACTERS, stop)
                units.append(ExtractionUnit(
                    section_index=section.index, section_start=section.start,
                    section_end=section.end, heading_end=section.heading_end,
                    heading_title=section.title if (
                        section.heading_end is not None and cursor == section.start
                        and finish >= section.heading_end
                    ) else None,
                    char_start=cursor, char_end=finish, content=source[cursor:finish],
                ))
                cursor = finish
        if window_index >= len(windows):
            break
    if len(units) > MAX_EXTRACTION_UNITS:
        last = len(units) - 1
        units = [units[i * last // (MAX_EXTRACTION_UNITS - 1)]
                 for i in range(MAX_EXTRACTION_UNITS)]
    return CompilationSourceInput(source_characters=len(source), units=tuple(units))


def render_legacy_sample(source: str, max_characters: int = MAX_SOURCE_CHARACTERS) -> str:
    """Compatibility display helper; markers never claim truncated characters.

    Not used by the actual compiler, which sends typed units instead.
    """
    if max_characters <= 0:
        return ""
    if len(source) <= max_characters:
        return source
    # Keep the legacy distributed display where there is room for headers.
    if max_characters < 500:
        return source[:max_characters]
    windows = _sample_windows(len(source), max_characters - 500)
    samples = [
        f"[全文抽样 {i + 1}/{len(windows)} · 原文字符 {start}-{end}]\n{source[start:end]}"
        for i, (start, end) in enumerate(windows)
    ]
    return "\n\n".join(samples)
