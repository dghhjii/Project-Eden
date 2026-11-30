# F2.4-D NPC Plan / Interaction Facade Migration Audit

**Date:** 2026-12-01  
**Status:** PR [#71](https://github.com/dghhjii/Project-Eden/pull/71) is open and awaiting user review. It is not merged.  
**Base:** `main` after PR #70, `d181b7de82fe80640a7f5d71d4684f3503390ea0`.

## Scope

This audit covers the remaining NPC-facing facade slices in F2.4-D:

- NPC plan-step proposals in `StateDelta.npc_actions`.
- NPC interaction proposals in `StateDelta.npc_interactions`.

The player RulePackage facade is already merged in PR #68. The group-operation facade is already merged in PR #70. This change does not redesign the shared executor or alter persistence.

## Actor boundary

The typed plan-step and interaction handlers are NPC handlers. A uniquely identified protagonist is a player actor, not an NPC:

- Non-protagonist NPC plan steps and NPC-initiated interactions are delegated through `ActionExecutor`.
- Protagonist-owned plans and protagonist-initiated interactions retain their existing player compatibility path.
- A protagonist is never relabeled as `requested_by="npc"` to bypass shared actor/source validation.
- An NPC may interact with the protagonist as a target when authoritative presence and knowledge checks pass.

This preserves the F2.3 actor/source contract without broadening shared precondition rules or editing files outside the F2.4-D facade/test scope.

## NPC plan-step delegation

For non-protagonist NPCs, `apply_state_delta()` builds a trusted `ActionRequest`, adapts the legacy `NPCActionProposal`, validates shared preconditions, and delegates candidate execution to `NpcPlanStepHandler`.

The facade accepts only:

- The target plan's `status` and `current_step_id`.
- The target step's `status` and `progress`.
- For a travel step, exactly one newly proposed departure record.

The facade rejects any candidate change to unrelated state, events, memories, time, or other plans. After candidate validation, the facade remains responsible for the accepted `WorldEventRecord`, canonical cause IDs, witness knowledge, NPC memories, departure-event linkage, `created_turn`, `last_event_id`, `updated_turn`, and turn advancement.

## NPC interaction delegation

For non-protagonist NPC actors, `apply_state_delta()`:

1. Resolves actor, target, location, and start-of-turn co-presence from backend state.
2. Resolves model-selected cause aliases to canonical event IDs through the existing causal resolver.
3. Rejects any selected pre-existing future event before constructing the action request.
4. Supplies only the validated canonical cause IDs as `ActionRequest.evidence_event_ids`.
5. Delegates the typed interaction proposal to `InteractionActionHandler`.
6. Requires the handler candidate snapshot to be byte-for-byte equivalent at the JSON-model level to the input snapshot.
7. Creates the accepted interaction event and witness memories in the legacy facade.

The shared precondition validator independently checks that evidence is known to the action participants. A cause known only to the actor is not accepted as a shared interaction cause.

## Same-turn evidence boundary

For both NPC facade paths, the accepted same-turn set is derived from events that:

- Were absent from the `initial_event_ids` snapshot at entry to this `apply_state_delta()` call.
- Have already been appended by an earlier accepted action in this same call.
- Have `event.turn_index == turn_index` for the current application.

A pre-existing event with a future turn index is never included, even if its ID is supplied by a proposal. The handler receives the narrow trusted ID set and the application turn; it does not receive a general future-event bypass.

## Regression coverage

- `test_npc_plan_facade_migration_audit.py`: NPC plan progress, travel candidate acceptance, same-turn interaction-to-plan causal chain, pre-existing future-event rejection, travel-capacity fail-closed behavior, and protagonist player-path compatibility.
- `test_npc_interaction_facade_migration_audit.py`: NPC interaction delegation, unchanged handler candidate, player-to-NPC same-turn causal chain, pre-existing future-event rejection on both actor paths, shared-knowledge rejection, and protagonist player-path compatibility.
- `test_group_facade_migration_audit.py`: updated to include the now-delegated interaction as the first accepted event in the sequential same-turn chain.

## Validation snapshot before the handoff-document commit

At code head `89cafd9c640ba97060d3bc6f8e4cf1a3c33dd432`:

- API: **510 passed, 1 warning**.
- PR workflow [46473865353](https://github.com/dghhjii/Project-Eden/actions/runs/46473865353): API / Web / Windows all successful.
- Push workflow [46473857165](https://github.com/dghhjii/Project-Eden/actions/runs/46473857165): API / Web / Windows all successful.
- Review submissions: 0. Unresolved review threads: 0.
- The handoff-document commit changes the PR head; rerun all three required checks against the new exact head before marking the PR ready for review.

## Out of scope

- No WorldState schema or SQLite schema change.
- No save-format migration.
- No JEV / provider / model integration change.
- No RulePackage DSL or F3 StateTransitionService change.
- No direct SQLite access from handlers.
- No F3 duplicate application of candidate effects.
- F2.4-E deterministic replay, atomic rollback, trusted-seed reproduction, and legacy/new behavior equivalence remain pending.

## Next task

After PR #71 is reviewed and merged, proceed to F2.4-E in the blueprint order: deterministic replay, atomic rollback, and cross-genre legacy/new behavior equivalence. Do not begin F3 or persist handler candidates directly.
