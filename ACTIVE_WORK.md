# Project Eden — ACTIVE_WORK

> **2026-12-07 当前执行规则：** [总方案 §0.17](docs/PROJECT_MASTER_PLAN.md) / [GitHub 验收规范](docs/GITHUB_ACCEPTANCE_POLICY.md)。GitHub 正式验收；OpenCode 仅按需只读辅助；按影响增量复验，独立工作可在 CI 期间推进。下方 U10 交接为历史快照，不代表当前实际开发候选；恢复时核对最新远端和当前开发聊天，不据此重开 U10。此次仅同步制度，不改变当前功能状态或候选。

**Status:** IN_DEVELOPMENT  
**Current feature ID:** URE2-U10 — Complete Composition Runtime  
**Sole development writer:** the current ordinary ChatGPT chat  
**Local acceptance runner:** OpenCode (read-only, only after a complete candidate)  
**Local project path:** `D:\\BaiduNetdiskDownload\\Project Eden`

## Current execution authority

- The current single ordinary ChatGPT chat owns architecture, all source/test/documentation edits, repairs, Git commits and GitHub delivery.
- OpenCode may only safely synchronize an explicitly frozen complete candidate, run the supplied Windows-local acceptance commands, and return original logs. It may not edit source, tests, docs, configs or assets; apply patches; change dependencies; commit; create/move branches or PRs; push; or merge.
- No ChatGPT Work, Workbench, Codex, Codex development tasks, Codex coding quota, delegated coding agent or parallel development chat.
- One complete feature at a time. URE2-U10 must finish its full agreed scope and local acceptance before another feature begins.
- GitHub Actions are not an acceptance gate. No manual dispatch, waiting or polling. GitHub is delivery and backup only.
- No five-minute monitoring or other scheduled automation is claimed as enabled.

## URE2-U10 remote handoff

- Active code branch: `feature/ure2-u10-chat-completion`.
- Last observed code-branch HEAD during this documentation update: `f78a09ccc48601b09c3903e8d273c4226b282b1a`. This is a development checkpoint, not a complete candidate and not locally accepted. Refresh exact remote HEAD before the next source write.
- Previous preserved source candidate: `487efc918cf44bf70fa4b712b2622d6d57c26ce1` on `feature/ure2-u10-complete-runtime`; do not treat it as the current or complete candidate.
- Current local acceptance has not been performed for the complete U10 feature. Do not ask OpenCode to accept intermediate SHAs.
- U10 scope includes nested composition runtime, six solver families, sequence/parallel/branch/bounded repeat semantics, shared and elapsed time, cumulative budgets, cross-turn pause/resume, cursor consistency, F5 review, F2/F3 settlement, saved and ephemeral consumers, audit receipts, rollback and old-save compatibility.

## User-reported local machine state (not independently verified by this chat)

- Local checkout branch: `backup/eden-local-work-20261205`.
- Local checkout HEAD: `3c8e23259ccd9b54c12904d65d9f8c02f89c8fc8`.
- Local worktree was reported clean.
- Separate acceptance branch: `acceptance/ure2-u10-487efc9` at `487efc918cf44bf70fa4b712b2622d6d57c26ce1`; no complete acceptance was run.
- User reported OpenCode has no active project process and the old Windows task EdenContinuousDev is disabled. OpenCode remains prohibited from development or file writes.

## Next action

Continue URE2-U10 in the current ordinary ChatGPT chat only. Complete the agreed feature scope, freeze one exact candidate, provide the full file list and comprehensive local acceptance commands, then wait for read-only OpenCode evidence. If local acceptance fails, repair only in the current chat and issue a new SHA.

## Update rules

Update this file only from the current ordinary ChatGPT development chat. Record actual facts and exact SHAs. Do not record secrets, credentials, real novels, real player saves or private user data.
