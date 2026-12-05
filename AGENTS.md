# Project Eden — Engineering Rules

## 1. Mandatory project continuity protocol

This repository is the long-term source of truth for Project Eden. Chat-window memory is not a substitute for repository documentation.

Before any design, code, refactor, or documentation work:

1. Read `docs/PROJECT_MASTER_PLAN.md` in full.
2. Read the current snapshot and latest handoff in `docs/PROJECT_STATUS.md`; dated older sections are historical evidence.
3. Read this file (`AGENTS.md`), the current [single-chat development and local acceptance workflow](docs/CHAT_WORKFLOW.md), and the current task / relevant phase in `docs/ROADMAP.md`.
4. Read relevant contracts in `docs/FOUNDATION_CONTRACTS.md` while F1–F3 domain / state / persistence work is active; consult dated `docs/ARCHITECTURE_AUDIT_2026-11-30.md` for historical evidence, `docs/VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md` while F11 visual work is active, and the subsystem documents relevant to the task.
5. Inspect the latest `main` commit, recent Git history, open PRs, open issues, and the active work branch.
6. Compare the documented status with current source code and tests.
7. Resume from current status and the exact assigned Ready node in the coordination register; preserve all other active and frozen work.

At the start of a new chat window, briefly report the current phase, what is already implemented, what remains, and the assigned next Ready task. Do not redesign the project from memory.

### Authority and change control

- `PROJECT_MASTER_PLAN.md` is authoritative for product scope, architecture principles, non-goals, and phase order.
- `PROJECT_STATUS.md` is authoritative for the formal status and handoff; A alone writes shared management documents and the live #268 ownership register. Workers report exact task evidence to A through the existing #268 comments; they do not edit the shared status or coordination documents.
- `ROADMAP.md` is the execution view of the master plan; it cannot independently change priorities.
- Source code, tests, Git history, and CI are the evidence for implementation status.
- If a new explicit user decision conflicts with the master plan, explain the change and report it to A via the live coordination record. A alone records it in the master plan / decision history and updates dependent management documents before implementing the affected change.
- Do not treat an assistant proposal, a historical chat summary, a mock, or a documentation statement as a user-approved decision or implemented capability.
- Do not silently skip phases, change the product, or add large systems outside the agreed scope.

### Authorized execution and finite acceptance

Master plan §§0.9–0.10 record the user's current authorization to review and adjust the plan and make technical decisions within the established product and phase order. Routine engineering choices do not need repeated permission. Record them as engineering choices, not as specific decisions personally made by the user. Platform authentication and mandatory approvals cannot be bypassed.

For each phase, maintain a finite checklist of supported paths, obligations and evidence. For the user-approved URE 2.0 and NPL 2.0 expansion, the complete functional matrices in the linked plans are mandatory, not optional backlog. Intermediate implementation and green CI are not phase exit; every required capability needs actual gameplay consumers and positive/negative evidence. Do not shrink, defer, or rename requirements to obtain acceptance without explicit user approval; report blockers. Preserve the historical finite 1.0 acceptance. See [post-F8 handoff](docs/POST_F8_ENGINE_EXPANSION.md). Fix reproducible violations of current supported contracts; assign new capabilities and later-phase design to their owning phase. Do not declare exit while a supported-path contract defect remains, or keep extending a phase solely for speculative abstractions or test counts.

Keep one current status entry point. Workers submit full change / CI evidence once in the existing #268 comments or a registered module-local audit; A alone consolidates formal status in PROJECT_STATUS and links the evidence from ROADMAP / FOUNDATION_CONTRACTS as needed, rather than copying identical handoff logs into all files. Previously read unchanged documents need not be reread in full within the same chat. Refresh current GitHub state and relevant changes.

### End-of-session handoff — required

Before ending a project work session, B/C/D/E must report the following evidence in the existing live #268 coordination comments (or link their registered module-local audit); A alone updates the ownership table and `docs/PROJECT_STATUS.md`. The same handoff is required from A for A's work:

- date and main baseline commit;
- current phase and task;
- work actually completed and changed files;
- branch, PR, and commit references;
- tests run and exact results, or why they were not run;
- implementation facts versus unverified assumptions;
- risks, blockers, and unresolved decisions;
- the next assigned Ready task and affected blocked nodes with recovery conditions (link the register).

