# Project Eden — Engineering Rules

## 1. Mandatory project continuity protocol

This repository is the long-term source of truth for Project Eden. Chat-window memory is not a substitute for repository documentation.

At the start of a new project chat or after a context handoff, before resuming implementation:

1. Read the current snapshot and latest handoff in `docs/PROJECT_STATUS.md`.
2. Read this file (`AGENTS.md`), the relevant sections of `docs/PROJECT_MASTER_PLAN.md` and `docs/ROADMAP.md`, and only the contracts / subsystem documents needed for the next feature. Read the full master plan only when opening a new project context, when it has changed, or when the task spans phases.
3. Refresh `main`, relevant open PRs, the target branch head, and ownership / CI for files that may be touched.
4. Compare the documented status with the affected source and tests; do not scan the whole repository unless the feature requires it.
5. Resume the next feature under master plan §0.14; preserve unrelated active and frozen work.

Within the same chat, reuse unchanged documents and prior evidence. Do not repeat full-document reads, broad repository scans, or unchanged-SHA checks merely to produce another status report.

At the start of a new chat window, briefly report the current phase, what is already implemented, what remains, and the assigned next Ready task. Do not redesign the project from memory.

### Authority and change control

- `PROJECT_MASTER_PLAN.md` is authoritative for product scope, architecture principles, non-goals, and phase order.
- `PROJECT_STATUS.md` is authoritative for the formal status and handoff; A alone writes shared management documents and the live #268 ownership register. Workers report exact task evidence to A through the existing #268 comments; they do not edit the shared status or coordination documents.
- `ROADMAP.md` is the execution view of the master plan; it cannot independently change priorities.
- Source code, tests, Git history, and CI are the evidence for implementation status.
- If a new explicit user decision conflicts with the master plan, explain the change and report it to A via the live coordination record. A alone records it in the master plan / decision history and updates dependent management documents before implementing the affected change.
- Do not treat an assistant proposal, a historical chat summary, a mock, or a documentation statement as a user-approved decision or implemented capability.
- Do not silently change the product goal or formal phase order. Under the latest user-approved master plan §0.14, an individual feature may be simplified or abandoned after its two-hour timebox; record it honestly as partial / abandoned and continue with the next independent feature.

### Authorized execution and finite acceptance

Master plan §§0.9–0.10 record the user's current authorization to review and adjust the plan and make technical decisions within the established product and phase order. Routine engineering choices do not need repeated permission. Record them as engineering choices, not as specific decisions personally made by the user. Platform authentication and mandatory approvals cannot be bypassed.

For each phase, keep a finite functional matrix as a scope and status map. The URE 2.0 and NPL 2.0 matrices describe available and planned capabilities, but an unfinished row is not a reason to stop unrelated feature development or hold every later independent task. The latest user-approved master plan §0.14 controls feature prioritization and the two-hour stop rule: preserve working functionality, mark unfinished remainder partial / abandoned, and move on. Never claim an abandoned capability or incomplete phase is complete. Keep focused evidence for functionality actually delivered and retain only proportionate checks for material risks. Preserve the historical finite 1.0 acceptance. See [post-F8 handoff](docs/POST_F8_ENGINE_EXPANSION.md). Fix material reproducible defects in the currently shipped path; simplify, disable, or bypass optional hard features rather than extending a phase indefinitely.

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

Prioritize by newly executable system behavior, real dependencies / critical-path value, Ready status, and bounded deliverability—not by presentation layer. Player-visible gameplay and bottom-layer capabilities are equally eligible feature work. A backend or simulation engine, URE / NPL mathematical kernel, condition evaluator, rule engine, scheduler, state-settlement or persistence path, module adapter, or module combination counts as feature development when it adds explicit runnable behavior under a stable / frozen contract with focused synthetic or real-consumer proof. UI visibility is neither an eligibility requirement nor a priority gate. Distinguish a standalone tested capability from one wired into an actual gameplay consumer; mark integration pending until the real consumer is connected. Build only the minimum stable contract needed by the feature; if a lower-level dependency is difficult, use a simpler implementation, a bounded fallback, or a disabled / feature-flagged path and continue with unrelated work. Do not let architectural perfection or an optional contract gap block all feature development. Do not add abstractions without a concrete consumer, ownership boundary, and focused test. Preserve working code and old-save compatibility; do not rewrite the repository wholesale.

