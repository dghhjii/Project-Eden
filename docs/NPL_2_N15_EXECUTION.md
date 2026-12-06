# NPL 2.0 — N15 Formal Exit

Status: **IN PROGRESS**. N15-05 primitive-consumer closure is LOCAL_ACCEPTED at 4cbd3f9450bbaecc6b400953c9d0a7c9ca41dfdb; N15-02 historical-court integration is the current exact-SHA Windows-local acceptance candidate; N15-04 remains a separate performance candidate. No NPL 2.0 formal exit is claimed.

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


## N15-02 — historical court cross-turn integration

**FROZEN_LOCAL_ACCEPTANCE_CANDIDATE; NOT LOCAL_ACCEPTED.** Branch: feature/npl2-n15-02-historical-court-20261207; exact parent: 4cbd3f9450bbaecc6b400953c9d0a7c9ca41dfdb (N15-05 LOCAL_ACCEPTED). The existing integration test is already present at the parent SHA as apps/api/tests/test_npl2_n15_historical_court.py (379 lines, two tests). This branch does not duplicate or rewrite that test and makes no production-code changes; its changes are limited to the execution/status handoff documents.

The positive Saved/Ephemeral HTTP scenario uses real existing consumers across accepted turns: persisted N08/N09 wait → N10 resume on accepted game time → N03 private rumor and scoped reveal/transmission → N04 goal-owned investigation task → N05 scheduled restriction and exact FIRE continuation → ordinary F2 action blocked while active and accepted after expiry → F7 goal-thread projection → SQLite reload and duplicate-request 409. The negative scenario supplies a non-accepted N04 source and asserts the N03/N04/N05 atomic group has no partial effect; the pending schedule and due wait cursor remain persisted.

### Exact local acceptance for N15-02

From apps/api, use one isolated detached Windows worktree at the exact frozen candidate SHA and run:

```powershell
python -m pytest -q tests/test_npl2_n15_historical_court.py
```

Expected: **2 passed / 0 failed / 0 errors / 0 skipped / 0 xfail**. Record exact HEAD, collection/result counts, exit code, elapsed time and log path. This is the only new test file for this slice. The N15-05 accepted base already supplies the dependency baseline; do not repeat the separate N14-05 226-case regression batch, the default backend full suite, GitHub Actions, or unrelated browser checks. If the focused file exposes a real defect, return to this branch for a narrowly scoped repair without weakening the assertions.

All fixtures use synthetic worlds, Fake completion/JEV and disposable SQLite. No live provider, paid call, real player save or production clock. Passing this slice is not N14/NPL2 formal exit and does not unblock F9.
## N15-03 — multi-process lifecycle and 365-day durability

**LOCAL_ACCEPTED** at exact SHA `9546bbe737ad7f72dc11c911f81295c6a6d48c54` on branch `feature/npl2-n15-03-multiprocess-longrun-20261206`. User-forwarded OpenCode Windows detached-worktree evidence: the N15-03 long-run file 2 passed; the seven-file N09/N10/N08/story-thread/N03/N06/backup-restore regression 244 passed; total **246 passed / 0 failed / 0 skipped / 0 xfail**. The long-run test covers two independently reviewed processes, F7 merge/split/terminal outcomes, 7/30/365 game-day checkpoints, 730 saved turns, chunking-specific schedule receipt revisions, SQLite backup/restore and replay integrity. The accepted branch remains frozen.

## N15-04 — bounded performance and load profile

**Candidate; Windows-local acceptance pending.** Branch: `feature/npl2-n15-04-fix-sibling-receipts-20261207`. Repair parent: `f0c299397ac28b3818d16321c8e5f4ad5a6f6b73`; N15-03 accepted baseline: `9546bbe737ad7f72dc11c911f81295c6a6d48c54`. The current `main` is divergent; do not rebase this candidate onto it or modify the sealed N15-03 branch.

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

**LOCAL_ACCEPTED** at exact SHA 4cbd3f9450bbaecc6b400953c9d0a7c9ca41dfdb, branch feature/npl2-n15-05-consumer-closure-20261207. User-forwarded OpenCode Windows evidence: test_npl2_n15_05_primitive_consumers.py **51 passed**; the nine-file registry/resource/entity/social/environment/constraint/opportunity regression group **194 passed**; total **245 passed / 0 failed**. Coverage audit confirmed 25/25 positive downstream consumers and 25/25 negative downstream consumers. Relative to 291a905b, the tested change was limited to two assertion-line corrections in that test file (+2/-2). This is a bounded N15-05 acceptance only, not N15 or NPL2 formal exit.
## Remaining N15 formal-exit obligations

N15-01, N15-02 and N15-05 are bounded vertical/consumer slices only. The formal exit remains blocked until evidence covers the complete NPL 2.0 matrix:

1. **All 25 registered operations:** each needs a real positive and negative downstream consumer. Reuse existing tests only when the exact behavior and consumer are actually asserted; a registry entry, static validator, or test-name inventory is not proof.
2. **Five genre workflows:** historical/ancient politics, wuxia, cultivation, modern workplace/business, and science-fiction settings must differ in mechanics and actual outcomes, not merely labels or resource names. N15-01 covers one shared N02/URE2/N04 workflow across five distinct mechanical contracts; N15-02 covers one historical-court N03/N04/N05/N08–N10/F7 cross-turn path; remaining N05/N08–N13 cross-module and genre paths still need evidence.
3. **Long-run game time:** 7-day, 30-day and 365-day fixtures with multiple active processes, branch changes, merge/split, terminal outcomes, save/reload and backup restore. Equivalent time chunking must preserve canonical effects; real decision boundaries must remain explicit.
4. **Failure and authority boundaries:** forged IDs/refs/amounts, unsupported operations, unknown/contradictory guards, stale revisions, permission escalation, forced NPC intention, invalid knowledge, duplicate effects, exhausted budgets, resource conflicts, recursion/loop bounds, cancel/reschedule, rollback/retry/replay, old-save migration and scope isolation.
5. **Performance:** pin synthetic workload size, active-process count, queue/catch-up limits, AST/step bounds, Windows baseline, latency, peak memory and throughput before measuring. No post-hoc threshold reduction. Record provider calls as zero and local/fake decision counts.
6. **URE2 joint integration:** prove NPL effects consume actual accepted URE2 results through shared WorldState/F3 contracts, not preview values or fabricated fields.
7. **Formal gate:** exact frozen SHA, complete required Windows-local matrix and evidence. This is distinct from a local acceptance of an individual N15 slice. F9 remains blocked until URE2 and NPL2 formal exits are both accepted.

The current higher-authority workflow is `PROJECT_MASTER_PLAN.md §0.16` and `AGENTS.md §6`: OpenCode is a read-only Windows-local acceptance runner, and Windows local evidence is the validation gate. Older architecture wording about CI/independent-main evidence is superseded for the current workflow; do not run GitHub Actions as an acceptance dependency or bypass any platform protection.

No production implementation or formal phase status may be inferred from a passing test-plan or documentation update.
