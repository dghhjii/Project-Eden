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

1. Combine the player's current action with up to two recent actions.
2. Extract Chinese character bigrams / trigrams and Latin words.
3. Compute a lightweight inverse-document-frequency score over the current save's chunks.
4. Prefer exact phrase matches and high-scoring chunks.
5. Avoid selecting immediately adjacent chunks when alternatives exist.
6. Return at most three excerpts, each no longer than 1,400 characters.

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
- Retrieval is based on the player's action and recent actions; it does not yet use entity-aware queries, character-specific memory, or chapter navigation UI.
- EPUB / PDF / DOCX parsing, hybrid lexical + vector retrieval, and evidence-grounded entity extraction can be added after real playtesting identifies the highest-value gaps.
