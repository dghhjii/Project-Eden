# Project Eden

An AI-native, world-to-story Galgame experience.

Project Eden turns a world described by the player—or extracted from a novel—into a playable narrative with premium visual-novel presentation.

## Product direction

- **Presentation:** premium 16:9 Galgame interface.
- **Characters:** static character illustrations in v1.
- **Audio:** no voice or music dependency in v1.
- **World input:** a written setting or an imported text/Markdown source.
- **Play style:** story-first interaction through choices and free-text actions.
- **Model target:** DeepSeek V4.1 Flash through a configurable Command-compatible OpenAI-style gateway.
- **Cost strategy:** stable prompt prefixes, compact state, bounded history, and cache-usage telemetry.

## Repository status

The repository is being initialized. See Issue #1 for the first playable MVP scope.

## Planned architecture

- apps/web: React + TypeScript + PixiJS 8 presentation and game client.
- apps/api: FastAPI world compiler, story director, and configurable LLM adapter.
- docs: product requirements, architecture, prompt-cache strategy, and roadmap.
- .github/workflows: automated frontend and backend validation.

## Development

The browser demo is designed to run without model credentials using a deterministic local fallback. Real model calls are enabled only when the API environment is configured.

See AGENTS.md and docs/ARCHITECTURE.md for implementation rules and system boundaries.

## Status

Early development — first playable vertical slice in progress.