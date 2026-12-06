## 2026-12-07 — NPL 2.0 formal exit and F9 entry

**NPL2 FORMAL_ACCEPTED** under the user's 2026-12-07 approval to use GitHub CI for complete-feature acceptance. Exact tested SHA: `f5f666c459eb55dab4bac35d00644d0c77e5722d`, [CI run 47716436021](https://github.com/dghhjii/Project-Eden/actions/runs/47716436021), all three jobs successful: API full suite **4908 passed / 0 failed / 3 skipped** in 950.20s, Web typecheck/tests/browser/build PASS, Windows launcher/SQLite save/backup/restore/restart PASS. Previous run 47713918658 failed 37 CancelledError cases; the two-test-file environment isolation repair was verified by the succeeding full suite. N15-15 is included in the passing full suite; do not claim an additional Windows-local N15-15 test run. Existing N15-01–14 bounded local evidence and performance/long-run/cross-genre evidence remain recorded. Three full-suite skips are reported, not silently counted as passes. URE2 U12 prior finite formal exit: `411bfd3e3d397831febce97ab1c7ed2d14d90e5e` (user-forwarded Windows acceptance). No main merge or live provider validation is claimed.

**F9 entry authorized and unblocked.** F9 branch `feature/f9-cross-genre-stability-20261207` inherits the exact accepted NPL2 code baseline. Scope per PROJECT_MASTER_PLAN.md: at least five distinct genre worlds; 10–20+ consecutive turns each; success/failure/blocked/free-input/interaction/task/branch scenarios; save migration/backup/recovery; event/knowledge/relationship/resource/time invariants; performance/state growth/repeated actions. Reuse existing evidence where it actually proves requirements. Implement outstanding cross-genre product stability as one complete feature, run only necessary targeted checks during development, and perform one unified acceptance after completion. No new intermediate formal gates. F11 then F10 remain the required sequence. Fake/mock ports and disposable databases only. The following older work records are historical, not current blockers.

## NPL2-N15-12 — cross-genre Saved Turn rollback/retry/replay

- Feature ID: NPL2-N15-12. Started: 2026-12-07.
- Branch: `feature/npl2-n15-12-cross-genre-saved-rollback-20261207`.
- Base SHA: N15-11 LOCAL_ACCEPTED `7398df1771aa67b3fe2bc9021926d93495ad9612`.
- Code/test checkpoint SHA: `382b7803b0afbdf5c706ea4f1a2d0eef47122092`; subsequent commits in this branch are documentation-only. Pre-handoff branch HEAD: `4e87d1a21c70190700e99397acbacf660c790c74`.
- Changed files: new `apps/api/tests/test_npl2_n15_12_cross_genre_saved_rollback.py`; `docs/NPL_2_N15_EXECUTION.md`; `docs/PROJECT_STATUS.md`; `ACTIVE_WORK.md`. Production code unchanged; no uncommitted or unpushed local state is asserted by ChatGPT.
- Implemented evidence target: five distinct reviewed genre worlds traverse the actual N03/N04/N05 consumers through N13 → N08 and the Saved Turn HTTP route. A forced SQLite insert failure must preserve the persisted WorldState/history/turn count/runtime metadata; the exact request retry must commit each owner receipt once; replay must return 409 without duplicate effects.
- Acceptance commands from `apps/api`, sequentially:
  1. `python -m pytest -q tests/test_npl2_n15_12_cross_genre_saved_rollback.py`
  2. `python -m pytest -q tests/test_npl2_n15_09_ancient_world_integration.py tests/test_npl2_n15_10_remaining_genres_integration.py tests/test_npl2_n15_06_recipe_cache_http.py`
  3. `python -m pytest -q tests/test_npl2_n08_composition.py tests/test_npl2_n09_lifecycle.py tests/test_npl2_n10_scheduler.py tests/test_session_turn_atomicity.py`
- Tests executed by ChatGPT in a local Windows worktree: none. Exact-SHA Windows acceptance is pending; do not mark LOCAL_ACCEPTED.
- Next action: OpenCode synchronizes the final branch HEAD into a detached isolated worktree, runs only the three commands above, and returns exact HEAD, pass/fail/skip/xfail counts, exit codes, elapsed times and logs. No full backend suite, GitHub Actions, live provider or real player save.

## NPL2-N15-11 — cross-genre N13 recipe authority boundaries LOCAL_ACCEPTED

- Exact SHA: `7398df1771aa67b3fe2bc9021926d93495ad9612`; branch: `feature/npl2-n15-11-cross-genre-recipe-authority-20261207`.
- User-forwarded OpenCode Windows evidence: 40 authority cases + 74 N13/N15-05 regressions + 167 N06/N07/N08/N15-09/N15-10 regressions = **281 passed / 0 failed**.
- Production code unchanged. Five distinct reviewed genres × Saved/Ephemeral scopes; forged capability/write-set/edge proposals refused without cache/world mutation; valid bindings invalidated by changed snapshot or reviewed dependency.

## NPL2-N15-10 — remaining four genres full-stack integration LOCAL_ACCEPTED (2026-12-07)

- Exact SHA: `ca74f08042c97efff83ee812e31889b59a75a155`; branch: `feature/npl2-n15-10-remaining-genres-full-stack-20261207`.
- User-forwarded OpenCode evidence: 4 focused + 36 recipe/URE/cross-genre regressions + 148 N08/N09/N10/N03/N04/N05/atomicity regressions = **188 passed / 0 failed**.
- Four distinct wuxia, cultivation, modern workplace and science-fiction worlds each traversed N02 grant, actual URE2 Saved/Ephemeral multi-input/multi-output production, exact-event N04 task, N03/N04/N05 consumers and N08/N11/N12/N13 HTTP recipe path. Production code unchanged.

### N15-06 verified recipe cache HTTP — LOCAL_ACCEPTED

Exact SHA `d8c28f40a66db073eab45ebe03c27ec5c16d4096`, branch `feature/npl2-n15-06-recipe-cache-http-20261207`. User-forwarded Windows evidence: **161 passed / 0 failed** across the focused cache HTTP test and N13/N14/N08/URE consumer regressions. Production code unchanged.

### N15-08 five-genre 365-day equivalent-time partition closure — LOCAL_ACCEPTED

Exact SHA `dc8ac5f10a490aaa2e0dd4a79588e4c848f7ea4f`, branch `feature/npl2-n15-08-full-horizon-partition-20261207`. User-forwarded Windows evidence: five-genre 365-day partition suite 5 passed plus long-run/URE/N02/N04/atomicity regression 26 passed; **31 passed / 0 failed / 0 skipped**. All five distinct reviewed worlds matched at 7/30/365-day checkpoints under 360-minute and 720-minute partitions. Production code unchanged.

## NPL2-N15-09 — ancient-world integration LOCAL_ACCEPTED (2026-12-07)

- Exact SHA: `3fedc8ea1d0942996d0dbb0e635fec386765cacd`; branch: `feature/npl2-n15-09-ancient-world-minimal-20261207`.
- User-forwarded OpenCode Windows result: 1 focused ancient-world integration pass + 107 cross-module regressions = **108 passed / 0 failed**. One test file changed (+21/-1); production code unchanged.
- Sealed scope: ancient N02 grant, actual URE2 multi-input/multi-output Saved/Ephemeral settlement, exact-event N04 task, N03/N04/N05 accepted-event consumers, N08/N11/N12/N13 HTTP recipe, cooldown, cache/usage and persistence. N15-10 expands the same proof to four other genres.

## NPL2-N15-08 — five-genre 365-day equivalent-time partition closure (2026-12-07)

- Branch: `feature/npl2-n15-08-full-horizon-partition-20261207`; base: exact N15-07 accepted SHA `f7f1ca481e3912d7fcc35c1d2a18639ca3611e2f`.
- Changed files: `apps/api/tests/test_npl2_n15_cross_genre.py` and the three status/execution handoff documents. Production code unchanged; accepted N15-03 long-run test unchanged.
- Each of the five N15-01 reviewed ancient/wuxia/cultivation/modern/science-fiction N02 → URE2 → N04 workflows advances its actual post-production WorldState for 365 days under both two 720-minute and four 360-minute daily partitions.
- At 7/30/365-day checkpoints, compare the complete semantic state. First assert schedule-event accepting turns from absolute event time and partition size; first assert schedule-memory turn and generated ID against the source event. Then normalize only partition-derived top-level/event/memory turn ordinals and schedule-memory IDs to stable source-event/witness identity. Event IDs, timestamps, summaries, visibility, causal references, memory content/source/importance and all unrelated fields remain exact. Event and memory ordering is canonicalized by semantic keys.
- OpenCode is read-only. From `apps/api`, run sequentially:
  1. `python -m pytest -q tests/test_npl2_n15_cross_genre.py`
  2. `python -m pytest -q tests/test_npl2_n15_long_run.py tests/test_npl2_n14_ure_bridge.py tests/test_npl2_n02_consumers.py tests/test_npl2_n04_environment_task.py tests/test_session_turn_atomicity.py`
- Require zero failures/errors/skips/xfails on the exact frozen HEAD. No full backend suite, Actions, live provider or real player save. N15-08 remains NOT LOCAL_ACCEPTED pending Windows evidence.

# Project Eden — ACTIVE WORK




## Historical N15-04 bounded performance — LOCAL_ACCEPTED (2026-12-07)

