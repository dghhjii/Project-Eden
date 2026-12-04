# ACTIVE_WORK — URE2-COMPOSITION-F3

**Status: ACCEPTED (checkpoint 04) — local acceptance complete, independent focused review PASS. Committed and pushed as one accepted checkpoint; the exact commit/tree/SHA coordinates live in the external `08-checkpoint.md` so this file never chases its own HEAD.**
Last updated: 2026-12-05

## Branch / base

| item | value |
| --- | --- |
| feature worktree | `D:\BaiduNetdiskDownload\pe-ure2-test` |
| branch | `fix/ure2-f7-schema15-compat` |
| base HEAD at start | `4226e9e46c47a2af7c80b9d9d0fb311888afcc22` |
| remote `origin/main` observed | `f43353a980597aef24228bc1401909b581a9f261` |
| remote `origin/feature/ure2-f7-schema15-compat` | `4226e9e` (identical to local at start) |
| main checkout | `D:\BaiduNetdiskDownload\Project Eden` @ `f9b7f08` — dirty, untouched |

No commit or push was performed by the implementing session; the commit/push in
this file's header was made by the separate, explicitly authorized checkpoint task
(`EDEN-ADR-20261205-CODEX-04`) **after** this tree had already passed independent
focused review. Main checkout's `ACTIVE_WORK.md` modification and the untracked
`package-lock.json` / `docs/CONTINUOUS_DEV_DRIVER.md` were never read, modified or
cleaned.

## Execution authority

Chief architect: the user's Codex chat. Execution: OpenCode +
`commandcode/deepseek/deepseek-v4.1-flash`. Windows-local validation is the
acceptance evidence; GitHub is history/backup only.

Governing records:
- `EDEN-ADR-20261204-CODEX-01 / URE2-COMPOSITION-F3` (initial feature)
- `EDEN-ADR-20261204-CODEX-02` (bounded interval / fractional-rate supplement)
- `EDEN-ADR-20261205-CODEX-03` (this repair batch; independent review P1-1…P1-5)

## What this batch changed (repair 03, on top of ADR-02)

Independent review found five real gaps. All are closed here, with the reviewer's
existing assertions preserved and strengthened (never weakened to match faulty
behaviour):

1. **P1-1 — standalone U09 authority/persistence.** F3 now captures a detached
   baseline before the injectable F2 executor for *both* reviewed composition and
   standalone reviewed evolution, recomputes the standalone interval from the
   reviewed `EvolutionSpec`/action minutes and the authoritative absolute start via
   a new trusted `settle_reviewed_evolution`, compares the **full** candidate and
   interval, and copies only recomputed authoritative fields. `attribute` and
   `ure_evolution_checkpoints_json` now persist in the same snapshot, so a
   composition remainder cannot be re-spent by standalone turns and vice versa.
2. **P1-2 — three-way parallel merge.** `_merge_evolution_carries` compares each
   peer to the base first; unchanged entries are not writers, changed keys are
   deltas, equal replacements are compatible, divergent replacements are fatal.
   Deletions are explicitly *not* representable (the U09 document has no
   tombstone), and unknown top-level document fields are preserved/refused, never
   dropped. Real two/three-turn saved parallel evolution is pinned.
3. **P1-3 — stopped/no-effect is not success.** `CompositionSettlement.accepted`
   refuses a stopped (atomic-rolled-back) recipe and a zero-time, no-authoritative-
   change result; F2 refuses before any event/clock/checkpoint, and F3 refuses
   independently even for a forged F2 `accepted/success`. A fractional stage that
   spends real minutes and persists carry remains a real effect. Rolled-back atomic
   stages are charged no time.
4. **P1-4 — one wall-clock interval.** Global elapsed is now the max over a
   parallel group's actually settled elapsed instances (never the sum, never
   shared/instant), a shared child must fit the parent's **actual** window, repeated
   shared instances must be distinct, a same-target shared child is refused by the
   single interval identity (the `continue_interval` bypass is removed), and an
   actual interval beyond `max_total_minutes` is a fatal refusal.
5. **P1-5 — exact carry across precision changes.** `apply_chunk` refines the rate
   onto the coarsest exact powers-of-ten grid that also represents the persisted
   remainder; the rational value is never truncated or reset. If the required grid
   exceeds the U01 contract, it fails closed and leaves the document untouched.
   Fractional → integer → fractional with a checkpoint reload is pinned.

## What was actually changed (files)

Source:
- `apps/api/app/services/ure_composition_trusted.py` (new) — single trusted
  preparation + recomputation entry point for composition **and** standalone
  evolution, plus `accepted` predicates.
- `apps/api/app/services/ure_composition_states.py` — three-way U09 merge, per-group
  actual-clock accounting (max for parallel), shared-window enforcement, fatal
  marker table, captured instance windows.
- `apps/api/app/services/ure_evolution_checkpoint.py` — exact carry-grid
  refinement, absolute interval identity only, `continue_interval` removed.
- `apps/api/app/services/state_transition.py` — pre-executor baseline for both
  reviewed paths, independent comparison, recomputed-field copy, explicit reviewed
  time ownership.
