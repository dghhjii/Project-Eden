# NPL 2.0 — N15 Formal Exit

Status: **IN PROGRESS**. N15-01 is LOCAL_ACCEPTED at `47dce58f5c3eb82990622dd7f3b6acccd88f28d0`; NPL2 full regression is LOCAL_ACCEPTED at `92df0f87cfd1f0b06c5cf9e2af0e0b49cce068c6`; N15-02 is a new historical-court integration candidate pending Windows-local acceptance. No NPL 2.0 formal exit is claimed.

## Entry baseline

- N14-03 exact candidate: `caf112b5d06c9b512d52af5074d3ef28f846f66b`, user-reported Windows local result: 3 passed / 0 failed / 0 skipped (two API tests and one real browser test).
- N14-01 and N14-02 were previously reported locally accepted at their recorded SHAs in [N14 execution](./NPL_2_N14_EXECUTION.md).
- N14-03 acceptance proves the reviewed-world → saved gameplay → visible F8 result path for the selected N02/URE2/N04 scenario. It does not prove all N14/N15 architecture rows or the formal phase exit.
- N15-01 exact Windows-local acceptance: five genre cases plus N14 bridge/N02/N04 regression = 28 passed / 0 failed / 0 skipped / 0 xfail at `47dce58f5c3eb82990622dd7f3b6acccd88f28d0`.
- Full regression repair candidate `92df0f87cfd1f0b06c5cf9e2af0e0b49cce068c6` is user-reported LOCAL_ACCEPTED: backend 4781 passed / 0 failed / 3 skipped; frontend product-flow 1 passed. It is the exact base for the current N15-02 branch.
- Do not silently rebase onto a divergent main or overwrite either accepted candidate.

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

## Remaining N15 formal-exit obligations

N15-01 and N15-02 are bounded integration slices only. The formal exit remains blocked until evidence covers the complete NPL 2.0 matrix:

1. **All 25 registered operations:** each needs a real positive and negative downstream consumer. Reuse existing tests only when the exact behavior and consumer are actually asserted; a registry entry, static validator, or test-name inventory is not proof.
2. **Five genre workflows:** historical/ancient politics, wuxia, cultivation, modern workplace/business, and science-fiction settings must differ in mechanics and actual outcomes, not merely labels or resource names. N15-01 covers one shared N02/URE2/N04 workflow across five distinct mechanical contracts; remaining N03/N05/N08–N13 cross-module paths still need evidence.
3. **Long-run game time:** 7-day, 30-day and 365-day fixtures with multiple active processes, branch changes, merge/split, terminal outcomes, save/reload and backup restore. Equivalent time chunking must preserve canonical effects; real decision boundaries must remain explicit.
4. **Failure and authority boundaries:** forged IDs/refs/amounts, unsupported operations, unknown/contradictory guards, stale revisions, permission escalation, forced NPC intention, invalid knowledge, duplicate effects, exhausted budgets, resource conflicts, recursion/loop bounds, cancel/reschedule, rollback/retry/replay, old-save migration and scope isolation.
5. **Performance:** pin synthetic workload size, active-process count, queue/catch-up limits, AST/step bounds, Windows baseline, latency, peak memory and throughput before measuring. No post-hoc threshold reduction. Record provider calls as zero and local/fake decision counts.
6. **URE2 joint integration:** prove NPL effects consume actual accepted URE2 results through shared WorldState/F3 contracts, not preview values or fabricated fields.
7. **Formal gate:** exact frozen SHA, complete required Windows-local matrix and evidence. This is distinct from a local acceptance of an individual N15 slice. F9 remains blocked until URE2 and NPL2 formal exits are both accepted.

The current higher-authority workflow is `PROJECT_MASTER_PLAN.md §0.16` and `AGENTS.md §6`: OpenCode is a read-only Windows-local acceptance runner, and Windows local evidence is the validation gate. Older architecture wording about CI/independent-main evidence is superseded for the current workflow; do not run GitHub Actions as an acceptance dependency or bypass any platform protection.

No production implementation or formal phase status may be inferred from a passing test-plan or documentation update.


## N15-02 — historical court investigation across turns

**Implementation/test candidate; NOT LOCAL_ACCEPTED.** Branch `feature/npl2-n15-02-historical-court-20261206`, based directly on the accepted full-regression SHA `92df0f87cfd1f0b06c5cf9e2af0e0b49cce068c6`. Functional test checkpoint: `5bf9c593028070c3a0404ad592dfbeca7a43c296`; final follow-ups clarify stale comments/docstring and rename the source-failure fixture/test ID; behavior and assertions are unchanged. The only code/test change is new file `apps/api/tests/test_npl2_n15_historical_court.py`; production code is unchanged.

The two tests exercise one synthetic, manually F5-reviewed fictional court world through real Saved and Ephemeral HTTP consumers:

1. A reviewed N08 program is bound to an F7 goal thread and starts an N09 persisted process with an N10 Delay cursor.
2. At the accepted +20 game-minute boundary, N10 resumes. N08 executes N03 private-rumor introduction and an atomic parallel N04 goal-owned task + N05 schedule group.
3. A later accepted actor interaction reveals the rumor to the protagonist without rewriting the original private event; a separate later interaction transmits a derived message only to the worker.
4. N05's restriction activates at its exact due game minute, blocks the actual F2 work rule/F8 eligibility, and expires after its configured duration. N10's second Delay/FIRE stage is checked.
5. F7 goal-thread/task/event projections and F3 saved/ephemeral parity, SQLite reload and duplicate-request rejection are asserted.
6. The negative case makes the required N04 source unavailable after the temporal boundary and proves the N03/N04/N05 composition does not partially commit; the N10 process remains due/waiting.

**Coverage claimed by this slice:** N03, N04, N05, N08, N09 and N10. The final test file does not include the earlier N02 item-introduction draft; do not claim N02 lifecycle coverage from N15-02. N11/N12/N13 and URE2 contest/progress/evolution are not covered. This is one historical-court cross-turn scenario, not the complete historical-politics genre or NPL2 formal exit.

### Exact local acceptance for N15-02

Use one isolated Windows detached worktree at the final exact branch HEAD. OpenCode is read-only. From `apps/api`, run sequentially:

```powershell
python -m pytest -q tests/test_npl2_n15_historical_court.py
python -m pytest -q tests/test_npl2_entity_lifecycle.py tests/test_npl2_n03_social_information.py tests/test_npl2_n04_environment_task.py tests/test_npl2_n05_constraints_scheduling.py tests/test_npl2_n08_composition.py tests/test_npl2_n09_lifecycle.py tests/test_npl2_n10_scheduler.py tests/test_story_threads.py
```

The focused file should collect 2 tests. Both commands must exit 0 with zero failures, errors, skips or xfails. Record exact HEAD, actual collection counts, elapsed time, exit codes and log paths. No default backend full suite is required for this bounded test-only slice because the full backend regression was just accepted at its exact parent SHA; no GitHub Actions, live provider, paid call or real player save. Any failure returns to this same chat for a scoped repair and a new SHA.