- Branch: `feature/npl2-n15-04-fix-sibling-receipts-20261207`; repair parent: `f0c299397ac28b3818d16321c8e5f4ad5a6f6b73`; N15-03 baseline: `9546bbe737ad7f72dc11c911f81295c6a6d48c54` (LOCAL_ACCEPTED). Current `main` is divergent; do not rebase or overwrite the sealed N15-03 branch.
- Scope: preserve all six measured bounds: 8 reviewed programs, 8 due processes per turn, one process per F7 thread per turn, 10,080-minute Delay, Repeat maximum 8, and 64 completed-stage keys. No threshold or expected receipt count was relaxed.
- `f0c2993` fixed the 8-root maximum-load path, but its fresh local run exposed two regressions: the direct Delay fixture attempted N08 in the same F3 turn as its N05 accept receipt; and the generic N05 due queue fired the second sibling's schedule after N10 had deferred that process under the one-attempt-per-F7-thread rule.
- Current repair: the direct fixture advances through a real accepted F3 turn before N08 activation. In `turn_coordinator.py`, the generic N05 queue excludes FIRE proposals whose exact scheduling capability is still owned by an active N10 wait cursor. N10 patches that complete a cursor in the current turn are excluded from this reservation set; a deferred sibling remains pending until its own N10 continuation. The sibling test checks the intermediate pending/active state and verifies each process stores its own exact FIRE receipt ID.
- Files changed: `apps/api/app/services/turn_coordinator.py`; `apps/api/tests/test_npl2_n15_performance.py`; `ACTIVE_WORK.md`; `docs/NPL_2_N15_EXECUTION.md`; `docs/PROJECT_STATUS.md`; `docs/ROADMAP.md`.
- Fixed thresholds: compile ≤5 s; real N08/N09 start turn ≤30 s; real N10 due turn ≤30 s and ≥0.25 due processes/s; combined ≤60 s; traced Python peak ≤128 MiB; Windows process peak working set ≤768 MiB. Fake primary calls 2/3 in the two cases; Fake JEV/social-simulation calls are recorded in metrics; live provider calls 0.
- OpenCode is read-only: run the documented N15-04, N15-03 and N14 regression commands at the exact frozen SHA; capture the JSON metrics line, process working set, OS/CPU/RAM/Python, exact HEAD, exit codes, counts and logs. No full backend suite or Actions gate.
- **LOCAL_ACCEPTED** at exact SHA `2f803a227d17ba24c9156518fe439c1e467f83c8`: Windows evidence recorded in `docs/NPL_2_N15_EXECUTION.md` (191 passed / 0 failed; 8 due processes completed, 0.568 processes/s, 20.97s end-to-end, 7.4 MiB traced peak, zero live provider calls). This does not establish NPL2 formal exit; F9 remains blocked.

## Historical handoff — N14-05 cross-turn integration

N14-04 LOCAL_ACCEPTED at exact SHA `881ca31f8962d1ee3dcb87725348cb36e1dd46c7`: user-forwarded OpenCode Windows detached-worktree report, 208 + 45 + 2 + 1 = 256 passed / 0 failed / 0 skipped / 0 xfail; all four commands exit 0 (166.33s, 25.30s, 2.28s, 12.49s).

N14-05 reuses the existing historical-court integration tests from exact SHA `e1b626482a62e8213c72c817df5ccdd55ab136af` without changing their assertions. N03 private rumor and scoped information transmission, N04 task, N05 schedule, N08 atomic composition, N09 persisted program, N10 Delay/resume, Saved/Ephemeral parity, F7 thread, SQLite reload and replay rejection; negative missing task source must leave the atomic group uncommitted. N11–N13 and URE contest/progress/evolution remain open.

Branch: `feature/npl2-n14-05-cross-turn-integration-20261206`; parent: `881ca31f8962d1ee3dcb87725348cb36e1dd46c7`. Original N15-02 branch preserved. Production unchanged. From apps/api, sequentially:

```powershell
python -m pytest -q tests/test_npl2_n15_historical_court.py
python -m pytest -q tests/test_npl2_entity_lifecycle.py tests/test_npl2_n03_social_information.py tests/test_npl2_n04_environment_task.py tests/test_npl2_n05_constraints_scheduling.py tests/test_npl2_n08_composition.py tests/test_npl2_n09_lifecycle.py tests/test_npl2_n10_scheduler.py tests/test_story_threads.py
```

Focused file: 2 tests; both commands must exit 0 with zero failures/skips/xfails. OpenCode read-only, exact frozen HEAD, fake providers and temporary SQLite only. No Actions or full suite. No N14/NPL2 formal exit.


## Current NPL2-N14-04 handoff — external pair/grant + URE2/U10 legacy closure (2026-12-06)

- **Feature:** N14-04 regression closure. Branch `feature/npl2-n14-04-regression-closure-20261206`; base and accepted code/test checkpoint `92df0f87cfd1f0b06c5cf9e2af0e0b49cce068c6`. Do not rebase onto divergent main or modify accepted branches.
- **Baseline evidence (user-reported OpenCode, exact SHA above):** backend full `pytest tests` 4781 passed / 0 failed / 3 skipped; frontend `npm run test:product-flow` 1 passed / 0 failed; mixed-pool cross-genre regression 12 passed / 0 failed. N14-01/02/03 and N15-01 are preserved; this does not declare N14/NPL2 formal exit.
- **Gap 1 — external composer/pair/grant:** F3 stamps the N12 Director intervention cooldown after resource/event writes. Read-side `reconcile_director_grant` and `reconcile_director_pair` previously rebuilt the candidate without those policy-owned fields, so exact full-state reconciliation rejected legitimate accepted grants/pairs. The accepted baseline fix is in `apps/api/app/services/narrative_consistency.py` (commit `a62fd0969ea120d35a0638521f263f7f0d389e7b`): call `record_director_intervention(expected)` before the unchanged full snapshot equality check. No acceptance guard is weakened.
- **Gap 1 proof:** actual Saved/Ephemeral pair selection, grant and ordinary consumer, visible choice/evidence, rollback/retry/backup restore, 59/60-minute cooldown, real expiry/deadline and mechanism dedup/equivalence are covered by `test_external_composer.py`, `test_external_pair.py`, `test_external_resource_grant.py`, `test_director_opportunities.py`, `test_opportunity_mechanism_dedup.py`, and shared-opportunity expiry/presentation tests.
- **Gap 2 — URE2/U10 historical restore/audit:** WorldState v18/v19/v20 introduced NPL program instances, event relations and Director intervention/cooldown fields. The archived-snapshot ownership map lacked those fields. The accepted baseline fix is in `apps/api/app/services/legacy_state_view.py` (commit `fb6e29e1f950fee76f3d1cc7451d49ac2c9d0cbb`): register each field at its actual introduction version. Historical restore keeps the declared original schema and exact owned-field canonicalization; future/self-claimed fields and missing owned fields remain refused.
- **Gap 2 proof:** genuine SQLite v8 / WorldState v16 contest and graded audit histories open and replay unchanged; backup export/restore and a subsequent ordinary turn are tested; corrupt/future backups fail closed; v16 snapshots cannot self-claim v17-v20 fields; v17 composition checkpoints survive migration while current WorldState advances to v20. Tests: `test_ure2_u10_legacy_history_restore.py`, `test_ure2_u10_composition_audit_storage.py`, `test_ure2_u10_repair_closures.py`, `test_ure2_u10_proof_cache_security.py`, `test_ure2_u10_chat_continuation.py`.
- **New code changes in this N14-04 handoff branch:** documentation only. Both production fixes and focused regression coverage already exist in accepted base `92df0f87cfd1f0b06c5cf9e2af0e0b49cce068c6`; do not duplicate/rewrite them.
- **Local acceptance:** OpenCode read-only, one detached Windows worktree at final branch HEAD; synthetic fixtures, Fake completion/JEV, temporary SQLite. From `apps/api`, run sequentially:
  ```powershell
  python -m pytest -q tests/test_external_composer.py tests/test_external_pair.py tests/test_external_resource_grant.py tests/test_director_opportunities.py tests/test_opportunity_mechanism_dedup.py tests/test_shared_opportunity_expiry.py tests/test_shared_opportunity_presentation.py
  python -m pytest -q tests/test_ure2_u10_legacy_history_restore.py tests/test_ure2_u10_composition_audit_storage.py tests/test_ure2_u10_repair_closures.py tests/test_ure2_u10_proof_cache_security.py tests/test_ure2_u10_chat_continuation.py tests/test_ure2_u10_composition_complete.py
  python -m pytest -q tests/test_npl2_n14_full_integration.py tests/test_npl2_n14_ure_bridge.py
  ```
  Then from `apps/web`: `npm run test:n14-browser`.
- **Pass criteria:** every command exits 0; record exact HEAD, actual pass/fail/skip/xfail counts, elapsed time and log paths. Do not rerun the default backend full suite: it passed at the exact parent SHA; no GitHub Actions, live provider, paid call or real player save. Any targeted failure returns to this same chat for a scoped repair on this branch.
- **Historical disposition:** N14-04 LOCAL_ACCEPTED at exact SHA `881ca31f8962d1ee3dcb87725348cb36e1dd46c7`: user-forwarded OpenCode Windows detached-worktree report, 208 + 45 + 2 + 1 = 256 passed / 0 failed / 0 skipped / 0 xfail; all four commands exit 0 (166.33s, 25.30s, 2.28s, 12.49s). N14/NPL2 phase exit and F9 remain blocked by the wider required matrix.

## Historical NPL2 handoff — N11/N12 snapshot superseded by N13/N14 (2026-12-06)
## Historical NPL2 handoff — N11/N12 snapshot superseded by N13/N14 (2026-12-06)

- **N11 LOCAL_ACCEPTED:** user-reported exact SHA `3e5815ce0e1456740d468273fe31719642ee8668`, accepted ref `acceptance/n11-3e5815c`. User-reported `tests/test_story_threads.py`: 70 passed. This chat verified the exact GitHub commit exists; no local logs were read here.
- **N12 branch:** `feature/npl2-n12-director-20261206`, created directly from the N11 accepted SHA above. N12 source/test checkpoints: implementation `b94118f33055a6a7beab7957164135a288c2ac98`, browser retry-coverage fix `f059e3c1022fa97f5bfb712528c0566daae7f44c`, and evidence-bound high-pressure guard `b44684edba6dba4dc264d36b83f3dad93e02b913`, and strict typed N11/N10 evidence plus relationship-category regression `b1e8311c295b99ffe3cf83f2c19abcb4cee2c586`. The final frozen candidate also includes status-only documentation handoff commits; its exact HEAD is reported in the coordinating chat.
- **N12 status:** FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED. No tests have been executed by this ChatGPT development chat. Do not start N13 until Hermes completes the exact-SHA matrix and reports PASS.
- **N12 boundary:** six evidence families (opportunity, competition, decline, obstruction, revelation, foreshadow); six strategy directions (observe, foreshadow, advance existing story, raise pressure, alleviate, resolve); six intervention categories (threat, opportunity, relationship, discovery, turning point, recovery); five selectable styles (natural simulation, daily life, balanced, epic, high pressure); 60 in-game-minute F3-owned Director cooldown; reuse existing F4 budget manager; WorldState v20 migration; Saved/Ephemeral API and web selector.
- **Safety:** styles alter guidance/ranking only. They do not grant authority or force character decisions. High-pressure prioritizes only existing lawful competition/obstruction evidence. The cooldown applies only to Director interventions, not natural N03–N05 consequences, F6 actor behavior, URE settlement or N09/N10 scheduling. N08 composition uses the same Director/F3 gate.
- **N12 execution contract and Hermes acceptance matrix:** `docs/NPL_2_N12_EXECUTION.md`. Exact changed-file list and pass criteria are recorded there.
- **Changed files:** `apps/api/app/schemas.py`; `apps/api/app/services/state_transition.py`; new `apps/api/app/services/director_policy.py`; `apps/api/app/services/director_opportunities.py`; `apps/api/app/services/npl_composition_executor.py`; `apps/api/app/services/turn_coordinator.py`; `apps/api/app/services/prompt_builder.py`; `apps/api/app/repositories/sessions.py`; `apps/api/app/main.py`; new `apps/api/tests/test_npl2_n12_director.py`; updated `apps/api/tests/test_story_threads.py` and `apps/api/tests/test_ure2_schema_migration.py`; `apps/web/src/App.tsx`; `apps/web/src/lib/sessionTurnRequest.ts`; `apps/web/src/lib/worldClient.ts`; `apps/web/src/types.ts`; `apps/web/src/styles.css`; `apps/web/tests/sessionTurnRequest.test.mjs`; `apps/web/tests/f8ProductFlow.browser.mjs`; new `docs/NPL_2_N12_EXECUTION.md`.
- **Hermes role:** read-only local acceptance in one independent detached worktree at the exact candidate SHA; no source edits, formatting, commits, pushes, merges, ref changes, live providers, real player saves, or concurrent test runs. Stop at first failed command and return exact logs.
- **Local main worktree:** this chat did not access or modify `D:\BaiduNetdiskDownload\Project Eden`; its local HEAD, status and uncommitted files are not asserted.
- **Next action:** Hermes runs the sequential commands in `docs/NPL_2_N12_EXECUTION.md`; report exact exit codes, pass/fail/skip, warnings and elapsed times. Any repair returns to this sole development chat on the same N12 branch. No GitHub Actions acceptance.

