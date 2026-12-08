# NPL 2.0 — N15 Formal Exit

Status: **FORMAL_ACCEPTED (2026-12-07)** at tested SHA `f5f666c459eb55dab4bac35d00644d0c77e5722d`; all three GitHub CI jobs passed under the user's revised full-feature acceptance workflow.

## 2026-12-07 — NPL 2.0 formal exit and F9 entry

**NPL2 FORMAL_ACCEPTED** under the user's 2026-12-07 approval to use GitHub CI for complete-feature acceptance. Exact tested SHA: `f5f666c459eb55dab4bac35d00644d0c77e5722d`, [CI run 47716436021](https://github.com/dghhjii/Project-Eden/actions/runs/47716436021), all three jobs successful: API full suite **4908 passed / 0 failed / 3 skipped** in 950.20s, Web typecheck/tests/browser/build PASS, Windows launcher/SQLite save/backup/restore/restart PASS. Previous run 47713918658 failed 37 CancelledError cases; the two-test-file environment isolation repair was verified by the succeeding full suite. N15-15 is included in the passing full suite; do not claim an additional Windows-local N15-15 test run. Existing N15-01–14 bounded local evidence and performance/long-run/cross-genre evidence remain recorded. Three full-suite skips are reported, not silently counted as passes. URE2 U12 prior finite formal exit: `411bfd3e3d397831febce97ab1c7ed2d14d90e5e` (user-forwarded Windows acceptance). No main merge or live provider validation is claimed.

**F9 entry authorized and unblocked.** F9 branch `feature/f9-cross-genre-stability-20261207` inherits the exact accepted NPL2 code baseline. Scope per PROJECT_MASTER_PLAN.md: at least five distinct genre worlds; 10–20+ consecutive turns each; success/failure/blocked/free-input/interaction/task/branch scenarios; save migration/backup/recovery; event/knowledge/relationship/resource/time invariants; performance/state growth/repeated actions. Reuse existing evidence where it actually proves requirements. Implement outstanding cross-genre product stability as one complete feature, run only necessary targeted checks during development, and perform one unified acceptance after completion. No new intermediate formal gates. F11 then F10 remain the required sequence. Fake/mock ports and disposable databases only. The following older work records are historical, not current blockers.

## Entry baseline

- N14-03 exact candidate: `caf112b5d06c9b512d52af5074d3ef28f846f66b`, user-reported Windows local result: 3 passed / 0 failed / 0 skipped (two API tests and one real browser test).
- N14-01 and N14-02 were previously reported locally accepted at their recorded SHAs in [N14 execution](./NPL_2_N14_EXECUTION.md).
- N14-03 acceptance proves the reviewed-world → saved gameplay → visible F8 result path for the selected N02/URE2/N04 scenario. It does not prove all N14/N15 architecture rows or the formal phase exit.
- N15 branch starts from the exact N14-03 candidate above. Do not silently rebase onto a divergent main or overwrite the accepted candidate.

## N15-01 — five mechanically distinct genre bridges

**Scope:** extend the actual N14 N02 → URE2 U07 → N04 bridge through five distinct fictional mechanics:

| Genre | Raw input | Secondary input | Primary output | By-product | Game minutes |
| --- | --- | --- | --- | --- | ---: |
| Ancient | grain (sack) × 2 | water (litre) × 1 | brick × 1 | straw × 1 | 4 |
| Wuxia | rare herb (bundle) × 3 | inner breath × 2 | healing pill × 2 | herb residue × 1 | 6 |
| Cultivation | spirit herb (sprig) × 2 | spirit stone × 1 | foundation pill × 1 | spirit ash × 1 | 3 |
| Modern | components (piece) × 4 | electricity (kWh) × 3 | device × 1 | scrap × 2 | 5 |
| Science fiction | power cell × 3 | coolant (litre) × 2 | habitat module × 1 | spent coolant × 2 | 7 |

Each case must traverse the actual F5 manual review and confirmation, N02's accepted grant after a blocked ordinary action, F8 action-option eligibility in both scopes, URE2 multi-input/multi-output settlement, N04 task creation from the exact accepted F2 event, F7 owner-qualified goal-thread projection, and F3 SQLite persistence/replay rejection.

The test deliberately varies units, input ratios, outputs, by-products and accepted game-time costs. It is not a production-balance or genre-completeness claim.

### Exact local acceptance for N15-01

