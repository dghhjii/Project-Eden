# NPL2-N04 — reviewed environment and task effects

2026-12-05 — **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED**.
Branch `feature/npl2-n04-environment-task-20261205`, based directly on N03's accepted exact SHA `f004cc5d22a19ec5fcac390dae1553bf4550e0cc`.
Production/test checkpoint: `475a1e2963694b841fabd7615bf6fa01dd50f42c`. The following commits only record handoff evidence; use the final exact remote HEAD for the detached local acceptance. Developer chat did not run pytest, Windows, browser, or real providers.

## N03 disposition
**LOCAL_ACCEPTED at `f004cc5d22a19ec5fcac390dae1553bf4550e0cc`, within the previously declared finite v1 scope.** User-forwarded OpenCode logs: all four initially failed/unexecuted instances passed; changed N03 file 19 passed / 0 skipped, native pytest without plugin injection. The old candidate `d5cfbefdd859947c020c32197bb5171847dc5c3d` had 176 pass / 1 failure / 3 fixture errors in batch one; the other 7 and 49 passes remain valid. The repair changed only a test and two documents, not the production tree. Exact migration changed only the derived event known_by_refs projection; idempotence, authorized JSON round trip, actual F3 faction consumer, both API scopes, SQLite injected rollback, retry and duplicate 409 passed. Original worktree unchanged. Full backend, historical schema forward migration, Web, real models and real saves not tested. Report local to user: work/eden-n03-recheck-f004cc5.md, evidence forwarded rather than independently opened. No main merge implied.

## Actual finite N04 contract and consumers
The catalog remains 25 operations across eight families. Six new N04 registrations are typed `environment_task` v1; the seventh operation, opportunity_open, continues using the already accepted F7/N01 contract. One manually reviewed WorldBible extension entity, a unique actor-owned accepted same-turn source action, exact configuration/snapshot digest, durable occurrence identity and bounded capacities establish authority. No model-authored definition or unreviewed data injection. Maximum eight reviewed one-shot N04 definitions, at most 720 in-game minutes per timed effect, no new clock or writer. Consequences may settle only after an accepted actor source; discretionary F7 intervention remains subject to existing selection/consent policy.

| Operation | Actual behavior and scope |
| --- | --- |
| location_state_change | Temporary location entry closure, no forced relocation. F3 player movement and F2/F3 NPC departure validate the destination; existing in-flight travel is not retroactively canceled. Deadline is evaluated on existing game clock. |
| modifier_apply | Non-stacking temporary eligibility modifier scoped to one reviewed ordinary rule and location. Actual F2 rule preconditions, F2 execution and F8 option pool deny that action. Does not secretly edit attributes or override special promotion, contest, opportunity/refusal or dedicated recipe authorities. |
| modifier_remove | Only the same reviewed issuer can remove its exact live modifier using an independent accepted action. Duplicate/expired/foreign removal fails closed. |
| opportunity_open | Reuses F7 selection, capacity, opening, player choice, claim/decline, expiry and existing reward logic. |
| opportunity_close | Explicit issuer-owned closure for active optional unpaired ordinary V1/V2 opportunities; new version-6 terminal opportunity record linked to exact N04 receipt, valid chronological/game-time window, no fake player decline, NPC claim or expiry. F7 eligibility, F8 options and story graph/thread milestones consume the closure. |
| task_introduce | Actual WorldTaskRecord owned by the actor and linked to a valid active goal, initially open at zero progress. Optional pre-reviewed F7 offer must match owner, goal, location and non-paired scope. No offer before actual open task; usual F7/F8 eligibility and voluntary player claim remain authoritative. Claim does not complete task. |
| objective_change | Existing owner-qualified goal active/suspended transition based on accepted owner action. No progress rewrite, terminal resurrection or forced completion. F6 plan permission and F7 opportunity/goal-thread consumers observe the result. |

F2 typed detached candidate, F3 exact independent recomputation plus canonical receipt, real turn coordinator, saved/ephemeral state, existing SQLite atomic append. Persisted N04 component verifies configuration/source identity and accepted receipt, scope, chronology, and original modifier ownership; opportunity reader validates closure and deadline. JSON reload checks owned records without a new schema version/table. Existing pruning of old causes is respected; missing current/recent receipt is not automatically accepted as pruning.

**Limitations:** this is the finite reviewed version, not a general simulation of dynamic weather, arbitrary numeric multipliers, all routing graphs or economy/URE parameter rewrites. No global closures, forced eviction, forced NPC goals or arbitrary goal creation, arbitrary task issuance, task completion by prose, paired/shared opportunity issuer-closure, retroactive travel cancellation, or new general-purpose modifier language is enabled. Existing shared opportunity claim/decline/expiry contracts remain unchanged. No N05 or NPL2 stage exit. Broader variants require explicit reviewed producer/consumer contracts and tests; do not infer them from registration.