Updated: 2026-12-06
Repository: `dghhjii/Project-Eden`

## Historical U10 accepted checkpoint

- URE2-U10 is **LOCAL_ACCEPTED** at `52018a9b100d494e85e72d8d2555a30b26743722`.
- Frozen source branch: `feature/ure2-u10-chat-integrated-20261205`.
- User-reported local acceptance: backend full suite 4288 passed / 3 existing conditional skips / 0 failed; U10 90 passed; repair regression module 21 passed; web typecheck, 21 unit tests, 4 review-page tests, 1 product-flow and build passed; Windows CheckOnly, isolated startup, save/restore, idempotency and port-shutdown checks passed.
- Exact local report: `C:\Users\欲望钟摆\Documents\Codex\2026-12-05\new-chat\work\eden-u10-acceptance-52018a9.md`.
- Keep the U10 candidate and all ancestors unchanged. LOCAL_ACCEPTED does not imply merged to main.

## Historical URE2-U11 development record

- New feature branch: `feature/ure2-u11-ai-recipe-interface-20261205`.
- Starting point: U10 accepted candidate SHA above, with current main documentation/workflow synchronized by an ancestry-preserving merge commit.
- Status: LOCAL_ACCEPTED; see current handoff at end.
- Formal contract: `docs/URE_2_ARCHITECTURE.md` §6 U11 and §7 U11 row.
- Execution plan: `docs/URE_2_U11_EXECUTION.md`.

### Inherited foundations (preserve)

- `apps/api/app/services/ure_recipe_admission.py`
- `apps/api/app/services/ure_recipe_bridge.py`
- `apps/api/app/services/ure_recipe_consumer.py`
- `apps/api/app/services/ure_recipe_dependencies.py`
- `apps/api/tests/test_ure_recipe_admission.py`
- `apps/api/tests/test_ure_recipe_bridge.py`
- `apps/api/tests/test_ure_recipe_dependencies.py`
- `apps/api/tests/test_ure2_recipe_consumer.py`

These inherited foundations are now connected to the live capability catalog, player saved/ephemeral APIs, F2/F3 dynamic settlement, F6 social planning, F4 budget/usage and v3 audit replay. New Fake-JEV integration tests are committed, not executed. See the execution plan for implementation evidence and limitations.

### U11 invariants

- JEV proposes only a bounded, versioned graph over currently registered and backend-approved capabilities.
- Backend rebinds every capability/rule ID and parameter against the current RulePackage and WorldState. Unknown, forged, ambiguous, stale or incompatible proposals are refused.
- Model proposals cannot create capabilities, outcomes, permissions, state writes or authorizations.
- Only U07 production, U08 allocation and U09 evolution are eligible for model proposals. U05 contest and U06 progress remain excluded from model-issued proposals; they remain accessible only through their existing trusted paths.
- Local exact action/recipe first; optional JEV proposal is budgeted and batched through the existing F4 port. No live provider.
- Cache stores normalized structure only; schema/formula/world/permission dependencies are rechecked on every invocation. No cached outcome or permanent authority.
- Player acceptance / NPC F6 acceptance is required before any proposed plan becomes actionable. World effects remain exclusively through F2/F3.
- Both saved and ephemeral API paths must be exercised with Fake JEV. No real player saves or provider credentials.

## Roles and write permissions

- Current ChatGPT ordinary chat: sole developer and sole project writer, including source, tests, docs, assets and GitHub commits.
- Codex: read-only dispatch, checks and evidence forwarding only; no project writes or Git operations that mutate refs.
- OpenCode: read-only Windows-local acceptance only; no development, repair, commits, branch changes, pushes or merges.
- No Work / Workbench, no parallel development chats, no force-push, no overwriting prior work, no manual or awaited GitHub CI.

## Historical checkpoint (superseded by repair below)

- Integrated code/test checkpoint: `f2a8097032ffb8f72a64994aa9a1e1e40e9188e1`. Use the actual feature branch HEAD including this handoff for verification.
- The execution plan records the integrated implementation, exact test commands and unresolved original literal no-SQLite-write criterion: the accepted zero-simulation-time planning turn still records technical revision/history/usage. NPC plans remain pending; no automatic execution is claimed.
- No local test result is available yet. Do not declare LOCAL_ACCEPTED or advance to U12/NPL2.
- OpenCode may only perform the agreed local acceptance/checks and forward evidence; all fixes and any contract resolution are the sole ChatGPT development chat's responsibility.


## Current U11 contract-gap repair — next actions

- Latest code/test checkpoint before documentation: `580997977143697280a85e435c9ca552a0145265` plus the subsequent ephemeral routing-scope correction. Authoritative exact delivery SHA is the remote feature branch HEAD.
- Preserved prior integrated candidate `24973eed5bb710ce14a65d17d7ed2a22e2d4c7ed`. Implemented literal saved-preview SQLite read-only mode, detached F4 usage journal and next-turn ledger fold, and F6 accepted NPC plan -> local waiting scheduler -> U10 F2/F3 settlement -> SQLite v4 audit/replay.
- Tests committed, not executed. Sandbox git ls-remote failed exit 128 (Could not resolve host: github.com); no local checkout obtained. Do not equate implementation with closure or acceptance.
- See execution plan for pending-journal backup/crash/config limitations, actor-local waiting-only NPC scheduling, test commands and required evidence. Remain U11; do not release to OpenCode or start U12/NPL2. All fixes remain in this sole ordinary ChatGPT chat.


### Incremental acceptance repair (2026-12-05)

- User-reported Windows isolated focused test on `c60f0675e5d2e37085a9f05510c150f502e5a456`: `tests/test_ure_recipe_admission.py::test_novel_valid_recipe_is_admitted_and_backend_bound` failed because the admitted write tuple preserved registry order. Remaining executed focused items reported passing; full results pending.
- The production catalog already sorts write keys. U11 admission now canonicalizes the validated write set before graph construction and hashing; the original assertion is unchanged. Added a regression proving reversed registration order preserves graph and structure digest/cache lookup without replacing the registered capability binding.
- Code/test checkpoint: `9ae1994942ddae5b41e7f55be8ad44ba29218ae4`. OpenCode continues read-only verification of the earlier SHA; its results do not validate this new revision. No new test execution claimed. U11 remains unaccepted; all repairs belong to this chat. Revalidate the final new SHA after the complete earlier report arrives.


### Full backend acceptance report and batch repair (2026-12-05)

- User-reported exact-SHA `c60f0675e5d2e37085a9f05510c150f502e5a456` isolated Windows backend run: 4301 passed, 3 skipped, 9 failed, 2 warnings; 648.63 s; exit 1. Reported log: `work/log-u11-c60f067-backend-full.txt`. This chat has the user-reported failure list, not the full local log. Web and Windows results are still pending on that same SHA.
- All nine reported failures have corresponding source-level repairs: earlier canonical write-set ordering (`d7e9d32d0f9b8d7d19c1bc40a318636160b5c9b1`); recipe port missing-schema diagnostic (extra-field rejection unchanged); seven stale V1 bridge-context test invocations migrated to mandatory V2 registered capabilities. No V1 admission compatibility, optional catalog argument, or model-authored write/operation authority introduced.
- Additional tests cover invalid schema variants, populated-cache forgery refusal, explicit V1 rejection, and missing live capability despite a cached graph. The no-authority assertion now first requires genuine admission. Existing focused assertions are retained or strengthened.
- Batch code/test SHA: `0d585c811dfd9fe27bbaf261d531dc714f538d32`. No execution of the new SHA has been performed by this chat. Await the remaining old-SHA evidence; do not interrupt OpenCode or assign it repairs. Final retest on the eventual exact frozen HEAD must include `tests/test_jev_recipe_port.py`, `tests/test_ure_recipe_admission.py`, `tests/test_ure_recipe_bridge_context.py` and the complete U11 focused matrix plus full backend, Web and Windows acceptance. U11 remains NOT LOCAL_ACCEPTED; no U12/NPL2 advancement.


## Final local acceptance candidate — current handoff (2026-12-05)