From `apps/api`, using one isolated detached worktree at the exact frozen SHA:

```powershell
python -m pytest -q tests/test_npl2_n15_cross_genre.py
python -m pytest -q tests/test_npl2_n14_ure_bridge.py tests/test_npl2_n02_consumers.py tests/test_npl2_n04_environment_task.py
```

Expected for the new focused file: 5 passed / 0 failed / 0 skipped. Record actual collection, counts, exit codes, elapsed time and logs. The regression command must also exit 0 with zero failures/skips. Do not run the default backend full suite or GitHub Actions for this slice.

All fixtures use synthetic WorldDefinitions, Fake completion/JEV, and disposable SQLite. No real provider, paid call, production clock, or real player save.

**LOCAL_ACCEPTED** at exact SHA `47dce58f5c3eb82990622dd7f3b6acccd88f28d0`: user-forwarded Windows result for the focused five-genre file, **28 passed**. This is the bounded N02/URE2/N04 production-bridge slice, not the full cross-genre NPL matrix.


## N15-02 — historical court cross-turn integration

**COVERED by N14-05; no separate branch or acceptance required.** The exact test file `apps/api/tests/test_npl2_n15_historical_court.py` has identical Blob `c5887b6a76b02d00e36e8cecdd128845ae6b1ec9` at N14-05 SHA `0baaaf588757bbce25ede7752c054bd0f9aaf089` and N15-05 base `4cbd3f9450bbaecc6b400953c9d0a7c9ca41dfdb`. N14-05 Windows acceptance included the two tests in its **226 passed** result; the same two tests were independently rerun at `4cbd3f9450bbaecc6b400953c9d0a7c9ca41dfdb` and passed **2/2**. Covered path: N03 scoped information, N04 goal-owned task, N05 schedule, N08 atomic composition, N09 persistence, N10 resume, F7 thread, Saved/Ephemeral parity, SQLite reload and replay rejection. Do not duplicate or re-run this slice.

## N15-03 — multi-process lifecycle and 365-day durability

**LOCAL_ACCEPTED** at exact SHA `9546bbe737ad7f72dc11c911f81295c6a6d48c54` on branch `feature/npl2-n15-03-multiprocess-longrun-20261206`. User-forwarded OpenCode Windows detached-worktree evidence: the N15-03 long-run file 2 passed; the seven-file N09/N10/N08/story-thread/N03/N06/backup-restore regression 244 passed; total **246 passed / 0 failed / 0 skipped / 0 xfail**. The long-run test covers two independently reviewed processes, F7 merge/split/terminal outcomes, 7/30/365 game-day checkpoints, 730 saved turns, chunking-specific schedule receipt revisions, SQLite backup/restore and replay integrity. The accepted branch remains frozen.

## N15-04 — bounded performance and load profile

**LOCAL_ACCEPTED** at exact SHA `2f803a227d17ba24c9156518fe439c1e467f83c8`, branch `feature/npl2-n15-04-fix-sibling-receipts-20261207`. User-forwarded Windows result: focused performance file 4 passed; sibling/atomicity regressions 18 passed; N15 long-run/genre/history 9 passed; N08/N09/N10/story-thread/N14 regressions 160 passed; total **191 passed / 0 failed**. Measured: 8 reviewed programs, 8 persisted waiting roots, 8 completed due processes, 8 accepted N05 FIRE receipts; compile 0.059s, N08/N09 saved turn 6.82s, N10 due turn 14.09s, end-to-end 20.97s, 0.568 due processes/s, traced peak 7.4 MiB, provider calls 0. Repair parent: `f0c299397ac28b3818d16321c8e5f4ad5a6f6b73`; N15-03 accepted baseline: `9546bbe737ad7f72dc11c911f81295c6a6d48c54`. The current `main` is divergent; do not rebase this candidate onto it or modify the sealed N15-03 branch.

