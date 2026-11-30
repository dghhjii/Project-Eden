# F2.4-D NPC Facade Migration Audit

**Date:** 2026-12-01  
**Main baseline:** `111d2da82fd759f6532383c4c465769f9d4d8ef6` (after PR #72).  
**Status:** F2.4-D facade migration is complete and merged. Current task is F2.4-E deterministic replay / atomicity tests.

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

PR #72 merged at `111d2da82fd759f6532383c4c465769f9d4d8ef6`. Exact PR CI [46478089734](https://github.com/dghhjii/Project-Eden/actions/runs/46478089734): API 513 passed / 1 warning; Web and Windows succeeded. Post-merge main CI [46478539646](https://github.com/dghhjii/Project-Eden/actions/runs/46478539646) passed all three jobs.

## NPC interaction facade boundary (PR #72, merged)

- Only non-protagonist NPC actors are delegated to `ActionExecutor` / `InteractionActionHandler`.
- Protagonist-initiated interactions remain on the player compatibility path.
- Actor, target, location, and start-of-turn co-presence are resolved from backend state. For the unique protagonist, `WorldState.current_location_id` is authoritative for interaction actor / target / witness presence; it overrides any NPC schedule entry and is scoped to this interaction facade only.
- Model-selected cause aliases are resolved to canonical event IDs by the backend causal resolver. Only the validated canonical IDs are supplied as trusted `ActionRequest.evidence_event_ids`.
- For non-protagonist NPC actors, shared F2.3 precondition validation independently verifies that every action participant knows the evidence. A cause known only by the actor is rejected.
- Protagonist-initiated interactions remain on the legacy player compatibility path and are not relabeled as NPC actions. That path retains its existing causal-knowledge compatibility behavior, while the same-turn / pre-existing-future-event boundary remains strict; this difference is explicit and remains part of the F2.4-E behavior-equivalence audit.
- The interaction handler must return a candidate snapshot identical to its input snapshot. The facade owns the accepted interaction event, participant / witness knowledge, NPC memories, and turn metadata.

## Protagonist presence and source boundary

The protagonist is a player actor, not an NPC. The interaction facade builds a local presence view that replaces any schedule-derived protagonist entry with the authoritative `WorldState.current_location_id`. This lets NPCs interact with the player and lets the player be recorded as a witness without adding the protagonist to the global NPC presence map or changing group / plan presence semantics.

The protagonist actor remains on the legacy player acceptance path. The NPC InteractionActionHandler and its NPC source checks apply only to non-protagonist actors. Do not infer that the player path has already migrated to the NPC handler or silently change its historical causal-knowledge semantics; F2.4-E must compare this compatibility path separately.

## Same-turn evidence boundary

For NPC interaction requests, the trusted same-turn set contains only events that:

1. Were absent from the `initial_event_ids` snapshot at entry to this `apply_state_delta()` invocation.
2. Were successfully accepted and appended earlier in the same invocation.
3. Have `event.turn_index == turn_index` for the current application.

Pre-existing future events are rejected before cause resolution and are never added to the trusted set. The shared validator also receives the narrow accepted-ID set and exact application turn. This is not a general future-event bypass.

## Regression coverage

- `test_npc_interaction_facade_migration_audit.py`: NPC interaction delegation, candidate immutability, player-to-NPC same-turn causal chain, pre-existing future-event rejection on both actor paths, shared-knowledge rejection, protagonist compatibility, and authoritative protagonist current-location presence as actor / target / witness.
- `test_npc_plan_facade_migration_audit.py`: plan progress, travel candidate acceptance, same-turn interaction-to-plan chain, pre-existing future-event rejection, travel-capacity fail-closed behavior, and protagonist compatibility.
- `test_group_facade_migration_audit.py`: group causal-chain audit now includes the delegated interaction as the first accepted event.
- Existing interaction and plan handler unit tests remain unchanged.

## Historical validation before documentation handoff

PR #72 code head `cd84358f3aaa6f51f2b273503a1a49565deff5b7`:

- API: **510 passed, 1 warning**.
- Push workflow [46475642886](https://github.com/dghhjii/Project-Eden/actions/runs/46475642886): API / Web / Windows all successful.
- Follow-up hardening adds authoritative protagonist current-location actor / target / witness coverage and keeps the interaction-only presence view separate from NPC schedule consumers. The resulting code-and-documentation head must pass all three required checks before PR #72 is marked ready for review.
- PR #72 currently has no review submissions or unresolved review threads.

## Out of scope

- No WorldState schema, SQLite schema, or save-format changes.
- No provider / JEV / model integration changes.
- No RulePackage DSL or F3 StateTransitionService changes.
- No direct SQLite access from handlers.
- No persistence of candidate snapshots.
- No F3 duplicate application of F2.4 candidate effects.

## Current task: F2.4-E

PR #72 is merged at `111d2da82fd759f6532383c4c465769f9d4d8ef6`. The active task is deterministic replay, atomic rollback, trusted-seed reproduction, and cross-genre legacy / new behavior equivalence. Keep the work test-first; do not start F3 or persist handler candidates directly.

## F2.4-E explicit compatibility replay supplement

PR #73 is merged at `3e487c0d0f201f9101580bbc3c90eafcdf808f61`, exact-head API 517 passed / 1 warning, Web and Windows successful; main workflow 46483022877 successful. The supplement adds a 12-case parameterized replay matrix in `test_npc_interaction_facade_migration_audit.py`: both paths accept shared past causes, the protagonist compatibility path retains either-participant knowledge while the NPC handler requires both participants to know the cause, and both reject unknown-to-participants and pre-existing future evidence (exact application turn and later). Repeated applications compare the complete JSON snapshot and warnings; inputs, accepted-event cause references, event-linked memories, clock and rejected side effects are checked. Existing same-invocation accepted-event tests remain unchanged. No production changes. Pending exact-head CI; F3-A remains next after acceptance.

## Legacy direct StateDelta evidence boundary (#75)

PR #74 exact-head API 529 passed / 1 warning and all CI checks passed; merged `14b4f58cb2d5868688f1ab14c49fa7c6a1c8461c` and main workflow 46534035142 passed all three jobs. Subsequent source audit found legacy generic event causes and direct plan status/creation, memory, goal, task and NPC relationship updates lacked a consistent future-evidence guard. Test-only PR #75 head `f1ea3690d77fc53b401098df4af71ea379de5833` reproduced three failures (531 passed / 3 failed). Fix adds invocation-scoped eligibility for the actual resolved event: pre-existing record turn <= authoritative input turn, or newly accepted ID with exact application turn. Invalid generic causes are discarded (legacy behavior); evidence-required updates are rejected. Valid history and accepted same-invocation events retain original semantics. No schema, SQLite, provider, or typed handler changes. Final head CI is pending. Internal malformed snapshot ID collisions / travel causality and comprehensive event acceptance are still F3-C work; this is not a claim of F3-C completion.
