# Project Eden Architecture Audit — 2026-11-30

> Audit baseline: `main` at commit `6fc82ed63cc2892ecc966b9bc9cb2622e98dfcb3`.
> Scope: source tree, schemas, services, persistence, frontend, tests, repository guidance, and recent merged pull requests.
> This is a static repository audit. It does not claim that real model providers or a complete game have been runtime-verified.
> Product and architecture decisions are governed by [PROJECT_MASTER_PLAN.md](PROJECT_MASTER_PLAN.md); the live handoff state is [PROJECT_STATUS.md](PROJECT_STATUS.md).

## 1. Repository inventory

At the audit baseline:

- 72 tracked files.
- 21 backend application files.
- 13 backend test files.
- 11 frontend source files.
- 10 documentation files.
- Recent PRs #30–#41 are merged.
- Open issues include #3 (live Command Gateway / DeepSeek cache validation), #6 (SQLite persistence), and #15 (novel indexing). Issues #6 and #15 should be reconciled against current implementation before being treated as active missing work.

Main components:

| Responsibility | Current implementation |
|---|---|
| API and request orchestration | `apps/api/app/main.py` |
| Domain and request schemas | `apps/api/app/schemas.py` |
| Database lifecycle / migrations | `apps/api/app/database.py` |
| Session persistence | `apps/api/app/repositories/sessions.py` |
| Source storage and retrieval | `apps/api/app/repositories/sources.py` |
| World compilation | `world_compiler.py` |
| Prompt construction | `prompt_builder.py` |
| Narrative turn generation | `story_director.py` |
| Deterministic rule DSL | `rule_engine.py` |
| State validation and application | `state_engine.py` |
| JEV provider adapter | `jev_client.py` |
| JEV player-action router | `decision_router.py` |
| JEV NPC/group simulation | `jev_simulation.py` |
| Scene-plan validation | `scene_director.py` |
| Usage and budget | `usage_tracking.py`, `budget_manager.py` |
| Browser application | `apps/web/src/App.tsx` |
| Local browser fallback | `localRuntime.ts`, `worldClient.ts` |

## 2. Existing foundations worth preserving

### Platform and persistence

- Windows startup and safe-stop scripts exist.
- FastAPI and Vite bind to localhost.
- SQLite schema is currently v3.
- World definitions are stored separately from game sessions.
- Session state is stored as a WorldState JSON snapshot.
- Source documents and chunks are stored locally.
- `append_turn` uses an immediate transaction and expected turn-count compare-and-swap to prevent stale concurrent writes.
- Backup and restore code and tests exist.

### World model

- WorldBible includes genre, era, tone, premise, rules, history, locations, factions, characters, conflicts, story hooks, mechanics, and unresolved questions.
- Provenance distinguishes source facts, inference, and creative additions.
- WorldState is currently schema v11 and includes time, presence, events, memories, goals, plans, travel, factions, tasks, relationships, inventory, flags, generic entity attributes, and model/budget telemetry.

### Rule and simulation foundation

- RulePackage v1 is a strict, non-executable DSL.
- StateEngine copies the current state, validates proposals, and returns a new state plus warnings.
- JEV has a separate structured Provider API adapter.
- NPC plans, evidence-backed actions, presence checks, social interactions, directional relationships, and bounded group actions have code and tests.
- There are 13 backend test modules covering API, backup/restore, budget, migrations, JEV settings/simulation, prompts, rule engine, scene director, source indexing, source storage, state engine, and WorldBible.

These are meaningful foundations. The audit does not recommend a wholesale rewrite.

## 3. Architectural gaps that block a clean bottom-up foundation

### A. The domain model is only partially generic

`WorldState.entity_attributes` is described as generic, but the current bridge initializes only `character:<id>` and `faction:<id>` entities. Arbitrary devices, vehicles, items, buildings, and other world entities do not yet participate as first-class rule entities.

WorldState also mixes several concerns in one schema:

- generic world facts;
- character- and faction-specific systems;
- story progression;
- provider usage and budget telemetry.

The next design should define a small generic entity/component contract and optional domain extensions. It should also decide whether model-usage and budget telemetry belong in separate session/runtime metadata rather than the canonical game-world state.

### B. RulePackage v1 is a useful seed, not a complete universal action system

Current RulePackage v1 supports:

- integer, boolean, and label attributes;
- conditions: eq, ne, gte, lte;
- effects: set, add, transfer;
- actor/target binding, optional target, same-location checks;
- costs, success/failure effects, success percentage, and minutes.

It does not yet provide a common declarative mechanism for movement, item creation/removal, information disclosure/learning, relationship changes, scheduling, group membership, event triggers, or multi-entity actions. Some of these are implemented separately in StateEngine through specialized StateDelta proposal fields.