- Supersedes earlier pending/hold instructions. User-reported full report for `c60f0675e5d2e37085a9f05510c150f502e5a456` is FAIL: focused 65 passed / 1 failed; full API 4301 passed / 3 skipped / 9 failed / 2 warnings; Web all five commands passed, Windows CheckOnly and six isolated runtime checks passed. Report: `C:\Users\欲望钟摆\Documents\Codex\2026-12-05\new-chat\work\eden-u11-acceptance-c60f067.md`; logs `work/log-u11-c60f067-*`. User reports original worktree unchanged, and U11 business matrix covered by existing API tests, no separate Windows process-level Fake JEV entry.
- All nine reported failures have corresponding repairs. Frozen code/test content `593447a2cd37f9b5a10590312e114d1f7a39ed97`; subsequent commits are documentation only. Latest remote feature HEAD is the exact candidate communicated by the sole developer. See execution plan final revalidation section for complete commands, file scope, pass criteria and limitations.
- Development environment still cannot resolve github.com via git ls-remote (exit 128); new candidate tests not executed here. Old evidence cannot certify the new SHA. OpenCode may run final unified local acceptance on the newly communicated exact SHA, read-only, in an isolated detached worktree. No source/test edits or ref mutations; fake providers and temporary SQLite only. Report evidence to this chat. No new feature or phase advancement until actual LOCAL_ACCEPTED.


## U11 formal local acceptance (2026-12-05)

**LOCAL_ACCEPTED** at exact tested SHA `2794ed0f3f1d995f011aa1a8a9617eb70a105193` on frozen branch `feature/ure2-u11-ai-recipe-interface-20261205`. Remote HEAD independently matched. User forwarded OpenCode PASS: U11 90 passed; full API 4320 passed, 3 existing conditional skips, 0 failed, 700.98 s; Web typecheck, 21 unit, 4 review-page, 1 product-flow and build passed; Windows CheckOnly and isolated flow 7 checks passed. All nine previous failures disappeared without weakening assertions. Original worktree clean and unchanged; isolated tracked files unchanged, ports released. Report: `C:\Users\欲望钟摆\Documents\Codex\2026-12-05\new-chat\work\eden-u11-acceptance-2794ed0.md`; logs `work\log-u11-2794ed0-*`. Evidence is user-transmitted; development chat did not directly read local logs.

Accepted limitations: U11 business matrix uses real API integration tests, no standalone process-level Fake JEV black-box entry. NPC execution only actor-local approved capabilities in local waiting intervals. Pending usage journal is not crash-atomic and has separate backup/restore boundaries. Ordinary planning turns may still write technical revision/history/usage; dedicated recipe preview uses read-only SQLite. Do not generalize preview zero-write guarantees to ordinary turns. No live provider or real-save validation. No merge to main implied. URE2 formal exit remains U12; NPL2 follows U12.

## Current feature — URE2-U12 formal exit

Branch: `feature/ure2-u12-formal-exit-20261205`, directly descended from accepted U11. U11 branch remains frozen. U12 IN_PROGRESS; formal cross-genre, API/UI, compatibility, lifecycle and performance exit matrix per URE_2_ARCHITECTURE.md §7. Preserve existing U12 work, do not claim URE2 exit or start NPL2 until required evidence. Same sole development chat, read-only local acceptance by OpenCode only after integrated candidate.


### U12 active implementation checkpoint (2026-12-05)

- U11 accepted evidence is registered above; U11 branch remains at `2794ed0f3f1d995f011aa1a8a9617eb70a105193`. Current U12 branch inherits that SHA. Implementation checkpoint `7a725855672593ba725e5e58ac24fe271152bbfa`, with documentation following.
- Implemented actual player UI recipe proposal/preview/explicit confirmation/close, metadata parser and browser process-level test fixture with real saved API and temporary SQLite; added five mechanically different synthetic workflows x both actual API scopes, and a pinned 100-turn saved workload with time/memory/throughput reporting.
- Current source/test additions are unexecuted. No OpenCode acceptance handoff yet. Remaining formal exit scope and explicit real consumer multi-input/output gap recorded in `docs/URE_2_U12_EXECUTION.md`. Next work: finish required actual reviewed production/genre and integrated compatibility matrix without weakening existing contract; then freeze whole U12 for local acceptance. NPL2 remains gated on U12. No new parallel writer or live provider.


## U12 frozen local acceptance handoff (2026-12-05)

- User's latest directive: all actual tests, performance and acceptance on Windows local isolated worktree; GitHub for history and synchronization only, no Actions gate/dispatch/poll. OpenCode read-only runner, sole ChatGPT chat fixes all failures.
- Preserved `ac3e734e7181fac4c2ee445e1ec39e07177e4c31` V2 production implementation; new code/test checkpoint `ce5d6e1c566cc9febc1af653d71dc10e28873866`. Added genuine F5 static multi-resource composition, sci-fi V2 fixture, strict version, fictional detached aggregate sensitivity, mixed 100-turn audit/restore workload and guarded local Windows runner. New exact HEAD includes these documentation commits only after code checkpoint.
- U12 FROZEN_LOCAL_ACCEPTANCE_CANDIDATE, NOT LOCAL_ACCEPTED. All new runtime tests and metrics UNVERIFIED; do not use GitHub status as evidence. Complete local commands, limits, explicit evidence boundaries and acceptance criteria in docs/URE_2_U12_EXECUTION.md final section. OpenCode authorized to execute the full matrix on the final exact SHA supplied by this chat. Report all failures and metrics; no code changes, no live providers or real saves. U11 remains frozen; NPL2 only after U12 disposition.


## U12 local focused failure repair (2026-12-05)

- User-forwarded Windows evidence on exact rejected candidate `0a5be00432b3855119a4cc7051bd815dfbc21c71`: 22 focused modules, 209 passed / 4 failed, 90.59 s, exit 1 (`work/log-u12-0a5be004-focused.txt`). Failed both scopes of capacity-limited structured manufacturing [2-2] and energy-limited sci-fi manufacturing. Remaining formal checks not completed. Session 59776 interrupted after out-of-scope temporary debug scripts in controller work directory; user confirmed isolated checkout clean at original SHA. Do not run ad-hoc debug scripts or modify source during local acceptance.
- Root cause by source inspection: F2 ActionExecutionResult rejects partial outcomes without an objective receipt; V2 standalone production omitted its receipt. F3 also omitted V2 standalone production from its authoritative clock branch. Repair introduces a distinct invocation-local typed ProductionResult witness, exact independent F3 recomputation/comparison (including time and competing authorities), and authoritative actual elapsed time. Existing U07 formulas, V1 behavior and U12 acceptance assertions preserved. Adds observation of genuine F2 partial/full receipts and forged partial receipt/elapsed rejection in both scopes.
- New complete candidate is the HEAD of the same U12 branch following this atomic repair commit. It is unexecuted and NOT LOCAL_ACCEPTED. No GitHub Actions acceptance/dispatch/poll; only OpenCode Windows isolated read-only full matrix on exact delivered SHA, including all prior commands. U11 stays frozen; no NPL2 until U12 disposition.


## U12 mixed-workload repair (2026-12-05)

- User-forwarded local evidence at exact `c87d90551845994810cf48a9b2935cfb338d5937`: single-production 100-turn workload 1 passed, 89.53 s, exit 0; mixed factory workload failed at turn 2 with `composition_no_effect`, exit 1, 5.45 s (`work/log-u12-c87d905-workload-mixed.txt`). Remaining local acceptance of that detached SHA continues read-only. User authorized this remote-only repair; do not touch its checkout or treat old results as evidence for the new SHA.
- Source diagnosis: U06 composition builds a constant `u10-progress:<node_id>` action ID; U06 refuses reuse of its persisted last_attempt_id, atomically rolling back the entire composition. Rebind U06 action/proposal correlation to the existing deterministic activity/node/instance digest for resumable V2, preserve embedded scope and reviewed project identity. No change to anti-replay, resource arithmetic, checkpoint schema, or atomic rollback. Added a real three-turn saved factory regression and per-turn durable project/attempt assertions in the unchanged 100-turn workload.
- New same-branch HEAD is the next repair candidate, unexecuted and NOT LOCAL_ACCEPTED. Do not start a competing acceptance process; let current old-SHA local acceptance finish, incorporate its evidence, then run required full matrix on final exact candidate. No Actions acceptance or NPL2 advancement.


## U12 integrated remaining-failure repair (2026-12-05)

- Exact rejected Windows acceptance `c87d90551845994810cf48a9b2935cfb338d5937`: user reports full backend 4368 passed / 3 skipped / 0 failed (658.09 s pytest, exit 0), Windows exit 0 (89.9 s), frontend typecheck/unit/product-flow/ure2-flow/build pass. Mixed saved factory turn 2 failed `composition_no_effect`; inherited `1ab97236cf5e72692b87bbf4a7ec904dd41bde81` preserves the attempt-ID repair and additional regressions. U05 detached 32-span/10,000-per-side benchmark: 325.41 s, 0.3073 stages/s, 627541 traced Python bytes, outside target despite pytest exit 0. World Review browser line 140 and F8 saved trusted-action line 262 timed out (2/4 pass). Final local report not yet received.
- U05 source repair: calculate static ordered participation/coverage/rates once per stage, hold minute-local counters separately from deeply validated immutable population, recheck actual affordable/unfinished rate availability, validate public sides at exit. Same exact per-minute integration, carry, credit, protection, progress, stop order, step receipts, replay commitment and public types. Added explicit heterogeneous/zero-rate-member coverage and credit boundary oracle. No threshold, benchmark workload, measurement or existing precision assertion changed.
- Browser source repair: retain strict authoritative saved-state envelope, use structured identity assertion before generic saved identity mismatch. World Review mock now supplies authoritative state on successful saved turns and reload, with an explicit read-only action-options response; original narrative, retry-id, confirmation, branch/global outcome and reload assertions preserved. The previous null-state mock is incompatible with the actual U12 saved-state contract; no relaxation of production validation.
- All changes belong to one successor candidate on the existing branch, not separate acceptance handoffs. Developer runtime cannot clone GitHub (DNS resolution failed); no repository pytest/Playwright execution claimed. Keep old Windows isolated checkout untouched; no Actions acceptance. Final report additions and any further necessary repair must be incorporated before freezing and delivering the complete candidate. U12 NOT LOCAL_ACCEPTED; NPL2 blocked. Commands and unchanged thresholds above still apply.


## Current handoff — U12 accepted, NPL2-N01 next

**2026-12-05 current disposition:** URE2-U12 LOCAL_ACCEPTED / finite URE2 exit at tested SHA `411bfd3e3d397831febce97ab1c7ed2d14d90e5e`. User-forwarded Windows PASS: focused 221, full 4370 passed / 3 skipped / 0 failed, both 100-turn workloads and U05 all targets, Web and Windows pass. See docs/URE_2_U12_EXECUTION.md final disposition for precise metrics, scope limits and report paths. No main merge implied. Next serial feature NPL2-N01 typed capability registry and real dispatch, from accepted successor tree; retain bilateral anonymous Saved API and ephemeral browser coverage obligations. No Actions gate. No N01 implementation or local acceptance claimed yet.


