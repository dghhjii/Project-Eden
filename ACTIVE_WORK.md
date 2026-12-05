# ACTIVE_WORK — URE2 U10 complete runtime

**Status: IN DEVELOPMENT — not a final candidate, not locally accepted.**
Last updated: 2026-12-05

## Current authoritative handoff

- Delivery branch: `feature/ure2-u10-chat-completion`.
- Preserved source baseline: `487efc918cf44bf70fa4b712b2622d6d57c26ce1` on `feature/ure2-u10-complete-runtime`.
- Latest implementation checkpoint before this handoff update: `6623cc13aa56911ee72a12eab79f7ed56f0f223a`.
- The user's Windows checkout remains clean on `acceptance/ure2-u10-487efc9` at the preserved baseline; `backup/eden-local-work-20261205` remains at `3c8e23259ccd9b54c12904d65d9f8c02f89c8fc8`. No local source or tests have been changed by this chat.
- Execution: one ordinary ChatGPT chat owns architecture and GitHub code changes. OpenCode is reserved for the user's Windows-local acceptance of one frozen, complete candidate. No Work/Workbench, no Codex task/credits, no parallel developer chats. GitHub is delivery/backup only; no manually triggered or awaited Actions.
- Scope is only the complete URE2-U10 composition runtime. U11, NPL2, F9, F10/F11 and organization-autonomy research are not included.

## Implemented in this branch since 487efc9

- Shared bounded static expansion of nested reviewed recipes for F5 review and F2/F3 execution. Expanded leaf nodes, branch identities, edge boundaries and transitive rule dependencies are namespaced and digest-bound.
- Repeated singleton nodes can pause at the 720-minute per-turn ceiling and resume from an exact completed-instance cursor; the reviewed recipe's cumulative elapsed ceiling is retained across turns.
- Saved-turn F3 persists the protected cursor and absolute shared-interval windows together. Checkpoint document v2 stores windows; v1 remains readable when no missing window is required. A legacy cursor that needs an absent parent window fails closed.
- Accepted branch decisions and skip sets survive a chunk boundary. Resume validation rejects inconsistent branch decisions, skipped nodes that were already completed, partial branch-source cursors, partial parallel groups and partial shared-interval groups.
- Parallel peers repeat against their own detached state and merge observed deltas once. Their shared clock is charged by the longest elapsed peer, not the sum.
- Mutually exclusive true/false branch alternatives may share a write key; peers that can be selected together still reject write conflicts.
- Atomic refusal restores the prior cursor, interval windows, branch decisions and skip set; uncommitted group state is not leaked.

## Runtime constraints (intentional)

- The per-turn elapsed budget is 720 minutes; the reviewed total recipe ceiling is cumulative.
- A parallel group, a branch-source group, and a shared-interval source/child group are indivisible. If the whole group cannot fit in a chunk, it is deferred or refused without partial commit. General partial parallel-group continuation is not supported.
- A shared-interval child uses the original accepted parent window, including after a turn boundary. The child group itself remains atomic.
- No provider calls, real player saves or secrets are used in tests.

## Added/updated tests — not yet executed

- `test_ure2_u10_chat_continuation.py`: singleton repeat cursor/time, cumulative ceiling, parallel repeat isolation, prior-group billing and undeclared-write rejection.
- `test_ure2_u10_composition_resume_contract.py`: parallel repeat merge and budget rollback, shared-window checkpoint roundtrip, v1 checkpoint decode, branch decision continuation, atomic rollback and branch-exclusive write validation.
- `test_ure2_u10_composition_matrix.py`: real saved HTTP turn pause/resume over two 720-minute chunks, exact cumulative state/time/cursor.
- `test_ure2_u10_composition_nested.py`: transitive nested review/leaf execution, stale dependency rejection and namespaced nested branch targets.
- Existing all-six-family, F5 review, ephemeral, audit storage and long-run cursor suites remain part of the final acceptance set.