The rule engine is therefore genre-neutral in its current narrow domain, but not yet a complete universal action kernel.

### C. Player, NPC, and group actions use parallel execution paths

Player `rule_actions` enter RulePackage through StateEngine. NPC plan actions, NPC interactions, relationship changes, and faction actions have separate proposal models and validation/application logic.

The goal should not be to force every action into an identical payload. Instead, define one common action lifecycle and shared primitives, with specialized validators for domain-specific semantics:

1. identify trusted actor and target(s);
2. load authoritative state and relevant knowledge;
3. check permissions, presence, preconditions, and rule version;
4. calculate and reserve costs;
5. determine outcome;
6. apply effects atomically;
7. create causal event records;
8. update knowledge, memory, relationships, goals, and tasks;
9. commit state and turn history together.

### D. Runtime orchestration is concentrated in large modules

Current approximate source sizes:

- `state_engine.py`: 2,060 lines.
- `schemas.py`: 749 lines.
- `main.py`: 590 lines.
- `apps/web/src/App.tsx`: 1,634 lines.

The code is separated into files, but important domain and orchestration responsibilities remain concentrated. There is no dedicated application-level turn coordinator, explicit event dispatcher, or independent runtime scheduler module. `main.py` directly sequences routing, narrative generation, state application, social simulation, scene normalization, and persistence.

Refactor incrementally around stable contracts. Do not split files merely to create more files; split by ownership and change boundaries.

### E. The current JEV router is narrower than the later JEV-led design

The current player-action router only considers explicit action labels that are self-contained and do not require a target or same-location validation. If it cannot find such a candidate, it routes directly to the primary narrative model.

JEV social simulation separately batches selected NPC and group decisions. It is bounded and event/cooldown-driven.

This is not yet the later proposed design in which JEV is the primary low-cost decision router for most eligible decisions and escalates only complex cases to DeepSeek. The current code is a first routing slice, not evidence that the 80%+ target is achieved.

The architecture should define the routing policy, eligible task classes, confidence thresholds, escalation reasons, fallback behavior, and measurement telemetry before real-provider acceptance. During foundational work, use fake/test providers.

### F. Narrative and accepted world facts are not fully reconciled

`story_director.py` returns a StoryTurn and StateDelta together. The backend applies and validates the StateDelta afterward. If a proposed state change is rejected or filtered, the generated narration is not generally regenerated or reconciled against the accepted state.

This leaves a risk that text describes an action as successful while the authoritative state says it was blocked. The final runtime must make narrative output consistent with accepted transitions. Possible designs include a post-validation narration pass or a structured outcome-first pipeline; select one after defining the runtime contract.

### G. Story, memory, and event responsibilities are present but not yet cleanly separated

- StoryHooks, conflicts, tasks, and flags exist, but there is no dedicated StoryGraph for persistent nodes, prerequisites, branches, and endings.
- NPC memories exist as WorldState records linked to events, but there is no independent memory consolidation/retrieval service.
- World events exist in WorldState, but there is no explicit event-dispatch contract shared by all systems.
- Schedules and JEV simulation exist, but there is no separately owned runtime scheduler.
- There is no one-agent-per-NPC architecture. Current JEV batch decisions and shared character state are more cost-efficient; do not add per-NPC LLM agents without a clear need.

These are not necessarily missing standalone services. Define the contracts first, then decide which boundaries need separate modules.

### H. Local fallback is a demo path, not a generic simulation engine

The browser's `localRuntime.ts` and the backend's local story fallback contain a fixed sample scenario and the character Lyra. This is acceptable as a labelled demo fallback, but it must not be confused with the generic world runtime or used as evidence that arbitrary imported worlds are fully playable without a model.

Keep the no-API-key demo requirement, but separate demo fixtures from the authoritative generic domain engine.

### I. Rule-engine module documentation is stale

The module docstring in `rule_engine.py` still describes integration with WorldState as a separate step, while PR #31 has integrated player rule actions into StateEngine. Update the comment when this area is next modified.

## 4. Foundation contracts and bottom-up development sequence

The detailed F0 code-level contract is now documented in [FOUNDATION_CONTRACTS.md](FOUNDATION_CONTRACTS.md). It covers current import dependencies, module responsibilities, WorldBible / WorldState ownership, player / NPC / organization action paths, SQLite transaction boundaries, and the proposed target interfaces.

### F0 — Architecture contract and dependency audit

- Static source audit is complete for the 2026-11-30 main baseline.
- The first module dependency graph and state ownership matrix are documented.
- The persistent and stateless turn paths are compared.
- The NPC / faction simulation and RulePackage action paths are documented.
- SQLite creation, turn commit, optimistic concurrency and backup boundaries are documented.
- Proposed defaults and unresolved architecture decisions are explicitly marked.
- **F0 is not closed until the user reviews and freezes the proposed decisions.**
- Do not add gameplay features or perform destructive schema migrations during this review.