## NPL2-N01 frozen local acceptance candidate (2026-12-05)

Branch `feature/npl2-n01-chat-integrated-20261205`, base `b55ab4cda208dbc5f39d8547c5846cb3dce87161`, code/test checkpoint `3164d3648d3036c0417dc3f78a29bb36469a5bd6`. U12 accepted code `411bfd3e3d397831febce97ab1c7ed2d14d90e5e` remains unchanged. Only subsequent handoff documentation may differ from checkpoint. N01 **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE, NOT LOCAL_ACCEPTED**. No tests executed by the development chat; actual Windows evidence required. No N02 until acceptance.

N01 registers the 25 named operations in eight families, enables only reviewed resource grant/debit and opportunity opening; 22 future operations are disabled, not implementation claims. Existing V1/V4 standalone and V2/V3/V5 atomic pair consumers now use typed bound contracts in F2 and F3. Rebind exact provenance, scope, version, units, integer bounds, before/after, receipt identity and detached write sets. One admission per complete standalone or two-leg pair, no second budget ledger; existing director selection, shared cap/cooldown and F3 events unchanged. Reject split/unauthorized/stale/conflicting stages and excess retained capacity. Historical wire, persisted record, event IDs and hashes unchanged by design; no migration, model opcode execution or new provider. Existing ordinary game mechanisms outside this private director capability registry are unchanged. N02–N05 implement remaining capability consumers; N12 owns adaptive budget expansion. Preserve U12 finite coverage boundaries.

Changed code/tests: apps/api/app/services/{npl_capability_registry,action_executor,state_transition,external_pair}.py and apps/api/tests/test_npl2_capability_registry.py. Added actual dual-API standalone observations, version and disabled-op refusal, historical V2/V3/V4 contract checks, forged provenance/parameters, split/duplicate stage rejection, injected second-leg failure. Static source review only; no executed results or independently verified runtime behavior.

### Unified local acceptance

OpenCode read-only: verify original checkout and origin, fetch named branch, create separate detached worktree at the exact delivered final full SHA, no real credentials or saves, temp SQLite/mock only. Preserve original checkout, no edits/ref mutation/Actions gate. From apps/api:

```powershell
python -m pytest -q tests/test_npl2_capability_registry.py tests/test_npl_resource_debit.py tests/test_npl_narrative_program.py tests/test_external_resource_grant.py tests/test_external_pair.py tests/test_director_opportunities.py tests/test_ure2_npl_compatibility.py
python -m pytest -q
```

From apps/web: npm run typecheck; npm test; npm run test:review-page; npm run test:product-flow; npm run test:ure2-flow; npm run build (run separately, report each exit).
From detached root: pwsh -NoProfile -File .\scripts\Test-Ure2LocalWindows.ps1 -ExpectedSha (git rev-parse HEAD), after checking HEAD equals delivered exact SHA. Record exact SHA, clean tracked worktree, original unchanged, commands/counts/exit/duration and raw logs; all required checks pass, no failures/errors, only explained existing conditional skips. Do not repeat U12 explicit performance workload solely for N01 (no change to URE numerical core or workloads); full default backend regressions remain mandatory. Return all failures to this chat, no local repair. No Actions dispatch/poll/wait. Next N02 only after returned PASS and formal disposition.


## NPL2-N02 finite code/test freeze and risk-based local acceptance (2026-12-05)

N01 LOCAL_ACCEPTED at exact 7605228082779583c63f7b5a1c8d19bf8305283f, user-forwarded OpenCode PASS (156 focused; full backend 4379 passed/3 existing skips/0 failures; Web and Windows PASS), without a main merge claim.

N02 code/tests froze at 86fbeae495501ee98ed67c8179f0638435e78c5e on branch feature/npl2-n02-chat-integrated-20261205, followed by documentation-only handoff. Current status: FROZEN_LOCAL_ACCEPTANCE_CANDIDATE, NOT LOCAL_ACCEPTED. Development chat has not run pytest or Windows. Actual scoped behaviors: reviewed transfer with F2/F3 conservation, existing grant/debit V1-V5 compatibility, finite pre-reviewed ordinary-item introduce/state_change/depart, real director selection, action target eligibility and atomic Saved/Ephemeral WorldState effects. Arbitrary runtime new WorldBible entities, legacy characters/factions/places, forced NPC behavior and actual GUI item selection remain unimplemented/disabled. Comprehensive design/targeted matrix and excluded scopes at docs/NPL_2_N02_EXECUTION.md.

OpenCode should verify exact final HEAD in a separate detached Windows worktree, run the specified N02-focused and affected-historical checks, API Saved rollback and Windows isolation, report failures/logs, and preserve all original worktrees. For every feature no longer require backend full pytest without a specific cross-module risk or stage-wide integration; report exclusions honestly. No Actions/provider/real saves. Do not start N03 before N02 acceptance.

## 2026-12-05 — targeted authority gap follow-up (new untested SHA)

OpenCode's first local selective N02 matrix on `569e592278c36540a6c21bb9b26fe626e80d0298` was **PASS within the executed scope** (user-forwarded: N02 focused 62, historical consumers 337, review/compiler existing 144, Web typecheck and real-browser product-flow, Windows isolated startup/save/restore/retry/shutdown and injected SQLite rollback). The report explicitly identified **three unverified authorization branches**, not three observed failures. The first result stays valid at that SHA, but N02 is **not formally LOCAL_ACCEPTED** until those branches are tested.

GitHub code/test update `e9093fb1d53dc8c3aa83ca0c39f2cf9af08a2360` adds regression cases without modifying production code:

- `test_world_review_lifecycle.py::test_n02_lifecycle_manual_review_conflict_rejects_invalid_authority` (two parameters): real manual-review endpoint rejects duplicate causal IDs or nonexistent reviewed location with N02 ReviewConflict, preserves revision and database state, and accepts a subsequent valid manual edit.
- `test_compiler_source_evidence.py::test_n02_compiler_strips_model_authored_item_lifecycle_whole_entity` (three parameters): actual fake-model compile API removes the *whole* unauthorized item for ordinary/mixed/malformed components while retaining a harmless separate item.
- `test_npl2_entity_lifecycle.py::test_ninth_lifecycle_definition_exceeds_authority_limit_and_cannot_settle`: eight independent reviewed definitions pass their contract; nine reject authoring review, proposal generation, F2 binding, F3 settlement and save restoration without changing input state.

**Only local recheck required for this SHA** (run from `apps/api` in new detached clean Windows worktree with isolated Python venv; no GitHub Actions):
```powershell
python -m pytest -q tests/test_world_review_lifecycle.py::test_n02_lifecycle_manual_review_conflict_rejects_invalid_authority tests/test_compiler_source_evidence.py::test_n02_compiler_strips_model_authored_item_lifecycle_whole_entity tests/test_npl2_entity_lifecycle.py::test_ninth_lifecycle_definition_exceeds_authority_limit_and_cannot_settle
```
Optional minimal adjacent checks if the new tests expose coupling: the other tests in `test_npl2_entity_lifecycle.py`, `test_world_review_lifecycle.py::test_actual_compile_edit_recompile_confirm_immutable_snapshot`, and `test_compiler_source_evidence.py::test_all_provenance_collections_and_nonpromotion`. Do not rerun the full 62/337/144, all frontend/Windows or backend full automatically absent a concrete failure or new production change. Record exact SHA, pass/fail/skip and worktree cleanliness; return failure logs for same-chat code repair. Previous untested areas (full backend, schema migration, other browsers, U12 performance, real providers/saves) stay explicitly unverified. This is a new **PENDING_TARGETED_RECHECK** candidate, not a second PASS claim.


## 2026-12-05 — N02 finite acceptance and N03 development

N02 **LOCAL_ACCEPTED** on exact `7cc7b62cb7e4896a93bbf986ea7545d186e74a91`: user-forwarded Windows logs for 6/6 new authorization cases, 61/61 affected files, plus previous exact first-N02 SHA's 62+337+144 passes, isolated Windows/Web and SQLite atomic restore/409 pass. Backend full test stopped, not claimed; migration specialist, unrelated browser and real provider/saves not run. Do not rewrite original N02 accepted branch or main.

N03 new branch `feature/npl2-n03-social-information-20261205` begins at accepted N02 exact SHA, retains N01/N02. Six social and information operations of a **bounded reviewed v1** now implemented with actual F2/F3, F6 accepted actor-evidence, source/consent checks, factual vs rumor separation, recipient-known evidence and independent faction membership/office rights. Legacy static membership behavior remains. Code/tests completed in current development chat but **no pytest, browser or Windows executed here**; OpenCode only read-only detached Windows matrix. Full scope and exact instructions: `docs/NPL_2_N03_EXECUTION.md`. Status FROZEN_LOCAL_ACCEPTANCE_CANDIDATE, NOT LOCAL_ACCEPTED. Do not assert full NPL2 exit or begin N04 pending precise local evidence.

### N03 incremental full F3 dynamic roster fix (2026-12-05)

N03 code/test checkpoint superseded by `970a08c77f40ccfe3a5da4a68f3c157781508638`: additional actual F3 `faction_action` representative authority and membership-roster persistence repair; the original static WorldBible roster was previously overwritten on each new turn. Real group F3 consumer test added; existing N03 history and all N02 accepted code preserved. No tests run here. The final separate OpenCode detached worktree must test the exact handoff SHA using `docs/NPL_2_N03_EXECUTION.md`; do not claim N03 accepted yet.


## 2026-12-05 — targeted local acceptance repair

**Old candidate `d5cfbefdd859947c020c32197bb5171847dc5c3d`: NOT PASS.** User-forwarded preliminary Windows logs: first batch 176 passed / 1 failed / 3 errors; second batch 7 passed; third batch 49 passed. The missing offline fixture prevented both real Ephemeral/Saved parameter cases and the SQLite rollback case from executing. The dynamic group test failed the exact migration equality assertion at line 82. Full detailed local report not read by this chat.

**Repair checkpoint `376e26ddd2fe2632bf5bbcdd877ba0d757b3a106`, pending local recheck.** Static source diagnosis: the dynamic group test appends newcomer to legacy known_by_character_ids after constructing its events, leaving derived known_by_refs stale. migrate_world_state intentionally reprojects these references. Fix the synthetic fixture to compare the original stale state with an independently constructed exact expected canonical projection; assert the migration only repairs those derived refs, leaves faction/entity/relationship state intact, and is idempotent. Keep the existing exact post-settlement migration equality assertion, and additionally assert accepted delegation survives JSON save reload without migration and the reloaded snapshot can execute the real following-turn F3 faction action. Import the same isolated offline fixture used by earlier accepted API tests. No production code or authority standard changes in this repair. The exact failure diff was not supplied, so the source diagnosis remains subject to local execution.

