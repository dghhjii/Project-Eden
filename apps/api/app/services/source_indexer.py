from __future__ import annotations

import re
from dataclasses import dataclass
from collections.abc import Iterator
from typing import Any

MAX_CHUNK_CHARACTERS = 1_400
CHUNK_OVERLAP_CHARACTERS = 120
MAX_SOURCE_CHUNKS = 4_000

_CHAPTER_PATTERNS = (
    re.compile(r"^#{1,3}\s+(.+?)\s*#*\s*$"),
    re.compile(r"^(第[零〇一二三四五六七八九十百千万两0-9]+[章节回部卷].*)$"),
    re.compile(r"^((?:序章|楔子|前言|尾声|后记|番外)(?:\s*[:：·-]?\s*.*)?)$"),
    re.compile(
        r"^((?:chapter|prologue|epilogue|interlude)\s+(?:[0-9]+|[ivxlcdm]+|[a-z]+).*)$",
        re.IGNORECASE,
    ),
)
_PARAGRAPH_BREAK = re.compile(r"\r?\n(?:[ \t]*\r?\n)+")


def _chapter_title(line: str) -> str | None:
    stripped = line.strip()
    if not stripped:
        return None
    for pattern in _CHAPTER_PATTERNS:
        match = pattern.match(stripped)
        if match:
            return (match.group(1) if match.lastindex else stripped).strip()[:120]
    return None


@dataclass(frozen=True)
class SourceSection:
    """Heuristically detected section; coordinates include its literal heading."""
    index: int
    start: int
    end: int
    heading_end: int | None
    title: str | None


def iter_source_sections(source_text: str) -> Iterator[SourceSection]:
    """Partition the unmodified string using the existing heading recognizer.

    A heading-free prefix is not a detected chapter. Include heading-only
    sections, whitespace and line endings; do not invent titles.
    """
    start = offset = index = 0
    heading_end = None
    title = None
    for line in source_text.splitlines(keepends=True):
        heading = _chapter_title(line.rstrip("\r\n"))
        if heading is not None:
            if offset > start:
                yield SourceSection(index, start, offset, heading_end, title)
                index += 1
            start, heading_end, title = offset, offset + len(line), heading
        offset += len(line)
    if offset > start:
        yield SourceSection(index, start, offset, heading_end, title)


def _trimmed_span(text: str, base_offset: int, start: int, end: int) -> dict[str, Any] | None:
    raw = text[start:end]
    leading = len(raw) - len(raw.lstrip())
    trailing = len(raw) - len(raw.rstrip())
    content_start = start + leading
    content_end = end - trailing
    if content_end <= content_start:
        return None
    return {
        "chapter_title": "",
        "char_start": base_offset + content_start,
        "char_end": base_offset + content_end,
        "content": text[content_start:content_end],
    }


def _split_long_paragraph(
    text: str,
    base_offset: int,
    start: int,
    end: int,
    max_characters: int,
    overlap: int,
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    cursor = start
    preferred_breaks = "。！？；.!?;，,\n"
    while cursor < end:
        proposed_end = min(cursor + max_characters, end)
        chunk_end = proposed_end
        if proposed_end < end:
            floor = cursor + int(max_characters * 0.68)
            candidate = max(text.rfind(mark, floor, proposed_end) for mark in preferred_breaks)
            if candidate >= floor:
                chunk_end = candidate + 1
        item = _trimmed_span(text, base_offset, cursor, chunk_end)
        if item:
            chunks.append(item)
        if chunk_end >= end:
            break
        cursor = max(cursor + 1, chunk_end - overlap)
    return chunks


def split_source_into_chunks(
    source_text: str,
    max_characters: int = MAX_CHUNK_CHARACTERS,
    overlap: int = CHUNK_OVERLAP_CHARACTERS,
) -> tuple[list[dict[str, Any]], int]:
    """Split TXT/Markdown into chapter-aware chunks with exact Python character offsets."""
    if max_characters < 200:
        raise ValueError("max_characters must be at least 200")
    overlap = max(0, min(overlap, max_characters // 3))
    if not source_text.strip():
        return [], 0

    sections: list[tuple[str, int, str]] = []
    current_title = "正文"
    current_start = 0
    current_lines: list[str] = []
    offset = 0
    detected_chapters = 0

    for line in source_text.splitlines(keepends=True):
        heading = _chapter_title(line.rstrip("\r\n"))
        if heading:
            previous = "".join(current_lines)
            if previous.strip():
                sections.append((current_title, current_start, previous))
            current_title = heading
            current_start = offset + len(line)
            current_lines = []
            detected_chapters += 1
        else:
            if not current_lines:
                current_start = offset
            current_lines.append(line)
        offset += len(line)

    final_section = "".join(current_lines)
    if final_section.strip():
        sections.append((current_title, current_start, final_section))

    chunks: list[dict[str, Any]] = []
    for title, section_start, section_text in sections:
        paragraph_spans: list[tuple[int, int]] = []
        cursor = 0
        for match in _PARAGRAPH_BREAK.finditer(section_text):
            if section_text[cursor:match.start()].strip():
                paragraph_spans.append((cursor, match.start()))
            cursor = match.end()
        if section_text[cursor:].strip():
            paragraph_spans.append((cursor, len(section_text)))

        pending_start: int | None = None
        pending_end = 0

        def flush_pending() -> None:
            nonlocal pending_start, pending_end
            if pending_start is not None and pending_end > pending_start:
                item = _trimmed_span(
                    section_text, section_start, pending_start, pending_end
                )
                if item:
                    item["chapter_title"] = title
                    chunks.append(item)
            pending_start = None
            pending_end = 0

        for paragraph_start, paragraph_end in paragraph_spans:
            if paragraph_end - paragraph_start > max_characters:
                flush_pending()
                long_chunks = _split_long_paragraph(
                    section_text,
                    section_start,
                    paragraph_start,
                    paragraph_end,
                    max_characters,
                    overlap,
                )
                for item in long_chunks:
                    item["chapter_title"] = title
                    chunks.append(item)
                continue

            if pending_start is None:
                pending_start, pending_end = paragraph_start, paragraph_end
            elif paragraph_end - pending_start <= max_characters:
                pending_end = paragraph_end
            else:
                flush_pending()
                pending_start, pending_end = paragraph_start, paragraph_end

        flush_pending()
        if len(chunks) >= MAX_SOURCE_CHUNKS:
            chunks = chunks[:MAX_SOURCE_CHUNKS]
            break

    for index, chunk in enumerate(chunks):
        chunk["chunk_index"] = index

    chapter_count = detected_chapters if detected_chapters else (1 if chunks else 0)
    return chunks, chapter_count