### F1 — Generic domain / data kernel

- Define stable Entity IDs, EntityRef, entity definitions and entity state.
- Define typed attributes and optional components.
- Define location, time, resources, relationships, knowledge, memory, goals, plans, tasks, groups and events.
- Keep WorldBible static definitions separate from WorldState dynamic facts.
- Preserve the existing WorldState v11 wire format through compatibility adapters while introducing versioned migrations.
- Decide and migrate technical usage / budget telemetry out of diegetic world facts.

### F2 — Universal action and rule kernel

- Define a common ActionEnvelope with typed action payloads.
- Reuse common actor, target, participant, location, permission, knowledge, evidence and version validation.
- Keep domain-specific validators for NPC plans, group membership, trade conservation and relationship direction.
- Extend the restricted RulePackage DSL only with explicitly specified and tested operations.
- Preserve atomic action rollback and deterministic replay.
- Keep a compatibility facade while existing StateDelta callers migrate.

### F3 — State-transition and persistence runtime

- Establish one StateTransitionService for accepted game facts.
- Make JEV Simulation and StoryDirector return proposals rather than directly applying state.
- Define accepted event IDs, causal references, knowledge scope and idempotency.
- Keep the WorldState snapshot, turn record, history and current turn transactionally consistent.
- Add request idempotency and concurrent turn submission tests.
- Ensure narration cannot contradict a blocked or rejected state proposal.
- Preserve SQLite and local-save compatibility.

### F4 — Runtime coordination and decision routing

- Introduce TurnCoordinator and remove duplicated business orchestration from the two turn endpoints.
- Separate local deterministic pre-filtering, JEV structured decisions and DeepSeek escalation.
- Define Provider Ports and mock clients so routing can be verified without real credentials.
- Keep event scheduling bounded and story-relevant.
- Batch related decisions; do not create one model call per NPC by default.

### F5 — World compilation and genre profiles

- Improve chapter-level extraction, entity resolution, event timelines and provenance.
- Define versioned World Profiles and optional genre RulePackages.
- Distinguish source facts, inference, creative additions and unresolved questions.
- Keep all genres on the same domain contracts.

### F6 — Character continuity and bounded groups

- Build personality, goals, knowledge, memory, beliefs, schedules, plans and relationships on the shared domain kernel.
- Reuse the common action lifecycle for NPC and group actions.
- Wake only story-relevant characters and groups.
- Keep organization simulation bounded; do not create whole-world population or macroeconomic simulation.

### F7 — Story graph and narrative consistency

- Define StoryGraph, nodes, branches, prerequisites, conflicts, hooks and endings.
- Tie plot progression to accepted events and WorldState.
- Enforce character knowledge boundaries.
- Ensure narration is consistent with accepted state transitions.

### F8 — Player-facing game integration

- Complete world creation, review, protagonist / entry selection, exploration, dialogue, contextual choices and free-form actions.
- Complete save, resume, delete, backup and restore flows.
- Keep a complete deterministic local demo without real model credentials or formal art assets.

### F9 — Cross-genre and long-run verification

- Verify at least five materially different genres using the same kernel.
- Run 10–20+ continuous turns per genre.
- Test state invariants, knowledge boundaries, causal links, action failures, migration, backup and restore.
- Verify there are no genre-specific assumptions in the generic core.

### F10 — Real model acceptance (final stage)

- Verify actual DeepSeek and JEV endpoints, model IDs, permissions and response protocols.
- Measure real usage, cached input tokens, latency, routing distribution and provider bills.
- Test rate limits, malformed responses, timeout, network loss and fallback.
- Do not treat historical JEV coverage targets as measured results.

### F11 — Visual system completion (final stage)

- Complete formal 16:9 backgrounds, static character art, expression variants, CG and scene transitions.
- Keep V1 independent of Live2D, voice, music and video animation unless the user changes the product scope.

## 5. Audit conclusion

The repository already has valuable code for local operation, SQLite persistence, WorldBible, source indexing, WorldState, deterministic validation, JEV batching, and scene presentation. The problem is not an absence of code. The main architectural debt is that the generic domain kernel, common action lifecycle, and runtime orchestration are not yet fully unified.

The first-round F0 audit is now documented in [FOUNDATION_CONTRACTS.md](FOUNDATION_CONTRACTS.md). F0 remains pending user review and freeze of the proposed decisions; after that, proceed to F1–F3. Do not resume feature expansion until those contracts are clear. Do not rewrite the repository wholesale; preserve working behavior and tests while extracting and strengthening boundaries.
