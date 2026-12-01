# Novel Source Import and Retrieval

> This document describes the current local indexing implementation. Product scope and architecture decisions are governed by [PROJECT_MASTER_PLAN.md](PROJECT_MASTER_PLAN.md); current progress is tracked in [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Scope

The first novel-ingestion slice supports local TXT and Markdown files up to 2 MB. The browser decodes UTF-8 first and falls back to GB18030 for common mainland Chinese text files.

The original text is stored in the local SQLite database under the save that imported it. It is not uploaded to an Eden-hosted service. When the user has configured an external model gateway:

- World compilation sends a bounded sample drawn from multiple positions across the source.
- Each story turn searches the local index and sends at most three relevant excerpts to the configured model.
- The full book is not resent on every turn.

The configured model provider receives the source samples and retrieved excerpts that are included in its prompts. This is intentional and is necessary for the model to reason from the novel.

## Chapter-aware indexing

The indexer recognizes:

- Markdown headings from H1 to H3.
- Chinese chapter labels such as 第一章, 第十二回, and 第三卷.
- 序章, 楔子, 尾声, 后记, and 番外.
- Common English Chapter, Prologue, Epilogue, and Interlude headings.

Text is grouped by chapter and paragraph. Long paragraphs are split into bounded chunks with a small overlap. Every chunk stores:

- The chapter title.
- A stable chunk index within the save.
- The original Python character start and end offsets.
- The exact source text for that span.

The offsets are character offsets, not UTF-8 byte offsets. They can be used to locate the original excerpt in the stored text.

## Local storage and lifecycle

SQLite schema v3 adds:

- source_documents: source name, full original text, character count, chapter count, chunk count, and indexing time.
- source_chunks: chapter-aware excerpt chunks and original offsets.

The source document references game_sessions with ON DELETE CASCADE. Chunks reference the source document with ON DELETE CASCADE. Deleting a save therefore deletes the original novel and all its index chunks in the same database operation.

Old schema v1 and v2 databases migrate forward automatically. Existing saves without a novel continue to load with source_index = null.

## Retrieval

The first slice uses deterministic local lexical retrieval, not a remote embedding API:

1. Keep the current action (API max 180 characters) separately from up to two recent actions, speaker, chapter, location and bounded narration/dialogue; combined raw budget 1,200 characters. Recent actions precede prose. Current-action matches rank first; context breaks ties or supplies fallback when no primary match exists. Context does not fill remaining slots when primary matches exist.
2. NFKC + casefold for matching only; Chinese bigrams/trigrams and exact ASCII alphanumeric words, common stop terms excluded, at most 64 terms per query channel. All-stop and single-character queries do not independently trigger matches. Exact phrase bonus requires informative terms; Latin token boundaries prevent substring false hits (Nova vs renovation).
3. Compute bounded occurrence counts (max 3 per term) and inverse-document-frequency over valid chunks of the current save. Sort by score, contextual tie-break (when primary matches exist), then original chunk order.
4. Skip normalized duplicate bodies and overlapping chunks that add no matching term outside already selected original spans; do not drop independent non-overlapping adjacent chapters. Repeated occurrences are not a unique source-identity assertion.
5. Verify each returned chunk equals the original source at its half-open Unicode code-point offsets, skip corrupt or oversized rows rather than truncating coordinates, return at most three excerpts of at most 1,400 characters. Existing direct limit clamp 1–3 retained. Empty index/no positive score returns none.

### F5-H offline quality gate

`tests/test_retrieval_quality.py` uses a fixed fictional eight-chapter corpus, explicit relevance judgments by unique passage (a duplicate body is redundant), English word boundaries/case/fullwidth, Chinese simplified/traditional literal queries, stop/no-hit cases, adjacent chapters, overlap, CRLF and non-BMP offsets, top-K/ties, isolation, old v5 backup restoration without reindex and the actual saved-turn prompt with a fake completion. Per-query TP/FP/FN and returned chunk IDs are printed with pytest -s. This is a finite lexical regression, not a population-level accuracy estimate; no model/embedding calls. A matching query does not establish truth, entailment, chronology, speaker knowledge or canon. Traditional/simplified conversion and synonym/semantic matching are not implemented.

This design requires no additional model call, no embedding provider, and no embedding cost. It is deterministic and easy to test. It is not equivalent to semantic vector search; synonym-heavy or implicit references may need later hybrid retrieval.

## Prompt and cache layout

The story prompt is ordered as follows:

1. Stable Story Director system instructions.
2. Stable World Bible for the current save.
3. Dynamic World State.
4. Dynamic retrieved novel evidence.
5. The player's recent actions and current action.

The stable prefix is unchanged between turns. Novel evidence is deliberately placed after the stable world and state context, while the player's current action remains last. Actual prompt-cache hits must still be read from provider usage telemetry; prompt ordering only improves the opportunity for prefix reuse.

## Known limits and next steps

- TXT / Markdown only, 2 MB per source.
- No semantic embeddings or reranker in this slice.
- World compilation samples across the full source but does not exhaustively extract every character or event.
- Retrieval is based on current action with bounded recent actions and scene text; it does not yet use entity-aware queries, character-specific memory, chapter-title filters or chapter navigation UI. Heading heuristics exclude headings from indexed bodies; heading-only input has no body chunks. Lexical n-grams may return incidental overlap, and long queries/novels may hit term/chunk caps (4,000 indexed chunks); no exhaustive retrieval guarantee.
- EPUB / PDF / DOCX parsing, hybrid lexical + vector retrieval, and evidence-grounded entity extraction can be added after real playtesting identifies the highest-value gaps.
