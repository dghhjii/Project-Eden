# NPL 2.0 — N14 Full Integration

Status: N14-01/02/03 bounded slices are LOCAL_ACCEPTED at their exact reported SHAs. NPL2 full backend regression is also LOCAL_ACCEPTED at `92df0f87cfd1f0b06c5cf9e2af0e0b49cce068c6` (4781 passed / 0 failed / 3 skipped; frontend product-flow 1 passed). The broader multi-primitive/long-run and URE2 contest/progress/evolution integration remains incomplete; no N14 or NPL2 phase exit is claimed.

## Entry baseline

- N13 LOCAL_ACCEPTED: ae9e73f4741c174b5c10ad27bd75e1d88a8410fd (145 passed / 0 failed / 0 skipped).
- N14 branch: feature/npl2-n14-full-integration-20261206. N13 is sealed and must not be modified.
- URE2-U12 prerequisite: user-reported LOCAL_ACCEPTED at 411bfd3e3d397831febce97ab1c7ed2d14d90e5e.
- N14-01 LOCAL_ACCEPTED: 287371c52784814223a2617de7d5094d1c8c2f6e (1 passed / 0 failed / 0 skipped; user-reported OpenCode result).
- N14-02 LOCAL_ACCEPTED: 24afa9155fee629098cbc527ffb2f555a49cd5b1 (2 passed / 0 failed / 0 skipped; user-reported OpenCode result; 4.57s + 4.24s).

## N14 full boundary

N14 must prove the real gameplay path across:

1. F5 reviewed world compilation, manual authority edits and confirmed world creation.
2. F6 bounded autonomous actor behavior from accepted evidence.
3. F7 causal evidence and owner-qualified story-thread projection.
4. F8 player action and visible turn result through actual saved/ephemeral consumers and browser flow.
5. URE 2.0 actual accepted mathematical results, not previews or fabricated result fields.
6. F3 authoritative state acceptance, SQLite persistence, reload, retry/rollback and compatibility.
7. Deterministic local fallback with no live provider calls.

No live provider, real player save, or GitHub Actions acceptance.

## Candidate N14-01 — reviewed world to persisted local gameplay

**LOCAL_ACCEPTED**

