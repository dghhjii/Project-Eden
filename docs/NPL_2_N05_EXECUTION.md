# NPL2-N05 — Reviewed constraints and game-time scheduling

2026-12-05 — **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED**.
Branch `feature/npl2-n05-constraints-scheduling-20261205` inherits the exact N04 accepted SHA `c10669b0ac8fcf1fda6b320e923706a84ddf8ec5`. Production and test checkpoint `926ac4daa2e395790097ca971858ff0fd6d0bd93`; later commits only document the handoff. Verify the final remote HEAD before starting a fresh isolated Windows detached worktree. No pytest, Web, or Windows execution in the developer chat; no GitHub Actions.

## N04 finite LOCAL_ACCEPTED disposition

User-forwarded OpenCode PASS at exact `c10669b0ac8fcf1fda6b320e923706a84ddf8ec5`: selective backend batches 31 + 7 + 390 + 24 = **452 passed, 0 failures, 0 skips**. Web typecheck and real-browser product-flow passed; dual real APIs, F8 filtering, game-time expiration, tasks/opportunities, SQLite injected whole-turn rollback and same-request retry exercised. Original checkout and controlled files unchanged. Report is local `work/eden-n04-acceptance-c10669b.md`, not directly opened by this chat.

Retained exclusions: full backend, historical schema forward upgrade, native Windows launcher smoke, dedicated promotion and recipe authority negatives, N04 pruning boundaries, N04-specific frontend option assertion, real provider and real player saves. Foreign goal owner and paired opportunity refusal have probe evidence but relatively few dedicated repository regressions. No main merge or broad all-genre assertion.

Correct the earlier generalization: v1/v3 same-name decline rules are ordinary rules and may be affected by N04 modifiers; dedicated v2/v4/v5 refusal contracts remain protected in their supported scopes. This is a scope distinction, not a reported failure requiring N04 production changes. N05 separately refuses to configure restrictions on all configured opportunity claim/refusal labels, including ordinary same-name aliases, as a conservative new finite policy; it does not change accepted N04 behavior.

## N05 implemented contract

All 25 catalog names now have finite registered constructors/consumers in this descendant, not a claim of full NPL2 stage exit or unbounded capability coverage. Six new N05 operations share a typed `constraint_schedule` v1 payload. An immutable reviewed WorldBible definition owns a single source event ID, actor, operation, scope, bounds, provenance and digest. At most 12 definitions, one reviewed reschedule per pending instance, 1–1440 game minutes delay/watch horizon, 1–720 game minutes active restriction. Registration/control requires exact accepted same-turn actor-owned evidence known to issuer and player. No untrusted compiler authorization, arbitrary user scripts, global permission override, resource mutation or provider requests.

- Constraint apply/remove: immediate temporary restriction of the exact ordinary rule at the specified location; only the same reviewed issuer may remove the still-live restriction. Actual F2 preconditions/execution, F3 settlement and F8 action-options consume it. Resource effects of the restricted rule are not executed; unrelated rules and dedicated authorities keep their own owners.
- Event schedule: stable pending instance and registration receipt, due absolute game minute based on the existing WorldState day/minute. At first eligible accepted turn boundary, F2/F3 settle an exact-once fire receipt and activate the reviewed restriction. No extra time charge or fictional action during registration.
- Cancel/reschedule: distinct owner-approved source; only existing pending instance before current due; no rewriting original receipt/history. Cancel is terminal, reschedule preserves stable instance identity and changes only due minute; stale/foreign/late/duplicate controls rejected.
- Condition watch: fixed owner-qualified goal state dependency, indexed by fresh goal updates in the current accepted turn; require retained fresh owner-owned action evidence known to owner and player, not an old/private/model-only claim. Trigger at most once before deadline; otherwise explicit expiry. Fire never forces the goal status. Watches can be canceled, not arbitrarily rescheduled.
- Active effects end at existing game clock duration and are explicitly settled expired when due. Independent scheduled restrictions intersect without hidden attribute stacking. F2/F3 exact candidate/digest comparison and canonical source/audience/cause and lifecycle receipts, pending/due/status/owner validation and JSON round trip. F4's existing coordinated turn dispatch calls deterministic local settlement before final F7/F8 output, including actual elapsed reviewed composition; pure planning preview does not trigger. One existing Saved Turn SQLite transaction covers effect, receipt, clock, request identity and history.
- At 200 retained events use existing F3 bounded retention, preserve current-turn accepted occurrences and prune obsolete references following existing contract, revalidate other lifecycle records and stored opportunity authority. Fail closed and emit warning if a stage cannot safely settle; do not fabricate success. If a due stage cannot be appended without losing required evidence, it may defer to a later legal boundary.

