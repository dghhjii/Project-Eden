# URE 2.0 — U11 AI recipe proposal interface

**Status:** LOCAL_ACCEPTED at `2794ed0f3f1d995f011aa1a8a9617eb70a105193` (see final record below)  
**Starting accepted producer:** U10 candidate `52018a9b100d494e85e72d8d2555a30b26743722`  
**Branch:** `feature/ure2-u11-ai-recipe-interface-20261205`  
**Formal contract:** [URE_2_ARCHITECTURE.md](URE_2_ARCHITECTURE.md) §6 U11 and §7 U11 row.

## Objective

Extend the existing F4/JEV structured port so a model can propose a genuinely new, bounded composition graph over capabilities already registered and approved by the backend. This is a proposal interface, not a model execution or authority interface.

## Existing implementation

The accepted U10 tree already contains the initial U11 modules and unit tests:

- `ure_recipe_admission.py`: versioned graph admission and operation allowlist.
- `ure_recipe_bridge.py`: strict extraction of the reserved JEV answer key.
- `ure_recipe_consumer.py`: Fake-JEV-shaped port consumer, bounded telemetry and no-provider outcome.
- `ure_recipe_dependencies.py`: schema/formula/world/permission dependency digests and cache invalidation.
- Corresponding admission, bridge, dependency and consumer tests.

These components are reusable foundations only. They are not yet wired to the actual player and NPC consumers, and the current operation allowlist is not a substitute for binding concrete rule IDs to the live RulePackage.

## Implementation requirements

1. **Capability binding.** Build a bounded catalog from current backend-reviewed RulePackage definitions and the actual WorldState. A proposal node must reference a registered capability/rule ID. Derive operation family, write set, permitted parameters, target and limits from backend definitions; never trust model-supplied IDs, write keys or authority.
2. **Strict graph admission.** Keep a versioned exact-key schema; reject unknown keys, unknown capability IDs, family mismatch, invalid node/edge references, cycles, duplicate identities, write conflicts, unsupported time modes, oversized graphs and budgets. Do not allow arbitrary code, formulas, recursive expansion or model-authored outcomes.
3. **Allowed proposal families.** Model proposals may use only registered U07 production, U08 allocation and U09 evolution capabilities. U05 contest and U06 progress remain excluded from model proposals and stay behind their existing trusted paths.
4. **F4/JEV integration.** Use the existing JEV port and task router. Local exact actions/recipes run first. Request a recipe only for an eligible explicit planning task, under existing budget/usage accounting, and batch questions where possible to avoid an unnecessary extra provider call. No live provider.
5. **Player consumer.** Return an admitted proposal through an actual player API flow, covering both ephemeral and saved sessions. The player must explicitly accept a proposal before it can become actionable. Revalidate current world, permissions, budgets and all referenced capabilities on acceptance.
6. **NPC consumer.** NPC-originated recipe plans must pass the existing F6 goal/plan acceptance rules. A model proposal alone never changes NPC plans or world state. Any resulting world effect continues through the existing F2/F3 authority path.
7. **Dependency-aware cache.** Cache normalized graph structure only. Bind schema, formula, world/snapshot and permission digests; invalidate on any incompatible change; re-admit and rebind on every invocation. Cache hits never grant eligibility or authorization.
8. **Telemetry and fallback.** Record bounded admitted/refused/no-provider/cache outcomes and integrate actual JEV usage with existing F4 budget and usage ledgers. If JEV is unavailable, continue local exact behavior; do not fabricate a proposal.
9. **No side effects from proposal.** Proposal generation and refusal are read-only. No costs, time, events, inventory, progress, evolution, plan or save writes occur until a separately accepted action reaches F2/F3 or F6 as appropriate.

## Required acceptance matrix

| Area | Required evidence |
|---|---|
| Novel valid graph | Fake JEV proposes a new legal graph using registered capability IDs; backend binds it to current rules and returns the normalized graph |
| Forged / unknown | Unknown capability, forged rule ID, operation-family mismatch, arbitrary write key, extra keys and model-authored authority are refused |
| Ambiguous / stale | Duplicate IDs, missing references, cycles, write conflicts, stale world/formula/schema/permission digest and changed snapshot are refused |
| Cache | Structure-only bounded cache; dependency change invalidates; every hit still revalidates the live proposal |
| Player | Actual ephemeral and saved API consumer; proposal is visible as a proposal, explicit acceptance required, no proposal-generation side effects |
| NPC | Actual NPC/F6 consumer; invalid or unaccepted proposal cannot create or update an NPC plan; F6 acceptance is required |
| Budget / telemetry | Local exact path avoids JEV; budget denial and unavailable JEV fall back safely; usage and bounded telemetry reflect actual calls |
| Authority | No model-issued world writes or outcomes; accepted effects remain under F2/F3; proposal failure leaves WorldState and SQLite unchanged |
| Compatibility | Existing U10 saved/ephemeral composition behavior, U05/U06 trusted paths and old saves remain unchanged |

