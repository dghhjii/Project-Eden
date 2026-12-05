# URE2-U12 formal exit — implementation and validation matrix

**Status:** IN_PROGRESS — real UI consumer and first additional cross-genre/workload coverage implemented; no execution evidence yet. Not a frozen acceptance candidate.

**Accepted producer:** U11 exact SHA `2794ed0f3f1d995f011aa1a8a9617eb70a105193` on `feature/ure2-u11-ai-recipe-interface-20261205` (LOCAL_ACCEPTED). See U11 execution record for user-reported exact-SHA evidence and limitations. This successor branch preserves the accepted tree. Main and accepted U11 refs must remain unchanged.

## Contract

URE_2_ARCHITECTURE.md §7: actual API and UI flows, F5/F6/F7/NPL1 compatibility, all fictional fixture obligations, regression/migration/reload/restore, fixed long synthetic workload and measured runtime/peak memory/throughput, exact local evidence under the current single-chat/Windows workflow. NPL2 follows U12, F9 requires both phase exits.

## New executable work (2026-12-05)

- Browser client retains versioned U11 proposal/preview metadata on real saved and ephemeral responses, validates bounded graph display and exact selection/revision, separates it from ordinary F8 actions, displays nodes/edges/durations and requires explicit confirmation. Preview does not change the narrative history/current story, but retains authoritative returned state/usage projection. Closing the panel does not execute a recipe or refund recorded usage. Offers are bound to the current client world/state/session; a stale offer is still refused by authoritative backend. Existing structured retry identity and saved reload behavior remain.
- Added `apps/api/tests/u12_browser_backend.py`, a dedicated **test-only** loopback process on an OS-assigned port with a temporary SQLite DB and Fake JEV. No production endpoint or real provider. `apps/web/tests/u12RecipeFlow.browser.mjs` uses actual browser, Vite proxy and real API. It exercises preview/discard, accumulated pending usage, exact selection, math, old-token replay refusal, close/reopen. This attempts to close the earlier missing process-level Fake JEV coverage, but is **not yet tested**. Existing F8 real browser flow is preserved.
- Added `apps/api/tests/test_ure2_u12_genre_workflows.py`: five mechanically distinct synthetic contracts × both saved/ephemeral API scopes, varying input/yield/batches, time, evolution rate and bound; explicit JEV preview, accepted math, independent integer oracles, no preview simulation change, saved audit. These are production/evolution workflow tests, not independent proof of all five genres' broader business, warfare, multi-input or equipment behavior.
- Added `apps/api/tests/u12_workload.py`, explicit opt-in by command (not a default skip). Fixed 100 saved reviewed composition turns, exact resource/clock invariants, bounded terminal markers and sampled persisted audits. Measure elapsed wall time, throughput, peak process resident/working set, platform/processor/Python. Provisional target before execution: <=300 seconds (>=0.333 turns/sec), <=768 MiB peak; use fresh Windows API Python process, temp SQLite and fake provider, record Windows build, CPU, RAM, Python and disk/environment with results. Do not change threshold after seeing a failure without recording the reason and obtaining architectural approval. Peak process metric includes interpreter/fixtures and is not total system memory. This measures a reviewed production workload, not a full mixed campaign or every workload.

## Existing evidence and remaining U12 work

| Area | Evidence reused or new | Status |
|---|---|---|
| F5 review / API | test_ure2_f5_compatibility, actual U10 all-six saved/ephemeral and U11 consumers | Existing tests passed in U11 full backend; new U12 tests not run |
| F6 | test_ure2_f6_compatibility and actual U11 NPC plan -> math -> v4 replay | Existing limited behavior; verify U12 integrated compatibility |
| F7 / NPL1 | test_ure2_f7_compatibility, test_ure2_npl_compatibility | Existing component evidence; combined real consumer/long-run evidence still to consolidate |
| Lifecycle | test_ure2_lifecycle, test_ure2_schema_migration, test_ure2_u10_legacy_history_restore, U11 v3/v4 | Existing tests; whole U12 exact-SHA rerun required |
| Actual UI | existing F8 real browser flow + new U12 saved recipe browser | New flow not executed; ephemeral recipe API coverage exists, ephemeral browser path not yet separately proven |
| Fictional fixtures | existing test_ure_contest_cross_genre, contest cohort/precision/factor tests, new genre workflow API tests | Need complete mapping to all §7 required cases; not all cases proven by these new tests |
| Production multi-input/output | test_ure_production_batches math supports multiple inputs/outputs, but ProductionSpec v1 in rule_engine.py exposes one input and one output in reviewed action. | **Contract gap to resolve** in actual reviewed consumer or explicitly user-approved scope; do not represent single-input fixtures as sci-fi multi-input manufacturing. |
| Performance | existing U05 optional detached 100-stage profile; new saved 100-turn workload | Not measured; mixed workload and phase-level evidence remain to consolidate |
| Full phase exit | exact local API/UI/Windows matrix | OPEN |

Do not reopen or weaken the accepted U11 solely to satisfy U12; repair genuine new integration defects on U12 successor. No real provider or real saves, no manual/awaited CI, only single-chat writes. Do not declare LOCAL_ACCEPTED or proceed to NPL2 until U12 formal exit has passed.

## Commands for eventual integrated candidate (not an authorization to run intermediate formal acceptance)

Backend focused additions:
```powershell
cd apps/api
python -m pytest -q tests/test_ure2_u12_genre_workflows.py tests/test_ure2_lifecycle.py tests/test_ure2_genre_neutrality.py tests/test_ure2_f5_compatibility.py tests/test_ure2_f6_compatibility.py tests/test_ure2_f7_compatibility.py tests/test_ure2_npl_compatibility.py tests/test_ure2_schema_migration.py tests/test_ure2_u10_legacy_history_restore.py tests/test_ure2_u11_recipe_consumers.py tests/test_ure_contest_cross_genre.py
python -m pytest -q -s tests/u12_workload.py
python -m pytest -q
```
Web: typecheck, test, test:review-page, test:product-flow, test:ure2-flow, build. Windows: same required isolated startup/restore/idempotency/shutdown/CheckOnly plus new loopback browser flow. Expand exact matrix as remaining actual consumers are completed. Record logs, exit codes, counts, peak memory, throughput, exact SHA, original worktree unchanged. No source edits by OpenCode.
