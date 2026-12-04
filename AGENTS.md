# Project Eden — Engineering Rules

## 1. Mandatory project continuity protocol

This repository is the long-term source of truth for Project Eden. Chat-window memory is not a substitute for repository documentation.

Before starting or resuming work, OpenCode must:

1. Read the current snapshot in docs/PROJECT_STATUS.md and ACTIVE_WORK.md.
2. Read AGENTS.md, the relevant sections of docs/PROJECT_MASTER_PLAN.md and docs/ROADMAP.md, and only the contracts / subsystem documents needed for the current feature.
3. Verify the local repository, current branch, local HEAD, origin, uncommitted changes, unpushed commits, and the latest remote main SHA.
4. Inspect only the relevant source, consumers, tests, and existing feature branches / PRs.
5. Resume the single active feature under master plan §0.15; do not restart completed work or assume historical snapshots are current.

OpenCode is the sole code-writing and execution agent. Do not use the former A/B/C/D/E five-window parallel workflow. Do not allow multiple agents or chats to write the same project concurrently.

### Authority and change control

- PROJECT_MASTER_PLAN.md is authoritative for product scope, architecture principles, non-goals, and phase order.
- AGENTS.md and docs/OPENCODE_WORKFLOW.md define the current execution protocol.
- PROJECT_STATUS.md records formal project status; ACTIVE_WORK.md records the current resumable task.
- ROADMAP.md is the execution view of the master plan and cannot independently change priorities.
- Source code, local test results, Git history, and exact commit SHAs are implementation evidence. GitHub Actions may run automatically, but they are not the project's validation gate.
- ChatGPT in an ordinary chat window is the final architecture and technical-contract authority. OpenCode / DeepSeek implements the approved design and submits real code for review.
- If a new explicit user decision conflicts with historical documentation, preserve the historical record, update the authoritative plan and dependent workflow documents, and follow the latest user decision.
- Do not treat an assistant proposal, a historical chat summary, a mock, or a documentation statement as proof of implemented capability.
- Preserve the story-first product scope and formal phase order. A new workflow does not authorize an unapproved whole-world grand-strategy simulator.

### Authorized execution and acceptance

Routine implementation details may be decided by OpenCode within the approved architecture. Ask ChatGPT before changing public interfaces, mathematical contracts, database / save schemas, authority boundaries, cross-module state semantics, or formal phase scope.

A feature is complete only when its production behavior is implemented, necessary Windows-local validation has actually run, the exact code diff has been reviewed by ChatGPT, and its Git checkpoint / backup is recorded. A bottom-layer capability without a real downstream consumer must be labelled "底层功能已实现，集成待完成". Never claim a partial feature or phase is complete.

### End-of-session handoff — required

Before ending or switching a ChatGPT chat window, OpenCode must update ACTIVE_WORK.md with:

- feature ID and scope;
- original start time (informational only; no fixed two-hour stop);
- current branch, base SHA, and head SHA;
- changed and uncommitted files;
- completed behavior;
- local tests run and exact results;
- ChatGPT architecture decisions and last review result;
- unresolved questions and next concrete action.

Keep the handoff concise and factual. Never claim a write, test, push, or review succeeded unless the tool result confirms it.

## 2. Product invariants

- Project Eden is a story-first, AI-native 2D Galgame for arbitrary novel / world settings.
- It is not a Crusader Kings-style whole-world or grand-strategy simulator.
- Simulate only story-relevant characters, locations, events, and groups.
- The same genre-neutral core must support fantasy, science fiction, modern, campus romance, survival, and mixed settings.
- The player can use both contextual choices and free-form actions.
- V1 presentation is premium and widescreen (16:9).
- Character artwork is static in V1. Do not add skeletal animation, Live2D, or video animation without a product decision.
- V1 has no voice or audio dependency.
- A playable demo must remain available without an API key.
- Formal visual asset completion (F11) precedes real model acceptance (F10), which is the last stage. No live provider validation until F11, including portrait acceptance, has formally passed.

