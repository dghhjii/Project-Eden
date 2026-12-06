# NPL2 N12 — Director

Status: **LOCAL_ACCEPTED (finite N12 scope)**
Accepted ref: `acceptance/accepted-bcb3c71` (candidate branch retained separately)
Base: N11 user-reported LOCAL_ACCEPTED SHA `3e5815ce0e1456740d468273fe31719642ee8668`
Source/test checkpoints: implementation `b94118f33055a6a7beab7957164135a288c2ac98`; browser retry-coverage fix `f059e3c1022fa97f5bfb712528c0566daae7f44c`; evidence-bound high-pressure guard `b44684edba6dba4dc264d36b83f3dad93e02b913`; strict typed N11/N10 evidence and relationship-category regression `b1e8311c295b99ffe3cf83f2c19abcb4cee2c586`; final candidate includes status-only documentation handoff commits
Contract: `docs/NPL_2_ARCHITECTURE.md` §5, §6, §8 N12 row and §9.
Execution policy: `AGENTS.md` and `docs/PROJECT_MASTER_PLAN.md` §0.16.

## Functional boundary

N12 is an incremental extension of the existing Director, not a rewrite.

- Preserve existing Observe / explicit no-intervention behavior, opportunity admission, competition, decline, obstruction, scene normalization and F4 budget gates.
- Evidence families: `opportunity`, `competition`, `decline`, `obstruction`, `revelation`, `foreshadow`. Classification is from typed legal proposals, accepted event metadata, typed N11 relations, N10 wait records and verified F7/NPC goal evidence only.
- Strategy directions: `observe`, `foreshadow`, `advance_existing_story`, `raise_pressure`, `alleviate`, `resolve`.
- Intervention categories: `threat`, `opportunity`, `relationship`, `discovery`, `turning_point`, `recovery`.
- Player-selectable styles: `natural_simulation`, `daily_life`, `balanced`, `epic`, `high_pressure`. The style is a per-turn preference; it affects prompt guidance and stable candidate ranking, not permissions or state authority. The UI defaults to balanced when a session is opened.
- Reuse the existing `budget_manager` and its F4 budget checks. No second budget ledger and no extra provider call.
- One shared 60-game-minute cooldown, using the existing `opportunity_rules.COOLDOWN_MINUTES`. F3 records it only after an accepted director intervention (reviewed entity lifecycle, opportunity opening, resource grant or external pair). N08's composition director slot passes the same style and uses the same F3 guards.
- WorldState v20 adds the minimal cooldown projection. Pre-v20 snapshots cannot promote same-named unknown cooldown fields; migration initializes them to zero.
- Cooldown gates only director interventions. Accepted actor-driven F6 and NPL N03–N05 consequences, URE settlement and N09/N10 natural scheduling remain on their existing paths and do not consume the Director cooldown.
- High-pressure style can prioritize an already legal, evidence-backed competition/obstruction candidate; it cannot create scarcity, threats, conflict, loss, hardship or forced character outcomes. Resolve is goal-local and requires terminal evidence with no active work; it is never a global ending.
- Saved and Ephemeral API turns accept the same style. Non-default styles are included in saved request identity; default balanced preserves legacy request hashes.

## Implementation files

### Backend
- `apps/api/app/schemas.py` — DirectorStyle request contract; WorldState v20 cooldown fields and legacy-extra rejection.
- `apps/api/app/services/director_policy.py` — six evidence families, six strategies, six categories, five style guidance/ranking rules, cooldown clock.
- `apps/api/app/services/state_transition.py` — v20 migration and F3-owned cooldown admission/recording.
- `apps/api/app/services/director_opportunities.py` — cooldown filtering, style ranking and JEV policy context.
- `apps/api/app/services/npl_composition_executor.py` — same style/cooldown policy in N08 composition's director slot.
- `apps/api/app/services/turn_coordinator.py` — style propagation through local, JEV and N08 director paths.
- `apps/api/app/services/prompt_builder.py` — typed director policy context for the primary story model.
- `apps/api/app/repositories/sessions.py` — non-default style in Saved Turn idempotency identity.
- `apps/api/app/main.py` — style propagation through Saved and Ephemeral API consumers.

### Web
- `apps/web/src/App.tsx` — player-facing style selector and request propagation.
- `apps/web/src/lib/sessionTurnRequest.ts` — style-aware retry identity.
- `apps/web/src/lib/worldClient.ts` — Saved / Ephemeral request payloads.
- `apps/web/src/types.ts` — WorldState cooldown projection types.
- `apps/web/src/styles.css` — compact style selector.
- `apps/web/tests/sessionTurnRequest.test.mjs` — style/idempotency regression.
- `apps/web/tests/f8ProductFlow.browser.mjs` — actual browser selection and request-body assertion.

