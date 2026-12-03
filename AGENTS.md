# Project Eden — Engineering Rules

## 1. Mandatory project continuity protocol

This repository is the long-term source of truth for Project Eden. Chat-window memory is not a substitute for repository documentation.

Before any design, code, refactor, or documentation work:

1. Read `docs/PROJECT_MASTER_PLAN.md` in full.
2. Read the current snapshot and latest handoff in `docs/PROJECT_STATUS.md`; dated older sections are historical evidence.
3. Read this file (`AGENTS.md`) and the current task / relevant phase in `docs/ROADMAP.md`.
4. Read relevant contracts in `docs/FOUNDATION_CONTRACTS.md` while F1–F3 domain / state / persistence work is active; consult dated `docs/ARCHITECTURE_AUDIT_2026-11-30.md` for historical evidence, `docs/VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md` while F11 visual work is active, and the subsystem documents relevant to the task.
5. Inspect the latest `main` commit, recent Git history, open PRs, open issues, and the active work branch.
6. Compare the documented status with current source code and tests.
7. Resume from the exact phase and next task recorded in `PROJECT_STATUS.md`.

At the start of a new chat window, briefly report the current phase, what is already implemented, what remains, and the single next task. Do not redesign the project from memory.

### Authority and change control

- `PROJECT_MASTER_PLAN.md` is authoritative for product scope, architecture principles, non-goals, and phase order.
- `PROJECT_STATUS.md` is authoritative for the current work position and handoff.
- `ROADMAP.md` is the execution view of the master plan; it cannot independently change priorities.
- Source code, tests, Git history, and CI are the evidence for implementation status.
- If a new explicit user decision conflicts with the master plan, explain the change, record it in the master plan / decision history and update dependent documents before implementing it.
- Do not treat an assistant proposal, a historical chat summary, a mock, or a documentation statement as a user-approved decision or implemented capability.
- Do not silently skip phases, change the product, or add large systems outside the agreed scope.

### Authorized execution and finite acceptance

Master plan §§0.9–0.10 record the user's current authorization to review and adjust the plan and make technical decisions within the established product and phase order. Routine engineering choices do not need repeated permission. Record them as engineering choices, not as specific decisions personally made by the user. Platform authentication and mandatory approvals cannot be bypassed.

For each phase, maintain a finite checklist of supported paths, obligations and evidence. For the user-approved URE 2.0 and NPL 2.0 expansion, the complete functional matrices in the linked plans are mandatory, not optional backlog. Intermediate implementation and green CI are not phase exit; every required capability needs actual gameplay consumers and positive/negative evidence. Do not shrink, defer, or rename requirements to obtain acceptance without explicit user approval; report blockers. Preserve the historical finite 1.0 acceptance. See [post-F8 handoff](docs/POST_F8_ENGINE_EXPANSION.md). Fix reproducible violations of current supported contracts; assign new capabilities and later-phase design to their owning phase. Do not declare exit while a supported-path contract defect remains, or keep extending a phase solely for speculative abstractions or test counts.

Keep one current status entry point. Write full change / CI evidence once in PROJECT_STATUS or a linked audit; link it from ROADMAP / FOUNDATION_CONTRACTS rather than copying identical handoff logs into all files. Previously read unchanged documents need not be reread in full within the same chat. Refresh current GitHub state and relevant changes.

### End-of-session handoff — required

Before ending a project work session, update `docs/PROJECT_STATUS.md` with:

- date and main baseline commit;
- current phase and task;
- work actually completed and changed files;
- branch, PR, and commit references;
- tests run and exact results, or why they were not run;
- implementation facts versus unverified assumptions;
- risks, blockers, and unresolved decisions;
- the single next recommended task.

If product or architecture decisions change, also update the master plan and relevant subsystem documents. Never claim a write, test, merge, or runtime verification succeeded unless the tool result confirms it.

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
- NPL 2.0 mandatory expansion after formal URE 2.0 exit, [N01–N15 architecture and functional matrix](docs/NPL_2_ARCHITECTURE.md);
- F9 cross-genre and long-run verification (blocked until both expansions formally exit);
- F11 visual system completion (including modular portrait acceptance);
- F10 real model acceptance (last; blocked until formal F11 acceptance).

Do not prioritize a playable vertical slice or new gameplay feature while its lower-level contracts are unstable. Do not add abstractions without a concrete consumer, ownership boundary, and test. Preserve working code and old-save compatibility; do not rewrite the repository wholesale.

## 6. GitHub workflow and review

