# ACTIVE_WORK — URE2 U10 COMPLETE RUNTIME

**Status: IN DEVELOPMENT — no complete local acceptance candidate has been issued.**  
Last updated: 2026-12-05

## Current execution authority

- The current single ordinary ChatGPT chat is the sole developer and sole writer for Project Eden source, tests, project documentation and Git commits.
- OpenCode is restricted to read-only local synchronization and testing of a complete, explicitly frozen candidate. It may not edit source, tests, docs, apply patches, commit or push. No Codex, Work, Workbench, delegated coding agent or parallel development chat.
- One complete feature at a time. URE2-U10 remains the current feature; do not start U11, NPL2, F9 or organization-autonomy work until U10 has passed its full local acceptance.
- GitHub is delivery/backup only. No manually dispatched or awaited GitHub Actions; no CI-based acceptance claim.
- Local acceptance location: `D:\\BaiduNetdiskDownload\\Project Eden`. OpenCode may be scheduled only after a complete U10 candidate is frozen and accompanied by exact commands and success criteria.
- No five-minute monitoring automation is claimed as active.

## Current U10 handoff

- Active code branch: `feature/ure2-u10-chat-completion`.
- Last observed exact code-branch HEAD while updating this workflow: `7a4f494bfd0763414ff6f3bdc9201801064ec880`. Refresh the remote branch before the next source write; this SHA is not a final candidate or local-acceptance handoff.
- Workflow-documentation branch: `docs/chat-only-workflow-20261205`, created from code-branch snapshot `941e18958ab274b9f23c8c0764ca532f94293d03`. This branch contains workflow documentation changes only.
- U10 remains IN DEVELOPMENT. The current local acceptance has not been run and no partial checkpoint is to be sent for acceptance.

### Implemented scope already recorded

- Shared static nested-recipe expansion for F5 review and F2/F3 settlement; namespaced leaves, inbound/outbound edges, transitive rule dependencies and internal branches.
- Per-chunk elapsed minutes/work counters separated from cumulative activity budget; accepted singleton repeat effects, receipts and cursor finalized together.
- Parallel peers repeat on detached snapshots and merge final observed deltas once. U06 progress checkpoint changes are merged relative to the common base.
- Refused groups discard their unaccepted receipts. Regression coverage has been added for repeat/cursor/clock, cumulative ceiling, peer repetition, undeclared writes and nested trusted execution/stale review.

### Remaining before one complete U10 acceptance

- Complete partial continuation for parallel groups and branch-source groups, with durable shared-interval windows across chunks and consistent resume cursors.
- Verify exact F5/F2/F3 saved and ephemeral consumers, all six solver families, audited events, nested branches, resume/rollback, persistence and old-save compatibility under one integrated candidate.
- The complete U10 candidate must be frozen once, then handed to OpenCode for local-only verification. If it fails, all repairs remain in this chat.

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