## Acceptance status and remaining work

- No Windows-local tests have been run for this branch. No GitHub Actions have been manually triggered or awaited. No formal review or U10 acceptance has occurred.
- Before freezing: inspect the complete diff for compatibility and F2/F3 parity; verify the exact changed-file list and all U10 consumer paths; resolve any code-level issues found.
- Only after implementation freeze, hand one exact SHA to OpenCode for one unified local acceptance batch. Require the complete API test suite plus the U10/F5/F2/F3 saved and ephemeral matrix, migration/legacy-checkpoint checks, repeat/resume/branch/parallel/rollback tests and synthetic performance workload. Return actual failures to this chat for repair. Do not start U11 until the complete U10 batch passes.

---

## Historical prior-candidate record (not current authority)

# ACTIVE_WORK — URE2 U10 COMPLETE RUNTIME

**Status: REVIEW_READY (local module complete candidate) — awaiting chief-architect final module acceptance. URE2 whole exit remains later U12.**
Last updated: 2026-12-05

## Branch / base

| item | value |
| --- | --- |
| feature worktree | `D:\BaiduNetdiskDownload\pe-ure2-test` |
| branch | `feature/ure2-u10-complete-runtime` (new, from accepted baseline) |
| accepted baseline | `2c7fb033553c0088c43029f6495ef1a9413fc57e` |
| accepted baseline tree | `a75948e640495491141386576d3575d891f19468` |
| remote | `origin/feature/ure2-u10-complete-runtime` (backup/history only) |
| main checkout | `D:\BaiduNetdiskDownload\Project Eden` @ `f9b7f08` — dirty, untouched |
| old accepted branch | `fix/ure2-f7-schema15-compat` preserved at `2c7fb03` |

Exact complete-candidate HEAD and the aggregate diff coordinates live in the
external `11-u10-review.md` packet, so this file never chases its own HEAD.
GitHub is backup only; no Actions were dispatched or awaited.

## Execution authority

Chief architect: the user's Codex chat. Execution: OpenCode +
`commandcode/deepseek/deepseek-v4.1-flash`. Windows-local validation is acceptance
evidence. Governing record: `EDEN-ADR-20261205-CODEX-05` (complete remaining-U10
implementation) over `09-u10-complete-architecture-proposal.md`.

## What this batch changed

One aggregate feature: the remaining U10 composition runtime.

- **v2 recipe contract (additive).** `CompositionSpecV2` binds an explicit
  `rule_id` per node, distinct from `node_id`; one rule may be reused by several
  nodes. v1 stays the frozen legacy shape (its `node_id` doubles as the rule id).
- **Six reviewed families.** Check (U04), Contest (U05), Progress (U06),
  Production (U07), Allocation (U08), Evolution (U09) all settle as composition
  nodes. Each produces a typed `NodeReceipt` (family + commitment/grade/outcome),
  never a second arithmetic authority.
- **Four structures.** Sequence, genuine parallel groups over one pre-group
  snapshot, conditional branches on actually accepted typed results (`minutes`,
  `writes`, and the real `grade`/`outcome` enums with `eq`/`ne` membership only),
  and bounded repeats.
- **Time policies.** elapsed / instant / shared_interval reach the existing core
  with actual-window bounds; one clock (max of parallel peers, no repeated
  integration); generic per-node interval gate; misleading `total_elapsed_minutes`
  replaced by a group-aware `declared_elapsed_minutes`.
- **Bounded static recipe references.** Nested reviewed recipes expand before
  execution into flat namespaced nodes (max 32 nodes, depth 3, cycles rejected);
  no runtime recursion, eval or generated code.
- **Resumable activity state (WorldState schema 17).** ONE protected field
  `ure_composition_checkpoints_json` stores a bounded, versioned cursor per
  activity (completed instance keys, decisions, continuation, status). v16
  self-claims are dropped; v17 genuine checkpoints preserved; idempotent; future
  versions fail closed. A paused chunk commits only its legal completed cursor in
  the same transaction, and a completed activity refuses accidental resume.
