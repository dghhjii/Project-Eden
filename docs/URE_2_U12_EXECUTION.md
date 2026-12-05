# URE2-U12 formal exit — implementation and validation matrix

**Status:** LOCAL_ACCEPTED — exact tested SHA `411bfd3e3d397831febce97ab1c7ed2d14d90e5e`; finite evidence boundaries and final disposition below.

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


## Final local-only acceptance handoff (2026-12-05)

Supersedes the preliminary matrix and old instructions above. Per user's latest directive, all runtime, regression, UI, Windows and performance acceptance is executed by OpenCode **on the user's Windows machine**, not GitHub Actions. GitHub is source history/delivery only. No remote CI dispatch, polling, status gate or substitution. Sole ordinary ChatGPT chat is the only developer; OpenCode performs no repair or project writes. No NPL2 start before U12 disposition.

Code/test checkpoint: `ce5d6e1c566cc9febc1af653d71dc10e28873866`; subsequent commits are handoff documentation only. U11 stays frozen at `2794ed0f3f1d995f011aa1a8a9617eb70a105193`. Current U12 HEAD including handoff is the exact SHA communicated separately. No test execution or measured performance claimed by the development chat; local worktree state must be verified by OpenCode.

### Implemented rule contract

The former single-input/output ProductionSpec V1 remains unchanged for backward compatibility. Additive ProductionSpecV2 uses explicit integer version 2 and per-grade inputs (attribute/unit/amount/loss), outputs (attribute/unit/amount/primary or byproduct), requested batches and interval. The existing U07 compute/probe solver enforces consistent resource roles/units, capacity, losses, grade and failure constraints. Reviewed capacities derive from integer attribute declarations, not model arguments. F2 actual action, F3 independent recomputation, F8 option preflight, U10 reviewed static and U11 dynamic graph write sets all bind the exact resources. Conditional V2 standalone actions use actor gates; conditional V2 composition is refused without an instance-local gate interpreter. V2 requires composition V2; historical V1 wire shape and hashes remain. V2 direct action persists normal authoritative rule effect/event; no separate per-batch standalone audit schema is claimed. Composition uses existing private receipt/recomputation audit.

Test examples: vehicle factory three inputs/two outputs; capacity-limited sci-fi module factory; partial/blocked batches, byproduct, loss, quality grades, invalid versions/units/roles/keys, forged F2 effect, genuine F5 static graph with project progress and evolution, stale graph missing waste, dynamic both scopes. Browser fixture now uses actual V2 manufacturing.

### Phase evidence matrix (new SHA: UNVERIFIED throughout)

