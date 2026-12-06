# NPL 2.0 — N14 Full Integration

Status: IN PROGRESS. These bounded candidates prove real consumer paths; they do not establish formal N14 or NPL2 exit.

## Entry baseline

- N13 LOCAL_ACCEPTED: ae9e73f4741c174b5c10ad27bd75e1d88a8410fd (145 passed / 0 failed / 0 skipped).
- N14-01 LOCAL_ACCEPTED: 287371c52784814223a2617de7d5094d1c8c2f6e (user-reported 1 passed / 0 failed / 0 skipped).
- Branch: feature/npl2-n14-full-integration-20261206. N13 is sealed and must not be modified.
- URE2-U12 prerequisite: user-reported LOCAL_ACCEPTED at 411bfd3e3d397831febce97ab1c7ed2d14d90e5e.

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

<badge>LOCAL_ACCEPTED by user-reported OpenCode result</badge>

- F5 actual review compile/edit/confirm endpoints; manually reviewed psychology is not trusted from Fake compiler output.
- F8 actual saved-turn HTTP endpoint.
- F6 real turn coordinator selects a local NPC plan at the daily boundary, backed by the exact accepted event.
- F7 StoryGraph and owner-qualified Mira goal/plan thread.
- F3 exact accepted state and F5 review receipt survive SQLite reload.
- Test: \`tests/test_npl2_n14_full_integration.py\`.
- User-reported result: 1 passed / 0 failed / 0 skipped at SHA \`287371c52784814223a2617de7d5094d1c8c2f6e\`.

## Candidate N14-02 — NPL2 resource grant funds URE2 production; N04 consumes its accepted event

**Implementation candidate only; not yet LOCAL_ACCEPTED.**

One F5-reviewed synthetic world and one temporary SQLite session exercise this sequence:

1. F5 compile/edit/confirm manually reviews the N02 external-effect definition, URE2 multi-resource production rule and N04 task-introduction definition.
2. N02 grants exactly two ore after the real Saved/Ephemeral turn coordinator observes a blocked ordinary consumer. The grant receipt is system-authored and private to the protagonist.
3. The actual F8 action-option endpoints withhold URE2 production while ore is zero, then expose the reviewed production rule after the accepted grant.
4. URE2 U07 executes one V2 multi-input batch through the actual Saved and Ephemeral turn endpoints: ore and flux are debited; iron and slag are credited; game time advances by the solver's four minutes.
5. N04 creates a task only from the exact accepted F2 production event on that same turn. A preview or fabricated event cannot satisfy the source binding.
6. F7 projects the production event and N04 task into the owner-qualified workshop goal thread.
7. F3 reloads the combined result from SQLite and rejects a repeated saved request identity.

The test uses Fake completion, Fake JEV, synthetic world data and temporary SQLite only. It does not call URE executors from NPL2; the two systems meet through their existing authoritative WorldState/F3 event contracts.

## Remaining N14/N15 work

- Browser-level F8 interaction and rendered option selection.
- N03–N13 multi-primitive composition across one long-running real consumer scenario.
- Additional URE2 contest/progress/evolution results in integrated consumer scenarios.
- Five-genre, 7/30/365-day, performance, full negative, retry/rollback and compatibility matrices.
- N15 formal exit. N14-01 and N14-02 acceptance alone do not complete N14.

## Exact local acceptance for the current candidate

Run from \`apps/api\` in one isolated Windows detached worktree at the exact frozen candidate SHA:

~~~powershell
python -m pytest -q tests/test_npl2_n14_full_integration.py tests/test_npl2_n14_ure_bridge.py
~~~

Pass: two tests passed, zero failures/errors/skips. OpenCode is read-only: no source edits, formatting, commits, branch/ref changes, or destructive worktree operations. Do not run the default backend full suite or GitHub Actions for this slice. Report exact HEAD, command, exit code, counts, elapsed time and log path. Any repair returns to this single development chat and receives a new SHA.
