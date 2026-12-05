# NPL2-N09 — persisted process identity and F7 lifecycle

Status: **IMPLEMENTATION CANDIDATE — awaiting Windows local acceptance**. This record describes the finite N09 boundary only. No N09 test result is claimed by the development chat.

## Accepted predecessor and exact branch

- N08 predecessor checkpoint: `c2654339018df50ed15a39d358403cb8eae266e5`.
- User-forwarded Windows acceptance for that N08 checkpoint: N08 47 passed; N06/N07 115 passed. This evidence is predecessor evidence, not an N09 result.
- N09 branch: `feature/npl2-n09-process-lifecycle-20261206`.
- N09 implementation began from the exact N08 predecessor. The branch is 28 commits ahead of that checkpoint.
- Current implementation candidate: see the final SHA in the handoff that links this document. The branch intentionally remains separate from `main`; no rebase, force-push or merge is part of this work.

## N09 contract

N09 persists a process identity and projects its lifecycle from one canonical F7 `StoryThreadRecord`. It does not create a second story identity or event history.

- A reviewed program may bind a `thread_goal` only to an existing, unambiguous F7 goal owned by a character included in the program scope. The binding participates in the normalized program fingerprint.
- A process is created only from an actual N08 `waiting` observation. The record pins the program fingerprint, exact F7 thread and goal, deterministic instance ID, initial accepted parent-event evidence, initial effect budget, empty completed-stage ledger and typed Delay/Repeat wait boundary.
- Start evidence and identity are immutable. New F7 progress updates transition references without rewriting the original start or parent evidence.
- F7 `stalled` / `dormant` projects to paused; a resumed `developing` / `resolving` thread projects to active. F7 `resolved` / `failed` / `abandoned` projects to terminal with matching outcome; `merged` / `split` projects to terminal `superseded`.
- Terminal projection clears the wait cursor and records exact F7 aftermath evidence. Terminal process identity cannot be reopened or rewritten.
- A changed or missing reviewed definition pauses the existing process; it never silently rebinds the old process to a new fingerprint.
- Already-started processes are filtered from system activation so their N08 root is not replayed, while their authored source reservations remain in force. Terminal F7 goals are not resurrected by a still-true trigger.
- Unbound N08 waits remain response-only and do not receive invented process identity.
- WorldState v18 accepts the new record. Pre-v18 snapshots discard any untrusted same-named extension during migration; v17-to-v18 behavior is explicitly covered.
- F3 is the sole writer. Saved and ephemeral turn paths use the same reconciliation; Saved Turn remains the existing durable transaction owner.

## N10 boundary — explicitly not implemented here

N09 only persists the identity and current wait cursor and maps F7 lifecycle. It does **not**:
- advance game time or run a scheduler;
- execute a Delay/Repeat continuation or re-evaluate a due condition;
- consume a wait cursor to resume a process on a later turn;
- perform cross-turn stage settlement or resource/time accounting;
- add a wall-clock timer, background worker, new endpoint or second state writer.

Those are N10 responsibilities. The persisted wait boundary is a handoff contract, not evidence that N10 execution exists.

## Implementation and test coverage

Production integration spans:
- `apps/api/app/domain/narrative_dsl.py` and `apps/api/app/services/npl_dsl_compiler.py`: reviewed F7 goal binding and fingerprint/scope checks.
- `apps/api/app/schemas.py`: typed wait/process records, WorldState v18 field and F7 identity/evidence/status invariants.
- `apps/api/app/services/npl_program_lifecycle.py`: deterministic identity, started-root filtering, start/pause/resume/terminal projection, definition pinning and F3 transition validation.
- `apps/api/app/services/state_transition.py`: F3-authorized reconciliation entry.
- `apps/api/app/services/turn_coordinator.py`: same-turn Saved/Ephemeral integration after F7 reconciliation, with original reservations retained.
- `apps/api/tests/test_npl2_n09_lifecycle.py` and `apps/api/tests/test_ure2_schema_migration.py`: focused lifecycle, saved/ephemeral and migration regressions.