If product or architecture decisions change, A alone updates the master plan and dependent management documents; workers submit the decision and evidence to A and may edit only explicitly assigned module-local files. Never claim a write, test, merge, or runtime verification succeeded unless the tool result confirms it.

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
- NPL 2.0 mandatory expansion, independent Ready slices may run concurrently with URE 2.0; actual URE-dependent consumers require frozen interfaces, [N01–N15 architecture and functional matrix](docs/NPL_2_ARCHITECTURE.md);
- F9 cross-genre and long-run verification (blocked until both expansions formally exit);
- F11 visual system completion (including modular portrait acceptance);
- F10 real model acceptance (last; blocked until formal F11 acceptance).

Do not prioritize a playable vertical slice or new gameplay feature while its lower-level contracts are unstable. Do not add abstractions without a concrete consumer, ownership boundary, and test. Preserve working code and old-save compatibility; do not rewrite the repository wholesale.

## 6. Single-chat execution and local-only acceptance

The current [CHAT_WORKFLOW.md](docs/CHAT_WORKFLOW.md) is authoritative for execution ownership and acceptance. It supersedes older multi-window, OpenCode-developer and GitHub-CI acceptance instructions.

- **Sole writer:** the one active ordinary ChatGPT chat is the only Project Eden developer and the only party authorized to modify source code, tests, project documents, branches and commits. No parallel development chats, agents or delegated coding tasks.
- **Forbidden environments:** do not use ChatGPT Work, Workbench, Codex, Codex development tasks or Codex coding quota. Do not delegate implementation, repairs, test edits, documentation edits or Git writes to OpenCode or another agent/chat.
- **Serial feature scope:** develop one complete feature at a time. Define its complete functional boundary and acceptance criteria before implementation. Do not hand incomplete subtask/checkpoint candidates to local acceptance, and do not start unrelated features before the current complete feature is delivered.
- **OpenCode is acceptance-only:** after the ChatGPT chat freezes a complete feature candidate, OpenCode may safely sync that exact SHA to `D:\\BaiduNetdiskDownload\\Project Eden`, verify it and execute only the supplied local acceptance commands. It may read code and collect logs, but must not edit/generate/delete source, tests, configuration or documentation; apply patches; change dependencies; commit; create branches/PRs; push; merge; or decide acceptance.
- **Failure loop:** OpenCode reports exact SHA, command, exit code, test counts, failing test names and unmodified logs. The ChatGPT chat alone diagnoses and edits code/tests/docs, creates a new candidate SHA and requests a new local verification. OpenCode never repairs the candidate.
- **Safe local verification:** never overwrite a dirty or unknown local worktree. Use an isolated worktree/safe copy for the exact candidate; no `reset --hard`, `git clean` or destructive checkout. Use fake/mock providers, synthetic data and temporary databases. Do not access or export secrets, real novels or real player saves. Keep test logs outside tracked project files.
- **GitHub role:** GitHub branches and commits are for delivery, backup and history. Do not manually dispatch or wait for GitHub Actions, and do not use green Actions as the functional acceptance gate. Automatic Actions may run; do not delete workflows or weaken branch protection to suppress them. Never push feature implementation directly to `main`.
- **One-chat continuity:** if a real connection/context failure makes this chat unusable, save a complete `ACTIVE_WORK.md` handoff, confirm the old chat has stopped writing, then continue in one new ordinary ChatGPT chat. Do not run two development chats concurrently.
- **Automation honesty:** do not claim five-minute monitoring or any scheduled task is active unless it was actually created and verified.

Never commit generated binaries, user novels, secrets, API keys, real player saves or private source material.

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

## Current execution authority (2026-12-05)

The user explicitly superseded all earlier execution delegations and parallel-window arrangements. The current ordinary ChatGPT chat is the sole developer and sole writer of Project Eden source code, tests, project documentation and Git commits. OpenCode is restricted to read-only local synchronization and testing of complete frozen candidates, after an explicit handoff from this chat. OpenCode may not edit, patch, commit, push, or otherwise develop the project. Codex, ChatGPT Work, Workbench, Codex development tasks and delegated coding agents are prohibited.

The current chat completes one full feature before starting another. GitHub is delivery/backup only; GitHub Actions are not the acceptance gate. The detailed binding procedure is in [docs/CHAT_WORKFLOW.md](docs/CHAT_WORKFLOW.md). This authority does not alter product scope, functional requirements or the formal route URE2 -> NPL2 -> F9 -> F11 -> F10.
