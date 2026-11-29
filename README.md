# Project Eden

Project Eden is an AI-native, world-to-story Galgame experience. It turns a world described by the player—or supplied as a novel/text source—into a playable narrative with premium visual-novel presentation.

## Product direction

- Premium 16:9 Galgame presentation.
- Static character illustrations in V1; no character animation.
- No voice or audio dependency in V1.
- World creation from a written premise or imported TXT/Markdown source.
- Story-first play through choices and free-text actions.
- Primary model target: DeepSeek V4.1 Flash through a configurable Command-compatible gateway.
- Cost strategy: stable prompt prefixes, compact state, bounded history, and cache-usage telemetry.

## Repository layout

- `apps/web`: React, TypeScript, and PixiJS 8 game client.
- `apps/api`: FastAPI world compiler, story director, and configurable LLM adapter.
- `docs`: product requirements, architecture, prompt-cache strategy, and roadmap.
- `.github/workflows`: automated frontend and backend validation.

## Quick start

Frontend: change to `apps/web`, run `npm install`, then `npm run dev`.

Backend: create a Python 3.12 virtual environment, install `apps/api/requirements.txt`, then run `uvicorn app.main:app --reload --app-dir apps/api` from the repository root.

The browser demo works without model credentials using a deterministic local story runtime. To enable the API model adapter, configure the backend variables documented in `.env.example`. Never put model credentials in frontend variables or commit them.

## Current status

First playable vertical slice in progress. The initial MVP scope is tracked in [Issue #1](https://github.com/dghhjii/Project-Eden/issues/1).

See [AGENTS.md](AGENTS.md), [the architecture](docs/ARCHITECTURE.md), and [the roadmap](docs/ROADMAP.md) before extending the system.