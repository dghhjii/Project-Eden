# NPL2 N13 — Dynamic Recipe

Status: **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED**
Branch: `feature/npl2-n13-dynamic-recipe-20261206`
Base: N12 LOCAL_ACCEPTED candidate `bcb3c71a0601d90426210a3371c76d896c8058d9` (remote ref `acceptance/accepted-bcb3c71`)
Contract: `docs/NPL_2_ARCHITECTURE.md`, Batch 4 N13 row.
Execution policy: `AGENTS.md` and `docs/PROJECT_MASTER_PLAN.md` §0.16.

## N12 prerequisite — accepted

N12 is LOCAL_ACCEPTED at exact SHA `bcb3c71a0601d90426210a3371c76d896c8058d9`, remote ref `acceptance/accepted-bcb3c71`. Hermes' read-only Windows report records:
- `tests/test_director_competition.py`: 21 passed, exit 0.
- `tests/test_npl2_n12_director.py`: 11 passed, exit 0.
- Total 32 passed, 0 failed. The 60-minute cooldown rebuild is retained; N04 natural environment effects do not consume Director cooldown. This is finite N12 acceptance only, not a full NPL2 exit or main merge.

## Functional boundary

N13 provides a bounded dynamic-recipe proposal/admission service over the live NPL1/NPL2 typed capability registry. The model chooses topology and opaque capability IDs only. It cannot create capabilities, parameters, write sets, authority, outcomes, or state changes.

- Build a live catalog from currently authored N01–N05 capability definitions and the N01 25-operation registry.
- Bind every exposed capability through the exact N06 compiler authority binder. Only currently enabled, versioned, reviewed, structurally valid definitions appear in the catalog.
- The recipe actor is one exact authored character. N03/N04/N05 definitions are included only when their authored actor matches it; player-only resource grant, opportunity opening and transfer capabilities remain protagonist-only. The backend derives scope and permission commitments; the model cannot choose or widen them.
- Pair-only resource grant/debit legs are not exposed in this N13 flat DAG schema because they require N06's exact atomic pair group. They remain on the existing N06/N08 reviewed path; N13 does not split or reinterpret them. Full 25-operation end-to-end coverage remains an N15 exit requirement.
- A valid proposal is a bounded, versioned, connected directed acyclic graph with 3–12 nodes, 2–24 edges, one root, all nodes reachable, unique node identities and at least three distinct (family, operation) primitive types.
- The model echoes a backend-created dependency commitment. Unknown IDs, extra fields, stale commitments, malformed/cyclic/disconnected graphs, duplicate exact capability use and fewer than three nodes or three distinct primitive types are refused.
- Cache is a bounded process-local LRU (32 entries), not a persistent recipe store. It stores normalized graph structure and dependency digests only. It stores no BoundReference, snapshot authorization, execution receipt, result, or permanent permission.
- The dependency formula digest includes the N06 binder contract version, NPL AST bounds, the 25-operation registry and explicit N01–N05 owner contract versions. Any semantic change to an owner binder must bump its contract version so old cached recipes are invalidated.
- Every cache hit rebuilds the live catalog and re-admits the graph. Schema, formula/registry, world/capability and actor/scope dependency changes invalidate the cached recipe. A cache hit receives a fresh current-snapshot binding.
- Routine exact local reuse is checked before the provider and makes zero JEV calls. A cache miss may make at most one call through the existing F4 `JevDecisionPort`, after `prepare_jev_batch` and the existing `check_runtime_budget` gate.
- When a Saved/Ephemeral caller supplies its authoritative `runtime_metadata`, provider usage is recorded through the existing runtime ledger as `recipe_planning`; the N14 API integration must supply it. Isolated N13 calls without that ledger still record bounded in-memory telemetry for admitted, refused, no-provider, budget-denied, provider-error and cache-hit outcomes.
- No real provider, model credentials, real novel, or real player save. Fake JEV is the only provider in the acceptance matrix.

## Explicit N13 non-goals / N14 ownership

N13 produces and revalidates a read-only proposal binding. It does not execute the graph, create a reviewed N06 WorldBible program, add a world-review receipt, expose an F8 UI action, create an F6 autonomous process, or write F3 world effects. Those are N14 full-integration responsibilities. Do not treat an admitted proposal as permission to execute it.

The URE2-U11 recipe path remains intact and separate. N13 does not widen URE2 recipe capability families or change the frozen N06 AST grammar; it exposes one narrow N06 compiler binding seam for NPL capability references.

## Implementation files