| Obligation | Executable evidence |
|---|---|
| U01/U02 math and mixed attributes | Full backend includes test_ure_math, U02 scale/equipment/factor tests and existing migration; no new real-world calibration. |
| U03 review/init | Full backend initialization/cohort/migration, real F5 manual review in new factory fixture. |
| U04 check | Full backend graded checks/audits; all-six U10 both APIs. |
| U05 contest | Actual saved individual, named group, homogeneous target, 1 vs aggregate 10,000, fictional cross-genre, factors, immunity, restore and conservation suites. New detached 10,000 vs 1,000 numerical sensitivity case in test_ure_contest_channels. Dual anonymous populations via real saved API are not established by that detached test; do not claim full bilateral cohort deployment. Existing limited U05 behavior remains. |
| U06 progress | Actual saved runtime/continuation, review and mixed factory workflow. |
| U07 production | V1 historical full suite; V2 direct/dynamic/static both APIs, capacity, unit, grade, loss, multiple inputs/outputs, forged result, saved reload. |
| U08 allocation | Full existing allocation dispatch/consumer/contended policy tests, actual all-six graph; no new autonomous multi-party policy introduced here. |
| U09 evolution | Full evolution/interval/merge tests, genre bounds and mixed factory chain. |
| U10 composition | Full structures, nested/repeat/branch/shared-clock/concurrency/tamper/cursor/restore matrix, real all-six saved + ephemeral. New genuine F5 static factory and mixed 100-turn workload. |
| U11 proposal | Full existing 90-test matrix, live-capability rebind, actual F6 actor-local waiting execution/v4 audit; new real saved browser Fake JEV flow, including close/confirm/reload/replay. |
| F5/F6/F7/NPL1 compatibility | F5 actual review, F6 real NPC plan and event, F7 component guard and accepted U10 event, NPL narrative program's actual director/URE/F6/F7 consumer and restore tests; existing URE2 NPL coexistence component test (not a full new NPL2 phase). |
| Five genres × two APIs | test_ure2_u12_genre_workflows ten distinct parameter cases plus two actual sci-fi V2 cases; modern factory both APIs; existing wuxia/cultivation/modern/ancient/scifi contest cases. |
| UI | Existing F8 live browser import/review/save/restore + new saved Fake JEV preview/discard/confirm/reload with exact V2 math. Both API scopes have actual tests; no separate ephemeral browser flow claimed. |
| Lifecycle | Full backend including legacy v8/v16, current schema, restore/tamper, U10/U11 v3/v4 and mixed workload actual SQLite backup/recovery/duplicate. |
| Long workload | Two separate fresh-process fixed 100-turn saved workloads (single production; 3-stage mixed factory). Existing U05 detached precision benchmark opt-in, not a saved dual-cohort campaign. |
| Windows | scripts/Test-Ure2LocalWindows.ps1 — local copy of existing launcher checks with exact detached worktree and temp database guards, no GitHub Actions call. |
| Full exit | Pending exact-SHA local evidence and architecture disposition; no claims of unexecuted results or unimplemented scope. |

Preserve U11 limitations: actor-local NPC waiting, pending journal non-crash-atomic, ordinary planning can write technical revision/history/usage. All synthetic fixture rates and numeric examples are fictional game rules. Distinguish detached dual-population and single-scope UI evidence from a real dual-cohort deployment or ephemeral browser session. If a required architecture row lacks evidence or an unapproved scope gap remains, report it explicitly instead of claiming unrestricted URE2 exit.

### Complete commands

Verify origin and original checkout clean/unpushed status; do not reset/clean it. Fetch the named U12 branch for synchronization only. Use a new detached linked worktree pinned to the delivered full SHA; no real .env or real saves, fake/mock only, never copy real credentials. Run in existing installed test environment, logs outside tracked tree. Record exact commands, exit codes, pytest counts, conditional skip reasons, environment and raw traces. Do not edit to fix failures or thresholds. All tests below must run; report failures even if some later independent checks pass.

From apps/api:

```powershell
python -m pytest -q tests/test_ure2_u12_multi_production.py tests/test_ure_production_multi_adapter.py tests/test_ure2_u12_genre_workflows.py tests/test_ure2_lifecycle.py tests/test_ure2_genre_neutrality.py tests/test_ure2_f5_compatibility.py tests/test_ure2_f6_compatibility.py tests/test_ure2_f7_compatibility.py tests/test_ure2_npl_compatibility.py tests/test_ure2_schema_migration.py tests/test_ure2_u10_legacy_history_restore.py tests/test_ure2_u10_composition_complete.py tests/test_ure2_u10_ephemeral_all_six.py tests/test_ure2_u11_recipe_consumers.py tests/test_ure_contest_cross_genre.py tests/test_ure_contest_channels.py tests/test_ure_contest_api_integration.py tests/test_ure_contest_factor_sensitivity.py tests/test_ure_contest_homogeneous_cohort.py tests/test_ure_contest_named_group.py tests/test_ure_contest_categorical_immunity.py tests/test_npl_narrative_program.py
python -m pytest -q -s tests/u12_workload.py -k test_100_turn_reviewed_saved_workload
python -m pytest -q -s tests/u12_workload.py -k test_100_turn_reviewed_mixed_factory_workload
$env:EDEN_U05_BENCHMARK = "1"
python -m pytest -q -s tests/test_ure_contest_precision_workload.py -k benchmark
Remove-Item Env:EDEN_U05_BENCHMARK
python -m pytest -q
```