The N09 focused file now collects **20 cases** covering reviewed binding/fingerprint/scope, waiting-process creation, immutable start evidence, F7 progress, ambiguous and unbound threads, definition change/missing, stalled/dormant pause, all terminal outcomes and aftermath, exact terminal outcome/aftermath validation on saved-state load, duplicate observations, terminal-goal non-resurrection, v17 migration, Saved/Ephemeral parity, durable session projection, activation replay filtering and request replay rejection.

## Required read-only Windows local acceptance

Run from `D:\\BaiduNetdiskDownload\\Project Eden\\apps\\api` against the exact frozen SHA in a detached worktree. Use only synthetic fixtures, temporary SQLite, fake/mock providers; do not open or mutate the original user workspace or real saves.

1. N09 full focused behavior:
   `python -m pytest -q tests/test_npl2_n09_lifecycle.py`
2. N08 waiting/composition consumer regression:
   `python -m pytest -q tests/test_npl2_n08_composition.py`
3. N06/N07 typed binding and condition/activation regression:
   `python -m pytest -q tests/test_npl2_n06_typed_dsl.py tests/test_npl2_n07_conditions.py`
4. F7 thread invariants and lifecycle regression:
   `python -m pytest -q tests/test_story_threads.py`
5. Save/migration regression affected by WorldState v18:
   `python -m pytest -q tests/test_ure2_schema_migration.py tests/test_f3_save_lifecycle.py`

For each command, report exact tested SHA, command, exit code, collected/passed/failed/skipped counts and failure log. All five groups must exit 0 with zero failures; no skips are expected in the focused N09 cases. If a failure is found, return the exact failing test and log to the same ChatGPT development chat for a scoped fix and a new SHA. Do not repair in OpenCode.

No default full backend suite, frontend build, GitHub Actions, real provider, real player save or N10 continuation test is required for this N09-only candidate. N09 remains **not locally accepted** until the user supplies the exact-SHA Windows results.


## 2026-12-06 — first Windows report and scoped test-fixture repair

- User-forwarded OpenCode result for implementation candidate `cf96c049db9199f76598503135e0ae639c47dd7c`: N09 17 passed / 2 failed / 1 error. Other groups passed on that SHA: N08 47, N06/N07 115, F7 52, migration/F3 22.
- Both failed parameter cases were invalid test fixtures, not production defects: the test directly changed a goal-rooted `StoryThreadRecord` to `merged` or `split` without constructing the reciprocal F7 lineage required by the unchanged WorldState validator. A merged parent must point to exactly one merge child with two reciprocal parents; a split parent must be a valid two-goal merge thread with exactly two reciprocal split children. Production lineage guards remain unchanged.
- The parity test's `offline` argument was unresolved because this test module had not imported the shared pytest fixture. It now imports the same `offline` fixture used by the N08 and F7 consumer tests. The test still exercises both real HTTP consumers: `/api/game/turn` and `/api/sessions/{id}/turns`, then checks identical persisted process identity and replay rejection.
- Repair on the same branch: `fbd8ad3a2fa2d192a09abbb18a45a248e9a60780`. Only `apps/api/tests/test_npl2_n09_lifecycle.py` changed from the failed candidate. Added valid reciprocal merge/split graph construction with two real goal identities, accepted synthetic evidence, exact parent/child links and timeline alignment; split children retain their own goal-specific evidence. No production file, validator, or test deletion/skip was changed.
- Minimal recheck on exact repair SHA from `apps/api` in detached read-only Windows worktree:
```powershell
python -m pytest -q tests/test_npl2_n09_lifecycle.py
```
  This re-runs all 20 N09 cases, including both repaired lineage cases and the real Saved/Ephemeral parity consumer. Require exit 0, 20 passed, zero failed/errors/skips. The other four groups above passed on the previous SHA and no production source changed in this repair; rerun them only if OpenCode's complete review finds a relevant regression or the N09 run exposes one.