This candidate changes one scoped production file (`apps/api/app/services/turn_coordinator.py`) and the focused performance test; the remaining changes update coordination/status documentation. It replaces the rejected `b12c72e` queue benchmark: that version monkeypatched `resume_waiting_stage`, so it could not establish real N10 execution or queue behavior. The first real-chain candidate `c527c70c260fb912863bf5262d91a2cfc4366915` exceeded the per-character goal cap and tried to resume an immediate N05 `apply` as a `fire`; `f0c299397ac28b3818d16321c8e5f4ad5a6f6b73` fixed those fixture defects and passed the 8-root maximum-load test, but its fresh local run exposed two additional failures: the direct Delay helper activated N08 in the same F3 turn as the N05 accept receipt, and the generic N05 due queue fired the schedule owned by an N10 sibling that had been deferred by the one-attempt-per-F7-thread rule. The current repair advances the direct helper through an accepted F3 turn before N08 activation, and reserves exact N05 FIRE proposals belonging to still-waiting N10 cursors from the generic queue. N10 cursors completed in the current turn are excluded from that reservation set; a deferred sibling remains pending until its own N10 continuation. No permission guard, threshold or expected receipt count is weakened.

### Actual execution workload

The maximum-load case uses one synthetic F5-reviewed world, Fake completion, and the test suite's disposable SQLite database:

1. Eight distinct reviewed N06 roots, each with one owner-qualified N05 `scheduling/schedule` dependency, compile and appear in the real N08 activation plan. The eight N05 schedules are independently registered through their real F2/F3 owner on distinct setup turns while holding game time fixed, so all eight pending instances share the same due minute.
2. Eight distinct owner-qualified F7 goal threads are linked to those roots. Synthetic goals are distributed across non-player characters, respecting the `CharacterProfile.goals` maximum of eight per character; no character's authored goals are overwritten. Real N08 activation reaches each root's Delay before its N05 capability; no speculative effects are committed.
3. The real N09/F3 reconciliation creates eight durable process instances and the Saved Turn endpoint persists them in SQLite.
4. A subsequent accepted turn advances the game clock to the shared due boundary. The real N10 due-queue selector calls the real `resume_waiting_stage`, which re-enters N08's owning N05 `scheduling/schedule` consumer for each due process. N05 emits its real `fire` receipt for each previously accepted pending schedule, and F3 commits eight distinct FIRE receipts and the updated cursor/stage ledgers in the same saved turn.
5. A separate real saved-turn case creates two roots on one F7 thread. N10 commits only one sibling process in that accepted turn. The generic N05 queue must not consume the deferred process's FIRE receipt: its schedule remains `pending` with no FIRE event until the next accepted turn, when N10 resumes it and F3 associates its exact FIRE receipt with that process. The test verifies both intermediate ownership and the final two distinct per-process receipt IDs. No resume callback is monkeypatched.

The N06 ninth-root rejection means eight is the maximum valid root count in one world; the load case therefore reaches the maximum valid eight-process due queue rather than manufacturing 64 impossible duplicate process identities. The separate sibling case proves the one-attempt-per-thread guard under real execution.

### Fixed bounds and thresholds

| Bound | Required boundary |
| --- | ---: |
| Reviewed N06 programs per world | 8 accepted; ninth rejected |
| N10 due processes attempted per turn | 8 maximum; real workload saturates 8 |
| Processes attempted per F7 thread per accepted turn | 1 maximum; sibling remains due |
| Delay horizon | 10,080 game minutes (7 days); +1 rejected |
| Repeat iterations | 8; +1 rejected |
| Persisted completed-stage keys per process | 64 accepted; 65th rejected by F3 |

Performance thresholds are fixed before the Windows run and must not be relaxed after observing results:

- Compile the maximum 8 reviewed roots: **≤5.0 s**.
- Real Saved Turn containing 8 N08 waiting-root attempts plus N09 reconciliation and SQLite persistence: **≤30.0 s**.
- Real Saved Turn containing 8 due N10 continuations, owning N05 effects and F3 cursor/receipt commit: **≤30.0 s**, at least **0.25 completed due processes/s**.
- Compile + both measured saved turns: **≤60.0 s**.
- Python-traced peak allocation: **≤128 MiB**. OpenCode must additionally record Windows process peak working set and require **≤768 MiB**.
- Live provider calls: **0**. Fake primary completion calls: exactly 2 for the maximum-load case and 3 for the sibling-deferral case. The Fake JEV/social-simulation call count is captured in the performance JSON rather than assumed.

The Delay/Repeat schema maxima and the 64/65 stage-ledger boundary remain explicit tests. The measured due workload uses a short accepted game-time advance so that the performance run measures catch-up execution, not 14 extra clock-advancement turns.

### Exact local acceptance

Use one isolated detached Windows worktree at the exact candidate SHA. From `apps/api`, run sequentially:

```powershell
python -m pytest -q -s tests/test_npl2_n15_performance.py
python -m pytest -q tests/test_npl2_n15_long_run.py
python -m pytest -q tests/test_npl2_n09_lifecycle.py tests/test_npl2_n10_scheduler.py tests/test_npl2_n08_composition.py tests/test_story_threads.py tests/test_npl2_n03_social_information.py tests/test_npl2_n06_typed_dsl.py tests/test_backup_restore.py
```

The new focused file has four tests. It must print one `N15-04-PERFORMANCE` JSON line with compile time, N08/N09 saved-turn time, N10 due-turn time, due throughput, SQLite process/receipt counts, fake-call counts and traced peak memory. Record actual collection/pass/fail/skip/xfail counts, exit codes, elapsed time, logs, exact HEAD, Windows build/CPU/RAM/Python version and peak working set.

To preserve the accepted N14 scope, also run the existing N14 regression matrix documented in `docs/NPL_2_N14_EXECUTION.md`: the three API pytest groups (external composer/pair/grant; URE2/U10 restore and repair; N14 full integration/URE bridge) and `npm run test:n14-browser` from `apps/web`. Compare the result with the already accepted N14 baseline; no skips, missing files or unexplained test-count reduction are acceptable. Do not substitute the default backend full suite.

All fixtures remain synthetic, providers fake/mock, and SQLite disposable. No full backend suite, GitHub Actions acceptance, live provider, real player save or production-clock test for this slice. A failure returns to this same development chat; do not edit the frozen worktree or weaken thresholds/assertions.

## N15-05 — all 25 primitive positive/negative consumers

**LOCAL_ACCEPTED** at exact SHA `4cbd3f9450bbaecc6b400953c9d0a7c9ca41dfdb`, branch `feature/npl2-n15-05-consumer-closure-20261207`. User-forwarded Windows result: focused consumer matrix **51 passed**, nine-file registry/resource/entity/social/environment/constraint/opportunity regression **194 passed**, total **245 passed / 0 failed**. All 25 positive and all 25 negative real downstream consumers were exercised; the live-registry completeness assertion passed. No production code changed in this slice.

## N15-06 — N13 verified recipe cache through real HTTP consumers

**LOCAL_ACCEPTED** at exact SHA `d8c28f40a66db073eab45ebe03c27ec5c16d4096`, branch `feature/npl2-n15-06-recipe-cache-http-20261207`. User-forwarded Windows evidence: **161 passed / 0 failed** across the focused cache HTTP test and its N13/N14/N08/URE consumer regressions. Production code unchanged.

The test drives the real Ephemeral HTTP turn three times and the real Saved Turn once. It proves: a recipe is cached only after actual N08/F3 acceptance; the same intent/world/state/scope reuses the verified structure without a second JEV call while all three primitive owners execute and emit their receipts; a reviewed N05 delay change invalidates the dependency commitment and forces a fresh JEV proposal with the changed due result; and a Saved session cannot reuse the Ephemeral-scope cache binding. Fake primary/JEV ports and disposable SQLite only.

Exact Windows-local acceptance from `apps/api`, sequentially:

```powershell
python -m pytest -q tests/test_npl2_n15_06_recipe_cache_http.py
python -m pytest -q tests/test_npl2_n13_dynamic_recipe.py tests/test_npl2_n14_director_recipe_http.py tests/test_npl2_n14_ure_result_consumption.py
python -m pytest -q tests/test_npl2_n08_composition.py tests/test_npl2_n09_lifecycle.py tests/test_npl2_n10_scheduler.py tests/test_npl2_n03_social_information.py tests/test_npl2_n05_constraints_scheduling.py tests/test_session_turn_atomicity.py
```

Acceptance commands above were run on the exact SHA and reported 161 passed / 0 failed. This closes only the verified recipe-cache HTTP slice; it does not establish NPL2 formal exit or unblock F9.

## N15-07 — five-genre N03/N04/N05 consumer integration through N11-N13 HTTP

**LOCAL_ACCEPTED** at exact SHA `f7f1ca481e3912d7fcc35c1d2a18639ca3611e2f`, branch `feature/npl2-n15-07-cross-genre-consumer-integration-20261207`. User-forwarded OpenCode Windows evidence: focused five-genre consumer test 5 passed; Director recipe HTTP + dynamic recipe + URE result-consumption regression 29 passed; N03/N04/N05/N08 + turn atomicity regression 107 passed; total **141 passed / 0 failed**. No production code changed. This is a finite slice only; NPL2 formal exit and F9 remain blocked.