- `apps/api/app/services/npl_dsl_compiler.py` — narrow public wrapper over the existing N06 exact capability binder; no change to AST, authority rules, or compile semantics.
- `apps/api/app/services/npl_dynamic_recipe.py` — live N01–N05 catalog, N06 binding, strict DAG admission, dependency commitments, structure-only cache, stale revalidation, F4 JEV/budget/usage and bounded telemetry.
- `apps/api/app/domain/runtime.py` — adds `recipe_planning` as a typed runtime usage task.
- `apps/api/app/services/usage_tracking.py` — records the new task type in the existing usage ledger; no second ledger.
- `apps/api/tests/test_npl2_n13_dynamic_recipe.py` — Fake JEV, three-primitive graph, cache reuse, stale snapshot/dependency, invalid graphs, budget denial, no-provider and usage-ledger coverage.
- `apps/api/tests/test_npl2_n12_director.py` — adds the exact F3 cooldown-reconciliation assertion from the alternate N12 test checkpoint; the accepted 11-case suite is retained and the new assertion proves a valid opening is not hidden by a reconstructed-state mismatch.

## Hermes Windows local acceptance

Hermes is read-only. Use a new detached worktree at the final exact SHA supplied by the coordinating chat. Do not modify the main project worktree. Use synthetic fixtures, temporary data and Fake JEV only. No source edits, formatting, repairs, commits, branch changes, pushes, merges, Actions, default full backend suite or live provider calls. Run commands sequentially and return exact exit codes, collected/passed/failed/skipped counts, warnings, elapsed times and logs.

From `apps/api`:

1. N13 feature tests:
```powershell
python -m pytest -x -q -p no:cacheprovider tests/test_npl2_n13_dynamic_recipe.py
```
Expected: **16 passed, 0 failed, 0 skipped**. The 10 test functions include a 7-case invalid-graph parameterization.

Named cases:
- `test_live_catalog_uses_exact_n01_to_n05_n06_bindings`
- `test_fake_jev_admits_novel_three_primitive_graph_and_rebinds_current_snapshot`
- `test_verified_recipe_is_reused_locally_without_second_jev_call`
- `test_stale_snapshot_binding_is_refused`
- `test_changed_reviewed_capability_invalidates_cache_and_stale_jev_reply_is_refused`
- `test_invalid_fake_jev_graph_is_refused_without_cache` (7 parameter cases)
- `test_budget_denial_does_not_call_provider`
- `test_unconfigured_provider_falls_back_without_fabricating_recipe`
- `test_provider_error_is_recorded_without_fabricating_a_recipe`
- `test_recipe_usage_is_recorded_in_existing_runtime_ledger`

2. N12 accepted Director/competition regression, including the added exact opening-reconciliation assertion:
```powershell
python -m pytest -x -q -p no:cacheprovider tests/test_director_competition.py tests/test_npl2_n12_director.py
```
Expected: **32 passed, 0 failed, 0 skipped** (21 competition + 11 Director cases; the new reconciliation assertions strengthen an existing Director case).

3. N06 binder and N01 registry regression:
```powershell
python -m pytest -x -q -p no:cacheprovider tests/test_npl2_n06_typed_dsl.py tests/test_npl2_capability_registry.py
```
Expected: **77 passed, 0 failed, 0 skipped** (63 N06 typed-DSL cases + 14 N01 registry cases).

4. N01–N05 owner-definition and live consumer regression:
```powershell
python -m pytest -x -q -p no:cacheprovider tests/test_npl2_n02_consumers.py tests/test_npl2_n03_social_information.py tests/test_npl2_n04_environment_task.py tests/test_npl2_n05_constraints_scheduling.py
```
Expected: all collected cases pass, 0 failed, 0 skipped. This exercises the owner validators and real source definitions from which the N13 catalog is derived; record exact counts per file.

5. Runtime usage-ledger persistence compatibility:
```powershell
python -m pytest -x -q -p no:cacheprovider tests/test_runtime_metadata_persistence.py
```
Expected: all collected cases pass, 0 failed, 0 skipped; record the exact collection count from this SHA. N13's dedicated usage test must prove `recipe_planning` survives typed ledger construction.

No frontend, F3, F6, F8, Saved/Ephemeral API, N08 execution, real provider or full backend acceptance is claimed for N13. N14 owns the actual integration matrix.

## Pass criteria

- Every command exits 0. N13 direct suite is exactly 16 passed / 0 failed / 0 skipped.
- A real Fake JEV port call returns a novel graph containing at least three distinct live NPL primitive types; every node is rebound by N06.
- Malformed, unknown, stale, cyclic, disconnected, duplicate exact capability use, too-small and dependency-mismatched recipes are refused without cache admission or world-state mutation.
- Budget denial, unavailable provider and provider failure do not invent a recipe or mutate world state.
- An unchanged dependency cache hit revalidates the graph against the live catalog and current snapshot with zero additional JEV calls.
- A capability-definition change invalidates the cached graph and a response carrying the old dependency commitment is rejected.
- When `runtime_metadata` is supplied, the runtime usage entry uses the existing `recipe_planning` task type and survives metadata reload; no parallel usage ledger is introduced. N14 must pass the authoritative Saved/Ephemeral runtime metadata.
- No LOCAL_ACCEPTED label until Hermes returns the exact-SHA Windows results.
