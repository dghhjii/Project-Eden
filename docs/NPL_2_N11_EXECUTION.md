# NPL2 N11 — Multi-event Relations

Status: **REPAIR CANDIDATE — 37dc9ad and 67fd275 local checks failed; next candidate awaits focused story_threads self-test and fresh local acceptance**
Branch: `feature/npl2-n11-multi-event-20261206`
Base: N10 finite LOCAL_ACCEPTED candidate on `feature/npl2-n10-cross-turn-scheduler-20261206`
Contract: `docs/NPL_2_ARCHITECTURE.md` §5, §8 N11 row and §9 negative/long-run requirements.

## Functional boundary

N11 supplies one bounded multi-event relation view over already F3-accepted facts:

- **Cause**: reuse the exact direct `caused_by_event_ids` evidence and F7 E01 retained-event semantics. No text, location, participant similarity, transitive closure or missing-edge inference.
- **Reinforce / inhibit**: persist a relation only when a newly accepted NPC goal update is directly caused by the prior accepted goal evidence and changes the same canonical goal's progress/status in a direction that N07 can consume. Progress is monotone under the existing F3 contract; inhibition is represented by a valid status transition (for example active → suspended/failed), not by inventing negative progress.
- **Merge / split**: reuse F7's existing accepted shared-occurrence and direct-causal-fork rules, durable reciprocal StoryThreadRecord lineage and F3 validation. N11 does not create a parallel lineage owner.

This is a director-only planning projection. It does not grant actor knowledge, force an actor decision, create an event, alter a goal, or mutate URE mechanics by itself. The shared-state effect is the accepted NPC goal condition state; actual effects continue through existing F2/F3 and N07/N09/N10 consumers.

## Durable relation contract

`WorldState.npl_event_relations` is a schema-v19 durable field. Version-18 snapshots strip any same-named unknown extension and migrate to v19 with an empty relation ledger, while preserving accepted N10 process instances and F7 threads. Each reinforce/inhibit record contains:

- stable deterministic identity and canonical F7 thread/goal binding;
- exact source and target event IDs;
- before/after goal progress and status;
- the accepted target turn.

F3 recomputes the ledger from invocation-local `accepted_effect_links`, the current newly accepted event IDs, the prior canonical goal record, and the retained direct causal edge. Client-supplied relation rows are never trusted as new facts. Records are bounded to 16 per thread and 256 globally, evicted oldest-first deterministically, and pruned whenever either referenced event leaves the existing 200-event ledger or the canonical F7 thread leaves its bounded thread set. No event or relation is reconstructed after pruning.

Cause remains derived from the existing event causal field. Merge/split remain persisted F7 lineage. The director receives one combined bounded relation context with explicit relation kinds and policy text. Reinforce/inhibit rows are projected only while their target event remains the canonical goal's current last evidence and their recorded after-progress/status still matches the goal snapshot; older ledger rows remain bounded audit history but do not masquerade as current effects. NPC-facing knowledge projections are unchanged.

## Implementation files

- `apps/api/app/schemas.py`: typed immutable relation record, bounded WorldState field, reference/causality/owner checks, legacy default.
- `apps/api/app/services/npl_multi_event.py`: deterministic direction classification, F3 recomputation, bounded retention and director relation projection.
- `apps/api/app/services/state_transition.py`: F3-owned same-turn reconciliation and pruning with the accepted event window.
- `apps/api/app/services/prompt_builder.py`: director-only cause/effect and F7 lineage context with explicit policy.
- `apps/api/tests/test_story_threads.py`: actual accepted positive/negative goal transitions, no-cause/private/no-joint-witness/unchanged negatives, save/reload, old-save default, per-thread/global bounds, event pruning, forged-ledger replacement, F7 merge/split, director relation-kind separation and Saved/Ephemeral director consumption.
- N07 objective-condition checks isolate the goal-condition evaluator from unrelated N05 fixture definitions; production N05 validation and authority guards remain unchanged.

## Local acceptance matrix

Run from `apps/api` on one frozen SHA in a detached worktree. OpenCode is read-only; no source edits, commits, pushes, Actions, real provider, real player save or default full backend suite.

