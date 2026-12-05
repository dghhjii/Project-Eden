# ACTIVE_WORK — URE2-U10 composition runtime

**Status: INTEGRATED IMPLEMENTATION CANDIDATE — local acceptance not yet run.**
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
- No local execution or formal U10 acceptance claimed. No force pushes.

## One unified local acceptance

OpenCode first checks origin, HEAD, working tree and user backups. Safely isolate the exact frozen commit. From apps/api, using Python 3.12 and installed requirements, run `python -m pytest -q`. The suite includes test_ure2_u10_*, test_ure_composition*, U04–U09, saved/ephemeral, F5/F2/F3, persistence, migrations, legacy history and compatibility tests. Capture counts, skips, exact failures and runtime. From apps/web run `npm run typecheck`, `npm test`, `npm run test:review-page`, `npm run test:product-flow`, `npm run build` with repository dependencies and Chromium. From root run `powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File .\start-eden.ps1 -CheckOnly` and the existing isolated Windows startup/restart/persistence fixture with temporary DB and fake providers only. Do not start against a user's live save. Return actual commands, exit codes, exact SHA, counts, failure names/logs and runtime.

PASS requires zero failures/errors, no new unexplained skips, new U10 actual-consumer cases passing, no duplicated accepted instances or resource/time charges, correct rollback/resume/audits and compatibility, and successful applicable Web/Windows checks. Failures go back to the same chat. No GitHub CI acceptance condition. OpenCode must not alter source/tests to pass acceptance. No next feature before local acceptance.