## Changed files at code checkpoint (relative to accepted N03)
Production:
- apps/api/app/domain/actions.py
- apps/api/app/services/action_executor.py
- apps/api/app/services/action_preconditions.py
- apps/api/app/services/npl_capability_registry.py
- apps/api/app/services/npl_environment_task.py
- apps/api/app/services/opportunity_rules.py
- apps/api/app/services/state_transition.py
- apps/api/app/services/story_graph.py
- apps/api/app/services/story_threads.py
- apps/api/app/services/structured_actions.py
- apps/api/app/services/turn_coordinator.py
- apps/api/app/services/world_compiler.py
- apps/api/app/services/world_review.py

Tests:
- apps/api/tests/test_npl2_n04_environment_task.py
- apps/api/tests/test_npl2_capability_registry.py
- apps/api/tests/test_world_review_lifecycle.py
- apps/api/tests/test_compiler_source_evidence.py

## OpenCode selective local acceptance — no GitHub Actions
Use a new isolated detached Windows worktree at final exact delivered SHA. Original checkout, previous worktrees and real player data must stay untouched. Fake/mock providers, native project pytest environment and temporary SQLite only. Record exact HEAD, commands, exit codes, count, elapsed, logs and cleanliness. Do not fix any file or run default full backend.

From apps/api:
```powershell
python -m pytest -q tests/test_npl2_n04_environment_task.py tests/test_npl2_capability_registry.py
python -m pytest -q tests/test_world_review_lifecycle.py::test_n04_manual_review_rejects_invalid_environment_authority tests/test_compiler_source_evidence.py::test_n04_model_compilation_cannot_grant_environment_authority
python -m pytest -q tests/test_action_preconditions.py tests/test_director_opportunities.py tests/test_story_patterns.py tests/test_structured_actions.py
python -m pytest -q tests/test_npl2_n02_consumers.py tests/test_npl2_n03_social_information.py
```
These batches reflect changed F2/F3, F7/F8 and shared API consumers; do not automatically run the entire backend. Required: actual movement and new NPC departure blocked/re-enabled, exact game-time expiry and same-issuer removal, actual F2 and HTTP F8 eligibility, canonical closure and no false refusal/expiry, task/offer-before-and-after, voluntary actual claim with zero task completion, owner-only goal transition and F6 rejection, digest/authority/overflow negatives, real dual API agreement, injected SQLite full rollback and successful same-request retry/409, actual JSON reload/receipt checks. If any fails, return full failing traceback and exact field-level differences; do not weaken assertions or alter candidate. All required cases must execute (no skip substitution).

Frontend source unchanged, but actual F8 options/choices changed. Run Web typecheck and existing real-browser product-flow if environment permits; report any unavailable verification separately. If isolated Windows startup/save/backup coverage is needed for the feature's transaction, use the already existing local Windows isolation runner from the root; do not demand unrelated U12 performance or full suite without concrete risk. Web/Windows, historical migration, full backend, real model and real-save behavior are unverified until actual results are reported. No automatic CI acceptance, no real provider, no next feature before N04 disposition.

## Final local disposition and retained limitations

**2026-12-05 NPL2-N04 LOCAL_ACCEPTED:** exact `c10669b0ac8fcf1fda6b320e923706a84ddf8ec5`; user-forwarded Windows selective PASS: 31+7+390+24=452 backend passed, 0 failure/skip, Web typecheck/product-flow, real dual API and SQLite rollback/retry. Original workspace unchanged. Full backend, historical schema upgrade, native Windows launcher smoke, promotion/recipe-specific negatives, pruning, dedicated frontend assertions and real provider/saves unrun. Foreign owner/paired opportunity refusal probes are narrower than repository regressions. V1/V3 same-name ordinary decline rules may be affected by N04 modifiers; do not generalize dedicated V2/V4/V5 refusal protection. N04 source unchanged; no main merge.

**2026-12-05 NPL2-N05:** serial branch `feature/npl2-n05-constraints-scheduling-20261205` from accepted N04. Code/test checkpoint `926ac4daa2e395790097ca971858ff0fd6d0bd93`; six registered finite constraint/scheduling operations, stable pending identity, accepted game-time boundary, owner cancel/reschedule, bounded goal watch, F2/F3/F8 consumer, receipt validation, bounded retention, atomic Saved/Ephemeral tests. All 25 names registered in finite contracts, not full NPL2. **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED.** No tests run by developer chat. See `docs/NPL_2_N05_EXECUTION.md` for scope/limitations, exact files and selective local matrix. No Actions or default backend full. No N06 before actual acceptance.

