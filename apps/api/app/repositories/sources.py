from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any

from app.database import get_connection
from app.schemas import SourceExcerpt, SourceIndexSummary
from app.services.source_indexer import split_source_into_chunks

_CJK_RUN = re.compile(r"[\u3400-\u9fff]+")
_LATIN_WORD = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)
_STOP_TERMS = {
    "一个", "这个", "那个", "我们", "你们", "他们", "然后", "现在",
    "怎么", "什么", "为什么", "可以", "是否", "如果", "因为", "所以",
    "看看", "一下", "自己", "这里", "那里", "不是", "没有", "已经",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def store_source_document(
    connection: Any,
    session_id: str,
    source_name: str,
    source_text: str,
) -> SourceIndexSummary | None:
    text = source_text or ""
    if not text.strip():
        return None

    chunks, chapter_count = split_source_into_chunks(text)
    if not chunks:
        return None

    indexed_at = _now()
    safe_name = (source_name or "导入文本").strip()[:240]
    connection.execute(
        """
        INSERT INTO source_documents (
            session_id, source_name, source_text, character_count,
            chapter_count, chunk_count, indexed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (session_id, safe_name, text, len(text), chapter_count, len(chunks), indexed_at),
    )
    connection.executemany(
        """
        INSERT INTO source_chunks (
            session_id, chunk_index, chapter_title, char_start, char_end, content
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            (
                session_id,
                chunk["chunk_index"],
                chunk["chapter_title"],
                chunk["char_start"],
                chunk["char_end"],
                chunk["content"],
            )
            for chunk in chunks
        ],
    )
    return SourceIndexSummary(
        source_name=safe_name,
        character_count=len(text),
        chapter_count=chapter_count,
        chunk_count=len(chunks),
        indexed_at=indexed_at,
    )


def get_source_index_summary(
    connection: Any,
    session_id: str,
) -> SourceIndexSummary | None:
    row = connection.execute(
        """
        SELECT source_name, character_count, chapter_count, chunk_count, indexed_at
        FROM source_documents
        WHERE session_id = ?
        """,
        (session_id,),
    ).fetchone()
    return SourceIndexSummary(**dict(row)) if row is not None else None


def _query_terms(query: str) -> list[str]:
    terms: list[str] = []
    for run in _CJK_RUN.findall(query.lower()):
        if len(run) <= 3:
            candidates = [run]
        else:
            candidates = [
                run[index:index + size]
                for size in (2, 3)
                for index in range(len(run) - size + 1)
            ]
        terms.extend(term for term in candidates if term not in _STOP_TERMS)
    terms.extend(_LATIN_WORD.findall(query.lower()))
    return list(dict.fromkeys(term for term in terms if term))[:64]


def retrieve_source_context(
    session_id: str,
    query: str,
    limit: int = 3,
) -> list[SourceExcerpt]:
    terms = _query_terms(query)
    phrase = query.strip().lower()
    if not terms and len(phrase) < 3:
        return []

    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT chunk_index, chapter_title, char_start, char_end, content
            FROM source_chunks
            WHERE session_id = ?
            ORDER BY chunk_index ASC
            """,
            (session_id,),
        ).fetchall()

    if not rows:
        return []

    document_frequency: dict[str, int] = {term: 0 for term in terms}
    lowered = [row["content"].lower() for row in rows]
    for content in lowered:
        for term in terms:
            if term in content:
                document_frequency[term] += 1

    total_chunks = len(rows)
    ranked: list[tuple[float, int]] = []
    for index, content in enumerate(lowered):
        score = 0.0
        if len(phrase) >= 3 and phrase in content:
            score += 8.0
        for term in terms:
            occurrences = min(content.count(term), 3)
            if occurrences:
                idf = math.log(
                    1.0 + (total_chunks - document_frequency[term] + 0.5)
                    / (document_frequency[term] + 0.5)
                )
                score += idf * occurrences
        if score > 0:
            ranked.append((score, index))

    ranked.sort(key=lambda item: (-item[0], item[1]))
    selected: list[int] = []
    for _, index in ranked:
        chunk_index = int(rows[index]["chunk_index"])
        if any(abs(chunk_index - int(rows[prior]["chunk_index"])) <= 1 for prior in selected):
            continue
        selected.append(index)
        if len(selected) >= max(1, min(limit, 3)):
            break

    return [
        SourceExcerpt(
            chapter_title=rows[index]["chapter_title"],
            chunk_index=int(rows[index]["chunk_index"]),
            char_start=int(rows[index]["char_start"]),
            char_end=int(rows[index]["char_end"]),
            content=rows[index]["content"][:1_400],
        )
        for index in selected
    ]
