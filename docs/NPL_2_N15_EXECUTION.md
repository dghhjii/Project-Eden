# NPL 2.0 — N15 Formal Exit

Status: **IN PROGRESS**. N15-01 is LOCAL_ACCEPTED at its exact reported Windows SHA. N15-02 is an implementation candidate pending Windows-local acceptance. No NPL 2.0 formal exit is claimed.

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

Exact accepted candidate: `47dce58f5c3eb82990622dd7f3b6acccd88f28d0`, branch `feature/npl2-n15-cross-genre-integration-20261206`. User-forwarded OpenCode Windows report: focused file 5 passed (8.80s); regression files 1 + 5 + 17 passed (2.77s, 3.46s, 3.49s); total 28 passed / 0 failed / 0 skipped / 0 xfail. Detached worktree was clean at the exact SHA. No production file changed.

All fixtures use synthetic WorldDefinitions, Fake completion/JEV, and disposable SQLite. No real provider, paid call, production clock, or real player save.

## N15-02 — historical court investigation across turns

**Implementation candidate only; not LOCAL_ACCEPTED.** Branch `feature/npl2-n15-historical-court-integration-20261206`, based on the exact N15-01 accepted SHA above. Code/test checkpoint: `fe2ef2a91fbd7a549eb3395afe25cf27346de6d9`.

The new `apps/api/tests/test_npl2_n15_historical_court.py` creates one manually reviewed fictional court world and executes the following through actual Saved and Ephemeral HTTP consumers:

1. A persisted N08/N09 program starts on a developing F7 investigation thread and records an N10 Delay cursor.
2. At the accepted 20-minute game-time boundary, one voluntary Mira → Worker interaction resumes the process. N08 executes N03 private-rumor introduction, then an atomic parallel group containing N04 goal-owned investigation-task introduction and N02 item introduction from prior player-known evidence.
3. The separate, unreserved N05 natural consumer accepts a 30-minute restriction from the same newly accepted actor interaction. It fires after 10 game minutes and blocks the actual ordinary F2 work action / N05 eligibility.
4. A later accepted Mira → protagonist interaction reveals the rumor only to the protagonist; another accepted Mira → Worker interaction transmits a separate derived message only to that recipient. The original rumor remains private to Mira.
5. After 30 more accepted game minutes, N05 expires and the F2 work action becomes valid again. F7 task/thread projection, F3 reload and request replay rejection are asserted.
6. A negative case makes the required N04 owner unavailable after the temporal boundary and proves the N03 prefix and N02 parallel leg do not partially commit. N05 is deliberately outside that N08 atomic group and may accept its independent schedule; the N10 cursor remains due.

This slice covers N02 entity lifecycle, N03 information, N04 task ownership, N05 game-time scheduling, N08 sequence/parallel composition, N09 process-to-F7 binding, N10 persisted resume, F7 goal-thread projection and F3 Saved/Ephemeral persistence. It does not claim N11/N12/N13 coverage or the complete historical-politics genre workflow.

### Exact local acceptance for N15-02

From `apps/api`, one isolated Windows detached worktree at the exact frozen SHA, run sequentially:

```powershell
python -m pytest -q tests/test_npl2_n15_historical_court.py
python -m pytest -q tests/test_npl2_entity_lifecycle.py tests/test_npl2_n03_social_information.py tests/test_npl2_n04_environment_task.py tests/test_npl2_n05_constraints_scheduling.py tests/test_npl2_n08_composition.py tests/test_npl2_n09_lifecycle.py tests/test_npl2_n10_scheduler.py tests/test_story_threads.py
```

The new focused file should collect 2 tests; record actual counts. Both commands must exit 0 with zero failures, errors, skips or xfails. Record exact HEAD, elapsed times and log paths. If any failure occurs, return the evidence to this same development chat for a scoped repair and a new SHA. OpenCode remains read-only. No default backend full suite, GitHub Actions, real provider, paid call or real player save.

All fixtures use the existing offline Fake Primary/social path, synthetic reviewed worlds and disposable SQLite. The game clock advances only through accepted StateDelta values; there is no wall-clock worker.

## Remaining N15 formal-exit obligations

N15-01 is one vertical integration slice only. The formal exit remains blocked until evidence covers the complete NPL 2.0 matrix:

1. **All 25 registered operations:** each needs a real positive and negative downstream consumer. Reuse existing tests only when the exact behavior and consumer are actually asserted; a registry entry, static validator, or test-name inventory is not proof.
2. **Five genre workflows:** historical/ancient politics, wuxia, cultivation, modern workplace/business, and science-fiction settings must differ in mechanics and actual outcomes, not merely labels or resource names. N15-01 covers one shared N02/URE2/N04 workflow across five distinct mechanical contracts; remaining N03/N05/N08–N13 cross-module paths still need evidence.
3. **Long-run game time:** 7-day, 30-day and 365-day fixtures with multiple active processes, branch changes, merge/split, terminal outcomes, save/reload and backup restore. Equivalent time chunking must preserve canonical effects; real decision boundaries must remain explicit.
4. **Failure and authority boundaries:** forged IDs/refs/amounts, unsupported operations, unknown/contradictory guards, stale revisions, permission escalation, forced NPC intention, invalid knowledge, duplicate effects, exhausted budgets, resource conflicts, recursion/loop bounds, cancel/reschedule, rollback/retry/replay, old-save migration and scope isolation.
5. **Performance:** pin synthetic workload size, active-process count, queue/catch-up limits, AST/step bounds, Windows baseline, latency, peak memory and throughput before measuring. No post-hoc threshold reduction. Record provider calls as zero and local/fake decision counts.
6. **URE2 joint integration:** prove NPL effects consume actual accepted URE2 results through shared WorldState/F3 contracts, not preview values or fabricated fields.
7. **Formal gate:** exact frozen SHA, complete required Windows-local matrix and evidence. This is distinct from a local acceptance of an individual N15 slice. F9 remains blocked until URE2 and NPL2 formal exits are both accepted.

The current higher-authority workflow is `PROJECT_MASTER_PLAN.md §0.16` and `AGENTS.md §6`: OpenCode is a read-only Windows-local acceptance runner, and Windows local evidence is the validation gate. Older architecture wording about CI/independent-main evidence is superseded for the current workflow; do not run GitHub Actions as an acceptance dependency or bypass any platform protection.

No production implementation or formal phase status may be inferred from a passing test-plan or documentation update.
