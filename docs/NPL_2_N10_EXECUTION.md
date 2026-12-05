# NPL2 N10 — Cross-turn Scheduler Execution

Status: **IN DEVELOPMENT — first vertical slice committed; no local acceptance yet**  
Base: N09 finite-accepted checkpoint `5ed7cc186be1839b06853998623f4ab4e1380456`  
Branch: `feature/npl2-n10-cross-turn-scheduler-20261206`

## Contract and ownership

N10 consumes persisted N09 wait cursors only when the existing accepted F4 game clock reaches `due_minute`. It does not create a wall-clock scheduler, advance time independently, call a model provider per tick, or write a second world-state ledger.

- F4 remains the only game-time authority.
- N06 remains the compiler and fingerprint authority.
- N07 re-evaluates the reviewed stop/branch conditions against the current accepted snapshot.
- N08 remains the only reviewed capability executor and F3 proposal adapter.
- N09 remains the process identity/F7 lifecycle owner.
- F3 remains the state writer and validates cursor/stage-ledger consumption.
- Saved and Ephemeral calls share the same turn coordinator. N10 effects are fed back through F7 and N09 before the turn candidate can be returned or committed.

## First vertical slice implemented

1. Deterministic due queue ordered by due minute, creation turn and process ID; at most eight processes are considered per accepted turn. Remaining due cursors stay persisted.
2. Root Delay/Repeat cursor validation against the current compiled program, root fingerprint, exact temporal node and child.
3. Due check uses `op.clock(state)` after the accepted primary turn. A not-yet-due cursor is untouched.
4. A due direct Effect child executes through N08's existing `_Invocation` and F3 capability handlers. No caller/model-supplied node ID is trusted; the node comes from the pinned N09 cursor and revalidated compiled AST.
5. Repeat stop condition is re-evaluated before execution and after an accepted iteration. A remaining Repeat iteration is rescheduled at current game minute plus the reviewed interval, with the original maximum pinned.
6. F3 consumes the cursor through an immutable execution patch: expected cursor must match, stage key must be new, effect budget cannot increase, and the completed-stage ledger is append-only.
7. When a resumed stage accepts events, coordinator re-runs F7 and N09 against the same turn candidate before committing the N10 cursor patch. F7/N09 projection warnings reject the whole turn. Accepted visible event summaries are added to narration.
8. Same-turn owner receipt prevents a second stage execution; it leaves the cursor due for a later accepted game turn.
9. Paused F7 processes can retain a cursor; terminal processes clear it through N09. Unsupported nested/complex continuations remain queued with a warning rather than partially executing or rejecting the player's unrelated turn.
10. Injected N10 patch failure is covered by a Saved/Ephemeral HTTP rollback-and-retry test.

## Deliberate first-slice boundary

The current executor supports a temporal node that is the root of its reviewed program and whose child is one direct Effect. It does **not** yet persist a continuation stack for:
- temporal nodes nested inside a Nested program;
- Sequence prefixes/suffixes around a temporal node;
- temporal nodes inside Branch or Repeat child subgraphs;
- a sequence containing multiple temporal boundaries;
- parallel continuations spanning game-time boundaries.

These valid-but-not-yet-supported cursors are left due and reported; no prefix is executed and no cursor is consumed. Do not describe this first slice as full N10 completion.

The scheduler currently defers effects requiring a discretionary director slot. It does not bypass F7 capacity or manufacture a director authorization.

## Current tests added (not yet run locally)

File: `apps/api/tests/test_npl2_n10_scheduler.py`

- `test_n10_delay_waits_for_accepted_game_time_then_resumes_once_saved_and_ephemeral`: real Saved/Ephemeral HTTP turns, due-minus-one boundary, exact due execution, F7 evidence, persisted cursor restore, effect budget and no replay.
- `test_n10_repeat_rechecks_stop_condition_at_due_boundary_without_effect`: F3 time advance, not-due preservation, fresh Repeat stop evaluation at due time and cursor consumption without speculative effect.
- `test_n10_due_stage_failure_rolls_back_saved_and_ephemeral_then_retries_once`: injects failure at the F3 N10 patch boundary after the actual due effect candidate; both APIs return 409, saved snapshot/history/turn/runtime/database generation remain unchanged, and exact retry commits once.

Expected focused collection is three tests; this is a source-level expectation, not a pytest result.

## Required next implementation

1. Persist a bounded continuation stack for Sequence/Nested/Branch ancestors, including accepted stage keys and the next child index, so an initial wait does not silently lose earlier or later sequence legs.
2. Implement Repeat iteration commits and post-iteration scheduling for a repeatable reviewed effect; prove the exact maximum and stop predicate across several accepted turns.
3. Support multiple due processes with deterministic contention and no duplicate shared owner receipt; test queue cap and fairness.
4. Add HTTP coverage for nested/sequence Delay and Repeat, paused/resumed cursor restore, terminal cancellation, and injected late failure.
5. Keep unknown/stale proof fail-closed, maintain exact fingerprint and F7 accepted-event provenance, and verify no extra game-time advancement or double resource/cooldown charge.
6. Do not run full backend suite by default; OpenCode Windows acceptance runs the focused N10 matrix and directly affected N06/N07/N08/N09/F7/F3 regression groups after a frozen SHA is handed off.

## Current source files

- `apps/api/app/services/npl_program_scheduler.py` — new bounded due scheduler and F3 patch payload.
- `apps/api/app/services/npl_composition_executor.py` — exact persisted cursor resume via existing N08 executor.
- `apps/api/app/services/state_transition.py` — F3-owned monotone cursor/stage/effect-budget patch.
- `apps/api/app/services/turn_coordinator.py` — shared Saved/Ephemeral due scheduling, F7/N09 re-projection and visible accepted receipt projection.
- `apps/api/tests/test_npl2_n10_scheduler.py` — real API Delay, Repeat stop, restore and rollback/retry tests.