## Delivery discipline

- Preserve every U10 and earlier commit. No force-push, overwrite, manual CI dispatch or waiting for GitHub Actions.
- Use Fake JEV and temporary databases only; no real provider credentials, real saves or real novels.
- The sole ChatGPT development chat writes all project files and GitHub commits. Codex only dispatches/checks/forwards. OpenCode only performs the final Windows-local acceptance after the whole U11 feature is frozen.
- Do not declare U11 complete until the actual player and NPC consumers, both API scopes, negative authority tests and the full local acceptance matrix pass.


## Integrated implementation checkpoint (2026-12-05)

Code/test checkpoint: `f2a8097032ffb8f72a64994aa9a1e1e40e9188e1`. Preserves `e3fe2c9fdf62117fe556e2050e38ff53597179f9` and the accepted U10 ancestor. Current branch HEAD includes the documentation handoff.

- Live reviewed U07/U08/U09 catalogue binds actor, rule, actual donor/recipient write sets, time and permitted parameters. Conditional/targeted/reserved mechanisms not safely supported by the dynamic graph remain excluded.
- Player saved and ephemeral turn APIs can return a normalized proposal; explicit one-time structured selection is tied to the exact snapshot and scope. F2 and F3 independently reconstruct the accepted graph and settle via the U10 runtime, atomically within one turn. Dynamic v3 audit records preserve v1/v2 formats and are independently reconstructed from stored pre-turn state; no invented F5 receipt.
- NPC recipe question is batched into the existing F6 social request, using the existing goal/task/plan acceptance path, with fallback to the local plan. Admitted recipe steps are pending `other` plan steps, not simulated completion or a new autonomous mathematical action executor.
- F4 uses existing budget preflight and usage accounting, with bounded recipe output estimates, no additional provider call for confirmation and fallback on disabled/denied provider. Cache retains normalized structure, not authorization or outcomes; world/snapshot/rule dependencies are checked again.
- New actual-API Fake-JEV tests exercise saved/ephemeral proposals, explicit confirmation, three solver families, stale/forged/consumed offers and refusal. F6 tests exercise real social batch and accepted pending plans, stale/invalid responses and budget denial. Tests are committed but have NOT been executed by the development chat.

### Historical open acceptance boundaries at the earlier checkpoint

This earlier checkpoint is NOT LOCAL_ACCEPTED. The submitted planning request is handled as an explicitly accepted zero-simulation-time turn; it updates technical revision/history and existing F4 usage metadata, even if the proposal is refused. It must not modify simulation clock, resources, events, tasks, goals or composition checkpoints. This implementation choice does not prove the original literal no-SQLite-write requirement in item 9 / the Authority row; that criterion remains open if interpreted to include technical revision/history/usage. Do not mark the original criterion passed merely because simulated fields are unchanged. NPC pending F6 plan acceptance does not establish automatic execution of recipe steps. Process-local offer tokens expire on restart; saved execution is additionally subject to normal revision and transaction checks. No real provider or player save was used.

### Local validation commands

Use the exact delivered branch HEAD, verify clean checkout and SHA before execution. In `apps/api` using the existing project test environment:

```powershell
python -m pytest -q tests/test_ure_recipe_admission.py tests/test_ure_recipe_bridge.py tests/test_ure_recipe_dependencies.py tests/test_ure_recipe_capabilities.py tests/test_ure2_recipe_consumer.py tests/test_ure2_u11_recipe_consumers.py
python -m pytest -q
```

In `apps/web`:

```powershell
npm run typecheck
npm test
npm run test:review-page
npm run test:product-flow
npm run build
```

Repeat the U10 local Windows CheckOnly, isolated startup, save/restore, idempotency and port-shutdown procedures, and include dynamic v3 saved history and replay in the checks. All tests use synthetic worlds, temporary databases and fake providers. Report actual commands, exit codes, failures, counts, exact SHA and logs; do not change files, fix tests, commit or push. The sole development chat owns any repairs. No manual GitHub CI dispatch or waiting.


## Contract-gap repair (2026-12-05)

Code checkpoint before documentation: `aeb90a4ced4254fc181439c9e2748d52e0aab8dc`. Previous integrated candidate `24973eed5bb710ce14a65d17d7ed2a22e2d4c7ed` is preserved as an ancestor. The following supersedes the earlier implementation description for the two gaps; it is not executed acceptance evidence.