The five parameterized cases exercise actual Ephemeral and Saved HTTP turn endpoints with Fake primary/JEV ports and disposable SQLite. Each case varies the reviewed N03 relationship target, N04 location-effect duration, and N05 schedule duration/due horizon. Assertions cover exact accepted F3 owner receipts, N03 relationship projection, N04 location availability, N05 durable schedule, N11 evidence-backed Director direction, N12 cooldown, and N13 recipe-cache/usage. The next accepted turn verifies cooldown behavior. N09/N10 durability and resume remain covered by N15-02/N15-03 evidence; this slice adds no new long-run claim.

## N15-08 — five-genre 365-day equivalent-time partition closure

**LOCAL_ACCEPTED** at exact SHA `dc8ac5f10a490aaa2e0dd4a79588e4c848f7ea4f`, branch `feature/npl2-n15-08-full-horizon-partition-20261207`. User-forwarded Windows evidence: five-genre 365-day equivalence 5 passed plus long-run/URE/N02/N04/atomicity regressions 26 passed; **31 passed / 0 failed / 0 skipped**. Production code unchanged; accepted N15-03 long-run test unchanged.

N15-01 already creates five mechanically distinct, manually reviewed ancient, wuxia, cultivation, modern and science-fiction worlds, then drives the real N02 grant → URE2 multi-input/multi-output production → N04 exact-event task path through Saved and Ephemeral HTTP. N15-08 extends each of those five actual post-production states through one full 365-day horizon using two legal partitions: two 720-minute transitions/day and four 360-minute transitions/day. It compares the complete semantic WorldState at **7, 30 and 365 days**. Before normalization, each generated schedule event's `turn_index` is checked against the event's absolute minute and the partition size; the event's ID, timestamp, visibility, causal links, summary and all other fields remain exact. For schedule memories, the source event, witness, content, importance and source reference remain exact; their generated ID and `turn_index` are first checked against the source event, then projected to the stable `(source_event_id, character_id)` identity because the generated ID embeds the accepting turn. The top-level `turn_index` is likewise the expected partition commit count. Event and memory collections are sorted by semantic keys before comparison; no unrelated fields are dropped. Resources, tasks, NPL/F7 projections, and all other serialized state fields must match. All transitions must be accepted without warnings. The existing N15-03 730-Saved-turn, multi-process, backup/restore evidence remains separately unchanged.

From `apps/api`, run sequentially in one detached Windows worktree at the exact frozen HEAD:

```powershell
python -m pytest -q tests/test_npl2_n15_cross_genre.py
python -m pytest -q tests/test_npl2_n15_long_run.py tests/test_npl2_n14_ure_bridge.py tests/test_npl2_n02_consumers.py tests/test_npl2_n04_environment_task.py tests/test_session_turn_atomicity.py
```

Both commands were run at the exact SHA and reported 31 passed / 0 failed / 0 skipped. N15-08 closes only five-genre 360-vs-720-minute partition equivalence through 365 days, not NPL2 formal exit.

## N15-09 — ancient-world production and dynamic-story integration

## NPL2-N15-09 — ancient-world production and dynamic-story integration (2026-12-07)

**LOCAL_ACCEPTED** at exact SHA `3fedc8ea1d0942996d0dbb0e635fec386765cacd`, branch `feature/npl2-n15-09-ancient-world-minimal-20261207`. User-forwarded OpenCode Windows evidence: focused ancient-world test 1 passed; N13 recipe/Director HTTP and URE result-consumption plus N08/N03/N04/N05 regressions 107 passed; total **108 passed / 0 failed**. One test file changed (+21/-1 relative to its preceding checkpoint); production code unchanged. It proves the ancient production contract through N02 grant, actual URE2 multi-input/multi-output Saved/Ephemeral settlement, exact-event N04 task, N03/N04/N05 accepted-event consumers, N08/N11/N12/N13 HTTP recipe path, cooldown, cache/usage and persistence. The branch is sealed; N15-10 extends the same end-to-end proof to the four remaining genres. This is a bounded slice, not NPL2 formal exit.


## N15-10 — remaining four genres through production and dynamic-story HTTP

## NPL2-N15-10 — remaining four genres through production and dynamic-story HTTP (2026-12-07)

