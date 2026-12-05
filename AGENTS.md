# Project Eden — Engineering Rules

## 1. Mandatory project continuity protocol

This repository is the long-term source of truth for Project Eden. Chat-window memory is not a substitute for repository documentation.

Before starting or resuming work, the one active ordinary ChatGPT chat must:

1. Read the current snapshot in docs/PROJECT_STATUS.md and ACTIVE_WORK.md.
2. Read AGENTS.md, the relevant sections of docs/PROJECT_MASTER_PLAN.md and docs/ROADMAP.md, and only the contracts / subsystem documents needed for the current feature.
3. Verify the local repository, current branch, local HEAD, origin, uncommitted changes, unpushed commits, and the latest remote main SHA.
4. Inspect only the relevant source, consumers, tests, and existing feature branches / PRs.
5. Resume the single active feature under master plan §0.16 and docs/CHAT_WORKFLOW.md; do not restart completed work or assume historical snapshots are current.

The one active ordinary ChatGPT chat is the sole code-writing, testing-file-writing, documentation-writing and Git execution authority. No other agent or chat may develop or write Project Eden concurrently.

### Authority and change control

- PROJECT_MASTER_PLAN.md is authoritative for product scope, architecture principles, non-goals, and phase order.
- AGENTS.md and docs/CHAT_WORKFLOW.md define the current execution protocol; docs/OPENCODE_WORKFLOW.md is restricted to OpenCode's local acceptance role.
- PROJECT_STATUS.md records formal project status; ACTIVE_WORK.md records the current resumable task.
- ROADMAP.md is the execution view of the master plan and cannot independently change priorities.
- Source code, local test results, Git history, and exact commit SHAs are implementation evidence. GitHub Actions may run automatically, but they are not the project's validation gate.
- The current ordinary ChatGPT chat is both the sole implementation writer and the final architecture / technical-contract authority. OpenCode does not implement or repair code; it performs only read-only local acceptance on complete frozen candidates.
- If a new explicit user decision conflicts with historical documentation, preserve the historical record, update the authoritative plan and dependent workflow documents, and follow the latest user decision.
- Do not treat an assistant proposal, a historical chat summary, a mock, or a documentation statement as proof of implemented capability.
- Preserve the story-first product scope and formal phase order. A new workflow does not authorize an unapproved whole-world grand-strategy simulator.

### Authorized execution and acceptance

The current ChatGPT chat may decide routine implementation details within the approved architecture. Product-scope changes or unresolved authority / schema contracts must be escalated to the user. OpenCode has no implementation decision rights.

A feature is complete only when its production behavior is implemented, necessary Windows-local validation has actually run, the exact code diff has been reviewed by ChatGPT, and its Git checkpoint / backup is recorded. A bottom-layer capability without a real downstream consumer must be labelled "底层功能已实现，集成待完成". Never claim a partial feature or phase is complete.

### End-of-session handoff — required

Before ending or switching the active ChatGPT chat window, that chat must update ACTIVE_WORK.md with:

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

## 6. Sole-chat development, local acceptance and GitHub backup

The binding workflow is [docs/CHAT_WORKFLOW.md](docs/CHAT_WORKFLOW.md).

- The one active ordinary ChatGPT chat is the only party permitted to modify source code, tests, project documentation, Git branches and commits. Develop one complete feature at a time.
- Do not use ChatGPT Work, Workbench, Codex, Codex development tasks or Codex coding quota. Do not delegate development or repairs to OpenCode, another agent or another chat.
- OpenCode is acceptance-only. It may synchronize and verify the exact SHA of a complete candidate, then execute the precise Windows-local acceptance commands supplied by the ChatGPT chat. It may not edit, generate, delete or format source, tests, config or docs; apply patches; change dependencies; create commits, branches or PRs; push or merge.
- Do not hand incomplete subtask commits or intermediate checkpoints to OpenCode. Only a complete feature with exact SHA, full file list, acceptance commands and success criteria is eligible.
- If local acceptance fails, OpenCode reports exact commands, exit codes, test counts, failing test names and original logs, then stops. The ChatGPT chat alone modifies code/tests/docs and issues a new candidate SHA for re-test.
- Never overwrite a dirty or unknown local worktree. Use an isolated worktree or safe copy; do not run `reset --hard`, `git clean` or destructive checkout. Use fake/mock providers, synthetic data and temporary databases. Never access or export secrets, real novels or real player saves.
- GitHub is for remote backup, delivery, branches, commits and history—not functional acceptance. Do not manually dispatch or wait for GitHub Actions, and do not use green CI as the acceptance condition. Existing Actions may run automatically; do not delete workflows or weaken branch protection to suppress them.
- Do not push feature implementation directly to `main`, force-push or overwrite other commits. If a platform rule prevents an operation, preserve the candidate and report the constraint.
- Do not claim recurring monitoring is enabled unless a scheduled task was actually created and verified.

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


## 9. Feature-first and serial execution

- One complete feature at a time. Define its functional boundary, dependencies, actual consumers, file scope and full local acceptance criteria before implementation. Do not start unrelated features while the current one remains incomplete.
- Player-visible gameplay and hidden executable capabilities have equal eligibility. Bottom-layer simulation, URE/NPL mathematics, condition evaluation, rules, scheduling, state settlement, persistence, adapters and module combinations count when they add real runnable behavior for a defined game purpose.
- Preserve the full approved feature scope and phase order. Do not mark partial work complete, and do not expand into unrelated systems such as organization autonomy without explicit authorization for the active feature.
- Continue making meaningful progress; do not impose an arbitrary two-hour stop. If two evidence-backed attempts at the same repair fail, stop repeating the same approach and ask the current chat/user for a redesigned or simplified path.
- Keep the formal route F8 → URE2 → NPL2 → F9 → F11 → F10. F9 requires formal URE2 and NPL2 exits; F11 precedes F10. No live game provider or real player-save validation before the approved F10 gate.
- Keep the product story-first and bounded to story-relevant characters, places, events and groups. Production, politics, conflict and battle simulation must serve that scope.
- The current ChatGPT chat owns any project asset manifests or integration changes. OpenCode may not save, rename, transform or integrate project assets because its permission is limited to read-only acceptance.

## 10. ChatGPT chat-channel and recovery rules

- All design, architecture, implementation, source/test/documentation edits and Git writes must occur in one ordinary ChatGPT chat window.
- Never use ChatGPT Work, Workbench, Codex or Codex development tasks as a fallback. Never delegate implementation to OpenCode or another agent/chat.
- The current chat remains the sole developer. If it genuinely disconnects, errors, reaches its context limit or cannot reliably send/read messages, first preserve the exact Git checkpoint and update ACTIVE_WORK.md with feature ID, scope, approved contracts, branch/Base/Head SHA, exact files/diff, tests, evidence, blockers and next action. Only after the old chat has stopped writing may one new ordinary chat continue.
- A new chat is a continuity handoff, not a new feature or new project. Do not reset, discard or redesign accepted work.
- OpenCode may be invoked only after the current chat issues a complete frozen feature candidate. Its role is limited to safe local synchronization and execution of supplied acceptance commands; it must not modify any project file or Git ref.
- Every complete feature handoff must include exact SHA, exact file paths, test commands and evidence. Intermediate commits are not local-acceptance handoffs.
- If local acceptance finds a defect, return the exact failure evidence to the current chat. Only the current chat may repair and publish the next SHA.

