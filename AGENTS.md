# Project Eden — Engineering Rules

## 1. Mandatory project continuity protocol

This repository is the long-term source of truth for Project Eden. Chat-window memory is not a substitute for repository documentation.

Before starting or resuming work, the single ordinary ChatGPT development chat and OpenCode (for local acceptance only) must check the facts available to their respective tools:

1. Read the current snapshot in docs/PROJECT_STATUS.md and ACTIVE_WORK.md.
2. Read AGENTS.md, the relevant sections of docs/PROJECT_MASTER_PLAN.md and docs/ROADMAP.md, and only the contracts / subsystem documents needed for the current feature.
3. Verify the local repository, current branch, local HEAD, origin, uncommitted changes, unpushed commits, and the latest remote main SHA.
4. Inspect only the relevant source, consumers, tests, and existing feature branches / PRs.
5. Resume the single active feature under master plan §0.16; do not restart completed work or assume historical snapshots are current.

One ordinary ChatGPT chat is the sole developer and sole writer of all project source, tests, documentation, configuration, assets and Git commits. OpenCode is a read-only Windows-local acceptance runner only. It must not edit any project file, apply patches, change dependencies, create commits/branches/PRs, push or merge. Do not use the former A/B/C/D/E five-window parallel workflow or allow multiple development chats.

### Authority and change control

- PROJECT_MASTER_PLAN.md is authoritative for product scope, architecture principles, non-goals, and phase order.
- AGENTS.md and docs/OPENCODE_WORKFLOW.md define the current execution protocol.
- PROJECT_STATUS.md records formal project status; ACTIVE_WORK.md records the current resumable task.
- ROADMAP.md is the execution view of the master plan and cannot independently change priorities.
- Source code, local test results, Git history, and exact commit SHAs are implementation evidence. GitHub Actions may run automatically, but they are not the project's validation gate.
- ChatGPT in one ordinary chat owns architecture, implementation, repair, and delivery. OpenCode safely syncs the exact frozen candidate, runs local acceptance, and returns actual evidence to that chat. No Codex task or coding quota may be used.
- If a new explicit user decision conflicts with historical documentation, preserve the historical record, update the authoritative plan and dependent workflow documents, and follow the latest user decision.
- Do not treat an assistant proposal, a historical chat summary, a mock, or a documentation statement as proof of implemented capability.
- Preserve the story-first product scope and formal phase order. A new workflow does not authorize an unapproved whole-world grand-strategy simulator.

### Authorized execution and acceptance

The single development chat implements and modifies the approved feature. Escalate genuinely unresolved product or contract decisions to the user. OpenCode may only synchronize an exact frozen SHA in an isolated detached worktree, run the supplied tests and return logs; it has no source, test, documentation, configuration, asset or Git write permission.

A complete feature is delivered for one unified Windows-local acceptance on an exact frozen SHA. Mark LOCAL_ACCEPTED only after the required local tests actually pass, evidence is returned, and the code checkpoint is recorded. No separate formal acceptance for small commits, no mandatory duplicate independent review, and no GitHub CI acceptance gate. A bottom-layer capability without a real downstream consumer must be labelled "底层功能已实现，集成待完成". Never claim a partial feature or phase is complete.

### End-of-session handoff — required

Before ending or switching a ChatGPT chat window, the development chat must update ACTIVE_WORK.md with:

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

## 6. Single-chat development, Windows-local acceptance, and GitHub delivery

- Only one ordinary ChatGPT chat may write project code. No Work, Workbench, Codex, Codex development tasks, or Codex coding quota. Switch chats only for actual interruption or context limits after saving handoff.
- ChatGPT completes one full feature, performs necessary self-checks and delivers a frozen branch, full SHA, exact file list, local commands and pass criteria. Intermediate checkpoints are not formal acceptance candidates.
- OpenCode performs read-only acceptance in the Windows checkout at D:\\BaiduNetdiskDownload\\Project Eden. Check origin, branch, HEAD, dirty/untracked state and unpushed work; preserve backups and use only a detached isolated worktree or safe copy at the exact SHA. It may fetch and read but must not create/move branches or write any project file. No destructive reset/clean, force-push or overwrite.
- Run the agreed integrated feature matrix and necessary regression tests using actual repository scripts: backend pytest, frontend typecheck/test/build when applicable, SQLite persistence, save/resume, Windows and end-to-end checks as required. Synthetic data, temporary databases and fake/mock providers only.
- Return actual HEAD, commands, exit codes, pass/fail/skip counts and failure evidence. The same chat fixes failures and delivers a new SHA; OpenCode revalidates the fix and necessary regressions. No claim of tests not run. Complete local acceptance before starting the next planned feature.
- GitHub is for delivery, backup and version history. Do not manually dispatch, poll/wait for, or require GitHub Actions as project acceptance. Existing automatic workflows may remain. No per-small-commit formal acceptance or repetitive independent review.
- Preserve platform permissions and branch protection. If mandatory checks block merging, retain the locally accepted branch and report MERGE_BLOCKED separately; do not wait for or bypass the platform gate as a project acceptance condition.
- Verify remote base and target HEAD before writes; do not overwrite another writer. Local state is verified by OpenCode, not assumed by ChatGPT. Feature code is not pushed directly to main.
- Never commit secrets, private novels, real player saves or generated binaries.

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