## 6. GitHub workflow and review

- Daily project direction and development should continue in the current ChatGPT chat mode against `dghhjii/Project-Eden`.
- Do not silently switch the main development workflow to Work, Codex, or another environment. Codex may be used for later verification when the user chooses.
- Organize work around coherent runnable feature batches. A batch may deliver player-visible behavior or an executable backend / simulation / math / rule / scheduler / settlement / persistence / adapter / module-combination capability; UI visibility is not an eligibility or priority gate. Do not wait for every row of a module / phase matrix before starting the next independent feature. Do not create a separate PR for every micro-task.
- Each task receives only the focused regression test and code / interface self-check needed for the feature, plus exact SHA and exclusive path ownership. Do not add repeated formal reviews, broad scans, or complete CI runs to ordinary micro-tasks. Accumulate related work and use one meaningful integration checkpoint.
- **80/20 effort rule:** target at least 80% of active project effort and token budget at feature design, implementation, integration, real gameplay consumers, and independently runnable bottom-layer capabilities. All testing, review, security acceptance, CI coordination, and process / reporting overhead together must stay within the remaining 20% target. Use proportionate checks; do not repeat an unchanged-SHA CI run or re-audit unchanged code. Preserve repository-required branch protection and mandatory CI; do not bypass them.
- At a meaningful feature / integration checkpoint, perform one concise acceptance pass using focused tests and only the review necessary for material risk. Reserve independent review for concrete high-impact risks such as save corruption / migration, authorization, privacy, irreversible data loss, or core state settlement. If a risky optional feature cannot be made acceptably safe within its timebox and budget, disable / simplify that feature and continue rather than expanding the audit indefinitely.
- Include necessary assigned module-local contract updates in the same batch PR whenever practical. Workers submit status and handoff evidence via #268; A alone updates shared management documents, in an authorized integration batch or a genuinely independent cross-module documentation PR. Maintain one current status entry point; avoid a separate pure-documentation PR for each code batch.
- Keep a narrow, proportionate check for material database migration, authorization, privacy, destructive persistence, and high-impact settlement risks. This exception must not become a standing reason for repeated full audits; if the risk cannot be bounded within the feature timebox, simplify or disable the affected feature.
- Before every write, refresh main, open PRs and the target branch head. Never overwrite a commit from another session; if the branch advanced, inspect and reconcile the new commit before proceeding.
- Do not push feature implementation directly to `main`.
- PR descriptions must state the master-plan phase, scope, acceptance criteria, and test evidence. Assigned module-local contract updates may accompany code; shared status updates are A-owned, and a separate documentation PR is not mandatory for every code PR. Existing CI gates still apply.
- Apply the authorization in master plan §0.9; merge reviewed work within scope only after current-head checks pass. Escalate changes beyond that scope.
- Never commit generated binaries, user novels, secrets, API keys, or private source material.

## Dependency-driven rolling parallel execution (user decision 2026-12-03)

