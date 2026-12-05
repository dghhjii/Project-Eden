# NPL2-N08 composition execution — implementation checkpoint (2026-12-06)

Status: **IN_PROGRESS / integrated same-stage system composition candidate / NOT LOCAL_ACCEPTED**. This is a real code checkpoint, not a claim of full N08 contract closure. No N09 advancement.

## Baseline
- N07 exact tested SHA c80a3c55af95a3e1ba9c9aea369fe2835ced0023: finite LOCAL_ACCEPTED. User-forwarded OpenCode report work/eden-n07-recheck-c80a3c5.md: all three groups rerun at that SHA (52 + 102 + 66 = 220 unique passed); targeted 2 overlap the first group, both focused mutation probes detect faults. No additional blocker. See N07 execution record for limits.
- Documentation-only acceptance successor ddd219218cc35aae74d9a23709e5c9702414dc4f.
- Feature branch feature/npl2-n08-composition-execution-20261206; code/test checkpoint 9374704c04e0dac7a06ba33d90d3138a4b724c83. Documentation successors do not alter production code.

## Delivered implementation (not locally executed)
- narrative_dsl.py and npl_dsl_compiler.py: explicit reviewed V2 execution_mode=atomic_stage, legacy preview-only remains inert and its normalized representation is unchanged. Compile activation plans, bind owner reservations transitively, reject overlapping active roots, separately active nested children, unauthorized player authority and cross-turn temporal activation. This opt-in is an engineering compatibility decision, not a new player permission.
- npl_composition_executor.py: invoke existing actual F2/F3 owner proposals and settlement rather than synthetic effect callbacks; exact binding, audience and scope; sequence, branch re-evaluation after accepted effects, nested invocation/fingerprint; parallel same-snapshot required legs with conservative disjoint append checks, deterministic re-execution through F3 and exact state agreement; optional missing/conflicting legs skipped without dropping required ones. Full detached rollback, receipt integrity, same-turn replay fence and bounded visits. Preserve mandatory V5 pair as one indivisible director step. Delay yields typed game-time boundary without committing any prefix; bounded repeat can settle within one stage or yield a waiting boundary.
- turn_coordinator.py: shared Saved/Ephemeral execution path; reserve explicit reviewed roots before legacy owner loops so required-group rejection cannot leak individual legs. Existing N05 due/expiry remains available. Natural stages and discretionary local director stages use existing authority; at most one director slot, preserve no-intervention and fake-provider selection behavior. Actual director stage proof reused for existing final presentation reconciliation. Existing Saved Turn SQLite transaction owns persistence; no new state writer, schema, route or clock.
- tests/test_npl2_n08_composition.py: actual owner F2/F3, three-family mixed composition (relationship, location closure, restriction), sequence/parallel, real branch rebind, nested fingerprint, optional/conflict/replay, temporal boundary, explicit activation/legacy compatibility, actual reviewed session creation, both API paths, V5 pair with actor effect, and SQLite failure rollback/retry and duplicate request handling. These tests are committed but not run by ChatGPT.

## Remaining scope and disposition
- Delay and repeat across accepted turns require real N09 lifecycle/cursor and N10 scheduler integration; N08 supplies waiting boundaries and same-stage bounded repeat, not a cross-turn resume engine. Waiting-prefix persistence, durable process identity and multi-turn composition are not claimed.
- Explicit player-authorized transfer inside an active composite is not implemented. Existing N02 player transfer remains unchanged; activation rejects reviewed_player rather than synthesizing a player's action. Full composition authority coverage is not demonstrated.
- Parallel merge deliberately rejects incompatible shared writes/row replacements instead of arbitrary last-writer-wins. Not all legal combinations or all 25 individual dispatch paths have been demonstrated in tests.
- No full backend, frontend/browser, Windows end-to-end, real provider, real saves, or local runtime evidence for this checkpoint. No formal N08 acceptance before remaining N08 contract questions and local findings are resolved. No GitHub Actions acceptance and no default full suite.

## OpenCode targeted checkpoint matrix
Use isolated Windows detached worktree at the exact final feature branch HEAD supplied in the handoff. Verify SHA, ancestry and clean original worktree; use project-standard isolated test environment, fake/mock provider and temporary databases. Do not patch the repo or use live credentials/saves. From apps/api:

```powershell
python -m pytest -q tests/test_npl2_n08_composition.py
python -m pytest -q tests/test_npl2_n06_typed_dsl.py tests/test_npl2_n07_conditions.py tests/test_npl_narrative_program.py
python -m pytest -q tests/test_npl2_entity_lifecycle.py tests/test_npl2_resource_capabilities.py tests/test_npl2_n03_social_information.py tests/test_npl2_n04_environment_task.py tests/test_npl2_n05_constraints_scheduling.py
python -m pytest -q tests/test_director_opportunities.py tests/test_external_resource_grant.py tests/test_external_composer.py tests/test_npl_resource_debit.py
python -m pytest -q tests/test_world_review_lifecycle.py tests/test_structured_actions.py
```

The first group must show actual state/receipt transitions and rollback, not only AST structure; verify both API modes, review gating, no standalone leakage, V5 pairing and SQL rollback/retry. Other groups check affected prior owner, compiler, condition, director, review and action consumers. Record each group command, exact SHA, exit code, passed/failed/skipped, elapsed time, tracebacks, relevant positive and negative coverage, original worktree unchanged, and limitations. If an actual failure exists, return it; do not weaken assertions or claim acceptance. Passing this matrix alone does not close the outstanding contract gaps.