- Saved preview/refusal uses SQLite mode=ro plus query_only, no migration or repair writes, no turn coordinator or append_turn, and unchanged revision/history/world state. Ephemeral preview does not advance the simulation. F4 preview costs are recorded outside SQLite in a bounded per-save atomic JSON journal; budget preflight includes pending costs and a later legitimate saved turn folds them into the ordinary F4 ledger atomically. Request identities prevent rebilling retained preview requests, and cleanup after commit recognizes committed usage IDs. Ordinary non-preview saved turns retain CAS concurrency.
- NPC recipe plans are accepted via the existing F6 evidence/task/goal rules, with private admission evidence; ordinary narrative creation/completion cannot manufacture or complete reserved steps. Local deterministic waiting intervals (等待 / 等一等 / 休息 / wait) select at most one due actor-local plan, preserving exact player action priority. F2 independently binds the accepted graph to current capabilities; F3 recomputes U10 math, elapsed time, event, cursor and plan completion, never inferring goal completion. SQLite v4 NPC audits bind the prior accepted plan, scope and graph; commit and recovery replay the math and verify the projection. Existing v1/v2/v3 audit formats remain supported.
- Tests added in `test_ure2_u11_recipe_consumers.py`: actual saved and ephemeral consumers, strict read-only connection and SQL snapshot invariance, denied/invalid proposal, pending F4 budget and usage merge, repeated request refusal, F6 admission to local math and audit replay, forged marker/absent admission/stale task/repeated settlement refusal.
- Explicit engineering boundaries: one-process local API; pending journals are separate from SQLite backups, and incompatible restored saves or changed budget settings fail closed rather than erase costs. Provider response to journal persistence is not crash-atomic; journal failure is not proof that a provider did not incur a charge. Offer tokens expire on restart. NPC execution is bounded to actor-local approved capabilities and a local waiting interval, not simultaneous execution alongside arbitrary player actions. No cross-actor NPC allocation authority, real provider validation, or real-save access is claimed.

### Verification status and next action

The development environment could read/write via the GitHub connector, but a read-only git ls-remote attempt failed with exit 128, Could not resolve host: github.com. No isolated executable worktree was obtained. The new tests, full backend regression, Web and Windows checks have **not been run**. Neither contract is certified closed; U11 is not released for OpenCode acceptance. No manual CI dispatch or waiting. Remain on this feature until required execution evidence is available and remaining issues are repaired.

When execution is available, use exact HEAD in an isolated checkout with synthetic worlds, Fake JEV and temporary SQLite, starting with:

```powershell
cd apps/api
python -m pytest -q tests/test_ure_recipe_admission.py tests/test_ure_recipe_bridge.py tests/test_ure_recipe_dependencies.py tests/test_ure_recipe_capabilities.py tests/test_ure2_recipe_consumer.py tests/test_ure2_u11_recipe_consumers.py
python -m pytest -q
```

Then the Web/Windows commands above, including v3/v4 recovery and no duplicate effects or charges. Verify clean checkout and exact HEAD; capture actual exit codes/counts/logs. No handoff to OpenCode until the feature is judged complete by the sole development chat.


## Final local revalidation candidate (2026-12-05)

Supersedes prior handoff restrictions and incomplete verification status; earlier checkpoints and evidence remain historical.

### Evidence and scope

- User-reported full Windows acceptance on `c60f0675e5d2e37085a9f05510c150f502e5a456`: FAIL. Focused U11 65 passed / 1 failed; backend full 4301 passed / 3 skipped / 9 failed / 2 warnings, 648.63 seconds, exit 1. Web typecheck, 21 unit tests, 4 review-page tests, 1 product-flow test and build passed. Windows CheckOnly plus six isolated startup/restore/idempotency/shutdown checks passed. User reports U11 business matrix exercised by existing test entry points, no separate process-level Fake JEV entry. User reports original worktree clean/unchanged. Local report `C:\Users\欲望钟摆\Documents\Codex\2026-12-05\new-chat\work\eden-u11-acceptance-c60f067.md`; logs `work/log-u11-c60f067-*`. The development chat has the reported summary, not direct access to those local files.
- Frozen code/test content is `593447a2cd37f9b5a10590312e114d1f7a39ed97` plus the final documentation handoff. Nine reported failures have source-level fixes: canonical write-set order at U11 admission; strict JEV missing-schema diagnostic; seven stale V1 context-bridge calls updated to V2 mandatory live capabilities. Tests preserve or strengthen the rejection, cache, and no-authority assertions. No new production change after `593447a2cd37f9b5a10590312e114d1f7a39ed97` is needed for the supplied report. These repairs have not yet run on the new exact SHA.
- Compared with `c60f067`, code/test changes are limited to `apps/api/app/services/jev_port.py`, `apps/api/app/services/ure_recipe_admission.py`, `apps/api/tests/test_jev_recipe_port.py`, `apps/api/tests/test_ure_recipe_admission.py`, and `apps/api/tests/test_ure_recipe_bridge_context.py`. Documentation: this file and ACTIVE_WORK.md. No other feature changes.
- Current main observed `bd5ad64897b352af1787c8cd0b9a12b96e68d1e4`; U10 accepted branch remains `52018a9b100d494e85e72d8d2555a30b26743722`. Development chat retried read-only git ls-remote and received exit 128 / Could not resolve host: github.com; no executable full checkout available here. Source checks and GitHub ancestry verification are not test passes.

