from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from typing import Any

from app.database import get_connection
from app.schemas import SourceExcerpt, SourceIndexSummary
from app.services.source_indexer import split_source_into_chunks

_CJK_RUN = re.compile(r"[\u3400-\u9fff]+")
_LATIN_WORD = re.compile(r"[a-z0-9]+")
MAX_QUERY_CHARACTERS = 1_200
MAX_QUERY_TERMS = 64
MAX_EXCERPTS = 3
MAX_EXCERPT_CHARACTERS = 1_400
_STOP_TERMS = {
    "一个", "这个", "那个", "我们", "你们", "他们", "然后", "现在",
    "怎么", "什么", "为什么", "可以", "是否", "如果", "因为", "所以",
    "看看", "一下", "自己", "这里", "那里", "不是", "没有", "已经",
    "继续", "好的", "好吧", "嗯嗯", "繼續", "我們", "你們", "他們", "這裡",
}
_LATIN_STOP = {"a", "an", "the", "and", "or", "to", "of", "in", "is", "it",
               "on", "for", "with", "what", "why", "how", "ok", "okay", "continue"}
_STOP_RUN = re.compile("(?:" + "|".join(sorted(_STOP_TERMS, key=lambda s: (-len(s), s))) + ")+")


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


def _normalized(value: str) -> str:
    # Matching only. Never normalize the stored source or its returned spans.
    return unicodedata.normalize("NFKC", value).casefold()


def _query_terms(query: str) -> list[str]:
    terms: list[str] = []
    for run in _CJK_RUN.findall(query):
        if len(run) < 2 or _STOP_RUN.fullmatch(run):
            continue
        candidates = [
            run[index:index + size]
            for size in (2, 3)
            for index in range(len(run) - size + 1)
        ]
        terms.extend(term for term in candidates if term not in _STOP_TERMS)
    terms.extend(word for word in _LATIN_WORD.findall(query)
                 if len(word) >= 2 and word not in _LATIN_STOP)
    return list(dict.fromkeys(terms))[:MAX_QUERY_TERMS]


def _bounded_query(query: str) -> tuple[list[str], re.Pattern | None]:
    # Bound before and after normalization; compatibility expansions must not
    # expand the search budget. Do not cut a long individual token into a hit.
    if len(query) > MAX_QUERY_CHARACTERS:
        query = query[:MAX_QUERY_CHARACTERS]
        if query and query[-1].isascii() and query[-1].isalnum():
            query = re.sub(r"[a-zA-Z0-9]+$", "", query)
    phrase = _normalized(query)[:MAX_QUERY_CHARACTERS].strip()
    terms = _query_terms(phrase)
    if not terms or len(phrase) < 3:
        return terms, None
    escaped = re.escape(phrase)
    if phrase[0].isascii() and phrase[0].isalnum():
        escaped = r"(?<![a-z0-9])" + escaped
    if phrase[-1].isascii() and phrase[-1].isalnum():
        escaped += r"(?![a-z0-9])"
    return terms, re.compile(escaped)


def _term_counts(content: str, terms: list[str]) -> dict[str, int]:
    words = Counter(_LATIN_WORD.findall(content))
    return {term: min(words[term] if term.isascii() else content.count(term), 3)
            for term in terms}


def _scores(texts: list[str], terms: list[str], phrase: re.Pattern | None) -> list[float]:
    if not terms:
        return [0.0] * len(texts)
    counts = [_term_counts(content, terms) for content in texts]
    frequency = {term: sum(item[term] > 0 for item in counts) for term in terms}
    total = len(texts)
    weights = {term: math.log(1.0 + (total - df + 0.5) / (df + 0.5))
               for term, df in frequency.items()}
    return [(8.0 if phrase is not None and phrase.search(content) else 0.0)
            + sum(weights[term] * item[term] for term in terms)
            for content, item in zip(texts, counts)]


def retrieve_source_context(
    session_id: str,
    query: str,
    limit: int = 3,
    *,
    context: str = "",
) -> list[SourceExcerpt]:
    """Current action owns retrieval priority; bounded context is fallback/tie-break.

    Original coordinates, not chunk adjacency, determine overlap. Exact
    normalized duplicate bodies are redundant for retrieval, not proof that
    occurrences share identity or that a source fact is true.
    """
    terms, phrase = _bounded_query(query)
    context_terms, context_phrase = _bounded_query(context)
    if not terms and not context_terms:
        return []
    with get_connection() as connection:
        # Read source and chunks in one snapshot, without rewriting old indexes.
        connection.execute("BEGIN")
        document = connection.execute(
            "SELECT source_text FROM source_documents WHERE session_id = ?", (session_id,)
        ).fetchone()
        if document is None:
            return []
        source = document["source_text"]
        if not isinstance(source, str):
            return []
        rows = connection.execute(
            """
            SELECT chunk_index, chapter_title, char_start, char_end, content
            FROM source_chunks
            WHERE session_id = ?
            ORDER BY chunk_index ASC
            """,
            (session_id,),
        ).fetchall()

    # Fail closed for corrupt/oversized legacy rows instead of truncating
    # evidence while retaining its old end coordinate.
    rows = [row for row in rows if isinstance(row["content"], str)
            and isinstance(row["chapter_title"], str) and len(row["chapter_title"]) <= 120
            and type(row["chunk_index"]) is int and row["chunk_index"] >= 0
            and type(row["char_start"]) is int and type(row["char_end"]) is int
            and 0 <= row["char_start"] < row["char_end"] <= len(source)
            and 0 < len(row["content"]) <= MAX_EXCERPT_CHARACTERS
            and source[row["char_start"]:row["char_end"]] == row["content"]]
    if not rows:
        return []
    texts = [_normalized(row["content"]) for row in rows]
    primary = _scores(texts, terms, phrase)
    secondary = _scores(texts, context_terms, context_phrase)
    use_primary = any(score > 0 for score in primary)
    active = primary if use_primary else secondary
    active_terms = terms if use_primary else context_terms
    ranked = sorted((i for i, score in enumerate(active) if score > 0),
                    key=lambda i: (-active[i], -secondary[i] if use_primary else 0, i))
    selected: list[int] = []
    bodies: set[str] = set()
    for index in ranked:
        row = rows[index]
        if texts[index] in bodies:
            continue
        # A chunk whose matching evidence is entirely inside an already
        # returned span adds no lexical evidence. Non-overlapping adjacent
        # chapters/paragraphs and distinct hits outside overlap remain eligible.
        remaining = [(row["char_start"], row["char_end"])]
        for prior in selected:
            left, right = rows[prior]["char_start"], rows[prior]["char_end"]
            next_spans = []
            for start, end in remaining:
                if end <= left or start >= right:
                    next_spans.append((start, end))
                else:
                    if start < left:
                        next_spans.append((start, left))
                    if right < end:
                        next_spans.append((right, end))
            remaining = next_spans
        if selected and not any(
            any(_term_counts(_normalized(source[start:end]), active_terms).values())
            for start, end in remaining
        ):
            continue
        selected.append(index)
        bodies.add(texts[index])
        if len(selected) >= max(1, min(limit, MAX_EXCERPTS)):
            break

    return [
        SourceExcerpt(
            chapter_title=rows[index]["chapter_title"],
            chunk_index=int(rows[index]["chunk_index"]),
            char_start=rows[index]["char_start"],
            char_end=rows[index]["char_end"],
            content=rows[index]["content"],
        )
        for index in selected
    ]