Run each benchmark in a fresh Python process. Both saved profiles: 100 accepted turns, <=300 s each, >=1/3 turn/s, <=768 MiB peak process working set (provisional pre-run targets). Mixed profile requires 300 stages, exact per-turn oracle, 23 minutes/turn, 100 unique persisted audit events, restore and duplicate refusal; separately report backup/restore seconds. U05 detached benchmark uses its own pinned target and tracemalloc metric (not Windows working set). Report host OS/build, CPU, RAM, Python, disk, timings, throughput and peak bytes, including failures. No loosening after the fact.

From apps/web:

```powershell
npm run typecheck
npm test
npm run test:review-page
npm run test:product-flow
npm run test:ure2-flow
npm run build
```

Browser runner uses actual loopback backend and OS-assigned ports; ensure Playwright browser and the chosen Python environment are available (PYTHON may point to the installed test interpreter). No real API credentials.

From isolated repository root in PowerShell 7:

```powershell
pwsh -NoProfile -File .\scripts\Test-Ure2LocalWindows.ps1 -ExpectedSha (git rev-parse HEAD)
git status --porcelain
git rev-parse HEAD
```

Before this command compare HEAD against the **delivered full SHA**, not merely the branch name. Windows script checks detached linked worktree, unchanged tracked files, example-only .env, empty temp DB and idle ports; runs CheckOnly, foreign-process safety, startup, SQLite autosave, backup restore/restart, idempotency/conflict, continued play and shutdown. Preserve logs; if ports occupied report blocker, never terminate unrelated processes. Verify original checkout still unchanged and ports released.

Pass criterion: all required focused/full/default and explicit benchmark/Browser/Windows checks pass on identical exact SHA, no failed/error, only justified pre-existing conditional skips; no fabricated results, no relaxed assertions. Any implementation defect returns to sole development chat. Only after actual evidence may the chat decide LOCAL_ACCEPTED and the URE2 formal exit; NPL2 then follows.


## Focused failure repair and revalidation (2026-12-05)

Exact prior candidate `0a5be00432b3855119a4cc7051bd815dfbc21c71` failed user-forwarded local focused tests (209 passed, 4 failed, 90.59 s, exit 1). Failure cases: `test_actual_structured_production_conserves_all_channels[2-2-True/False]` and `test_scifi_multi_input_energy_manufacturing_capacity[True/False]`. All four are lawful partial production (output capacity or input energy limits), not missing mathematical capacity support. F2's partial-result guard required an objective receipt; standalone V2 omitted it. The repaired F2 carries the actual typed U07 ProductionResult as an excluded invocation-local witness; F3 independently settles and compares the complete receipt, candidate, outcome and consumed minutes, and rejects other simultaneous authorities. The authoritative clock uses actual V2 elapsed minutes even when less than the requested maximum. V1 and composition contracts are unchanged. Added genuine F2 receipt observation and both-scope negative tests for absent/forged receipt and forged time. No original assertions removed. No local execution of this repair by ChatGPT.

Re-run the entire above local matrix on the newly delivered exact SHA. In particular `tests/test_ure2_u12_multi_production.py` and `tests/test_ure2_u12_genre_workflows.py` must pass all previous and new cases; do not treat prior 209 passes as evidence for a changed SHA. OpenCode runs only the existing prescribed tests in the isolated checkout; no temporary diagnostic script creation/execution, production/test edits, or Git ref changes. No Actions acceptance. U12 remains NOT LOCAL_ACCEPTED until all evidence is returned.


## Mixed factory workload follow-up (2026-12-05)

User-forwarded local evidence at `c87d90551845994810cf48a9b2935cfb338d5937`: single workload passed (1 passed, 89.53 s, exit 0), mixed workload failed at turn 2 (`composition_no_effect`, exit 1, 5.45 s). Source inspection identifies the constant U06 node attempt ID, which collides with the last persisted attempt and triggers the existing repeat guard; V2 composition now rebinds both typed action and proposal to the existing deterministic activity/node/instance ID while keeping the same U06 project and save scope. The old isolated checkout remains untouched. Three-turn saved factory regression and 100-turn unique attempt/same project checkpoint assertions added; original 100-turn performance, resource, time, audit and restore criteria remain. New candidate has not been executed. Complete other old-SHA checks, then verify all outstanding failures on the final exact candidate before declaring U12 accepted.