- Branch: `feature/npl2-n15-10-remaining-genres-full-stack-20261207`; exact base: N15-09 LOCAL_ACCEPTED SHA `3fedc8ea1d0942996d0dbb0e635fec386765cacd`.
- Candidate test: `apps/api/tests/test_npl2_n15_10_remaining_genres_integration.py`; production code unchanged.
- Four parameterized cases cover wuxia, cultivation, modern workplace and science-fiction. Each uses its own N15-01 reviewed production mechanics (two inputs, primary output and by-product), then traverses N02 grant, actual URE2 Saved/Ephemeral production, exact production-event N04 task, N03 relationship + N04 environment + N05 schedule consumers on a fresh accepted actor event, and the N08/N11/N12/N13 Fake-JEV recipe path through HTTP.
- Assertions retain exact accepted receipts, resource balances, production output/by-product, task event linkage, relationship evidence, location/schedule state, Director cooldown, recipe-cache/usage and SQLite persistence. A subsequent turn checks cooldown and persistence. No production implementation or permission changes.
- OpenCode is read-only. From `apps/api`, run sequentially in one detached Windows worktree at the exact frozen HEAD:
  1. `python -m pytest -q tests/test_npl2_n15_10_remaining_genres_integration.py`
  2. `python -m pytest -q tests/test_npl2_n15_09_ancient_world_integration.py tests/test_npl2_n15_cross_genre.py tests/test_npl2_n15_06_recipe_cache_http.py tests/test_npl2_n13_dynamic_recipe.py tests/test_npl2_n14_director_recipe_http.py tests/test_npl2_n14_ure_result_consumption.py`
  3. `python -m pytest -q tests/test_npl2_n08_composition.py tests/test_npl2_n09_lifecycle.py tests/test_npl2_n10_scheduler.py tests/test_npl2_n03_social_information.py tests/test_npl2_n04_environment_task.py tests/test_npl2_n05_constraints_scheduling.py tests/test_session_turn_atomicity.py`
- Require zero failures/errors/skips/xfails on every command. Capture exact HEAD, counts, exit codes, elapsed time and logs. Synthetic reviewed worlds, Fake completion/JEV and disposable SQLite only; no default backend full suite, GitHub Actions, live provider or real player save.
- User-forwarded OpenCode Windows evidence at exact SHA `ca74f08042c97efff83ee812e31889b59a75a155`: focused four-genre suite 4 passed; N15-09/N15-cross-genre/N13/N14/URE regressions 36 passed; N08/N09/N10/N03/N04/N05/atomicity regressions 148 passed; total **188 passed / 0 failed**. **LOCAL_ACCEPTED**. This slice does not establish NPL2 formal exit or unblock F9.

## N15-11 — cross-genre N13 recipe refusal and authority boundaries

**LOCAL_ACCEPTED** at exact SHA `7398df1771aa67b3fe2bc9021926d93495ad9612`, branch `feature/npl2-n15-11-cross-genre-recipe-authority-20261207`. User-forwarded Windows evidence: 40 cross-genre authority cases + 74 N13/N15-05 regressions + 167 N06/N07/N08/N15-09/N15-10 regressions = **281 passed / 0 failed**. Production code unchanged.

The accepted matrix reuses five mechanically distinct reviewed worlds across Saved and Ephemeral scopes. Unknown capability IDs, invented write-sets and duplicate edges are refused without cache or WorldDefinition/WorldState mutation. Valid bindings are invalidated by changed WorldState snapshots and changed reviewed N04 dependencies.

## N15-12 — cross-genre Saved Turn rollback, exact retry and replay refusal

**LOCAL_ACCEPTED** at exact SHA `7321630198388e7a9a3dcfdaba23742a7250a625`, branch `feature/npl2-n15-12-cross-genre-saved-rollback-20261207`. User-forwarded OpenCode Windows evidence: focused cross-genre rollback/retry/replay test 5 passed; N15-09/N15-10/N15-06 regression 6 passed; N08/N09/N10/atomicity regression 89 passed; total **100 passed / 0 failed**. Production code unchanged. New test: `apps/api/tests/test_npl2_n15_12_cross_genre_saved_rollback.py`; production code unchanged.

