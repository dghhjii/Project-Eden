# ACTIVE_WORK — URE2-U10 composition runtime

**Status: FIXED CANDIDATE — prior local acceptance failed; revalidation required.**
Updated 2026-12-05.

- Delivery branch: `feature/ure2-u10-chat-integrated-20261205`.
- Original U10 baseline: `487efc918cf44bf70fa4b712b2622d6d57c26ce1`.
- Original moving branch `feature/ure2-u10-chat-completion` preserved without rewrites. Integrated exact source snapshot `8f17b7b0b318c4be9edb4aaec6f0581ab3c8dc64` as the second parent of this commit.
- Independent continuation started from `83636679bae392a84d47f46f27fc71153aca73b0`; normal merge commits incorporated intervening source work. The actual HEAD of the delivery branch is the candidate, not a stale SHA in this document.
- Follow master plan §0.16: one ordinary ChatGPT development chat; OpenCode only syncs the exact SHA and performs Windows-local acceptance. No Work/Codex, no manual Actions or CI waiting. Never access real novels, real player saves or credentials.
- U10 only. Do not enter U11, NPL2, F9/F11/F10 or organization autonomy until the current feature passes acceptance.

## Implemented bounded contract

- Six reviewed family adapters, F5-bound nested expansion and branches, F2/F3 trusted recomputation, saved/ephemeral consumers, per-node audit evidence.
- Sequential repeats and independent typed production/allocation/evolution peers cross chunks at accepted wave boundaries. Common original snapshot within a chunk, disjoint mechanical footprints for independent continuation, exact peer deltas and longest elapsed peer billing; 720-minute per-turn budget and cumulative recipe ceiling.
- General context-dependent parallel groups, branch-source groups, and shared-window sources/children remain indivisible. No arbitrary partial commit, backdated shared interval or speculative write. A shared-window child may continue only immediately at its parent's accepted boundary.
- Cursor/continuation/window, branch decisions, review/scope binding and the entire committed activity document are revalidated; F3 remains authoritative. Private instance replay identities for U04/U07; bounded nested child event IDs. Legacy checkpoint v1 remains readable when required interval evidence exists; do not invent absent evidence.
- No formal U10 acceptance claimed. No force pushes.

## Windows-local failure and repair (2026-12-05)

- User/OpenCode reported the exact candidate `db6dc560dcfa4cf6a854814c76a2d539d582b3a8`: 14 U10 test files, 87 passed, 3 failed, 1 warning, exit 1, 62.79 s. Full backend, Web and Windows checks are unconfirmed. Reported local log: `work/log-u10-focused-db6dc56.txt` (not directly accessed by this chat).
- Both parallel saved-turn fixture failures came from replacing the existing graded U04 `focus` basis-point condition with a points-valued evolution attribute. The full RulePackage failed validation before contest-review construction. The corrected fixture preserves `focus`, uses separate `training_focus` only for the evolution peer, avoids creating that peer in the production case, explicitly validates the entire package, and checks the original focus remains unchanged.
- The stateless all-six-family test now imports the genuine F5 HTTP review helper from its actual defining module, `test_ure2_u10_composition_matrix`.
- Scope of this repair: the two failing test modules and this handoff only. No production code, assertion weakening, provider calls, CI dispatch or unrelated feature changes. Prior integrated branch remains the ancestor. The separately moving source branch is retained; later unrelated changes there are not silently mixed into this targeted revalidation.
- First rerun the three previously failing test nodes, then the same 14-file U10 focused suite. If all pass, perform the outstanding complete local acceptance below. Actual counts and exit codes are required; no new result is presumed.

## Full backend regression and repair (2026-12-05)

- OpenCode reported exact SHA `2b0737442a67168f810885dc094c8e47d5cede63`: three targeted fixes passed; all 14 U10 focused files passed (90 passed, 1 warning). Full backend: 4291 collected, 4285 passed, 3 failed, 3 skipped, 1 warning, 585.45 s. Full backend acceptance failed; Web/Windows checks not run. Local traceback log `work/log-u10-full-pytest-2b07374.txt` was reported by the user and is not directly accessible here.
- Static inspection of the three named failing tests identifies obsolete fixture assumptions: the v17 migration fixture claimed work#0 without its matching continuation; the U06 conflict fixture compared a changed peer to an unchanged base; the U06 union fixture submitted a record-only delta rather than a full peer snapshot. F3's actual cursor writer already derives continuation from the settled instances, including before U10 checkpoint v2; the current U06 merge requires full snapshots and rejects deletions.
- Repair only these two test modules and this handoff: construct a consistent activity, preserve and decode both v1 and v2 checkpoint bytes through migration/idempotence, explicitly reject inconsistent current records; verify unchanged/identical peers do not conflict, two divergent updates do conflict in either order, new and existing records merge correctly, and a peer omitting the existing identity is refused. Production logic unchanged. No tests removed or skipped. New SHA requires actual local execution; no assertion of a successful run.
- Re-run the three named regressions, then all 14 U10 files and the complete backend suite; only after backend passes proceed with outstanding Web and Windows checks. Retain previous results as evidence for their exact SHA only.

## One unified local acceptance

OpenCode first checks origin, HEAD, working tree and user backups. Safely isolate the exact frozen commit. From apps/api, using Python 3.12 and installed requirements, run `python -m pytest -q`. The suite includes test_ure2_u10_*, test_ure_composition*, U04–U09, saved/ephemeral, F5/F2/F3, persistence, migrations, legacy history and compatibility tests. Capture counts, skips, exact failures and runtime. From apps/web run `npm run typecheck`, `npm test`, `npm run test:review-page`, `npm run test:product-flow`, `npm run build` with repository dependencies and Chromium. From root run `powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File .\start-eden.ps1 -CheckOnly` and the existing isolated Windows startup/restart/persistence fixture with temporary DB and fake providers only. Do not start against a user's live save. Return actual commands, exit codes, exact SHA, counts, failure names/logs and runtime.

PASS requires zero failures/errors, no new unexplained skips, new U10 actual-consumer cases passing, no duplicated accepted instances or resource/time charges, correct rollback/resume/audits and compatibility, and successful applicable Web/Windows checks. Failures go back to the same chat. No GitHub CI acceptance condition. OpenCode must not alter source/tests to pass acceptance. No next feature before local acceptance.
