# NPL2-N07 — Three-valued condition evaluation and branch selection

2026-12-06 — **LOCAL_ACCEPTED (finite scope; see final report disposition below)**.
Branch `feature/npl2-n07-condition-evaluation-20261206`, exact accepted N06 base `4be37e19817ab26e6452c99fce09143a5afbdcbe`.
Production/test checkpoint `3ca721473ad5cb5f13083c7f68ff00cb481e0e68`. Subsequent commits document the handoff. Verify final remote HEAD and use a fresh isolated detached Windows worktree. No developer-chat pytest, browser or Windows execution; no GitHub Actions.

## N06 bounded LOCAL_ACCEPTED

User-forwarded actual local logs: final repair candidate `4be37e19817ab26e6452c99fce09143a5afbdcbe`, former failed manual-review test 1 passed, complete N06 file 63 passed, both commands exit 0; previous unaffected batches 90, 75 and 221 passed. Effective four-batch total 449 passes (do not double count the single-case rerun). Relative to first candidate b9797e6cbb9372692a021be7a2891ac1d307fee8, only one test file and four documents changed, no production code. Original failure was immutable world identity guard reached by an unrelated draft fixture; repaired same-world compile/edit/confirm path passed. Final OpenCode report not yet available; subsequent concrete findings may reopen the affected scope. The accepted scope is static typed DSL, normalization, bindings and existing review/save/API consumers. Runtime condition evaluation, program execution, full backend and real providers/saves were not verified by N06. No main merge.

## N07 implementation

The N06 V2 graph is compiled and pinned to its exact reviewed capability references, scope and audience. N07 evaluates eight condition families from existing accepted state owners, using a detached invocation-local action validation context; no model calls, clock advancement, resource writes, new state owner or stored program execution. It returns typed true/false/unknown. AND/OR/NOT use strong Kleene logic: NOT(unknown)=unknown, false AND unknown=false, true OR unknown=true. Unknown cannot choose then or else, or satisfy a trigger or prove that a stop condition is false.

| Family | Finite authoritative read semantics |
| --- | --- |
| Numeric | Observer-owned actual integer account, authored rule unit and bound validation. Missing/invalid/unobservable values unknown; no inferred default or access to someone else's account. |
| Game time | Existing WorldState day/minute clock; no wall-clock or hidden time advancement. |
| Entity | Own or co-present canonical character position, authored geography identity, own known static faction identity, and N02 player-local reviewed item availability including departure. Remote or unsupported entity presence unknown, not catalog-as-existence. |
| Social | Observer's own familiarity with retained known evidence; authored faction membership backed by roster, or N03 consented roster; dynamic representation additionally requires both retained observer-known accepted role receipts. Missing proof is unknown. |
| Knowledge | Exact retained observer-known event; explicitly accepted N03 reveal/transmit may convey the retained subject through its validated receipt, exact audience, source and causal link. Missing/pruned/future/hidden evidence unknown; generic causal successors cannot reveal private subjects. |
| Environment | Player-local N04 entry and ordinary-rule modifiers combined with N05 timed constraints. Validate owning snapshots; effects end on existing game clock. Unobservable or invalid conditions unknown. |
| Objective/task | Owner-qualified goal or actual owned task status, with retained known evidence and chronological consistency; absence, foreign owner, missing/older task update evidence unknown. |
| Causal | Exact retained observer-known occurrence, not the truth of its narrative claim or an inferred transitive link. |

Compiled graph conditions are memoized per detached invocation. Trigger false waits, trigger unknown blocks, stop true stops, stop unknown blocks. A true or false branch selects its actual then/else node, false without else yields no-op; unknown selects nothing. Non-branch structure reports ready for the future composition executor, never executes children. The caller may request a typed branch node from the reviewed graph, but N08 must verify actual execution-path reachability before using it. Condition evaluation can be used for repeat stop predicates; N10 owns repeated/delayed execution.

BranchDecision pins program fingerprint, exact snapshot digest/revision, complete observation-world digest (including read dependencies such as NPC daily schedules that need not affect N06 mechanical fingerprint), observer, node and decision. Verification independently recomputes with caller-pinned observer and node. Same-revision state changes, world read-dependency changes, stale compiled fingerprints, observer/branch substitution all reject. Decisions are not bearer authority or write permission; N08 must rebind after each accepted effect and use actual F2/F3 authorities.

Actual read-only HTTP consumers:
- POST /api/game/narrative-programs/{program_id}/preview uses existing Ephemeral request/validation. Untrusted supplied snapshots confer no Saved or execution authority.
- GET /api/sessions/{session_id}/narrative-programs/{program_id}/preview uses get_session(read_only=True), current saved revision and existing review/restore guard. No automatic repair or turn commit.
- Both resolve only the protagonist, never a user-supplied NPC observer; only program ID, revision, status and selected node (or null) returned. Unknown/inaccessible program responses are identical; no raw hidden condition values, event data or proof tokens. No frontend changes.

Explicit limits: finite visibility based on existing N02–N05 authority and evidence contracts, not a new unrestricted omniscient query language. Faction account values, remote NPC location, other actors' private numeric/goal/social state, non-player environment visibility, arbitrary extension entity types and hidden/pruned evidence are not automatically knowable. Knowledge of a disclosed rumor is not a fact-certification mechanism. No actual multi-effect composition, sequence execution, parallel commit, program state machine, delayed/repeated runtime or AI proposals; N08 onward remains necessary. Previous V5 and N01–N06 behavior unchanged. The existing older N07 clock-condition branch is not rewritten; this serial descendant uses the current accepted clock contract.

## Changed code and tests

- apps/api/app/services/npl_condition_evaluator.py
- apps/api/app/main.py (two read-only preview routes)
- apps/api/tests/test_npl2_n07_conditions.py