- Daily project direction and development should continue in the current ChatGPT chat mode against `dghhjii/Project-Eden`.
- Do not silently switch the main development workflow to Work, Codex, or another environment. Codex may be used for later verification when the user chooses.
- Organize implementation by coherent module batches: group dependent subtasks that share a module, contract boundary and meaningful acceptance outcome. Keep one feature branch and one PR for the completed batch, not a separate PR for every micro-task. Keep the subtask history clear with sequential commits on that branch.
- **2026-12-03 user-authorized rolling parallel development:** default five actual Chat development windows, one sole integration controller and four independent implementers. After an independent deliverable is pinned, checked and handed off with its exact head, interface, files and remaining integration obligations, that window automatically claims the next unowned dependency-safe independent batch in the current formal phase. Do not idle all windows awaiting one module acceptance; do not create more than five active writers without user authorization. Each child owns one separate branch/Draft, module-local files only; no shared schema/F2/F3/F8/CI/status/AGENTS/master-plan writes, no self-merge, no Ready, no force-push. The controller alone writes the integration branch and PR, reviews cross-module architecture/security/migration and actual consumer contracts, preserves child refs, integrates pinned heads in actual dependency order with exact full API/Web/Windows gates. Core handoff/green CI is not module acceptance. An urgent fix to a pinned child requires explicit ownership transfer/coordination, not simultaneous writes. Phase order F8 → URE2 U01–U12 → NPL2 → F9 → F11 → F10 remains locked; rolling independence does not permit crossing a formal phase gate. U04 pinned at 927c452; its former window now owns U05 #271. [Current ownership and interfaces](docs/URE_2_PARALLEL_COORDINATION.md). This governs the active Draft before main publication.
- Each subtask still receives its own focused regression tests and code / interface / architecture checks. Fix ordinary defects on the current batch branch instead of opening a new branch or PR for routine corrections. Where practical, accumulate the batch commits and push at a checkpoint; do not disable or bypass existing automatic CI triggers.
- At the batch boundary, perform the complete code review and exact-head API / Web / Windows PR and branch CI gates. Merge only after all existing gates pass, then verify the independent main CI. Never reduce the required checks to save time or quota.
- Include necessary contract, status and handoff updates in the same batch PR whenever practical. Maintain one current status entry point; avoid a separate pure-documentation PR for each code batch. A standalone documentation PR is appropriate only for a genuinely independent cross-module decision or proposal whose separate review has material value.
- Keep database migrations, security-boundary changes, core architecture changes and high-risk state-settlement changes under independent risk review and acceptance when warranted. Batch grouping must not conceal or dilute those risks.
- Before every write, refresh main, open PRs and the target branch head. Never overwrite a commit from another session; if the branch advanced, inspect and reconcile the new commit before proceeding.
- Do not push feature implementation directly to `main`.
- PR descriptions must state the master-plan phase, scope, acceptance criteria, and test evidence. Necessary contract/status updates may accompany code; a separate documentation PR is not mandatory for every code PR. Existing CI gates still apply.
- Apply the authorization in master plan §0.9; merge reviewed work within scope only after current-head checks pass. Escalate changes beyond that scope.
- Never commit generated binaries, user novels, secrets, API keys, or private source material.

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


## 2026-12-03 — Five-window rolling ownership (latest user instruction)

[Authoritative registration #7368978759](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7368978759). Five Chat-mode windows replace three; A alone owns integration branch/shared schema/F5/F2/F3/F8/routes/sessions/DB/CI/management docs and normal merge gates. Four workers each own only explicitly assigned new files on separate Draft branches; pin exact reviewed source/CI before ancestry-preserving integration. Replenish on completion within current formal phase, no duplicate core or next-phase work. No real providers/saves, no Work/Workbench/Codex.

| Window | Branch | Exclusive current files/scope |
|---|---|---|
| A | feature/ure2-u01-math-core (#268) | Shared public runtime, trusted F5 receipt, actual settlement, persistence/restore/privacy, management and CI |
| B | feature/ure2-u05-settlement | services/ure_contest_settlement.py, tests/test_ure_contest_settlement.py, docs/URE_2_U05_SETTLEMENT.md; exact detached settle/verify using #277 |
| C | feature/ure2-u05-review-binding (#281) | services/ure_contest_review_binding.py, tests/test_ure_contest_review_binding.py, docs/URE_2_U05_REVIEW_BINDING.md; actual manual F5 review/deployment binding |
| D | feature/ure2-u05-audit-evidence | services/ure_contest_audit_evidence.py, tests/test_ure_contest_audit_evidence.py, docs/URE_2_U05_AUDIT_EVIDENCE.md; private codec/recompute, not persistence |
| E | feature/ure2-u05-api-acceptance | tests/test_ure_contest_api_integration.py and same-prefix new fixture(s), docs/URE_2_U05_API_ACCEPTANCE.md; actual saved F5/F8/F2/F3/retry/restore, no production or workflow writes |

Paths under apps/api except docs. B/C/D/E have no shared writes, no self-merge, no Ready/force-push; no acceptance from child CI. A integrates dependencies once, independent non-author reviews high-risk storage/authority (E test authorship is not independent safety concurrence), full exact module CI. U04 accepted at c051a7a (record #7368845178); U05 source #277 integrated a3fdc8e; reservation f869eb7; actual U05 public settlement remains unaccepted. Existing frozen U06/U07 artifacts stay pinned, no NPL2 until all URE2 mandatory gates.