- `apps/api/app/services/action_executor.py` — both branches call the trusted
  helpers and refuse no-effect/stopped settlements.
- `apps/api/app/services/ure_composition_rule.py`, `rule_engine.py` — unchanged
  additive contract from ADR-02 (`rate_scale`, interval start pass-through).

Tests:
- `apps/api/tests/test_ure2_review_repair.py` (**new**, 21 tests — one focused
  regression per finding + tamper matrix for both paths)
- `apps/api/tests/test_ure2_composition_f3_recompute.py` (18)
- `apps/api/tests/test_ure2_composition_interval.py` (7; shared-window tests now
  assert the corrected contract)
- `apps/api/tests/test_ure2_evolution_interval_identity.py` (**22** collected —
  earlier text said 21; the parameterised count is 22)
- `apps/api/tests/test_ure_composition_branch.py` (parallel elapsed assertion
  updated to the corrected max-of-peers clock)
- `apps/api/tests/test_ure2_evolution_carry_merge.py` (existing merge law kept)

Docs: this file; dated authority notes in `AGENTS.md` and
`docs/PROJECT_MASTER_PLAN.md`.

Schema stays **v16**. No migration, no new store, no new public API field, no
change to the formal route.

## Exact local results (final candidate)

All Windows-local, feature worktree, main-checkout venv interpreter with
`PYTHONPATH=D:\BaiduNetdiskDownload\pe-ure2-test\apps\api;<...>\apps\api\tests`.

| command | result |
| --- | --- |
| full backend `pytest -q` | `4195 passed, 3 skipped, 1 warning`, exit 0, 496s |
| focused + affected suites (25 files, together) | `238 passed`, exit 0 |
| F3 runtime/persistence regression suite | `81 passed`, exit 0 |
| `start-eden.ps1 -CheckOnly` (Windows PS 5.1) | exit 0 (Python 3.12.10, Node 24.14.0) |
| all URE-prefixed suites (`tests/*ure*`) | `1640 passed, 1 skipped` |
| independent focused review subset (`07`) | review_repair 21 + interval 7 + branch 26 = `54`; f3_recompute 18 + evolution_identity 22 = `40`; partial/runtime/time/world_stages = `36` — all passed |

Logs: `…\eden-dispatch\06-focused-pytest.log`, `06-full-pytest.log`,
`06-persistence.log`, `06-windows-check.log`, plus `06-after-05-repro-*.log`
(the reviewer's five repros re-run against the repaired code). The independent
review itself is `07-final-review.md` + `07-focused-final-review.txt`.

### Evidence corrections (record-only, no code change)

1. `06-source.diff` (`ff893e62…a9f7`, 170,134 B) is a **lossy-encoding scratch
   copy**, not a reproducible candidate fingerprint: it was written through a
   PowerShell 5.1 ANSI/`Out-File` round trip so non-ASCII characters were
   mangled, and `git diff` cannot regenerate those bytes. The authoritative
   patch of record is `08-accepted-source.diff` (169,619 B, UTF-8/binary-safe,
   sha256 `dbcf7ff2f4227e38136ef2bb4ae0fd5e77da43933eca77383389b15095cbf751`),
   produced by capturing `git diff --binary` stdout bytes directly. Its per-file
   SHA256 manifest is `08-source-manifest.sha256`. The tree fingerprint
   `e91f11a0…17ce` quoted by the architect could **not** be reproduced by any of
   the standard digest schemes tried here (raw / LF-normalised bytes, git blob
   SHA-1, several list formats); it is therefore recorded as an *unverified
   reference value*, and the per-file manifest is the fingerprint to trust.
2. The implementing CLI's `exit 1` was **not** a test failure. `06-repair-events.jsonl`
   holds 594 events with exactly one `error` at idx 126: a
   `provider.transport` / `ECONNRESET … status 200` while reading the response;
   the session resumed at idx 127 and ran to `REVIEW_READY` at idx 593. The two
   `step_start`s without `step_finish` are idx 125 (swallowed by that transport
   reset) and idx 592 (the final text step). `06-repair-stderr.log` is 0 bytes
   and the stream contains no pytest failure or assertion error.
3. `test_ure2_evolution_interval_identity.py` collects **22** parameterised
   cases, not 21 as the earlier note said.

## Unresolved / out of scope

- Contest composition nodes remain refused (no accepted event + per-node audit).
- No `progress` composition node; no NPC action authority; no time-policy change.
- `CompositionNodeSpec` remains unable to express `shared_interval`/`instant`; the
  corrected shared-window law is proven at the engine contract the runtime relies
  on, not by widening public admission (per the architect's explicit instruction).
- Full URE 2.0 / U10 is **not** accepted; this is one bounded feature batch.
- GitHub CI was not dispatched or waited on.

## Next step

Chief-architect approval of the remaining-U10 architecture in
`09-u10-complete-architecture-proposal.md` (read-only proposal, no source changed).
Implementation of that batch is a separate authorization. Full URE 2.0 / U10 is
still not accepted.

