# NPL2-N06 — Versioned typed narrative DSL

2026-12-06 — **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED**.
Branch `feature/npl2-n06-typed-dsl-20261206` inherits N05 accepted exact SHA `7c0e28773275154c9444da30fc3d772b85cd1a41`.
Production/test checkpoint `3e3069dcd468e4669c8b234963b1093591398b44`. Use the final exact branch HEAD (documentation successor) for native Windows detached local acceptance. No developer-chat pytest, Web or Windows run; no GitHub Actions.

## N05 formal bounded LOCAL_ACCEPTED

User-forwarded OpenCode selective PASS: first SHA d135550c24adf8635506462d150d394def957944, 35+7+364+36 = 442 backend passes, zero failure/skip, Web typecheck/product-flow PASS. Final SHA `7c0e28773275154c9444da30fc3d772b85cd1a41`: two required critical checks 2 passed; changed N05 file 23 passed, zero failures/skips. Production and frontend unchanged; previous matrix evidence preserved. Repository-external mutation probes demonstrated test sensitivity to read-only admission, F3 preview guard, F2 mismatch refusal and warning. Original workspace unchanged. Local reports work/eden-n05-acceptance-d135550.md and work/eden-n05-recheck-7c0e287.md; evidence forwarded, not independently read. No main merge.

Retained exclusions: preview fake route result, not real model routing; warning tested one F2 candidate corruption cause, not all failure causes. Watch reschedule/repeat/late/capacity probes not all durable regressions; mixed full event ledger retention unverified. Promotion/recipe authority specialized negatives, historical schema upgrades, native Windows launcher, N05-specific frontend, full backend, real provider and real saves not reverified.

## N06 implementation (static compiler, not runtime composition)

N06 delivers the architecture's versioned AST, type/reference validation, normalization, dependency binding and compatibility. The original NarrativeProgram V1 and its V5 resource-debit/opportunity behavior are unchanged, including old identity and hash path. V2 is a new data-only contract; the version dispatcher explicitly separates V1/V2. No evaluator, Python expression, imports, arbitrary attribute paths, external I/O or new model provider. Immutable reviewed WorldBible extension kind npl_program, component eden_npl_program v2; no runtime instance record yet.

- Six structures represented as bounded, discriminated node tables: sequence (order preserved), parallel (required vs explicitly optional), branch (condition + then/default no-op or else), delay (integer game minutes), repeat (bounded maximum, interval, stop condition), nested (exact version and pinned dependency digest). Effect leaf references one actual capability. Reject duplicate IDs/edges, unreachable nodes/conditions, cycles, implicit aliasing and dangling refs, stale nested dependencies and nested scope/audience escalation.
- Eight condition families plus typed AND/OR/NOT: integer/unit-bound numeric, game clock, canonical entity/scope/location, social membership/representation/familiarity, scoped knowledge, environment/location/rule eligibility, goal or task state, accepted causal event reference. Static validation covers every branch even when unreachable at runtime due to condition value. Future/hidden/pruned event/task existence is not assumed; N07 owns tri-state evaluation and privacy.
- All 25 registered N01–N05 names statically bind to the exact existing module's configuration/operation/version, reviewed scope, provenance, authority and mechanical dependency. Resource transfer uses an exact ordinary reviewed rule and typed target, never arbitrary amount. V2/V3/V5 paired resource and opening must remain in an exact required two-leg parallel group, never independent/optional; existing pair runtime gate remains authoritative. Controls include affected target definitions, locations and owners in scope. All owning-module cross-definition validators run when compiling authored programs.
- Canonical serialization sorts unordered node/condition tables, scope/audience, AND/OR and parallel members but preserves sequence order. Fingerprint includes stable program identity, reviewed provenance, authored mechanics/rules, canonical actor/goal/faction/location identity, scoped definition parameters and nested dependencies, excluding decorative entity names/descriptions. Binding is invocation-local, exact snapshot digest and turn index; stale world or snapshot rejected rather than silently reused. Not a token granting execution.
- Limits: 8 programs per world, 32 nodes and 32 conditions per program, depth 8, group width 8, expanded maximum 128 effect references, 10080 game-minute declared wait horizon; bounded repeat maximum 8 and interval 1–1440, scope and audience at most 16. Static worst-case counts conservative sum for parallel, max for branch, repeat expansion including waits. Wait horizon counts explicit structural delays/repeat intervals only, not actual URE/owner action durations; N08 must check actual effect cost/time/conflict budgets. No hidden unbounded recursion; shared condition traversal and nested compilation memoized. One-shot capability cannot become repeatable merely because an AST repeats a ref.
- Actual consumers: world compiler strips untrusted program identity or reserved component; manual review validates before and after ordinary normalization and stores canonical V2 data. Saved creation requires existing confirmed world-review receipt; repository reads recheck receipt and compiled definition, migration/save append validate definition and reject injected runtime program rows. Ephemeral actual turn/options endpoints reject invalid AST/forged program instance, valid static AST confers no additional authority. No new DB table, schema version, clock, writer, scheduler, or changes to previous capability activation behavior.
- Explicit N06 boundary: static reviewed templates, no actual multi-primitive execution, unknown/fail-closed runtime logic, stage/receipt lifecycle, delayed/repeated composition or JEV proposal acceptance. N07 owns condition evaluation, N08 composition and atomic effect conflict handling, N09 durable program instances, N10 evolution, N13 model proposals. No new hidden authority or scope reduction of those future required modules. Nested authoring uses exact already compiled child digest; after dependent mechanics or review normalization changes, child must be recompiled and parent dependency explicitly refreshed, never silently rebound.