**Required local recheck at final exact handoff HEAD**, in a separate detached Windows worktree, from apps/api:
```powershell
python -m pytest -vv --tb=long tests/test_npl2_n03_social_information.py::test_dynamic_group_representative_permission_uses_two_accepted_roles tests/test_npl2_n03_social_information.py::test_real_ephemeral_saved_apis_apply_only_accepted_actor_meeting tests/test_npl2_n03_social_information.py::test_real_n03_saved_turn_sqlite_injected_append_failure_is_atomic
python -m pytest -q tests/test_npl2_n03_social_information.py
```
The first command selects four test instances. Require all four and the complete changed test file to pass, no errors/skips masking a required consumer. If an assertion still fails, capture the complete traceback and exact state-field diff without changing tests or production code in OpenCode. Existing old-candidate pass counts outside the changed test file remain evidence for identical code; do not repeat unrelated batches or full backend pytest without a specific new risk. No GitHub Actions, real provider, real saves, or N04. **N03 remains NOT LOCAL_ACCEPTED.**

## 2026-12-05 — N03 local acceptance and N04 frozen candidate

**2026-12-05 NPL2-N03 LOCAL_ACCEPTED:** exact `f004cc5d22a19ec5fcac390dae1553bf4550e0cc`, user-forwarded OpenCode bounded PASS; original four failed/unexecuted instances all passed, changed file 19 passed/0 skipped, production tree unchanged vs d5cfbef, previous 7 and 49 passes retained. Migration only projected known_by_refs; authorized JSON reload/real F3 representative and dual APIs/SQLite rollback-retry-409 passed; original worktree unchanged. Full backend, historical schema upgrade, Web, real model and real saves not run. No main merge implied.

**2026-12-05 NPL2-N04:** serial branch `feature/npl2-n04-environment-task-20261205` directly inherits accepted N03, current code/test checkpoint `475a1e2963694b841fabd7615bf6fa01dd50f42c`. Actual reviewed finite environment/task v1 (six new operations plus existing F7 open), F2/F3, clock-scoped location/ordinary-rule eligibility, issuer closure, voluntary task offer and owner objective state, real API tests and persisted receipts. **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED**. Scope, limitations, changed files and selected Windows commands in `docs/NPL_2_N04_EXECUTION.md`. No test execution by development chat, no GitHub Actions, no default backend full or N05 pending disposition.


## N04 accepted and N05 frozen local candidate — 2026-12-05

**2026-12-05 NPL2-N04 LOCAL_ACCEPTED:** exact `c10669b0ac8fcf1fda6b320e923706a84ddf8ec5`; user-forwarded Windows selective PASS: 31+7+390+24=452 backend passed, 0 failure/skip, Web typecheck/product-flow, real dual API and SQLite rollback/retry. Original workspace unchanged. Full backend, historical schema upgrade, native Windows launcher smoke, promotion/recipe-specific negatives, pruning, dedicated frontend assertions and real provider/saves unrun. Foreign owner/paired opportunity refusal probes are narrower than repository regressions. V1/V3 same-name ordinary decline rules may be affected by N04 modifiers; do not generalize dedicated V2/V4/V5 refusal protection. N04 source unchanged; no main merge.

**2026-12-05 NPL2-N05:** serial branch `feature/npl2-n05-constraints-scheduling-20261205` from accepted N04. Code/test checkpoint `926ac4daa2e395790097ca971858ff0fd6d0bd93`; six registered finite constraint/scheduling operations, stable pending identity, accepted game-time boundary, owner cancel/reschedule, bounded goal watch, F2/F3/F8 consumer, receipt validation, bounded retention, atomic Saved/Ephemeral tests. All 25 names registered in finite contracts, not full NPL2. **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED.** No tests run by developer chat. See `docs/NPL_2_N05_EXECUTION.md` for scope/limitations, exact files and selective local matrix. No Actions or default backend full. No N06 before actual acceptance.




## N05 selective PASS and targeted authorization follow-up — 2026-12-05

First candidate `d135550c24adf8635506462d150d394def957944`: **PASS within executed matrix; formal LOCAL_ACCEPTED pending two critical coverage checks**. User-forwarded OpenCode native Windows evidence: backend batches 35+7+364+36 = 442 passed, 0 failed/skipped; Web typecheck and real browser product-flow passed. Real F2/F3/F8 constraints, deadline/cancel/reschedule, dual APIs, 200 retained events, SQLite injected failure whole-turn rollback and same-request retry verified. Original workspace and controlled worktrees unchanged. Local report `work/eden-n05-acceptance-d135550.md` not directly opened by this chat.

Critical unverified paths (not reported failures): pure read-only recipe planning preview must not fire an otherwise eligible due schedule; actual F3 candidate refusal must emit the coordinator's fail-closed warning and preserve the pending instance and resources. Both are mandatory because they distinguish proposal from execution and safe deferral from silent partial settlement.

Test checkpoint `e22b656ade7c083db327f921b6b45d542bf17e3c`: only `apps/api/tests/test_npl2_n05_constraints_scheduling.py` changes, two new integrated regression functions. Actual production preview admission and both HTTP routes with fake routing result, due pending instance, direct F3 rejected planning guard, exact snapshot/clock/turn/history/runtime preservation, and subsequent ordinary-turn exactly-once firing. Actual dual HTTP routes with corrupted detached F2 candidate at fire; unchanged resources and pending instance, real F3 refusal, both state_warnings, legitimate primary clock advancement, persisted state, duplicate committed request 409 and later ordinary-turn retry once without extra elapsed time. No production changes and no test execution by developer chat.

In new isolated detached Windows worktree at final exact handoff HEAD, from apps/api:
```powershell
python -m pytest -vv --tb=long tests/test_npl2_n05_constraints_scheduling.py::test_due_schedule_is_inert_in_actual_read_only_recipe_preview_in_both_apis tests/test_npl2_n05_constraints_scheduling.py::test_due_f3_fail_closed_is_visible_in_both_apis_and_retries_without_partial_effect
python -m pytest -q tests/test_npl2_n05_constraints_scheduling.py
```
Only these tests and changed file required. No repeats of 442-case matrix, no default full pytest, no Actions. Preserve original PASS evidence for unchanged production. If a test fails, supply traceback and exact state differences; OpenCode must not modify candidate. No N06 until formal N05 disposition.

Retain all other limits: no dedicated promotion/recipe permission negatives, historical schema upgrade, Windows native launcher, N05-specific front-end assertions or real models/saves reverified. Watch reschedule prohibition, repeated/late reschedule and some capacity limits have temporary probe evidence only; mixed full-ledger retention case not covered. Full backend not run. Preview follow-up tests read-only routing with fake decision, not the full U11 provider/admission recipe matrix. Injected F2 fault tests coordinator warning on candidate mismatch, not every possible pruning or snapshot failure. Existing finite reviewed scope and turn-boundary semantics remain unchanged.

## 2026-12-06 — N05 accepted, N06 frozen candidate

**2026-12-06 NPL2-N05 LOCAL_ACCEPTED:** exact `7c0e28773275154c9444da30fc3d772b85cd1a41`; user-forwarded Windows first matrix 442 backend PASS / 0 failed or skipped and Web typecheck/product-flow; new critical boundary cases 2 passed and full changed N05 file 23 passed / 0 failures or skips, production and frontend unchanged. External mutation probes confirmed assertion sensitivity. Original workspace unchanged. Retain fake preview route, one failure-warning cause, probe-only control/capacity, mixed retention, dedicated promotion/recipe, historical schema, native launcher, specific UI, full backend and real provider/saves exclusions. No main merge.

**2026-12-06 NPL2-N06:** serial branch `feature/npl2-n06-typed-dsl-20261206` directly from accepted N05. Production/test checkpoint `3e3069dcd468e4669c8b234963b1093591398b44`. Versioned typed static AST, six structures, eight condition families, all 25 capability references, scope/owner/version/budget/dependency/snapshot binding, normalization and V5 preservation. Actual world review, compiler stripping, Saved review-receipt creation/read, Ephemeral request and save validation. No program execution or runtime condition evaluation (N07/N08/N09). **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED**. See `docs/NPL_2_N06_EXECUTION.md` for exact scope and selective commands. No tests run here, no Actions/default full suite, no N07 before actual disposition.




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



## 2026-12-06 — N07 selective NOT PASS and test-only fixture repair

Exact initial candidate `c7d0e5f6b24bcfbd54618d1a84aebd017903c8b1`: user-forwarded OpenCode Windows logs, N07 50 passed / 2 failed; N06 and original narrative regressions 102 passed; entity/N03–N05 regressions 66 passed. Total 218 passed / 2 failed across those three groups. Final local report still being prepared; no complete report or fresh recheck read here. N07 remains NOT LOCAL_ACCEPTED.

The shared N07 branch fixture previously called N06 simple(), which always registers a schedule referencing ordinary rule "work". The N02 ordinary item world does not provide that required eligible rule; this is why item test compilation was rejected by the N05 "cannot restrict dedicated authority or no-op" guard. The other failed fixture explicitly registered N05 meeting as apply but the helper hardcoded scheduling/schedule, triggering the correct N06 "schedule operation mismatch" guard.

Test-only repair `33113c35ea5deb80f2dd1b6cc117f2784df56c30`: allow the branch fixture to accept an explicit existing typed effect node, without minting an unrelated schedule. Item test binds entity/state_change to the reviewed ordinary-letter definition, asserts no other entity definition added and both branch leaf dependencies bind the actual item; preserves real introduce/state_change/depart F3 transitions and checks branch false/true/true/false plus actual availability after each transition. Environmental test binds constraint/apply to the existing meeting definition, explicitly proves the previous wrong scheduling/schedule reference remains rejected, checks actual active/expired durable records and rule availability, and retains true/false/true branch checks using real N05 F2/F3 and accepted game time. No production guard changed, no mock replacement of compiler/evaluator/owner transitions, no weakening of assertions.