## OpenCode selective local acceptance

Fresh isolated detached Windows worktree at final exact HEAD; preserve original checkout and previously accepted worktrees. Use native project pytest, fake providers and temporary SQLite. No default full backend, no Actions. From apps/api:

```powershell
python -m pytest -q tests/test_npl2_n07_conditions.py
python -m pytest -q tests/test_npl2_n06_typed_dsl.py tests/test_npl_narrative_program.py
python -m pytest -q tests/test_npl2_entity_lifecycle.py tests/test_npl2_n03_social_information.py tests/test_npl2_n04_environment_task.py tests/test_npl2_n05_constraints_scheduling.py
```

Require all new cases to run: three-valued truth tables, eight condition families, actual branch selections, game-clock transitions, actual F3 resource change, item appearance/departure, N03 explicit disclosure and consented dynamic representation, N04 task and goal change, N05 active/expired restriction, owner/audience and missing/private/future evidence, NOT unknown, trigger/stop gates, stale exact state/world/observer proof, same-world actual review-confirm save and both real read-only preview endpoints (no provider, no save/clock/history mutation, no unauthorized NPC preview). Require prior N06 and directly read owner contracts to remain compatible. If a failure occurs, capture full traceback and exact field evidence; OpenCode does not patch. Record exact SHA, counts, skips, elapsed, exit codes, worktree cleanliness and retained limits. No frontend source changes; dedicated N07 UI, historical schema forward upgrades, native launcher, full backend, actual model/saves and N08+ execution remain unverified; do not automatically broaden unless concrete risk emerges. No N08 until local disposition.



## 2026-12-06 — N07 selective NOT PASS and test-only fixture repair

Exact initial candidate `c7d0e5f6b24bcfbd54618d1a84aebd017903c8b1`: user-forwarded OpenCode Windows logs, N07 50 passed / 2 failed; N06 and original narrative regressions 102 passed; entity/N03–N05 regressions 66 passed. Total 218 passed / 2 failed across those three groups. Final local report still being prepared; no complete report or fresh recheck read here. N07 remains NOT LOCAL_ACCEPTED.

The shared N07 branch fixture previously called N06 simple(), which always registers a schedule referencing ordinary rule "work". The N02 ordinary item world does not provide that required eligible rule; this is why item test compilation was rejected by the N05 "cannot restrict dedicated authority or no-op" guard. The other failed fixture explicitly registered N05 meeting as apply but the helper hardcoded scheduling/schedule, triggering the correct N06 "schedule operation mismatch" guard.

Test-only repair `33113c35ea5deb80f2dd1b6cc117f2784df56c30`: allow the branch fixture to accept an explicit existing typed effect node, without minting an unrelated schedule. Item test binds entity/state_change to the reviewed ordinary-letter definition, asserts no other entity definition added and both branch leaf dependencies bind the actual item; preserves real introduce/state_change/depart F3 transitions and checks branch false/true/true/false plus actual availability after each transition. Environmental test binds constraint/apply to the existing meeting definition, explicitly proves the previous wrong scheduling/schedule reference remains rejected, checks actual active/expired durable records and rule availability, and retains true/false/true branch checks using real N05 F2/F3 and accepted game time. No production guard changed, no mock replacement of compiler/evaluator/owner transitions, no weakening of assertions.

Required isolated Windows recheck at final exact handoff HEAD, from apps/api:
```powershell
python -m pytest -vv --tb=long tests/test_npl2_n07_conditions.py::test_actual_item_lifecycle_updates_entity_condition_not_catalog_identity tests/test_npl2_n07_conditions.py::test_actual_n05_constraint_changes_environmental_branch
python -m pytest -q tests/test_npl2_n07_conditions.py
```
Preserve original 102 and 66 passes for unchanged production/other tests; no default full suite or Actions. Record exact SHA, exit codes, counts/skips and traceback on any failure; OpenCode does not patch. The two original tests never reached their intended condition paths; repair is a source diagnosis pending actual execution. Do not mark N07 accepted or start N08 before required recheck and any concrete final report findings are dispositioned.

N06 clarification: final report work/eden-n06-recheck-4be37e1.md is a targeted PASS, not a whole-module fresh pass. Architect's finite static DSL acceptance uses combined 63 fresh plus 386 unchanged prior passes (449 effective), documented separately in N06 branch docs commit 8164ceb753e91026707b43ff0b4b0e2d40f753b0. The N07 initial 102 regression passes are additional actual descendant evidence, not full runtime composition integration. Retain all prior exclusions; no main merge, no real provider/saves, no actual N08+ execution claim.


## 2026-12-06 — N07 finite LOCAL_ACCEPTED (final local report)

Exact tested SHA `c80a3c55af95a3e1ba9c9aea369fe2835ced0023`: user-forwarded final OpenCode Windows report `work/eden-n07-recheck-c80a3c5.md`, no additional failures or issues requiring repair. All three batches actually rerun at this same SHA: N07 52 passed, N06/legacy narrative 102 passed, entity/N03–N05 66 passed (220 distinct test instances total); two targeted repaired cases 2 passed, included in 52, not counted twice. The real item introduce/state_change/depart and active/expired constraint transitions drove expected branch changes; both targeted mutation probes caused their corresponding tests to fail. Compared to c7d0e5f, only the N07 test and four documents changed, no production changes. **LOCAL_ACCEPTED for finite N07 condition evaluation and read-only previews**; no full backend, frontend, Windows end-to-end, live providers, real saves, cross-turn or composition execution coverage. Other condition families were not individually audited for assertion strength. Evidence is user-forwarded; developer chat did not open local report directly. No main merge or Actions. N08 is the next serial feature, from the accepted successor tree; preserve this tested SHA and its production tree.