## Changed production and test files
- apps/api/app/domain/narrative_dsl.py
- apps/api/app/services/npl_dsl_compiler.py
- apps/api/app/services/world_review.py
- apps/api/app/services/world_compiler.py
- apps/api/app/services/state_transition.py
- apps/api/app/main.py
- apps/api/app/repositories/sessions.py
- apps/api/tests/test_npl2_n06_typed_dsl.py

## OpenCode selective local acceptance
Use a new detached Windows worktree at exact final handoff SHA. Original checkout and older worktrees untouched. Native project environment, fake providers, temporary SQLite only. No default full backend, no GitHub Actions. From apps/api:
```powershell
python -m pytest -q tests/test_npl2_n06_typed_dsl.py
python -m pytest -q tests/test_npl_narrative_program.py tests/test_npl2_capability_registry.py tests/test_npl2_resource_capabilities.py
python -m pytest -q tests/test_world_review_lifecycle.py tests/test_compiler_source_evidence.py
python -m pytest -q tests/test_npl2_n05_constraints_scheduling.py tests/test_structured_actions.py
```
Required: positive all six structures/eight condition families, 25 operation static binding matrix, deterministic normalization and ordered distinction, unit/identity/owner scope, transitive control scope, nested stale/cycle/overflow, old V5 identity and mandatory pair rejection, stale snapshot/config, actual compiler stripping, manual review conflict/no revision write and confirmed canonical save roundtrip, unreviewed Saved creation rejection, Ephemeral invalid AST/runtime-state rejection and valid static options unaffected. Actual V5 historical consumers and N05 scheduling must retain their behavior. Report exact failures and full tracebacks, no OpenCode patch. Require no failed/skipped mandatory tests. Record commands, elapsed, counts, exact SHA and clean worktree. No model use. Frontend unchanged; optional typecheck/product-flow only if needed for API behavior; do not treat them as N06-specific UI. Historical forward migrations, launcher, full backend, real providers/saves and N07–N15 behavior not assumed verified. Broaden only for concrete affected failure or stage-wide integration. This module remains NOT LOCAL_ACCEPTED until local evidence returns.



## 2026-12-06 — N06 selective acceptance failure and test-only repair

OpenCode user-forwarded evidence for `b9797e6cbb9372692a021be7a2891ac1d307fee8`: backend batches 62 passed / 1 failed, 90 passed, 75 passed, 221 passed (448 passed, 1 failed in total). Final local report still being assembled at time of handoff. **NOT LOCAL_ACCEPTED.** No failed run is represented as a pass.

Failure: tests/test_npl2_n06_typed_dsl.py::test_actual_manual_review_rejects_invalid_program_and_preserves_normalized_save. Expected N06 review rejection but HTTP 409 returned the immutable world identity guard ("不能在修订中更改世界身份。"). Source confirms ReviewWorkspace.edit checks request.world.id against prior.world.id before N06 validation; original test compiled an unrelated legacy draft and edited it with rule_fixture's world. This is a test-fixture mismatch, not evidence that the N06 validation rejected the bad capability version.

Repair `7978f653582757929f585a7df232aaa5dcd91a14`: compile a deepcopy of the same synthetic world through the actual model compiler, assert returned world identity matches and unreviewed N05/N06 components were stripped, then submit the invalid and valid manual revisions using that exact world identity. Preserve specific N06 rejection and unchanged DB counts. Additional assertions ensure unchanged prior revision/history after rejection, no DB writes before confirmation, exact confirmed revision, one new world/review/session row and canonical reload. No production identity guard, compiler, repository, frontend, or test expectation weakened. The remaining successful paths of this test have not yet been executed on the new candidate.

Minimum local recheck in a fresh isolated detached worktree at final exact handoff HEAD, from apps/api:
```powershell
python -m pytest -vv --tb=long tests/test_npl2_n06_typed_dsl.py::test_actual_manual_review_rejects_invalid_program_and_preserves_normalized_save
python -m pytest -q tests/test_npl2_n06_typed_dsl.py
```
Require specific N06 409 for invalid version, successful same-world manual review, unchanged database/revision history before confirmation, confirmed canonical save and migration roundtrip. Report exact SHA, native pytest counts, failures/skips and tracebacks if any. Preserve prior 90/75/221 passed batches if production and other tests remain unchanged; no default full suite, no Actions, no N07. No test run by developer chat. Retain original finite N06 scope and all unverified boundaries; await complete first report for additional findings.


## 2026-12-06 — N06 accepted, N07 frozen candidate

**2026-12-06 NPL2-N06 LOCAL_ACCEPTED:** exact `4be37e19817ab26e6452c99fce09143a5afbdcbe`; user-forwarded actual local repair logs 1 passed former failed case, 63 passed full N06 file, exit codes 0, other unchanged batches 90+75+221 passed (449 total, do not double-count single rerun). Test/document-only repair; production identical. Final OpenCode report pending; later concrete findings may reopen affected scope. Static DSL only, not runtime condition evaluation, execution, real providers/saves or backend full suite. No main merge.

**2026-12-06 NPL2-N07:** serial branch `feature/npl2-n07-condition-evaluation-20261206` from accepted N06, code/test checkpoint `3ca721473ad5cb5f13083c7f68ff00cb481e0e68`. Eight scoped condition families, three-valued logic, actual branch decisions, trigger/stop guards, N02–N05 authoritative reads, explicit N03 disclosure, snapshot/world/observer proof freshness, actual player-only read-only Saved/Ephemeral preview routes and tests. **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED**; no developer-chat test execution. See `docs/NPL_2_N07_EXECUTION.md` for finite visibility contract, limitations and selective local matrix. No Actions/default full suite, no N08 before actual disposition.