Required isolated Windows recheck at final exact handoff HEAD, from apps/api:
```powershell
python -m pytest -vv --tb=long tests/test_npl2_n07_conditions.py::test_actual_item_lifecycle_updates_entity_condition_not_catalog_identity tests/test_npl2_n07_conditions.py::test_actual_n05_constraint_changes_environmental_branch
python -m pytest -q tests/test_npl2_n07_conditions.py
```
Preserve original 102 and 66 passes for unchanged production/other tests; no default full suite or Actions. Record exact SHA, exit codes, counts/skips and traceback on any failure; OpenCode does not patch. The two original tests never reached their intended condition paths; repair is a source diagnosis pending actual execution. Do not mark N07 accepted or start N08 before required recheck and any concrete final report findings are dispositioned.

N06 clarification: final report work/eden-n06-recheck-4be37e1.md is a targeted PASS, not a whole-module fresh pass. Architect's finite static DSL acceptance uses combined 63 fresh plus 386 unchanged prior passes (449 effective), documented separately in N06 branch docs commit 8164ceb753e91026707b43ff0b4b0e2d40f753b0. The N07 initial 102 regression passes are additional actual descendant evidence, not full runtime composition integration. Retain all prior exclusions; no main merge, no real provider/saves, no actual N08+ execution claim.


## 2026-12-06 — N07 finite LOCAL_ACCEPTED (final local report)

Exact tested SHA `c80a3c55af95a3e1ba9c9aea369fe2835ced0023`: user-forwarded final OpenCode Windows report `work/eden-n07-recheck-c80a3c5.md`, no additional failures or issues requiring repair. All three batches actually rerun at this same SHA: N07 52 passed, N06/legacy narrative 102 passed, entity/N03–N05 66 passed (220 distinct test instances total); two targeted repaired cases 2 passed, included in 52, not counted twice. The real item introduce/state_change/depart and active/expired constraint transitions drove expected branch changes; both targeted mutation probes caused their corresponding tests to fail. Compared to c7d0e5f, only the N07 test and four documents changed, no production changes. **LOCAL_ACCEPTED for finite N07 condition evaluation and read-only previews**; no full backend, frontend, Windows end-to-end, live providers, real saves, cross-turn or composition execution coverage. Other condition families were not individually audited for assertion strength. Evidence is user-forwarded; developer chat did not open local report directly. No main merge or Actions. N08 is the next serial feature, from the accepted successor tree; preserve this tested SHA and its production tree.


### 2026-12-06 — N08 integrated implementation checkpoint
- N07 finite LOCAL_ACCEPTED: exact tested SHA c80a3c55af95a3e1ba9c9aea369fe2835ced0023; 220 unique passes at that SHA; report and limitations in N07 execution record. Documentation successor ddd219218cc35aae74d9a23709e5c9702414dc4f.
- Current serial feature: N08, branch feature/npl2-n08-composition-execution-20261206, code/test checkpoint 9374704c04e0dac7a06ba33d90d3138a4b724c83. Actual F2/F3 owner composition integrated in the shared Saved/Ephemeral coordinator. See [N08 execution record](./docs/NPL_2_N08_EXECUTION.md) for implementation, limitations and selective Windows matrix.
- IN_PROGRESS / NOT LOCAL_ACCEPTED. Temporal boundaries are not persisted cross-turn execution; player-authorized transfer within a composite is still unresolved. No local execution by the development chat; OpenCode checkpoint evidence pending. No N09 advancement, no Actions acceptance, no full suite by default.


### 2026-12-06 — N08 finite-stage candidate replaces incomplete checkpoint
- N08 same-stage implementation candidate frozen for targeted local acceptance. Code/test SHA `f44d031cd32a32002196bd8a1722cb39db942d12` (descendant of `0bccca3730c24c6c0cd8bd9426628f3e2d55f5e0`); branch `feature/npl2-n08-composition-execution-20261206`. Player-authorized resource transfer now follows actual F8 fixed-target selection, F2 conservation, F3 canonical time-bearing receipt and atomic subsequent graph. Standalone model/legacy transfer for reserved entry is rejected. Required late failure rejects the entire turn before dispatch; exact receipts and player-scoped presentation retained.
- N09 owns persisted execution cursor/lifecycle; N10 owns cross-turn delay/repeat scheduling/resume. No claim of these in N08. Existing one-player-action entry and conservative parallel conflicts remain explicit boundaries. No N09 advancement; NOT LOCAL_ACCEPTED pending OpenCode evidence. See NPL_2_N08_EXECUTION.md for scope and selective five-group local matrix. No Actions acceptance, no default full suite.

### 2026-12-06 — N08 temporal activity-entry correction; targeted local recheck pending
- User-forwarded OpenCode final report for pre-fix SHA `b7627b61feecd916b81e06bbb0fabcdb253bda59`: five groups, 683 passed / 0 failed / 0 skipped. It confirms F8 explicit player selection, F2/F3 actual settlement, Saved/Ephemeral, character/faction transfer conservation, 15-minute action, forged/model rejection, late failure, SQLite rollback/retry, replay protection, three real primitive families and mandatory V5 pair. Do not carry the 683 count forward as a test result for the patched SHA.
- Contract adjudication: formal NPL2 §4/§8 requires all six structures at N08; N09 owns durable lifecycle/cursor, N10 owns actual cross-turn scheduling/resume. The prior `_activation_plans` gate rejected every `max_wait_minutes > 0`, preventing Delay and multi-iteration Repeat from entering the actual N08 activity path. This was a finite N08 activity-entry gap, not a requirement to implement N10 early.
- Production/test candidate `056548275fe0dce83576f2456f2cf3bd916bebcd`: system-authorized bounded Delay/Repeat graphs may enter N08 and yield the existing typed detached waiting boundary. Any speculative prefix is discarded; state, receipts and game clock remain unchanged. Player-owned transfer graphs with future temporal continuation remain rejected until N09 can persist a lawful handoff. Production change is confined to `npl_dsl_compiler.py`; tests replace the former blanket-rejection assertion with Delay/Repeat activity-entry tests and preserve player-temporal rejection.
- Documentation handoff commit `57e1cfe9a26028c9f333cdee49248223e42693f9`; current branch HEAD at handoff is this SHA. N08 remains NOT LOCAL_ACCEPTED after the post-report correction until local verification.
- Required minimal Windows recheck at exact current HEAD, from `apps/api`, isolated detached worktree; OpenCode remains read-only:
```powershell
python -m pytest -q tests/test_npl2_n08_composition.py
```
Record exact SHA, collection/pass/fail/skip counts and exit code. No full backend, no Actions, no real providers/saves. If this focused file passes, record N08 finite LOCAL_ACCEPTED with the 683 pre-fix report as historical evidence plus the exact post-fix N08 rerun; then create N09 from this exact successor SHA. If it fails, repair only the demonstrated N08 temporal-entry defect and rerun this file.


### 2026-12-06 — N08 waiting-consumer correction (NOT LOCAL_ACCEPTED)
- OpenCode local log at d9c89c4ae684c607dd61ea03ed67c3a3747a9a75: 37 passed, 0 failed/skipped, exit 0; final report pending. Earlier 683 at b7627b61 remains historical evidence. Actual coordinator review confirmed waiting was discarded at both system attempt sites.
- User authorized immediate minimal consumer repair. Same N08 branch; production/test checkpoint 6afcc77d31ff6fc3fd53204c7156879a09ab5cda. CandidateTurn and Saved/Ephemeral response now carry typed response-only observations, distinguishing accepted/waiting/blocked/no_op, with no speculative receipts or state changes on wait. Repeat probe does not decrement committed iteration budget. Real dual API tests include waiting and no partial owner effects, V5 pair and blocked/no_op. No cursor/schema migration or cross-turn resume; N09/N10 reserved. Existing player entry and F3 fences preserved.
- Targeted local matrix: tests/test_npl2_n08_composition.py; then tests/test_director_opportunities.py tests/test_npl_narrative_program.py tests/test_structured_actions.py tests/test_world_review_lifecycle.py. See docs/NPL_2_N08_EXECUTION.md. Use final exact HEAD, read-only detached OpenCode, fake ports/temporary DB. No full suite by default, no Actions acceptance, no main merge. All commits [skip ci]. N09 remains gated by actual local evidence and final report.


### 2026-12-06 — N08 final-report assurance closure; local recheck pending
- Current branch: `feature/npl2-n08-composition-execution-20261206`. Follow-up base: user-reported locally tested `0a4ba7c58007f0ce73bf93c7690a0aae278f03f0`. Current pre-handoff HEAD before this ACTIVE_WORK refresh: `ca4ad33b644e6121e8aff1d691b9dde85848031f`. Main observed at `6319317825d7962352a05f69f6d2a93bc4358471`; this feature branch is 3 commits behind main and substantially ahead. Do not merge/rebase/force-push; before future N09 integration, inspect the three main-side documentation commits and reconcile without overwriting branch work.
- User-forwarded final report `work/eden-n08-recheck-0a4ba7c.md`: exact SHA 0a4ba7c, N08 42 + coordinator/API consumers 306 = 348 passed, 0 failed/skipped. The 683 at b7627b6 and 37 at d9c89c4 are historical and must not be added to the 348 or claimed on later SHAs.
- Report's first assurance gap: removing the waiting candidate-state equality guard did not fail tests. No production fault is established, but guard sensitivity was unproven. New test injects a mutated waiting candidate through the real coordinator and requires both Saved and Ephemeral APIs to reject, while the saved state/history/turn count/runtime metadata remain unchanged.
- Report's second gap: nested boundary owner identity may differ from the active root. Production/test checkpoint `25defeb526119849398df55d13d0455a4e287a32` now carries both: outer observation `program_id` and boundary `root_program_id` identify the active root; boundary `program_id` / fingerprint / node_id identify the program owning the wait node (possibly nested). Schema validates the root match. New direct Delay/Repeat nested tests and a real Saved/Ephemeral nested Delay test pin this. Player-entry accepted observation parity is asserted for character/faction transfer; Repeat-stop no-op is added to the real dual-API no-op matrix.
- Source/test changes since 0a: `apps/api/app/services/npl_composition_executor.py`, `apps/api/app/schemas.py`, `apps/api/tests/test_npl2_n08_composition.py`. Documentation updates: `docs/NPL_2_N08_EXECUTION.md`, `docs/PROJECT_STATUS.md`, `docs/PROJECT_MASTER_PLAN.md`, this file. No local tests have been run on 25def or this documentation successor. All GitHub commits use [skip ci]; no Actions acceptance.
- Required local matrix at the exact branch HEAD after this documentation-only update (source/test tree pinned at 25def), isolated read-only Windows detached worktree, from `apps/api`:
```powershell
python -m pytest -q tests/test_npl2_n08_composition.py
python -m pytest -q tests/test_director_opportunities.py tests/test_npl_narrative_program.py tests/test_structured_actions.py tests/test_world_review_lifecycle.py
```
  The N08 file is expected to collect 47 cases (42 prior + two nested Delay/Repeat cases + corrupted-wait consumer + actual nested Saved/Ephemeral case + Repeat-stop no-op); confirm actual collection. The second group was 306 passed at 0a but must be rerun because executor/response schema changed. Require both commands exit 0, zero failures and skips. No default backend full, frontend, real provider or real save.
