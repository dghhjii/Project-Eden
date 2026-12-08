# NPL2 N10 — Cross-turn Scheduler Execution

Status: **IN DEVELOPMENT — continuation implementation committed; local acceptance pending**  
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
- Saved and Ephemeral calls share the same turn coordinator. N10 effects are fed back through F7 and N09 before the turn candidate can be returned or comm## Current implementation

1. Deterministic due queue ordered by due minute, creation turn and process ID; at most eight due processes are considered per accepted turn. Oversized equal-deadline batches rotate by accepted turn so a fixed first-eight subset cannot monopolize the queue.
2. One process attempt per canonical F7 thread per accepted turn. Paused and terminal threads are not executed; N09 retains or clears their cursors through its existing lifecycle rules.
3. F4 accepted game time is the only due clock. A cursor remains untouched before its exact due minute; N10 never advances time or uses wall-clock timers.
4. The persisted boundary pins the root and temporal-owner fingerprints, node/child IDs, and a bounded outermost-to-innermost typed continuation path. F3/N09 validates every edge against the current N06 AST before persistence or consumption.
5. Sequence suffixes resume from the next child index. If another temporal node is encountered, N10 persists the next boundary and continuation frame instead of dropping the remaining path.
6. Nested program returns resume through the pinned parent Nested edge. Branch selection and Repeat stop conditions are re-evaluated against the current accepted game-state snapshot before executing the old child.
7. Repeat parents retain their maximum and stop predicate. Accepted iterations are recorded with monotone stage keys; remaining iterations are rescheduled from the current F4 minute plus the reviewed interval. No speculative prefix or Repeat probe is committed.
8. A Delay in a required Parallel leg can resume by replaying the entire required group from one pre-stage snapshot, preserving N08's same-snapshot observed-write merge. Nested child paths and single-iteration Repeat parents are supported; multi-iteration Repeat parents or replay that encounters another unresolved temporal boundary remain fail-closed and are never partially committed.
9. Due effects execute through N08's existing reviewed capability handlers. N10 only permits the exact due FIRE stage of an already accepted N05 schedule/watch; it cannot create, rewrite, cancel or accept a new schedule.
10. When a due stage accepts receipts, the shared Saved/Ephemeral coordinator re-runs F7 and N09 against the same candidate before F3 consumes the exact cursor and stage-key patch. Any late failure rolls back the whole turn. Accepted visible receipt summaries are projected into narration.
11. Same-turn receipts for the exact resumed subtree prevent duplicate execution. A blocked/unknown capability or unavailable director slot leaves the cursor due for a later accepted turn.
12. Save/restore retains the continuation path and stage ledger. Stale fingerprints, disconnected/forged edges, replayed stage keys, exhausted budgets, and unsupported Parallel shapes fail closed.

## Deliberate limits

- N10 does not commit speculative Sequence prefixes from the original N08 attempt. N08's existing atomic contract discards the entire speculative prefix when a later child waits. Only accepted state is persisted; N10 resumes the remaining suffix after the due child.
- A required Parallel Delay is replayed as one complete same-snapshot group, including nested Sequence/Branch/Nested child paths, provided the resumed path has no multi-iteration Repeat ancestor. If replay encounters another unresolved temporal boundary, or a multi-iteration Repeat would require partial group commits, the group remains due and fail-closed rather than partially executing.
- A process that requires a discretionary director slot remains due when no accepted local director context is available. N10 does not bypass F7 capacity or manufacture authorization.
- N10 considers at most eight due processes per accepted turn and at most one process per F7 thread. Excess processes remain persisted for subsequent turns.
- This branch has not yet received OpenCode local acceptance. GitHub commits and source-level checks are not a substitute for the local matrix.

## Current targeted test matrix (source added; not yet run locally)

File: `apps/api/tests/test_npl2_n10_scheduler.py`

- Real Saved/Ephemeral Delay due-minus-one, exact-due, persistence, F7 evidence and replay guard.
- Root Repeat stop-condition re-evaluation at the due boundary.
- Saved/Ephemeral late F3 patch failure rollback and exact retry.
- Repeat parent around Delay, including stop re-evaluation after the real due effect.
- Sequence suffix re-evaluation after the due child.
- Nested program continuation through the parent thread and both API entries.
- Branch re-selection against the due-turn snapshot.
- Atomic Parallel Delay replay from one common snapshot, including nested Sequence children and re-evaluation of an outer Branch before entering the Parallel group.
- F7 terminal cancellation and paused/resumed cursor retention.
- Eight-process due queue cap and equal-deadline fairness rotation.
- F3 rejection of a forged Sequence continuation index.
- Maximum one-day N05 schedule delay, exact due minute and no early fire (N05's own reviewed delay limit is 1,440 minutes; N06 Delay has a separate 10,080-minute ceiling).
- Terminal process history and save/restore integrity across 30 and 365 game-day advances.
- Multiple temporal boundaries in one Sequence, persisted and resumed on separate turns.

Directly affected regression file: `apps/api/tests/test_npl2_n08_composition.py`. Its exact response assertions now include the typed continuation frames for Sequence, Nested and Parallel wait observations. The previously reported eight U10 schema-count failures are outside this change and must remain separately attributed.

## Local acceptance matrix to run after candidate freeze

Run from the repository's `apps/api` directory. Do not run the full backend suite by default.

1. N10 complete focused suite (17 test functions, including Saved/Ephemeral turns, Delay/Repeat, nested/Sequence/Branch/Parallel continuation, queue fairness, F7 pause/terminal, forged cursor and long-run save/restore):
   `pytest -q tests/test_npl2_n10_scheduler.py`
2. Direct N08 compatibility and atomic-composition regression suite (includes the four exact-observation comparisons updated for continuation frames):
   `pytest -q tests/test_npl2_n08_composition.py`
3. Compiler, condition evaluator and N09 lifecycle integration:
   `pytest -q tests/test_npl2_n06_typed_dsl.py tests/test_npl2_n07_conditions.py tests/test_npl2_n09_lifecycle.py`
4. N05 due-FIRE owner behavior and shared turn-coordinator parity:
   `pytest -q tests/test_npl2_n05_constraints_scheduling.py tests/test_turn_coordinator.py`
5. F7/F3 canonical thread lifecycle and Saved-turn atomic commit:
   `pytest -q tests/test_story_threads.py tests/test_session_turn_atomicity.py`

For every command, record exact exit code, collected/passed/failed/skipped counts, elapsed time, and the candidate SHA. A test file that fails collection is not an executed N10 test. Do not claim acceptance until this matrix is run against one frozen SHA. The prior full-suite report's eight U10 schema-count failures are a separately identified N09-era baseline and are not a reason to weaken or skip the N10/N08 matrix.

## Current source files

- `apps/api/app/services/npl_program_scheduler.py` — new bounded due scheduler and F3 patch payload.
- `apps/api/app/services/npl_composition_executor.py` — exact persisted cursor resume via existing N08 executor.
- `apps/api/app/services/state_transition.py` — F3-owned monotone cursor/stage/effect-budget patch.
- `apps/api/app/services/turn_coordinator.py` — shared Saved/Ephemeral due scheduling, F7/N09 re-projection and visible accepted receipt projection.
- `apps/api/tests/test_npl2_n10_scheduler.py` — real API Delay, Repeat stop, restore and rollback/retry tests.
