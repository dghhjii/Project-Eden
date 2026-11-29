# Development Roadmap

## Milestone 0 — Repository and CI foundation

- Establish repository conventions and architecture documentation.
- Add frontend typecheck/build and backend test workflows.
- Acceptance: CI is green on the first implementation PR.

## Milestone 1 — First playable vertical slice

- Premium landing and world setup UI.
- Original static character placeholder art and atmospheric PixiJS stage.
- Demo world with branching choices and free-text actions.
- TXT/Markdown world input with a clearly labelled local fallback.
- FastAPI schemas, compiler/director services, and model adapter skeleton.
- Acceptance: demo can be played without credentials; API tests pass.

## Milestone 2 — Real model integration

- Obtain and verify the exact Command-compatible base URL and model identifier.
- Configure server-side secrets in the chosen deployment environment.
- Validate structured model outputs and robust fallback behavior.
- Verify cache telemetry with repeated identical world prefixes.

## Milestone 3 — World compiler quality

- Extract setting, chronology, characters, factions, rules, conflicts, and narrative hooks.
- Add chunked novel ingestion, source citations/anchors, and chapter-level retrieval.
- Add world consistency checks and editable world bible review.

## Milestone 4 — Performance director and asset pipeline

- Scene graph schema for backgrounds, character slots, expressions, overlays, and transitions.
- Asset manifest, stable asset IDs, licensing/provenance, and missing-asset fallbacks.
- Scene staging rules and renderer validation.

## Milestone 5 — Persistent play

- Save slots, world versioning, compact state summaries, and session recovery.
- Evaluation set for continuity, character consistency, player agency, and cost.

## Current boundary

The current PR targets Milestones 0 and 1. Hosting/deployment is intentionally separate until a hosting provider and required credentials are chosen.