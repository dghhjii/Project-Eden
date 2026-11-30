# F2.4-D NPC Facade Migration Audit

**Date:** 2026-12-01  
**Main baseline:** `0bd77a8fb98ade560bf1fea03c63e5fa2c801cc6` (after PR #71).  
**Current work:** PR [#72 — NPC interaction facade](https://github.com/dghhjii/Project-Eden/pull/72) is open and awaiting review. Not merged.

## Completed F2.4-D facade slices

- PR [#68](https://github.com/dghhjii/Project-Eden/pull/68): player RulePackage facade; merged at `152a2290f5e7f18d3db4e0795e1ceb138d57818d`.
- PR [#70](https://github.com/dghhjii/Project-Eden/pull/70): group-operation facade; merged at `d181b7de82fe80640a7f5d71d4684f3503390ea0`.
- PR [#71](https://github.com/dghhjii/Project-Eden/pull/71): NPC plan facade; merged at `0bd77a8fb98ade560bf1fea03c63e5fa2c801cc6`.

PR #71 intentionally contains only NPC plan delegation. Its final commit `0e084d0580371c0d214fa583785fc0b79fda4343` records the explicit split of NPC interaction facade work into the next PR. Do not re-add interaction code to #71.

## NPC plan facade boundary (merged in #71)

- Non-protagonist NPC plan steps use `ActionExecutor` / `NpcPlanStepHandler`.
- Protagonist-owned plans remain on the existing player compatibility path; the protagonist is not relabeled as an NPC.
- The handler calculates only plan status / current step, step status / progress, and optionally one unaccepted travel departure record on a private candidate snapshot.
- The facade owns accepted events, cause IDs, witness knowledge, NPC memories, departure-event linkage, update metadata, and turn advancement.
- Candidate state is rejected if any unrelated plan, event, memory, time, or world-state field changes.

PR #71 merge CI [46474779542](https://github.com/dghhjii/Project-Eden/actions/runs/46474779542): API 504 passed / 1 warning; Web and Windows succeeded.

## NPC interaction facade boundary (PR #72)

- Only non-protagonist NPC actors are delegated to `ActionExecutor` / `InteractionActionHandler`.
- Protagonist-initiated interactions remain on the player compatibility path.
- Actor, target, location, and start-of-turn co-presence are resolved from backend state.
- Model-selected cause aliases are resolved to canonical event IDs by the backend causal resolver. Only the validated canonical IDs are supplied as trusted `ActionRequest.evidence_event_ids`.
- Shared precondition validation independently verifies that the action participants know the evidence. A cause known only by the actor is rejected.
- The interaction handler must return a candidate snapshot identical to its input snapshot. The facade owns the accepted interaction event, participant / witness knowledge, NPC memories, and turn metadata.

## Same-turn evidence boundary

For NPC interaction requests, the trusted same-turn set contains only events that:

1. Were absent from the `initial_event_ids` snapshot at entry to this `apply_state_delta()` invocation.
2. Were successfully accepted and appended earlier in the same invocation.
3. Have `event.turn_index == turn_index` for the current application.

Pre-existing future events are rejected before cause resolution and are never added to the trusted set. The shared validator also receives the narrow accepted-ID set and exact application turn. This is not a general future-event bypass.

## Regression coverage

- `test_npc_interaction_facade_migration_audit.py`: NPC interaction delegation, candidate immutability, player-to-NPC same-turn causal chain, pre-existing future-event rejection on both actor paths, shared-knowledge rejection, and protagonist compatibility.
- `test_npc_plan_facade_migration_audit.py`: plan progress, travel candidate acceptance, same-turn interaction-to-plan chain, pre-existing future-event rejection, travel-capacity fail-closed behavior, and protagonist compatibility.
- `test_group_facade_migration_audit.py`: group causal-chain audit now includes the delegated interaction as the first accepted event.
- Existing interaction and plan handler unit tests remain unchanged.

## Validation before documentation handoff

PR #72 code head `cd84358f3aaa6f51f2b273503a1a49565deff5b7`:

- API: **510 passed, 1 warning**.
- Push workflow [46475642886](https://github.com/dghhjii/Project-Eden/actions/runs/46475642886): API / Web / Windows all successful.
- The project-status / roadmap / audit commit creates a new PR head; rerun all three required checks against that exact head before marking PR #72 ready for review.
- PR #72 currently has no review submissions or unresolved review threads.

## Out of scope

- No WorldState schema, SQLite schema, or save-format changes.
- No provider / JEV / model integration changes.
- No RulePackage DSL or F3 StateTransitionService changes.
- No direct SQLite access from handlers.
- No persistence of candidate snapshots.
- No F3 duplicate application of F2.4 candidate effects.

## Next task

After PR #72 is reviewed and merged, proceed to F2.4-E: deterministic replay, atomic rollback, trusted-seed reproduction, and cross-genre legacy / new behavior equivalence. Do not start F3 or persist handler candidates directly.
