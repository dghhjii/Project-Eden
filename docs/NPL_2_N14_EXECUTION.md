# NPL 2.0 — N14 Full Integration

Status: IN PROGRESS. This document defines the first bounded real-consumer candidate, not formal N14 or NPL2 exit.

## Entry baseline

- N13 is user-reported LOCAL_ACCEPTED at ae9e73f4741c174b5c10ad27bd75e1d88a8410fd.
- N13 source branch: feature/npl2-n13-dynamic-recipe-bcb3c71-20261206.
- URE2-U12 formal-exit prerequisite was user-reported LOCAL_ACCEPTED at 411bfd3e3d397831febce97ab1c7ed2d14d90e5e.
- N14 branch is created directly from the exact N13 accepted SHA. Do not rewrite or extend the N13 branch.

## N14 full boundary

N14 must prove the real gameplay path across:

1. F5 reviewed world compilation, manual authority edits and confirmed world creation.
2. F6 bounded autonomous actor behavior from accepted evidence.
3. F7 causal evidence and owner-qualified story-thread projection.
4. F8 player action and visible turn result through actual saved/ephemeral consumers and browser flow.
5. URE 2.0 actual accepted mathematical results, not previews or fabricated result fields.
6. F3 authoritative state acceptance, SQLite persistence, reload, retry/rollback and compatibility.
7. Deterministic local fallback with no provider calls.

The N14/N15 final joint integration still depends on the formally accepted URE2 producer contracts. No live provider, real player save, or GitHub Actions acceptance.

## Candidate N14-01 — reviewed world to persisted local gameplay

Included real consumer path:

- F5: call the actual review compile/edit/confirm endpoints with a Fake completion port; provider-produced psychology is stripped, and the test restores the field only through the reviewed manual edit.
- F8: call the actual saved-turn HTTP endpoint with a player free-text action.
- F6: the real turn coordinator dispatches the local plan selector at a daily boundary; the actor action must be supported by the exact accepted event.
- F7: build the story graph from the accepted result and verify the action event and owner-qualified goal/plan grouping.
- F3: verify the accepted revision and review receipt after a real SQLite reload.
- Local fallback: JEV, StoryDirector and HTTP clients are disabled; any provider call fails the test.

Not claimed by N14-01:

- URE2 production/evolution/contest results in the same consumer scenario.
- Browser-level F8 interaction and rendered choice selection.
- N03–N13 multi-primitive composition across a single long-running scenario.
- Five-genre, 7/30/365-day, performance, full negative, and final N15 matrices.

These remain required N14 follow-up slices or N15 formal-exit work. Do not mark N14 complete from this candidate.

## Exact local acceptance

Run from apps/api in one isolated Windows detached worktree at the exact frozen candidate SHA:

~~~powershell
python -m pytest -q tests/test_npl2_n14_full_integration.py
~~~

Pass: one test passed, zero failures/errors/skips. OpenCode is read-only: no source edits, formatting, commits, branch/ref changes, or destructive worktree operations. Use synthetic fixtures, Fake completion and temporary SQLite only. Do not run the default backend full suite or GitHub Actions for this slice. Report exact HEAD, command, exit code, counts, elapsed time and log path. Any repair returns to this single development chat and receives a new SHA.
