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