**Finite limitations and explicit design decisions:** accepted game-turn boundary semantics, not mid-action interruption or retroactive splitting at a deadline crossed within an already accepted long action; no external real-time schedule or infinite background polling, no general purpose constraint expression, no global resource freeze, no arbitrary route graph restrictions or arbitrary scheduled capability payload, no change to dedicated recipe/contest/promotion authority, no cancellation of already accepted historical effects. Here scheduled effect is precisely the reviewed ordinary-rule restriction, and watch condition is a single owner-qualified goal-status dependency. N06–N15 still required; do not treat 25 finite registered names as full completion of original generalized NPL2 architecture. No N06 until actual N05 disposition. Full implementation of broader DSL/effect/condition composition belongs to subsequent modules; general scheduling variants remain unverified/unsupported.

## Changed files versus accepted N04

Production:
- apps/api/app/domain/actions.py
- apps/api/app/services/action_executor.py
- apps/api/app/services/action_preconditions.py
- apps/api/app/services/npl_capability_registry.py
- apps/api/app/services/npl_constraints_scheduling.py
- apps/api/app/services/state_transition.py
- apps/api/app/services/structured_actions.py
- apps/api/app/services/turn_coordinator.py
- apps/api/app/services/world_compiler.py
- apps/api/app/services/world_review.py

Tests:
- apps/api/tests/test_npl2_n05_constraints_scheduling.py
- apps/api/tests/test_npl2_capability_registry.py
- apps/api/tests/test_world_review_lifecycle.py
- apps/api/tests/test_compiler_source_evidence.py

## Required selective Windows acceptance
Fresh detached exact final HEAD, native project pytest without injected plugins, mock providers and temporary SQLite only, original checkout unchanged. From apps/api:

```powershell
python -m pytest -q tests/test_npl2_n05_constraints_scheduling.py tests/test_npl2_capability_registry.py
python -m pytest -q tests/test_world_review_lifecycle.py::test_n05_manual_review_rejects_illegal_schedule_authority tests/test_compiler_source_evidence.py::test_n05_model_compilation_cannot_self_grant_scheduled_authority
python -m pytest -q tests/test_action_preconditions.py tests/test_structured_actions.py tests/test_director_opportunities.py
python -m pytest -q tests/test_npl2_n04_environment_task.py tests/test_npl2_n03_social_information.py
```

Require actual before/after direct F2 and F3 eligibility/resource effect, F8 options, delay not early/one fire, legitimate reschedule and cancellation, watch actual dual API and fresh owner evidence/expiry, terminal no resurrection, prior receipt unchanged, invalid owner/aliases/digest/clock/source/fabricated F2 rejected, full retained history/pruned registration and JSON reload, real SQLite injection rollback at due boundary, same-request retry exactly once and subsequent 409. Negative review and compiler tests must execute. Any failure: report full traceback and exact state diff; OpenCode never writes patches. No default full backend. Web typecheck and product-flow if available since action options changed, but do not claim a dedicated N05 frontend scenario unless actually run. Do not run real model, real saves, unrelated full suite or GitHub Actions. Report every executed command, exit code, count/skip, duration, exact SHA, cleanliness, any limitations. Broaden only on actual cross-module risk or at the later full NPL2 exit. Developer chat must not mark LOCAL_ACCEPTED before actual returned evidence.



## N05 selective PASS and targeted authorization follow-up — 2026-12-05