1. **N11 + F7 graph/lineage** — `pytest -q -p no:cacheprovider tests/test_story_threads.py`
   - exact direct cause only;
   - reinforce on progress increase / completion;
   - inhibit on accepted suspension/failure status;
   - no cause, no joint witness, private source, unchanged goal state;
   - relation identity, old-save default, save/reload, 16/thread and 256/global caps;
   - event-prune cleanup and no resurrection;
   - F3 canonical recomputation against forged client-supplied relation rows;
   - existing F7 shared occurrence, causal fork, merge/split, terminal monotonicity and Saved/Ephemeral director consumption.
2. **Cause semantics** — `pytest -q -p no:cacheprovider tests/test_event_semantics.py`
   - direct accepted causal edges remain bounded, ordered, jointly known and fail closed.
3. **N05 authority / N07 / N08 consumers** — `pytest -q -p no:cacheprovider tests/test_npl2_n05_constraints_scheduling.py tests/test_npl2_n07_conditions.py tests/test_npl2_n08_composition.py`
   - N05 dedicated-authority and no-op guards remain intact; actual goal progress/status remains the N07 condition source; no inferred condition truth or composition regression.
4. **N09 / N10 interaction** — `pytest -q -p no:cacheprovider tests/test_npl2_n09_lifecycle.py tests/test_npl2_n10_scheduler.py`
   - process-to-thread identity, terminal behavior, due cursor, Saved/Ephemeral and atomic persistence remain unchanged.
5. **F3 session transaction** — `pytest -q -p no:cacheprovider tests/test_session_turn_atomicity.py`
   - Saved/Ephemeral relation projection parity, rollback and duplicate request behavior.
6. **Database backup/restore** — `pytest -q -p no:cacheprovider tests/test_backup_restore.py`
   - SQLite backup restore round-trip and invalid/future/oversized backup rejection without changing live data.

Record exact candidate SHA, command, exit code, pass/fail/skip, elapsed time and logs. No N11 acceptance until all required commands pass. Do not run the default full backend suite.

## Follow-up repair after 67fd275

OpenCode verified exact HEAD `67fd27530104962ab3d0b720f8d615601a38cdd9` in a clean detached worktree. The user-reported focused rerun found:
- `test_n11_does_not_infer_reinforcement_from_correlation_or_text[no_joint_witness]`: 1 failed / 3 passed; F3 acceptance emitted warnings because the test used an invalid participant identity / witness setup.
- `test_n11_reinforcement_changes_real_n07_objective_condition`: 1 failed / 1 warning; the N07 assertion fixture and F3 transition did not use one consistently sanitized world.
- `tests/test_event_semantics.py`: 13 passed. This is not a complete N11 acceptance result; other groups were correctly stopped.

Repair on the same branch:
- The no-joint-witness fixture now uses the real protagonist ID `hero`, seeds a valid source event witnessed by `mira` and `hero`, and creates a target event in which `hero` participates while `mira` is present and knows the event but does not participate. The ordinary F3 helper still requires accepted status and zero warnings; the N11 guard still requires the goal owner to be a target-event participant.
- The reinforcement/N07 test now creates the seed state, installs the N07 program, applies the accepted completion event, and evaluates the completed objective against the same N05-sanitized fixture world. It additionally asserts the authoritative goal status/progress, revision, retained target event and owner visibility before checking the actual N07 TRUE branch.
- No production file, N05 validator, authority guard, or no-op guard was changed.

Latest source/test commit before documentation update: `53974b8568c904ee643f0b5823c1ef63e2b9d085`. No local pytest execution is available in this chat, so this candidate is **not self-tested and not frozen for OpenCode acceptance yet**. Do not rerun the local matrix until the author-side focused test has actually run; never infer a pass from static inspection.

## Explicit exclusions

No N12 adaptive director, no N13 dynamic recipe/JEV proposal, no real provider, no arbitrary event graph/VM, no extra event database, no new scheduler/clock, no actor knowledge expansion, no forced player/NPC outcomes, no change to the 200-event cap, and no retroactive reconstruction of pruned evidence.