## 3. Architecture boundaries

- WorldBible stores relatively stable world definitions and source provenance.
- WorldState is the single authoritative dynamic state for one save.
- Accepted events provide causal history and knowledge evidence; they are not a second conflicting source of truth.
- AI models propose actions and narrative; trusted backend code validates and applies all world-state changes.
- React owns navigation, forms, dialogue UI, choices, and accessibility.
- PixiJS owns the atmospheric 2D stage layer and future scene composition; it does not own story state.
- The API owns world compilation, story direction, prompt construction, rule/state execution, and model-provider integration.
- Provider credentials are backend-only environment variables. Never expose them through Vite variables, source files, fixtures, logs, or browser storage.
- Validate every model-produced object against Pydantic schemas and world-state rules before accepting it.
- Keep a deterministic local fallback so UI and game flow remain testable without a model provider.
- Do not create one LLM agent or one chat-model call per NPC by default.
- Use event-driven and bounded simulation; do not add an always-running whole-world scheduler.

## 4. Model roles and cost rules

- Local deterministic rules should resolve fully specified actions without a model.
- JEV is the intended low-cost structured decision and routing layer for eligible routine decisions; it does not generate dialogue or narration.
- DeepSeek is the higher-capability escalation and narrative model for complex, ambiguous, high-impact, or natural-language tasks.
- The historical 80%+ JEV share is a target for eligible structured decisions, not a measured result or a fixed share of all requests.
- Keep system prompts versioned and byte-stable between calls.
- Put invariant instructions first, stable world context second, and changing player state/action last.
- Bound recent history; do not resend the full transcript by default.
- Avoid timestamps, random IDs, or per-turn formatting changes inside cacheable prompt prefixes.
- Treat provider cache fields as optional telemetry. Do not claim a cache hit unless the provider reports it.
- Do not add undocumented cache-control parameters.
- Use mock providers through F11. Live provider validation is deferred to the last stage, F10, only after formal F11 acceptance.

## 5. Development order and scope discipline

Follow F0–F11 in `docs/PROJECT_MASTER_PLAN.md` and `docs/ROADMAP.md`. The current order is bottom-up:

- F0 architecture contracts;
- F1 generic domain/data kernel;
- F2 common action/rule kernel;
- F3 authoritative state/event/persistence runtime;
- F4 runtime coordination and mock decision routing;
- F5 world compiler and genre profiles;
- F6 character and bounded group systems;
- F7 story graph and narrative consistency (full formal exit required before URE);
- URE objective mathematical resolution (formal acceptance required before NPL);
- NPL narrative primitive library and bounded declarative Narrative DSL ([formal finite exit #265](https://github.com/dghhjii/Project-Eden/pull/265#issuecomment-7360320165); see [NPL finite plan](docs/NARRATIVE_PRIMITIVE_LIBRARY_PLAN.md));
- F8 player-facing game integration ([formal finite exit #266](https://github.com/dghhjii/Project-Eden/pull/266#issuecomment-7364637799); [F8 execution plan](docs/F8_PLAYER_INTEGRATION_PLAN.md));
- URE 2.0 mandatory expansion after formal F8 exit, [U01–U12 architecture and functional matrix](docs/URE_2_ARCHITECTURE.md);
- NPL 2.0 mandatory expansion follows URE 2.0 in the approved serial phase route, [N01–N15 architecture and functional matrix](docs/NPL_2_ARCHITECTURE.md);
- F9 cross-genre and long-run verification (blocked until both expansions formally exit);
- F11 visual system completion (including modular portrait acceptance);
- F10 real model acceptance (last; blocked until formal F11 acceptance).

Prioritize by newly executable system behavior, real dependencies / critical-path value, Ready status, and bounded deliverability—not by presentation layer. Player-visible gameplay and bottom-layer capabilities are equally eligible feature work. A backend or simulation engine, URE / NPL mathematical kernel, condition evaluator, rule engine, scheduler, state-settlement or persistence path, module adapter, or module combination counts as feature development when it adds explicit runnable behavior under a stable / frozen contract with focused synthetic or real-consumer proof. UI visibility is neither an eligibility requirement nor a priority gate. Distinguish a standalone tested capability from one wired into an actual gameplay consumer; mark integration pending until the real consumer is connected. Build only the minimum stable contract needed by the feature; if a lower-level dependency is difficult, use a simpler implementation, a bounded fallback, or a disabled / feature-flagged path and continue with unrelated work. Do not let architectural perfection or an optional contract gap block all feature development. Do not add abstractions without a concrete consumer, ownership boundary, and focused test. Preserve working code and old-save compatibility; do not rewrite the repository wholesale.

## 6. OpenCode, local validation, and GitHub backup

- Use ChatGPT ordinary chat windows only. ChatGPT Work, Workbench, Codex, and Codex development workspaces are prohibited.
- OpenCode + DeepSeek 4.1 Flash is the sole project code-execution agent. ChatGPT ordinary chat is the final architecture, algorithm, interface-contract, and code-review authority.
- Implement one primary feature at a time. Do not run parallel feature-writing windows or let multiple agents edit the repository concurrently.
- Ask ChatGPT during implementation when a genuine architecture / contract issue appears. Submit the complete real diff for final review when the feature slice is ready.
- Perform development and daily validation in the user's Windows checkout at D:\BaiduNetdiskDownload\Project Eden. Verify the actual checkout before assuming the path, branch, or files are current.
- Run relevant backend pytest, frontend typecheck / build, database, persistence, and Windows integration tests locally according to the repository's actual scripts. Use synthetic data, temporary databases, and fake / mock providers.
- GitHub is for remote backup, version history, branches, commits, and meaningful feature PRs—not validation. Do not manually dispatch GitHub Actions, do not wait for Actions, and do not use green GitHub CI as the acceptance condition. Existing workflows may trigger automatically; do not disable or rewrite them merely to suppress runs.
- Never bypass branch protection, required approvals, or platform permissions. If a required platform check blocks a merge, preserve the locally validated feature branch and report the blocker; do not weaken repository settings.
- Create a feature branch from a freshly verified base. Commit meaningful local checkpoints, including WIP checkpoints when useful, and push them to the same feature branch for remote backup. Never force-push, overwrite another commit, or push feature code directly to main.
- Use a PR for a meaningful completed feature / integration slice, not for every tiny edit. Merge only after local validation and ChatGPT review, and only when repository permissions allow without bypassing protections.
- Before any write or push, inspect current main, the target branch head, local dirty state, and relevant open PRs. Preserve all uncommitted and historical work.
- Do not commit generated binaries, user novels, secrets, API keys, or private source material.

## 7. Quality gates

- Frontend changes must pass TypeScript typecheck and production build.
- Backend changes must pass pytest.
- Windows runtime / persistence changes must pass the relevant Windows integration checks.
- Add tests for prompt-prefix stability and cache-usage parsing when changing AI infrastructure.
- Add migration and old-save compatibility tests when changing WorldState or persistence schemas.
- Keep UI copy in Simplified Chinese unless the user requests otherwise; code identifiers and technical implementation docs remain in English.
- Mark mock behavior clearly; never present deterministic fallback as a live LLM response.
- Do not claim a cloud deployment is live; Eden is local-first and has no approved cloud game server.

## 8. Conflict-resolution checklist

Before implementing a task, verify:

1. Which F0–F11 phase owns it?
2. Are its prerequisite contracts stable?
3. Does it preserve genre neutrality and bounded story simulation?
4. Does it reuse the authoritative WorldState and common action lifecycle?
5. Does it avoid unnecessary NPCs, model calls, and macro-simulation?
6. What exact test proves completion?

If these cannot be answered, audit or clarify first; do not start coding.


## 9. OpenCode serial workflow and feature-first principle

- One primary feature is implemented at a time. Complete, locally validate, and obtain ChatGPT's final review for the current feature before beginning the next primary feature.
- Player-visible gameplay and hidden executable capabilities have equal feature eligibility. Bottom-layer simulation, URE / NPL mathematics, condition evaluation, rules, scheduling, state settlement, persistence, adapters, and module combinations count when they add real runnable behavior for a defined game purpose.
- Prefer actual feature progress and useful behavior. The 80/20 rule is a soft principle only: feature design and implementation take priority, but there is no fixed percentage cap on necessary testing or review.
- The two-hour hard stop is cancelled. There is no fixed maximum duration for a feature. Continue complex work while it is making meaningful progress. If two evidence-backed attempts at the same repair fail, stop repeating the same approach and ask ChatGPT for a redesigned or simplified solution; this is not an automatic feature-abandonment rule.
- URE2-U05 is restored to development eligibility. The former ABANDONED / PARTIALLY RETAINED decision is historical and superseded. Preserve all previous U05 code, branches, PRs, tests, and failure evidence; reassess the unfinished scope against current code and dependencies before implementation. Restoration does not mean U05 is complete or automatically the next task.
- Keep the formal route F8 → URE2 → NPL2 → F9 → F11 → F10. URE2 includes U01–U12, including U05; NPL2 includes N01–N15. F9 requires formal URE2 and NPL2 exits; F11 precedes F10. No live game provider or real player-save validation before the approved F10 gate.
- Use ChatGPT image generation available in the ordinary chat UI for original art, subject to the account's actual usage limits. Do not assume unlimited free quota and do not call paid image APIs without explicit user authorization. OpenCode organizes, saves, validates, and integrates assets; if it cannot retrieve an image from the UI, ask the user for the generated file rather than inventing a path.
- Keep the product story-first and bounded to story-relevant characters, places, events, and groups. Support relevant production, politics, conflict, and battle simulation without silently changing the approved product into a whole-world grand-strategy simulator.
- Maintain ACTIVE_WORK.md for recovery and ASSET_MANIFEST.md for generated assets when the repository does not already have an equivalent authoritative file.

## 10. ChatGPT chat-channel and recovery rules

- All ChatGPT architecture and review work must occur in an ordinary ChatGPT chat window.
- If the current chat fails, disconnects, reaches its context limit, or cannot reliably send / read messages, save the local code and ACTIVE_WORK.md, then open a new ordinary ChatGPT chat window.
- Send the new chat the feature ID, scope, original start record, current branch and SHAs, exact diff or relevant code, tests, approved architecture decisions, review history, blockers, and next action.
- A new chat window is a continuity handoff, not a new project or a new feature. Do not reset the task, discard work, or redesign frozen contracts.
- Never switch to ChatGPT Work, Workbench, or Codex as a fallback.
- **CORE PRINCIPLE (the user stated it explicitly): contacting the architect is not optional.** Every finished feature must be handed to the architect with reviewable coordinates: SHA plus the exact file paths plus the evidence. A SHA alone is not reviewable. Writing findings into a document and continuing to develop is NOT a substitute for contacting the architect - that is unilateral decision-making while the architect is absent, which is exactly what this protocol exists to prevent.
- **A browser accessibility tree being empty is not a reason to stop.** Reading the page is one attempt, not the only one: try writing into the composer (fill / press), a refreshed tab, and a brand-new ordinary chat window. Converting "I cannot read this page" into "the channel is unavailable" and then offering the user a manual relay is a substitution of excuses for the required action.
- **While a question is awaiting an architect ruling, only undisputed work is allowed**: fixing real defects, adding evidence, and adding refusal-style safeguards. Do not choose a disputed contract on the architect's behalf (audit semantics, authority source, product boundaries, which value is authoritative).