### Final exact-SHA acceptance instructions

OpenCode may now run the complete unified acceptance, on the exact frozen HEAD communicated by the sole development chat, without editing any project source, tests, configuration, dependencies, documentation or Git refs. Verify original worktree, origin, no new uncommitted or unpushed work; use only an isolated detached worktree or safe copy at that SHA, synthetic worlds, temporary database and Fake JEV/mock providers. Do not use real saves or real credentials.

In apps/api with the existing test environment:

```powershell
python -m pytest -q tests/test_jev_recipe_port.py tests/test_ure_recipe_admission.py tests/test_ure_recipe_bridge.py tests/test_ure_recipe_bridge_context.py tests/test_ure_recipe_dependencies.py tests/test_ure_recipe_capabilities.py tests/test_ure2_recipe_consumer.py tests/test_ure2_u11_recipe_consumers.py
python -m pytest -q
```

The expanded focused matrix explicitly includes the two modules omitted by the original focused list. All focused tests must pass; full suite must exit 0 with no failures/errors and only justified existing conditional skips. Record actual collection counts, not a fixed expected count. Verify real saved/ephemeral player preview, zero SQLite writes and no revision/time changes, F4 pending-usage budget and merge, stale/forged/repeated rejection, F6 admission then local mathematical settlement, v3/v4 audit replay and no duplicate effects. In apps/web repeat typecheck, test, test:review-page, test:product-flow and build. Repeat previous Windows CheckOnly and isolated startup/restore/idempotency/shutdown matrix. Keep explicit limitation that there is no separate Windows process-level Fake JEV entry; use existing genuine API integration tests for U11 behavior, not a claim of a new process-level test.

Return exact HEAD, commands, logs, exit codes, counts, failure traces, existing skip rationale and original-worktree cleanliness. No test or code changes by OpenCode. Preserve known actor-local waiting-only NPC and preview-usage-journal limitations documented above; do not claim broader behavior or crash-atomic billing. No manual CI dispatch or wait. Do not mark LOCAL_ACCEPTED until this exact candidate passes the required matrix and the same development chat records evidence. Do not advance U12 or NPL2 before that decision.


## U11 formal local acceptance (2026-12-05)

**LOCAL_ACCEPTED** at exact tested SHA `2794ed0f3f1d995f011aa1a8a9617eb70a105193` on frozen branch `feature/ure2-u11-ai-recipe-interface-20261205`. Remote HEAD independently matched. User forwarded OpenCode PASS: U11 90 passed; full API 4320 passed, 3 existing conditional skips, 0 failed, 700.98 s; Web typecheck, 21 unit, 4 review-page, 1 product-flow and build passed; Windows CheckOnly and isolated flow 7 checks passed. All nine previous failures disappeared without weakening assertions. Original worktree clean and unchanged; isolated tracked files unchanged, ports released. Report: `C:\Users\欲望钟摆\Documents\Codex\2026-12-05\new-chat\work\eden-u11-acceptance-2794ed0.md`; logs `work\log-u11-2794ed0-*`. Evidence is user-transmitted; development chat did not directly read local logs.

Accepted limitations: U11 business matrix uses real API integration tests, no standalone process-level Fake JEV black-box entry. NPC execution only actor-local approved capabilities in local waiting intervals. Pending usage journal is not crash-atomic and has separate backup/restore boundaries. Ordinary planning turns may still write technical revision/history/usage; dedicated recipe preview uses read-only SQLite. Do not generalize preview zero-write guarantees to ordinary turns. No live provider or real-save validation. No merge to main implied. URE2 formal exit remains U12; NPL2 follows U12.