### Tests and migration regression
- `apps/api/tests/test_npl2_n12_director.py` — policy taxonomy, all six strategies, styles, game-time cooldown, F3 rejection, Saved/Ephemeral parity, v19 migration and N04 natural-event independence.
- `apps/api/tests/test_story_threads.py` — v18 legacy snapshot drops unrecognized N11/N12 extensions and migrates to v20.
- `apps/api/tests/test_ure2_schema_migration.py` — historical v15/v16/v17 migration now targets current v20.

## Actual Hermes local acceptance — 2026-12-06

Exact tested SHA: `bcb3c71a0601d90426210a3371c76d896c8058d9`.
Hermes used an isolated detached worktree at that exact SHA; the main project worktree remained clean and untouched.

| Command | Exit | Result | Time |
|---|---:|---:|---:|
| `pytest tests/test_director_competition.py -x -q` | 0 | 21 passed | 15.63s |
| `pytest tests/test_npl2_n12_director.py -x -q` | 0 | 11 passed | 2.08s |
| **Total** | **0** | **32 passed / 0 failed** | — |

The competition regression `open_slot` again exposes `领取试行名额`. The N04 natural environment task does not record a Director intervention or consume the Director cooldown. The tested SHA is also present on `acceptance/accepted-bcb3c71`.

This is the exact finite matrix actually run. The broader compatibility commands below are proposed regression coverage, not claims of execution on this SHA. No GitHub Actions, full backend suite, real provider or real player save was used. LOCAL_ACCEPTED does not imply main merge or full NPL2 exit.

## Hermes local acceptance

Hermes is read-only for this batch. Use one new detached worktree at the exact final SHA supplied by the coordinating chat. Do not run tests against or modify the user's main worktree `D:\BaiduNetdiskDownload\Project Eden`. Do not edit, format, repair, commit, push, merge, or change refs. Do not run concurrently. Use temporary databases and fake/mock providers only.

From `apps/api`:

1. N12 policy, current Director behavior and both API scopes:
```powershell
python -m pytest -q -p no:cacheprovider tests/test_npl2_n12_director.py tests/test_director_opportunities.py tests/test_director_competition.py tests/test_director_decline.py tests/test_director_obstruction.py tests/test_scene_director.py
```

2. N11/F7 evidence, event semantics and WorldState migration:
```powershell
python -m pytest -q -p no:cacheprovider tests/test_story_threads.py tests/test_event_semantics.py tests/test_ure2_schema_migration.py
```

3. Existing N02–N10 real consumers and downstream compatibility:
```powershell
python -m pytest -q -p no:cacheprovider tests/test_npl2_n02_consumers.py tests/test_npl2_n03_social_information.py tests/test_npl2_n04_environment_task.py tests/test_npl2_n05_constraints_scheduling.py tests/test_npl2_n06_typed_dsl.py tests/test_npl2_n07_conditions.py tests/test_npl2_n08_composition.py tests/test_npl2_n09_lifecycle.py tests/test_npl2_n10_scheduler.py
```

4. Saved Turn atomicity, backup/restore and database migration:
```powershell
python -m pytest -q -p no:cacheprovider tests/test_session_turn_atomicity.py tests/test_backup_restore.py tests/test_database_migrations.py
```

From `apps/web`:

```powershell
npm test
npm run typecheck
npm run test:product-flow
npm run build
```

Run groups sequentially and stop at the first failed command. Do not run the default full backend suite, GitHub Actions or live provider checks.

## Pass criteria

- Every command exits 0; report exact counts, skips, warnings, elapsed time and logs against the exact SHA.
- N12 tests prove all six strategies and six categories are represented; all five styles have distinct guidance; style changes ranking without creating authority.
- Accepted F3 director interventions set the 60-minute cooldown; repeat director proposals are rejected during it, including N08 composition.
- A v19 snapshot cannot promote forged cooldown values; old v18/v17/v16/v15 migrations remain valid and idempotent.
- Natural N04 environment consequences still settle during an active Director cooldown; existing N03–N10 consumer suites remain green.
- Saved and Ephemeral HTTP paths accept the same style and yield equivalent state for the same synthetic turn.
- Browser selector submits the selected style; retry identity changes when style changes and remains stable for an identical retry.
- Existing budget/no-intervention behavior remains intact. No new JEV call, no real provider, no forced hardship and no real player-save validation is claimed.

No local tests have been run by the ChatGPT development chat. N12 is not LOCAL_ACCEPTED until Hermes reports the complete matrix for the exact frozen SHA.
