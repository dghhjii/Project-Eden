# Project Eden: Origin, Product Invariants, and Architecture Decisions

> Status: reconstructed from available prior conversation records through 2026-11-30. This is a historical decision record, not a verbatim transcript.
> Authority: [PROJECT_MASTER_PLAN.md](PROJECT_MASTER_PLAN.md) supersedes this summary for current product scope, architecture, and development order. [PROJECT_STATUS.md](PROJECT_STATUS.md) records the current handoff state. Use this file only for historical context and decision evolution.
> Purpose: preserve project intent across chat-window handoffs and prevent repeated redesign.
> Current implementation truth: the GitHub repository. Product intent and user decisions are recorded here.

## 1. Product identity

Project Eden is an AI-native, 2D Galgame experience that turns an arbitrary novel, supplied world setting, or original premise into a playable interactive world.

The player may enter as an original character or, where appropriate, an existing character. The player explores locations, talks to people, makes choices, enters free-form actions, and can alter relationships, events, character fates, plot direction, and endings.

The Galgame format is the presentation and interaction form. It must not constrain the underlying world model to one genre or one fixed set of mechanics.

### Explicitly out of scope

Eden is not a Crusader Kings-style grand-strategy or whole-world population simulator. A story may be centered on a few locations and a limited cast. National, political, economic, or global conditions may exist as background context, but only the people, places, groups, and events relevant to the player's story need active simulation.

Do not build full population simulation, complete national governance, macro-economics, industrial supply chains, civilization evolution, or continuous minute-by-minute simulation of every NPC unless a later product decision explicitly requires one of these.

## 2. Product invariants confirmed in prior discussions

1. **Arbitrary genres.** The same core must support fantasy, magic, cultivation, science fiction, modern urban stories, campus life, romance, survival, mystery, and mixed settings.
2. **Novel/world ingestion.** The player can import a novel or describe an original setting. TXT and Markdown are the initial source formats.
3. **Canon provenance.** The world compiler should distinguish source facts, reasonable inferences, and creative additions. A generated claim must not silently become a verified canon fact.
4. **Player agency.** The player can explore, interact, choose, and enter free-form actions; the story is not restricted to a fixed visual-novel choice tree.
5. **Character continuity.** Relevant NPCs should have distinct personalities, knowledge boundaries, memories, goals, relationships, and plausible autonomous actions.
6. **Bounded simulation.** Simulate only the cast, locations, groups, and events that matter to the current story.
7. **One source of world truth.** The authoritative world state is owned by the world engine. Models propose; trusted code validates and applies.
8. **No model-authored facts by assertion.** A narration sentence alone cannot make an event true. A rejected or blocked state proposal must not be presented as an accomplished fact.
9. **Local-first deployment.** The application runs on the user's Windows computer and is accessed through a local browser. No Eden cloud deployment is required.
10. **V1 presentation target.** Premium 16:9 presentation, static character artwork, and no voice/audio dependency. Formal art production and visual polish are deferred to the final stage.

## 3. Architectural inspiration and accepted boundary

The original architecture discussion explored combining:

- WorldLines / NeonRP-style world rules, state ownership, action validation, and deterministic execution.
- ChatVerse-style Director, Narrator, and Actor orchestration for character behavior and story presentation.

The accepted principle was the separation of the authoritative world engine from the AI orchestration/narrative layer:

- The world engine owns canonical state and rule adjudication.
- AI components propose actions, decisions, dialogue, and narrative.
- Trusted code validates proposals against current state, rules, knowledge, permissions, location, and resources.
- Accepted transitions update the single authoritative state.
- Event records may provide causal history and narrative projection, but must not become a second independent source of truth.

The names Director, Narrator, Actor, Character Agent, World Director, Memory Engine, Story Graph, and Scene Graph were discussed as useful responsibility boundaries. Not every name was confirmed as a separate service or class. Do not create one microservice or one LLM agent per role merely to mirror terminology.

## 4. Evolution of the model-routing strategy

The model strategy evolved during 2026-11-29.

### Earlier cost-tier proposal

The first cost-control proposal was:

- DeepSeek for important NPCs, complex dialogue, and major plot reasoning.
- JEV for batches of secondary-NPC and relevant group/faction decisions.
- Deterministic local rules for routine actions, time, resources, schedules, and state changes.

The user briefly considered dropping JEV because of uncertainty about plan availability, then chose to keep the JEV path after reconsidering availability. Actual entitlement and live API access were not verified by that discussion.

### Later JEV-led routing proposal

Later that evening, the user proposed that JEV should handle the large majority of routine decisions (the conversation mentioned an 80%+ target) and act as the decision router that decides when a task should be escalated to DeepSeek.

The resulting architectural direction is:

1. Local deterministic rules pre-filter and directly resolve fully specified, safe, deterministic actions.
2. JEV performs low-cost structured decisions, batch assessments, and routing for eligible tasks.
3. DeepSeek is escalated to for complex reasoning, ambiguous actions, high-value character dialogue, major plot decisions, and tasks requiring richer narrative reasoning.
4. The deterministic world engine validates and applies all resulting state changes.

The 80%+ figure is a design target discussed by the user, not a measured result or a fixed acceptance threshold. It must not be described as achieved. The intended division is based on task complexity and required capability, not solely on whether an NPC is labelled core or secondary.

### Provider verification

The codebase contains separate DeepSeek-compatible and TypeSafe/JEV adapters. Real provider connectivity, plan entitlement, response compatibility, cache-hit rates, latency, and billing have not been established by the repository's unit tests. Live model acceptance is deferred until the final stage.

## 5. Genre-neutral rules: common semantics, optional mechanics

The user explicitly rejected a medieval-specific rules engine. Different worlds may share underlying structures while using different labels, attributes, parameters, and rules.

The shared kernel should model reusable concepts such as:

- entities and identity;
- typed attributes and state;
- locations and spatial presence;
- world time and schedules;
- resources and inventory;
- actions, targets, permissions, and preconditions;
- costs, outcomes, and effects;
- relationships;
- knowledge and memory;
- goals, plans, and tasks;
- groups/organizations where present;
- events and causal references.

A shared data structure does not imply that all genres must use the same gameplay mechanics. Magic, combat, school timetables, spacecraft systems, survival needs, and similar genre-specific systems should be optional rule packages.

The following atomic-operation vocabulary was proposed during earlier design work for evaluation, not finalized as a complete specification: CHECK, ADD, SUBTRACT, SET, TRANSFER, MOVE, COMPARE, CHANCE, UNLOCK, JOIN, LEAVE, RELATE, LEARN, REVEAL, TRIGGER, SCHEDULE, CREATE, and REMOVE. Extend the rule DSL only after defining semantics, validation, migration, and cross-genre tests.

## 6. Model cost and prompt-cache constraints

The initial model plan centered on DeepSeek V4.1 Flash through the user's configured Command gateway. The user emphasized reducing cost through high prompt-cache reuse.

Preserve these design constraints:

- stable, byte-consistent system and world prefixes;
- invariant instructions before stable world context;
- dynamic state and player action at the end;
- bounded recent history instead of resending the full transcript;
- event-driven and batched decisions instead of one model call per NPC;
- local deterministic execution wherever a rule is sufficient;
- no claims of cache hits unless the provider reports them.

## 7. Deployment and development workflow

### Runtime

- Windows local application.
- Browser access, normally through localhost.
- Simplified Chinese UI.
- React + TypeScript + PixiJS frontend.
- FastAPI backend.
- SQLite and local files.
- No cloud-hosted Eden game server.

### Development workflow

The user expects development to continue in ChatGPT chat mode against the GitHub repository. Do not silently switch the main work to Work, Codex, or another environment. ChatGPT is expected to inspect the repository, make code/document changes through GitHub, and preserve continuity between chat windows. Codex may be used for later verification when the user chooses.

Follow the repository's engineering rules: use small, reviewable branches and pull requests; do not push feature work directly to main.

## 8. Current priority decision

The latest development correction is to work bottom-up. Do not start by expanding the playable loop or adding more game features before the lower-level contracts are stable.

The working order is:

1. audit and stabilize the technical foundation and module boundaries;
2. stabilize the generic domain/data kernel;
3. complete the common rule and action execution kernel;
4. complete the authoritative state-transition, event, and persistence runtime;
5. define the model-decision and scheduling interfaces using test doubles;
6. build higher-level character, relationship, inventory, task, group, and story systems;
7. integrate the player-facing game loop;
8. validate multiple genres and long-running saves;
9. perform real model-provider acceptance last;
10. complete the visual system and formal art production last.

The precise module decomposition must be derived from the code audit. The L0-Lx labels are a planning aid, not a requirement to create unnecessary abstractions.

## 9. Source-of-truth policy for future handoffs

- Product intent and confirmed decisions: this document.
- Current technical architecture and code status: repository source and tests, not old chat summaries.
- Development order: ROADMAP.md.
- Technical gaps and audit evidence: ARCHITECTURE_AUDIT_2026-11-30.md.
- Current implementation changes: Git history and merged pull requests.

When a new chat starts, read this document, ROADMAP.md, ARCHITECTURE.md, AGENTS.md, the current audit, and the latest Git history before changing code. Clearly distinguish confirmed decisions, proposed designs, implemented behavior, and unverified assumptions.