Five Chat-mode windows by default: A is the sole project coordinator, integration, management-document and CI writer; B/C/D/E dynamically claim independent Ready work. The existing [project-wide coordination register](docs/URE_2_PARALLEL_COORDINATION.md) and [live #268 coordination](https://github.com/dghhjii/Project-Eden/pull/268) are the single ownership/dependency entry point. Before every write refresh main, open PRs, target head, existing ownership and CI. One branch/task/file set has exactly one writer. A records explicit narrow ownership transfers; no concurrent writes, force-push, self-merge or direct main commits. Independent reviewers are non-authors.

- Ready means actual dependencies and interfaces for the named task are frozen at exact source pins. Register its formal contract, actual/planned downstream consumer (distinguish them), exclusive paths, base/head SHA, task branch or owning batch, focused tests, blockers and recovery. Register the formal independent reviewer, batch PR and full CI at the completed module-batch boundary; arrange an earlier narrowly scoped reviewer only for a material high-risk exception. A can pin a module-local contract derived from its formal plan; do not invent a provisional public interface or authority. Do not claim a detached solver is an actual gameplay consumer.
- Failure or missing prerequisites pause only the affected node and actual dependent descendants, with one resolver, exact evidence and an explicit recovery condition. Keep waiting CI/review candidates immutable; while waiting, claim another nonoverlapping Ready node anywhere in the project. Do not duplicate work, repeat unchanged-SHA CI, idle all windows or create more than five active Chat windows. Parked candidates are not new concurrent writers.
- URE2 and NPL2 independent features may execute concurrently. Only a real hard dependency blocks a feature; if it is too difficult within the two-hour timebox, simplify / feature-gate the dependent path and continue with another independent feature. Functional matrices remain status maps, not a reason to stall unrelated work; do not falsely report a partial phase as complete. Preserve the agreed product scope and the F11-before-F10 live-provider rule. No real providers or user saves outside authorized gates.
- Each feature task needs focused regression and exact SHA evidence, not a separate full review cycle. Use the repository's existing mandatory CI / branch protection at a meaningful integration checkpoint; do not manually repeat unchanged-SHA CI or add redundant full CI for micro-tasks. Keep only the compatibility and actual-consumer checks needed to support the delivered behavior. A integrates admitted child pins in dependency order. Waiting or child green CI is not proof that an unfinished feature is complete.
- A maintains live Ready/Blocked/Hold graph and coordinates one owner for each blocker, not a global pause. Current status links the register; historical assignment records never override newer exact registrations.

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


## 9. Feature-first execution and hard timeboxes (user decision 2026-12-04)

- Allocate at least 80% of active effort to runnable new gameplay, independently executable bottom-layer capabilities, real consumers, and module combinations. Testing, regression, security acceptance, CI coordination, and reporting together receive at most 20%; perform only checks needed for behavior, authority, save integrity, and data integrity.
- **Feature definition — UI is not a gate:** count a feature by the new executable behavior it adds. Player-visible gameplay and bottom-layer simulation / engine, URE / NPL math, condition evaluation, rule execution, scheduling, state settlement, persistence, adapters, and module combinations are all eligible feature work. A standalone bottom-layer slice needs a stable / frozen contract, exclusive ownership, and focused synthetic or real-consumer proof. If it is not wired to an actual game consumer, report integration as pending; do not claim end-to-end gameplay integration. UI visibility must not disqualify or downgrade a task.
- Every concrete feature must be registered before work with a stable feature ID, exact scope/boundary, first actual-work timestamp, and hard stop two hours later. The clock is cumulative across windows, branches, chats, and PRs; renaming, splitting, or moving work never resets it. Waiting does not authorize a new clock for the same feature.
- At 60 minutes, inspect the runnable slice and narrow scope if needed. At 90 minutes, converge on a working, reviewable result. At two hours, preserve completed work and stop; mark the remainder PARTIAL / ABANDONED_REMAINDER. Never extend the same feature by relabeling it.
- Two consecutive evidence-backed repair attempts that still fail trigger earlier simplification, feature-gating, or stop. Do not spend the remaining budget on repeated speculative repairs.
- If a dependency or interface is not frozen, switch to another genuinely Ready feature. Do not invent an interface, bypass authorization, weaken validation, or skip save/persistence integrity. If the validation budget is insufficient, reduce scope or stop and state what remains unverified; never report a pass without evidence.
- Select the next feature by new runnable behavior, actual dependencies / critical path, Ready status, and two-hour deliverability. Player-visible behavior and bottom-layer executable capability are both eligible; UI visibility alone is never an eligibility or priority gate. When dependencies are ready, prefer connecting capabilities to actual consumers and combining modules. Develop in parallel, but formally accept only coherent complete feature batches with the required CI and one non-author review at the batch boundary. No repeated micro-PR reviews, unchanged-SHA CI, or broad scans without a concrete risk.
- Keep ChatGPT Chat mode and GitHub as the project workflow. A remains the sole shared-document / integration writer; every path has one explicitly registered writer. Do not create a separate rules PR for this policy; update the existing rules batch.
- URE2-U05 is permanently ABANDONED / PARTIALLY RETAINED under user decision [#7395466604](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7395466604). Preserve proven-complete work; freeze unfinished work. No U05 development, tests, repair, review, integration, or acceptance, and no implicit U05 dependency for U06/U07/other URE/NPL work.
- Routine reporting is limited to: what was added, what the game can now do, and the next feature. Do not produce repeated status inventories.