- **Honest outcome.** `success`/`partial`/`failure` derived from the actual accepted
  family results, never from an executed interval; a paused or mixed recipe is
  `partial`, a failed objective without success is `failure`, skipped branches are
  not failures.
- **F5 content review.** A versioned review record binds the exact normalized
  recipe, each rule/formula/unit/attribute/dependency and required contest review.
  Only the trusted manual edit path installs it; v2 with no review is refused;
  a stale or forged record fails closed in both F5 and execution. v1 keeps its
  pre-existing finite exemption, explicitly labelled legacy.
- **Self-contained audit (SQLite v9).** Three nullable composition columns on
  `session_turns`; one bounded canonical bundle per accepted chunk stores the single
  full authoritative pre-turn baseline, immutable world/review identity, replay
  inputs/commitments and typed receipts. The repository independently recomputes
  from stored state and compares every field before committing; a composition-owned
  contest node contributes verified counter deltas to the merged continuity walk.
- **Both consumers.** The saved HTTP path (structured selector, private bundle) and
  the ephemeral `/api/game/turn` path (the same existing `structured_action`
  selector as an optional request field) both run the SAME pure settlement with the
  same candidate validation, real lawful effects/clock/cursor, deterministic replay
  and forged-selection rejection. Ephemeral keeps no private SQLite audit and makes
  no signed anti-replay claim; contest needs a saved scope.

## What was actually changed (files)

New: `ure_composition_receipts.py`, `ure_composition_checkpoint.py`,
`ure_composition_review.py`, `ure_composition_expand.py`,
`repositories/composition_audits.py`.
Changed: `rule_engine.py`, `ure_composition.py`, `ure_composition_rule.py`,
`ure_composition_states.py`, `ure_composition_branch.py`,
`ure_composition_adapters.py`, `ure_composition_trusted.py`,
`ure_evolution_checkpoint.py`, `state_transition.py`, `action_executor.py`,
`turn_coordinator.py`, `sessions.py`, `contest_audits.py`, `database.py`,
`schemas.py`, `world_review.py`, `action_results.py`, `main.py`.
Tests (new): `test_ure2_u10_composition_complete.py`,
`test_ure2_u10_composition_matrix.py`, `test_ure2_u10_composition_review.py`,
`test_ure2_u10_composition_audit_storage.py`,
`test_ure2_u10_composition_nested.py`,
`test_ure2_u10_composition_ephemeral.py`.
Docs: this file plus the external `11-u10-review.md` packet.

## Exact local results (complete candidate)

Windows-local, feature worktree, main-checkout venv interpreter
(`D:\BaiduNetdiskDownload\Project Eden\.venv\Scripts\python.exe`), `PYTHONPATH` =
`apps/api;apps/api/tests`.

| command | result |
| --- | --- |
| full backend `pytest -q` | **4226 passed, 3 skipped**, exit 0 |
| composition/contest/graded/audit/u10 subset | 862 passed, 1 skipped (before the final matrix/ephemeral/nested additions) |
| performance benchmark (warmup10 + 100 turns, 32-node workload) | p95 **30.5 ms**, peak RSS **58.3 MiB** (targets 2 s / 512 MiB) |

Baseline was 4195 passed / 3 skipped; the suite only grows. Benchmark script and
logs: `…\eden-dispatch\bench_u10_composition.py`, `11-u10-benchmark.log`.

## Unresolved / out of scope

- U11 (real NPC/JEV recipe generation) and U12 (whole URE exit) are later batches.
- No new solver math, no NPL2/world-simulator expansion, no broad UI.
- GitHub CI not dispatched or awaited (backup/history only).

## Next step

Chief-architect concentrated final module acceptance using `11-u10-review.md` (the
aggregate diff coordinates + finite full-U10 matrix). URE2 whole exit remains U12.