## U12 integrated remaining-failure repair (2026-12-05)

- Exact rejected Windows acceptance `c87d90551845994810cf48a9b2935cfb338d5937`: user reports full backend 4368 passed / 3 skipped / 0 failed (658.09 s pytest, exit 0), Windows exit 0 (89.9 s), frontend typecheck/unit/product-flow/ure2-flow/build pass. Mixed saved factory turn 2 failed `composition_no_effect`; inherited `1ab97236cf5e72692b87bbf4a7ec904dd41bde81` preserves the attempt-ID repair and additional regressions. U05 detached 32-span/10,000-per-side benchmark: 325.41 s, 0.3073 stages/s, 627541 traced Python bytes, outside target despite pytest exit 0. World Review browser line 140 and F8 saved trusted-action line 262 timed out (2/4 pass). Final local report not yet received.
- U05 source repair: calculate static ordered participation/coverage/rates once per stage, hold minute-local counters separately from deeply validated immutable population, recheck actual affordable/unfinished rate availability, validate public sides at exit. Same exact per-minute integration, carry, credit, protection, progress, stop order, step receipts, replay commitment and public types. Added explicit heterogeneous/zero-rate-member coverage and credit boundary oracle. No threshold, benchmark workload, measurement or existing precision assertion changed.
- Browser source repair: retain strict authoritative saved-state envelope, use structured identity assertion before generic saved identity mismatch. World Review mock now supplies authoritative state on successful saved turns and reload, with an explicit read-only action-options response; original narrative, retry-id, confirmation, branch/global outcome and reload assertions preserved. The previous null-state mock is incompatible with the actual U12 saved-state contract; no relaxation of production validation.
- All changes belong to one successor candidate on the existing branch, not separate acceptance handoffs. Developer runtime cannot clone GitHub (DNS resolution failed); no repository pytest/Playwright execution claimed. Keep old Windows isolated checkout untouched; no Actions acceptance. Final report additions and any further necessary repair must be incorporated before freezing and delivering the complete candidate. U12 NOT LOCAL_ACCEPTED; NPL2 blocked. Commands and unchanged thresholds above still apply.


## Local acceptance disposition — 2026-12-05

**LOCAL_ACCEPTED (executed U12 matrix), exact tested code SHA `411bfd3e3d397831febce97ab1c7ed2d14d90e5e`.** User forwarded OpenCode PASS; detached worktree exact and clean, original project unchanged. Report `work/eden-u12-acceptance-411bfd3.md`, logs `work/log-u12-411bfd3-*`; developer cannot directly access Windows logs. Focused 221 passed; full 4370 passed / 3 skipped / 0 failed. Single 100 turns 67.78 s / 151.1 MiB. Mixed 100 turns twice 242.26 / 259.12 s, 300 stages, peak 174.9 MiB, resource/time/100 unique audits/backup restore/duplicate refusal passed. The 300 s target applies to measured loop excluding backup/restore; full pytest wall times 309.60 / 313.01 s. U05 maximum 9.50 s / 10.52 stages/s; all three configurations within targets. Web 23 unit, Review Page 4/4, product-flow, ure2-flow, typecheck, build; Windows isolation passed. All three c87d905 failures eliminated. No Actions acceptance or main merge implied.

Nonblocking observation: generic saved identity message unreachable with selection; consider free-action negative regression. Evidence boundaries: bilateral anonymous cohorts not fully demonstrated via actual Saved API; no independent ephemeral browser end-to-end test. These are retained limitations, not proof of unrestricted support. Architecture §7 requires no unapproved scope reduction; the user's instruction to proceed while retaining these limitations is interpreted as acceptance of the finite demonstrated scope, not deletion of the remaining coverage obligations. Preserve them for integration follow-up. U11 limitations remain; no live providers or real saves. NPL2 N01 is next, on a successor of this accepted tree, not stale main or a historical parallel candidate. Documentation-only recording does not change tested code SHA.
