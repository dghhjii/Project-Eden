正式验收目标和依赖以[总方案 §25](PROJECT_MASTER_PLAN.md#25-总开发顺序)及 §0.16 为准；当前一个 ChatGPT 普通聊天独占架构、开发和全部项目写入，Codex 仅只读调度 / 检查 / 转发；完整功能的 Windows 本地验收代理只读执行（当前 N12 指定 Hermes，历史批次可能使用 OpenCode）。GitHub 仅交付、备份和版本追溯，不触发、不等待、不依赖 CI。开始或恢复开发时，先看[项目状态 · 当前快照](PROJECT_STATUS.md#当前快照)、ACTIVE_WORK.md 和[工作流](OPENCODE_WORKFLOW.md)。下文含各阶段在实施当时留下的历史任务、基线与证据。

## 当前执行状态（2026-12-07）

## 2026-12-07 — NPL 2.0 formal exit and F9 entry

**NPL2 FORMAL_ACCEPTED** under the user's 2026-12-07 approval to use GitHub CI for complete-feature acceptance. Exact tested SHA: `f5f666c459eb55dab4bac35d00644d0c77e5722d`, [CI run 47716436021](https://github.com/dghhjii/Project-Eden/actions/runs/47716436021), all three jobs successful: API full suite **4908 passed / 0 failed / 3 skipped** in 950.20s, Web typecheck/tests/browser/build PASS, Windows launcher/SQLite save/backup/restore/restart PASS. Previous run 47713918658 failed 37 CancelledError cases; the two-test-file environment isolation repair was verified by the succeeding full suite. N15-15 is included in the passing full suite; do not claim an additional Windows-local N15-15 test run. Existing N15-01–14 bounded local evidence and performance/long-run/cross-genre evidence remain recorded. Three full-suite skips are reported, not silently counted as passes. URE2 U12 prior finite formal exit: `411bfd3e3d397831febce97ab1c7ed2d14d90e5e` (user-forwarded Windows acceptance). No main merge or live provider validation is claimed.

**F9 entry authorized and unblocked.** F9 branch `feature/f9-cross-genre-stability-20261207` inherits the exact accepted NPL2 code baseline. Scope per PROJECT_MASTER_PLAN.md: at least five distinct genre worlds; 10–20+ consecutive turns each; success/failure/blocked/free-input/interaction/task/branch scenarios; save migration/backup/recovery; event/knowledge/relationship/resource/time invariants; performance/state growth/repeated actions. Reuse existing evidence where it actually proves requirements. Implement outstanding cross-genre product stability as one complete feature, run only necessary targeted checks during development, and perform one unified acceptance after completion. No new intermediate formal gates. F11 then F10 remain the required sequence. Fake/mock ports and disposable databases only. The following older work records are historical, not current blockers.



### N15-04 bounded performance — current repair candidate (2026-12-07)

Branch `feature/npl2-n15-04-fix-sibling-receipts-20261207`, repair parent `f0c299397ac28b3818d16321c8e5f4ad5a6f6b73`, N15-03 accepted baseline SHA `9546bbe737ad7f72dc11c911f81295c6a6d48c54`. This candidate changes one production coordinator file and the focused performance test, plus the N15 execution/status documents. It advances the direct Delay fixture through a real accepted F3 turn before N08 activation, and prevents the generic N05 due queue from consuming FIRE receipts still owned by active N10 wait cursors. A cursor completed by N10 in the current turn is excluded from the reservation set; a sibling deferred by the one-attempt-per-F7-thread rule remains pending until its next N10 continuation, where F3 records the receipt on the correct process. The eight-root real Saved Turn load case remains unchanged. Thresholds: compile ≤5 s; N08/N09 start turn ≤30 s; N10 due turn ≤30 s and ≥0.25 processes/s; combined ≤60 s; traced peak ≤128 MiB; Windows working set ≤768 MiB; zero live provider calls; fake primary and JEV/social-simulation call counts are recorded. Exact Windows-local commands and evidence requirements: `NPL_2_N15_EXECUTION.md`. The previous `f0c2993` candidate failed 2/4 focused tests; current repair pending fresh OpenCode acceptance. No NPL2 formal exit or F9 entry.

### N15-03 multi-process long-run — LOCAL_ACCEPTED

Exact SHA `9546bbe737ad7f72dc11c911f81295c6a6d48c54`; user-forwarded Windows evidence: 246 passed / 0 failed / 0 skipped / 0 xfail across the long-run test and seven-file regression. N15-03 branch remains sealed.

### Historical handoff — N14-05 cross-turn integration

N14-04 LOCAL_ACCEPTED at exact SHA `881ca31f8962d1ee3dcb87725348cb36e1dd46c7`: user-forwarded OpenCode Windows detached-worktree report, 208 + 45 + 2 + 1 = 256 passed / 0 failed / 0 skipped / 0 xfail; all four commands exit 0 (166.33s, 25.30s, 2.28s, 12.49s).

N14-05 reuses the existing historical-court integration tests from exact SHA `e1b626482a62e8213c72c817df5ccdd55ab136af` without changing their assertions. N03 private rumor and scoped information transmission, N04 task, N05 schedule, N08 atomic composition, N09 persisted program, N10 Delay/resume, Saved/Ephemeral parity, F7 thread, SQLite reload and replay rejection; negative missing task source must leave the atomic group uncommitted. N11–N13 and URE contest/progress/evolution remain open.

Branch: `feature/npl2-n14-05-cross-turn-integration-20261206`; parent: `881ca31f8962d1ee3dcb87725348cb36e1dd46c7`. Original N15-02 branch preserved. Production unchanged. From apps/api, sequentially:

```powershell
python -m pytest -q tests/test_npl2_n15_historical_court.py
python -m pytest -q tests/test_npl2_entity_lifecycle.py tests/test_npl2_n03_social_information.py tests/test_npl2_n04_environment_task.py tests/test_npl2_n05_constraints_scheduling.py tests/test_npl2_n08_composition.py tests/test_npl2_n09_lifecycle.py tests/test_npl2_n10_scheduler.py tests/test_story_threads.py
```

Focused file: 2 tests; both commands must exit 0 with zero failures/skips/xfails. OpenCode read-only, exact frozen HEAD, fake providers and temporary SQLite only. No Actions or full suite. No N14/NPL2 formal exit.


NPL2 full regression LOCAL_ACCEPTED at `92df0f87cfd1f0b06c5cf9e2af0e0b49cce068c6`: backend full 4781 passed / 0 failed / 3 skipped; frontend product-flow 1 passed; cross-genre mixed-pool regression 12 passed.

N14-01/02/03 remain LOCAL_ACCEPTED at `287371c52784814223a2617de7d5094d1c8c2f6e`, `24afa9155fee629098cbc527ffb2f555a49cd5b1`, and `caf112b5d06c9b512d52af5074d3ef28f846f66b`.

N14-04 branch `feature/npl2-n14-04-regression-closure-20261206` is based on the accepted full-regression SHA. External grant/pair reconciliation cooldown and WorldState v18-v20 legacy field ownership fixes are already present in that base. The dedicated exact-HEAD Windows matrix is in `docs/NPL_2_N14_EXECUTION.md`; it is **LOCAL_ACCEPTED** at the exact SHA recorded above. N14/NPL2 formal exit and F9 remain blocked.

N13 LOCAL_ACCEPTED: exact user-reported SHA ae9e73f4741c174b5c10ad27bd75e1d88a8410fd; 145 passed / 0 failed / 0 skipped. N13 sealed.

N14-01 LOCAL_ACCEPTED: exact user-reported SHA 287371c52784814223a2617de7d5094d1c8c2f6e; 1 passed / 0 failed / 0 skipped. F5 reviewed world -> saved F8 turn -> F6 local NPC -> F7 evidence -> F3 SQLite.

N14-02 LOCAL_ACCEPTED: exact user-reported SHA 24afa9155fee629098cbc527ffb2f555a49cd5b1; N14 backend modules 2 passed / 0 failed / 0 skipped. N02 grant -> URE2 U07 production -> N04 task from exact accepted event -> F7 goal thread -> F3 SQLite; Saved/Ephemeral parity.

N14-03 LOCAL_ACCEPTED: exact SHA `caf112b5d06c9b512d52af5074d3ef28f846f66b`; two N14 API tests and real Chromium/Vite F8 browser flow passed (3 passed / 0 failed / 0 skipped).

N10 finite LOCAL_ACCEPTED: exact user-reported candidate 4c354ce1fd1df20fec40fc5162fac08d74c8f4657; six commands 270 passed / 0 failed / 0 skipped, plus 165 event-retention passes and an effective FIRE-pin mutation probe. No full NPL2 exit implied.

N11 LOCAL_ACCEPTED: user-reported exact SHA 3e5815ce0e1456740d468273fe31719642ee8668, ref acceptance/n11-3e5815c; user-reported test_story_threads.py 70 passed. This chat verified the exact GitHub commit.

**N08 finite LOCAL_ACCEPTED:** user-forwarded OpenCode result for `c2654339018df50ed15a39d358403cb8eae266e5`: N08 47 passed; N06/N07 combined 115 passed. This closes only the bounded N08 candidate, not N09/N10 or the full NPL2 stage.

**N09 finite LOCAL_ACCEPTED:** exact tested SHA `2fa2cd431818fc3fd9acf5fc2104214b5cfac3d9`; OpenCode report `work/eden-n09-recheck-2fa2.md`. Windows matrix: N09 23, F7 52, N08 47, F3 save 11, N06 63, N07 52 = 248 passed, 0 failed, 0 skipped. Saved/Ephemeral HTTP resolved and injected 409 rollback passed. Merge/Split are accepted at real F3 service level, not HTTP end-to-end. No blocking reproducible defect. Abandoned full F3, HTTP Merge/Split end-to-end, concurrent processes, real providers/saves and full backend remain unverified. See [N09 execution record](NPL_2_N09_EXECUTION.md).


**2026-12-05 NPL2-N01:** LOCAL_ACCEPTED, exact user-forwarded OpenCode PASS SHA 7605228082779583c63f7b5a1c8d19bf8305283f: 156 focused; full backend 4379 passed/3 existing skips/0 failed; Web and Windows pass. No main merge implied.

**2026-12-05 NPL2-N02:** Code/test freeze SHA 86fbeae495501ee98ed67c8179f0638435e78c5e on feature/npl2-n02-chat-integrated-20261205, followed by documentation-only handoff commits. Reviewed resource transfer, authorized ordinary item lifecycle with F2/F3, actual coordinator selection, retained identity and SQLite append rollback; historical NPL1 V1-V5 preserved. **NOT LOCAL_ACCEPTED**: tests not executed by ChatGPT; read the exact targeted selective Windows matrix in docs/NPL_2_N02_EXECUTION.md. No GitHub Actions, no compulsory backend full suite each feature, no N03 development until N02 acceptance. New legacy characters/factions/locations are not enabled by the N02 ordinary-item consumer.

**2026-12-05 NPL2-N02 targeted authorization follow-up:** OpenCode-reported scoped local PASS at exact 569e592278c36540a6c21bb9b26fe626e80d0298: 62 N02 / 337 historical / 144 existing review-compiler; Web/Windows and atomic SQLite rollback passed. Three *coverage gaps*, not known failures, are now backed by new tests at code SHA e9093fb1d53dc8c3aa83ca0c39f2cf9af08a2360 (ReviewConflict/manual revision, compiled model lifecycle stripping, ninth-definition reject); no production changes. New SHA remains **PENDING_TARGETED_RECHECK / NOT LOCAL_ACCEPTED**. Run only the three named cases in docs/NPL_2_N02_EXECUTION.md in a detached worktree; do not rerun the full previous matrix absent a real regression. No GitHub Actions, real provider or main merge.

**2026-12-05 NPL2-N02 LOCAL_ACCEPTED:** user-forwarded OpenCode selective Windows evidence at exact `7cc7b62cb7e4896a93bbf986ea7545d186e74a91`: first code baseline 62 N02 + 337 historical + 144 review/compiler passes, Web typecheck/product-flow and isolated Windows Save/backup/restore/retry checks PASS; three new authorization gaps tested 6 passed and affected files 61 passed. Only three tests and four docs changed after first PASS, no production difference; backend full pytest stopped and **not** passed. Explicitly bounded pre-reviewed ordinary items, resource operations and real SQLite rollback only; no main merge.

**2026-12-05 NPL2-N03 STARTED:** fresh branch `feature/npl2-n03-social-information-20261205` from accepted N02 exact SHA; reviewed six social/information operation family v1, actor-evidence gating, F2/F3 and real coordinator consumer, scoped information recipients and conditional dynamic group permissions with authoritative faction roster, existing Saved/Ephemeral transaction and model stripping. Current **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / UNTESTED**. See `docs/NPL_2_N03_EXECUTION.md` for exact code/test checkpoint, boundaries, selective Windows commands and exclusions. Not an NPL2 stage exit; no GitHub Actions or real models. No N04 until N03 disposition.

**2026-12-05 NPL2-N03 LOCAL_ACCEPTED:** exact `f004cc5d22a19ec5fcac390dae1553bf4550e0cc`, user-forwarded OpenCode bounded PASS; original four failed/unexecuted instances all passed, changed file 19 passed/0 skipped, production tree unchanged vs d5cfbef, previous 7 and 49 passes retained. Migration only projected known_by_refs; authorized JSON reload/real F3 representative and dual APIs/SQLite rollback-retry-409 passed; original worktree unchanged. Full backend, historical schema upgrade, Web, real model and real saves not run. No main merge implied.

**2026-12-05 NPL2-N04:** serial branch `feature/npl2-n04-environment-task-20261205` directly inherits accepted N03, current code/test checkpoint `475a1e2963694b841fabd7615bf6fa01dd50f42c`. Actual reviewed finite environment/task v1 (six new operations plus existing F7 open), F2/F3, clock-scoped location/ordinary-rule eligibility, issuer closure, voluntary task offer and owner objective state, real API tests and persisted receipts. **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED**. Scope, limitations, changed files and selected Windows commands in `docs/NPL_2_N04_EXECUTION.md`. No test execution by development chat, no GitHub Actions, no default backend full or N05 pending disposition.

**2026-12-05 NPL2-N04 LOCAL_ACCEPTED:** exact `c10669b0ac8fcf1fda6b320e923706a84ddf8ec5`; user-forwarded Windows selective PASS: 31+7+390+24=452 backend passed, 0 failure/skip, Web typecheck/product-flow, real dual API and SQLite rollback/retry. Original workspace unchanged. Full backend, historical schema upgrade, native Windows launcher smoke, promotion/recipe-specific negatives, pruning, dedicated frontend assertions and real provider/saves unrun. Foreign owner/paired opportunity refusal probes are narrower than repository regressions. V1/V3 same-name ordinary decline rules may be affected by N04 modifiers; do not generalize dedicated V2/V4/V5 refusal protection. N04 source unchanged; no main merge.

**2026-12-05 NPL2-N05:** serial branch `feature/npl2-n05-constraints-scheduling-20261205` from accepted N04. Code/test checkpoint `926ac4daa2e395790097ca971858ff0fd6d0bd93`; six registered finite constraint/scheduling operations, stable pending identity, accepted game-time boundary, owner cancel/reschedule, bounded goal watch, F2/F3/F8 consumer, receipt validation, bounded retention, atomic Saved/Ephemeral tests. All 25 names registered in finite contracts, not full NPL2. **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED.** No tests run by developer chat. See `docs/NPL_2_N05_EXECUTION.md` for scope/limitations, exact files and selective local matrix. No Actions or default backend full. No N06 before actual acceptance.

**2026-12-05 NPL2-N05 targeted follow-up:** exact d135550c24adf8635506462d150d394def957944 user-forwarded selective local PASS (442 backend, zero failures/skips; Web/product-flow PASS). Two critical unverified authorization paths now have new integrated tests at e22b656ade7c083db327f921b6b45d542bf17e3c: due schedule inert in real read-only preview; real F3 fail-closed warning/atomic pending-state preservation and retry. No production change. **PENDING_TARGETED_RECHECK / NOT LOCAL_ACCEPTED**; only two new cases and changed file in docs/NPL_2_N05_EXECUTION.md required. Preserve all other exclusions (promotion/recipe, schema, native launcher, dedicated UI, probes only, mixed retention, real models/saves and full backend). No GitHub Actions or N06.

**2026-12-06 NPL2-N05 LOCAL_ACCEPTED:** exact `7c0e28773275154c9444da30fc3d772b85cd1a41`; user-forwarded Windows first matrix 442 backend PASS / 0 failed or skipped and Web typecheck/product-flow; new critical boundary cases 2 passed and full changed N05 file 23 passed / 0 failures or skips, production and frontend unchanged. External mutation probes confirmed assertion sensitivity. Original workspace unchanged. Retain fake preview route, one failure-warning cause, probe-only control/capacity, mixed retention, dedicated promotion/recipe, historical schema, native launcher, specific UI, full backend and real provider/saves exclusions. No main merge.

**2026-12-06 NPL2-N06:** serial branch `feature/npl2-n06-typed-dsl-20261206` directly from accepted N05. Production/test checkpoint `3e3069dcd468e4669c8b234963b1093591398b44`. Versioned typed static AST, six structures, eight condition families, all 25 capability references, scope/owner/version/budget/dependency/snapshot binding, normalization and V5 preservation. Actual world review, compiler stripping, Saved review-receipt creation/read, Ephemeral request and save validation. No program execution or runtime condition evaluation (N07/N08/N09). **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED**. See `docs/NPL_2_N06_EXECUTION.md` for exact scope and selective commands. No tests run here, no Actions/default full suite, no N07 before actual disposition.

**2026-12-06 NPL2-N06 PENDING_TARGETED_RECHECK:** candidate `b9797e6cbb9372692a021be7a2891ac1d307fee8` 448 passed / 1 failed (62+90+75+221 passed); actual review test stopped at immutable world-ID guard due to unrelated draft fixture. Test-only repair `7978f653582757929f585a7df232aaa5dcd91a14` uses same synthetic world, preserves identity guard, N06 rejection, revision/storage atomicity and canonical confirmation/reload. No production change; final first report pending. Recheck failed case and changed N06 file only; preserve other passing batches. See docs/NPL_2_N06_EXECUTION.md. NOT LOCAL_ACCEPTED; no N07, Actions or default full suite.

**2026-12-06 NPL2-N06 LOCAL_ACCEPTED:** exact `4be37e19817ab26e6452c99fce09143a5afbdcbe`; user-forwarded actual local repair logs 1 passed former failed case, 63 passed full N06 file, exit codes 0, other unchanged batches 90+75+221 passed (449 total, do not double-count single rerun). Test/document-only repair; production identical. Final OpenCode report pending; later concrete findings may reopen affected scope. Static DSL only, not runtime condition evaluation, execution, real providers/saves or backend full suite. No main merge.

**2026-12-06 NPL2-N07:** serial branch `feature/npl2-n07-condition-evaluation-20261206` from accepted N06, code/test checkpoint `3ca721473ad5cb5f13083c7f68ff00cb481e0e68`. Eight scoped condition families, three-valued logic, actual branch decisions, trigger/stop guards, N02–N05 authoritative reads, explicit N03 disclosure, snapshot/world/observer proof freshness, actual player-only read-only Saved/Ephemeral preview routes and tests. **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED**; no developer-chat test execution. See `docs/NPL_2_N07_EXECUTION.md` for finite visibility contract, limitations and selective local matrix. No Actions/default full suite, no N08 before actual disposition.

**2026-12-06 NPL2-N07 PENDING_TARGETED_RECHECK:** initial `c7d0e5f6b24bcfbd54618d1a84aebd017903c8b1` user-forwarded 50 passed/2 failed N07, 102 + 66 other passes. Two fixture binding mismatches blocked intended paths; test-only repair `33113c35ea5deb80f2dd1b6cc117f2784df56c30` binds real item/state_change and constraint/apply, retains actual transitions and guards. No production change. N07 NOT LOCAL_ACCEPTED; recheck two failed cases and entire N07 file only, preserve unchanged prior evidence. Final first report pending. N06 acceptance remains bounded static combined evidence, not full or single-SHA retest. See docs/NPL_2_N07_EXECUTION.md. No N08, Actions or default full suite.

**2026-12-05 current disposition:** URE2-U12 LOCAL_ACCEPTED / finite URE2 exit at tested SHA `411bfd3e3d397831febce97ab1c7ed2d14d90e5e`. User-forwarded Windows PASS: focused 221, full 4370 passed / 3 skipped / 0 failed, both 100-turn workloads and U05 all targets, Web and Windows pass. See docs/URE_2_U12_EXECUTION.md final disposition for precise metrics, scope limits and report paths. No main merge implied. Next serial feature NPL2-N01 typed capability registry and real dispatch, from accepted successor tree; retain bilateral anonymous Saved API and ephemeral browser coverage obligations. No Actions gate. No N01 implementation or local acceptance claimed yet.

> 以下旧 U11/U12 当前状态描述为历史记录，以上述最新裁定为准。

- URE2-U10 已在精确 SHA `52018a9b100d494e85e72d8d2555a30b26743722` 完成本机完整验收，状态 LOCAL_ACCEPTED；保留原候选分支和所有提交。
- 当前串行开发功能为 URE2-U11 AI 配方提议接口：补全 JEV 结构化 recipe proposal、能力绑定、依赖重验、缓存与遥测，并接入真实玩家 / NPC 消费者。U11 继续使用 Fake JEV，不调用真实 provider。
- U05 已恢复开发资格但仍未完成完整矩阵；U12 负责 URE2 整体退出。URE2 整体退出前不得进入 NPL2；F9、F11、F10 顺序不变。


正式验收目标和依赖以[总方案 §25](PROJECT_MASTER_PLAN.md#25-总开发顺序)及 §0.16 为准；唯一 ChatGPT 普通聊天串行负责架构、开发和修复，OpenCode 只执行完整功能的 Windows 本地验收。GitHub 仅交付、备份和版本追溯，不触发、不等待、不依赖 GitHub CI。开始或恢复开发时，先看[项目状态 · 当前快照](PROJECT_STATUS.md#当前快照)、ACTIVE_WORK.md 和[OpenCode 工作流](OPENCODE_WORKFLOW.md)。下文含各阶段在实施当时留下的历史任务、基线与证据。

| 阶段 | 交付顺序 |
| --- | --- |
| F0–F4 | 基础契约 → 领域数据 → 行动规则 → 状态与持久化 → 回合协调与决策路由 |
| F5–F7 | 世界构筑 → 人物与有限组织 → 剧情图谱与叙事一致性 |
| F7、URE 1.0、NPL 1.0、F8 已正式退出 | URE 2.0 → NPL 2.0 → 两项各自正式退出 → F9 跨题材与长回合 → F11 视觉 → F10 真实模型 |

已验收的有限版本见 [URE 1.0](UNIVERSAL_RESOLUTION_ENGINE_PLAN.md)、[NPL 1.0](NARRATIVE_PRIMITIVE_LIBRARY_PLAN.md) 及 #264/#265 正式记录。2026-12-03 用户新增强制阶段，见 [F8 后交接](POST_F8_ENGINE_EXPANSION.md)、[URE 2.0](URE_2_ARCHITECTURE.md)、[NPL 2.0](NPL_2_ARCHITECTURE.md)。F8 已 [正式有限退出](https://github.com/dghhjii/Project-Eden/pull/266#issuecomment-7364637799)。当前按串行路线推进 URE 2.0，之后推进 NPL 2.0；两者各自正式退出后才能进入 F9。旧并行 PR / 分支保留为历史候选，不再作为实时派工依据，是否复用由唯一开发聊天根据当前代码和依赖逐项判断。

### 历史 F3 实施记录（非当前导航）
- PR [#77](https://github.com/dghhjii/Project-Eden/pull/77) 已合并：`7c3dd0bee16993b57bf33fbfb2cabd38481a50cf`；exact head `b4a4569e18a4ae44cf46f64dfc683f9c1b39ebe0`，PR CI API 547 passed / 1 warning、Web / Windows success；main CI [46538106916](https://github.com/dghhjii/Project-Eden/actions/runs/46538106916) 三项 success。
- F3-B 第一切片 #77 和第二切片 PR [#78](https://github.com/dghhjii/Project-Eden/pull/78) 均已合并；F3-B 完成。
- PR #78 exact head `8e266d1429aae081c04f298a3087725b32863034`，PR CI [46542419991](https://github.com/dghhjii/Project-Eden/actions/runs/46542419991) API 552 passed / 1 warning、Web / Windows success；main CI [46542738494](https://github.com/dghhjii/Project-Eden/actions/runs/46542738494) 三项 success。
- PR [#80](https://github.com/dghhjii/Project-Eden/pull/80) 已合并：`bc2a3177deeff18a4a37fa66fd6f434047146511`；exact head `5dc65026fcc128ff90921152635306d3941f59a2`；PR CI [46545629867](https://github.com/dghhjii/Project-Eden/actions/runs/46545629867) 与 same-head push CI [46545616952](https://github.com/dghhjii/Project-Eden/actions/runs/46545616952) 均为 API 553 passed / 1 warning、Web / Windows success；main CI [46545958262](https://github.com/dghhjii/Project-Eden/actions/runs/46545958262) 三项 success。
- PR [#82](https://github.com/dghhjii/Project-Eden/pull/82) 已合并：`9ec2773165b25b3b750beee8168b282edc58afe2`；exact head `cd5c8657012a4d49e282af0565c31889962072dc`；PR / same-head push CI [46547899803](https://github.com/dghhjii/Project-Eden/actions/runs/46547899803) / [46547846583](https://github.com/dghhjii/Project-Eden/actions/runs/46547846583) 均为 API 556 passed / 1 warning、Web / Windows success；main CI [46548237572](https://github.com/dghhjii/Project-Eden/actions/runs/46548237572) 三项 success。
- PR [#84](https://github.com/dghhjii/Project-Eden/pull/84) 已合并：`e9923567f81680d9026fdbe81c00b1aa6f3f91be`；exact head `9aa8d30353c010d6e05bc9584a062b647c164689`；PR / same-head push CI [46550252069](https://github.com/dghhjii/Project-Eden/actions/runs/46550252069) / [46550221814](https://github.com/dghhjii/Project-Eden/actions/runs/46550221814) 均为 API 564 passed / 1 warning、Web / Windows success；main CI [46550529908](https://github.com/dghhjii/Project-Eden/actions/runs/46550529908) 三项 success。
- PR [#86](https://github.com/dghhjii/Project-Eden/pull/86) 已合并：`8f32386880ec47844a5defda17ad0d423c2172a8`；exact head `dd2687c1dd0e6deb34e3d45c495ce3e3835f6bc6`；PR CI 46553666215 与 main CI 46553907477 均通过 API 568 / 1 warning、Web、Windows。
- PR [#89](https://github.com/dghhjii/Project-Eden/pull/89) 已合并：exact head `f130b598b26ffc26cfedd8fbb0a58dc5d03caaa6`，merge/main `944ecb5a7d49a0b52eceb13fb1d06c5e5ee1f47b`；PR CI 46555232155 与 main CI 46555467875 均通过 API 572 / 1 warning、Web、Windows。
- PR [#91](https://github.com/dghhjii/Project-Eden/pull/91) 已合并：exact head `11665e71ad667912cc81dcea88da9a8e5b21466f`，merge/main `add73a8882d560b604e67104b5645edfd78e7e13`；PR CI 46556710116 与 main CI 46556937953 均通过 API 580 / 1 warning、Web、Windows。
- PR [#93](https://github.com/dghhjii/Project-Eden/pull/93) 已合并：exact head `8e3ec184ad17b867ea9dd9a2b2635bca402fed6d`，merge/main `214f7cd42b1c4264e6289c6fa2bab20ff36f0a1f`；PR CI 46557966285 与 main CI 46558187301 均通过 API 584 / 1 warning、Web、Windows。
- PR [#95](https://github.com/dghhjii/Project-Eden/pull/95) 已合并：exact head `96b06e3b4c8977b97ab084083bb1d11494ba43da`，merge/main `15a20fdeb4a08782eb1ebe46aa6f6e07393d46c8`；PR CI 46558805233 与 main CI 46559132948 均通过 API 588 / 1 warning、Web、Windows。
- PR [#96](https://github.com/dghhjii/Project-Eden/pull/96) 文档交接已合并：merge/main `c9c19d07e018d9a77f8e119dd4b7b80e574899b5`；exact head `6b20e96e05534c1494cfb5acbf0f3fdabea6c66f`；compare 4 ahead / 0 behind，仅更新四份交接文档；PR CI `46559823960` 与合并后 main CI `46560071337` 的 API / Web / Windows 均成功。
- PR [#97](https://github.com/dghhjii/Project-Eden/pull/97)（evidence-only duplicate-ID variant）已关闭，未合并；exact head `eafb35a7f78357972c565a76207af2dbb18269e5`。该方案被 PR #98 的状态转移入口 fail-closed 预检取代，避免保留两套重复 ID 处理策略。
- PR [#98](https://github.com/dghhjii/Project-Eden/pull/98) 已合并：merge/main `9b8e699245b69ebfc03a145683dbcc282d9489d0`；exact head `f499e5635e160fd2baaf02dbbb4ec55cd76fbf2c`；base `c9c19d07e018d9a77f8e119dd4b7b80e574899b5`；compare 2 ahead / 0 behind，仅修改 `apps/api/app/services/state_transition.py` 与 `apps/api/tests/test_state_engine.py`；PR CI `46560475029` 与合并后 main CI `46560640214` 均为 API 589 passed / 1 warning、Web / Windows success。
- PR [#99](https://github.com/dghhjii/Project-Eden/pull/99) 文档交接已合并：merge/main `16855f07bae5780c7d4c545a6ac3461f1c0d9393`；exact head `63b8aaf2e7a41c73f26c5d04a0f69ebe1280dbd8`；compare 1 ahead / 0 behind，仅更新四份交接文档；PR CI `46561414469` 与合并后 main CI `46561640924` 的 API / Web / Windows 均成功。
- PR [#100](https://github.com/dghhjii/Project-Eden/pull/100) 已合并：merge/main `7723a344fbbade8c3323520effa9dc44cc4a00e1`；exact head `4b8936592f4dbfaf4f7010a16b8a7856ee1621a5`；base `16855f07bae5780c7d4c545a6ac3461f1c0d9393`；compare 2 ahead / 0 behind，仅修改 `apps/api/app/services/state_transition.py` 与 `apps/api/tests/test_state_engine.py`；PR CI `46561949975` 与合并后 main CI `46562141301` 均为 API 593 passed / 1 warning、Web / Windows success。
- PR [#101](https://github.com/dghhjii/Project-Eden/pull/101) 文档交接已合并：merge/main `5932197cf8ad0c7c9451e3d538b4a3a37218ace0`；exact head `6877683724fe00b0203d6d0d79c1dd7890552557`；compare 1 ahead / 0 behind，仅更新四份交接文档；PR CI `46562593814` 与合并后 main CI `46562805484` 的 API / Web / Windows 均成功。
- PR [#102](https://github.com/dghhjii/Project-Eden/pull/102) 已合并：merge/main `90463d83333d5a61b0954c52873fed46f0fa28d3`；exact head `b2d38f38dd3db0bf1d833efb5eb5457620dc6d71`；base `5932197cf8ad0c7c9451e3d538b4a3a37218ace0`；compare 2 ahead / 0 behind，仅修改 `apps/api/app/services/state_transition.py` 与 `apps/api/tests/test_state_engine.py`；PR CI `46563148749` 与合并后 main CI `46563370838` 均为 API 597 passed / 1 warning、Web / Windows success。
- PR [#106](https://github.com/dghhjii/Project-Eden/pull/106) F3-F 第一独立切片已合并：merge/main `03941663cc4ad17e25bb2e91a194876e1e0a2e8a`，exact head `258b085d9c0d6d6c4dbbfdbdc7511b01e51648c4`；compare 9 ahead / 0 behind，仅修改 API turn orchestration、StoryDirector reconciliation 与 API 回归测试；PR CI `46566849661` API 603 passed / 1 warning、Web / Windows success；main CI `46567031198` 三项全部 success。未改 WorldState v13 / SQLite v3。
- PR [#109](https://github.com/dghhjii/Project-Eden/pull/109) F3-F 第二独立切片已合并：merge/main `b649a6c04777ab86382769fad721568706d5b75c`，exact head `c94c0c4d6d373b442385acbc3914d747207d9b8c`；compare 6 ahead / 0 behind，修改 API turn orchestration、StoryDirector reconciliation 与 API 回归测试；PR CI `46568348926` API 607 passed / 1 warning、Web / Windows success；main CI `46568544634` 三项全部 success。仅对未被接受且逐字出现在叙事中的 story_event 摘要进行资格改写。
- PR [#111](https://github.com/dghhjii/Project-Eden/pull/111) F3-F 第三独立切片已合并：merge/main `3df772837cf875faacd93cabc28ec55143f07273`，exact head `3793a795e832b518706eeffd7004d2c6d60f6c55`；compare 4 ahead / 0 behind，修改 API turn orchestration、StoryDirector reconciliation 与 API 回归测试；PR CI `46569691390` API 613 passed / 1 warning、Web / Windows success；main CI `46569872893` 三项全部 success。仅当摘要与参与者匹配的 `npc_interaction` 事件未被接受且摘要逐字出现在叙事时才进行资格改写。
- 阻塞项：F3-D1 request idempotency（SQLite schema v3 → v4）未获用户本人明确批准。PR #107 已关闭且未合并（`merged=false`），迁移分支不得重开、推送或合并；D2 / D3 依赖 D1，禁止启动。
- 完整蓝图仍在 Draft PR #48 的旧分支，未合并进 main；当前实现和状态以 main 为准。

## F3-C 第一切片 — backend-authoritative story-event knowledge (PR #80)

- 普通 `story_event` 不再信任模型提供的 `known_by_character_ids`。有地点时，后端在状态转移后的事件时间解析日程 / 旅行和主角权威位置，只保留实际在场参与者，并把同地点真实目击者加入知情范围；无地点事件只保留声明的参与者，不推断额外目击者。
- NPC 记忆仍必须引用可信来源事件，且记忆所属人物必须在后端计算出的知情范围内。回归覆盖非现场人物被剔除、远处人物不能获得记忆、同地点目击者可获得记忆。
- PR #80 merged `bc2a3177deeff18a4a37fa66fd6f434047146511`；exact head `5dc65026fcc128ff90921152635306d3941f59a2`；PR / push CI 553 passed / 1 warning、Web / Windows success；main CI [46545958262](https://github.com/dghhjii/Project-Eden/actions/runs/46545958262) 三项 success。
- 仅为 F3-C 第一切片；没有重构全局因果图、关系副作用、失败事务或 request_id 幂等。

## F3-C 第二切片 — world-time causal ordering (PR #82, merged)

- `_resolve_causal_event_ids` now checks source absolute world time in addition to canonical existence, turn trust and participant knowledge. A source event strictly later than the event being accepted is ignored; equal timestamps remain compatible with opening-scene causes and same-invocation ordered chains.
- The cutoff is applied to NPC interaction, faction action, generic story event, NPC travel departure and NPC plan action event paths. Existing same-turn and cross-turn boundaries are preserved.
- Regression: equal time accepted; one-minute-later and next-day causes rejected. Exact-head PR / push CI API 556 passed / 1 warning, Web / Windows success; main CI [46548237572](https://github.com/dghhjii/Project-Eden/actions/runs/46548237572) all three success.
- This slice does not repair historical cycles / duplicate IDs or time-gate non-causal side-effect source references; whole-delta acceptance remains per-proposal.

## F3-C 第三切片子切片 — NPC-NPC relationship evidence world-time eligibility (PR #84, merged)

- NPC-NPC relationship changes already require a trusted `npc_interaction`, both participants, both characters' knowledge and turn freshness. PR #84 adds a local absolute-world-minute cutoff against the current post-transition WorldState clock; source interactions strictly later than the current world time are rejected.
- Regression covers earlier / equal / one-minute-future / next-day evidence with and without an existing relationship (8 cases). Future evidence cannot create a relationship or alter an existing trust score. PR / push CI 46550252069 / 46550221814 and main CI 46550529908 passed API 564 / 1 warning, Web and Windows.
- This does not touch the causal resolver or the memory / goal / task / plan validators. The NPC Memory, NPC Goal, Task, Plan status-update and Plan-creation time gates are recorded in PRs #86, #89, #91, #93 and #95. Faction actions and NPC plan-step actions use the PR #82 causal resolver's absolute-world-minute cutoff. WorldState v13 / SQLite v3 remain unchanged.

## F3-C 第三切片子切片 — NPC Memory evidence world-time eligibility (PR #86, merged)

- NPC Memory 已有来源事件存在性、可信 turn 和所属人物知情范围校验，但此前未比较来源事件绝对世界分钟与当前 post-transition WorldState 时钟。
- PR #86 在 NPC Memory validator 内增加局部时间截止：来源事件严格晚于当前世界时间时拒绝，早于或等于当前时间时保留接受。
- 四组回归覆盖早一分钟、同一时刻、晚一分钟、次日同一时刻；来源事件均有合法历史 turn，且记忆所属人物在知情名单内。未来来源不留下 Memory，输入 WorldState 不变。
- PR exact-head CI 46553666215 与合并后 main CI 46553907477 均通过 API 568 passed / 1 warning、Web 和 Windows。
- 不修改 Goal / Task / Plan、PR #82 因果解析器、PR #84 NPC-NPC 关系边界、WorldState v13 或 SQLite v3。下一项单独审查 NPC Goal；Task / Plan 仍分别排队。

## F3-B 第二切片 — trusted action references

PR #78 adds typed actor / target / source-action metadata only from backend-bound ActionRequest after accepted ActionExecutor result and facade candidate-snapshot validation. It covers player RulePackage, faction, NPC interaction and NPC plan actions. Protagonist compatibility paths use canonical protagonist / authoritative plan-step identity but do not fabricate action IDs. Schedule-derived actors come from WorldBible schedule ownership; travel arrival actors come from backend NPCTravelRecord, with source-action lineage copied only from a matching typed departure. Model-authored story events and legacy snapshots never infer roles from participant IDs, known-by IDs, summaries or migration. No change to causal acceptance, knowledge scope, side effects, transaction boundaries, WorldState v13 or SQLite v3. F3-C remains a separate subsequent task.

## F3-B 验收结果

PR #78 merged at `2e3df56f9d09c9982ac6f0291abe159ae510e45a`. Exact head PR CI 46542419991 and main CI 46542738494 both passed API 552 / 1 warning, Web and Windows. The accepted-action event reference slice is complete; F3-C is the next independent stage.

## 已有基础（保留，不推倒重写）

- Windows 本地运行、浏览器访问、简体中文 UI。
- React + TypeScript + PixiJS 8；FastAPI + Pydantic。
- SQLite schema v3、本地世界 / 存档、自动保存、继续、备份和恢复。
- WorldBible、来源可信度、TXT / Markdown 导入、章节索引和本地检索。
- WorldState v13 已由 F3-B #77 合并；SQLite schema 保持 v3。
- 有限组织状态和证据约束行动。
- RulePackage v1、玩家规则行动接入 StateEngine。
- JEV SystemOne 客户端、简单玩家行动路由和社会模拟路径。
- Token / cache usage 账本和单存档预算。
- ScenePlan 和最小 PixiJS 舞台。

## F0–F4：底层框架与验收记录

| 阶段 | 目标 | 主要交付物 | 退出标准 |
|---|---|---|---|
| F0 | 架构契约与依赖审计 | 模块图、所有权矩阵、依赖规则、行动路径、事务边界、迁移策略 | 已完成；六项核心决策已确认，非阻塞建议单独管理 |
| F1 | 通用领域 / 数据内核 | EntityRef、EntityDefinition、EntityState、类型化 Attribute / Component、WorldBible.entities、WorldState v13、旧结构适配、SessionRuntimeMetadata 兼容边界 | 扩展实体可持久化；旧 WorldState v11 / v12 安全迁移；无重复事实源；核心不依赖题材 |
| F2 | 通用行动 / 规则内核 | Action 协议、通用校验、成本、效果、失败 / 阻断、原子回滚、DSL 扩展 | 玩家 / NPC / 组织共享结算保证；不执行任意模型代码 |
| F3 | 权威状态 / 事件 / 持久化 | StateTransitionService、因果事件、知识分配、幂等、事务、恢复 | 拒绝提议不成为事实；失败无部分提交；重启恢复一致 |
| F4 | 运行时协调 / 决策路由 | TurnCoordinator、EventDispatcher、有限 Scheduler、JEV / DeepSeek 接口、Mock Providers | 无真实 API 也能测试路由；复杂任务升级；模型不能绕过规则 |

F1.1–F1.3、F2.1–F2.4-E、F3-A #76、F3-B #77 / #78 和 F3-C 第一、第二切片及第三切片关系 / Memory 子切片 #80 / #82 / #84 / #86 已按依赖顺序合并；F3 后续集成和退出以当前矩阵/最终 PR 验收为准。F0–F4 完成前不新增大规模玩法、真实模型验收或正式美术。


### F4-A — TurnCoordinator 公共回合执行骨架（已验收 #161）

**首个内聚切片（授权下工程选择）：** 当前 `main.py` 两个回合 API 重复执行 primary transition、runtime usage/budget、JEV social transition、revision fence、最终 narrative reconciliation。先抽取应用层 `TurnCoordinator` 或等价单一协调函数和内部结果类型，让两条 API 调用同一候选执行骨架。保留当前不同入口的路由策略（非持久化现有直接 StoryDirector；保存回合现有 local/JEV/DeepSeek routing）、provider 兼容适配与返回 wire schema；协调器只产生候选回合结果，不直接写 SQLite、不扩大 WorldState 权威写入。请求身份预检、generation/revision 锁内重检与 `append_turn` 最终提交仍属现有 repository / API 边界；绝不跨 await 持有 DB 锁。既有 F3 accept receipts 和安全草稿必须完整传递。

**验收：** fake/mocks 覆盖两入口正常 primary/blocked whole-transition、local rule 成败、模型 proposal 接受/拒绝、JEV 禁用/接受/过期、后台修订不一致、最终证据替换、runtime 账本连续性、异常与保存失败/重复/竞争/恢复；行为等价，既有 F3 真实回归完整保留，API/Web/Windows CI 全通过。先不加 EventDispatcher、RuntimeScheduler、Provider Port 全量重构、真实模型、新 schema 或额外玩法；后续 F4 在协调边界稳定后完成正式 provider contracts、分类升级、有限调度和遥测。[正式 F4-A 验收记录](https://github.com/dghhjii/Project-Eden/pull/161#issuecomment-7307403539)。

### F4-B — JEV batch decision port / deterministic mock（已验收 #162）

提取两个现有消费者共用的最小批量请求、响应和端口；以同一确定性 mock 测试格式、缺失、禁用、预算、超时、接纳/拒绝及账本，不改变现有路由分类、F2/F3 权威或持久化。[正式 F4-B 验收记录](https://github.com/dghhjii/Project-Eden/pull/162#issuecomment-7307941682)。

### F4-C — CompletionPort / deterministic MockDeepSeekClient（已验收 #163）

现有 StoryDirector 为边界；共享 completion 请求、响应及确定性 mock，保持稳定提示词前缀、明确模型配置和原配置兼容；调用后解析失败也携带原始用量证据，由协调器仅在候选接受后计入事务拥有的 ledger。验证两 API、预算、缓存、合法/拒绝提议、保存失败与重试。[正式 F4-C 验收记录](https://github.com/dghhjii/Project-Eden/pull/163#issuecomment-7308370266)。

### F4-D — 确定性任务分类与升级路由（已验收 #164）

保存回合先按可信配置分类：完整唯一低风险确定性规则优先 local；完整受限意图且仅一个候选才允许 JEV 判断；复杂、歧义、目标绑定、高影响、未知直接 DeepSeek。保留 F2/F3、预算、失败回退和非持久化直接叙事兼容；不循环升级。[正式 F4-D 验收记录](https://github.com/dghhjii/Project-Eden/pull/164#issuecomment-7308611674)。

### F4-E — EventDispatcher（已验收 #165）

从 F3 实际接纳 occurrence 和保留证据生成回合内单次后台任务；仅向现有 JEV 社会消费者分发重大且知情相关事件或既有日界任务，禁止模糊/陈旧/替换来源与同回合重放，不写状态，不新增持久队列，不重复分发后台结果。保留预算与原批次规则。[正式 F4-E 验收记录](https://github.com/dghhjii/Project-Eden/pull/165#issuecomment-7309025711)。

### F4-F — 有限 RuntimeScheduler（已验收 #166）

复用实际 SocialDispatchTask，统一现有日界/重大事件冷却、每回合一个后台批次及调用、问题/选项/候选容量；保持确定性排序与日界轮转，拒绝冲突/重复/陈旧任务，容量耗尽不补跑。候选仍经 F2/F3，预算/usage、最终 revision 与原子保存不变。[正式 F4-F 验收记录](https://github.com/dghhjii/Project-Eden/pull/166#issuecomment-7309399097)。

### F4-G — 路由遥测及有限退出验收（已验收 #167，F4 正式退出）

回合内内容无关的类型化诊断，记录实际路径、尝试、分发/调度、候选接纳和真实提交；不增加 API 或持久 schema，不替代 usage/事实。按 [F4_ACCEPTANCE_MATRIX](F4_ACCEPTANCE_MATRIX.md) 六项逐一核验及 [PROJECT_STATUS](PROJECT_STATUS.md) 最终 PR/main CI；[正式 F4 退出记录](https://github.com/dghhjii/Project-Eden/pull/167#issuecomment-7309874908)。

### F2.1 — ActionRequest / ActionProposal 基础契约（已完成，PR #46）

**目标：** 在不改变现有游戏执行路径的前提下，建立玩家、NPC、组织和系统行动可共同使用的严格类型化请求 / 提案边界。

交付范围：
- `app.domain.actions.ActionRequest`：由可信应用层组装，携带 action_id、intent、actor_ref、target_refs、participant_refs、location_ref、requested_by、evidence_event_ids、expected_turn_index 和可选 rule_version。F2.1 的 action_id 仅作关联，不代表 F3 幂等去重已实现。
- `app.domain.actions.ActionProposal`：非可信候选结果，携带 proposal_id、action_id、action_kind、候选目标 / 参与者 / 地点、严格类型化 payload、rationale 和独立的 decision_metadata。
- Payload 使用 discriminated union，首批覆盖 RulePackage action、interaction、plan step 和 group operation；参数只允许有界标量或 EntityRef，不允许任意嵌套 JSON 或可执行代码。
- 提案不能声明 actor_ref、requested_by、evidence_event_ids、expected_turn_index 或 rule_version；这些值必须由可信应用层从请求和权威状态绑定。
- 保留现有 `app.services.rule_engine.ActionRequest` 的兼容别名，并明确其低层含义为 `RuleActionRequest`，避免与新的领域请求契约混淆。

明确不在 F2.1 内完成：
- 不接入 StateEngine，不改变当前玩家 / NPC / 组织行动路径。
- 不新增 WorldState 字段、SQLite 表或存档迁移。
- 不扩展 RulePackage DSL，不执行成本、效果或状态转移。
- 不调用真实 JEV / DeepSeek。

退出标准：
- 请求与提案的信任边界由严格 schema 和测试固定。
- Payload 按 discriminator 解析，未知类型、额外字段、重复引用和非法参数被拒绝。
- 多题材 EntityRef 可复用同一契约。
- 现有 RulePackage 行为和旧导入路径保持兼容。

### F2.1 验收结果

- 代码与测试已完成；API 222 passed、Web typecheck / production build 通过、Windows 启动 / SQLite 自动保存 / 重启恢复通过。
- 最终分支 head：`2cf71dde4a6181959b1ec2734f0b5c41b4dcff66`；push CI [46379397881](https://github.com/dghhjii/Project-Eden/actions/runs/46379397881) 与 PR CI [46379632395](https://github.com/dghhjii/Project-Eden/actions/runs/46379632395) 均三项 job 全部 success。
- F2.1 不改变现有行动执行路径；PR [#46](https://github.com/dghhjii/Project-Eden/pull/46) 已合并到 main，merge commit `1b6b942d4434b2930d710dee75bbbca19c56a9d1`。



### F2.2 — 旧行动提议兼容适配器（已完成，PR #47）

**目标：** 将现有四类 legacy proposal 转换为 F2.1 的通用 ActionProposal，同时保留原有 StateDelta / StateEngine 执行路径不变。

实现位置：`app/compat/legacy_actions.py`。

| Legacy proposal | 通用 action_kind / payload | 关键映射 |
|---|---|---|
| RuleActionProposal | `player.rule` / RuleActionPayload | 旧 `action_id` 是 RulePackage rule_id；通用 action_id 使用可信 ActionRequest.action_id；target_entity_id 必须解析为唯一 EntityRef |
| NPCActionProposal | `npc.plan_step` / PlanStepActionPayload | actor 从可信请求绑定；plan / step / status / progress / travel_minutes 保留为类型化数据；目标与地点从可信请求上下文取得 |
| NPCInteractionProposal | `npc.interaction` / InteractionActionPayload | actor、target、location 必须与可信请求一致；caused_by_event_ids 必须包含在请求证据中 |
| FactionActionProposal | `group.operation` / GroupOperationActionPayload | faction 是 actor；行动成员是 participant_refs；目标势力和目标人物是 target_refs；资源变化使用 ActionResourceDelta |

**统一适配规则：**
- 每个适配器均要求可信 ActionRequest 和 EntityCatalog；actor、requested_by、target、participant、location、evidence 必须与可信上下文一致。
- 所有请求引用必须存在于当前世界 EntityCatalog；未知或歧义的裸实体 ID 被拒绝。
- 旧提议 ID 通过 request action_id + legacy ID 确定性派生为 proposal_id；不会覆盖 request 的 action_id。
- `ActionProposal.validate_for_request()` 现在还会拒绝请求之外的 target、participant 和 location。
- `decision_metadata.source` 固定标记为 `legacy_adapter`；不从旧数据推断模型置信度。
- Faction 资源 delta 使用有界、严格类型化的 `ActionResourceDelta` 列表；资源键允许中文，不使用任意嵌套 JSON。

**明确不在 F2.2 内完成：**
- 不把 adapter 接入 main.py、JEV simulation 或 StateEngine。
- 不执行成本、效果、资源转移或计划步骤。
- 不把 status=completed、资源变化或社交互动提议视为已接受事实。
- 不改变 StateDelta、WorldState v12、SQLite schema v3 或存档格式。
- 不移除任何 legacy proposal schema 或兼容路径。
- 不调用真实 JEV / DeepSeek。

**退出标准：**
- 四类旧提议均可转换为通用 ActionProposal。
- actor / source / evidence / roles / location 不匹配时明确拒绝。
- 资源变化、旧提议 ID、计划状态和因果证据无损保留。
- 转换确定性、纯函数行为和跨题材 EntityRef 由测试覆盖。
- 原有 StateEngine / JEV / Web / Windows 检查全部通过。


**F2.2 验收结果（当前 head）：**
- 分支 head：`75755a88e0d3b423de8bb9100fb753f556ccac4a`。
- CI [46383502336](https://github.com/dghhjii/Project-Eden/actions/runs/46383502336)：API **241 passed，1 warning**；Web typecheck / production build 通过；Windows launcher / SQLite autosave / restart recovery 通过。
- PR [#47](https://github.com/dghhjii/Project-Eden/pull/47) 已合并到 main，merge commit `b6ee4751f041ceb4de352b2c5007c91b4507245e`；F2.1 / PR #46 已先行合并，依赖顺序满足。

## F5–F9：建立完整游戏系统

### F5-A — World Profile v1 / 规则包启用（已验收 #168）

在 F1/F2/F3/F4 已验收基础上复用现有 WorldBible 和严格 RulePackage v1，建立派生的类型化 Profile；描述性题材标签不自动启用机制，空/仅属性/有效行动/无效配置明确区分。共享实际编译、实体、路由、提示、前置条件和结算校验入口，不创建第二持久化权威。[正式 F5-A 验收记录](https://github.com/dghhjii/Project-Eden/pull/168#issuecomment-7310109980)。

### F5-B — 有界章节/section 提取单元与原文坐标（已验收 #169）

[PR #169](https://github.com/dghhjii/Project-Eden/pull/169) 以实际编译器输入为边界，按原文识别的标题分区、确切半开 Unicode 字符坐标、有限单元及实际覆盖状态构造输入，不伪造章节或已提取事实。保留单次编译/fallback 和存档兼容。[正式 F5-B 验收记录](https://github.com/dghhjii/Project-Eden/pull/169#issuecomment-7310400109)。

### F5-C — 有界章节级结构化实体提取候选（已验收 #171）

实际编译单次调用返回世界草稿与独立候选；候选只引用真实供应 unit 的身份和精确原文范围，报告完整度由后端计算，不代表事实或穷尽提取。保持旧预览/回退、API 与存档兼容。[正式 F5-C 验收记录](https://github.com/dghhjii/Project-Eden/pull/171#issuecomment-7310914717)。

### F5-D — 跨章节候选分组与身份建议（已验收 #172）

实际编译消费 BoundExtraction；类型+原文字面分组保留全部独立坐标，现有 EntityRef 仅用于草稿名称匹配建议，明确别名标记与拼写相似分别保留未决建议，不自动身份合并、不写 canon。[正式验收 #172](https://github.com/dghhjii/Project-Eden/pull/172#issuecomment-7311311014)。

### F5-E — 原文证据绑定与来源分类（已验收 #174）

同一供应 manifest 核验所有现有来源字段的字面摘录与坐标；旧无坐标摘录仅允许供应范围内唯一匹配；不验证语义、不合并身份、不变更存档。[正式验收 #174](https://github.com/dghhjii/Project-Eden/pull/174#issuecomment-7311514589)。

### F5-F — 冲突设定与不确定信息候选（已验收 #175）

临时独立审查报告区分剧情利益冲突与模型提议的相反命题，各方独立来源、方向及 F5-E 字面证据，未解决且语义未核验；未知问题及后端实际覆盖缺口分离，旧预览/存档不变。[正式验收 #175](https://github.com/dghhjii/Project-Eden/pull/175#issuecomment-7311845106)。

### F5-G — WorldBible 版本化、审核与修订（已验收 #177）

独立待审核版本、修订历史及显式确认创建不可变世界快照；SQLite v6 最小审核回执表，旧存档不补造审核；候选不升格为 canon。实际预览支持重新构筑与手动修订。[正式验收 #177](https://github.com/dghhjii/Project-Eden/pull/177#issuecomment-7312714816)。

### F5-H — 本地来源索引与检索质量（已验收 #178）

固定离线语料、实际保存回合查询与提示、精确坐标、重复/重叠/并列、旧档及边界回归；参见 [NOVEL_SOURCE_INDEX](NOVEL_SOURCE_INDEX.md)。通过门禁后进行有限 F5 总退出审查，不以切片数量替代验收。

### F5 退出后按依赖复审的独立设计草稿（本轮用户明确登记）

- F6 心理行为引擎 — [Draft #173](https://github.com/dghhjii/Project-Eden/pull/173)，旧导航 F5-E。
- F7 涌现式剧情引擎 — [Draft #176](https://github.com/dghhjii/Project-Eden/pull/176)，旧导航 F5-G。
- F8 行动意图解析 — [Draft #170](https://github.com/dghhjii/Project-Eden/pull/170)，旧导航 F5-B；历史具体用户批准归属未核实。

均未实现/验收，禁止在 F5 内实施或合并旧草稿。F5 退出后依 F6→F7→F8 审查各草稿、依赖及届时主方案，基于最新 main 谨慎重整，不覆盖当前状态。保留题材中立、F2/F3 权威状态/事务、F4 有界预算。

| 阶段 | 目标 | 主要交付物 | 退出标准 |
|---|---|---|---|
| F5 | 世界构筑与题材 Profile | WorldCompiler、WorldBible 来源证据、规则 Profile、题材机制启用 | 原著事实可追溯；推断与创作明确区分；不同题材输出同一契约 |
| F6 | 人物与有限组织系统 | 人格、知识、记忆、目标、计划、关系、日程、组织状态和有界自主行动 | NPC 有证据、有动机、有知识边界；组织模拟不膨胀为宏观模拟 |
| F7 | 剧情图谱与叙事一致性 | StoryGraph、章节、分支、冲突、选择后果、结局条件 | 剧情可跨回合推进；叙事不与已提交事实冲突 |
| F8 | 玩家可玩流程集成 | 世界创建、预览、身份 / 入口、探索、对话、自由行动、结果、存档继续 | 无真实模型、无正式美术也可完成完整确定性流程 |
| URE 2.0 | 通用数学推演深化 | U01–U12；六求解器、混合属性证据校准、动态组合、AI 接入 | F8 正式退出后，完整功能矩阵与 exact CI，详见 [蓝图](URE_2_ARCHITECTURE.md) |
| NPL 2.0 | 动态剧情深化 | N01–N15；八类25项能力、条件、六组合结构、持续事件和导演 | F8 正式退出后按冻结依赖滚动独立切片；涉及 URE 的实际消费者依赖对应真实冻结接口，N14/N15 完整联合验收须 URE2 正式退出；真实消费者与跨题材长期验收，详见 [蓝图](NPL_2_ARCHITECTURE.md) |
| F9 | 多题材与长回合验收 | 至少五类世界，每类 10–20+ 连续回合；迁移、恢复、因果和知识测试 | 同一内核跨题材；长回合可追溯、可恢复、无关键不变量破坏 |

## F11 → F10：最终阶段（编号保留）

2026-12-01 用户明确决定：F9 验收后先执行 F11，角色立绘及视觉系统正式验收后，才能开始全项目最后的 F10。F0–F9 / F11 禁止真实游戏 provider 调用或真实模型验证；本条不改变 F6→F7→F8。

### F11 — 视觉系统完善（F9 后、F10 前）

- **F11-VIS-01 — 模块化角色立绘生产与组合（已登记；待 F11 执行）：** 建立可复用分层素材库、题材包、兼容性规则、确定性组合器、版本化角色外观配置和视觉 QA。细分任务 V11-A 至 V11-H，详见 [VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md](VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md)。
- 正式背景、静态人物立绘、表情差分、CG。
- 16:9 场景组合、转场和高级镜头。
- 统一素材清单、角色 ID、来源 / 授权记录与资源校验。

当前仍延期至 F11，不得打断 F0–F9；角色立绘及 F11 验收必须在 F10 前完成；ChatGPT Plus 图像生成受产品额度限制，API / 第三方图像服务为可选独立计费项。2026-12-07 用户修订第32轮：经校验的 F11 原创正式 PNG/WebP 允许直接提交 GitHub，存放于 `apps/web/public/assets/eden-pack/`，与 JSON 清单、哈希、来源/授权记录、处理脚本一同版本化并随项目分发；独立本地资产包不再强制。普通聊天内生成、裁剪、透明处理、压缩、校验、分批提交。禁止中间生成图、无关生成二进制、私密材料、真实存档和凭证；V1 不引入 Git LFS、资产服务器、运行时美术模型或未经授权收费 API。

V1 不依赖 Live2D、语音、音乐或视频动画，除非用户另行决定。

### F10 — 真实模型接入验收（F11 正式验收后，最后执行）

- 验证 Command Gateway / DeepSeek 和 JEV SystemOne 的真实 API。
- 核实模型权限、协议、结构化响应和错误处理。
- 测量缓存命中、Token、延迟、费用和 JEV 路由分布。
- 核对本地成本估算与服务商账单。
- 验证超时、限额、断网和无效响应回退。

不得把历史 80%+ JEV 目标写成已实现结果；以真实任务分布测量为准。

## 依赖顺序

`F0 → F1 → F2 → F3 → F4 → F5 → F6 → F7 → URE 1.0 → NPL 1.0 → F8 → URE 2.0 → NPL 2.0 → F9 → F11 → F10`

上列为正式验收依赖顺序，不是独立开发切片的串行锁。按总方案 §0.12，URE2/NPL2 独立切片及后续阶段中已有真实冻结接口且依赖满足的前置工作可滚动实施；不得把上层功能接入未冻结接口或提前宣布正式进入、退出。F9 正式进入必须等待 URE2、NPL2 各自完整正式验收；F11、F10 原门槛不变。

## 明确不做

- 全世界人口、国家治理、宏观经济、产业链和文明模拟。
- 每个 NPC 每回合独立调用聊天模型。
- 无关玩家故事的组织持续模拟。
- Eden 云端游戏服务器、账户、多人联机和运营后台。
- V1 必须依赖 Live2D、语音、音乐或视频动画。


### F2.3-E — 五题材矩阵与纯函数回归（已合并到 main）

- 分支：`feature/f2-3-e-five-genre-validation`，堆叠在 F2.3-D / PR #55 之上；PR base 必须为 `feature/f2-3-d-payload-specific-validators`。
- 当前只扩展 `apps/api/tests/test_action_preconditions.py`，不修改生产执行流程和持久化契约。
- 覆盖奇幻、科幻、现代、校园 / 恋爱、生存五种设置；四类 payload 的有效行动与未知 actor 负向矩阵；source / target / participant / location / knowledge / evidence / rule_version 共享边界。
- 验证输出重复调用稳定、Issue Code 顺序稳定、结果 JSON 可序列化、WorldDefinition / WorldState / detached snapshot 无突变。
- 最新 retargeted CI [46430645739](https://github.com/dghhjii/Project-Eden/actions/runs/46430645739) 在 head `668f970095230233e3f05aca5e0421a16463d540` 通过：API 379 passed / 1 warning；Web / Windows 通过。PR #59 已合并到 main，merge commit `72534e8ded79c1b04d1c0396a3da22ece1912462`。


### F2.4-A — 统一行动执行结果契约与最小 Handler Protocol（已完成，PR #61）

- PR [#61](https://github.com/dghhjii/Project-Eden/pull/61) 已合并到 main；merge commit `1be2ee5e4056093547f565bb1ee91f49031918f7`。
- 最新 head CI [46433018274](https://github.com/dghhjii/Project-Eden/actions/runs/46433018274)：API 391 passed / 1 warning；Web / Windows 通过。合并后 main CI [46433880300](https://github.com/dghhjii/Project-Eden/actions/runs/46433880300) 通过。
- 结果契约区分 accepted success / failure 与 blocked；candidate_state 明确为非权威、非持久化快照。

### F2.4-B — RulePackage Handler（已完成，PR #63；以下为历史验收记录）

- PR [#63](https://github.com/dghhjii/Project-Eden/pull/63)，Draft / Open，base `main`，分支 `feature/f2-4-b-rulepackage-handler`，head `2ee90c7d5833ff429b0adc4667b2ef1fc7cb9d69`；compare 11 ahead / 0 behind。
- 新增 `services/action_executor.py`：按 payload discriminator 分发；目前仅注册 RulePackage handler，其他 payload fail closed，留待 F2.4-C。
- 直接复用现有 `rule_engine.execute_action()`，不重写 RulePackage DSL / 成本 / 效果；保留旧 StateEngine deterministic seed 规则。
- 硬化后：actor / target storage key 上限 145；仅允许旧 F2.2 adapter 的 importance 1–5 hint，其他 RulePackage v1 parameters / participants 明确拒绝；候选副本先执行旧语义的属性默认初始化和非法值修复；统一 executor 检查输入 context 不被突变、blocked 候选状态不发生变化。
- 新增 7 个回归测试；focused test module 有 20 个 test functions（不含参数化展开）。
- 在权威 validation context 上解析 NPC presence；候选 WorldState 深拷贝只承载规则属性效果，消耗时间单独返回。blocked 不扣成本、不耗时间、不部分提交。
- 不推进 WorldState 时间、不创建事件 / 记忆、不操作 SQLite、不修改 WorldState schema / save format、不委派或重写 StateEngine。
- 历史实现头 `112b4b4bd48f1d4d5191ff44c8880264581ac77d` 的完整 CI [46435312095](https://github.com/dghhjii/Project-Eden/actions/runs/46435312095) 三项全部通过：API 404 passed / 1 warning；Web / Windows 通过。Windows 任务明确通过 PowerShell 5.1 兼容、安全进程身份、本地 API / Web 启动、SQLite 自动保存、备份 / 恢复、重启恢复和关闭测试。
- 在最后核验的 PR head `07f5e8c67e422a2388fef9859a01a260f90f2aad` 上，push [46442186883](https://github.com/dghhjii/Project-Eden/actions/runs/46442186883) 与 PR [46442202621](https://github.com/dghhjii/Project-Eden/actions/runs/46442202621)（含 retry attempt 2）均未真正执行测试：API / Web / Windows job 在 runner 分配前结束，`runner_id=0`、`steps=[]`、无 job logs；更早代码 / 文档 heads 的 runs [46439087712](https://github.com/dghhjii/Project-Eden/actions/runs/46439087712)、[46439886083](https://github.com/dghhjii/Project-Eden/actions/runs/46439886083) 及对应 PR runs 也相同。GitHub Status 2026-11-30 显示 Actions Operational、当日无公开 incident，但无法据此确认账号 / 仓库级原因。必须在 runner 可用后对新的精确 head 重新跑三项 CI，再决定合并。
- PR #62 是旧堆叠分支，base 仍指向旧 F2.4-A 分支且不可合并；#63 是唯一活动实现。#63 合并后再关闭 #62 为 superseded。
- 完整 F2–F4 蓝图仅在 PR #48 分支，PR #48 为 18 ahead / 103 behind main、mergeable=false，描述仍含 #46 / #47 未合并的过期基线；仅将其 F2.4 任务表作细则参考，当前状态以 main 文档和代码为准。
- 下一项：**F2.4-C — NPC / interaction / group handlers，逐个委派既有专有规则**；允许在 B 验收期间独立抽取已在 main 的专有规则；依赖 B 的集成与合并须保留验收门槛。

### F2.4-C independent work / billing gate

- Account billing blocker: exact head `1c58e9ecc605cbab535a7773bc4537298eb86d30` API check 141944190778 has one annotation; user reported payment failure/spending-limit warning, all jobs have no runner and no steps. Stop manual retries until billing resolved. New changes remain unverified until required tests run.
- Independent extraction of existing group resource checks from main is allowed while B waits. Keep candidate effects separate from accepted event IDs, SQLite and time advancement. See latest PROJECT_STATUS.md for extraction boundaries and tests. Do not declare C complete or merge dependent work prematurely.
- Implemented first independent C extraction in [#64](https://github.com/dghhjii/Project-Eden/pull/64), commit `982936fe8617dd7500a614cff6e728b72732203e`: group resource/dual trade validation; old StateEngine delegates only validation. Local exact-file focused tests 14 passed; full integration/API/Web/Windows pending. Next independent NPC/interaction extraction, with event boundaries audited. B/C remain Draft/Open and unmerged.

### F2.4-B acceptance / F2.4-C integration checkpoint

- #63 merged at `1595163a6b8b6159e9d00da6b983dc4ddc8a65d2`; exact-head CI 46447345084 attempt 2 API 411 passed / 1 warning, Web and Windows passed; #62 superseded and closed. Previous billing gate recovered after public visibility change.
- #64 continues F2.4-C only: integrate B baseline, preserve resource extraction, additionally extract pure influence/cohesion/relation numeric checks with original warnings and tests. Full integrated CI pending; C remains incomplete. Next: typed group handler with existing specialized rules and accepted-event boundary, then plan/interaction handlers.

### F2.4-C — typed group handler（开发中）
- #63 合并、#62 关闭；CI 恢复。#64 精确 head 6797fcfa 三项通过，API 437 passed / 1 warning；合并到 main `444fc6e7b22d22cb757a23026169ec52e4fa38f8`。
- 分支 `feature/f2-4-c-group-operation-handler`：复用资源/数值检查、绑定真实 evidence、候选状态原子结算，不生成已接受事件。新测试尚未运行。下一项：精确 head CI 和审查，随后 NPC plan / interaction handler。

### F2.4-C — NPC plan handler（进行中）
- #65 精确 head 三项 CI 通过，API 445 passed / 1 warning，合并至 main `0c56e1be17b5c207fe1b21c959fd5d4c3d1abe65`。
- 分支 `feature/f2-4-c-npc-plan-handler` 复用计划进度/出发规则、保留具体证据、仅修改候选快照，不生成接受事件。新测试待验收。下一项：精确 head CI，通过后继续 interaction handler。

### F2.4-C — interaction integration
- #66 已合并 `8674ad6ab437a20d61d61b12721cdc56ae311f77`，API 457 passed / 1 warning，Web/Windows 通过。
- #67 集成新 main，默认注册四类 payload handler；保留精确互动因果子集并校验可信 evidence；补充回归。待精确 head CI 与审查后合并，再推进 F2.4-D 逐步 facade 委派。

### F2.4-D — player rule facade first slice
- #67 集成 head 692f3ba5 三项通过，API 489 passed / 1 warning，合并至 main `432071edd5071b1d9571b2875a8321e9b1e1282c`；C 完成。
- 分支 `feature/f2-4-d-player-rule-facade` 迁移玩家规则结算到统一 executor；保留旧接受事件、记忆、时间顺序，保留可信执行回合 seed。新增 3 回归测试；待三项 CI 和 review。下一项组织行动，再 NPC plan/interaction；D/E 未完成。
- #68 初始 API 收集失败：旧 test_domain_entities.py 导入已迁移的私有投影函数；保留测试并改为真实 executor helper，重新验收新 head。#67 合并后 main 三项已通过。
- 第二次 API 491 passed / 1 failed，新增夹具误违反每回合 1 个规则行动限制；改为跨三回合回归，不放宽 schema，重新验收。

### F2.4-D — player RulePackage facade accepted / group facade next
- PR #68 exact head `f317120607ee954f95ab7a49fc44d8085226fa95` API 492 passed / 1 warning, Web/Windows success; merged at `152a2290f5e7f18d3db4e0795e1ceb138d57818d`. Main workflow 46460524134 all three jobs success.
- PR #69 audit head `2a8ea80299b54df88add8fddd39948ddc2ee3576` API 491 passed / 1 warning, Web/Windows success; now integrating new main with a two-parent merge commit, no overlapping files. Keep Draft pending new exact-head checks.
- Group migration must allow only events accepted earlier in this same apply call; do not weaken externally supplied future-event validation. Keep candidate settlement separate from accepted events, memories, timestamps and time; update live faction/relation indexes consistently.

### F2.4-D — group facade delegation first slice（已合并，PR #70）
- PR [#69](https://github.com/dghhjii/Project-Eden/pull/69) audit tests/docs 已合并：`f72107b88467985e0e7071eb9dde4bfd59925ab8`。
- PR [#70](https://github.com/dghhjii/Project-Eden/pull/70) 组织行动候选结算委派给 ActionExecutor，事件、记忆、时间和回合元数据仍由 facade 接受；同回合证据只允许本次调用中新接纳且回合精确匹配的事件。已合并到 main：`d181b7de82fe80640a7f5d71d4684f3503390ea0`，main CI [46467180934](https://github.com/dghhjii/Project-Eden/actions/runs/46467180934) 三项全部 success。

### F2.4-D — NPC plan facade delegation（已合并，PR #71）
- PR [#71](https://github.com/dghhjii/Project-Eden/pull/71) 将非主角 NPC 计划步骤委派给 NpcPlanStepHandler；主角自己的计划仍走玩家兼容路径，不伪装成 NPC。
- Facade 只接纳目标计划的状态 / 当前步骤、目标步骤的状态 / 进度，以及旅行时一条未接受的出发记录；事件、因果、记忆、接受元数据和时间仍由 facade 负责。
- 合并到 main：`0bd77a8fb98ade560bf1fea03c63e5fa2c801cc6`；main CI [46474779542](https://github.com/dghhjii/Project-Eden/actions/runs/46474779542) API 504 passed / 1 warning，Web / Windows success。

### F2.4-D — NPC interaction facade delegation（已合并，PR #72）
- PR [#72](https://github.com/dghhjii/Project-Eden/pull/72) 已合并至 main：`111d2da82fd759f6532383c4c465769f9d4d8ef6`。
- Exact-head CI [46478089734](https://github.com/dghhjii/Project-Eden/actions/runs/46478089734)：API 513 passed / 1 warning，Web / Windows 成功；main CI [46478539646](https://github.com/dghhjii/Project-Eden/actions/runs/46478539646) 三项通过。
- 非主角 NPC 委派给 InteractionActionHandler；主角仍为 player source。事件、因果、知情、记忆和回合元数据由 facade 接受。
- 主角互动位置以 `WorldState.current_location_id` 为权威，只用于互动 actor / target / witness，不写入全局 NPC presence。
- 同回合证据只允许本次调用中新接受且 turn 精确匹配的事件；预存未来事件拒绝。F2.4-D 完成。

### F2.4-E — replay, rollback and explicit compatibility boundary

- PR [#73](https://github.com/dghhjii/Project-Eden/pull/73) 已合并：`3e487c0d0f201f9101580bbc3c90eafcdf808f61`；exact head `8b11428de0d6cc209584758692c3f19968178ec9`，PR CI [46481863380](https://github.com/dghhjii/Project-Eden/actions/runs/46481863380) API 517 passed / 1 warning，Web / Windows success；main CI [46483022877](https://github.com/dghhjii/Project-Eden/actions/runs/46483022877) 三项 success。同 SHA 后续 run 46533524308 cancelled，不计为通过。
- F2.4-E 补充验收分支 `feature/f2-4-e-interaction-compatibility-replay`：测试提交 `223fd2275475e37bcd44d466b2d9b81f6d560f39`，仅扩展 `apps/api/tests/test_npc_interaction_facade_migration_audit.py` 和交接文档。12 个参数化用例明确比较主角兼容路径（任一参与者知情）与非主角 NPC 路径（双方知情），并验证双方均不知情、外部预存当回合及更远未来事件拒绝、完整快照及警告重放、输入不变、接受事件与记忆、拒绝无部分副作用。既有同调用精确 turn 证据测试保留。未改变生产代码。新 head CI 尚待验证；不得提前声明通过或合并。
- 蓝图下一任务 **F3-A**：渐进提取 StateTransitionService，保留 apply_state_delta facade；必须在本补充验收满足门禁后开始，不引入 schema / SQLite / provider 变动。

### F2.4-E — legacy direct evidence turn-boundary defect

- PR [#74](https://github.com/dghhjii/Project-Eden/pull/74) 已合并至 main：`14b4f58cb2d5868688f1ab14c49fa7c6a1c8461c`；exact head `8832c1f9566feebde1326d297f48f63b940d4ea6`，PR CI [46533752117](https://github.com/dghhjii/Project-Eden/actions/runs/46533752117) API 529 passed / 1 warning，Web / Windows success；main CI [46534035142](https://github.com/dghhjii/Project-Eden/actions/runs/46534035142) 三项 success。主角任一参与者知情兼容规则与非主角 NPC 全参与者知情规则均有 12 个参数化重放用例。
- 独立 PR [#75](https://github.com/dghhjii/Project-Eden/pull/75)，Draft/Open，分支 `feature/f2-4-e-legacy-evidence-turn-boundary`：F2.4-E 发现并修复旧版直接 StateDelta 证据校验缺口。Test-only head `f1ea3690d77fc53b401098df4af71ea379de5833` 的 PR CI [46534576662](https://github.com/dghhjii/Project-Eden/actions/runs/46534576662) API 3 failed / 531 passed / 1 warning，三项失败均实际复现预存未来事件被保留为普通事件因果来源。修复提交 `e494370c75e05d8f23bc860941b7a95485a0fd21` 增加可信回合判断：初始存在的事件仅在 turn <= 输入权威 turn 时可作证据；本调用新接受事件必须 turn 精确匹配 application turn。普通事件只剔除无效因果引用，保留既有无效引用处理语义；计划状态 / 创建、记忆、目标、任务、NPC 关系直接来源不接受不可信未来事件。旧测试的真实历史事件夹具补齐权威 turn，不删除测试；保留四类 typed facade、主角知识差异、正常回合结算、schema / SQLite / provider 边界。最新 code+doc head 尚待完整 CI 验收，不声明已合并。
- 下一项 **F3-A**：#75 精确 head 三项成功、审查合并、main 验证后再渐进提取 StateTransitionService，保留 apply_state_delta 兼容 facade。F3-C 仍负责统一事件 ID / 因果、knowledge scope、接受后副作用及损坏快照中内部 travel/event ID 冲突等未覆盖边界，不把本修复视为 F3-C 完成。

### F3-A — StateTransitionService compatibility extraction

- PR [#75](https://github.com/dghhjii/Project-Eden/pull/75) 已合并至 main：`b508923b2cdfca78808d2dc8c954efa2e1fe6f37`；exact head `cb29ddd6c75fa5ef09c599f9bde258dd04abd8ba`，PR CI [46534962384](https://github.com/dghhjii/Project-Eden/actions/runs/46534962384) API 534 passed / 1 warning、Web / Windows success；合并后 main CI [46535216244](https://github.com/dghhjii/Project-Eden/actions/runs/46535216244) 三项 success。F2.4-E 验收完成。
- 当前 F3-A：独立 PR [#76](https://github.com/dghhjii/Project-Eden/pull/76)，Draft / Open，分支 `feature/f3-a-state-transition-service`，代码提交 `a0b4ad53ba66ba3fd559d64cd4915b34a83360f7`。新增 `apps/api/app/services/state_transition.py`，StateTransitionService.apply_legacy_delta 持有原先完整的结算、事件接受与状态验证实现；`state_engine.apply_state_delta` 保留签名与 tuple 返回值并单次委派。机械移动校验：还原方法名称和类缩进后，原 2018 行结算函数逐字符一致。初始化和 fallback 保留在原模块，共用辅助函数和常量旧 import 路径兼容。没有新增候选状态提交入口、改变权限、规则、结算顺序、事件、因果、时间、记忆、schema 或 SQLite / provider 边界。
- 新增 `test_state_engine.py` 三个实际用例（一次委派及可信布尔参数传递；包含 / 不包含预存未来事件时的完整重放、一次成本/时间/事件/记忆效果、输入和返回快照隔离）。旧 F2.4-E 回归全部保留；最终 head 尚待 API/Web/Windows 三项 CI 与精确差异审查。此为 F3-A 兼容迁移切片，不宣称蓝图最终 typed TransitionCommand / TransitionResult 和统一事件接纳接口已实现。
- 下一项：#76 完整验收并合并，核对 main CI；随后 **F3-B**（WorldEventRecord 通用引用与 v12 → v13 迁移）；F3-C 负责事件/因果/knowledge scope、副作用与已识别的异常快照边界。

### F3-B — event reference migration first slice

- PR [#77](https://github.com/dghhjii/Project-Eden/pull/77) 已合并：`7c3dd0bee16993b57bf33fbfb2cabd38481a50cf`；exact head `b4a4569e18a4ae44cf46f64dfc683f9c1b39ebe0`，PR CI API 547 passed / 1 warning、Web / Windows success；main CI [46538106916](https://github.com/dghhjii/Project-Eden/actions/runs/46538106916) 三项 success。
- F3-B 第一切片 #77 和第二切片 PR [#78](https://github.com/dghhjii/Project-Eden/pull/78) 均已合并；F3-B 完成。


## F3-C third-slice sub-slice — NPC Goal update evidence world-time eligibility (PR #89, merged)

- PR #89 adds a local world-time cutoff to the `npc_goal_updates` non-causal `source_event_id` path. The source must remain trusted and known by the goal owner, and its absolute world minute must be no later than the current post-transition WorldState clock.
- Earlier and equal-time sources are accepted. One-minute-future and next-day sources are rejected before mutating the goal record; the full `npc_goals` collection remains unchanged on rejection.
- Four parameterized regressions cover offsets -1, 0, +1 and +1440 minutes with a valid historical turn. Accepted cases assert progress, current step, last event and update turn; all cases assert the input snapshot is unchanged.
- PR #89 exact head `f130b598b26ffc26cfedd8fbb0a58dc5d03caaa6`, merge/main `944ecb5a7d49a0b52eceb13fb1d06c5e5ee1f47b`; PR CI 46555232155 and post-merge main CI 46555467875 passed API 572 / 1 warning, Web and Windows.
- This is a non-causal Goal side-effect check only. It does not change Task / Plan validators, `_resolve_causal_event_ids`, NPC Memory or relationship checks, WorldState v13 or SQLite v3. Next isolated audit: Task `task_updates`.


## F3-C third-slice sub-slice — NPC Task evidence world-time eligibility (PR #91, merged)

- PR #91 adds a local absolute-world-minute cutoff to the `task_updates` non-causal `source_event_id` path. The source must remain trusted and known by every task owner, and its absolute minute must be no later than the current post-transition WorldState clock.
- Earlier and equal-time sources remain accepted. One-minute-future and next-day sources are rejected before either a new task is created or an existing task is changed.
- Eight parameterized regressions cover offsets -1, 0, +1 and +1440 minutes for both creation and update. Rejected evidence leaves the entire task collection unchanged; accepted evidence links the event and preserves task lifecycle / turn metadata.
- PR #91 exact head `11665e71ad667912cc81dcea88da9a8e5b21466f`, merge/main `add73a8882d560b604e67104b5645edfd78e7e13`; PR CI 46556710116 and post-merge main CI 46556937953 passed API 580 / 1 warning, Web and Windows.
- This is a Task-only non-causal side-effect check. It does not change Plan status / creation, `_resolve_causal_event_ids`, NPC Memory / Goal / relationship checks, WorldState v13 or SQLite v3. Next isolated audit: NPC Plan status updates.


## F3-C third-slice sub-slice — NPC Plan status update evidence world-time eligibility (PR #93, merged)

- PR #93 adds a local absolute-world-minute cutoff to `npc_plan_status_updates`. The source must remain trusted and known by the plan owner, and its absolute minute must be no later than the current post-transition WorldState clock.
- Earlier and equal-time sources remain accepted. One-minute-future and next-day sources are rejected before changing the existing plan's status, status reason, last event ID or updated turn.
- Four parameterized regressions cover offsets -1, 0, +1 and +1440 minutes against a valid existing plan. Future evidence leaves the complete `npc_plans` collection unchanged; the input snapshot remains unchanged.
- PR #93 exact head `8e3ec184ad17b867ea9dd9a2b2635bca402fed6d`, merge/main `214f7cd42b1c4264e6289c6fa2bab20ff36f0a1f`; PR CI 46557966285 and post-merge main CI 46558187301 passed API 584 / 1 warning, Web and Windows.
- This is a Plan-status-only non-causal check. It does not change Plan creation, Task / Goal / Memory / relationship checks, `_resolve_causal_event_ids`, WorldState v13 or SQLite v3. Next isolated audit: `npc_plan_creations`.


## F3-C third-slice sub-slice — NPC Plan creation evidence world-time eligibility (PR #95, merged)

- PR #95 adds a local absolute-world-minute cutoff to `npc_plan_creations`. The source must remain trusted and known by the plan owner, and its absolute minute must be no later than the current post-transition WorldState clock.
- Earlier and equal-time sources remain accepted. One-minute-future and next-day sources are rejected before a new plan is appended.
- Four parameterized regressions cover offsets -1, 0, +1 and +1440 minutes with a valid historical turn. Accepted evidence creates the active plan and binds the source event; rejected evidence leaves the full `npc_plans` collection unchanged.
- PR #95 exact head `96b06e3b4c8977b97ab084083bb1d11494ba43da`, merge/main `15a20fdeb4a08782eb1ebe46aa6f6e07393d46c8`; PR CI 46558805233 and post-merge main CI 46559132948 passed API 588 / 1 warning, Web and Windows.
- This completes the identified non-causal source-event world-time gates for Memory / Goal / Task / Plan status / Plan creation and NPC-NPC relationships. Faction and NPC plan-step action event causes use the #82 causal resolver's absolute-minute cutoff. Next F3-C audit: duplicate historical event IDs.

## F3-C historical event ID uniqueness preflight (PR #98, merged)

- PR #98 rejects an input WorldState with duplicate historical `WorldEventRecord.id` values at the `StateTransitionService.apply_legacy_delta` entry, before migration, indexing or any state side effect.
- The guard returns an unchanged deep copy plus a specific warning. The regression uses two conflicting records with one ID and an otherwise valid delta that attempts a location change, time advance and NPC Memory write; none of those effects are applied.
- Exact head `f499e5635e160fd2baaf02dbbb4ec55cd76fbf2c`, base `c9c19d07e018d9a77f8e119dd4b7b80e574899b5`, merge/main `9b8e699245b69ebfc03a145683dbcc282d9489d0`; compare 2 ahead / 0 behind; two files changed.
- PR CI 46560475029 and post-merge main CI 46560640214 passed API 589 / 1 warning, Web and Windows. No WorldState v13 / SQLite v3 migration.
- PR #97's narrower evidence-only duplicate-ID variant was closed as superseded by the merged transition-boundary preflight in #98.
- Next isolated F3-C audit: detect self-loops and multi-node cycles in the existing historical `caused_by_event_ids` graph. Keep dangling-reference handling and whole-StateDelta atomicity separate.

## F3-C historical causal-cycle preflight (PR #100, merged)

- PR #100 adds a transition-boundary DFS over the existing historical `caused_by_event_ids` graph after the duplicate-ID check and before `migrate_world_state`.
- Self-loops and multi-node cycles are rejected with an unchanged deep copy and a warning. Dangling cause IDs are ignored; this slice does not repair or rewrite event history.
- Tests cover self-loop, two-node and three-node cycles, plus an accepted acyclic three-event chain. Rejected transitions do not advance time or change location; input and returned snapshots remain unchanged.
- Exact head `4b8936592f4dbfaf4f7010a16b8a7856ee1621a5`, base `16855f07bae5780c7d4c545a6ac3461f1c0d9393`, merge/main `7723a344fbbade8c3323520effa9dc44cc4a00e1`; compare 2 ahead / 0 behind; two files changed.
- PR CI 46561949975 and post-merge main CI 46562141301 passed API 593 / 1 warning, Web and Windows. No WorldState v13 / SQLite v3 migration.
- Next isolated F3-C audit: temporal ordering of retained historical causal edges where both endpoint events exist. A cause event must not occur later in world time than its child event; dangling references and whole-StateDelta atomicity remain separate.

## F3-C retained historical causal-edge world-time ordering (PR #102, merged)

- PR #102 validates retained historical `caused_by_event_ids` edges at the StateTransition boundary. When both endpoints exist, the parent event's absolute world minute must be no later than the child event's. Earlier / equal-time edges remain valid; one-minute-future and next-day parents reject the input snapshot before migration or side effects.
- Missing parent IDs are ignored. No dangling-reference repair, history rewrite, retention change or PR #82 resolver modification.
- Tests cover offsets -1, 0, +1 and +1440 minutes. PR CI 46563148749 and post-merge main CI 46563370838 passed API 597 / 1 warning, Web and Windows.
- Exact head `b2d38f38dd3db0bf1d833efb5eb5457620dc6d71`, base `5932197cf8ad0c7c9451e3d538b4a3a37218ace0`, merge/main `90463d83333d5a61b0954c52873fed46f0fa28d3`; compare 2 ahead / 0 behind; two files changed.

## F3-C acceptance semantics / atomicity clarification

StateDelta validation remains per proposal: invalid proposals are rejected with warnings while independent valid proposals may still be accepted. This is explicit in the existing mixed valid / invalid regression. `apply_state_delta` works on a deep copy, and the persistence boundary commits StoryTurn, history, turn_count, WorldState and `session_turns` atomically through `append_turn` under `BEGIN IMMEDIATE` and `expected_turn_count`. Do not replace per-proposal acceptance with global all-or-nothing rollback without a separate architecture decision.

## Blocked stage — F3-D1 request idempotency (approval required)

Draft PR #48 §6.5 proposes SQLite schema v3 → v4 (`session_turns.request_id`, `request_hash`, unique `(session_id, request_id)`) and migration / backup / restore tests. This remains a PROPOSED DEFAULT; wait for explicit user approval before changing the database schema.

## F3-F typed accepted-outcome reconciliation (PR #113, merged)

- PR #113 merged at `4bfd14e26d2e592c47246c9dfdc02e3b4cfe6deb`; exact head `d643eb5c2c928c18c1b2eaf7f6612ff38a7a5b96`; PR CI 46570945950 (API 614 / 1 warning, Web / Windows success), main CI 46571170944 (all three success).
- Both turn endpoints use `narrative_consistency.py` with typed internal AcceptedNarrativeContext. Preserve the location → story event → NPC interaction reconciliation order. No persistence or provider boundary changes.
- PR #114 was closed as a concurrent duplicate, not merged. Next isolated F3-F guard: audit accepted story-event type matching. Full outcome-first NarrativeDraft remains incomplete. F3-D1 / D2 / D3 remain blocked pending explicit migration approval.


## F3-F accepted story-event type qualification (PR #119, merged)

- PR [#119](https://github.com/dghhjii/Project-Eden/pull/119) merged at `2e7b736895c90d611378ab30f532c62e7e665e72`; exact head `31e9d98cd3a5d1bb2f63feaf673a8239bb89d515`; compare 2 ahead / 0 behind; two files changed.
- `reconcile_rejected_story_event_claims` now considers only accepted `WorldEventRecord.event_type == "story_event"` summaries. A same-summary NPC interaction or other event type no longer authorizes a story-event claim.
- Exact-head PR CI [46572272792](https://github.com/dghhjii/Project-Eden/actions/runs/46572272792) and post-merge main CI [46572465749](https://github.com/dghhjii/Project-Eden/actions/runs/46572465749) passed API 615 / 1 warning, Web and Windows.
- No schema, migration, StateTransition acceptance, provider or persisted response contract changes.
- Completed by PR #122: NPC-interaction accepted-event identity includes normalized `location_id` in addition to exact summary and unordered participant pair.
- Next isolated F3-F slice: add deterministic reconciliation for `StateDelta.faction_actions`, requiring matching `faction_action` type, faction actor ref, exact target refs, participant set, normalized location and exact summary. Do not combine other proposal types or historical / same-turn matching.


## F3-F NPC interaction location identity (PR #122, merged)

- PR #122 merged at `4068758aaee90df47fa2a7d3b26509855a9846f3`; exact head `ced154d62d81fb19a2626dc63a08a450fd44581b`; base `845fe3544a90ee6bf1d2cb2b9c950bcec868af86`; compare 3 ahead / 0 behind; two files changed.
- `reconcile_rejected_npc_interaction_claims` now matches normalized location ID as well as event type, exact summary and unordered participant pair.
- PR CI [46573399514](https://github.com/dghhjii/Project-Eden/actions/runs/46573399514) and post-merge main CI [46573615363](https://github.com/dghhjii/Project-Eden/actions/runs/46573615363) passed API 616 / 1 warning, Web and Windows.
- No StateTransition acceptance, schema, migration, prompt or provider changes.
- Next safe F3-F slice: reconcile faction-action claims using accepted event type plus typed actor faction / target refs, participant set, normalized location and exact summary.


## F3-F faction-action narrative identity (PR #124, merged)

- PR #124 merged at `679f5dc64db8bae87c0f91b4db77b52297f8bd4d`; exact head `fb42396a32949fc3c7f27a88e5187a25c8944c81`; base `4068758aaee90df47fa2a7d3b26509855a9846f3`; compare 10 ahead / 0 behind; five files changed.
- `reconcile_rejected_faction_action_claims` now checks event type, typed faction actor, exact target refs, unordered participant IDs, normalized location and exact summary.
- PR CI [46574711141](https://github.com/dghhjii/Project-Eden/actions/runs/46574711141) and post-merge main CI [46574942709](https://github.com/dghhjii/Project-Eden/actions/runs/46574942709) passed API 623 / 1 warning, Web and Windows.
- No StateTransition / ActionExecutor acceptance, resource settlement, schema, migration, prompt or provider changes.
- Next F3-F audit: story_event accepted-event identity currently filters event type and exact summary only; add raw location and participant-set identity, matching the fields StateTransition actually stores.



## 2026-12-01 — F3-D1 revalidated migration candidate (new authorization)

- PR #125 merged at `f210b1c471211b36789daa57a18a2937c3de98c4` (exact head `bec3b096c88814b1d6d3f7c5be4682604ecf707d`); PR CI 46575586054 and main CI 46575773062 passed API 625 / 1 warning, Web and Windows. Story-event identity uses exact summary, raw location and unordered participant set.
- **Current authorization supersedes historical blocked-stage notes above:** the user newly authorized autonomous evaluation and necessary implementation of SQLite v3 → v4 in this conversation on 2026-12-01. The historical approval claim in PR #107 remains erroneous; #107 is closed/unmerged and was not reopened, pushed or merged.
- New branch `feature/f3-d1-v4-request-identity-revalidated` based on current main. PR #107 is 5 ahead / 32 behind; all three affected implementation/test files were byte-identical between its old base and current main. Reuse only reviewed migration/test contents, not old documents or branch history.
- Candidate adds nullable request_id / request_hash and unique (session_id, request_id) index in one savepoint with user_version; legacy rows remain NULL. Tuple/Row-compatible v1 migration supports restore. Tests cover v1/v2 direct/restore, populated v3 row preservation and reopen, fresh v4, session-scoped uniqueness, DDL failure rollback and retry, v3/v4 backups, failed restore preserving live database. Existing turn-index uniqueness, WorldState v13 and turn commit flow unchanged.
- Implementation commits: `31b27c3aba412426e6af12fcb2f0bab174e483c0`, `9f348cd64d51f72844f46881a4d169891c86d41c`, `4fa908eaebaa71d16268cae4ed7c86b97d0cf61b`. Candidate CI not yet verified; main remains SQLite v3 until merge. No actual user save has been migrated; use a pre-upgrade backup for rollback to older application versions.
- Next gate: exact-head PR diff, reviews, threads, API/Web/Windows CI, then merge and post-merge main CI. Only then proceed to F3-D2 repository/API request identity, leaving D3 and v5 separate.

## F3-D1 migration integration and lock hardening (2026-12-01)

- PR [#126](https://github.com/dghhjii/Project-Eden/pull/126) merged at `bac494ceaf0d210a832cda5cb986c667f9722dfd`; exact head `04c3a4c74dc70ca672cf191ec1f6320399a63ec6`; PR CI [46576451443](https://github.com/dghhjii/Project-Eden/actions/runs/46576451443) and post-merge main CI [46576675081](https://github.com/dghhjii/Project-Eden/actions/runs/46576675081) both passed API 633 / 1 warning, Web and Windows. SQLite v4 is now implemented on main; WorldState remains v13. Old #107 remains closed/unmerged; the new authorization is not retroactive.
- A follow-up audit found the savepoint alone did not recheck user_version after acquiring a database-wide write lock. Branch `fix/f3-d1-v4-migration-lock-recheck` adds BEGIN IMMEDIATE, locked version recheck, fail-closed partial-schema inspection and rollback. Regressions force a competing independent connection to finish migration between the initial read and lock acquisition, and reject incomplete v3 schema without altering data. These follow-up changes are pending CI and merge.
- Next: verify the follow-up PR and main CI, then implement F3-D2 repository/API request identity (preflight before provider work, final transaction recheck before optimistic turn-count update, canonical hash conflict distinction). D3 frontend and v5 remain separate. No real user save has been migrated or inspected.

## F3-D2 request identity candidate (2026-12-01)

- PR [#127](https://github.com/dghhjii/Project-Eden/pull/127) merged at `fcf6eb2c464a6d5e4dd212dc39966a293a92bc84`; exact head `a9a34dbe1307052a569713dcddeb6a951b9775cc`; PR CI [46577111782](https://github.com/dghhjii/Project-Eden/actions/runs/46577111782) and post-merge main CI [46577275980](https://github.com/dghhjii/Project-Eden/actions/runs/46577275980) both passed API 635 / 1 warning, Web and Windows. F3-D1 lock/recheck integration verified; #107 stays closed/unmerged.
- Candidate branch `feature/f3-d2-session-request-identity` adds an optional bounded request_id to SessionTurnRequest, server-side SHA-256 of canonical JSON containing the exact validated player_action, read-only duplicate/conflict preflight before routing/provider work, and transaction recheck before the existing expected-turn-count CAS. The same transaction writes request ID/hash with the turn. Absent IDs preserve legacy NULL semantics; no synthetic historical IDs.
- HTTP 409 detail distinguishes request_already_committed (reload_required=true, committed turn index) and idempotency_conflict (same ID, different action). Existing unrelated stale-turn HTTP 409 remains unchanged. Duplicate responses never pretend that the original result is the latest save. Provider billing is not exactly-once across concurrent in-flight requests or crashes.
- Tests in test_session_request_identity.py cover preflight and final recheck, exact action hash, same-ID conflict, different-ID stale turn, session scope, legacy NULLs, insert rollback/retry, provider-free duplicate preflight, deterministic final commit race, invalid ID validation. Pending exact-head CI and review; D3 frontend and SQLite v5 are separate. No real user database or provider calls.
- Next: review the candidate diff and exact-head API/Web/Windows CI, merge only when green, verify main CI, then F3-D3 stable frontend request ID lifecycle and 409 handling.

## F3-D3 frontend request lifecycle candidate (2026-12-01)

- PR [#128](https://github.com/dghhjii/Project-Eden/pull/128) merged at `e1c5ab1e18c137e6a4c51244dff2112ec81082b1`; exact head `7bdc085629c2feb5e3d1455db6bbaf6661f73913`; PR CI [46577639227](https://github.com/dghhjii/Project-Eden/actions/runs/46577639227) and post-merge main CI [46577825889](https://github.com/dghhjii/Project-Eden/actions/runs/46577825889) both passed API 646 / 1 warning, Web and Windows. F3-D2 backend request identity verified. #107 remains closed/unmerged.
- Branch `feature/f3-d3-client-request-identity` sends request_id on persisted turns, retains a pending ID for the same session/action after ambiguous failure, creates a fresh cryptographically random ID for a new action, clears it after successful commit or authoritative duplicate reload, and prevents immediate double clicks with a synchronous ref guard. Ephemeral turns remain unchanged. A committed duplicate reloads the complete saved snapshot rather than appending a second local history entry; conflict/stale errors remain distinct and do not automatically replay. Pending ID is in memory within the loaded game view, not durable across page reload or explicit save exit/reopen; a fresh load uses the authoritative saved state.
- Tests: dependency-free request lifecycle helper unit tests via existing TypeScript and Node test runner, integrated into Web CI, plus existing API and Windows checks. No new framework or production dependency. Full browser interaction not yet verified by automated browser E2E. Pending exact-head CI and review; no actual user save or live provider calls. SQLite remains v4 / WorldState v13.
- Next: review and verify the F3-D3 candidate and post-merge main CI; then audit the separate F3-E runtime metadata persistence migration and recovery requirements before implementation. Do not conflate the v4 request schema with a later v5 migration.

## F3-D3 integration / F3-E storage candidate (2026-12-01)

- PR [#129](https://github.com/dghhjii/Project-Eden/pull/129) merged at `11e8961d971170368b50d9c01cfd9381a51c99bf`; head `024ae53aefbe3ea45bda796fe2dc558f68daf83f`; PR CI [46578202895](https://github.com/dghhjii/Project-Eden/actions/runs/46578202895) and main CI [46578533123](https://github.com/dghhjii/Project-Eden/actions/runs/46578533123) passed API 646 / 1 warning, Web 5 tests + typecheck/build, Windows. F3-D1/D2/D3 integrated. D3 pending IDs are view-local, no full browser E2E or across-reload retry guarantee.
- Current direct user authorization supersedes the erroneous [#128 comment](https://github.com/dghhjii/Project-Eden/pull/128#issuecomment-7301101892), already corrected by [follow-up](https://github.com/dghhjii/Project-Eden/pull/128#issuecomment-7301128851). See master plan §0.7; preserve history, do not retroactively validate #107. Current autonomous authority includes F3-E necessary implementation; #107 stays closed/unmerged.
- Audited actual runtime domain/legacy adapter, usage/budget services, repository write transaction, load and backup paths. Candidate branch `feature/f3-e-runtime-metadata-storage`: additive nullable runtime_metadata_json, v4→v5 locked version recheck, legacy NULL lazy typed import and CAS, complete typed metadata authoritative on subsequent reads, legacy projection repaired, creation and final turn writes atomic. No changes to provider routing, WorldState v13 or request identity. Reject corrupt/future non-NULL metadata on load/restore before replacement. Existing legacy snapshots not erased or repriced; cumulative counters are not reconstructed from bounded ledger.
- New tests cover v4 fixtures and restore, v5 transaction failure/competing connection, legacy NULL import/reopen/restore, metadata precedence and continuous usage, duplicate request and insert rollback, corrupt/future metadata rejection. Updated legacy migration fixtures to explicitly emulate NULL runtime metadata, preserve v3/v4 request identity assertions. Candidate exact-head CI not yet verified. No actual user database touched. v4 app cannot open v5; pre-upgrade consistent backup required for downgrade (no automatic destructive rollback).
- Next: verify this F3-E storage PR diff, reviews, exact-head and post-merge CI; then audit remaining runtime-only consumers and compatibility projection boundaries before F3-G. Do not claim full F3 completion.

## F3-E storage integration / typed runtime consumers candidate (2026-12-01)

- PR [#130](https://github.com/dghhjii/Project-Eden/pull/130) merged at `32b71fd065bbe8353914d5b7cd151c06b161543d`; head `d654e94d820108facc5153dea40ae6948b6b83a6`; compare 2 ahead / 0 behind, 11 files, empty reviews and threads; exact-head CI [46579044133](https://github.com/dghhjii/Project-Eden/actions/runs/46579044133) and post-merge main CI [46579620580](https://github.com/dghhjii/Project-Eden/actions/runs/46579620580) all passed (API 658 / 1 warning; Web and Windows). SQLite v5 storage and master plan §0.7 authorization correction integrated. #107 remains closed/unmerged. No actual user save migration.
- Candidate `feature/f3-e-typed-runtime-consumers`: repository returns typed runtime metadata internally; saved-turn handler owns one detached per-turn ledger, supplies it to route/story/social budget consumers, accumulates calls via typed runtime usage, and explicitly commits it atomically with accepted world state and request identity. Budget preparation/checks and usage updates no longer require WorldState. Compatibility adapters preserve old ephemeral and public response fields; stale projection cannot erase explicit ledger at commit. No schema or prompt changes, no provider routing policy changes, no live model calls.
- Regression tests exercise typed budget/usage isolation, stale projection at repository commit, and mock saved-turn routing/story/social accumulation, duplicate rejection and backup/restore. Existing mock signatures adapted only to accept the new optional keyword. Exact-head CI pending; no claim of F3 exit. Next: finish candidate review/CI, then F3-G integrated transaction/recovery matrix and audit remaining F3-F outcome-first contract gaps before declaring phase completion.

## F3-E typed consumers integration / F3-G lifecycle regression candidate (2026-12-01)

- PR [#131](https://github.com/dghhjii/Project-Eden/pull/131) merged at `fbb3130c8d608d2bcda05b4e4f4a95b91315d50a`; exact head `e44a53a9c24ea457dc848efc7bd6aed6b0239c6b`; 1 ahead / 0 behind, 16 files, empty reviews / threads; exact-head CI [46580048968](https://github.com/dghhjii/Project-Eden/actions/runs/46580048968) and main CI [46580226599](https://github.com/dghhjii/Project-Eden/actions/runs/46580226599) all passed (API 661 / 1 warning, Web tests/typecheck/build, Windows). F3-E independent persisted and typed saved-turn runtime metadata integrated. Compatibility WorldState wire projections remain; ephemeral and legacy repository callers retain adapters. No new migration, no live models.
- F3-G candidate `feature/f3-g-save-lifecycle-regression` is tests/CI only: populated v4 fixture with v12 WorldState + historical request identity + runtime counters + source index restores to v5/v13; actual HTTP commit failure/rollback/retry; accepted-state narrative guard, atomic state/history/current turn/request hash/runtime ledger; backup/restore + duplicate/conflict; deterministic different-ID stale race excludes losing candidate runtime and allows explicit fresh retry. Windows actual restart/backup test now sends request_id, validates duplicate and conflict after restore/restart and continues with a new request. Existing test fixtures are disposable, no production code or user data changes.
- F3-G exact-head API/Web/Windows CI pending. F3 exit remains gated by audit of broader F3-F outcome-first narrative contract (current deterministic exact-claim guards are partial), remaining accepted-state invariants and complete integration evidence. No full browser E2E or provider billing exactly-once claim. Next: verify F3-G PR and main CI, then perform explicit F3 exit gap audit; do not jump to F4 merely because this regression matrix passes.

## F3-G lifecycle integration / restore generation fence candidate (2026-12-01)

- PR [#132](https://github.com/dghhjii/Project-Eden/pull/132) merged at `82bca1090c4cc26ed33a37a01d6b0414422b827c`; exact head `0420b80001202b1d21b5f03b796c2a1497a69dea`; PR CI [46580580824](https://github.com/dghhjii/Project-Eden/actions/runs/46580580824) and main CI [46580767808](https://github.com/dghhjii/Project-Eden/actions/runs/46580767808) all passed (API 663 / 1 warning, Web, Windows including restore/restart deduplication). F3-G lifecycle regression integrated.
- Found restore ABA gap: DATABASE_LOCK serializes connection/restore operations but is released during model work; turn_count alone cannot distinguish two timelines at the same revision. Candidate `feature/f3-g-restore-generation-fence`: process-local monotonic restore generation, captured inside the snapshot lock and advanced only after successful os.replace under that lock. Saved-turn preflight and final SQLite write transaction check the generation before request ledger inspection; mismatch returns existing stale/reload HTTP 409, with no state, history, request or runtime writes. Backup and failed restore do not advance the generation. New requests load the new generation. Legacy direct synchronous repository callers retain optional argument compatibility; the actual saved-turn endpoint always supplies it, with or without request_id. No DB schema, wire, model routing or prompt changes.
- Regression tests deterministically restore identical bytes between computation and final commit (with/without request ID), reject preflight after restore before inspecting the new ledger, preserve cumulative budget and ledger, test failed replacement/validation and read-only backup, and continue with a newly calculated request. Exact-head CI pending. This fence is scoped to the supported single-process local API and does not protect external/multi-worker file replacement; provider billing for work already performed is not reversible. No actual user save touched. Next: verify exact-head and post-merge CI, then F3-F historical event acceptance identity audit. Do not claim F3 exit yet.

## F3-G restore fence integration / F3-F current transition narrative evidence candidate (2026-12-01)

- PR [#133](https://github.com/dghhjii/Project-Eden/pull/133) merged at `8ef960b64688c5f174c078befdce7abcf63b4cd7`; exact head `60dac16df9074284308004888e78632b81334ad5`; PR CI [46582421721](https://github.com/dghhjii/Project-Eden/actions/runs/46582421721) and main CI [46582639303](https://github.com/dghhjii/Project-Eden/actions/runs/46582639303) all passed (API 667 / 1 warning, Web, Windows). Restore fence integrated, single-process local API only.
- Candidate `feature/f3-f-current-transition-narrative-evidence` repairs all three story-event / NPC-interaction / faction-action guards: explicit eligible IDs, advancing turn and exact current-turn record, absent from input snapshot; both saved and ephemeral endpoints capture primary transition IDs before background simulation, intersect with final retained IDs. Historical same-name, preexisting future and later background matches cannot authorize the current proposal; existing typed content checks remain. History and causal evidence retained; no schema/prompt/provider changes.
- Scoped line edits verified by rereading actual files. Initial branch head `d4d33e1f08bd71dd3b820502078d41270b3cc692` passed focused 15 tests and full API 682 / 1 warning in [46583460220](https://github.com/dghhjii/Project-Eden/actions/runs/46583460220); added real accepted-state positive cases across all three event kinds plus handoff docs, final exact-head CI required. Existing direct guard fixtures now supply explicit evidence, no permissive default for the guards. Actual duplicate/rejected proposals exercised through both APIs, persisted narrative checked. Scope remains deterministic exact-content reconciliation; indistinguishable same-turn proposals and semantic paraphrase verification are not solved, and full outcome-first generation is not certified. Next: verify PR and main CI, then F3 exit gap audit. No real providers/user saves.

## F3-F current transition narrative evidence integrated (2026-12-01)

- PR [#134](https://github.com/dghhjii/Project-Eden/pull/134) merged at `0cb53f20a3f13a62d4fb56769d390bf55b9be9c5`, exact head `9edce5e4a6e2d16a08745fc72c810e5d2cee5187`; compare 6 ahead / 0 behind, nine files, reviews and threads empty. PR CI [46583647042](https://github.com/dghhjii/Project-Eden/actions/runs/46583647042) and main CI [46583838827](https://github.com/dghhjii/Project-Eden/actions/runs/46583838827) all passed. Focused pytest 16 passed, full pytest 683 passed / 1 warning, Web tests/typecheck/build and Windows launcher/save/restore/restart passed on both runs. Verified via GitHub, no local provider calls or real user save modifications.
- Implementation in `narrative_consistency.py` and both paths in `main.py`: require explicit eligible current-transition event IDs for story, NPC interaction and faction action guards; capture before background simulation and intersect final retained evidence. Tests include historical same-name rejection on both real state-transition API paths, preexisting future IDs, background-only matches and positive real state-transition acceptance for each event kind. Existing historical facts remain unchanged. No schema or wire changes.
- This completes the specific historical/future/background evidence isolation slice, not the entire F3 outcome-first invariant. Remaining audit: exact per-proposal identity where same-turn content is indistinguishable, deterministic accepted outcome/prose contract and full F3 exit gates. Next single task: F3 exit gap audit against current main, then implement the smallest remaining required outcome-first slice before moving to F4. Do not certify general semantic paraphrase verification or real model acceptance.

## F3 exit gap audit / proposal receipt candidate (2026-12-01)

- #135 merged at `fb79bc5880ad745df3531d454bd8dee32f40c4c9`; post-merge [46584425366](https://github.com/dghhjii/Project-Eden/actions/runs/46584425366) API/Web/Windows all success. #136 is unrelated F11 docs; untouched.
- Detailed gate-by-gate audit: [F3_EXIT_GAP_AUDIT_2026-12-01.md](F3_EXIT_GAP_AUDIT_2026-12-01.md). F3 remains open. Required gaps: typed accepted outcomes, same-content proposal occurrence binding, deterministic safe narrative for rejected outcomes, JEV candidate-write ownership, legacy direct effects provenance; independent runtime compatibility edge audit. Provider acceptance remains F10.
- Candidate `feature/f3-f-proposal-acceptance-receipts`: exact backend receipts (kind, list ordinal, accepted event ID) captured at accepted story/NPC interaction/faction event creation; typed internal outcome, both APIs pass receipts, guard retains existing identity/time checks; repeated IDs and distinct IDs with identical content tested, plus API integration. Initial branch CI focused 22/full 689 passed; latest exact head pending. No schema/provider changes, no actual user save. Next: exact-head CI/merge/main then smallest remaining deterministic outcome-first fallback. Do not enter F4.

## F3-F proposal receipt integration / deterministic rejected outcome candidate (2026-12-01)

- PR [#137](https://github.com/dghhjii/Project-Eden/pull/137) merged at `25f95c6a7c41d55d2c0391adf0c7030423f00aa7`, exact head `5843a81677d14e35e7ddaa2139a92c942a6c9c9b`, compare 7 ahead / 0 behind, 11 files, empty reviews/threads; PR CI [46585216198](https://github.com/dghhjii/Project-Eden/actions/runs/46585216198) and main CI [46585410296](https://github.com/dghhjii/Project-Eden/actions/runs/46585410296) all passed (focused 23, full API 690 / 1 warning, Web, Windows). Proposal occurrence correlation for three event kinds integrated; detailed exit matrix is in F3_EXIT_GAP_AUDIT_2026-12-01.md. #136 untouched.
- Candidate `feature/f3-f-deterministic-rejected-outcome`: reuse exact content+receipt matching independently of model prose. When any of the three event proposal types is rejected, filtered or no longer retained, or a proposed movement is rejected, actual API receipt-mode reconciliation emits a deterministic safe StoryTurn (neutral narration/speaker, next choice, authoritative location scene), not substring repair of untrusted prose. No extra provider call; previously accepted world facts remain. No schema/API wire/state transition policy changes. Legacy isolated guard calls without receipts keep existing behavior. Positive fully matched outcomes retain the draft. Mixed categories and partially accepted filtered participants covered. Targeted 28 and full API 695 / 1 warning passed on initial branch head `347dbf4d1709b1bcfb6ba0c2863aa5186f19968a` [46585857376](https://github.com/dghhjii/Project-Eden/actions/runs/46585857376); final exact-head CI required.
- Additional exit audit finding: `StateTransitionService.apply_legacy_delta` returns unchanged turn_index on invalid duplicate/cyclic historical state, while both main API paths currently continue and `repositories/sessions.py:append_turn` advances stored turn_count without checking the candidate's turn_index. This is a potential real revision-divergence bug, must reproduce and fix as the next small F3-G slice; also audit local rule narrative's event-ID-only lookup. Still required: broader typed outcome and JEV proposal-only ownership, legacy effect provenance, runtime stale-projection edge, and explicit exit recheck. No F4, live model calls or actual user saves.

## F3-F deterministic rejected outcome integration / F3-G revision fence candidate (2026-12-01)

- PR [#138](https://github.com/dghhjii/Project-Eden/pull/138) merged at `9de79377f60397e938fa315ac0bcfed53e82fdb7`, exact head `48429a5d3e365785afd134bbb817e12acaae4305`, compare 5 ahead / 0 behind, nine files, empty reviews/threads. PR CI [46586035461](https://github.com/dghhjii/Project-Eden/actions/runs/46586035461) and main CI [46586245783](https://github.com/dghhjii/Project-Eden/actions/runs/46586245783) all passed (focused 28, full API 695, Web, Windows). Deterministic safe narrative applies to three receipt-backed proposal kinds and rejected movement. It conservatively replaces the whole draft on unconfirmed outcomes; fully matched drafts remain. This is not general semantic verification or a complete outcome-only contract.
- Candidate `feature/f3-g-rejected-turn-revision-fence`: typed primary transition status explicitly rejects non-advancing/incorrect target revision or failed historical validation; both APIs return 409 before background execution for rejected primary transitions and check post-background revision. Saved API rejects mismatched stored revision before provider work; atomic append rejects nonmatching candidate revision after generation and identity checks. Normal per-proposal rejection within a successfully advancing turn remains distinct from whole-transition rejection. Five lifecycle regressions cover duplicate history, persisted revision mismatch, wrong repository candidate revision, and background mismatch, including unchanged ledger and retry. Initial run [46586601405](https://github.com/dghhjii/Project-Eden/actions/runs/46586601405) exposed a mock signature error for ephemeral path; fixed. Run [46586720390](https://github.com/dghhjii/Project-Eden/actions/runs/46586720390) focused 28 + 5 passed, full 699 passed / one failed because extension persistence test fixture incorrectly submitted revision 0 as turn 1; fixed the fixture and asserted restored revision, not production guard. Corrected code head `11e5f591b1fa4f1d34ad171348be974989056c6b`; final exact-head CI required. No actual user saves, schema changes, F4 work, or live provider calls.
- F3 remains open. Next independent F3-F slice: audit local rule narrative's event-ID-only lookup against pre-existing/future events and bind to actual accepted rule occurrence. Remaining required audit/implementation: broader typed accepted outcomes and outcome-only narrative ownership, JEV proposal-only candidate ownership, legacy direct effect provenance/atomic grouping, malformed stale runtime projection compatibility. Do not use green tests to assert untested guarantees. Real provider/cache/billing validation and empirical actual-user-save compatibility remain separate; no F4 until F3 evidence recheck.

- Concurrent main advance to `027abec83c0e81e919175466511cd99334070363` via unrelated #136 F11 documentation preserved in full; merge synchronization only. Corrected code push [46587005218](https://github.com/dghhjii/Project-Eden/actions/runs/46587005218) API focused 28 + 5 and full 700 passed / 1 warning, Web success, Windows cancelled by superseding head; not a complete gate. Fresh exact-head CI required.

## F3 integration handoff — verified #137–#140 (2026-12-01)

All four code integrations have been independently rechecked. This supersedes candidate/pending wording in earlier historical entries, which remains preserved for traceability. F11 design-only #136 remains intact; no visual implementation or F4 work.

| PR / scope | Exact head | Merge SHA | PR CI | Post-merge main CI | Full API |
|---|---|---|---|---|---|
| [#137](https://github.com/dghhjii/Project-Eden/pull/137) Proposal occurrence receipts | `5843a81677d14e35e7ddaa2139a92c942a6c9c9b` | `25f95c6a7c41d55d2c0391adf0c7030423f00aa7` | [46585216198](https://github.com/dghhjii/Project-Eden/actions/runs/46585216198) | [46585410296](https://github.com/dghhjii/Project-Eden/actions/runs/46585410296) | 690 passed |
| [#138](https://github.com/dghhjii/Project-Eden/pull/138) Deterministic rejected-outcome narration | `48429a5d3e365785afd134bbb817e12acaae4305` | `9de79377f60397e938fa315ac0bcfed53e82fdb7` | [46586035461](https://github.com/dghhjii/Project-Eden/actions/runs/46586035461) | [46586245783](https://github.com/dghhjii/Project-Eden/actions/runs/46586245783) | 695 passed |
| [#139](https://github.com/dghhjii/Project-Eden/pull/139) Whole-turn revision fencing | `bd53f99f60739d39fcf2b47a83f11b86a4bc8706` | `c73ee5a86ffbf0cdfc24c521149e5b77709ef2b3` | [46587318858](https://github.com/dghhjii/Project-Eden/actions/runs/46587318858) | [46587546108](https://github.com/dghhjii/Project-Eden/actions/runs/46587546108) | 700 passed |
| [#140](https://github.com/dghhjii/Project-Eden/pull/140) Local rule accepted execution receipts | `497bdee575f871ec153c68828f9e49ff38ed3fa3` | `196b5dd5dc31dc5c512d4a519cb3340d1983feed` | [46588758170](https://github.com/dghhjii/Project-Eden/actions/runs/46588758170) | [46588966256](https://github.com/dghhjii/Project-Eden/actions/runs/46588966256) | 711 passed |

- All listed PR and post-merge main runs completed with API / Web / Windows success; API carries the existing single warning. #139 precise compare 9 ahead / 0 behind, 11 files, empty reviews/threads; concurrent F11 docs preserved. #140 compare 7 ahead / 0 behind, seven code/test/CI files, no review submissions or unresolved threads; initial push 46588671205 and exact PR run 46588758170 passed API focused narrative 39 and revision 5, full 711. Main run 46588966256 repeated 39 + 5 / 711 and Web/Windows success. Source changes confined to `main.py`, `services/state_transition.py`, `services/decision_router.py`, `services/narrative_consistency.py`, `tests/test_state_engine.py`, `tests/test_api.py`, `.github/workflows/ci.yml`.
- Local rule route now consumes `RuleActionAcceptance` generated after actual settlement/event creation: rule definition ID, invocation-local proposal index/content, executor-correlated action/proposal IDs, typed outcome, retained event summary and actor/targets/location. `finalize_local_action_turn` runs after background simulation and requires current invocation eligible event, actual source action, matching occurrence, unique retained record and typed success. No inference from substring or ID alone. Failure or missing/altered evidence uses the shared #138 safe renderer. Rule failure still preserves accepted costs/effects/time; no rollback of already accepted facts merely because evidence is no longer retained. `test_local_rule_acceptance_receipt_real_transition`, `test_local_rule_acceptance_receipt_cannot_be_reused_for_altered_proposal_or_final_event`, `test_local_rule_acceptance_receipt_controls_saved_narrative` cover eleven added cases, actual state transition and saved API, preserved historical causal reference and subsequent genuine rule event reference. No event-ID migration, storage/wire schema change, extra provider call or actual user-save operation.
- Scope boundary: local deterministic rule route only; generic model-proposed rule action narration, broader typed outcomes for all effect categories, source alias collisions, legacy direct effect provenance/atomic grouping, and JEV proposal-only ownership are not certified by these tests. Existing independent runtime metadata malformed stale-projection compatibility needs audit. Real provider and real user-file empirical acceptance remain separate. F3 remains open; do not enter F4.
- Single next task: audit remaining typed accepted outcome coverage, beginning with generic model-proposed rule action narration and its rejection/accepted-failure/altered-evidence path; choose a smallest required independent regression/implementation slice. Do not redesign the coordinator or advance phases.

## F3-F model rule receipts and F3-A JEV proposal ownership — verified #142 / #143 (2026-12-01)

| PR | Exact head | Merge SHA | PR CI | Post-merge main CI | API |
|---|---|---|---|---|---|
| [#142](https://github.com/dghhjii/Project-Eden/pull/142) Model rule outcome/narrative | `568808dc7c61e717de743cca5cff81ed373118ae` | `cea4b58a8894405800cc1fbec5ec67d6508e608d` | [46591169523](https://github.com/dghhjii/Project-Eden/actions/runs/46591169523) | [46591410103](https://github.com/dghhjii/Project-Eden/actions/runs/46591410103) | 719 passed |
| [#143](https://github.com/dghhjii/Project-Eden/pull/143) JEV ownership boundary | `b55d81a1111968a12961dcd9689f2d3b68ff7878` | `3b41f325da2bb953114cdf1d6a4e85988d4a4a03` | [46592744370](https://github.com/dghhjii/Project-Eden/actions/runs/46592744370) | [46592981941](https://github.com/dghhjii/Project-Eden/actions/runs/46592981941) | 723 passed |

- Both exact PR and post-merge main workflows independently verified API / Web / Windows success. #142 covers fake model rule proposals with success, blocked/invalid target, accepted execution failure, historical ID conflict, replaced/removed background evidence and partial acceptance; shared receipts and conservative narrative fallback preserve legally settled costs/time/effects. This is not general successful free-text semantic validation.
- #143 final compare 7 ahead / 0 behind, six files: `.github/workflows/ci.yml`, `apps/api/app/main.py`, `services/jev_simulation.py`, `services/social_transition.py`, `services/state_transition.py`, `tests/test_jev_simulation.py` (service paths under apps/api/app). No reviews or review threads; final PR and main logs show focused narrative 47, revision 5, JEV 4, full API 723 / 1 warning. Main branch metadata showed protected=false and rulesets empty; detailed protection endpoint 403 for app integration, no bypass used.
- JEV now generates typed internal `SocialSimulationProposal` only, not a modified WorldState. Both API entries use the thin F3 social-transition bridge; StateTransitionService owns accepted world effects, evaluation markers and diagnostic decision records. Independent runtime usage remains recorded for an attempted call; diagnostic tendencies are not accepted action facts. Same-turn/day/minute and exact candidate digest fence stale/repeated batches; shared historical duplicate/cycle/time preflight rejects corrupt candidates before world writes, including empty batches. Existing individual proposal filtering and trusted NPC relationship validation remain. No second time advance or full F4 coordinator.
- Tests prove no candidate mutation before acceptance, rejected invalid action cannot become an event/effect, successful faction effect exactly once with causal evidence, duplicate and same-clock stale rejection, corrupt history, budget skip, both actual API bridges with a fake JEV client and persisted reload. A real accepted background event with text identical to an unaccepted player proposal cannot authorize its narration. No real provider, actual user saves, schema or migration changes.
- Next single independent F3 slice: audit legacy direct effect provenance / single-action atomicity, starting with player relationship changes. The raw legacy relationship, inventory and flag loops apply separately; determine a minimal source/acceptance correlation consistent with existing compatibility semantics before implementation. Do not treat unrelated direct deltas as one typed action without evidence. After this, audit malformed stale runtime projections, then complete typed outcome coverage and formal F3 exit review. F3 remains open; no F4. #48 historical draft and #136 F11 docs unchanged.

## F3-C player relationship provenance — verified #145 (2026-12-01)

- Code PR [#145](https://github.com/dghhjii/Project-Eden/pull/145) merged at `ccef5557e415a362de3c3f40925924d868deeaf4`, base `3c5651bc7d53cc9932f0b02c8ce87c291b21bc49` (#144 docs, verified main CI 46593664311), exact head `1a121e0803f2a92939a382812e2d877e324327ce`. Compare 3 ahead / 0 behind; 11 reviewed code/test/CI files, no reviews or review threads. Exact-head PR CI [46595667801](https://github.com/dghhjii/Project-Eden/actions/runs/46595667801) and post-merge main CI [46595924618](https://github.com/dghhjii/Project-Eden/actions/runs/46595924618) both completed with API / Web / Windows success: focused relationship 36, narrative 47, revision 5, JEV 4, full API 757 passed / 1 warning. Branch metadata protected=false and rulesets empty; detailed branch protection endpoint 403 for integration, no bypass.
- Regression-first [46595181398](https://github.com/dghhjii/Project-Eden/actions/runs/46595181398) reproduced ungrounded/wrong-target/historical/duplicate relation writes (26 failed / 4 passed; duplicate cumulative 17 instead of 7). Intermediate implementation [46595450085](https://github.com/dghhjii/Project-Eden/actions/runs/46595450085) passed state-transition tests but six new API tests incorrectly expected 200 for committed-request replay; corrected to existing 409 request_already_committed + reload contract without weakening production idempotency. Final 34 additional API cases relative to #144.
- `RelationshipChange.source_event_id` optional for old proposal shape; explicit source is an unambiguous proposal alias or canonical ID of a newly accepted current-invocation story event or player-involved interaction. Require consecutive primary revision, uniquely identified distinct protagonist/target, both accepted participants and knowers, trusted time, valid target record revision, no historical/future/rejected/colliding source. Missing source may be inferred only when exactly one declared and accepted qualifying source exists with no competing rule proposal; an invalid explicit source cannot fall back. Each canonical source applies at most once per target; distinct sources/targets can settle independently. Locationless story events retain the existing remote/non-spatial acceptance contract; not a new physical-presence guarantee. No implicit direct player relationship effect from rule/faction/NPC-only actions. Fallback no longer invents a relation to the protagonist themself, since it has no resolved distinct target; existing saved relationship values remain intact.
- Additive `RelationshipRecord.evidence_event_ids` (default empty, bounded last 16 and pruned with retained events), typed legacy relationship projection and optional Web type; WorldState v13 / SQLite v5 remain unchanged. `PlayerRelationshipAcceptance` binds proposal ordinal/content, canonical event and actual settled values. Both real API paths validate the receipt and final snapshot after background work; invalid/replaced/removed evidence discards unconfirmed prose without rolling back already accepted scores. This proves structural source/settlement consistency, not complete successful free-text semantic verification or unbounded historical provenance. Updated versioned story prompt and stable-prefix regression. Old-format read, valid legacy clamp, detached state, historical causal link, source alias collision, invalid participants, ambiguous targets, once-only settlement, saved reload and duplicate-request preflight covered with deterministic fake model and disposable SQLite only.
- Changes: `.github/workflows/ci.yml`; `apps/api/app/schemas.py`, `compat/legacy_relationships.py`, `services/state_transition.py`, `services/state_engine.py`, `services/narrative_consistency.py`, `services/prompt_builder.py`; `apps/api/tests/test_player_relationship_evidence.py`, `test_state_engine.py`, `test_prompt_builder.py`; `apps/web/src/types.ts`. No real provider, actual user files, SQL migration, F4 or F11 work.
- Next single independent F3 slice: audit legacy inventory additions/removals for accepted source provenance and atomic grouping (including conflicting/invalid additions, removals, replay and unrelated accepted events); preserve explicitly supported compatible behavior without authorizing ungrounded writes. Follow with flags, remaining malformed stale runtime compatibility, complete typed transition outcomes and formal F3 exit evidence review. Do not assume all direct-effect atomicity is now solved. F3 remains open; no F4.

## F3-C inventory provenance and per-source atomicity — verified #147 (2026-12-01)

- Code PR [#147](https://github.com/dghhjii/Project-Eden/pull/147) merged at `b98398e0028236a5c2f478bcb2772776ecce418c`, base `753564f4daa6da85eb5988184c52189413399b36` (#146 handoff; exact post-merge CI 46596455022 all green), exact head `8152f9a309033dffce00e0a8d73635d01ab00884`. Compare 3 ahead / 0 behind, ten reviewed code/test/CI files, no review submissions or unresolved threads. Exact [PR CI 46598409509](https://github.com/dghhjii/Project-Eden/actions/runs/46598409509) and [post-merge main CI 46598637381](https://github.com/dghhjii/Project-Eden/actions/runs/46598637381) both completed with API/Web/Windows success: inventory 57, player relationship 36, narrative 47, revision 5, JEV 4, full API 807 passed / 1 warning. Branch metadata protected=false, rulesets empty; branch protection detail endpoint 403 (integration permission), no bypass.
- Regression-first [46597786781](https://github.com/dghhjii/Project-Eden/actions/runs/46597786781) reproduced ungrounded additions/removals, partial writes, duplicate quantities, capacity clipping and unconfirmed narrative (37 failed / 10 passed). Initial implementation [46598073140](https://github.com/dghhjii/Project-Eden/actions/runs/46598073140) API 797 passed / 1 warning, inventory 47, Web successful; final hardened head adds ten cases. Final full API count +50 relative to #146.
- Entry audit: StoryDirector StateDelta and compatibility facade converge on StateTransitionService for both APIs. The former independent legacy inventory add/remove loops were the direct writers; rule actions operate on generic attributes, group actions on group resource levels, JEV social proposals and deterministic fallback do not produce player inventory deltas, and legacy resource projection is read-only. No rule/social engine migration.
- Each inventory-bearing story event now declares exact `inventory_effects` (item ID, add/remove, quantity for add; full-stack remove). `InventoryAddition.source_event_id` and typed `InventoryRemoval` reference the current proposal alias, not historical/canonical guessed IDs. Old source-less addition objects and removal strings remain accepted only when uniquely bound to a matching structured current declaration; missing IDs retain the generated-ID convention if exactly declared. Completely unannotated old outputs have insufficient source evidence and are rejected, rather than inferred from prose. Reject duplicate/normalized/cross-kind aliases, ambiguous historical causes, invalid current revision or owner, unaccepted causes, absent/unknown/remote participants, wrong/missing location, conflicting item name, nonexistent removal, duplicate item within one group, overflow, and ambiguous coexistence with a rule action. Different valid groups settle independently; historical causal links may support a new accepted source, not authorize another inventory write directly.
- `services/inventory_transition.py` binds effects and calculates a detached candidate for each source event; source event and complete group commit together only after successful validation. Existing stacks can increase up to 99 and valid removal deletes the full stack; overflow rejects the group instead of clipping, and final capacity <=100 permits exchange at full capacity. Same item can settle across distinct valid events, but not twice in one event. Source event retains actual typed `InventoryEffectRecord` (owner, item, operation, name, before/after quantity); default empty on old saved events, bounded by existing event retention. `InventoryAcceptance` binds exact effect ordinal/content, source occurrence and final item snapshot including absence; both API paths reconcile final evidence after social simulation, discarding unconfirmed draft narration if an effect, source event or final item snapshot fails verification. Old saved inventory values preserved, additive WorldState v13 event field and Web optional type; SQLite v5 unchanged. Shared turn-level clock/movement cannot be attributed to a particular legacy inventory group; broader action-envelope atomicity, other direct effects, free-text semantic correctness and unlimited history are not certified. Versioned story prompt updated and stable prefix tested.
- Deterministic real state-transition and both actual API paths: no/mismatched/historical/rejected sources, stale facade, duplicate requests, invalid source aliases and causal conflicts, missing removal after staged addition, independent partial acceptance, stack and capacity boundaries, full-capacity exchange, sequential same-item effects, persisted acquisition then exchange/removal and reload, final event/inventory mismatches, legacy saved state and legacy resource projection. Temporary SQLite and fake providers only; no real model/provider, user files, schema version migrations, F4 or F11 work.
- Changed files: `.github/workflows/ci.yml`; `apps/api/app/schemas.py`, `services/inventory_transition.py`, `services/state_transition.py`, `services/narrative_consistency.py`, `services/prompt_builder.py`; `apps/api/tests/test_inventory_evidence.py`, `test_state_engine.py`, `test_prompt_builder.py`; `apps/web/src/types.ts`.
- Next single independent F3 slice: audit legacy world flags set/remove source provenance and action-level acceptance/atomicity, distinguish unrelated effects from an explicitly shared action, and preserve supported old formats/saved values without authorizing ungrounded writes. Then audit malformed stale RuntimeMetadata/WorldState projections, complete remaining typed outcome coverage and formal F3 exit evidence review. Do not enter F4 until every mandatory F3 exit criterion is rechecked. #48 historical draft and #136 F11 docs unchanged.

## F3-C world flag provenance and shared inventory/flag atomicity — verified #149 (2026-12-01)

- Code PR [#149](https://github.com/dghhjii/Project-Eden/pull/149) merged at `34ed1615e80925c8a0e5b5faec9ac1cd2e3fcdd8`, base `0bbe31f08ad065262bd9676a8bd99a0e02251920` (#148 documentation; post-merge CI 46599205388 all green), exact head `15f18aaccd712ef7eaa86f5e7ed3d21c50f84818`. Compare 3 ahead / 0 behind, twelve reviewed code/test/CI files, no review submissions or unresolved threads. Exact [PR CI 46600733140](https://github.com/dghhjii/Project-Eden/actions/runs/46600733140) and [post-merge main CI 46600984174](https://github.com/dghhjii/Project-Eden/actions/runs/46600984174) both completed API/Web/Windows success: world flag 53, inventory 57, relationship 36, narrative 47, revision 5, JEV 4, full API 860 passed / 1 warning. Branch metadata protected=false; rulesets empty; protection detail endpoint 403 (integration permission), no bypass.
- Regression-first [46600294693](https://github.com/dghhjii/Project-Eden/actions/runs/46600294693): 44 failed / 3 passed, including ungrounded writes and partial effects. Initial implementation [46600504206](https://github.com/dghhjii/Project-Eden/actions/runs/46600504206): flag 47 passed; full API 851 passed / 3 failed because lifecycle fake StoryDirector still proposed source-free flag writes. The mock now emits a valid event and matching flag declaration; existing transactional failure/retry/concurrency/restore assertions remain. Final hardening adds six cases for cross-effect missing declarations, implicit shared relationship conflict, sequential values and explicit removal from oversized old maps. Full API +53 relative to #148.
- Entry audit: both real APIs and compatibility facade converge on StateTransitionService. StoryDirector proposes legacy flags_set/remove; JEV/social proposals, fallback and current RulePackage engine do not produce independent flag writes. Replaced direct set/remove loops and removed silent end-of-turn eviction. WorldState remains authoritative; no new writer or migration.
- Source contract: a current story event proposal declares complete `flag_effects` with key, operation and exact normalized value (set only). `WorldFlagUpdate.source_event_id` and typed `WorldFlagRemoval` bind a current proposal alias; old set objects and remove strings are accepted only if uniquely matched to a structured current declaration. Require advancing revision, actual protagonist and location, actual presence/knowledge of declared participants, valid unambiguous accepted causal references and unique source identity. Reject unknown/unmatched/missing declarations, duplicate keys, conflicting operations, invalid keys, nonexistent removals, historical/ambiguous aliases and invalid sources. No new closed flag registry: new genre-neutral keys can be proposed if structurally bound to a valid story action; this is not free-text semantic proof.
- `services/flag_transition.py` prepares a detached flag candidate. For one source event with both inventory and flag declarations, the service validates both candidate groups before committing either, persists both actual effect lists on the accepted event, and issues exact typed receipts. Explicitly claimed but undeclared cross-effect writes cannot leave partial acceptance. Independent source events settle independently, including sequential updates to the same key in distinct events. Same-source flag/relationship mixtures are conservatively rejected (also ambiguous source-less relationships involving a declared participant) because the relationship legacy phase is not yet a shared atomic lifecycle; unrelated relationships remain legal. Shared rule action/legacy flag turns are rejected. This is not a general mixed-effect action executor.
- `WorldFlagEffectRecord` stores backend-settled key/operation and before/after values (None means absence, not empty string). `FlagAcceptance` binds exact effect ordinal/content and source occurrence; both API narrative reconciliation paths check retained source event and latest actual flag value/absence after simulation. Rejected/replaced/removed sources or mismatched final values discard unconfirmed draft narration. Old saved flags and old event records retain their values; additive default-empty flag_effects and optional Web projection. Capacity 200 enforced on new keys; existing oversized old maps are preserved and explicit removal can reduce size without eviction. WorldState v13 / SQLite v5 unchanged. No real provider, user files or F4/F11 work.
- Actual transition and both API paths covered with deterministic fake provider and temporary SQLite: valid set/remove, old format, absent/incorrect/duplicate declarations, wrong target/location, rejected and historical sources, same revision and request replay, source collision, shared inventory/flag success or either-side failure, independent accepted groups and dependent rejected cause, sequential empty-string/overwrite/remove, old oversized save preservation, full-capacity exchange, persisted set then remove/exchange and reload, replaced/removed final event and altered final flags. Versioned prompt v16 with stable prefix regression.
- Changed files: `.github/workflows/ci.yml`; `apps/api/app/schemas.py`, `services/flag_transition.py`, `services/inventory_transition.py`, `services/state_transition.py`, `services/narrative_consistency.py`, `services/prompt_builder.py`; `apps/api/tests/test_world_flag_evidence.py`, `test_state_engine.py`, `test_prompt_builder.py`, `test_f3_save_lifecycle.py`; `apps/web/src/types.ts`.
- Next single F3 slice: audit malformed/stale RuntimeMetadata and legacy WorldState compatibility projections against v5 authoritative runtime persistence, identifying actual reproducible read/write/recovery inconsistency. Preserve valid legacy data; no gratuitous SQLite/WorldState version changes, live providers or actual user saves. Then audit remaining typed outcome and mixed-effect acceptance gaps (including shared relationship/flag support versus explicit fail-closed restriction), and complete formal F3 exit review against every mandatory criterion. No F4 before review. #48 historical draft and #136 F11 docs unchanged.

## F3-E runtime authority and legacy projection hardening — verified #151 (2026-12-01)

- Code PR [#151](https://github.com/dghhjii/Project-Eden/pull/151) merged at `fc68ec41f203c2311549b237709c5fa4304fc891`, base `b6953297a03a95c101a665dfc64c8408cb0bb2e3` (#150 documentation; post-merge CI 46601533420 all green), exact head `5e347af773ce51decfc4677b3529a604971ed2c0`. Compare 4 ahead / 0 behind, eight reviewed code/test/CI files, no review submissions or unresolved threads. Exact [PR CI 46603978190](https://github.com/dghhjii/Project-Eden/actions/runs/46603978190) and [post-merge main CI 46604244920](https://github.com/dghhjii/Project-Eden/actions/runs/46604244920) both completed API/Web/Windows success: runtime/migration/lifecycle/restore 77, narrative 47, revision 5, JEV 4, relationship 36, inventory 57, flags 53, full API 896 passed / 1 warning. Branch metadata protected=false; rulesets empty; protection detail endpoint 403 (integration permission), no bypass.
- Regression-first [46603236036](https://github.com/dghhjii/Project-Eden/actions/runs/46603236036): 23 failed / 41 passed, reproducing malformed legacy projection validation before authority, metadata rewrite on projection repair, invalid/future/duplicate/nonfinite authority handling, stale commit and recovery failures. Initial fix [46603457265](https://github.com/dghhjii/Project-Eden/actions/runs/46603457265): storage 64 / full API 883 passed; continuation hardening [46603703843](https://github.com/dghhjii/Project-Eden/actions/runs/46603703843): storage 71 / full API 890 passed; final 77 / 896. Full API +36 relative to #150.
- Contract authority: master plan §0.7 and #130/#131, SQLite v5 `game_sessions.runtime_metadata_json` non-NULL is authoritative for usage/ledger/budget; only SQL NULL permits legacy import, never JSON null or incomplete data. `decode_runtime_snapshot` validates complete versioned non-NULL metadata before replacing exactly nine redundant legacy usage/budget fields; repairs absent, stale, malformed or nonfinite projection values without reserializing authoritative bytes, changing updated_at, or touching valid fictional facts. Reject invalid JSON text, unsupported versions and malformed non-runtime fields rather than invent a world snapshot. `get_session` keeps a SQLite write lock across read/repair and retains CAS; failed repair rolls back. Invalid persisted snapshots return HTTP 409 before routing.
- Authority parsing rejects duplicate JSON keys, invalid/nonfinite or out-of-float-range money, incomplete nested budget/ledger, unsupported versions and non-text SQLite payloads. Legacy import uses the existing typed adapter, preserving historical cumulative counters independently of bounded ledger. No repricing or reconstruction of historical totals. Restore validates the authority/projection boundary in the disposable backup before replacing the live database; preserves legacy NULL import on first load. A valid non-NULL authority can repair stale/malformed projection after restore; malformed authority, unsupported WorldState version, invalid structural non-runtime state, invalid legacy runtime fields or SQLite BLOB JSON payload is rejected without changing the live database/restore epoch. Restore remains a runtime/projection and structural check, not a general semantic validation of every fictional fact; legacy NULL backup rows retain v3/v4 schema-only restore compatibility for non-runtime content.
- Commit: saved API supplies the exact expected typed runtime snapshot captured at load; same-revision authority changes or disappearance into NULL are rejected. Under the final write lock, both typed and legacy candidates must prove bounded append continuity, current-turn added ledger entries, and exact cumulative cost/spend/unpriced counters from prior authority; tracking epoch cannot be rewritten. Valid budget policy refresh remains possible. If a direct legacy caller commits before first read, derive and validate prior runtime from the stored NULL-row projection, not candidate; import and turn commit are one transaction. Existing request idempotency, revision/restore-epoch guards and rollback remain. Historical fixture setup now explicitly imports historical counters rather than representing hundreds of old calls as one new turn; rollback fixture exercises a real incremental call. Added deterministic tests for 500-entry retention, stale/forged counters, same-revision conflicts, direct NULL import/rollback, malformed projection and corrupt restore. All test databases temporary, no actual user files or provider calls. SQLite v5 and WorldState v13 unchanged.
- Changed files: `.github/workflows/ci.yml`; `apps/api/app/compat/legacy_runtime.py`, `database.py`, `domain/runtime.py`, `main.py`, `repositories/sessions.py`; `apps/api/tests/test_f3_save_lifecycle.py`, `test_runtime_metadata_persistence.py`.
- Next single F3 code audit: complete typed transition outcome and mixed-effect acceptance boundaries. Start by tracing remaining legacy effects (including the explicit same-source relationship/flag fail-closed restriction) through the current accepted-source receipts, actual state transition, narrative and both API paths. Select a reproducible mandatory F3 gap and a minimal tested slice, without generalizing the entire executor, introducing F4 TurnCoordinator, or changing persistence versions. Recheck all F3 exit criteria afterward; no F4 before formal review. Historical #48 draft and #136 F11 docs unchanged.

## F3-C shared player relationship/inventory/flag action atomicity — verified #153 (2026-12-01)

- Code PR [#153](https://github.com/dghhjii/Project-Eden/pull/153) merged at `27e87b5030fb3932e9d09ceb1aedbeb2d8b534ff`, base `d62f15ca3afee726d091dfb1051c82a1e5344684` (#152 docs; main CI 46604845610 all green), exact head `acb8fce482b41df942cefa621a9f372077050adc`. Compare 2 ahead / 0 behind, four reviewed files, empty review submissions and unresolved threads; exact [PR CI 46606385546](https://github.com/dghhjii/Project-Eden/actions/runs/46606385546) and [post-merge main CI 46606685787](https://github.com/dghhjii/Project-Eden/actions/runs/46606685787) both API/Web/Windows success. API 937 passed / 2 skipped / 1 warning (+41 passes; skips are inapplicable inventory-only flag failure and flag-only inventory failure combinations). Focused mixed/flag 94 passed / 2 skipped; inventory 57, player relationship 36, narrative 47, revision 5, JEV ownership 4, runtime/persistence 77. Branch protected=false; rulesets empty; detail endpoint 403, no bypass.
- Regression-first [46606277068](https://github.com/dghhjii/Project-Eden/actions/runs/46606277068): 18 failed / 76 passed / 2 skipped on focused suite. Shared inventory/relationship action could partially settle; valid flag/relationship action was conservatively rejected. Fix binds relationship proposal ordinals to structured inventory/flag story source, explicit raw/canonical alias or uniquely declared legacy participant pair, before source acceptance. Stage detached relationship candidates and enforce distinct actual participant/knowledge, prior revision and unique target/evidence/capacity; stage inventory and flag candidates; commit event and all three effect families only if every claimed effect passes. Ambiguous legacy source fails closed. Mixed effects never run again in late relationship phase. Other independent accepted sources retain independent settlement. Mixed sources execute in accepted story-event order; other legacy relationship effects retain their post-event phase and list order. Narrative latest relationship state uses actual receipt emission order, not proposal ordinal order. Standalone new relationship capacity now guarded too. Prompt version v17.
- Test evidence: valid two/three-family, explicit/implicit/canonical source, duplicate/invalid targets, stale/duplicate prior record, capacity, ambiguous/historical source, mismatched declared item/flag, independent valid source after failure, clamping and receipt ordering. Temporary saved API fixture with mocked routing/director/social: successful all-effects, rejected all-effects, duplicate, stale candidate, insert failure rollback and same-request retry, rejected action then new-request retry, persisted state/ledger and API response equality. Actual provider usage incurred in a valid committed turn is retained even if fictional action rejected; failed persistence does not commit ledger. No real provider/save, SQLite v5 / WorldState v13 unchanged.
- Scope: candidate receipts are invocation-local, not a durable commit token. Saved API emits success only after append_turn transaction completes. Shared action grouping here covers player relationships linked to a structured inventory/flag story event, not every acceptance-after-event knowledge/goal/task/plan effect. Those effects may legitimately cite a historical source, so evidence citation alone does not imply same-action atomic group. No full F3 exit certificate.
- Changed files: `apps/api/app/services/state_transition.py`, `narrative_consistency.py`, `prompt_builder.py`, `apps/api/tests/test_world_flag_evidence.py`.
- Next independent F3 slice: audit typed accepted outcome and narrative coverage for remaining legacy post-event effects. Current code validates memory/goal/task source and state rules but does not emit their typed receipts to narrative reconciliation. Begin with a reproducible rejected or ambiguous effect whose narrative is incorrectly retained (e.g. task/goal or memory), bind actual accepted occurrence and final record, preserve legitimate historical evidence, test both APIs and persisted rollback/replay. Then audit NPC plan/action and any remaining required effects, recheck all formal F3 criteria. No F4 coordinator or schema migration, historical #48 and F11 #136 unchanged.

## F3-F NPC memory, goal and task accepted outcomes — verified #155 (2026-12-01)

- Code PR [#155](https://github.com/dghhjii/Project-Eden/pull/155) merged at `5fbabea124ea3300ca6b2c2cb8e192079a1543dd`, base `576ee164a5ff0e7a86f81b2ab293639bdb0fcfc1` (#154 docs; exact [post-merge main CI 46607964683](https://github.com/dghhjii/Project-Eden/actions/runs/46607964683) all green), exact head `1bf37fcb86f35ce3de3c794e7dce6528ef19de71`. Compare 3 ahead / 0 behind, four reviewed files, empty reviews/threads; exact [PR CI 46608856797](https://github.com/dghhjii/Project-Eden/actions/runs/46608856797) and [post-merge main CI 46609139819](https://github.com/dghhjii/Project-Eden/actions/runs/46609139819) completed API/Web/Windows success. API 967 passed / 2 skipped / 1 warning (+30 passes); new post-event suite 30 passed. Narrative 47, revision 5, JEV ownership 4, relationship 36, inventory 57, mixed/flag 94 passed / 2 skipped, runtime/persistence 77. Branch protected=false; rulesets empty; protection detail 403, no bypass.
- Regression-first [46608305528](https://github.com/dghhjii/Project-Eden/actions/runs/46608305528): 19 failed / 939 passed / 2 skipped on full API; reproduced rejected or ambiguous memory/goal/task effects presented as successful narrative and alias collision with rejected occurrence or historical event. First fix [46608444251](https://github.com/dghhjii/Project-Eden/actions/runs/46608444251) API 958 passed, focused 21; final hardening 30 / 967. Source lookup now rejects conflicting raw/canonical aliases, including duplicate and normalized canonical IDs, cross-kind collisions and historical shadowing, before applying these three effect families. Valid historical and current evidence remain eligible, with existing knowledge/time checks preserved. Duplicate prior goal/task record or future record revision fails closed. No gratuitous event or storage version migration.
- `PostEventAcceptance` is an immutable invocation-local receipt emitted at the actual memory insertion, goal mutation or task insertion/update, with kind, exact proposal ordinal and JSON, source ID and JSON, stable record key and resulting record JSON. Retained historical sources are allowed for these receipts, not for new-event/action receipts. Both real API paths already pass the exact receipts and original accepted event set to final narrative reconciliation after background social transition. Final guard checks exact occurrence, eligible retained source and actual unique final record, using last accepted receipt for sequential updates to the same key. Missing, duplicated, rejected, replaced or altered evidence/record causes deterministic safe narrative rather than retaining unsupported model draft; independent valid effects remain settled. This is not a durable commit token or a proof of arbitrary prose semantics.
- Tests use deterministic mock route/director/social and temporary SQLite only: valid historical/current/canonical evidence, rejected/private/future/ambiguous evidence, partial goal/task acceptance, duplicate memory, changed final record/source, sequential updates, stale/duplicate goal/task records, both APIs, rollback after SQL insert failure, same-request retry and rejection followed by new request, request replay, persisted state and runtime metadata equality. Saved narrative/ledger only returned after commit. No real provider, personal save, schema change or F4 work.
- Changed files: `.github/workflows/ci.yml`, `apps/api/app/services/state_transition.py`, `narrative_consistency.py`, `apps/api/tests/test_post_event_outcomes.py`.
- Remaining F3 gap: plan creation/status and NPC plan action proposals still lack equivalent outcome coverage in the final narrative guard. Source lookup for plans/action is separate and plan creation inspects proposed goal status before goal settlement; verify actual accepted behavior, particularly whether rejected goal intent incorrectly blocks valid plan creation or a rejected action/plan yields success narration. Select a narrow regression-first slice using existing plan/action facade and legal historical evidence; avoid phase reordering or general F4 coordinator. Audit NPC-NPC relationship, exploration/time and other required evidence boundaries afterward; formally recheck every F3 acceptance condition before exit. #48 historical draft and #136 F11 docs unchanged.

### CI infrastructure handoff — verified #157 (2026-12-01)

Original #156 exact head `61db5c95c27ca0a55b5678c8a4453c1cc8060d08`, [CI 46609570655](https://github.com/dghhjii/Project-Eden/actions/runs/46609570655) attempts 1/2: API success, Web/Windows failed on npm install with Rollup 4.69.2 tarball HTTP 404. No tracked npm lockfile. Independent [#157](https://github.com/dghhjii/Project-Eden/pull/157) changes only `apps/web/package.json` to pin Vite's indirect Rollup to published 4.69.0 via scoped override; other dependency ranges and CI gates unchanged. Exact head `379d614840b72a0a5d70ac81f8fb79b78121a14d`, compare 1 ahead / 0 behind, reviewed one-file diff, empty reviews/threads. [PR CI 46610154784](https://github.com/dghhjii/Project-Eden/actions/runs/46610154784) and [main CI 46610429198](https://github.com/dghhjii/Project-Eden/actions/runs/46610429198) all API/Web/Windows success. New main baseline `94d11b686a2feb12dda5b14cd597bf2f63a10c42` contains #155 unchanged. #156 includes this baseline as second parent, no force-push, docs-only relative diff. Scoped pin resolves observed download failure, not a complete lockfile/reproducibility policy. Next NPC plan/status/action outcomes; no F4, real provider or user saves.


### F5 整体退出候选

[五项验收矩阵](F5_ACCEPTANCE_MATRIX.md)；以精确 PR/main CI 和正式评论作为退出凭据。未通过前禁止启动 F6。


### F6 心理行为引擎

重整 [#173](https://github.com/dghhjii/Project-Eden/pull/173) 为 [当前 F6 执行方案](F6_PSYCHOLOGICAL_BEHAVIOR_ENGINE_PLAN.md)。现有受控行为复用，首次实现仅人工可选偏好、本地选择已接受计划步骤、既有 F4 调度和 F3 接纳闭环。后续按该方案补齐 F6 有限验收。F6 退出后 F7 #176 → F8 #170 设计复审；两者本轮不动。


## 7. F7 — Emergent Narrative Director (formally accepted)

- **Accepted finite slices:** PR #241's four-NPC 2×2×2 E11 matrix; PR #243 goal-termination / pre-authorized opportunity lifecycle; PR #245 goal-thread progress/milestones/branch predicates; PR #248 terminal-goal branch-choice prompt/F3; PR #250 independent-goal evidence integrity; PR #252 director-only read-only thread relations; PR #253 durable local thread lifecycle and Merge/Split lineage. These are bounded acceptances, not F7 exit.
- **Current implementation:** the primary director receives bounded derived goal-thread context and director-only persistent thread identity/lineage. F3 is the sole authority for accepted goal, plan, task, opportunity, travel-arrival and durable-thread settlement. Persistent leaf state takes precedence over the bounded temporary projection; actor/NPC knowledge is unchanged.
- **Evidence boundary:** generic event/cause graph and `recent_event_semantics` stay within the eight-event prompt window. Exact opportunity lifecycle references remain limited to validated current `WorldState.events` retention (max 200); no history fetch, generic recent-event expansion or automatic NPC disclosure. Durable thread IDs/lineage survive event pruning, but pruned evidence details must not be replayed or inferred.
- **Formal exit:** all applicable E01–E11 obligations are covered by the [F7 acceptance matrix](F7_ACCEPTANCE_MATRIX.md). #258 functional closure accepted; #260 formal record merged and independent main CI passed. See [final acceptance](https://github.com/dghhjii/Project-Eden/pull/260#issuecomment-7350759788).
- **Next phase:** URE, current candidate #259; not accepted until its own exact gates.
- **E11 reconciliation:** #241 already satisfies the §10 finite 3–5 NPC matrix. Its exact test file is included in the F7 focused suite and was rerun under #253 main CI (600 F7 tests passed). No E11-specific criterion remains uncovered in the stated finite scope; arbitrary multi-NPC allocation is not a §10 requirement and must not be invented. See [#241 original acceptance](https://github.com/dghhjii/Project-Eden/pull/241#issuecomment-7336545231) and [post-#253 E11 re-audit](https://github.com/dghhjii/Project-Eden/pull/241#issuecomment-7346899552).
- **Historical formal acceptance sequence (execution clarified by master plan §0.12):** F7 → URE 1.0 → NPL 1.0 → F8 (formally accepted) → URE 2.0 and NPL 2.0 both formally accepted → F9 → F11 → F10 last. Dependency-ready independent slices may proceed concurrently; historical proposals remain independent. See current master plan, PROJECT_STATUS and the live coordination register.

## 7.1 URE — Universal Resolution Engine (formal finite exit)

URE-01→04 [formal finite exit](https://github.com/dghhjii/Project-Eden/pull/264#issuecomment-7359226118); detailed evidence in PROJECT_STATUS and URE plan.

Current scope: [adopted execution plan](UNIVERSAL_RESOLUTION_ENGINE_PLAN.md), derived from exact #240 proposal. URE-01 Check; URE-02 Progress and Production; URE-03 bounded fictional Contest; URE-04 composition, existing Allocation/Transition integration and phase acceptance. Reuse actual F2/F3 consumers, local synthetic/fake only, exact PR/branch/main gates. No new authority or migrations without separate review.

## 8. NPL — Narrative Primitive Library / Narrative DSL (formal finite exit)

- [Formal NPL-01–04 exit #265](https://github.com/dghhjii/Project-Eden/pull/265#issuecomment-7360320165); exact evidence in PROJECT_STATUS and [NPL finite execution plan](NARRATIVE_PRIMITIVE_LIBRARY_PLAN.md). V4 debit and V5 typed guarded composition within finite accepted scope; not a general script system.
- F8 unlocked only after #265 independent main CI and formal record.

## 8.1 F8 — player-facing integration (formal finite exit)

- [#266 formal exit](https://github.com/dghhjii/Project-Eden/pull/266#issuecomment-7364637799), main `4c58e3c7846aeaeafbbcbe261a5536d0b8475d9e`; complete INTENT-01A/B/C and actual browser/API product-flow matrix under [F8 execution plan](F8_PLAYER_INTEGRATION_PLAN.md). Exact Ready/independent main evidence in PROJECT_STATUS.
- Historical next step at the time of this snapshot: post-F8 architecture registration #267 (now formally accepted). Current execution follows master plan §0.12: URE 2.0 U01–U12 and NPL 2.0 N01–N15 independent Ready slices may proceed concurrently under their complete functional matrices; actual URE-dependent consumers require corresponding real frozen producer contracts, and N14/N15 full joint integration/exit requires formal URE2 exit. F9 formal entry stays locked until both formally exit. No live game provider before F10.


### F7-E03 已验收批次 #252：导演专用线程关系消费者

- 只从当前 bounded StoryGraph 中的 owner-qualified goal evidence 派生 shared occurrence 与 direct recorded-cause fork；要求相关事件及因果边对两目标 owner 共同知晓。
- 空关系列表不是独立性/分叉证明；不做文本、人物、地点或传递路径推断。
- 关系只进入 primary director prompt，不进入 NPC actor evidence、WorldState 或 API response；不等于线程合并/分裂、闭合或全局结局。
- 详细边界见 F7 执行方案 §54，验收结论见 [#252 正式记录](https://github.com/dghhjii/Project-Eden/pull/252#issuecomment-7341733297)。该批次只交付只读关系投影，不承担持久线程状态。

### F7-E03 已验收批次 #253：持久线程生命周期与 Merge/Split 谱系

- WorldState v14 持久保存稳定 owner-qualified 线程根、Merge/Split 父子身份和局部终态；v13→v14 仅做 additive JSON migration，SQLite schema v6 不变。
- F3 是唯一线程写入入口；当前接受的共同知晓 shared occurrence 才能 Merge，精确持久父节点的共同知晓直接因果分叉才可 Split。终态不可复活，谱系边互惠且无环，重复 reconciliation 幂等。
- 局部终态在线程关联计划、任务、开放机会或 in-flight travel 时保持 resolving；放弃计划不取消已开始旅行，必须等 F3 后端接受抵达才可闭合。导演只读持久叶节点，且其状态优先于临时图。
- 精确 PR / branch / main CI 与 merge SHA 见 [PROJECT_STATUS](PROJECT_STATUS.md) 和 [#253 formal acceptance](https://github.com/dghhjii/Project-Eden/pull/253#issuecomment-7346754666)。此批次不实现 global ending，不代表 F7 退出。



### E11 3–5 NPC requirement reconciliation

The PR #241 four-NPC 2×2×2 synthetic matrix satisfies the finite §10 E11 obligations: distinct goals/profiles, cooperation and capacity-one competition, two accepted action types, existing opportunity lifecycle, refusal/player-first/NPC claim/expiry/no-action, actor knowledge isolation, saved/ephemeral API, reload, duplicate 409 and temporary SQLite rollback/retry. The matrix was rerun in #253 main CI's 600-pass F7 suite after WorldState v14 durable threads landed. No specific E11-row criterion remains uncovered; arbitrary multi-NPC allocation is not required. Mark the finite E11 matrix accepted, reuse #241 evidence, and do not duplicate it. Historical E11-only finding; subsequent #257/#258 closed remaining finite F7 obligations. See the formal exit matrix.


## 2026-12-06 — N07 finite LOCAL_ACCEPTED (final local report)

Exact tested SHA `c80a3c55af95a3e1ba9c9aea369fe2835ced0023`: user-forwarded final OpenCode Windows report `work/eden-n07-recheck-c80a3c5.md`, no additional failures or issues requiring repair. All three batches actually rerun at this same SHA: N07 52 passed, N06/legacy narrative 102 passed, entity/N03–N05 66 passed (220 distinct test instances total); two targeted repaired cases 2 passed, included in 52, not counted twice. The real item introduce/state_change/depart and active/expired constraint transitions drove expected branch changes; both targeted mutation probes caused their corresponding tests to fail. Compared to c7d0e5f, only the N07 test and four documents changed, no production changes. **LOCAL_ACCEPTED for finite N07 condition evaluation and read-only previews**; no full backend, frontend, Windows end-to-end, live providers, real saves, cross-turn or composition execution coverage. Other condition families were not individually audited for assertion strength. Evidence is user-forwarded; developer chat did not open local report directly. No main merge or Actions. N08 is the next serial feature, from the accepted successor tree; preserve this tested SHA and its production tree.


### 2026-12-06 — N08 integrated implementation checkpoint
- N07 finite LOCAL_ACCEPTED: exact tested SHA c80a3c55af95a3e1ba9c9aea369fe2835ced0023; 220 unique passes at that SHA; report and limitations in N07 execution record. Documentation successor ddd219218cc35aae74d9a23709e5c9702414dc4f.
- Current serial feature: N08, branch feature/npl2-n08-composition-execution-20261206, code/test checkpoint 9374704c04e0dac7a06ba33d90d3138a4b724c83. Actual F2/F3 owner composition integrated in the shared Saved/Ephemeral coordinator. See [N08 execution record](./NPL_2_N08_EXECUTION.md) for implementation, limitations and selective Windows matrix.
- IN_PROGRESS / NOT LOCAL_ACCEPTED. Temporal boundaries are not persisted cross-turn execution; player-authorized transfer within a composite is still unresolved. No local execution by the development chat; OpenCode checkpoint evidence pending. No N09 advancement, no Actions acceptance, no full suite by default.


### 2026-12-06 — N08 finite-stage candidate replaces incomplete checkpoint
- N08 same-stage implementation candidate frozen for targeted local acceptance. Code/test SHA `f44d031cd32a32002196bd8a1722cb39db942d12` (descendant of `0bccca3730c24c6c0cd8bd9426628f3e2d55f5e0`); branch `feature/npl2-n08-composition-execution-20261206`. Player-authorized resource transfer now follows actual F8 fixed-target selection, F2 conservation, F3 canonical time-bearing receipt and atomic subsequent graph. Standalone model/legacy transfer for reserved entry is rejected. Required late failure rejects the entire turn before dispatch; exact receipts and player-scoped presentation retained.
- N09 owns persisted execution cursor/lifecycle; N10 owns cross-turn delay/repeat scheduling/resume. No claim of these in N08. Existing one-player-action entry and conservative parallel conflicts remain explicit boundaries. No N09 advancement; NOT LOCAL_ACCEPTED pending OpenCode evidence. See NPL_2_N08_EXECUTION.md for scope and selective five-group local matrix. No Actions acceptance, no default full suite.