## 9. Single-chat serial workflow and feature-first principle

- One primary feature is implemented at a time. Complete and locally accept the entire current feature before beginning the next primary feature.
- Player-visible gameplay and hidden executable capabilities have equal feature eligibility. Bottom-layer simulation, URE / NPL mathematics, condition evaluation, rules, scheduling, state settlement, persistence, adapters, and module combinations count when they add real runnable behavior for a defined game purpose.
- Prefer actual feature progress and useful behavior. The 80/20 rule is a soft principle only: feature design and implementation take priority, but there is no fixed percentage cap on necessary testing or review.
- The two-hour hard stop is cancelled. There is no fixed maximum duration for a feature. Continue complex work while it is making meaningful progress. If two evidence-backed attempts at the same repair fail, stop repeating the same approach and ask ChatGPT for a redesigned or simplified solution; this is not an automatic feature-abandonment rule.
- URE2-U05 is restored to development eligibility. The former ABANDONED / PARTIALLY RETAINED decision is historical and superseded. Preserve all previous U05 code, branches, PRs, tests, and failure evidence; reassess the unfinished scope against current code and dependencies before implementation. Restoration does not mean U05 is complete or automatically the next task.
- Keep the formal route F8 → URE2 → NPL2 → F9 → F11 → F10. URE2 includes U01–U12, including U05; NPL2 includes N01–N15. F9 requires formal URE2 and NPL2 exits; F11 precedes F10. No live game provider or real player-save validation before the approved F10 gate.
- Use ChatGPT image generation available in the ordinary chat UI for original art, subject to the account's actual usage limits. Do not assume unlimited free quota and do not call paid image APIs without explicit user authorization. The single development chat is responsible for all project asset files and manifests; OpenCode may only inspect existing assets as part of read-only acceptance and may not save, rename, modify or integrate them.
- Keep the product story-first and bounded to story-relevant characters, places, events, and groups. Support relevant production, politics, conflict, and battle simulation without silently changing the approved product into a whole-world grand-strategy simulator.
- Maintain ACTIVE_WORK.md for recovery and ASSET_MANIFEST.md for generated assets when the repository does not already have an equivalent authoritative file.

## 10. ChatGPT chat-channel and recovery rules

- All ChatGPT architecture, coding, repair and review work must occur in the same ordinary ChatGPT chat window.
- If the current chat fails, disconnects, reaches its context limit, or cannot reliably send / read messages, save the local code and ACTIVE_WORK.md, then open a new ordinary ChatGPT chat window.
- Send the new chat the feature ID, scope, original start record, current branch and SHAs, exact diff or relevant code, tests, approved architecture decisions, review history, blockers, and next action.
- A new chat window is a continuity handoff, not a new project or a new feature. Do not reset the task, discard work, or redesign frozen contracts.
- Never switch to ChatGPT Work, Workbench, or Codex as a fallback.
- **CORE PRINCIPLE:** The single development chat must deliver every complete feature to OpenCode with the full SHA, exact files, acceptance commands and criteria; OpenCode must return actual evidence to that same chat before work proceeds. A SHA alone is not a complete handoff.
- If communication fails, try the existing ordinary chat or refresh it. Open a replacement ordinary chat only for an actual unrecoverable interruption, after preserving the handoff; never leave multiple writers active.
- **While a question is awaiting an architect ruling, only undisputed work is allowed**: fixing real defects, adding evidence, and adding refusal-style safeguards. Do not choose a disputed contract on the architect's behalf (audit semantics, authority source, product boundaries, which value is authoritative).