- F5 actual review compile/edit/confirm endpoints; manually reviewed psychology is not trusted from Fake compiler output.
- F8 actual saved-turn HTTP endpoint.
- F6 real turn coordinator selects a local NPC plan at the daily boundary, backed by the exact accepted event.
- F7 StoryGraph and owner-qualified Mira goal/plan thread.
- F3 exact accepted state and F5 review receipt survive SQLite reload.
- Test: \`tests/test_npl2_n14_full_integration.py\`.
- User-reported result: 1 passed / 0 failed / 0 skipped at SHA \`287371c52784814223a2617de7d5094d1c8c2f6e\`.

## Candidate N14-02 — NPL2 resource grant funds URE2 production; N04 consumes its accepted event

**LOCAL_ACCEPTED**

One F5-reviewed synthetic world and one temporary SQLite session exercise this sequence:

1. F5 compile/edit/confirm manually reviews the N02 external-effect definition, URE2 multi-resource production rule and N04 task-introduction definition.
2. N02 grants exactly two ore after the real Saved/Ephemeral turn coordinator observes a blocked ordinary consumer. The grant receipt is system-authored and private to the protagonist.
3. The actual F8 action-option endpoints withhold URE2 production while ore is zero, then expose the reviewed production rule after the accepted grant.
4. URE2 U07 executes one V2 multi-input batch through the actual Saved and Ephemeral turn endpoints: ore and flux are debited; iron and slag are credited; game time advances by the solver's four minutes.
5. N04 creates a task only from the exact accepted F2 production event on that same turn.
6. F7 projects the production event and N04 task into the owner-qualified workshop goal thread.
7. F3 reloads the combined result from SQLite and rejects a repeated saved request identity.

- Test: \`tests/test_npl2_n14_ure_bridge.py\`.
- User-reported Windows result at SHA \`24afa9155fee629098cbc527ffb2f555a49cd5b1\`: both N14 modules 2 passed / 0 failed / 0 skipped; 4.57s and 4.24s.
- Fake completion/JEV, synthetic world and temporary SQLite only. The two systems meet through authoritative WorldState/F3 event contracts, not direct cross-module executor calls.

## Candidate N14-03 — real browser action selection and visible integrated result

**LOCAL_ACCEPTED — exact candidate SHA `caf112b5d06c9b512d52af5074d3ef28f846f66b`.** User-reported Windows result: `tests/test_npl2_n14_full_integration.py` 1 passed, `tests/test_npl2_n14_ure_bridge.py` 1 passed, and `npm run test:n14-browser` 1 passed; 3 passed / 0 failed / 0 skipped. The only change relative to the preceding N14 candidate was the browser test file; production code was unchanged.

The isolated loopback fixture creates a fresh F5-reviewed world with N02 ore grant, URE2 U07 multi-input/multi-output production and N04 task-introduction authority. The actual browser then:

1. Loads the real saved session through the landing page.
2. Confirms that the URE2 production action is absent while ore is zero.
3. Submits the free-form player action \`使用矿石\` through the visible F8 form. The real Saved Turn endpoint applies the N02 grant using Fake JEV.
4. Waits for the real action-options request and selects the rendered \`冶炼矿石\` trusted action.
5. Confirms the browser submits the opaque structured-action selector, not a free-form substitute.
6. Verifies URE2 debits ore/flux and credits iron/slag; N04 creates the task from the exact accepted production event.
7. Verifies the F2 event and N04 task are actually rendered in the player event timeline and task board.
8. Reloads the page and confirms the accepted state/task/event remain visible while the consumed action is no longer offered.

Files:
- \`apps/api/tests/n14_browser_backend.py\`: loopback-only F5/Fake provider/temporary SQLite fixture.
- \`apps/web/tests/n14UreBridgeFlow.browser.mjs\`: actual Chromium + Vite + backend browser path.
- \`apps/web/package.json\`: \`test:n14-browser\` command.

No production UI code is changed in this slice; the purpose is to prove the existing F8 UI is a real consumer of NPL2/URE2 effects, rather than infer browser integration from API tests.

## Remaining integration and N15 work

- N15-02 historical-court candidate now exercises a multi-turn N03/N04/N05/N08/N09/N10 consumer with actual Saved/Ephemeral HTTP turns, N10 Delay resume, F7 goal-thread projection, atomic negative path and F3 reload/replay checks. It is **NOT LOCAL_ACCEPTED** until the exact Windows matrix in [N15 execution](./NPL_2_N15_EXECUTION.md) passes.
- N11/N12/N13 cross-module actual consumers remain open; this N15-02 test does not cover them.
- Additional URE2 contest/progress/evolution results still need to feed actual NPL consumers through shared WorldState/F3 contracts.
- N15-01 extends the N02 → URE2 → N04 actual consumer across five mechanically distinct genres and remains LOCAL_ACCEPTED at `47dce58f5c3eb82990622dd7f3b6acccd88f28d0`.
- Five-genre completeness, 7/30/365-day multi-process, performance, full negative/security, retry/rollback and compatibility matrices remain N15 formal-exit obligations.
- N14-01/02/03 are accepted bounded integration slices; they do not by themselves satisfy the full NPL2/N15 formal-exit matrix.

## Exact local acceptance for N14-03

Run sequentially from the exact frozen SHA in one isolated Windows detached worktree:

~~~powershell
# From apps/api
python -m pytest -q tests/test_npl2_n14_full_integration.py tests/test_npl2_n14_ure_bridge.py

# From apps/web
npm run test:n14-browser
~~~

Pass: 2 pytest tests passed / 0 failed / 0 skipped, then 1 browser test passed / 0 failed / 0 skipped. The browser test launches its own temporary SQLite backend and loopback Vite/Chromium session. OpenCode is read-only: no source edits, formatting, commits, branch/ref changes, or destructive worktree operations. Do not run the default backend full suite or GitHub Actions for this slice. Report exact HEAD, commands, exit codes, counts, elapsed times and log paths. Any repair returns to this single development chat and receives a new SHA.
