# NPL 2.0 — N14 Full Integration

Status: N14-01/02/03 are LOCAL_ACCEPTED at their exact reported SHAs. N14-04 regression fixes are present in accepted baseline `92df0f87cfd1f0b06c5cf9e2af0e0b49cce068c6`; its dedicated branch is LOCAL_ACCEPTED. The broader multi-primitive/long-run integration matrix and NPL2 formal exit remain incomplete; no NPL2 phase exit is claimed.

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

## N14-04 — external pair/grant reconciliation and URE2/U10 legacy restore closure

**LOCAL_ACCEPTED.** Branch `feature/npl2-n14-04-regression-closure-20261206`, based on `92df0f87cfd1f0b06c5cf9e2af0e0b49cce068c6`. The production fixes are already in this baseline; this branch registers their scope and unified regression matrix rather than duplicating code.

### Gap 1 — external composer / pair / grant / opportunity

F3's accepted state includes a N12 Director intervention cooldown stamped after the resource/event mutation. Read-side reconciliation must reconstruct that same policy-owned mutation before comparing the entire accepted snapshot. The fix in `apps/api/app/services/narrative_consistency.py` (commit `a62fd0969ea120d35a0638521f263f7f0d389e7b`) calls `record_director_intervention(expected)` in both `reconcile_director_grant` and `reconcile_director_pair`. Exact full-state equality and event identity checks remain intact.

Coverage: actual pair proposal binding/candidate visibility/selection; invalid, stale, unknown, altered-effect and unlisted proposal refusal; actual Saved/Ephemeral grant and ordinary consumer; authoritative F2/F3 effects and private evidence; 59/60-minute Director cooldown; actual expiry deadline; mechanism dedup and distinct candidates; rollback/retry, replay rejection and backup/restore.

Relevant tests: `test_external_composer.py`, `test_external_pair.py`, `test_external_resource_grant.py`, `test_director_opportunities.py`, `test_opportunity_mechanism_dedup.py`, `test_shared_opportunity_expiry.py`, `test_shared_opportunity_presentation.py`.

### Gap 2 — URE2/U10 legacy snapshot, replay and backup integrity

WorldState fields introduced at v18/v19/v20 must be in the version ownership map, while a genuine historical v16 snapshot must still restore under its own v16 canonical field set. The fix in `apps/api/app/services/legacy_state_view.py` (commit `fb6e29e1f950fee76f3d1cc7451d49ac2c9d0cbb`) records v18 `npl_program_instances`, v19 `npl_event_relations`, and v20 `director_last_intervention_minute`, `director_last_intervention_turn`, `director_cooldown_until_minute`.

The restore projection retains the original declared version and canonical owned fields; it rejects later self-claimed fields, missing owned fields, unknown fields, unsupported future versions and corrupt audit documents. It does not rewrite the archived commitment to current v20 schema.

Coverage: genuine SQLite v8 / WorldState v16 contest and graded audit fixtures; unchanged replay bytes; backup export/restore; subsequent ordinary saved turn; corrupt/future backup refusal; v16 self-claimed later-field refusal; missing-field refusal; v17 composition checkpoint migration to current WorldState v20.

Relevant tests: `test_ure2_u10_legacy_history_restore.py`, `test_ure2_u10_composition_audit_storage.py`, `test_ure2_u10_repair_closures.py`, `test_ure2_u10_proof_cache_security.py`, `test_ure2_u10_chat_continuation.py`, `test_ure2_u10_composition_complete.py`.

### Exact N14-04 local acceptance

OpenCode is read-only. Use one detached Windows worktree at the final exact branch HEAD; fixtures are synthetic, providers are fake/mock and databases temporary. From `apps/api`, run sequentially:

```powershell
python -m pytest -q tests/test_external_composer.py tests/test_external_pair.py tests/test_external_resource_grant.py tests/test_director_opportunities.py tests/test_opportunity_mechanism_dedup.py tests/test_shared_opportunity_expiry.py tests/test_shared_opportunity_presentation.py
python -m pytest -q tests/test_ure2_u10_legacy_history_restore.py tests/test_ure2_u10_composition_audit_storage.py tests/test_ure2_u10_repair_closures.py tests/test_ure2_u10_proof_cache_security.py tests/test_ure2_u10_chat_continuation.py tests/test_ure2_u10_composition_complete.py
python -m pytest -q tests/test_npl2_n14_full_integration.py tests/test_npl2_n14_ure_bridge.py
```

From `apps/web` run:

```powershell
npm run test:n14-browser
```

All commands must exit 0. Record exact HEAD, pass/fail/skip/xfail counts, elapsed time and log paths. The default backend full suite is not repeated: it passed at parent SHA `92df0f87cfd1f0b06c5cf9e2af0e0b49cce068c6` (4781 passed / 0 failed / 3 skipped). No GitHub Actions, live provider, paid call or real player save. A targeted failure returns to this chat for scoped repair; do not weaken assertions or skip failures.

**Disposition:** N14-04 LOCAL_ACCEPTED at exact SHA `881ca31f8962d1ee3dcb87725348cb36e1dd46c7`: user-forwarded OpenCode Windows detached-worktree report, 208 + 45 + 2 + 1 = 256 passed / 0 failed / 0 skipped / 0 xfail; all four commands exit 0 (166.33s, 25.30s, 2.28s, 12.49s). No N14/NPL2 formal exit.

## Remaining integration and N15 work

- N03–N13 multi-primitive composition across one long-running real consumer scenario.
- Additional URE2 contest/progress/evolution results in integrated consumer scenarios.
- N15-01 extends the N02 → URE2 → N04 actual consumer across five mechanically distinct genres; see [N15 execution](./NPL_2_N15_EXECUTION.md).
- Five-genre, 7/30/365-day, performance, full negative, retry/rollback and compatibility matrices remain N15 formal-exit obligations.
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

## N14-05 cross-turn integration — pending local acceptance

N14-04 LOCAL_ACCEPTED at exact SHA `881ca31f8962d1ee3dcb87725348cb36e1dd46c7`: user-forwarded OpenCode Windows detached-worktree report, 208 + 45 + 2 + 1 = 256 passed / 0 failed / 0 skipped / 0 xfail; all four commands exit 0 (166.33s, 25.30s, 2.28s, 12.49s).

N14-05 reuses the existing historical-court integration tests from exact SHA `e1b626482a62e8213c72c817df5ccdd55ab136af` without changing their assertions. N03 private rumor and scoped information transmission, N04 task, N05 schedule, N08 atomic composition, N09 persisted program, N10 Delay/resume, Saved/Ephemeral parity, F7 thread, SQLite reload and replay rejection; negative missing task source must leave the atomic group uncommitted. N11–N13 and URE contest/progress/evolution remain open.

Branch: `feature/npl2-n14-05-cross-turn-integration-20261206`; parent: `881ca31f8962d1ee3dcb87725348cb36e1dd46c7`. Original N15-02 branch preserved. Production unchanged. From apps/api, sequentially:

```powershell
python -m pytest -q tests/test_npl2_n15_historical_court.py
python -m pytest -q tests/test_npl2_entity_lifecycle.py tests/test_npl2_n03_social_information.py tests/test_npl2_n04_environment_task.py tests/test_npl2_n05_constraints_scheduling.py tests/test_npl2_n08_composition.py tests/test_npl2_n09_lifecycle.py tests/test_npl2_n10_scheduler.py tests/test_story_threads.py
```

Focused file: 2 tests; both commands must exit 0 with zero failures/skips/xfails. OpenCode read-only, exact frozen HEAD, fake providers and temporary SQLite only. No Actions or full suite. No N14/NPL2 formal exit.

