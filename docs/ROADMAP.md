# Project Eden Roadmap — Foundation First

> Updated: 2026-11-30.
> Current priority: complete and stabilize the lower-level architecture before expanding gameplay.
> Product invariants: see [PROJECT_HISTORY_AND_DECISIONS.md](PROJECT_HISTORY_AND_DECISIONS.md).
> Source audit: see [ARCHITECTURE_AUDIT_2026-11-30.md](ARCHITECTURE_AUDIT_2026-11-30.md).

## 1. Development rule

Project Eden is a genre-neutral, AI-native Galgame framework, not a whole-world grand-strategy simulator.

The current order is bottom-up:

1. technical and architectural foundations;
2. generic domain/data kernel;
3. rule and action execution kernel;
4. state-transition and persistence runtime;
5. runtime scheduling and decision orchestration interfaces;
6. higher-level character and world systems;
7. story and narrative systems;
8. player-facing game integration;
9. cross-genre and long-run verification;
10. real provider acceptance and visual completion last.

Do not prioritize a playable vertical slice over unstable domain and execution contracts. Do not add abstractions without a concrete consumer and test.

## 2. Existing foundation (preserve; do not rewrite wholesale)

- Windows local launch/stop and browser access.
- React + TypeScript + PixiJS frontend.
- FastAPI + Pydantic backend.
- SQLite schema v3, WorldState v11, local source storage and session snapshots.
- WorldBible and provenance-aware world compilation.
- TXT/Markdown chunking and local retrieval.
- RulePackage v1 and player action integration.
- NPC schedules, presence, memories, goals, plans, tasks, travel, relationships, and bounded group actions.
- JEV adapter, player action router, social simulation, usage tracking, and budget controls.
- ScenePlan and a minimal PixiJS stage.
- Existing automated tests and Windows CI.

The current implementation status and gaps are documented in ARCHITECTURE_AUDIT_2026-11-30.md.

## 3. Foundation work — current priority

### F0 — Architecture contract and dependency audit

**Status: first task; not yet complete.**

Deliverables:

- module ownership map and dependency direction;
- authoritative state ownership rules;
- domain / application / provider / presentation boundaries;
- existing code reuse vs extraction decisions;
- schema versioning and save compatibility policy;
- a list of architectural invariants and testable contracts.

Acceptance:

- every current module has a clear owner and allowed dependencies;
- no second source of world truth;
- no model/provider code writes world state directly;
- existing behavior and tests remain intact.

### F1 — Generic domain/data kernel

**Status: partially implemented; requires a stable contract.**

Deliverables:

- first-class generic entity identity beyond only characters and factions;
- typed attributes and optional components;
- location, time, resource, relationship, knowledge, memory, goal, task, and event contracts;
- optional genre-specific extensions rather than mandatory genre fields;
- separation of world facts from model usage/budget telemetry;
- schema migrations from existing WorldState v11 saves.

Acceptance:

- one generic entity can participate in state and rules without adding a genre-specific branch to the core;
- optional systems can be absent without creating fake factions, resources, or relationships;
- old saves remain readable and writable.

### F2 — Universal action and rule kernel

**Status: RulePackage v1 exists; the common action lifecycle is incomplete.**

Deliverables:

- a shared action envelope for player, NPC, and group proposals;
- actor, target(s), permissions, presence, knowledge, preconditions, costs, outcome, effects, and causal event references;
- explicitly specified safe DSL operations;
- atomic rollback, deterministic replay, idempotency, and validation errors;
- adapters from existing NPC and group proposals into the common execution lifecycle.

Acceptance:

- the same core action semantics work across at least five genres;
- player/NPC/group actions share common validation and commit guarantees;
- no arbitrary model-generated code is executable.

### F3 — State-transition and persistence runtime

**Status: state validation and SQLite transaction primitives exist; runtime boundaries need consolidation.**

Deliverables:

- one application service for validated state transitions;
- a clear event creation/dispatch contract;
- accepted-state side effects for memory, knowledge, relationships, goals, and tasks;
- consistent state snapshot, turn history, and source references in one transaction;
- narrative output reconciled with accepted state;
- migration, concurrency, recovery, and rollback tests.

Acceptance:

- rejected proposals cannot appear as completed world facts in narration;
- a failed action cannot partially mutate state;
- one accepted transition has one traceable causal record;
- restart and recovery preserve the same authoritative state.

### F4 — Runtime scheduling and decision orchestration

**Status: first JEV routing and batch simulation paths exist; the later JEV-led routing design is incomplete.**

Deliverables:

- local deterministic pre-filter;
- JEV structured decision and routing contract for eligible low-cost tasks;
- DeepSeek escalation contract for complex reasoning, high-value dialogue, and major plot decisions;
- batch scheduling, cooldowns, action caps, escalation reasons, and fallback behavior;
- mock-provider tests and routing telemetry schema.

The user's historical 80%+ JEV decision share is a design target to evaluate, not a measured acceptance criterion. Do not hard-code a percentage before real task-distribution measurements.

Acceptance:

- routing is testable without live API access;
- every escalation has a reason;
- no default one-call-per-NPC behavior;
- model outputs remain proposals and pass through F2/F3.

## 4. Higher-level systems — after F0–F4

### F5 — Character and world systems

Build and refine character cognition, schedules, presence, memory, knowledge, goals, plans, relationships, inventory, movement, and optional organizations on the stable kernel.

Do not build full population or country-scale simulation. NPC and group activity must be bounded and relevant to the player's story.

### F6 — Story and narrative systems

Build persistent story progression, story hooks, conflicts, chapter/branch conditions, choices, tasks, consequences, and endings. Separate world-state decisions from narrative expression so the narrator cannot invent accepted facts.

### F7 — Player-facing game integration

Complete the playable flow:

- import or describe a world;
- preview the WorldBible and resolve uncertainties;
- choose or create the player character and entry point;
- explore locations and inspect relevant characters;
- interact through choices and free-form actions;
- see validated outcomes and character responses;
- save, close, resume, and continue.

A full playable vertical slice is an integration milestone after the lower-level foundations, not the first architecture task.

### F8 — Cross-genre and long-run verification

Use at least five distinct test worlds:

1. fantasy / magic;
2. science fiction / space;
3. modern urban;
4. campus / romance;
5. survival / adventure.

Run at least 10–20 continuous turns per world, including free-form actions, blocked and successful actions, NPC interaction, plot consequences, save/reload, and migration.

Acceptance:

- no genre-specific assumptions leak into the core;
- optional mechanics work only when enabled;
- causal, knowledge, presence, and resource invariants hold;
- long-running state remains bounded and recoverable.

## 5. Final stages

### F9 — Real model-provider acceptance

Deferred until F0–F8 are complete. Verify actual Command Gateway / DeepSeek and JEV endpoints, plan permissions, structured response formats, timeouts, fallback, cache telemetry, token usage, routing distribution, and real billing.

Do not ask the user to provide credentials during foundation work. Keep credentials backend-only.

### F10 — Visual system completion

Deferred until F0–F8 are complete and placed at the final product-polish stage. Preserve the V1 visual target: premium 16:9 presentation, static character artwork, no voice/audio dependency. Formal backgrounds, character art, expression variants, CG, transitions, and polish are not current blockers.

## 6. Explicit non-goals

- Eden cloud hosting, public accounts, multiplayer, payment, or an operations backend.
- Full population simulation or every NPC running continuously.
- Full national governance, macro-economics, supply chains, territory control, or civilization simulation.
- One independent LLM call per NPC per turn.
- Live2D, voice, music, or video animation in V1.

## 7. Immediate next task

Start F0. Inspect and document the dependency graph, state ownership, action lifecycle, and persistence boundaries. Then propose the smallest refactoring plan that unlocks F1–F3 without breaking current behavior.

Do not start another gameplay feature, real provider acceptance, or formal art production before the foundation contracts are agreed and tested.