First candidate `d135550c24adf8635506462d150d394def957944`: **PASS within executed matrix; formal LOCAL_ACCEPTED pending two critical coverage checks**. User-forwarded OpenCode native Windows evidence: backend batches 35+7+364+36 = 442 passed, 0 failed/skipped; Web typecheck and real browser product-flow passed. Real F2/F3/F8 constraints, deadline/cancel/reschedule, dual APIs, 200 retained events, SQLite injected failure whole-turn rollback and same-request retry verified. Original workspace and controlled worktrees unchanged. Local report `work/eden-n05-acceptance-d135550.md` not directly opened by this chat.

Critical unverified paths (not reported failures): pure read-only recipe planning preview must not fire an otherwise eligible due schedule; actual F3 candidate refusal must emit the coordinator's fail-closed warning and preserve the pending instance and resources. Both are mandatory because they distinguish proposal from execution and safe deferral from silent partial settlement.

Test checkpoint `e22b656ade7c083db327f921b6b45d542bf17e3c`: only `apps/api/tests/test_npl2_n05_constraints_scheduling.py` changes, two new integrated regression functions. Actual production preview admission and both HTTP routes with fake routing result, due pending instance, direct F3 rejected planning guard, exact snapshot/clock/turn/history/runtime preservation, and subsequent ordinary-turn exactly-once firing. Actual dual HTTP routes with corrupted detached F2 candidate at fire; unchanged resources and pending instance, real F3 refusal, both state_warnings, legitimate primary clock advancement, persisted state, duplicate committed request 409 and later ordinary-turn retry once without extra elapsed time. No production changes and no test execution by developer chat.

In new isolated detached Windows worktree at final exact handoff HEAD, from apps/api:
```powershell
python -m pytest -vv --tb=long tests/test_npl2_n05_constraints_scheduling.py::test_due_schedule_is_inert_in_actual_read_only_recipe_preview_in_both_apis tests/test_npl2_n05_constraints_scheduling.py::test_due_f3_fail_closed_is_visible_in_both_apis_and_retries_without_partial_effect
python -m pytest -q tests/test_npl2_n05_constraints_scheduling.py
```
Only these tests and changed file required. No repeats of 442-case matrix, no default full pytest, no Actions. Preserve original PASS evidence for unchanged production. If a test fails, supply traceback and exact state differences; OpenCode must not modify candidate. No N06 until formal N05 disposition.

Retain all other limits: no dedicated promotion/recipe permission negatives, historical schema upgrade, Windows native launcher, N05-specific front-end assertions or real models/saves reverified. Watch reschedule prohibition, repeated/late reschedule and some capacity limits have temporary probe evidence only; mixed full-ledger retention case not covered. Full backend not run. Preview follow-up tests read-only routing with fake decision, not the full U11 provider/admission recipe matrix. Injected F2 fault tests coordinator warning on candidate mismatch, not every possible pruning or snapshot failure. Existing finite reviewed scope and turn-boundary semantics remain unchanged.

## 2026-12-06 — N05 accepted, N06 frozen candidate

**2026-12-06 NPL2-N05 LOCAL_ACCEPTED:** exact `7c0e28773275154c9444da30fc3d772b85cd1a41`; user-forwarded Windows first matrix 442 backend PASS / 0 failed or skipped and Web typecheck/product-flow; new critical boundary cases 2 passed and full changed N05 file 23 passed / 0 failures or skips, production and frontend unchanged. External mutation probes confirmed assertion sensitivity. Original workspace unchanged. Retain fake preview route, one failure-warning cause, probe-only control/capacity, mixed retention, dedicated promotion/recipe, historical schema, native launcher, specific UI, full backend and real provider/saves exclusions. No main merge.

**2026-12-06 NPL2-N06:** serial branch `feature/npl2-n06-typed-dsl-20261206` directly from accepted N05. Production/test checkpoint `3e3069dcd468e4669c8b234963b1093591398b44`. Versioned typed static AST, six structures, eight condition families, all 25 capability references, scope/owner/version/budget/dependency/snapshot binding, normalization and V5 preservation. Actual world review, compiler stripping, Saved review-receipt creation/read, Ephemeral request and save validation. No program execution or runtime condition evaluation (N07/N08/N09). **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED**. See `docs/NPL_2_N06_EXECUTION.md` for exact scope and selective commands. No tests run here, no Actions/default full suite, no N07 before actual disposition.