Five mechanically distinct reviewed worlds (ancient, wuxia, cultivation, modern workplace and science-fiction) each execute the actual N03/N04/N05 consumers through the N13 → N08 dynamic recipe path and the Saved Turn HTTP endpoint. A forced SQLite insert failure must leave the saved WorldState, history, turn count and runtime metadata unchanged; the exact same request ID must then commit the three owner receipts once; replay of the committed request must return 409 without adding another turn or receipt. The N13 recipe structure is fake-JEV supplied and locally rebound on retry. This extends the existing one-world N08 rollback proof to all five genre worlds and the complete N13 consumer path; it does not close the remaining full failure/authority matrix.

From `apps/api`, sequentially at the exact frozen HEAD:

```powershell
python -m pytest -q tests/test_npl2_n15_12_cross_genre_saved_rollback.py
python -m pytest -q tests/test_npl2_n15_09_ancient_world_integration.py tests/test_npl2_n15_10_remaining_genres_integration.py tests/test_npl2_n15_06_recipe_cache_http.py
python -m pytest -q tests/test_npl2_n08_composition.py tests/test_npl2_n09_lifecycle.py tests/test_npl2_n10_scheduler.py tests/test_session_turn_atomicity.py
```

Require zero failures/errors/skips/xfails. Capture exact HEAD, counts, exit codes, elapsed time and logs. Synthetic reviewed worlds, Fake primary/JEV and disposable SQLite only; no live provider, real player save, default backend full suite or GitHub Actions. **NOT LOCAL_ACCEPTED** pending exact-SHA Windows evidence.

## N15-13 — URE2 resource-conflict and conservation boundaries

**LOCAL_ACCEPTED** at exact SHA `56b9b99c34df37747e5a7fc4d5f6bfc2b626eeb0`, branch `feature/npl2-n15-13-ure2-resource-conflicts-20261207`. User-forwarded OpenCode Windows evidence: focused conflict file 3 passed; URE composition/state/production-adapter/batch regressions 73 passed; URE2 Saved production/concurrency/NPL compatibility regressions 10 passed; total **86 passed / 0 failed**. One new test file; production code unchanged.

The focused tests prove: parallel producers cannot spend the same input stock under distinct outputs; sequential stages re-read the post-debit balance and an atomic recipe rolls back when the later consumer is blocked; independent disjoint stock flows can still settle together. The tests exercise the real URE2 composition state executor and production adapter without providers or persistent player data.

## N15-14 — legacy saved NPL snapshot migration and integrity

**LOCAL_ACCEPTED** at exact SHA `a838acb76f337677877ac503e863e7e95662d1be`, branch `feature/npl2-n15-14-legacy-save-migration-20261207`. User-forwarded OpenCode Windows evidence: focused v18/v19 migration file 2 passed; URE2 schema migration/N09 lifecycle/N12 Director regressions 46 passed; database migration/turn atomicity/N15-13 regressions 24 passed; total **72 passed / 0 failed**. Only `apps/api/tests/test_npl2_n15_14_legacy_save_migration.py` changed; production code unchanged.

The synthetic historical fixture updates the legacy snapshot and its final accepted-state commitment atomically. It then exercises the real `get_session()` load/migration path, verifies version-owned NPL process/relation preservation and rejection of later Director cooldown fields, and checks persisted v20 state plus idempotent reload. The accepted-state commitment guard remains enabled.

## N15-15 — URE2 and NPL joint Saved Turn rollback/retry/replay

**FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED.** Branch `feature/npl2-n15-15-ure2-joint-rollback-20261207`, based on exact N15-14 LOCAL_ACCEPTED SHA `a838acb76f337677877ac503e863e7e95662d1be`. Candidate SHA is recorded in the handoff; no local result is claimed here.

The new test `apps/api/tests/test_npl2_n15_15_ure2_joint_rollback.py` reuses the actual F5-reviewed six-family URE2 composition and the real NPL branch/N04 consequence from N14-07. It injects a SQLite failure at the authoritative `session_turns` append after both URE2 and NPL candidate effects have been computed. It requires the saved WorldState, history, turn count, runtime metadata and composition audit to remain unchanged; the same request ID must then commit all six URE2 receipt families and the NPL consequence exactly once; replay must return 409 without duplicating either side. Fake completion/JEV and disposable SQLite only; no production implementation changes.

From `apps/api`, sequentially at the exact frozen SHA:

```powershell
python -m pytest -q tests/test_npl2_n15_15_ure2_joint_rollback.py
python -m pytest -q tests/test_npl2_n14_ure_result_consumption.py tests/test_ure2_u10_composition_complete.py
python -m pytest -q tests/test_npl2_n08_composition.py tests/test_session_turn_atomicity.py tests/test_npl2_n15_12_cross_genre_saved_rollback.py
python -m pytest -q tests/test_npl2_n15_13_ure2_resource_conflicts.py tests/test_npl2_n15_14_legacy_save_migration.py
```

Require zero failures/errors/skips/xfails. Record exact HEAD, counts, exit codes, elapsed times and logs. Do not run the default backend full suite or GitHub Actions for this slice.

## Remaining N15 formal-exit obligations

N15-01 through N15-11 now have bounded accepted evidence; N15-08 closes the 365-day equivalent-time partition matrix; N15-09/10 close the five-genre positive URE2-to-NPL consumer path. N15-12 is the current five-genre Saved Turn rollback/retry/replay candidate. The formal exit remains blocked until evidence covers the complete NPL 2.0 matrix:

1. **All 25 registered operations:** each needs a real positive and negative downstream consumer. Reuse existing tests only when the exact behavior and consumer are actually asserted; a registry entry, static validator, or test-name inventory is not proof.
2. **Five genre workflows:** historical/ancient politics, wuxia, cultivation, modern workplace/business, and science-fiction settings must differ in mechanics and actual outcomes, not merely labels or resource names. N15-01 covers one shared N02/URE2/N04 workflow across five distinct mechanical contracts; N15-02 is covered by N14-05; N15-07 covers N03/N04/N05 and N11–N13 consumers across five genres; N15-09/10 prove the complete positive URE2 + N03/N04/N05 + N08/N11/N12/N13 HTTP chain across all five settings. N15-11 adds cross-genre N13 forged-proposal and stale-binding refusal evidence; broader failure/authority boundaries remain subject to the remaining matrix.
3. **Long-run game time:** bounded N15-03 LOCAL_ACCEPTED evidence covers two active processes, F7 merge/split/terminal outcomes, 7/30/365-day checkpoints, 730 saved turns, SQLite backup/restore and replay integrity. N15-08 LOCAL_ACCEPTED at `dc8ac5f10a490aaa2e0dd4a79588e4c848f7ea4f` extends equivalent-time comparison to all 7/30/365-day checkpoints (360-minute versus 720-minute partitions); user-forwarded Windows matrix: 31 passed / 0 failed.
4. **Failure and authority boundaries:** forged IDs/refs/amounts, unsupported operations, unknown/contradictory guards, stale revisions, permission escalation, forced NPC intention, invalid knowledge, duplicate effects, exhausted budgets, resource conflicts, recursion/loop bounds, cancel/reschedule, rollback/retry/replay, old-save migration and scope isolation. N15-11 LOCAL_ACCEPTED specifically covers cross-genre N13 unknown-capability, invented-write-set and duplicate-edge refusal plus snapshot/dependency pinning in Saved/Ephemeral scopes. N15-12 currently tests (pending local evidence) actual five-genre Saved Turn SQLite rollback, exact retry and replay refusal through N13/N08/N03/N04/N05.
5. **Performance:** N15-04 LOCAL_ACCEPTED pins the synthetic 8-program/8-due-process workload and thresholds; Windows evidence records latency, throughput, traced peak memory and zero provider calls. Any additional formal workload/AST bounds must remain fixed before measurement.
6. **URE2 joint integration:** N15-09/10 LOCAL_ACCEPTED prove the five-genre positive production-to-NPL chain; N14-07 covers actual contest/progress/evolution results driving NPL branches in Saved/Ephemeral scopes; N15-13 closes solver-level resource conflict/conservation; N15-15 adds the same-Saved-Turn URE2 + NPL transaction rollback/retry/replay boundary and remains pending exact Windows-local evidence.
7. **Formal gate:** exact frozen SHA, complete required Windows-local matrix and evidence. This is distinct from a local acceptance of an individual N15 slice. F9 remains blocked until URE2 and NPL2 formal exits are both accepted.

The current higher-authority workflow is `PROJECT_MASTER_PLAN.md §0.16` and `AGENTS.md §6`: OpenCode is a read-only Windows-local acceptance runner, and Windows local evidence is the validation gate. Older architecture wording about CI/independent-main evidence is superseded for the current workflow; do not run GitHub Actions as an acceptance dependency or bypass any platform protection.

No production implementation or formal phase status may be inferred from a passing test-plan or documentation update.