- No GitHub Actions, full backend suite, real provider or real player save. The repair SHA remains **NOT LOCAL_ACCEPTED** until its exact-SHA N09 command passes.


## 2026-12-06 — second Windows report and fingerprint-order repair

- User-forwarded exact-SHA result for `502560b8a8e2e9dde2429597bd4d736f45df3175`: N09 18 passed / 2 failed / 0 errors; Saved/Ephemeral parity passed. The two failures were the valid-lineage merged/split cases, both rejected by `_validate_pinned_wait_boundary` with `N09 wait cursor owner fingerprint is stale`.
- Independent source trace: `npl_dsl_compiler.py` includes the complete authored character/goal identity set in `world_contract` before computing each program fingerprint (not only the root program's explicitly bound goal). The merged/split fixtures added Ivy and Ivy's goal **after** `_seeded_waiting_case()` had compiled the root and minted its wait cursor. F3 then correctly recompiled the now-changed world definition and rejected the stale fingerprint. This is a fixture ordering defect; the production fingerprint pinning and stale-cursor guard are correct.
- Repair SHA: `f7f57dc8ebd8023d4d0e212e987e16e392493b32`. Only `apps/api/tests/test_npl2_n09_lifecycle.py` changed (9 additions / 4 deletions). `_seeded_waiting_case(include_ivy=True)` now adds all lineage participant identities/goals and evidence before calling `compile_world_programs` and creating the observation. Both merged and split cases use this setup; the later graph construction is unchanged. Production `npl_program_lifecycle.py`, compiler fingerprint logic and all security guards are byte-for-byte unchanged. No test removed/skipped.
- Minimal exact-SHA Windows recheck from `apps/api`, detached read-only worktree:
```powershell
python -m pytest -q tests/test_npl2_n09_lifecycle.py
```
  Require exit 0, 20 passed, zero failed/errors/skips. This includes the two legal F7 lineage transitions, Saved/Ephemeral HTTP parity, persisted session projection and HTTP 409 replay check.
- Prior four groups on `cf96c049` and parity on `502560b8` remain historical evidence only; they do not constitute acceptance of `f7f57dc`. N09 remains **NOT LOCAL_ACCEPTED** until the exact-SHA recheck is returned. No Actions, full suite, real provider or real save.


## 2026-12-06 — F7/N09 atomic lifecycle integration repair

- OpenCode reported the test-only helper was serializing an intermediate state after F7 marked a thread `merged`/`split` while the corresponding N09 record still said `active`. The WorldState guard correctly rejects that state. More importantly, source inspection found the same ordering in production: `turn_coordinator` called F7 reconciliation first, and `apply_story_thread_reconciliation` immediately ran full `WorldState.model_validate`; its exception handler then preserved the old F7 threads, preventing N09 from seeing the terminal transition.
- Production repair: `apply_story_thread_reconciliation(..., defer_npl_reconciliation=True)` now validates F7 lineage and all ordinary WorldState constraints while temporarily omitting only the N09 projection. It reattaches the unchanged N09 records as an in-transaction intermediate. The coordinator explicitly opts into this mode, then immediately calls `apply_npl_program_instance_reconciliation`; that path maps the same F7 terminal thread to N09 `terminal/superseded` and performs the final full WorldState validation. The intermediate object is never returned as an accepted turn. Non-coordinator callers retain the original fully validated default behavior.
- New real F3 integration test `test_n09_real_f3_merge_and_split_reconcile_active_process_atomically`: uses actual `apply_with_outcome`, accepted event IDs/receipts, real `apply_story_thread_reconciliation` and real `apply_npl_program_instance_reconciliation`. It creates a live N09 process on a goal thread, performs an accepted shared occurrence that creates an actual F7 merge, verifies the parent process becomes `superseded`, starts a process on the merged thread, then performs accepted causal child events that create an actual F7 split and verifies that process also becomes `superseded`. Both final states pass full `WorldState.model_validate`. The Saved/Ephemeral HTTP parity test also instruments the actual coordinator call and asserts both paths pass `defer_npl_reconciliation=True`, while preserving session persistence and HTTP 409 replay checks.
- The parameterized fixture-only terminal projection tests now exercise the same deferred F7→N09 service seam; their manually constructed intermediate graphs are no longer serialized before N09 reconciliation.
- Code candidate: production implementation commit `7eeb1dd114061c1f35528d935759c9dd62a72a53`; coordinator wiring commit `1021fd3fe2610fc86e4bb6d0acb9436da8f7741f`; real F3 integration test commit `73f23b351eeef92b46646febd14cd9ead46d3214`; latest test HEAD `56cb6804941efc3bd72b972c0333ac8912f11b6e` additionally asserts both Saved and Ephemeral coordinator paths request deferred F7 validation. Changed production files: `apps/api/app/services/state_transition.py` and `apps/api/app/services/turn_coordinator.py`; test file: `apps/api/tests/test_npl2_n09_lifecycle.py`. No schema guard, fingerprint guard, lineage validator, replay guard or HTTP authorization guard was weakened; no test removed/skipped.
- Exact-SHA local recheck required:
```powershell
python -m pytest -q tests/test_npl2_n09_lifecycle.py
python -m pytest -q tests/test_story_threads.py
```
  N09 now has 21 expected collected cases (20 prior cases plus the actual F3 merge/split transaction integration test). Require N09 21 passed, and F7 suite clean. The production change touches the F3 reconciliation boundary, so rerun `tests/test_story_threads.py` as a targeted cross-regression. Do not run the full backend suite or GitHub Actions. This candidate is **NOT LOCAL_ACCEPTED** until exact-SHA Windows results return.


## 2026-12-06 — formal test collection repair and coordinator-level terminal/rollback coverage

- The user-forwarded Windows run on 862c5775e486a2618747209d4ed57328d39fdb4c did **not collect** N09: the test module imported newly_accepted_event_ids from state_transition, while its actual definition is app.services.narrative_consistency. The import now points to the defining module.
- The seven-case pytest.mark.parametrize block for F7 pause/terminal projection had been attached to test_n09_real_f3_merge_and_split_reconcile_active_process_atomically instead of test_n09_projects_all_f7_pause_and_terminal_outcomes_without_rebinding. It is now attached to the latter. The real Merge/Split integration test is a single test again. No production validation or guard was changed.
- Added test_n09_real_resolved_goal_flows_through_saved_and_ephemeral_coordinator: starts a real waiting process through both HTTP paths, then submits an accepted F3 completion event and goal update. It asserts the canonical F7 thread becomes resolved, the same N09 process becomes terminal/resolved, the wait cursor clears, aftermath points to the exact accepted completion event, and Saved/Ephemeral final snapshots match.
- Added test_n09_failure_after_real_f7_resolution_rolls_back_saved_and_ephemeral_turns: injects failure only at the N09 reconciliation seam after the real F7 reconciler has produced a resolved candidate. Both HTTP paths must return 409; the saved WorldState, F7 thread, active N09 process, history, turn count, runtime metadata and database generation must remain unchanged. This is failure injection at the consumer boundary, not a production guard relaxation.
- The test module now contains 17 test functions and **23 expected collected cases** (the seven-case projection matrix contributes six additional cases). This is a source-level count only; it is not a pytest collection or pass result.
- Latest test-only candidate: f21264da4e5762395c61c3ed6a3f0772f458b8f1. Production files are unchanged from 56cb6804941efc3bd72b972c0333ac8912f11b6e. At exact final SHA `2fa2cd431818fc3fd9acf5fc2104214b5cfac3d9`, OpenCode Windows local acceptance passed N09 23, F7 52, N08 47, F3 save 11, N06 63 and N07 52: 248 passed total, zero failures and zero skips. The accepted scope is finite: Saved/Ephemeral HTTP resolved and injected 409 rollback passed; Merge/Split passed through real F3 service-level reconciliation, not full HTTP end-to-end. Abandoned full F3 path, concurrent processes, real provider/saves, full backend and N10 remain unverified. No blocking reproducible product defect was found. N09 is **LOCAL_ACCEPTED (finite scope)**.

Required exact-SHA Windows detached-worktree recheck from apps/api:

```powershell
python -m pytest -q tests/test_npl2_n09_lifecycle.py
python -m pytest -q tests/test_story_threads.py
python -m pytest -q tests/test_npl2_n08_composition.py
python -m pytest -q tests/test_f3_save_lifecycle.py
```
Also rerun the N06/N07 typed DSL group and schema migration group if the N09 run exposes related failures. Report exact collection and outcomes; no probe or CI result substitutes for this local run.


## 2026-12-06 — canonical accepted event aftermath assertion repair

- User-forwarded Windows run for `886df22020ff3c5d748a9602cbe9b423a3585930`: N09 22 passed / 1 failed. The only failure was the new real resolved Saved/Ephemeral coordinator case. Both API snapshots matched; F7 was `resolved`; N09 was `terminal/resolved`; the wait cursor was cleared. The mismatch was only the expected aftermath ID: actual `turn-6-n09-goal-completed`, raw proposed alias `n09-goal-completed`.
- Source trace: F3 accepts and canonicalizes authored event IDs into turn-scoped IDs. `accepted_effect_links` and F7 goal evidence use the canonical accepted event. `story_threads._latest_progress_event` chooses the exact current F7 progress evidence, persisted as `StoryThreadRecord.last_progress_event_id`. `npl_program_lifecycle.apply_npl_program_instance_reconciliation` then copies that reference into `last_transition_event_ids` and terminal `aftermath_event_ids`. The production chain is consistent; the test's raw alias expectation was wrong.
- Test-only repair SHA: `c2b81edcec623e7c664f2a44c1787ba292d0ac3a`. The test now locates exactly one accepted event with canonical ID `turn-6-n09-goal-completed`, current turn index and expected summary, then asserts F7 `last_progress_event_id`, N09 `last_transition_event_ids` and N09 `aftermath_event_ids` all equal that exact accepted event ID. This strengthens provenance assertions rather than weakening them.
- No production file changed. Existing F7/N08/F3 evidence forwarded by the user remains 52/47/11 passed; it is predecessor/regression evidence, not N09 acceptance. Candidate remains **NOT LOCAL_ACCEPTED** until the full exact-SHA N09 test file and required adjacent regression groups pass on Windows. No GitHub Actions or probe substitutes for that.


## Final finite acceptance — 2026-12-06

- Exact accepted code/test SHA: `2fa2cd431818fc3fd9acf5fc2104214b5cfac3d9`.
- OpenCode report: `work/eden-n09-recheck-2fa2.md`.
- Windows local matrix: N09 23 + F7 52 + N08 47 + F3 save 11 + N06 63 + N07 52 = **248 passed**, 0 failed, 0 skipped.
- The diff from `886df22020ff3c5d748a9602cbe9b423a3585930` to `2fa2cd431818fc3fd9acf5fc2104214b5cfac3d9` changes tests and documentation only; production is unchanged. The aftermath test asserts one exact accepted canonical event and equality across F7 progress, N09 transition and aftermath references.
- Real Saved/Ephemeral HTTP goal resolution and failure-injection 409 rollback passed. The rollback preserves saved WorldState, history, turn count, runtime metadata and database generation.
- Real F3 service-level Merge/Split reconciliation passed; this is **not** an HTTP end-to-end Merge/Split claim.
- Not tested: real F3 abandoned full path, HTTP Merge/Split end-to-end, concurrent processes, real provider, real player saves, full backend suite, and N10.
- Review found no blocking reproducible product defect. Minor non-blocking limitations: turn-6 canonical event ID is fixture-specific; old handoff/count drift is corrected here.
- N09 status: **LOCAL_ACCEPTED — finite scope only**. N10 remains separate and starts from this exact accepted checkpoint.
