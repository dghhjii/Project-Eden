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
- A shared-interval child uses the original accepted parent window. It may cross a chunk boundary only to the immediately following saved turn, with no intervening accepted turn and only when the parent window ends exactly at the new turn's start; if the chunk clock passes the parent end before the child settles, the chunk is refused. The child group itself remains atomic.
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