- Remaining limits: no-op from other sources beyond root-stop/Repeat-stop, multiple simultaneous waiting-root capacity, front-end rendering, durable cursor/process identity, cross-turn restore/resume, full backend and all 25 operations end-to-end remain unverified. N09 must implement only the architecture row: persisted process identity mapped to F7 threads, start/pause/resume/terminal/aftermath and old saves; N10 owns actual multi-turn scheduler/Delay/Repeat resume. **Do not start N09 until this exact N08 successor passes the above local matrix.**


### 2026-12-06 — N08 three-failure diagnosis and test-only correction
- Exact user-forwarded OpenCode log: tested SHA `31a64d34561dfe203f4151964aaecb13339e700d`; N08 44 passed / 3 failed; coordinator/API group 306 passed. Do not call N08 accepted.
- Current test-only code checkpoint: `26cc8cf2a3410ffe5106ff91fb698aa801136a8e`, branch `feature/npl2-n08-composition-execution-20261206`. Only `apps/api/tests/test_npl2_n08_composition.py` changed; production source, coordinator order, N06 limits, review guards and effect semantics unchanged. This SHA is not locally tested yet.
- Failure 1 nested Repeat: one child effect × maximum 2 requires budget 2 in both child and parent; fixture had 1/1. Corrected fixture budgets only; no N06 weakening.
- Failure 2 real review 409: fixture pinned nested child digest before `world_compiler._normalize_world`; manual review canonicalizes RulePackage mechanics before final N06 recompile, so the old digest correctly became stale. Fixture now normalizes before pinning and asserts the exact nested digest survives the review's second normalization. No stale-digest or review gate change.
- Failure 3 Repeat-stop no-op: N08 root correctly stops before its social child. The N08 activation plan reserves only that social owner. Independent accepted actor events for N04 closure and N05 scheduling remain eligible in the existing coordinator; their effects `(False, True, True)` are correct and causally tied to `turn-5-npc-interaction-n08-closure` and `turn-5-npc-interaction-n08-constraint`. The test now asserts exact N04/N05 receipt IDs, target owners and causal source IDs, while proving the N08 social effect remains absent. Waiting/blocked N08 stages that own those legs retain the original no-partial-effect assertions.
- Minimum exact-SHA local matrix from `apps/api`, read-only detached OpenCode worktree:
```powershell
python -m pytest -q tests/test_npl2_n08_composition.py
python -m pytest -q tests/test_npl2_n06_typed_dsl.py tests/test_npl2_n07_conditions.py
```
  N08 expected collection 47; record actual counts, skip/fail and exit. The 306 coordinator/API tests passed at 31a and do not need repetition because only the N08 test file changed; do not label that historical 306 as a new-SHA run. No full backend, no Actions, no real provider/save. N09 remains blocked until this exact candidate passes.
- Detailed diagnosis and acceptance boundaries: `docs/NPL_2_N08_EXECUTION.md`; status snapshot: `docs/PROJECT_STATUS.md`.


## Current handoff — 2026-12-06 NPL2-N09 (supersedes the earlier N08-blocked note above)

- N08 finite acceptance was reported by the user from OpenCode for checkpoint `c2654339018df50ed15a39d358403cb8eae266e5`: N08 47 passed and combined N06/N07 115 passed. This is bounded N08 evidence only.
- N09 branch: `feature/npl2-n09-process-lifecycle-20261206`, descended from c265433. The implementation is present on this branch; do not rebase/force-push/merge. A comparison with `main` showed the branch 3 commits behind due to separate F11 documentation changes.
- N09 code is implemented across reviewed F7 goal binding/fingerprint, typed process and wait records, WorldState v18 migration, F3 lifecycle reconciliation, Saved/Ephemeral coordinator integration, activation replay filtering and immutable F7 evidence projection.
- N09 focused test file: `apps/api/tests/test_npl2_n09_lifecycle.py`, 20 collected cases expected. It covers start, immutable start evidence, F7 progress, stalled/dormant pause, resume, resolved/failed/abandoned/merged/split terminal outcomes, aftermath, ambiguous/unbound threads, definition changed/missing, terminal no-resurrection, duplicate observations, v17 migration, Saved/Ephemeral parity, durable persistence and replay rejection.
- N09 is an **implementation candidate, not locally accepted**. ChatGPT has not run pytest. OpenCode is read-only and must run the five exact groups in `docs/NPL_2_N09_EXECUTION.md` on the final frozen SHA, then return commands, exit codes, pass/fail/skip counts and logs. Any failure returns to this same ChatGPT chat for a scoped repair and a new SHA.
- N10 is not included: no game-time advancement, scheduler, Delay/Repeat continuation execution, condition re-evaluation, cross-turn resume, wall-clock job or background worker.
- No GitHub Actions, full backend suite, real provider or real player save is used as an acceptance dependency.



### N09 Windows initial result and repair — 2026-12-06

- First exact-SHA report: `cf96c049db9199f76598503135e0ae639c47dd7c`; N09 17 passed / 2 failed / 1 error. N08 47, N06/N07 115, F7 52, migration/F3 22 passed on that SHA.
- Root causes: the two F7 terminal test fixtures mutated a goal-rooted thread into `merged` / `split` without reciprocal lineage; the Saved/Ephemeral test omitted the shared imported `offline` pytest fixture. The production validator is correct and unchanged.
- Test-only repair SHA: `fbd8ad3a2fa2d192a09abbb18a45a248e9a60780`. Only `apps/api/tests/test_npl2_n09_lifecycle.py` changed: it now constructs a valid two-parent merge and a valid two-child split with reciprocal IDs, exact goal partition, event evidence and matching timeline; imports the same offline fixture used by N08/F7 tests. The parity test still hits both real HTTP routes.
- Minimal exact-SHA Windows rerun: `python -m pytest -q tests/test_npl2_n09_lifecycle.py` (20 cases; require 20 passed, zero failed/error/skipped). Other previously passing groups need not be repeated unless the N09 run or OpenCode review identifies a relevant regression.
- N09 remains not locally accepted pending this exact rerun. No production change, no validator weakening, no test removal/skip, no Actions/full suite/real save/provider.


### N09 production F7/N09 transaction repair — 2026-12-06

- Latest implementation/test SHA: `73f23b351eeef92b46646febd14cd9ead46d3214`.
- Root cause: F7 thread reconciliation performed full WorldState validation while an N09 process still projected `active` against a newly merged/split F7 thread. The validator correctly rejected the intermediate state, and F7's exception handler preserved the old threads; N09 therefore never saw the terminal graph.
- Fix: coordinator opts into `defer_npl_reconciliation=True` for the F7 step. F7 still validates lineage and all ordinary WorldState constraints while omitting only the N09 cross-record projection for this single in-transaction intermediate. The coordinator immediately runs N09 reconciliation; its final WorldState validation enforces the active/paused/terminal mapping before the turn is accepted. Other F7 callers retain fully validated default behavior.
- New real F3 test executes accepted event/goal-update transitions through actual `apply_with_outcome`, `apply_story_thread_reconciliation` and `apply_npl_program_instance_reconciliation`; it creates an actual merge then an actual split and verifies N09 maps both owning processes to `terminal/superseded`. N09 focused expected count is now 21.
- Exact-SHA Windows matrix: `python -m pytest -q tests/test_npl2_n09_lifecycle.py` and `python -m pytest -q tests/test_story_threads.py`. Do not claim accepted until both exact-SHA runs pass. No Actions/full suite/real saves/providers.


## Current handoff — 2026-12-06 NPL2-N15-01 cross-genre integration

- N14-03 exact candidate `caf112b5d06c9b512d52af5074d3ef28f846f66b` was reported by the user as Windows LOCAL_ACCEPTED: two API tests plus one browser test, 3 passed / 0 failed / 0 skipped. This is bounded N14-03 evidence, not NPL2 phase exit.
- Current feature branch: `feature/npl2-n15-cross-genre-integration-20261206`, created from exact accepted N14 candidate `caf112b5d06c9b512d52af5074d3ef28f846f66b`. Do not rebase/merge onto divergent main without explicit ancestry and conflict review.
- N15-01 code/test checkpoint: `a732a5acd1e0bb023ad13bd72362dc1b96bbc4a9`. Added `apps/api/tests/test_npl2_n15_cross_genre.py` with five mechanically distinct Ancient/Wuxia/Cultivation/Modern/Sci-Fi cases. Each runs the actual F5 review, N02 grant, F8 option gating, URE2 multi-input/multi-output production, N04 exact accepted-event task, F7 goal-thread projection, and F3 Saved/Ephemeral parity, SQLite reload and replay rejection. No production file changed.
- Supporting docs added/updated: `docs/NPL_2_N15_EXECUTION.md`, `docs/NPL_2_N14_EXECUTION.md`, `docs/PROJECT_STATUS.md`, and this handoff. The N15 document keeps the remaining all-25-operation, long-run, negative, performance and URE2 joint-exit obligations explicit.
- N15-01 is **NOT LOCAL_ACCEPTED**. ChatGPT has not run the project tests. OpenCode remains read-only and must test the exact final branch HEAD in an isolated Windows detached worktree. From `apps/api`, run sequentially:

```powershell
python -m pytest -q tests/test_npl2_n15_cross_genre.py
python -m pytest -q tests/test_npl2_n14_ure_bridge.py tests/test_npl2_n02_consumers.py tests/test_npl2_n04_environment_task.py
```

- Expected new-file collection: 5 parameter cases; require 5 passed / 0 failed / 0 skipped. Record actual collection, counts, exit codes, elapsed times and logs for both commands. If any failure occurs, return evidence to this same chat for a scoped fix and a new SHA. No full backend suite, GitHub Actions, real provider, paid call or real player save.
- Next action: run the documented local matrix; only after this exact candidate passes may N15-01 be marked LOCAL_ACCEPTED and the next N15 slice selected. NPL2 formal exit and F9 remain unaccepted/blocked.
