# Project-wide dependency-driven coordination — authoritative ownership register

User decision 2026-12-03, superseding former current-phase-only scheduling. Existing document path retained; [live #268 table](https://github.com/dghhjii/Project-Eden/pull/268), [Main acceptance #7373496233](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7373496233), and [frozen baseline/candidate snapshot #7373613678](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7373613678) are the current dispatch ledger. A alone owns management docs/integration/CI. Five actual Chat-mode windows; no real provider/user save. Main is 9003dc784b3fa688629db21ba848ed57e48af7f3; #268 remains Draft at old head eff7ec4e9aeabf1d7210f7dbab6f6b5d42bc3168 pending semantic four-document reconciliation. All later ownership tables are snapshots; live assignments are maintained in #268.

## Baseline and dependencies

Main `9003dc784b3fa688629db21ba848ed57e48af7f3`, PR #296 formally merged and independently accepted by Main CI47071268639 (all three exact-checkout jobs green; API2685/2skip/1warning). F0–F7, URE1, NPL1, F8 retain their formal finite acceptance. #268 `feature/ure2-u01-math-core` remains frozen Draft at head `eff7ec4e9aeabf1d7210f7dbab6f6b5d42bc3168`, original base `582616060904798c1b5d66c3b61747c92c772ac4`; current-main compare 85 ahead/3 behind, merge-base old main. Main's three commits are `6a918cea09f6f23918414afd6da2a5bb359bad3e`, `3cf69b69adf3bc12fab1df2d4384f38c3174ed25`, `9003dc784b3fa688629db21ba848ed57e48af7f3`. Four management paths require semantic reconciliation before #268 moves. Eight child pins are frozen and not directly integratable; see the exact matrix below and #7373613678. U01–U04 Draft-module acceptance only; U05, URE2 and NPL2 formal exits remain open. READY = prerequisites for named slice met, registered owner before writes; HOLD = immutable source waiting exact CI/review; BLOCKED = actual dependency with single resolver and recovery; UNCLAIMED = no writes until registration. Child green does not mean merged-main acceptance.

```mermaid
flowchart TD
 F8[Accepted F8 and 1.0] --> U1[U01-U04 pinned math attributes calibration checks]
 F8 --> N1[N01-A V5 registry dispatch]
 F8 --> N7A[N07-A clock conditions candidate]
 U1 --> U5[U05 actual contest]
 U1 --> U6[U06 progress]
 U1 --> U7[U07 production]
 U1 --> U8[U08 allocation]
 U1 --> U9[U09 evolution]
 U5 --> U10[U10 actual composition]
 U6 --> U10
 U7 --> U10
 U8 --> U10
 U9 --> U10
 U10 --> U11[U11 AI interface]
 U11 --> U12[U12 URE2 formal exit]
 N1 --> N2[N02-N05 operation consumers]
 N1 --> N6[N06 typed DSL]
 N7A --> N7[N07 full conditions]
 N6 --> N7
 N2 --> N8[N08 composition]
 N7 --> N8
 N8 --> N9[N09-N11 lifecycle evolution lineage]
 N9 --> N12[N12-N13 director and recipes]
 N12 --> N14[N14 integration and N15 formal exit]
 U12 --> N14
 U12 --> F9[F9 formal entry]
 N14 --> F9
 F9 --> F11[F11 formal visual acceptance]
 F11 --> F10[F10 real provider last]
```

Edges are broad completion/consumer dependencies, not a whole-stage implementation lock. Independent subnodes may proceed with actual frozen contracts. Later-stage independent work can be registered on satisfied real prerequisites; F9/F11/F10 formal gates unchanged. No temporary public API or placeholder authority.

## Five-window exact tasks (current snapshot; live updates on #268)

| Owner / task | Frozen work / exclusive path / current PR | Contract, focused evidence, CI and recovery |
| --- | --- | --- |
| A — sole coordinator and integration writer | #268 `feature/ure2-u01-math-core`, old head `eff7ec4e9aeabf1d7210f7dbab6f6b5d42bc3168`; current task is the four-document semantic merge only: `AGENTS.md`, `docs/PROJECT_STATUS.md`, `docs/ROADMAP.md`, `docs/URE_2_PARALLEL_COORDINATION.md`. | Keep all code/worker branches unchanged. Create a merge commit with old #268 head as first parent and accepted main `9003dc784b3fa688629db21ba848ed57e48af7f3` as second parent; exact Branch+PR CI and non-author review required. #268 remains Draft. |
| B — existing pins held | #291 `e8272d668fdf846fa7b366109b2d1a36bf352508`; #294 `65a0e9063549265444ca22abdd8788062fef9eb9`; #297 `6edaa51504f6317bff9b09433bcef7eca0b581de`. | #291 U05 capacity/privacy four registered paths, B final #7372846250 and C/D reviews; #294 N01-A three registered paths, B pin #7372821239/E review #7372511044; #297 N07-A two registered paths, B pin #7372750523/C review #7372620072. Keep all refs immutable; no direct integration before #268 reconciliation. |
| C — #293 held; new U05 test PR #301 | #293 head `1344fb85189b5bb84788ae17188f21c5ef4bc6ff`, sole old file `test_ure_contest_post_contest_opportunity.py`; new PR #301 `feature/ure2-u05-categorical-immunity`, head `417e164d293b8ec22ef3968f35b6138fbc9e6306`, only `apps/api/tests/test_ure_contest_categorical_immunity.py`. | #293 pin #7372839090/A independent source+CI concurrence #7372380369. #301 author pin #7373851948; Branch47075822044 all 3 exact-head jobs green, API3212/2skip/1warn. B/D independent review pending. |
| D — #295/#299 held; new U12-A test PR #302 | #295 head `9a8cc16546568ab1d3125376b1f71c9587653db4`; #299 head `d82d071b5e139b2a14b6122cde4829c7af8b5ea1`; new PR #302 `feature/ure2-u12-reviewed-graded-lifecycle`, current head `392540f03c9672e2f30bc13849a7e4c29eacacbf`, only `apps/api/tests/test_ure_reviewed_graded_lifecycle.py`. | #295 D pin #7372310075/C review #7372338609; #299 D pin #7372742691/B review #7372652584. Old #302 head 6e027... failed one Quantity representation assertion; D fixed own file. New Branch47077609454 Windows pass, API/Web running. B review after exact new-head CI. |
| E — #292/#298 held; new U05 test PR #300 | #292 head `57a0a80bdb8a8acb9dbb339df7b0205b82cbaec9`; #298 head `6be7f780f0ac562c07933b42510339d8bd6bdc77`; new PR #300 `feature/ure2-u05-factor-rebinding`, current head `a055b8985091de07cefc3a3d139530e28dc41bea`, only `apps/api/tests/test_ure_contest_factor_rebinding.py`. | #292 E pin #7372295928/D review #7372395184; #298 E pin #7372704686/C review #7372644569. Old #300 head 3ea1... failed one fixture invocation; E corrected own file. New Branch47077031089 Windows/Web pass, API running. B review after exact new-head CI. |

All five windows retain one-writer-per-path. C/D/E package PRs target the old #268 integration branch, so only their Branch CI is expected under the existing `pull_request.branches: [main]` workflow; do not retarget them to main to manufacture PR-event runs. Their author final pins and independent reviews are still required. B/C/D/E never write the four shared documents, selector, workflow, or #268 branch. The #292 cumulative production/CI diff belongs to earlier A pin, not E's current write authority; #268 frozen, no new selector edit. B/D/C/E can seek additional registered Ready work during waiting; no duplicate candidate or self-review. Review scheduling prioritizes C docs, D #292/#291, E #294, A #293; if busy record recovery/event and another Ready node instead of stalling unrelated work.



## Eight frozen old-baseline candidates — HOLD, not directly integratable

All eight PRs were refreshed after main reached `9003dc784b3fa688629db21ba848ed57e48af7f3`; all remain open Draft with exact heads below. Every comparison to current main has merge-base `582616060904798c1b5d66c3b61747c92c772ac4` and main is three commits ahead. Counts include inherited ancestry, not patch size.

| PR | Exact frozen head | Original PR base | Current main compare | Registered new paths / bounded scope |
| --- | --- | --- | --- | --- |
| #291 | `e8272d668fdf846fa7b366109b2d1a36bf352508` | old #268 `eff7ec4e9aeabf1d7210f7dbab6f6b5d42bc3168` | 88 ahead / 3 behind | `prompt_builder.py`, capacity, prompt-privacy and privacy-boundary tests |
| #292 | `57a0a80bdb8a8acb9dbb339df7b0205b82cbaec9` | same old #268 head | 90 ahead / 3 behind | A-owned disengagement runtime/CI integration plus E's sole new retention test; preserve cumulative ownership boundary |
| #293 | `1344fb85189b5bb84788ae17188f21c5ef4bc6ff` | same old #268 head | 86 ahead / 3 behind | sole new `test_ure_contest_post_contest_opportunity.py` |
| #294 | `65a0e9063549265444ca22abdd8788062fef9eb9` | old main `582616060904798c1b5d66c3b61747c92c772ac4` | 1 ahead / 3 behind | `external_pair.py`, `npl_capability_registry.py`, `test_npl2_capability_registry.py` |
| #295 | `9a8cc16546568ab1d3125376b1f71c9587653db4` | same old #268 head | 86 ahead / 3 behind | `ure_allocation.py`, `test_ure_allocation.py`, U08 execution document |
| #297 | `6edaa51504f6317bff9b09433bcef7eca0b581de` | old main `582616060904798c1b5d66c3b61747c92c772ac4` | 1 ahead / 3 behind | `npl_condition_time.py`, `test_npl_condition_time.py` |
| #298 | `6be7f780f0ac562c07933b42510339d8bd6bdc77` | same old #268 head | 86 ahead / 3 behind | sole new `test_ure_contest_material_boundary.py` |
| #299 | `d82d071b5e139b2a14b6122cde4829c7af8b5ea1` | same old #268 head | 86 ahead / 3 behind | `ure_evolution.py`, `test_ure_evolution.py` |

The six #268-child PRs carry the old integration tree plus their own commits; #294/#297 are independent old-main descendants. Do not rebase, rewrite, retarget, or directly merge any candidate. After #268's new merge-base is accepted, inspect each exact PR diff against that new base, verify its registered sole-owner paths and actual dependencies, then obtain new exact CI and independent review as applicable. Frozen SHA and author pins remain unchanged.

## Current blockers / formal gates

- **U05:** #288–#293/#298 are limited candidate evidence, not U05 exit. Full actual saved/ephemeral consumers, approved hard-gate/admission semantics, independent organization/command/morale/supply mappings, asymmetric cohort-v-cohort authority, retention/privacy/recovery, and adaptive scale/performance remain required. #300/#301 each add only one bounded actual consumer test.
- **U06/U07:** historical #273/#278 and #272 pins stay held; refresh exact ancestry/reviews before admission. No duplicate implementation or presumed module exit.
- **U08:** #295 is a bounded private allocation core; actual F5/F6/F2/F3/F8 binding, public runtime and consumer acceptance remain A-controlled dependencies.
- **U09:** #299 is a detached constant-rate evolution kernel; no live clock, F2/F3 effect lifecycle, persistence or scheduler. Actual approved consumer and lifecycle contract remain blocked.
- **N01/N07:** #294 is limited V5 dispatch; #297 is a bounded typed clock-condition evaluator. Neither is full N01/N07 nor NPL2 exit.
- **N03:** BLOCKED per #7372484874 until A freezes information identity/provenance, claim/rumor kind, source-authorized reveal/transmit, audience/channel/time and durable receipt/retention contracts.
- **U12-A / #302:** one test-only F5→U03→U04 reviewed graded lifecycle regression; no U12 production or formal entry/exit claim.
- **NPL2/F9/F11/F10:** NPL2 can develop only on actual frozen contracts; N14/N15 joint exit needs formal URE2 exit. F9 waits both URE2 and NPL2 exits; F11 then F10 (real provider last).

## Historical backlog / formal gates (old snapshot; refresh before reactivation)

| Node | State and exact evidence | Resolver / recovery |
| --- | --- | --- |
| U05 child #288 | b1ea7fcb50c94440afc5304aec698f20059ed3cc base d05415d6250bb499d1ff700a36edffae9bee23a2, Branch47051323404 green, test_ure_contest_factor_sensitivity.py | A admit exact independent evidence; no duplicate. |
| U05 child #289 | 8038ece7445de738ec5fafec59f8986185e853a2 base eff7ec4, Branch47052209304 green, test_ure_contest_api_concurrency.py | A admit exact independent evidence. |
| U05 child #290 | b97f3297f8ddca77cf11601ea0bf44838fc23d31 base eff7ec4, Branch47056949910 green; named_group/homogeneous_cohort tests | B owner pin, C scoped review #7371050225; A admit. |
| U05 exit | Blocked: retention (#292), privacy (#291), #293 coexistence, actual hard gates/config and withdrawal separation, independent factors, outcomes/cross-genre/scale/performance per U05 matrix. D-292-01 closed at 9b432400, Branch47059562926 full3216/U05 156, D final #7371712877. | E/C/B/D exact gates as above; A sole resolver of shared gate contract and integrated actual consumers. No admitted=True edit before reviewed config/withdrawal contract. |
| U06 #273 / #278 | Frozen #273 eea3d115a54538a354925ce44513a3a457413208 base 0c2c26d223e77e4e2101b99f68a0b616f3a54bed Branch47031401500 green; #278 ceb82e3e5d97a3307753e61d5593af94f95d1656 base c5fec2e9ab649d2127d956e93702189b8be9b216 Branch47037028677 green; ure_progress.py, ure_progress_runtime.py, corresponding tests/execution docs. | A preserve exact ancestry, verify actual adapter/consumer contract; no duplicate implementation, no presumed formal exit. |
| U07 #272 | 7646b1d9cb3d51202f76a6714d989833878b54c5 base 1a1e562e0503a13e62cacadeda1be10f7f35fa2f Branch47031153652 green; ure_production_batches.py, test_ure_production_batches.py, U07 execution doc. | A arrange independent exact review, actual reviewed recipe/authority binding before integration. |
| U08 runtime | Blocked on actual U08-A pin, reviewed binding and consumer contract. | A, then assigned owner; D only detached core. |
| U09 | Unclaimed potential Ready local math slice on U01 Quantity/integrate_rate; actual evolution scheduler/time and persistence need reviewed producer. | A register exact local rates/limits/consumer before claim, not a placeholder. |
| U10/U11/U12 | Blocked for complete integration/exit on relevant real solver interfaces and actual consumer evidence; independent contract preparation can be claimed only if pinned. | A assign by actual dependency; no fabricated recipe runtime. |
| N01-N05 | N01-A underway #294; remaining registry and operation families unclaimed until specific authority/consumer pinned, not all blocked by U05. | A register next local operation with actual F5/F6/F7/URE authority. |
| N06/N07/N08 | N07-A potential clock/boolean local slice (WorldState accepted day_index/minute_of_day, NPL §4 L85), unclaimed; N06 AST/other conditions require exact reviewed types; complete composition needs actual registry and legal effects. | A register scope/tests and owner before writes; no provisional public DSL. |
| N09-N13 | Blocked for actual evolution/director/recipe on typed accepted effects/clock/budget/evidence, independent existing-contract slices may be registered. | A dependency-specific readiness. |
| N14/N15 / F9 | Full URE2/NPL2 formal acceptance and joint actual integration required before F9 formal entry; F9 mandatory cross-genre/long-run matrix. | A preserves formal gates. |
| F11/F10 | F11 formal visual acceptance after F9; F10 only after F11 incl portraits. Independent prep only when real frozen contracts support it; no live provider. | A register specific ready prework; no early formal entry or real save/provider. |

Historic open docs proposals #48/#170/#173/#176/#215/#240/#247/#254 remain frozen, not new assignments or main facts. No need to merge or overwrite; their docs/** branches have no observed push run. All exact source/CI review gates must be verified if revived.

## Deferred unified selectors and integration guard

A alone owns shared selector/workflow changes. Keep the existing U05 selector at its current 11 registered files until exact candidate sources are integrated on the reconciled #268 tree. Do not append tests from #288–#293, #298, #300 or other child branches merely because their isolated Branch CI is green. After each candidate's ancestry, sole-owner diff, real consumer dependency, exact Branch/PR/Ready gates and independent review are verified, append only its admitted new file(s) in a dependency-complete integration batch and run the combined exact suite once per new head. Do not repeat unchanged-SHA CI.

The NPL selector remains its current two v1 paths; #294/#297 test files are not appended before NPL dependency/consumer integration. #302 is a test-only U12-A regression and is not a U12 production selector or formal exit. No child may edit the shared workflow, selector, management docs, or #268 branch.
---

## Historical coordination snapshot (from #268, eff7ec4e9aeabf1d7210f7dbab6f6b5d42bc3168)

All historical current-phase-only statements and assignments below are superseded by the register above; preserve evidence, never interpret as live directives.

# Historical: URE2 parallel coordination — authoritative Draft work ownership

## Current single ownership table — 2026-12-03

| Window | Exclusive current work | Exact gate / next action |
| --- | --- | --- |
| A | #268 integration branch, shared schema/F5/F2/F3/F8/routes/repositories/CI/docs; mandatory U05 authority/outcome and evidence matrix | d05415d 6/6 green; integrate B/D/E pinned sources and explicitly select B/D tests, then inspect new combined six logs |
| B | #285 frozen test_ure_contest_cross_authority.py only | 9648bcf, Branch 47050075447 green, frozen #7370000124; no further old-branch edits; independent review of C #288 and report remaining normal-game evidence gaps, no new files until registration |
| C | #288 sole new test_ure_contest_factor_sensitivity.py and read-only review of non-C work | b1ea7fcb50c94440afc5304aec698f20059ed3cc, Branch 47051323404 running at observation; freeze only after actual exact CI; review A/B/D/E, B/A independently review C's own tests |
| D | #286 frozen test_ure_contest_v8_storage.py only | 69dc8e1, Branch 47050058182 green, frozen #7370018398; no old-branch edits; review capacity/aged-event coverage as read-only next batch; propose separate registered file if needed |
| E | #287 frozen test_ure_contest_api_integration.py, supersedes #283 follow-up | 6a0f3b8, Branch 47050696689 green, frozen #7370054804; original #283 already integrated; preserve exact latest blob; prompt privacy deferred as separate future registered batch |

All paths under apps/api/tests except A shared scope. Earlier ownership tables are historical. All three frozen child branches incorporated by ancestry only in new A candidate. No duplicate merges, no shared edits by workers, no re-run of same SHA, no real providers/saves. C #288 remains independent pending exact branch gate; include its test file only after freeze and integration. U05 mandatory evidence map: docs/URE_2_U05_ACCEPTANCE_MATRIX.md. No U05 exit from partial success; no NPL2.

## 2026-12-03 — U05 replacement A / current rolling assignments

The original #281/#282/#284 source pins are preserved and already integrated; never modify or remerge them. A owns shared runtime, schema, F5/F2/F3/F8, SQLite, CI and management files on #268 only. B #285 owns only `apps/api/tests/test_ure_contest_cross_authority.py` (real ordinary F7 grant/consume/open/claim in reviewed U05 world), D #286 owns only `apps/api/tests/test_ure_contest_v8_storage.py` (direct repository/SQLite open/restore, legacy/DDL/late insert/retry compatibility), E #283 owns only `apps/api/tests/test_ure_contest_api_integration.py` (real directed HTTP positive/negative stages, privacy/atomicity/retry), C is read-only independent safety reviewer. B and D initial fork 7647ffb, E uses integrated runtime via ancestry sync; do not copy over A source or each other. A's existing v7/U04 proof, DDL rollback, ordinary stray-row and incidental marker-text restore tests in `test_ure_check_audit_storage.py` are not duplicate worker deliverables. [B registration #7369429499](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7369429499), [D #7369435681](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7369435681), [A #7369441731](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7369441731), [C #7369454171](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7369454171). No module exit from partial CI; no real providers, saves, next phase or Work/Codex.

2026-12-03 latest explicit user instruction: default five actual ChatGPT **chat mode** development windows, rolling replenishment after an independent deliverable is pinned and handed off. This supersedes the former U02/U03/U04-only / no-U05 restriction. [Scheduling](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7366707883) and [U05 ownership](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7366757204). One controller owns shared writes; four child windows each own one independent batch. Integration and module acceptance remain U02 → U03 → U04 → U05 when real dependencies complete. F8 → URE2 complete U01–U12 → NPL2 → F9 → F11 → F10 unchanged. No real provider, real saves, Work/Workbench/Codex.

## 2026-12-03 — Five-window rolling ownership (latest user instruction)

[Authoritative registration #7368978759](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7368978759). Five Chat-mode windows replace three; A alone owns integration branch/shared schema/F5/F2/F3/F8/routes/sessions/DB/CI/management docs and normal merge gates. Four workers each own only explicitly assigned new files on separate Draft branches; pin exact reviewed source/CI before ancestry-preserving integration. Replenish on completion within current formal phase, no duplicate core or next-phase work. No real providers/saves, no Work/Workbench/Codex.

| Window | Branch | Exclusive current files/scope |
|---|---|---|
| A | feature/ure2-u01-math-core (#268) | Shared public runtime, trusted F5 receipt, actual settlement, persistence/restore/privacy, management and CI |
| B | feature/ure2-u05-settlement | services/ure_contest_settlement.py, tests/test_ure_contest_settlement.py, docs/URE_2_U05_SETTLEMENT.md; exact detached settle/verify using #277 |
| C | feature/ure2-u05-review-binding (#281) | services/ure_contest_review_binding.py, tests/test_ure_contest_review_binding.py, docs/URE_2_U05_REVIEW_BINDING.md; actual manual F5 review/deployment binding |
| D | feature/ure2-u05-audit-evidence | services/ure_contest_audit_evidence.py, tests/test_ure_contest_audit_evidence.py, docs/URE_2_U05_AUDIT_EVIDENCE.md; private codec/recompute, not persistence |
| E | feature/ure2-u05-api-acceptance | tests/test_ure_contest_api_integration.py and same-prefix new fixture(s), docs/URE_2_U05_API_ACCEPTANCE.md; actual saved F5/F8/F2/F3/retry/restore, no production or workflow writes |

Paths under apps/api except docs. B/C/D/E have no shared writes, no self-merge, no Ready/force-push; no acceptance from child CI. A integrates dependencies once, independent non-author reviews high-risk storage/authority (E test authorship is not independent safety concurrence), full exact module CI. U04 accepted at c051a7a (record #7368845178); U05 source #277 integrated a3fdc8e; reservation f869eb7; actual U05 public settlement remains unaccepted. Existing frozen U06/U07 artifacts stay pinned, no NPL2 until all URE2 mandatory gates.


## Historical branch and file ownership (retained evidence)

| Window | Branch / PR | Exclusive implementation scope |
| --- | --- | --- |
| U02 + integration controller | feature/ure2-u01-math-core / [#268](https://github.com/dghhjii/Project-Eden/pull/268) Draft, base main | U02 mixed_attributes.py / test_mixed_attributes.py / U02 execution record; all shared contract changes and integration |
| U03 | feature/ure2-u03-calibration-parallel / [#269](https://github.com/dghhjii/Project-Eden/pull/269) Draft, base integration branch | services/ure_calibration.py, tests/test_ure_calibration.py, docs/URE_2_U03_EXECUTION.md; other module-local files only by explicitly recording names; no shared files |
| U04 (pinned handoff, no active child writer) | feature/ure2-u04-check-solver-parallel / [#270](https://github.com/dghhjii/Project-Eden/pull/270) Draft, base integration branch | services/ure_check_grades.py, tests/test_ure_check_grades.py, docs/URE_2_U04_EXECUTION.md; pinned `927c452498cafa65f3db0e74e237c296f970adc2`; no shared files |
| U05 (former U04 window) | feature/ure2-u05-contest-parallel / [#271](https://github.com/dghhjii/Project-Eden/pull/271) Draft | services/ure_contest_channels.py, tests/test_ure_contest_channels.py, docs/URE_2_U05_EXECUTION.md only; no shared files |

Child starting anchor `5cf23e110984af28233beb3313596045e8c50c4c` ([U01 acceptance](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7366079437)). Main `582616060904798c1b5d66c3b61747c92c772ac4`. U03 observed registration-only commit c3c13c915faef93b67811b0adfb39b509b89a9fd. U04 observed at U01 anchor. These are observations, not immutable head claims. Before each write refresh main/open PRs/target head. Single integration writer alone changes #268, common RulePackage, objective_resolution.py, rule_engine.py, action_executor.py, state_transition.py, structured_actions.py, turn_coordinator.py, main.py, world_profile.py, world_compiler.py, world_review.py, state_engine.py, schemas.py, database/session layers, existing shared tests, CI, AGENTS.md, PROJECT_STATUS.md, master plan, ROADMAP, ARCHITECTURE and this record. Child windows never push to integration or main, force-push shared refs, self-merge or retarget to main. Do not overwrite their work; no overlapping implementation.

## Frozen U02-A interface (actual source, version 1, CI candidate)

Reference `15f46ec30ea9eff09ea177668d55003648a0a60b`, [mixed_attributes.py](../apps/api/app/services/mixed_attributes.py), [objective_resolution.py](../apps/api/app/services/objective_resolution.py), [rule_engine.py](../apps/api/app/services/rule_engine.py).

- `MixedCapabilitySpec`: explicit version=1, gear_attribute, gear_contributions (exhaustive label → integer 0..10^9; max 32), condition_attribute (bounded integer basis-point, 0..20000), environment_factors_bp (known WorldBible location ID → integer 0..20000; max 64), capability_cap (1..10^9), optional interaction_gate (typed boolean/label equality), source_note. Role keys distinct including base. Base/gear share existing explicit capability unit; no automatic conversion, no default for missing/corrupt snapshot or unmapped environment. Input keys resolve against existing reviewed RulePackage.attributes. WorldState dynamic scalar values are authoritative in entity_attributes for canonical character:/faction: keys; new approved worlds initialize existing defaults once. No retrofit/reset of old saves. A gear-slot label is an authored contribution, not proof of inventory ownership.
- `compose_capability(spec, base, *, unit, values, location_id) -> MixedCapabilityResult`. Base integer 0..10^9; gear from label; exact Quantity with denominator 10^8; capability = min(cap, floor((base + gear) * condition_bp * environment_bp / 10^8)). Result fields base, gear, condition_bp, environment_bp, exact, capability. No draws/writes/provider/clock; invalid or gate not met raises ValueError, binding raises RuleError; actual blocked action no cost/time/draw. Derived value not persisted. No double counting. v1 of this interface remains stable; later multi-slot/typed channels need additive/versioned contracts controlled here.
- `MixedObjectiveCheckSpec(ObjectiveCheckV2Spec)` requires mixed_attributes. Plain Check-v1 and U01 Check-v2 serialized shapes unchanged. `resolve_objective_check(package, rule, attributes, *, location_id=None)` returns existing result, mixed capability is integer A before existing check efficiency and compatibility. F2/F3 bind raw required values, actual location and rule/config digests, U01 stable receipt; F8 probes reachable branches without drawing. No new WorldState schema or second state ledger for this slice. Actual U02-A fixture repair does not change public interface.

## Child handoffs and dependency integration

U03: use typed unit + reviewed attribute key + world/channel/scale identity, canonical entity key and exact U01 Quantity; produce bounded evidence graph/calibration candidates and explicit infeasible/underdetermined/review flags with evidence provenance. Existing F5 CompilationSourceInput/SourceSpan, world review and initialization stay authoritative. Controller maps approved results to initial attribute values through reviewed configuration; no live save mutation or recalibration on resume. U03 candidate must publish exact input/output schema, numeric grid, confidence flags and source/identity checks; no ungrounded implicit defaults, no provisional solver results as facts. Scale identity beyond explicit existing unit is a U02 extension/integration dependency to be reviewed, not a field already implemented. Actual import/review/start/resume and template/lazy-cohort persistence remain required.

U04: own pure typed deterministic/stochastic multi-grade solver and reference tests using U01 exact Probability/Quantity/ReplayIdentity/ReplaySample. Input effective capability integer + explicit unit from U02; no second mixed-attribute resolver, duplicate gear factors or independent RNG/clock/authorization. Separate eligibility/probability preview from actual outcome; F2/F3 route/accepted write-set/cost/time/trace/receipt and F8 integration remain controller-owned. Do not treat existing binary U01 check as full U04 acceptance. Publish concrete module API, grade semantics and fixtures.

Integration controller: read precise child diffs from U01 anchor (not merely moving base compare), review against file ownership and mandatory scope, retain child refs, resolve only safe changes in integration branch without replacing other's work; no self-merge or phase closure on independent CI. Child branch push CI may run but PR trigger is currently main-only; do not bypass CI by retargeting. Actual dependency-complete integration on #268 needs fresh exact-head Branch and PR API/Web/Windows six logs, real consumers and compatibility/negative tests. Review high-risk schema, migrations and authority separately; maintain old U01/URE1/NPL1 evidence, no unapproved scope reduction. Only controller may record module acceptance and eventually URE2 formal exit with normal Ready/merge/independent main gates. Keep #268 Draft meanwhile.

## Current gate

U01 anchor accepted in Draft. U02-A `15f46ec` both API failed fixture location mismatch, 23 passed/3 failed; Web/Windows four success, full API not reached. Fix fixture under existing validation and run new exact six checks. Coordination body already published in #268; this record and AGENTS/status are committed together with repair and subject to same gates. U02 module remains incomplete. U03/U04 core development may proceed independently under this freeze. No acceptance of their code until reviewed and integrated in order.


## Additive U02-B adapter freeze (candidate, not yet green)

U02-A repair `b67787d7fda5ab0605640e72e0089f0d8dcf9798` both exact CI success, U02 26/API 2837, six logs; U01 retained. #270 observed correct independent Draft. The following concrete additive contracts are supplied by the U02-B commit; keep U02-A v1 API unchanged.

- `TypedAttributeSpec(AttributeSpec)` adds required `attribute_scale: NumericScale` (version=1, dimension, channel, context, scale_version, quantum_mantissa, quantum_scale, reference_ticks, source_note), only bounded integer 0..10^9 and explicit unit. Quantum is exact Quantity. Existing raw WorldState scalar value is integer ticks. `resolve_attribute_space(package, attribute_key, world_id) -> NumericAttributeSpace`: fields world_id/attribute_key/unit/definition/minimum/maximum, property quantum; quantity(ticks) and ticks_from_quantity(value) exact bounded inverse, rejects unit mismatch/nonrepresentable values/out-of-bounds. U03 adapter constructs CalibrationSpace(world_id, definition.channel, definition.context, definition.scale_version, quantum), matches trusted reviewed identity + definition before inverse conversion, does not apply candidate to existing save. Same unit string does NOT imply same world/channel/context/reference scale. No U03 import or live initialization change.
- `LayeredObjectiveCheckSpec(ObjectiveCheckV2Spec)` adds required layered_attributes v2, explicitly binds base channel/context/scale_version. Slots reference reviewed item IDs or "none"; equipment maps each ID to distinct ownership_attribute (boolean) + contribution_ticks; multiple slots <=4, items <=32, conditions <=2, categorical gates <=4; all distinct roles and one unique owned item contributes once. `resolve_layered_projection(package, check, attributes, *, location_id) -> LayeredCapabilityResult` has base_ticks, equipment(slot,item,ticks), conditions_bp, environment_bp, exact (physical pre-floor/cap), capability (bounded integer ticks), effective (physical Quantity after floor/cap). U04 consumes effective with reviewed same scale difficulties (ticks → Quantity), any applicable downstream efficiency/compatibility once, not duplicate modifiers. Category gate or unowned/duplicate/missing/invalid values raises ValueError/RuleError; no draw/effect/clock. Current actual binary v2 check uses same-scale ticks, not an independent physical score.
- Protected new keys require existing explicit actor-only v2 checked effects, no ordinary/F7/NPL write bypass; F2/F3 reject bad snapshot/post-branch constraints, F8 probe no sampling. No new persistent structure or generic inventory ownership claim. U03/U04 continue module-local only; controller integrates actual consumers and reviews exact shared API before module acceptance.


U02-B candidate CI exposed actual F8 fast-path admission gap (not a schema or pure solver issue). The repair retains all ordinary and text/target/time limits, admits only exact existing v2 actor-only checked slot/condition actions within bounded reviewed effects, and does not grant ownership through that route. The additive adapter API stays unchanged. Global scale and item ownership identity consistency and protected NPC/faction snapshot validation are enforced before sanitation. See U02 execution for exact evidence.


Exact U02-B repair `28bec4c` six checks and complete logs green (U02 49/API 2860; see execution record). Follow-up controller-only consistency patch enforces global item/slot uniqueness across disjoint channel policies and identical protected character/faction preflight at F8; unchanged adapter API. U02 final gate awaits new exact CI/review; no child integration yet. Observed independent heads before this patch: U03 `4b84b1365e0160900ab5e9fd074b8ca9b1e96647`, U04 `927c452498cafa65f3db0e74e237c296f970adc2`; refresh before integration, never overwrite child work.


## Rolling scheduling and U02 module acceptance

**2026-12-03 user-authorized rolling parallel development:** default three actual Chat development windows, one sole integration controller and two independent implementers. After an independent deliverable is pinned, checked and handed off with its exact head, interface, files and remaining integration obligations, that window automatically claims the next unowned dependency-safe independent batch in the current formal phase. Do not idle all windows awaiting one module acceptance; do not create more than three active writers without user authorization. Each child owns one separate branch/Draft, module-local files only; no shared schema/F2/F3/F8/CI/status/AGENTS/master-plan writes, no self-merge, no Ready, no force-push. The controller alone writes the integration branch and PR, reviews cross-module architecture/security/migration and actual consumer contracts, preserves child refs, integrates pinned heads in actual dependency order with exact full API/Web/Windows gates. Core handoff/green CI is not module acceptance. An urgent fix to a pinned child requires explicit ownership transfer/coordination, not simultaneous writes. Phase order F8 → URE2 U01–U12 → NPL2 → F9 → F11 → F10 remains locked; rolling independence does not permit crossing a formal phase gate. U04 pinned at 927c452; its former window now owns U05 #271. [Current ownership and interfaces](docs/URE_2_PARALLEL_COORDINATION.md). This governs the active Draft before main publication.

[U02 module acceptance #7366965200](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7366965200) exact 1a1e562e0503a13e62cacadeda1be10f7f35fa2f, Branch 47029581472 / PR 47029586927 all six success, U02 52/U01 126/API 2863. U03 #269 explicitly pinned 4b84b1365e0160900ab5e9fd074b8ca9b1e96647, exact anchor diff 9 commits, 3 added files, independent Branch 47029149373 all three success, API 2851/3 skipped (real U02 bridge absent). U04 #270 pinned 927c452, branch 47026329964 green; controller reviewed pinned handoff #7366559434, min-aggregator is a candidate correlated bottleneck, not independent probability. U05 #271 observed 60eecb0, owns only three local files, actual F2/F3/F8/F6 integration deferred. Do not duplicate or modify active child files. Controller accepts U03 pinned source via merge ancestry, then implements reviewed initialization actual consumer. U03 is not accepted until full F5/source/review/new world/resume and cohort persistence matrix passes. U04 and U05 remain independent pending dependency-complete integration.


## Current rolling ownership and U03-B integration

Exact U03-A `0c2c26d223e77e4e2101b99f68a0b616f3a54bed`, main `582616060904798c1b5d66c3b61747c92c772ac4`, synthetic merge `72ff8c99bb7e5c159e346f0dfe4d15749d0d4df7`: Branch 47030995686 / PR 47031003063 all six success; full logs API 143995528768 (740)/143995552761 (756), Web 143995528416 (766)/143995552485 (782), Windows 143995529038 (433)/143995552919 (449). Both U03 47 passed, zero skipped (actual U02 bridge included), U01 126/U02 52/F8 196, API 2910 passed/2 skipped/1 warning; Web 21/4/1 + build, Windows launcher/save/restart. U03-A actual F5 named initializer integrated, not complete module. Controller adds U03-B reviewed cohort distribution, bounded lazy promotion in F2/F3/F8, generic member read projection and save/restore guards; [risk review](URE_2_U03_INTEGRATION.md). U04 #270 and U05 #271 pinned at 927c452/60eecb0; do not duplicate. Second worker owns [U06 #273](https://github.com/dghhjii/Project-Eden/pull/273) feature/ure2-u06-progress-parallel (observed eea3d11, files services/ure_progress.py, tests/test_ure_progress.py, docs/URE_2_U06_EXECUTION.md), [registration #7367014506](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7367014506). Third worker owns [U07 #272](https://github.com/dghhjii/Project-Eden/pull/272) feature/ure2-u07-production-parallel (observed 7646b1d, branch 47031153652 jobs success, complete logs not yet reviewed), files services/ure_production_batches.py, tests/test_ure_production_batches.py, docs/URE_2_U07_EXECUTION.md; [registration #7367013721](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7367013721). Both independent only, no controller shared writes. User allows explicitly owned independent integration helper tasks with frozen interface, no competing writer of #268. New U03-B candidate CI pending. After U03 formal module acceptance, U04 runtime integration then U05 etc in dependency order.


Exact U03-B `0dffa4c812315966d2785f2e61d2b351cd5c1e29`, main `582616060904798c1b5d66c3b61747c92c772ac4`, synthetic merge `4b72342ca1726bd524c3e62728861c865ca759fa`: Branch 47032769763 / PR 47032778068 all six success, complete logs API 144001430473 (741)/144001456994 (756), Web 144001430489 (765)/144001457106 (781), Windows 144001430162 (433)/144001456720 (449). Both U03 59/59, U02 52/U01 126/F8 196, API 2922 passed / 2 skipped / 1 warning; Web 21/4/1 + typecheck/build, Windows save persistence. U03-B follow-up closes accepted same-turn generic individual visibility and remaining histogram conservation. Frozen read-only U05 adapter: `cohort_read_summary(world,state) -> CohortReadSummary | None` with cohort_id, attribute_id, distribution_digest, exact CalibrationSpace, population, remaining_bands (nonzero sorted tick/count), promoted immutable MemberFact tuple, remaining property; population = remaining + len(promoted). `cohort_member_projections` gives individually indexed read-only generic refs; canonical child character key is metadata, not implicit legacy NPC identity or target authorization. No second balance, RNG, or writes. The public read path has no same-turn future exception; trusted internal F2 context may supply already verified accepted event scope only. New exact CI pending. Do not conflate U03 initial values with U05 current effect rates or duplicate aggregate/promoted membership.


## U04 module exit and U05 ownership

U04 formal **Draft-module** exit: tested `c051a7ae680dd7f9dd12eaec0f7bfb69197b4f19`, base/main `582616060904798c1b5d66c3b61747c92c772ac4`; Branch [47042288006](https://github.com/dghhjii/Project-Eden/actions/runs/47042288006) and PR [47042295861](https://github.com/dghhjii/Project-Eden/actions/runs/47042295861) all six complete logs green. API 3055 passed / 2 existing skipped / 1 warning, U04 125/125 (85+2 endpoint+17 codec+21 storage), U03 67, U02 52, U01 126, F8 196. [Controller acceptance](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7368845178) and [independent final review](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7368833888); third-window v7 sweep [#7368706040](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7368706040). Actual typed multi-grade, gate/reachable-branch/no-draw admission, exact receipt/cost/time, private historical evidence persisted atomically in SQLite v7 and replayed from post-turn backup/reopen including aged events, corruption/rollback/compatibility/privacy tested. No unsigned coordinated offline tamper-authentication claim; actor-only, 256KiB record and 100MiB backup envelope. URE2 overall/main exit NOT achieved. U05 unlocked: frozen #277 `344898d89dfd1504964da3c23c33da69d865cc01` (retains #274/#271) integrated once at `a3fdc8edf23e93ff77cc83e994645f2021a6d896`; no actual public settlement accepted yet. #268 remains Draft; U06/U07 independent artifacts stay pinned.

Third window exclusive new services/ure_contest_review_binding.py, tests/test_ure_contest_review_binding.py, docs/URE_2_U05_REVIEW_BINDING.md on feature/ure2-u05-review-binding: reviewed manual F5 config/deployment reader and verified evidence, no shared writes. Second window independent protected-counter/legacy/authority safety review, no production writes. Controller exclusively owns public schema, F5 edit/confirm/save, F2/F3/F8, sessions, CI and integration. First concrete slice reviewed individual fixed-target contest; group/cohort/checkpoint/full mandatory matrix remain open. No inferred deployment or digest-as-approval. See coordination comment.


## 2026-12-04 live coordination refresh (A)

Snapshot refreshed against main `9003dc784b3fa688629db21ba848ed57e48af7f3`, #268 Open/Draft, base main, integration branch `feature/ure2-u01-math-core` exact head `e205855262062e6c77b17eefb0ab90dea9d3011f` (this coordination refresh itself is the sole docs commit). This entry supersedes earlier status claims only where the exact current refs below differ. It does not change formal module gates.

### U06 current pins and F3 persistence dependency

- A-owned U06 runtime PR #278 remains Open/Draft, exact head `5dbb3b2a3ef4859f39d7df6b46731d2992721ad9`, base ref `feature/ure2-u01-math-core` at PR-recorded base `c5fec2e9ab649d2127d956e93702189b8be9b216`. Automatic Branch CI #47143850429 is completed SUCCESS 3/3: API 3083 passed / 2 skipped / 1 warning; Web typecheck/browser/build successful; Windows launcher/save/restart successful. C owns the independent non-author review of this exact SHA; pending review means candidate only, not U06 acceptance.
- C-owned PERSIST-A ref remains `feature/ure2-u06-persist-a` at `bab93d15174f5b3f3e6c69d7bc252c68ac1f3620`; Branch CI #47141189584 SUCCESS 3/3 (API 3073 passed / 2 skipped / 1 warning; Web/Windows success). It is not integrated and has no PR. Compare against current #268 head `e205855262062e6c77b17eefb0ab90dea9d3011f` is DIVERGED: 14 ahead / 106 behind, merge base `8fd78dc031aea680dc30260c1fc6799acecfa954`, with 10 changed paths. Do not merge this stale branch wholesale. C retains exclusive ownership of the four helper paths: `ure_progress_checkpoint.py`, `ure_progress_commit.py`, `test_ure_progress_checkpoint.py`, `test_ure_progress_commit.py`; after C completes the current #278 review, A must first reconcile the approved U06 core/runtime/condition inputs from #273/#278 onto the current integration tree (including C-owned condition files unchanged); the four PERSIST-A helpers import ProgressIdentity/ProgressCheckpoint from ure_progress.py and RuntimeProgressCandidate/preparation/verification from ure_progress_runtime.py, which are absent from the current integration tree. Only after those exact dependencies are present may C isolate/rebase the four helper paths onto that updated base and publish a new exact SHA/automatic CI/review pin. No one else edits the four helpers or C-owned condition files.
- The current integration base has SQLite schema v8. Migrations 7/8 add private audit columns to `session_turns`, not U06 progress checkpoints. `repositories/sessions.py:append_turn` already supplies the saved-turn `BEGIN IMMEDIATE`, request idempotency, turn-count CAS, authoritative prior-state read and atomic session/turn writes. There is no `game_sessions.progress_checkpoints_json` column or equivalent durable U06 checkpoint store on this base. URE2 architecture §2/§5/§7 requires checkpoints to remain part of the authoritative save/WorldState lifecycle and to commit through F3; the PERSIST-A helpers are detached preparation/codec only, not persistence authority.
- Therefore A-owned F3 production wiring remains BLOCKED only on the direct U06 helper/runtime dependency: the four helper files and their U06 type/runtime dependencies must first be safely present on the current integration tree. Once the U06 core/runtime/condition inputs and the isolated four-helper pin are available on the integration tree, A owns the private saved-scope checkpoint storage/migration, load/restore and append_turn transaction integration; preserve ephemeral stateless behavior. Required recovery: C publishes isolated four-file pin; A verifies exact dependency ancestry/API and then begins the saved consumer closure. No schema or F3 production write is started against absent helpers.

### NPL2 N02 live candidate

- D's branch `feature/npl2-n02-resource-entity` has advanced beyond the prior `ab68f9a7...` snapshot to exact current head `6f1a0bd7a8c7d5fa29ba6e46fb9348c66998da19`, compare to #294 base `65a0e9063549265444ca22abdd8788062fef9eb9`: 12 ahead / 0 behind, exactly the three authorized resource paths. New automatic Branch CI #47148647710 is IN_PROGRESS (API and Web running; Windows success). The older #47146025929 failure at `ab68f9a...` remains historical evidence only: API 2727 passed / 2 skipped / 1 failed, protected-counter eligibility diagnostic `ValueError("grant unavailable")`; do not reuse its result as evidence for the new SHA and do not rerun it.
- D retains sole write ownership of `npl_resource_capabilities.py`, `test_npl2_resource_capabilities.py`, `test_npl2_n02_consumers.py`. B remains queued for independent review of exact `6f1a0bd...` only after #47148647710 completes; review must verify the run checkout SHA and full three-path diff. No self-review, no manual CI.

### Five-window live allocation

- A: sole coordinator/integration/shared-management writer; U06 F3 production wiring blocked as above, continue only after helper dependency is present.
- B: wait for D's exact N02 head `6f1a0bd...` automatic CI #47148647710 to finish, then independent exact-SHA review.
- C: complete independent non-author review of A's U06 runtime #278 head `5dbb3b2...`; afterward, and only after that review is handed off, isolate the four PERSIST-A helper paths onto the current integration base.
- D: sole N02 resource author; continue only within the three registered resource paths and current branch; do not alter other windows' files.
- E: bounded READ-ONLY Ready/independent-review-eligibility scan for the remaining NPL2 N07 matrix, explicitly excluding duplicate N01 review and C's completed U09 NONE exploration. Inspect current #297 N07-A exact head and formal N07 matrix, identify at most one next unowned N07 consumer slice with frozen upstream interface, actual consumer, exact paths/base and positive/negative test oracle; verify E's own author history before recommending E as reviewer. No code, branch, PR, CI, comments or edits. If no genuinely Ready node exists, return NONE with the exact unmet dependency.

Child CI success, independent helper review, and a green isolated PR do not equal U06/N02/N07 module acceptance. No PR is closed, merged or manually rerun by this refresh.


### Exact-ref correction after A's coordination commit

The above snapshot is now anchored to #268 head `e205855262062e6c77b17eefb0ab90dea9d3011f` (A's coordination-doc-only commit). Both U06 child branches were compared directly to that exact head: runtime #278 is DIVERGED 14 ahead / 106 behind with eight changed paths; PERSIST-A is DIVERGED 14 ahead / 106 behind with ten changed paths. Their common merge base is `8fd78dc031aea680dc30260c1fc6799acecfa954`. Treat both as immutable review inputs only; no wholesale merge. The next integration baseline must be refreshed again immediately before any write.


## 2026-12-04 incremental review and CI update (A)

Exact live integration anchor before this entry: #268 Open/Draft, base main `9003dc784b3fa688629db21ba848ed57e48af7f3`, `feature/ure2-u01-math-core` head `1af4bbb2662f9febe18f7aacb1bb4c142bca55c6`. This section supersedes earlier U06/C and N02/B pending statements.

### U06 runtime #278 — C independent review BLOCK

- C completed the independent read-only review of exact candidate `5dbb3b2a3ef4859f39d7df6b46731d2992721ad9`; exact Branch CI #47143850429 is SUCCESS 3/3. Review conclusion: **BLOCK (candidate evidence/coverage gate only; no production-logic defect identified)**.
- Review positively confirmed: core preflight order is correct; well-typed false actor condition takes zero-rate/blocked path; missing/invalid values remain fail-closed; F3 independent recomputation is preserved; real runtime blocked/zero-minute/zero-write/checkpoint-unchanged regression passes.
- Two exact gaps remain before this candidate can be reconsidered: (1) `docs/URE_2_U06_RUNTIME_ADAPTER.md` still claims authored `rule.conditions` cannot be reused and nonempty conditions must be rejected; it does not describe the now-implemented actor-only `evaluate_progress_conditions` read-only preflight and mandatory independent F2 revalidation. (2) No direct consumer regression yet proves a false actor condition is rejected by the real F2 `RulePackageActionHandler` / `rule_engine.execute_action` path with blocked status, zero consumed minutes and unchanged candidate state.
- A takes the next repair on the existing A-owned branch `feature/ure2-u06-runtime-adapter`, starting from exact frozen head `5dbb3b2a3ef4859f39d7df6b46731d2992721ad9`; authorized files are the existing A-owned `docs/URE_2_U06_RUNTIME_ADAPTER.md` and `apps/api/tests/test_ure_progress_runtime.py` only. No production runtime change is currently indicated by C's findings. Add the direct real-F2 consumer regression, correct the doc, publish one exact new head and let its automatic Branch CI run once. C may independently re-review the new exact SHA after CI; no U06 module acceptance, integration or merge follows from this child repair alone.
- #273 core candidate remains exact `eea3d115a54538a354925ce44513a3a457413208`, PR #273 Open/Draft, exact Branch CI #47031401500 SUCCESS 3/3. It is a candidate, not #268 integration. #278 exact head `5dbb3b2...` contains #273 core as ancestry (compare #273 head to #278 head: 34 ahead / 0 behind); do not infer that either candidate is already in #268.
- C PERSIST-A remains exact `bab93d15174f5b3f3e6c69d7bc252c68ac1f3620`, Branch CI #47141189584 SUCCESS 3/3. Against current #268 head `1af4bbb...`, compare is DIVERGED 14 ahead / 108 behind, common merge base `8fd78dc031aea680dc30260c1fc6799acecfa954`, 10 paths. Four helper paths remain C-exclusive. Do not migrate them until U06 core/runtime are actually integrated into #268 and their dependencies are present. C should finish its #278 review handoff first, then wait for A's explicit dependency-ready pin before isolating/rebasing the four helper files; no self-integration or wholesale merge.

### NPL2 N02 — D candidate CI complete; B review underway

- D's exact resource candidate remains `6f1a0bd7a8c7d5fa29ba6e46fb9348c66998da19`, branch `feature/npl2-n02-resource-entity`, compare to base `65a0e9063549265444ca22abdd8788062fef9eb9`: 12 ahead / 0 behind, exactly the three authorized resource paths.
- Automatic Branch CI #47148647710 is now COMPLETED SUCCESS 3/3: API 2728 passed / 2 skipped / 1 warning; Web and Windows SUCCESS. The previous `ab68f9a...` CI #47146025929 API failure remains historical and is not evidence against the new SHA.
- B has started a narrow independent review of exact `6f1a0bd...`; retain B's current review ownership until a precise conclusion is delivered. Do not dispatch another reviewer, edit D's files, or call this N02 module acceptance.

### Five-window allocation after this update

- A: repair the two C-identified U06 #278 candidate evidence gaps on the exact A-owned runtime branch/files above; then publish exact SHA/automatic CI and request C's non-author re-review. Afterward resume dependency-ordered integration planning; F3 persistence remains downstream of approved U06 integration and C's four helpers.
- B: continue the already-started independent review of D's exact N02 `6f1a0bd...` after its full green CI.
- C: review handoff for #278 is complete with BLOCK; retain exclusive ownership of the four PERSIST-A helper paths and wait for A's U06 integration dependency pin before migration.
- D: retain sole write ownership of the three N02 resource files; candidate frozen at `6f1a0bd...` while B reviews. Do not change files unless review reports a concrete defect and A re-registers the repair.
- E: existing bounded READ-ONLY NPL2 N07 readiness scan remains the only active assignment; no duplicate N01 or U09 search.

A candidate-level CI or narrow independent review is not a module acceptance. U06, N02 and NPL2 remain unaccepted at module level. No PR is closed, merged or manually rerun by this update.


## 2026-12-04 A repair candidate pin after C BLOCK

Current integration base before this docs-only update: #268 Open/Draft head `770ec4cad6cab9eff3d98e32ec8f053cf6388a63`, main `9003dc784b3fa688629db21ba848ed57e48af7f3`.

### A-owned U06 runtime review-gap repair

- A advanced the existing branch `feature/ure2-u06-runtime-adapter` from C-reviewed SHA `5dbb3b2a3ef4859f39d7df6b46731d2992721ad9` to exact candidate `d0c36e7041337e9271348a74b7f3fd5f66ef8d8e`.
- Exact incremental compare: 1 ahead / 0 behind, exactly two authorized A-owned paths: `apps/api/tests/test_ure_progress_runtime.py` (+35 lines) and `docs/URE_2_U06_RUNTIME_ADAPTER.md` (3 additions / 3 deletions). No production runtime code changed.
- Added `test_false_actor_condition_is_rejected_by_real_f2_execute_action_consumer`: constructs the real validated player/rule/actor/location context, confirms shared F2 preconditions, invokes the default `ActionExecutor` / `RulePackageActionHandler` path and canonical `rule_engine.execute_action`, then asserts `condition_failed`, blocked, zero minutes and unchanged candidate/context/original state.
- Documentation now describes the actor-only reusable read-only `evaluate_progress_conditions` preflight and explicitly states it is not authorization: canonical F2 `execute_action` independently checks the complete authored `rule.conditions` before costs/effects.
- Automatic exact Branch CI #47151745933 is IN_PROGRESS (API/Web/Windows all running at latest read). Do not rerun. C should review only exact `d0c36e7...` after this run completes. Candidate repair only, not U06 module acceptance.
- Runtime PR #278 remains Open/Draft, base ref `feature/ure2-u01-math-core` at original PR base `c5fec2e9ab649d2127d956e93702189b8be9b216`; it has not been rebased onto #268. No integration/merge is authorized by this pin.

### NPL2 N02 current state

- D exact head `6f1a0bd7a8c7d5fa29ba6e46fb9348c66998da19`; automatic Branch CI #47148647710 COMPLETED SUCCESS 3/3: API 2728 passed / 2 skipped / 1 warning; Web/Windows SUCCESS.
- B has already started the narrow independent review of that exact SHA. Keep B assigned; no conclusion yet. D's three-file ownership unchanged. This is not N02 module acceptance.

### U06 dependency graph refreshed against #268 head 770ec4...

- C PERSIST-A `bab93d15174f5b3f3e6c69d7bc252c68ac1f3620`: DIVERGED 14 ahead / 109 behind, merge base `8fd78dc031aea680dc30260c1fc6799acecfa954`, 10 changed paths.
- U06 core #273 `eea3d115a54538a354925ce44513a3a457413208`: DIVERGED 1 ahead / 130 behind, merge base `5cf23e110984af28233beb3313596045e8c50c4c`, 3 paths.
- Runtime #278 previous reviewed SHA `5dbb3b2...`: DIVERGED 14 ahead / 109 behind, merge base `8fd78dc031aea680dc30260c1fc6799acecfa954`, 8 paths. New repair SHA `d0c36e7...` adds only the two A-owned files above to that immutable ancestry.
- These candidate trees remain outside #268. PERSIST-A four helper paths remain C-exclusive and dependency-blocked until U06 core/runtime are integrated. Do not transplant helper files or merge any candidate branch wholesale.

Five-window allocation unchanged: A repairs/reviews/integrates U06; B reviews N02 exact `6f1a0bd...`; C waits to review new U06 exact `d0c36e7...` after CI and retains four helper ownership; D's N02 candidate frozen during B review; E continues bounded read-only N07 readiness scan. Candidate CI and child reviews are not module acceptance.


### Exact live-head correction — 2026-12-04

The immediately preceding section used #268 head `770ec4cad6cab9eff3d98e32ec8f053cf6388a63` as its comparison base. The coordination file update itself has now advanced #268 to exact current head `c9b5a3de496c7716de71de42ddd2b66f5586c521` (Open/Draft, base main `9003dc784b3fa688629db21ba848ed57e48af7f3`). Automatic Branch CI #47151945033 is IN_PROGRESS; do not rerun.

Direct exact comparisons against current head c9b5a3...:
- A U06 runtime candidate d0c36e7041337e9271348a74b7f3fd5f66ef8d8e: DIVERGED 15 ahead / 110 behind, merge base 8fd78dc031aea680dc30260c1fc6799acecfa954, exactly eight U06 paths. Candidate PR #278 remains Open/Draft with original base c5fec2e9ab649d2127d956e93702189b8be9b216. Its repair commit is a child of 5dbb3b2; the previous #47143850429 CI applies only to 5dbb3b2, not d0c36e7.
- U06 core #273 eea3d115a54538a354925ce44513a3a457413208: DIVERGED 1 ahead / 131 behind, merge base 5cf23e110984af28233beb3313596045e8c50c4c, exactly three core paths.
- C PERSIST-A bab93d15174f5b3f3e6c69d7bc252c68ac1f3620: DIVERGED 14 ahead / 110 behind, merge base 8fd78dc031aea680dc30260c1fc6799acecfa954, exactly 10 paths.
- All eight U06 core/runtime files and both PERSIST-A helper production files remain absent from the current #268 tree. Therefore no selective U06 integration or F3 persistence production work can start until C re-reviews d0c36e7 after its exact CI, and A then reconciles only the approved eight U06 files with explicit path ownership checks. Do not merge any whole child branch.


## 2026-12-04 incremental monitor refresh — U06 exact CI, N02 review, #268 CI regression, and C/D dispatch

Live anchor immediately before this coordination update: #268 Open/Draft, base main `9003dc784b3fa688629db21ba848ed57e48af7f3`, branch `feature/ure2-u01-math-core`, exact HEAD `816c188da6ecd1711a60ca214b254d1f7b9f3c06`. Main is unchanged at `9003dc784b3fa688629db21ba848ed57e48af7f3`.

### A-owned U06 runtime repair — exact CI now green; C re-review dispatched

- PR #278 remains Open/Draft, branch `feature/ure2-u06-runtime-adapter`, exact head `d0c36e7041337e9271348a74b7f3fd5f66ef8d8e`, parent `5dbb3b2a3ef4859f39d7df6b46731d2992721ad9`; PR base is the historical integration ref `feature/ure2-u01-math-core` at `c5fec2e9ab649d2127d956e93702189b8be9b216`.
- Exact automatic Branch CI #47151745933 is COMPLETED SUCCESS 3/3. API job #144414779825: **3084 passed / 2 skipped / 1 warning**; Web job #144414781183 SUCCESS; Windows job #144414780597 SUCCESS. The complete API log confirms the full `pytest -q` step passed. Do not rerun this SHA.
- Exact incremental diff from parent `5dbb3b2...` remains exactly the two A-owned files: `apps/api/tests/test_ure_progress_runtime.py` (+35) and `docs/URE_2_U06_RUNTIME_ADAPTER.md` (+3/-3). The regression exercises default ActionExecutor → RulePackageActionHandler → canonical `rule_engine.execute_action`; a well-typed false actor condition is rejected with `condition_failed`, blocked, zero minutes and unchanged candidate/context/original state. The doc distinguishes `evaluate_progress_conditions` pure actor preflight, `validate_action_preconditions` request legality, and `execute_action` final complete rule verification.
- **C is now assigned to independently re-review only this repair delta** (`5dbb3b2...` → `d0c36e7...`), not to re-review C-authored condition-helper code or claim full U06 acceptance. Review the direct consumer call path and assert false-condition rejection, zero minutes/zero writes and unchanged WorldState/checkpoint. Report exact SHA and CONCUR/BLOCK evidence to #268. No edits to the candidate.

### U06 core #273 — D non-author limited mathematical review dispatched

- PR #273 remains Open/Draft, exact head `eea3d115a54538a354925ce44513a3a457413208`, branch `feature/ure2-u06-progress-parallel`, base ref `feature/ure2-u01-math-core` at `0c2c26d223e77e4e2101b99f68a0b616f3a54bed`. Its three-file scope is unchanged: `apps/api/app/services/ure_progress.py`, `apps/api/tests/test_ure_progress.py`, `docs/URE_2_U06_EXECUTION.md`.
- Exact Branch CI #47031401500 is SUCCESS 3/3 (API/Web/Windows). No GitHub PR review or inline review exists on #273; its only PR comment is the original author handoff #7367205117.
- Cross-window ownership evidence distinguishes D from the U06-core author: #7367014506 registered U06 core to the separate second/core window; D's recorded implementation responsibility is NPL2 N02 resource files (#7383465832), and D did not own the three #273 paths. GitHub's shared login is not used as the author-independence test. **D is eligible for a read-only, narrow independent mathematical-risk review**, with no runtime overlap: exact integer/fixed-point arithmetic, precision and overflow bounds, carry conservation/split invariance, monotonicity, rounding, malformed/off-grid fail-closed cases, and whether the tests' independent oracles actually prove those properties. Do not review #278 runtime, modify any code, trigger CI, or submit a duplicate review if an existing exact-SHA review appears. Deliver exact-SHA evidence and CONCUR/BLOCK to #268.
- This is candidate review only, not U06 module acceptance.

### NPL2 N02 resource candidate — review outcome received; module remains blocked

- D's exact resource candidate is `6f1a0bd7a8c7d5fa29ba6e46fb9348c66998da19`, branch `feature/npl2-n02-resource-entity`; compare to exact base `65a0e9063549265444ca22abdd8788062fef9eb9`: 12 ahead / 0 behind, exactly the three registered resource paths (`npl_resource_capabilities.py`, `test_npl2_resource_capabilities.py`, `test_npl2_n02_consumers.py`).
- Exact automatic Branch CI #47148647710 SUCCESS 3/3. API #144403604012: **2728 passed / 2 skipped / 1 warning**; Web and Windows SUCCESS.
- B's independent narrow review is **CONCUR** on this exact resource candidate. D independently reached the same result; D's unsent duplicate draft is intentionally not posted. The original fixture defect is corrected on this candidate. This is only the N02 resource child result.
- NPL2 remains **BLOCK at module level** because the V5/F3 evidence path is not yet closed: direct actual F3 verification for stale `config_digest` and `mechanism_digest` negative cases is still required. Do not promote resource-candidate CONCUR/green CI to NPL2 acceptance.
- B retains the already-active read-only review of PR #294, exact head `65a0e9063549265444ca22abdd8788062fef9eb9` (`feature/npl2-n01-v5-capability-dispatch`, Open/Draft). Review scope is the real V5 → F3 consumer and stale configuration/mechanism digest rejection. No second reviewer is dispatched; D's duplicate draft remains unsent.

### #268 current integrated-tree CI regression — exact and task-local

- The exact #268 HEAD `816c188da6ecd1711a60ca214b254d1f7b9f3c06` has both automatic workflows completed FAILURE: Branch push #47152193996 and PR-event #47152211715. Web and Windows succeeded in both; API failed in both with the same four failures: `tests/test_ure_contest_admission_consumers.py::test_real_gate_reopens_and_closes_preserving_history_and_independent_exit` and `test_actual_detached_validator_denies_bad_gate_without_persisting_invalid_state[missing|invalid|false]`. API summary: **4 failed / 494 passed / 1 skipped / 1 warning**.
- Full logs show all four stop in `selection_for(..., "open_gate")` at `tests/test_ure_contest_admission_consumers.py:73`: no matching option is exposed. This is the already-registered D-exclusive consumer-test path (#7380403104), not a U06 math/runtime regression. Preserve D's file ownership; A/C do not edit it. This is an integrated-tree CI blocker and remains distinct from U06 candidate CI, which is green.
- Do not rerun either #268 workflow for the unchanged SHA. Any repair must be separately authorized against the exact failing consumer contract and run on a new SHA.

### Exact dependency comparisons to #268 HEAD 816c188...

- U06 runtime #278 `d0c36e7...`: DIVERGED 15 ahead / 111 behind, merge base `8fd78dc031aea680dc30260c1fc6799acecfa954`, exactly eight U06 core/condition/runtime files.
- U06 core #273 `eea3d11...`: DIVERGED 1 ahead / 132 behind, merge base `5cf23e110984af28233beb3313596045e8c50c4c`, exactly three core files.
- C PERSIST-A `bab93d1...`: DIVERGED 14 ahead / 111 behind, merge base `8fd78dc031aea680dc30260c1fc6799acecfa954`, ten changed paths (the four helper files plus U06 core/runtime ancestry). Its four helper files remain C-exclusive and dependency-blocked. No whole-branch merge or helper transplant yet.

### Five-window allocation

- A: sole integration/coordinator. Wait for C's exact `d0c36e7...` repair review and D's exact `eea3d11...` core-math review; then selectively reconcile only approved U06 core/condition/runtime files onto the then-current #268 tree, preserving C's helper files byte-for-byte and checking ownership/diff. Do not start F3 persistence until C's four helpers are separately isolated and integrated.
- B: retain the already-started PR #294 V5/F3 stale-digest review; do not duplicate the N02 resource CONCUR.
- C: review only the A-owned `5dbb3b2 → d0c36e7` repair delta after exact green CI; keep PERSIST-A's four helper paths reserved.
- D: read-only independent mathematical review of exact #273 `eea3d11...`; no runtime review, no duplicate N02 report, no code writes. Existing D-owned `test_ure_contest_admission_consumers.py` remains the owner-only repair boundary if a separately authorized fix is later required.
- E: WAIT. No dependency-ready, author-safe, non-duplicate task has been established. Do not invent a review, repeat #273, repeat N01/N02, or search unrelated modules.

Candidate CI, narrow review CONCUR and detached helper evidence are not module acceptance. U06, NPL2 and #268 integration remain unaccepted; no PR is closed/merged by this update.


## 2026-12-04 correction — U06 consumer route strengthened; latest exact pin

This entry supersedes the previous C-review dispatch of d0c36e7 and records the additional direct F2 consumer route required by the latest C supplement.

### A-owned U06 runtime repair candidate — current exact SHA

- PR #278 remains Open/Draft on `feature/ure2-u06-runtime-adapter`; current exact head is `f852fe475aec82b5cd22690873ae2862dcc486f5`. The earlier `d0c36e7...` remains immutable historical green evidence (Branch #47151745933 SUCCESS 3/3), but its added test invoked ActionExecutor directly and did not yet traverse the public StateTransitionService consumer. Do not use d0c36e7 as the current review target.
- New candidate parent chain adds the A-owned repair and a direct consumer regression. Exact compare from d0c36e7 to f852fe4 is 4 ahead / 0 behind and exactly two changed paths: `apps/api/tests/test_ure_progress_runtime.py` (+51 lines total relative to d0c36e7) and `docs/URE_2_U06_RUNTIME_ADAPTER.md` (+2/-2). No production runtime code changed.
- The new test drives `StateTransitionService.apply_with_outcome → apply_legacy_delta → ActionExecutor → RulePackageActionHandler → rule_engine.execute_action` using a real synthetic `StateDelta.rule_actions` proposal and a well-typed false actor condition. It asserts the outer turn may be accepted but the rule action has no acceptance receipt, no cost/effect writes, zero elapsed clock time, unchanged domain WorldState fields and unchanged original input; the ordinary outer turn_index increment is explicitly isolated. The detached checkpoint value is unchanged.
- The adapter documentation now distinguishes three non-interchangeable gates: (1) `evaluate_progress_conditions` pure actor-only preflight; (2) `build_action_validation_context` + `validate_action_preconditions` request legality/snapshot binding; (3) canonical `execute_action` final complete authored-rule condition validation before costs/effects.
- Exact automatic Branch CI #47156322250 is IN_PROGRESS for exact head f852fe4; do not rerun. Intermediate candidate #41d5683's automatic run #47156028820 was cancelled after the subsequent commit; it is not current evidence. No PR-event run is visible yet for f852fe4.
- C's previous dispatch to review d0c36e7 is superseded and remains on HOLD. After #47156322250 completes, re-dispatch C to review only A's incremental repair delta from the prior C-reviewed 5dbb3b2 through exact f852fe4, with the same strict no-edit/no-rerun boundary. C-authored condition-helper files are excluded from C's own review.

### #268 integrated-tree CI remains blocked on the existing D-exclusive consumer test

- #268 remains Open/Draft at exact HEAD `3b14367658bf2b1f32d2a8cbb17fbecbb3239d9d`, base main `9003dc784b3fa688629db21ba848ed57e48af7f3`; main remains unchanged.
- Exact push Branch CI #47154801052 and PR-event CI #47154814514 both completed FAILURE on that exact SHA. Web and Windows succeeded; API has the same four failures as the preceding 816c188 runs: one `test_real_gate_reopens_and_closes_preserving_history_and_independent_exit` and three `test_actual_detached_validator_denies_bad_gate_without_persisting_invalid_state[missing|invalid|false]`. API summary remains 4 failed / 494 passed / 1 skipped / 1 warning.
- Both full API logs identify `tests/test_ure_contest_admission_consumers.py:73`, where `selection_for(..., "open_gate")` finds no matching option. This path is D-exclusive by #7380403104. A/C do not edit it. This is a pre-existing integrated-tree blocker, distinct from U06 child CI. Do not rerun either unchanged workflow/SHA.

### Refreshed exact dependency comparisons to #268 HEAD 3b143676...

- U06 runtime candidate f852fe4: DIVERGED 19 ahead / 112 behind, merge base `8fd78dc031aea680dc30260c1fc6799acecfa954`, exactly eight U06 core/condition/runtime paths.
- U06 core #273 eea3d115a54538a354925ce44513a3a457413208: DIVERGED 1 ahead / 133 behind, merge base `5cf23e110984af28233beb3313596045e8c50c4c`, exactly three core paths.
- C PERSIST-A bab93d15174f5b3f3e6c69d7bc252c68ac1f3620: DIVERGED 14 ahead / 112 behind, merge base `8fd78dc031aea680dc30260c1fc6799acecfa954`, ten paths. Its four checkpoint/commit helper files remain C-exclusive and absent from #268.
- D N02 resource candidate `6f1a0bd7a8c7d5fa29ba6e46fb9348c66998da19`: 12 ahead / 0 behind its exact base `65a0e9063549265444ca22abdd8788062fef9eb9`, exactly its three registered resource files; exact CI #47148647710 SUCCESS 3/3 (API 2728 passed / 2 skipped / 1 warning, Web/Windows success).

### Review allocation and module status

- C: HOLD until exact #47156322250 completes; then independently review only the A-owned repair delta on exact f852fe4, including the three-layer doc contract and real StateTransitionService-to-F2 consumer semantics.
- D: continue the already dispatched read-only independent math-risk review of #273 exact eea3d115a54538a354925ce44513a3a457413208 only. No existing review exists; D's non-author eligibility is based on separate cross-window ownership evidence #7367014506 vs D's N02 author pin #7383465832, not the shared GitHub login. No runtime review or code changes.
- B: retain the existing PR #294 exact head `65a0e9063549265444ca22abdd8788062fef9eb9` review of actual V5/F3 and stale config_digest/mechanism_digest negative cases. B already CONCURred on N02 resource child `6f1a0bd...`; do not duplicate.
- NPL2 remains BLOCK at module level until V5/F3 digest negative consumer evidence closes.
- E remains WAIT; no dependency-ready, author-safe, non-duplicate task is registered.
- A's next integration action remains selective reconciliation of the eight U06 files only after C-CONCUR and D-CONCUR, with C helper files preserved byte-for-byte. Do not start F3 checkpoint persistence until C's four helper files are isolated and integrated. Do not merge a child branch wholesale or declare U06/NPL2/module acceptance from candidate CI.


### Exact compare / CI correction to live #268 HEAD 2c54e891...

The immediately preceding comparison table used pre-update #268 HEAD `3b14367658bf2b1f32d2a8cbb17fbecbb3239d9d`. The coordination-only commit advanced #268 to exact HEAD `2c54e891db4fbed24aaf86970f79dada86fe5b14`; main remains `9003dc784b3fa688629db21ba848ed57e48af7f3`, PR #268 Open/Draft.

Exact comparisons against 2c54e891:
- Runtime candidate f852fe475aec82b5cd22690873ae2862dcc486f5: DIVERGED 19 ahead / 113 behind, merge base `8fd78dc031aea680dc30260c1fc6799acecfa954`, exactly eight U06 paths.
- Core #273 eea3d115a54538a354925ce44513a3a457413208: DIVERGED 1 ahead / 134 behind, merge base `5cf23e110984af28233beb3313596045e8c50c4c`, exactly three core paths.
- PERSIST-A bab93d15174f5b3f3e6c69d7bc252c68ac1f3620: DIVERGED 14 ahead / 113 behind, merge base `8fd78dc031aea680dc30260c1fc6799acecfa954`, ten paths.

Exact automatic CI for #268 HEAD 2c54e891 is still IN_PROGRESS at latest read: Branch push #47156609443 and PR-event #47156627032. The last completed integrated-tree CI remains the prior 3b143676... runs #47154801052 / #47154814514, both API FAILURE with the same four D-exclusive `test_ure_contest_admission_consumers.py` failures (4 failed / 494 passed / 1 skipped / 1 warning), Web/Windows success. Do not reuse those failed runs as evidence for 2c54e891, and do not rerun unchanged SHAs.

The exact current #278 runtime candidate f852fe4 Branch CI #47156322250 remains IN_PROGRESS: Web SUCCESS, Windows SUCCESS, API still running. No PR-event run is visible for that child SHA. C remains HOLD until this exact run completes.


### Latest exact comparison / workflow correction — baseline #268 HEAD 61a85c6...

Immediately before this coordination-only commit, #268 was Open/Draft at `61a85c6e581bc93af50ffeb8ee55a2e78c5d3805`, base main `9003dc784b3fa688629db21ba848ed57e48af7f3`.

Exact comparisons to baseline 61a85c6:
- U06 runtime #278 exact candidate `f852fe475aec82b5cd22690873ae2862dcc486f5`: DIVERGED 19 ahead / 114 behind, merge base `8fd78dc031aea680dc30260c1fc6799acecfa954`, exactly eight U06 paths.
- U06 core #273 `eea3d115a54538a354925ce44513a3a457413208`: DIVERGED 1 ahead / 135 behind, merge base `5cf23e110984af28233beb3313596045e8c50c4c`, exactly three core paths.
- PERSIST-A `bab93d15174f5b3f3e6c69d7bc252c68ac1f3620`: DIVERGED 14 ahead / 114 behind, merge base `8fd78dc031aea680dc30260c1fc6799acecfa954`, ten paths.
- N02 resource `6f1a0bd7a8c7d5fa29ba6e46fb9348c66998da19`: 12 ahead / 0 behind exact base `65a0e9063549265444ca22abdd8788062fef9eb9`, exactly three resource paths.

Workflow status on the baseline:
- #268 branch push #47157231154 and PR-event #47157244016 were IN_PROGRESS; this new docs-only commit has its own automatic workflow and must be tracked separately.
- #278 f852fe4 exact Branch CI #47156322250: Web SUCCESS, Windows SUCCESS, API still IN_PROGRESS. C remains HOLD until that exact run completes.
- #268 prior completed CI on code-equivalent 3b143676... remains failed only on four D-owned `test_ure_contest_admission_consumers.py` selection_for(open_gate) tests; later 2c54e891 workflows were cancelled when superseded by 61a85c6. No same-SHA reruns.


## 2026-12-04 A takeover refresh — exact live refs, ownership transfer, and five-window dispatch

Snapshot: 2026-12-04 17:09Z. This entry supersedes stale pending statuses above only where explicitly stated. No child branch is merged and no formal U06/URE2/NPL2 exit is claimed.

### Authoritative integration anchor and current CI

- Main remains `9003dc784b3fa688629db21ba848ed57e48af7f3`.
- #268 remains Open/Draft, base `main` at that exact SHA, branch `feature/ure2-u01-math-core`, current HEAD `8bbea72fef79b8c567140ff2fa97d6ec3ca71f00`. Exact compare main...`8bbea72`: 139 ahead / 0 behind, merge base main. The latest commit changes only this coordination document.
- Exact Branch CI #47157540436 and PR-event CI #47157557405 both completed FAILURE on checkout/head `8bbea72fef79b8c567140ff2fa97d6ec3ca71f00`. Web and Windows succeeded in both. API failed identically: 4 failed / 494 passed / 1 skipped / 1 warning. All four failures originate in the already D-exclusive `apps/api/tests/test_ure_contest_admission_consumers.py`: `selection_for(..., "open_gate")` at line 73 finds no exposed option. The four affected cases are the gate reopen/close history case and detached-validator missing/invalid/false cases. This is not a U06 runtime/core defect. D retains sole write authority for this file and is assigned the bounded repair below. Do not rerun either unchanged SHA.

### U06 runtime — exact CI green; C review now authorized

- #278 remains Open/Draft on `feature/ure2-u06-runtime-adapter`, exact HEAD `f852fe475aec82b5cd22690873ae2862dcc486f5`; its exact Branch CI #47156322250 is COMPLETED SUCCESS 3/3. Exact API job #144431370836 completed the full pytest run: 3085 passed / 2 skipped / 1 warning; Web job #144431369812 and Windows job #144431370258 succeeded. No same-SHA rerun.
- Exact compare `d0c36e7041337e9271348a74b7f3fd5f66ef8d8e...`f852fe4`: 4 commits ahead / 0 behind, exactly two modified paths: `apps/api/tests/test_ure_progress_runtime.py` (+51) and `docs/URE_2_U06_RUNTIME_ADAPTER.md` (+2/-2). No production runtime file changed in this repair delta.
- C is assigned the independent, read-only review of this exact A-owned delta only. Verify (1) documentation accurately distinguishes `evaluate_progress_conditions` pure preflight, `validate_action_preconditions` request legality/snapshot binding, and `execute_action` final complete rule validation; (2) the real `StateTransitionService.apply_with_outcome → apply_legacy_delta → ActionExecutor → RulePackageActionHandler → execute_action` false-actor-condition path; (3) rejection with zero action time, zero action writes, unchanged domain WorldState and checkpoint/original state, while separately accounting for ordinary outer-turn bookkeeping. Do not review or edit C-owned condition-helper files, do not rerun CI, and report exact-SHA CONCUR/BLOCK. Candidate review is not U06 acceptance.

### U06 core — D qualification gate before any review

- #273 remains Open/Draft, exact head `eea3d115a54538a354925ce44513a3a457413208`, branch `feature/ure2-u06-progress-parallel`, base ref `feature/ure2-u01-math-core` at `0c2c26d223e77e4e2101b99f68a0b616f3a54bed`; exact commit parent is accepted U01 anchor `5cf23e110984af28233beb3313596045e8c50c4c`. Its three owned paths remain `ure_progress.py`, `test_ure_progress.py`, and `URE_2_U06_EXECUTION.md`. Historical exact Branch CI #47031401500 was 3/3 success; no current GitHub PR review exists.
- Cross-window registration #7367014506 records U06 core implementation in the separate U06-core window; D's own N02 resource author pin is #7383465832. This is evidence supporting non-author status, not a substitute for D's own current-window author-history check. D must first explicitly confirm whether it authored or edited any of the three exact #273 paths, and record exact head/base plus the evidence used. If any conflict, uncertainty, or newly existing exact-SHA review is found, stop and report; no self-review or duplicate review.
- Only after D confirms non-author eligibility, perform a read-only narrow mathematical-risk review: exact fixed-point/integer arithmetic, carry conservation and split invariance, stage clipping/bounds, overflow and off-grid fail-closed behavior, monotonicity/rounding, stale checkpoint/config/identity rejection, and independent test-oracle quality. No code edits, no CI rerun, no runtime review. Report exact-SHA CONCUR/BLOCK.

### NPL2 N01 — resolve the #7385505255 ownership issue explicitly

- #294 remains Open/Draft, branch `feature/npl2-n01-v5-capability-dispatch`, exact head `65a0e9063549265444ca22abdd8788062fef9eb9`, recorded base SHA `582616060904798c1b5d66c3b61747c92c772ac4` (stale by three commits relative to current main). No PR review or PR-level comments are recorded on #294 at this refresh. Do not rebase or change the PR base as part of this task.
- B's ownership stop #7385505255 confirms B authored/froze all three #294 paths and stopped before any writes because no explicit controller transfer existed. A now explicitly transfers **sole write ownership of only** `apps/api/tests/test_npl2_capability_registry.py` to B on the existing #294 branch, starting from exact head `65a0e9063549265444ca22abdd8788062fef9eb9`. The other two #294 paths remain frozen; no production code, public API, schema, or other test file may change.
- B's bounded task: derive a forged `mechanism_digest` from a valid V5 proposal and drive the real `StateTransitionService.apply_director_external_pair()` F3 consumer; assert rejection and zero opportunity/resource partial rows, zero events, and serialized original-state equality. Strengthen the existing stale `config_digest` real-F3 rejection with before/after serialized-state equality. Add only these targeted tests in the transferred file, run the task's required tests on the new SHA, preserve the existing PR, and publish exact diff/head/CI handoff. No module acceptance claim.
- N02 resource candidate `6f1a0bd7a8c7d5fa29ba6e46fb9348c66998da19` retains its previously recorded 3/3 CI and B CONCUR; that does not close N01 or NPL2. NPL2 remains BLOCK pending the V5/F3 digest-negative consumer proof.

### U06 PERSIST-A and E

- C retains exclusive ownership of the four checkpoint/commit helper paths on frozen candidate `bab93d15174f5b3f3e6c69d7bc252c68ac1f3620`; do not edit or transplant them while C reviews #278. Its ten-path comparison includes inherited U06 core/runtime files; no whole-branch merge is permitted. After runtime/core reviews and selective integration, A will re-check exact C helper diffs and dependencies before any helper transplant, then implement the F3 checkpoint atomic persistence consumer on A-owned files.
- E remains WAIT: no distinct, dependency-ready, author-safe task has been established. Do not create speculative work or duplicate reviews.

### Five-window ownership at this snapshot

- A: sole integration/coordinator and sole writer of this coordination file/shared integration files. Selectively integrate only individually approved U06 files after C's runtime CONCUR and D's eligible core CONCUR; preserve C's helper ownership. No wholesale child-branch merge.
- B: sole writer of the single transferred N01 test file specified above; all other #294 files frozen.
- C: read-only exact #278 A-owned repair-delta review; retains PERSIST-A helper ownership, no edits to its own helpers during review.
- D: first repair the four exact #268 API failures in its sole-owned admission-consumer test file on the existing authorized branch; then perform the #273 author-eligibility check and, only if clear, its narrow independent core review. Keep the two scopes/files distinct.
- E: WAIT.

All new candidate commits must receive their own automatic exact-SHA CI; never reuse CI from an ancestor. Candidate green and reviewer CONCUR are inputs to later integrated-tree testing, not formal module acceptance. Preserve the project-wide rule: development may run in parallel, while complete U05/U06/URE2/NPL2 modules receive unified formal acceptance at meaningful batch boundaries.


### Correction — D admission-consumer failure is gated on A-owned public wiring

After reading the exact failing consumer test and current source at failed #268 SHA `8bbea72fef79b8c567140ff2fa97d6ec3ca71f00`, do not blindly rewrite D's test fixture or weaken/skip the regression. The test creates ordinary `open_gate` / `close_gate` rules and expects them in the saved `action-options` pool. Current `structured_actions.action_options` does not route these ordinary custom IDs through a public generic-action selector; the ordinary path requires `classify_player_task(...).candidate.action_id == key`, so the custom `open_gate` key is not surfaced. The newly added `evaluate_contest_admission` helper is not imported/called by `structured_actions`; it is a distinct positive-contest gate, not by itself a public ordinary-action option route.

The existing D ownership registration #7380403104 explicitly reserves `test_ure_contest_admission_consumers.py` to D **after A's real shared wiring is available**. Therefore:
- D must first report this exact root-cause boundary and any missing public contract; do not change the consumer file, fake an option, skip the tests, or touch A-owned shared files.
- A retains exclusive ownership of the public option/route and shared integration code. A will decide and implement the actual reviewed public action-selection/validation path in A-owned files before D's consumer tests are released for repair/extension.
- After A's route is present on an exact new integration SHA, D may update only its sole-owned consumer test file if a genuine fixture/assertion mismatch remains; the tests must exercise the real public route and F2/F3 settlement.
- This correction supersedes the prior comment's shorthand "repair fixture/公开选项不匹配": D is not authorized to manufacture an option in tests when production does not expose one.

D's #273 math-review eligibility check remains a separate later task; no self-review if author identity is uncertain.


## 2026-12-04 incremental monitor — checkpoint review correction, core reviewer reassignment, and exact #268 CI

Snapshot after refresh. This entry supersedes earlier conflicting assignments/statuses below where expressly stated. No PR merge and no U06/URE2/NPL2 module acceptance.

### #268 exact head and CI completion

- #268 remains Open/Draft, base main `9003dc784b3fa688629db21ba848ed57e48af7f3`, branch `feature/ure2-u01-math-core`, exact HEAD `75887a1936235efa147b54cca59abe2afd286ebc` at the time of these runs.
- Branch push CI #47160529377 completed FAILURE on exact checkout `75887a1936235efa147b54cca59abe2afd286ebc`. The API job log explicitly fetched and checked out that exact branch SHA. Web and Windows succeeded; API failed 4 / 494 passed / 1 skipped / 1 warning. All four failures are still in D-exclusive `apps/api/tests/test_ure_contest_admission_consumers.py`: `selection_for(..., "open_gate")` at line 73 yields no public action option.
- PR-event CI #47160542912 completed FAILURE. Its API checkout is synthetic merge commit `ef1022bb4033a8e232ac8191ecad58f87251ea6a`, and the log explicitly says `Merge 75887a1936235efa147b54cca59abe2afd286ebc into 9003dc784b3fa688629db21ba848ed57e48af7f3`; therefore it tests exact #268 HEAD `75887a1` against exact main base, not a stale PR head. Web and Windows succeeded; API repeated the same four failures (4 failed / 494 passed / 1 skipped / 1 warning).
- These are real failures on current #268 SHA, not merely old #47157540436/#47157557405 failures. Their cause is the missing real public custom-action option route; the failure is A-owned shared production wiring responsibility, not a defect to hide by weakening D's consumer assertions. A owns the selector/route fix. D must not modify its consumer test file or fabricate an option before the public route exists. No rerun of either completed SHA.

### #278 runtime — C BLOCK accepted; A narrowed the unsupported checkpoint claim

- C's independent report on #278 candidate `f852fe475aec82b5cd22690873ae2862dcc486f5` is recorded as BLOCK. C CONCURs that the docs distinguish pure progress preflight, F2 request validation and final `execute_action`; the real StateTransitionService → F2 → execute_action path rejects the false actor condition with zero action minutes/writes and unchanged domain WorldState. C's sole BLOCK is precise: `checkpoint_snapshot` was only an alias of `initial_checkpoint`; neither was passed through F3 or reloaded from persistence. Thus the test did not prove persisted checkpoint immutability. Exact CI #47156322250 for f852fe4 was SUCCESS 3/3 (API 3085 passed / 2 skipped / 1 warning; Web/Windows success), which does not resolve the semantic review gap.
- A used its exclusive #278 ownership to choose the permitted scope-narrowing repair rather than inventing F3 persistence evidence in this F2 regression. New exact #278 head: `f923c95f68f6f32380b994a1116965961c380619`. Compared with f852fe4, it is 3 commits ahead / 0 behind, and its incremental diff is exactly two A-owned paths: `apps/api/tests/test_ure_progress_runtime.py` and `docs/URE_2_U06_RUNTIME_ADAPTER.md`.
- The meaningless checkpoint alias setup/assertion has been removed. The test now explicitly states it creates, reads or persists no U06 checkpoint and makes no checkpoint immutability claim. The doc now states real checkpoint persistence, reload, atomicity, rollback and replay remain separate F3 integration obligations. No C-owned helper file or production runtime file was modified.
- New automatic Branch CI #47162105459 is running on exact SHA `f923c95f68f6f32380b994a1116965961c380619`; do not rerun. No PR-event run is visible for this child (workflow is push-triggered for the branch). C must independently re-review this exact new two-file delta after its exact CI completes; the old f852fe4 BLOCK remains valid history and must not be relabelled CONCUR.

### #273 U06 core — author eligibility reconciled; C is the only currently evidenced independent reviewer

- Exact #273 head remains `eea3d115a54538a354925ce44513a3a457413208`; base ref is `feature/ure2-u01-math-core` at `0c2c26d223e77e4e2101b99f68a0b616f3a54bed`. Compared with current #268 head `75887a1`, it is DIVERGED 1 ahead / 138 behind, merge base `5cf23e110984af28233beb3313596045e8c50c4c`; exact candidate diff remains only `ure_progress.py`, `test_ure_progress.py`, `URE_2_U06_EXECUTION.md`. Historical exact Branch CI #47031401500 is 3/3 SUCCESS; no existing PR review is recorded. This is a candidate-only math review, not integration approval; stale/diverged base must be reconciled before integration.
- B and D both reported author-identity conflicts and stopped. Their #273 review assignments are withdrawn. Do not dispatch them again to this exact SHA.
- Cross-window history retrieval confirms E authored the exact #273 U06 core files at SHA `eea3d115...`; E is therefore an author and is ineligible to review #273. Do not infer author status from the shared GitHub login.
- C's recorded work is the separate U06 PERSIST-A helper batch; the retrieved window history explicitly says C did not edit or author any of the three #273 core paths. C is therefore assigned the bounded read-only independent mathematical-risk review of #273 exact SHA `eea3d115...`: fixed-point/integer exactness, rational scale, carry conservation/split invariance, clipping/bounds, overflow/off-grid fail-closed behavior, monotonicity/rounding, stale inputs, and independent test oracle. No runtime review overlap, no edits, no CI rerun, no duplicate PR review if a review appears before starting. C must state exact SHA and evidence, then CONCUR/BLOCK. C retains its PERSIST-A helper ownership; do not transplant helpers during either review.
- D's separate blocked admission-consumer dependency is now clarified above. For an independent next assignment, D receives a bounded read-only NPL2 N07 readiness scan *after* #297 N07-A: inspect current formal N07 matrix and current candidate/consumer graph, identify at most one genuinely unowned dependency-ready consumer slice with frozen upstream interface, exact exclusive paths/base, real public consumer and positive/negative oracle. Do not repeat C's #297 review, do not edit/branch/comment/trigger CI. If no slice meets all Ready criteria, report NONE with exact unmet dependency; no speculative code task.

### Five-window status / immediate owners

- A: owns #268 shared public custom-action route/selector fix and #278 checkpoint-claim narrowing already committed at f923c95; owns integration and this coordination file. Must track #268 exact current failed runs and #278 new exact CI, then integrate only after eligible reviews and dependency gates.
- B: continues the already-authorized single-file N01 V5/F3 test repair on #294; B's #273 review is withdrawn due author conflict. Do not transfer or broaden #294 ownership.
- C: review #273 core math as the confirmed non-author; then re-review #278 exact f923c95 after its new Branch CI. Retains exclusive four PERSIST-A helper paths; no self-edit during reviews.
- D: #273 review withdrawn due author conflict. #268 consumer test remains reserved to D but blocked until A's actual public custom-action route exists; meanwhile perform only the bounded read-only N07 readiness scan above. No test-file edits until the dependency is met.
- E: #273 review prohibited because E authored its three core files. No replacement task assigned absent a verified non-overlapping Ready node; preserve E's existing/frozen deliverables.
- Candidate CI green, reviewer CONCUR, or a child-only test do not equal U06/N07/NPL2/module acceptance. Preserve parallel development and whole-module batch acceptance.


## 2026-12-04 exact monitoring handoff — #268 route CI closed; parallel child pins refreshed

This entry supersedes earlier pending CI statements and stale task allocations where they conflict. Snapshot is anchored to #268 code candidate `277613957ddb54253435d55a35cc5da24f0ec8f7`, before this coordination-only update. No PR is merged/closed; no U05/U06/URE2/NPL2 module acceptance is declared.

### #268 A-owned F8 public route candidate — exact CI and D consumer proof

- #268 remains Open/Draft on `feature/ure2-u01-math-core`, base main `9003dc784b3fa688629db21ba848ed57e48af7f3`. Exact code candidate HEAD `277613957ddb54253435d55a35cc5da24f0ec8f7`, parent `459d6138663f07a3c0e20372e67676bb8c919ad9`.
- The code commit changes exactly two A-owned paths: `apps/api/app/services/structured_actions.py` and `apps/api/tests/test_structured_actions.py`. The D-exclusive `apps/api/tests/test_ure_contest_admission_consumers.py` was not modified. The new A test is `test_reviewed_boolean_gate_transitions_are_public_but_arbitrary_boolean_writes_are_not`.
- The generic F8 selector exception admits only bounded deterministic actor-only V2 boolean transitions whose changed attributes are used as actor-side boolean conditions by a distinct `DirectedContestActionRule`. It does not add free-text/model routing, arbitrary boolean writes, cost-bearing toggles, or bypass F2/F3 execution.
- Exact automatic Branch push CI #47164709540 completed SUCCESS 3/3 on `277613957...`: API full `pytest -q` **3559 passed / 3 skipped / 1 warning**; Web typecheck/build SUCCESS; Windows launcher/save-persistence SUCCESS.
- Exact automatic PR-event CI #47164723775 completed SUCCESS 3/3 on the same `277613957...`: API full `pytest -q` **3559 passed / 3 skipped / 1 warning**; Web and Windows SUCCESS. No manual CI or same-SHA rerun was performed.
- Both exact API logs explicitly ran the URE2 U05 consumer command including `tests/test_ure_contest_admission_consumers.py`; that combined consumer suite completed **498 passed / 1 skipped / 1 warning** in Branch run and the same **498 passed / 1 skipped / 1 warning** in PR-event run. The prior four `open_gate`/public-options failures are therefore cleared on this exact integrated candidate. The full API suite and F8 targeted admission step also succeeded.
- D's ownership of `test_ure_contest_admission_consumers.py` remains exclusive and unchanged; D did not need to edit it after the actual A-owned route was added. Do not release or transfer its ownership. The route candidate is CI-green and consumer-green, but still awaits C's assigned High security-boundary read-only review. No module-level acceptance follows from these tests.
- Recovery: C reports exact-SHA High review findings/CONCUR/BLOCK to A. If C finds a real issue, A repairs only A-owned production/shared files on a new exact child SHA; do not ask D to fabricate or weaken tests. If C CONCURs, A may proceed to the next dependency-ordered integration gate, subject to exact live ref refresh.

### NPL2 N01 — B's exact single-file child pin

- PR #294 remains Open/Draft, branch `feature/npl2-n01-v5-capability-dispatch`, exact HEAD `4cd782934ac7a8e9a7d11d586fa3d8ebd0b91860`, recorded base `582616060904798c1b5d66c3b61747c92c772ac4`. The recorded base is three commits behind current main `9003dc7...`; the branch has not been rebased. Direct comparison to current main is 2 ahead / 3 behind, merge base `5826160...`, with the existing three registered N01 paths. Do not rebase or change the PR base during the bounded compatibility check.
- B's single-file increment is parented on `65a0e9063549265444ca22abdd8788062fef9eb9` and changes only `apps/api/tests/test_npl2_capability_registry.py`; the two other #294 paths remain frozen. B's exact author pin is comment #7386934287.
- Exact automatic Branch CI #47163961745 and PR-event CI #47163971413 both completed SUCCESS 3/3 on exact SHA `4cd7829...`; each API full suite is **2690 passed / 2 skipped / 1 warning**, with Web and Windows SUCCESS.
- This remains an N01 child candidate only. B's former chat reached its length limit; the new B chat has been assigned the bounded READ-ONLY base-compatibility check against current main and the registered N01 interfaces. Preserve the frozen SHA and all three file ownership registrations. Do not rebase, rewrite, merge, or claim N01/NPL2 acceptance. Recovery: B reports whether the exact candidate remains compatible with current main and which precise integration conflicts/dependencies need resolution; A then decides selective integration or a new explicitly authorized repair.

### U06 core #273, runtime #278 and C's PERSIST-A dependencies

- U06 core PR #273 remains Open/Draft, exact candidate `eea3d115a54538a354925ce44513a3a457413208`, recorded base `0c2c26d223e77e4e2101b99f68a0b616f3a54bed`, exactly three core paths. C has reported candidate-level mathematical CONCUR. Direct comparison against the current #268 code candidate `277613957...` is 1 ahead / **140 behind**, merge base `5cf23e110984af28233beb3313596045e8c50c4c`; this is substantial base drift. The CONCUR is limited to mathematical review of that frozen candidate and does not establish current-base compatibility, integration readiness, or U06 acceptance. Refresh exact refs and selectively reconcile only after the dependency/review gates are met; never merge the stale child branch wholesale.
- U06 runtime PR #278 remains Open/Draft, exact head `f923c95f68f6f32380b994a1116965961c380619`, recorded base `c5fec2e9ab649d2127d956e93702189b8be9b216`. Exact Branch CI #47162105459 is SUCCESS 3/3 (API **3085 passed / 2 skipped / 1 warning**, Web and Windows SUCCESS). C reported candidate-level CONCUR on this exact two-file scope-narrowed candidate. However, GitHub login identity is the same as PR author; no formal GitHub Review can be submitted. Do not bypass the identity restriction or describe this as a formal GitHub approval. It remains candidate evidence, not U06 module acceptance.
- C has now been assigned a separate READ-ONLY High security-boundary review of A's exact #268 route candidate `277613957...`; this review is pending. It must not modify code or repeat CI.
- C retains sole ownership of the four PERSIST-A helper paths on frozen ref `feature/ure2-u06-persist-a`, exact HEAD `bab93d15174f5b3f3e6c69d7bc252c68ac1f3620`: `ure_progress_checkpoint.py`, `ure_progress_commit.py`, `test_ure_progress_checkpoint.py`, `test_ure_progress_commit.py`. They remain BLOCKED, not Ready: required `ure_progress.py` and `ure_progress_runtime.py` dependencies are not yet integrated into current #268. Do not transplant/rebase or let another window edit these files. Recovery: after U06 core/runtime dependencies are selectively integrated and exact APIs are present, A refreshes the dependency pin and explicitly releases C to isolate the four paths onto a fresh base, then publish a new SHA/CI/review pin.
- C's PERSIST-A prior CI #47141189584 remains historical evidence for `bab93d1...` only; it cannot certify a future rebased helper candidate.

### Remaining window assignments and governance

- B: retain the frozen #294 N01 single-file candidate; current task is the already-dispatched READ-ONLY compatibility check against current main. No rebase/write unless A records a new exact authorization.
- C: retain the four PERSIST-A files exclusively; complete the assigned High read-only security review of #268 `277613957...`. The #273 math CONCUR and #278 candidate CONCUR remain candidate-only evidence; neither removes PERSIST-A dependency blocks.
- D and E: continue their separately assigned finite Ready scans (URE2 and NPL2 respectively); do not repeat one another's scope or revive already completed scans. D retains its sole ownership of the admission consumer test file, now green without a test-file change.
- A: sole owner of #268 integration, shared production route, and this coordination document. Wait for C's High route review, B's base-compatibility report, and D/E's distinct Ready findings before assigning the next write batch. Refresh main/#268/#294/#273/#278/PERSIST-A refs immediately before any integration write.
- Preserve the project rule: development can run in parallel; formal acceptance is performed at meaningful complete-module boundaries. No child CI, child CONCUR, candidate review, or individual test batch is U05/U06/URE2/NPL2 module acceptance. No PR merge/closure is authorized by this update.


## 2026-12-04 F8 High-review BLOCK — Cohort Promotion exclusion repair

This entry records C's High read-only security BLOCK on exact route candidate `277613957ddb54253435d55a35cc5da24f0ec8f7` and A's bounded repair. It supersedes the earlier statement that the route candidate was merely awaiting review; do not treat the old candidate as security-approved.

### Finding and security boundary

- C identified that an F5-reviewed `DirectedContestActionRule` may consume a boolean attribute also written by a valid Cohort Promotion action. The generic F8 reviewed-boolean-gate exception could therefore expose the cohort promotion rule as an ordinary public toggle, bypassing the distinct cohort membership promotion authority/ledger semantics.
- This is a blocking security boundary, not a cosmetic issue. The old route SHA `277613957...` remains immutable and BLOCKED. The separate non-blocking observation that `close_gate` can remain visible when already false is not included in this repair scope.

### A-owned repair and exact candidate

- A refreshed #268 after the prior coordination-only HEAD `259c8475d5d332b9a4dd1927e91f9950194d697e`; #268 remains Open/Draft against main `9003dc784b3fa688629db21ba848ed57e48af7f3`.
- A retained exclusive write ownership of exactly `apps/api/app/services/structured_actions.py` and `apps/api/tests/test_structured_actions.py`. D's `apps/api/tests/test_ure_contest_admission_consumers.py` remains untouched and D-exclusive.
- Production repair: `_reviewed_boolean_gate_transition` now receives the world and immediately rejects `is_cohort_promotion_rule(world, action_id)` before considering the generic boolean-gate exception. The F5 promotion validator and normal F2/F3 settlement path are unchanged.
- Added A-owned test `test_f5_cohort_promotion_is_excluded_from_boolean_gate_exception_but_remains_authorized`. It creates a real F5-reviewed synthetic cohort with an otherwise eligible boolean-writing promotion rule and a distinct directed-contest consumer; asserts the rule is recognized as the actual cohort promotion, rejected by the special boolean-gate predicate, and absent from ordinary action options; then verifies the independent `promotion_candidate` remains valid and real F2/F3 execution still creates the canonical ledger member and source-linked event.
- Exact code candidate HEAD: `c549119424d7b12d28e12e5bedf0e10ad6d7b231`, parent of the final test-fixture correction: `847780d985320864ec7833910ea7759e11893cd2`. The candidate is four commits ahead / zero behind the prior coordination HEAD `259c847...`; cumulative diff is exactly the two A-owned files above. No D file, F5 authority implementation, shared schema, or unrelated path changed.
- Exact automatic CI on `c549119...`: Branch push #47170494474 and PR-event #47170506011. At the time of this coordination entry both workflows are IN_PROGRESS; Windows Branch job has completed SUCCESS, while API and Web jobs remain in progress in both workflows. Do not call this green or infer a targeted-test result until the API logs complete. The new targeted test is included in full API pytest. No same-SHA rerun was triggered.
- Intermediate SHA `847780d...` and earlier route candidates are superseded for current review; the frozen review target is `c549119...`.

### Recovery / next gate

1. Wait for both exact automatic workflows #47170494474 and #47170506011 to complete. Inspect complete API logs for the new F5 promotion negative test, existing Cohort Promotion regressions, and D's unchanged admission consumer suite; record exact pass/fail counts.
2. If any failure occurs, A repairs only the two A-owned paths on a new exact SHA. Do not alter D's file, weaken the consumer tests, or bypass F5 authorization.
3. After both exact workflows are green, request C's independent High re-review of the exact incremental security repair; do not treat the previous BLOCK as cleared merely because CI passes.
4. Only after exact re-review CONCUR may A mark this local F8 security blocker resolved and proceed to the next integration gate. This does not authorize merge or U05/U06/URE2 module acceptance.

No PR is merged or closed by this update.

## 2026-12-04 — A P0 F8 Cohort Promotion public-option boundary separation (candidate only)

### Exact snapshot and automatic validation

- PR #268 remains **Open / Draft**; base/main is `9003dc784b3fa688629db21ba848ed57e48af7f3`. The code candidate reviewed here is `819b142daa7989f01648591a1e92611b1e8a013d` (parent `2d454ed768e3fb6e503542bc74e65fb6e29f3608`). No merge or main write.
- Branch CI [#47184797348](https://github.com/dghhjii/Project-Eden/actions/runs/47184797348) and PR-event CI [#47184813897](https://github.com/dghhjii/Project-Eden/actions/runs/47184813897) both completed **3/3 success** on the exact code SHA. API full suite: **3560 passed, 3 skipped, 1 Starlette deprecation warning**. The F8 exact admission regression step passed (198 passed in `test_structured_actions.py`); U03 calibration/actual review initialization passed (67); U05 adapter/binding passed (498 passed, 1 skipped). Web typecheck/production build and Windows launcher/save persistence passed.
- Historical intermediate `2d454ed` had one API test failure because the test incorrectly expected a DirectedContestActionRule world to use the ephemeral endpoint. This was corrected in `819b142`: the saved endpoint uses the stored review receipt; the ephemeral endpoint is asserted to reject that world with the documented 409. The earlier missing-`contest_plan` fixture defect was corrected in `096c695`, whose Branch/PR CI both completed 3/3 success. No same-SHA workflow was rerun.
- B's independent GPT-6.2 High review was requested for the exact code SHA `819b142` in [#7389503671](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7389503671); result is **pending**. This request does not pause B's NPL2 N01 work or C/D/E work.

### Corrected public contract

- Root cause distinction: the F5-specific candidate validator was present, and the generic F8 classification path had explicit Cohort Promotion guards, but the F5 branch still appended its option to the same public `ActionOptionsResponse.options` collection. That meant the F5 permission path was distinct internally but not distinct at the public ordinary-options boundary.
- `action_options()` now returns ordinary F8 options only. `action_option_groups()` constructs the validated combined pool and separates ordinary options from the dedicated `cohort_promotions` group. The API response schema exposes `cohort_promotions` separately, and the UI renders a separate “群体晋升” section.
- `resolve_selection()` still validates both groups through the same F5-specific candidate builder. The reviewed F5 `promotion_candidate` check, ActionExecutor validation, F3 StateTransitionService revalidation, F2/F3 ledger/event settlement and atomicity semantics are retained. The boolean-gate exclusion and ordinary generic-path guard remain.
- Normal reviewed boolean-gate actions remain in ordinary `options`. The saved DirectedContest flow requires its real stored review receipt; an ephemeral DirectedContest world is rejected rather than receiving an invented review receipt. U03's ephemeral Cohort flow without DirectedContest remains covered.

### A-only write set for this P0 boundary

A exclusively owns the following incremental paths for this repair:

- `apps/api/app/services/structured_actions.py`
- `apps/api/app/main.py`
- `apps/api/app/schemas.py`
- `apps/api/tests/test_structured_actions.py`
- `apps/api/tests/test_ure_cohort_initialization.py`
- `apps/web/src/lib/sessionTurnRequest.ts`
- `apps/web/src/lib/worldClient.ts`
- `apps/web/src/App.tsx`
- `apps/web/tests/sessionTurnRequest.test.mjs`
- `docs/URE_2_PARALLEL_COORDINATION.md` and `docs/PROJECT_STATUS.md`

C's `apps/api/app/services/ure_contest_adapter.py` source-conditions work, D's `apps/api/tests/test_ure_contest_admission_consumers.py`, and E's `apps/api/tests/test_ure_contest_source_conditions.py` remain outside this write set and were not changed by A's commits. C continues the U05 source `ActionRule.conditions` investigation, D continues its independent U05 consumer-test work, and E continues NPL2 authorization/Ready investigation.

### Recovery and acceptance boundary

- If B returns BLOCK, A may repair only the listed A-owned paths and must obtain new automatic Branch and PR-event CI on the new exact SHA; never rerun a same-SHA workflow.
- Keep PR #268 Open/Draft. Do not merge. This P0 candidate validation is not formal acceptance of F8, U05, URE2 or any complete feature batch. Those remain subject to the project's complete-module acceptance policy.


## 2026-12-04 — P0 F8 Cohort Promotion route isolation: exact candidate pin

### Status: SECURITY BLOCK remains pending independent High review

- Main/base remains `9003dc784b3fa688629db21ba848ed57e48af7f3`; PR #268 remains Open/Draft. Exact code candidate reviewed for this entry: `1667f02528cd25ac22a26ab6883dc6981f9a7b56`. This branch advanced after the earlier `950c836` snapshot; the current entry records the later branch state and does not overwrite any child-window work.
- B's earlier BLOCK on `1d4a542...` identified the ordinary F8 V2/local candidate path as a possible second admission path. The later repair must close both public-option and text-routing boundaries; CI green alone does not clear the security BLOCK.
- Current public-option boundary: `action_options()` returns ordinary F8 options only; `action_option_groups()` emits F5 Cohort Promotion candidates in the separate `cohort_promotions` response group; `ActionOptionsResponse` exposes that group separately and the web UI renders it separately. In `_action_options`, the F5 branch is explicitly gated by `include_cohort_promotions`, runs the reviewed `promotion_candidate` and deterministic V2 probe, and continues before generic F8 classification. The ordinary generic route has a defensive cohort-rule exclusion. `_reviewed_boolean_gate_transition` still rejects an actual F5 cohort promotion before its boolean-gate exception.
- Current text boundary: `task_routing.classify_player_task` anchors the dedicated F5 label to the reviewed cohort record, identifies exact/prefixed/direct imperative commands as `dedicated_authority_required`, and handles negation outside the label, narrative mention, and label collisions separately. `turn_coordinator.coordinate_turn` rejects ordinary free-text F5 authority before budget preparation and F8/JEV/StoryDirector routing; StoryDirector receives a detached world projection without the F5 promotion rule, and any model-authored promotion `rule_action` is rejected before F3 settlement, usage accounting, or `append_turn`. A server-recomputed dedicated F5 structured selection remains the sole public Saved Turn route to the F5 option.
- F5 authority remains independent: reviewed `promotion_candidate` validation, ActionExecutor, F3 StateTransitionService revalidation, F2/F3 member-ledger allocation and source-linked event settlement are retained. No F5 ledger or settlement implementation was weakened.

### Exact regression evidence on `1667f025...`

- `test_f5_cohort_promotion_uses_dedicated_public_route_and_keeps_ledger_authority` in `apps/api/tests/test_structured_actions.py` builds a real reviewed F5 cohort with a boolean-writing V2 promotion rule and a real reviewed DirectedContest consumer.
- It asserts the F5 rule is excluded from ordinary `action_options` and ordinary `options`, appears only in `cohort_promotions`, and disappears from that group when the F5-specific candidate validator rejects. The real Saved API options endpoint is checked. The ephemeral DirectedContest endpoint rejects rather than inventing a review receipt.
- The ordinary Boolean Gate regression retains valid `open_gate` and `close_gate` options and selection resolution, while unrelated and unsafe boolean writes remain excluded.
- Saved API negative cases cover the exact promotion label and seven direct/prefixed command variants. They assert HTTP 409 before ordinary F8/JEV, StoryDirector, F2, F3, usage accounting, or `append_turn`; complete `game_sessions` row and `session_turns` rows are byte-for-byte equivalent before/after each attempt. The unchanged session row includes canonical WorldState JSON (turn index, resources, cohort member ledger, contest state and events), history, turn count, and runtime metadata. `check_turn_request` is read-only; no request is committed because `append_turn` is not reached.
- StoryDirector defense-in-depth regression verifies the detached prompt omits the F5 rule while canonical world data remains intact, then rejects a forged F5 `rule_action` before F3/usage/append. The valid F5 structured Saved Turn succeeds once: exactly one turn/session_turn row, one aptitude cost, one canonical cohort member, one source-linked promotion event, and no model/provider usage.
- Branch push CI [#47208668676](https://github.com/dghhjii/Project-Eden/actions/runs/47208668676) and PR-event CI [#47208678707](https://github.com/dghhjii/Project-Eden/actions/runs/47208678707) both completed 3/3 SUCCESS on this exact SHA. Each API full suite: 3560 passed, 3 skipped, 1 warning; `test_structured_actions.py`: 198 passed; U05 admission-consumer group: 498 passed, 1 skipped. Web typecheck/production build and Windows launcher/save-persistence jobs succeeded. No same-SHA CI rerun was triggered.

### Ownership, review and recovery

- The exact-SHA independent High review request is recorded at [#7393378867](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7393378867). Until the reviewer returns CONCUR on the exact code tree `1667f025...`, the P0 security BLOCK remains open. If the reviewer returns BLOCK, repair only the registered A-owned paths after refreshing the exact branch head and all active writers; do not touch B/C/D/E-owned files or rewrite their commits.
- Keep #268 Open/Draft. Do not merge, do not declare F8/U05/URE2/NPL2 module acceptance, and do not reinterpret CI green as independent security approval.
- **N03 checkpoint preserved unchanged:** N03 remains BLOCKED under [#7372484874](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7372484874) until A freezes the information identity/provenance, claim/rumor kind, source-authorized reveal/transmit, audience/channel/time, and durable receipt/retention contracts. This P0 update does not change N03 ownership, contracts, or readiness.


## 2026-12-04 08:03 +08 — U05 stop, release, and verified live dispatch

**U05 is permanently ABANDONED / PARTIALLY RETAINED** under user decision [#7395466604](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7395466604). This entry supersedes every older U05 READY / IN-PROGRESS / repair / review / integration assignment in this document. All U05-specific write and review allocations are released and stopped. Preserve all existing U05 PRs, branches, commits, code, tests, and failure evidence exactly as historical artifacts; do not delete, close, merge, roll back, repair, extend, retest, review, integrate, or accept unfinished U05 work. Retain only functionality with already-established completion evidence; no unfinished U05 item is COMPLETE. Do not let abandoned U05 become an implicit U06/U07/NPL dependency.

### Verified feature dispatch — GAME-WORLD-STATUS-HUD-01

Remote checks at 2026-12-04 08:03 +08 confirm the following four branches exist. All are still exactly at main base `9003dc784b3fa688629db21ba848ed57e48af7f3`; each compare to main is 0 ahead / 0 behind, so **no implementation commit is yet visible on GitHub**. Local unpushed work cannot be observed here. Preserve the original assignment window 07:54–09:54 +08; do not reset or extend it. Before first write, each owner must report whether any local/unpushed work exists and continue from it rather than overwrite it.

| Window | Feature / remote state | Exact branch / Base=Head | Exclusive new paths | Existing consumer / contract | Focused proof |
|---|---|---|---|---|---|
| B | Inventory panel — READY, no remote implementation commit | `feature/game-world-status-inventory` / `9003dc784b3fa688629db21ba848ed57e48af7f3` | `apps/web/src/components/InventoryPanel.tsx`; `InventoryPanel.css` | `GameView` already receives `WorldState`; render only `WorldState.inventory: InventoryItemState[]` (item_id/name/description/quantity/acquired_turn). Read-only; no API/schema/state mutation. | Show item name, description and actual quantity; explicit empty state; preserve zero quantities; no fabricated items. Batch typecheck/build plus one integrated browser smoke. |
| C | Faction status panel — READY, no remote implementation commit | `feature/game-world-status-factions` / `9003dc784b3fa688629db21ba848ed57e48af7f3` | `apps/web/src/components/FactionStatusPanel.tsx`; `FactionStatusPanel.css` | Existing `WorldState.faction_states` / `faction_relations` and `world.world_bible.factions`; render actual names, influence, cohesion, resource levels and recorded relations only. Read-only. | Known/unknown/empty values handled without inference; faction IDs mapped uniquely; batch typecheck/build plus one integrated browser smoke. This is a verified, non-overlapping task that justifies a C continuation chat if required; no repeat of C's old surveys. |
| D | World clock — READY, no remote implementation commit | `feature/game-world-status-clock` / `9003dc784b3fa688629db21ba848ed57e48af7f3` | `apps/web/src/components/WorldClock.tsx`; `WorldClock.css` | Existing `WorldState.world_time`, optional `day_index`, `minute_of_day`; display only. No clock advancement, inference or save writes. | Valid time display and missing/invalid-time unknown state; batch typecheck/build plus one integrated browser smoke. |
| E | Player-visible event timeline — READY, no remote implementation commit | `feature/game-world-status-events` / `9003dc784b3fa688629db21ba848ed57e48af7f3` | `apps/web/src/components/WorldEventTimeline.tsx`; `WorldEventTimeline.css` | Use only the existing `projectPlayerVisibleEvents(world, worldState)` projection's `recent` rows/count. It already filters unique event IDs and requires `known_by_character_ids` to include the player. Do not read raw hidden events, NPC memories or infer knowledge. | Render only projected event summary/time/causes; hidden or ambiguous-ID events never appear; batch typecheck/build plus one integrated browser smoke. |

All four component paths above were confirmed absent from the exact main base and are non-overlapping with one another. No child PRs. B/C/D/E must not modify `App.tsx`, `App.css`, shared types, API, WorldState, persistence or another window's paths. A alone owns the later integration into #268 `apps/web/src/App.tsx` and the single batch-level browser smoke / typecheck / build. Do not describe any panel as implemented until its branch has a new exact commit. The four components are one player-visible feature batch, not four separate acceptances.

### U06 integration inputs — preserved; no wholesale stale-branch merge

- Current #268 is Open/Draft at `84e48e648f5160f6e70368da4d169cc23bb7ba83`, base main `9003dc784b3fa688629db21ba848ed57e48af7f3`.
- U06 Core #273 remains Open/Draft at `eea3d115a54538a354925ce44513a3a457413208`, base `0c2c26d223e77e4e2101b99f68a0b616f3a54bed`; exact Branch CI #47031401500 is SUCCESS 3/3. Candidate-level math review by C is recorded in the prior handoff; this is not module acceptance. E authored this candidate and is not eligible to review it.
- U06 Runtime #278 remains Open/Draft at `7ccf195c25adb34e865ad119bfd3ad330d962c35`, base `c5fec2e9ab649d2127d956e93702189b8be9b216`; exact Branch CI #47231945956 is SUCCESS 3/3. This SHA is A's exact two-file repair after the prior WorldState-equality BLOCK: the real StateTransitionService/F2 consumer now compares the complete serialized WorldState against a deep-copied expected state with only the ordinary outer turn_index increment. It makes no checkpoint persistence claim. C's earlier CONCUR applies to `f923c95...`, not automatically to this new delta.
- #273 and #278 are substantially divergent from current #268; do not merge either branch wholesale. U06's actual checkpoint/commit helper branch remains C-owned at `feature/ure2-u06-persist-a`, HEAD `bab93d15174f5b3f3e6c69d7bc252c68ac1f3620`, and BLOCKED pending actual core/runtime integration. Do not touch its four exclusive helper/test paths or imply persistent game/save consumer support before the F3 WorldState/append_turn integration exists.
- N01 #294 remains frozen at `4cd782934ac7a8e9a7d11d586fa3d8ebd0b91860`; exact Branch #47163961745 and PR-event #47163971413 are SUCCESS 3/3. Its prior B implementation timebox is exhausted; do not restart it under a new window. N02 Resource candidate `5079e567ad64af4092a014da3fa1a0bc08ff5ca1` remains a preserved candidate; integration stays A-owned and must not be confused with N02 Entity, which is NOT READY. No N01/N02 re-audit or child rework is assigned here.

### Next integration order

A first completes the current U06 source-to-consumer feasibility work using the frozen Core/Runtime candidates and C-owned PERSIST-A boundary; only exact, compatible files may be selectively integrated. The actual save consumer requires F3 to persist the checkpoint through the existing WorldState/session append transaction and preserve old-save defaults. If this cannot be completed within its own cumulative two-hour feature clock, retain the working core/runtime slice, mark the durable consumer PARTIAL, and move on; do not invent an alternate storage channel. In parallel, B/C/D/E deliver the four HUD components under the original 07:54–09:54 timebox. A integrates them once as a single coherent UI batch. One necessary batch-level CI and one non-author review only; no micro-PRs or repeated unchanged-SHA checks.


### Live owner supersession for the 08:03 dispatch

This live dispatch supersedes older window allocations below wherever they conflict:
- B's expired N01 implementation / compatibility task is released; B now owns only the InventoryPanel paths above. Do not restart N01 or repeat its compatibility scan.
- C's older U06 review-only allocation and any old Ready survey are superseded by the FactionStatusPanel task above. C retains, but must not edit, the four PERSIST-A helper paths on `bab93d15174f5b3f3e6c69d7bc252c68ac1f3620`; they remain BLOCKED pending A's future dependency integration. A will request one non-author U06 batch review only after Core/Runtime/F3 integration is complete. The exact FactionStatusPanel branch is the verified task that justifies a C continuation chat if needed.
- D's old N07 scan / U06-core-review allocation is released; D now owns only the WorldClock paths above. No repeat N07 or U06 math review in this dispatch.
- E's prior WAIT state is superseded by the WorldEventTimeline task above. E authored #273 core and is not assigned to review it.
- Candidate-level U06 math/runtime CONCURs already recorded remain historical evidence on their exact old SHAs; they are not formal GitHub approvals or module acceptance. The newer #278 repair SHA `7ccf195...` remains exact green candidate evidence only.
- The old U05 ownership rows are all superseded by the permanent stop above. No window may resume any U05 path.


## 2026-12-04 08:14 +08 — U06 Core/Runtime selective integration (PARTIAL)

Feature ID: `U06-CORE-RUNTIME-SAVED-CONSUMER-01`. First implementation/integration work: 08:14 +08. Hard stop: 10:14 +08. No reset across windows/branches/PRs. At 60 minutes inspect runnable slice; at 90 minutes converge; at 120 minutes preserve current slice and mark any missing durable consumer PARTIAL / ABANDONED_REMAINDER.

A is selectively integrating the exact eight new U06 Core/Runtime candidate paths from #278 HEAD `7ccf195c25adb34e865ad119bfd3ad330d962c35` onto #268 base `8c29ab2026fa1aaf21714d7e144c856bb72cfa2b`. All eight paths were absent at the #268 base; exact candidate files are copied unchanged. No existing shared production file, schema, database, session repository, F3 transaction, C PERSIST-A helper path, U05 path, or another window's HUD path is modified. This is selective file integration, not a merge of stale/diverged child branches.

Integrated candidate paths:
- `apps/api/app/services/ure_progress.py`
- `apps/api/app/services/ure_progress_conditions.py`
- `apps/api/app/services/ure_progress_runtime.py`
- `apps/api/tests/test_ure_progress.py`
- `apps/api/tests/test_ure_progress_conditions.py`
- `apps/api/tests/test_ure_progress_runtime.py`
- `docs/URE_2_U06_EXECUTION.md`
- `docs/URE_2_U06_RUNTIME_ADAPTER.md`

Source #278 Branch CI #47231945956 and #273 Branch CI #47031401500 are SUCCESS 3/3. Candidate-level review evidence remains candidate-level only. The final complete-WorldState repair at #278 `7ccf195...` is included unchanged. The new #268 integrated-tree CI is the first validation against the current integrated tree; child CI is not integrated-tree evidence.

**Not yet implemented / not claimed:** no U06 F3 checkpoint field, durable checkpoint save/reload, session append/restore, atomic progress settlement, real game action route, or multi-turn player consumer. C's PERSIST-A helper branch `bab93d15174f5b3f3e6c69d7bc252c68ac1f3620` remains preserved and frozen; do not modify its four helper/test files. The next A-owned task is to wire the actual F3 consumer through existing WorldState/session persistence without an alternate storage channel or weakening old-save compatibility. If this cannot be completed before 10:14 +08, keep this core/runtime slice and report the durable consumer PARTIAL; do not extend this clock.


## 2026-12-04 08:22 +08 — Inventory handoff received; D/E resumed

This update supersedes the earlier 08:03 statement that no HUD implementation commit was visible. B has now delivered a real remote implementation:
- Branch: `feature/game-world-status-inventory`
- Exact head: `2e97492608033f70d5722280281fdbdd58e35822`
- Parent/base: main `9003dc784b3fa688629db21ba848ed57e48af7f3`; compare is exactly 1 ahead / 0 behind.
- Exact changed files: only new `apps/web/src/components/InventoryPanel.tsx` and `InventoryPanel.css`.
- Commit: `feat(web): add read-only inventory panel`.
This is a completed component implementation handoff, not an integrated UI feature or batch acceptance. A will selectively bring the two exact files into #268 and wire them through the single A-owned `apps/web/src/App.tsx` integration when the coherent HUD batch is ready. B does not need a separate PR or full CI. No App/shared-type/API/persistence changes are authorized for B.

D and E confirmed they changed no local files and pushed no local content. Their prior pause is lifted. Continue only the original GitHub-only task, on the already-existing branches, preserving any draft and the original cumulative deadline **09:54 +08** (not reset):
- D resumes `feature/game-world-status-clock`, exact base/head `9003dc784b3fa688629db21ba848ed57e48af7f3`; sole paths `apps/web/src/components/WorldClock.tsx`, `WorldClock.css`; read-only consumer `WorldState.world_time/day_index/minute_of_day`; no time advancement or persistence.
- E resumes `feature/game-world-status-events`, exact base/head `9003dc784b3fa688629db21ba848ed57e48af7f3`; sole paths `apps/web/src/components/WorldEventTimeline.tsx`, `WorldEventTimeline.css`; consume only `projectPlayerVisibleEvents(world, worldState)` projection; no hidden raw events or inferred knowledge.
No local clone/worktree/shell/filesystem work. Before a first write, report the exact current remote branch head and whether any preserved remote draft exists; then commit only the two assigned files to that existing branch. Do not create child PRs or trigger individual full CI. A owns final App.tsx composition and the single meaningful HUD batch validation.

U05 remains permanently ABANDONED / PARTIALLY RETAINED; do not touch any U05 implementation, tests, branches, PRs or review.


## 2026-12-04 HUD partial integration — B/C/E mounted, D remains independent

A refreshed all component branches and #268 before integration. Exact source refs:
- B Inventory: `2e97492608033f70d5722280281fdbdd58e35822`, +1/0 vs main; only InventoryPanel.tsx/css.
- C Factions: `540c75c7272da589733868f9f57f082b531e9d58`, +3/0 vs main; only FactionStatusPanel.tsx/css.
- E Events: `61b725de9beeee3f558a242c1362568dd74ce0c8`, +2/0 vs main; only WorldEventTimeline.tsx/css.
- D Clock: `3694134f24127d2b76683c0002c4232250e3c4d3`, +1/0 vs main; only WorldClock.tsx/css. D continues independently; A has not copied or modified D's files.

A selectively integrated the exact six B/C/E component files and mounted them in the A-owned `apps/web/src/App.tsx`. New integration commits:
- `265c802b1faa42a29dde07ffc8f903fec24a89de` — six component files + initial App wiring.
- `e78d18b01044beea14b9067cfea93d7f4dc12128` — mount FactionStatusPanel independently of the conditional legacy board and add temporary clock wiring.
- `f89ff65e8c4eedfb61de456f9f9c6219a80ef07d` — remove the premature WorldClock import/mount until D delivers; keep the existing world-time text display. This ensures the current #268 tree does not import a component that has not yet been integrated.

Current #268 HEAD: `f89ff65e8c4eedfb61de456f9f9c6219a80ef07d`. Exact changed files relative to prior #268 HEAD `c503a2f...` are the six B/C/E component files and A-owned `apps/web/src/App.tsx`; no other window files were touched. The B/C/E source candidates were not individually typechecked/built; C/E source-level checks only. No unified HUD typecheck/build/browser smoke has run yet. Wait for D's component, then selectively add D's two files and mount WorldClock, and perform one unified HUD batch typecheck/build/browser smoke. Do not create child PRs or run separate full CI for B/C/E.

B's earlier interrupted generation local-workspace access remains UNKNOWN; only the B handoff's no-local-write/no-local-push statement is established. Do not state stronger cleanliness claims.

The previous #268 SHA `c503a2f...` CI #47235753893 was IN_PROGRESS when last observed; it is a stale predecessor run and cannot validate the new integration. Refresh only the new integrated batch's automatically triggered CI when appropriate; do not rerun unchanged SHAs.

U05 remains permanently ABANDONED / PARTIALLY RETAINED; no U05 work.


## 2026-12-04 — GAME-WORLD-STATUS-HUD-01 complete component integration (awaiting batch validation)

All four source component handoffs have been verified on their exact branches, and the complete component set is now selectively integrated into #268:
- B Inventory source `2e97492608033f70d5722280281fdbdd58e35822` (+1 vs main): `InventoryPanel.tsx/css`.
- C Faction source `540c75c7272da589733868f9f57f082b531e9d58` (+3): `FactionStatusPanel.tsx/css`.
- E Events source `61b725de9beeee3f558a242c1362568dd74ce0c8` (+2): `WorldEventTimeline.tsx/css`.
- D Clock source `3694134f24127d2b76683c0002c4232250e3c4d3` (+1): `WorldClock.tsx/css`.

A integrated these eight exact component/style files and composed all four into the A-owned `apps/web/src/App.tsx`. The panels consume only existing WorldState and the existing player-visible event projection. The old simple inline inventory, event timeline and faction summary were replaced by the components; the old world-time string was replaced by WorldClock. No API/schema/database/save code or other window paths were modified. The integration commits are:
- `265c802b1faa42a29dde07ffc8f903fec24a89de` — B/C/E components + App wiring.
- `e78d18b01044beea14b9067cfea93d7f4dc12128` — mount faction panel independently and temporary clock wiring.
- `f89ff65e8c4eedfb61de456f9f9c6219a80ef07d` — defer clock until D handoff.
- `da41fe5e9a6f270743fec63149b35706476fe363` — add D WorldClock and final App composition.

Current #268 head before this coordination pin: `da41fe5e9a6f270743fec63149b35706476fe363`; PR remains Open/Draft. The exact integration delta since #268 `c503a2f...` is ten paths: `App.tsx`, the eight component/style files, and this coordination document. The B/C/D/E child branches remain unchanged; A did not write their branches. No child PRs were created.

**Validation state:** no local tests or builds were run. On first lookup for final SHA `da41fe5...`, GitHub Actions returned no run for either push or pull_request, and combined commit status had no statuses. Therefore unified web typecheck, production build, browser smoke and CI are NOT YET VERIFIED. The existing CI workflow defines frontend steps `npm run typecheck`, `npm test`, `npm run test:review-page`, `npm run test:product-flow`, and `npm run build`; the latter two include browser-backed flows but are not yet evidence for this HUD until run on the final integrated SHA. Do not manually re-run a SHA. Refresh automatic CI status; if no automatic run appears, report the trigger/configuration blocker rather than claiming success.

B's interrupted old generation local-workspace access remains UNKNOWN; only its handoff's no-local-write/no-local-push statement is established. C and E delivered source candidates without unified typecheck/build/browser smoke. D's handoff confirms no local project files accessed/changed/pushed and only the two WorldClock files changed remotely. U05 remains permanently ABANDONED / PARTIALLY RETAINED and untouched.


### HUD batch frontend validation update — 2026-12-04

Correction to the prior "not yet verified" note: GitHub Actions PR-event run `#47237087308` was created for code SHA `da41fe5e9a6f270743fec63149b35706476fe363`. Its `Web typecheck and production build` job `144718848391` completed **SUCCESS**. The workflow job contains, in order, `npm run typecheck`, `npm test`, Playwright `npm run test:review-page`, Playwright `npm run test:product-flow`, and `npm run build`; a successful job means these frontend steps completed. This is the unified HUD typecheck/build/browser-backed smoke evidence for the exact integrated App/components code tree.

Current #268 HEAD at the time of this update is `30a3ccd4dc76622151053e6200f2af7d901ffc07`; the only difference from `da41fe5...` is the coordination-document update itself. No application source changed between those SHAs. Therefore the frontend job result applies to the current application source tree, while the exact current HEAD has not yet had its own new CI run attached. The same PR-event run's API and Windows jobs were still IN_PROGRESS at last observation; they are not needed to establish the frontend HUD typecheck/build/browser checks. Do not rerun the successful frontend job or claim whole-PR CI green. HUD is functionally integrated and frontend-validated; batch non-author review and formal acceptance remain pending. No merge.


## 2026-12-04 08:47 +08 — U06 saved progress consumer (A-owned, in progress)

Feature ID remains `U06-CORE-RUNTIME-SAVED-CONSUMER-01`; this is the same cumulative feature clock, **not a new or reset task**. Start remains 08:14 +08; hard stop remains 10:14 +08. At 08:47 +08 approximately 87 minutes remain. No extension is authorized.

User clarified that engine/runtime/persistence capabilities are features regardless of UI visibility. This task remains a bottom-layer gameplay feature; no HUD expansion is in scope.

Current integration base: #268 `51d8bfd061732eb270cf38acf70504e58101082d` (Open/Draft; main `9003dc784b3fa688629db21ba848ed57e48af7f3`). A is sole integration writer for the following exact paths on `feature/ure2-u01-math-core`:
- `apps/api/app/schemas.py` — additive, versioned WorldState checkpoint field.
- `apps/api/app/services/action_executor.py` — dispatch the supported saved Progress Work action through U06 only after canonical F2 validation; preserve non-saved legacy Work behavior.
- `apps/api/app/services/state_transition.py` — F3 independent recomputation/acceptance of the exact checkpoint + attribute candidate.
- `apps/api/app/services/ure_progress_saved_consumer.py` — NEW saved-state controller adapter.
- `apps/api/tests/test_ure_progress_saved_consumer.py` — NEW real saved-session/append/reload/resume tests.
- `apps/api/tests/test_state_engine.py` — only schema-version migration expectations/fixtures needed for the additive field.
- `apps/api/tests/test_database_migrations.py` — only current WorldState v15 migration/persistence expectations affected by the additive checkpoint field.
- `docs/URE_2_U06_EXECUTION.md` — exact integrated consumer contract and limits.
- this coordination record.

C's four PERSIST-A files remain C-authored and untouched. Source branch `feature/ure2-u06-persist-a` was refreshed at exact HEAD `bab93d15174f5b3f3e6c69d7bc252c68ac1f3620`, exactly four added paths versus its base `ceb82e3e5d97a3307753e61d5593af94f95d1656`; Branch CI #47141189584 is SUCCESS. A may selectively copy those exact four files unchanged into #268 as integration inputs; do not edit their contents or the source branch. Do not merge the stale child branch wholesale.

F3 persistence boundary: checkpoint data must live in a typed, versioned optional WorldState field and be committed in the same existing `append_turn` SQLite CAS transaction as attributes, time, history and turn count. No new DB table, sidecar file, runtime-metadata misuse, or second write path. Old saves must load as having no checkpoint; absence is not authority to resume an existing project. New progress starts only through an explicit, currently valid player Work action, then its checkpoint is persisted with the accepted turn. Resume reads the exact checkpoint from the saved WorldState. F3 must independently recompute the U06 candidate from the original trusted inputs before copying both attributes and checkpoint into the accepted state. Preserve ordinary Work-v1 behavior outside the supported saved U06 path and preserve production Work.

Required focused proof: positive first saved Progress Work commits output/resource deltas, elapsed minutes, checkpoint and session turn atomically; reload returns the exact checkpoint; second turn resumes without free idle progress; stale/replayed/foreign-scope/malformed checkpoint and false gate produce no checkpoint or balance/time write; concurrent/stale CAS leaves the prior saved revision intact; legacy save without the field remains loadable and is not silently initialized. Test via synthetic reviewed worlds and the existing saved session route/append transaction only; no real provider or real user save.

No other window currently owns these exact paths in the latest coordination/comment scan. No C helper path, U05 path, HUD path, or unrelated schema/API path may be edited. At the hard stop, preserve any working slice and mark the rest PARTIAL / ABANDONED_REMAINDER; do not reset the clock.


### 2026-12-04 09:10 +08 — U06 saved consumer implementation pin

A completed the first implementation slice under the existing feature clock (08:14–10:14 +08; no reset). Exact code SHA: `b1e5568da1ac0d47e02d5cd875376e2a6920ce40`; preceding implementation `652011d980a394cd7aa8340d132be7142ce1b7b3`, follow-up `e8a4ef2bae48a53795cfe24ed8f5bf603f388d8a`, and final code-only correction `b1e5568...` accepts the adapter's one trusted bounded `importance` parameter from the existing legacy player-rule converter.

The integrated implementation now:
- copies C's four PERSIST-A helper/test files unchanged from `bab93d15174f5b3f3e6c69d7bc252c68ac1f3620`;
- adds the WorldState v15 optional checkpoint field and rejects/strips same-named unknown checkpoint extras from v14 or older snapshots;
- routes saved-scope player Progress Work through U06 after canonical F2 `execute_action`, while ephemeral and non-progress/production Work remain on the existing path;
- makes F3 independently recompute the saved checkpoint candidate and copy it only when the checkpoint and canonical Work attributes/time agree;
- relies on the existing `append_turn` SQLite transaction/CAS to persist the checkpoint with the same accepted turn, time and resource changes; no schema/table/API sidecar or UI work.

The exact changed implementation paths are the seven A-owned paths registered above plus the four C-authored helper/test paths copied unchanged. No U05, HUD, main, or unrelated window paths changed. The new saved consumer test covers first saved commit, reload, second-turn resume, duplicate request rejection, non-zero legacy progress without a checkpoint, false conditions, and malformed checkpoint rejection. The schema test covers refusing to promote a v14 unknown checkpoint field.

**Validation status at 09:10 +08:** no local workspace was accessed and no local tests were run. GitHub Actions lookup for exact code SHA `b1e5568...` returned no run/checks. The only newest run visible was push run `#47240739362` for the older coordination SHA `b52eb3ae1e881dfcde49c2e43d02ef06371d37f8` (in progress); it is NOT evidence for this code. The earlier `51d8bfd...` CI success predates all U06 implementation and is irrelevant. Do not rerun an unchanged SHA or claim tests passed. Continue waiting for automatic CI on the current application tree; if no run appears, record the trigger blocker. At the 10:14 hard stop preserve working code and mark unverified/unfinished parts partial; do not extend the clock.

Known bounded scope: the current ObjectiveWorkSpec exposes no separate project stage plan, so this saved consumer binds one terminal milestone to the reviewed output maximum; uses the exact fixed Work-v1 rate with carry scale 1; and uses the reviewed rule's `minutes` as the available time ceiling because this route has no independent trusted actor/capacity/interruption scheduler inputs. It does not claim multi-stage authoring or a full independent capacity scheduler. Existing non-zero legacy progress without a checkpoint remains on Work-v1 and is not auto-migrated.


#### Ownership extension — schema migration regression

At 09:12 +08, A extends the same U06 feature's existing test-only ownership by one directly affected file: `apps/api/tests/test_database_migrations.py`. Current code SHA `2cc9f41143fd3bd7197d0405c33084b5320f4d10`; main remains `9003dc784b3fa688629db21ba848ed57e48af7f3`. This is required because that test explicitly asserts the current WorldState schema version after saved-session migrations. Only its current-version expectations are in scope; legacy input fixture versions remain unchanged. No other ownership or timebox change: original hard stop 10:14 +08.


### 2026-12-04 09:32 +08 — U06 direct migration-test ownership extension

A's exact-head API CI on d0f70f6d425432d0f836d54e6b282be37d82dc5d confirmed five setup errors in the existing apps/api/tests/test_f3_save_lifecycle.py::restored_v4 fixture: its post-restore assertion still expects WorldState schema v14, while the current v15 migration correctly returns v15. This is a directly affected compatibility expectation caused by U06's optional checkpoint schema version.

To unblock the same U06 batch's existing save-lifecycle regression gate without touching F3 production code, A extends the current feature's exclusive test-only ownership to exactly apps/api/tests/test_f3_save_lifecycle.py, limited to the one current-version expectation at line 118 (14 -> 15). No other fixture contents, test semantics, production paths, or other window files are authorized. No other active window owns this path in the current coordination map. Original U06 hard stop remains 10:14 +08; this is not a new feature or timebox.


### 2026-12-04 09:35 +08 — U06 runtime-metadata migration-test ownership extension

The exact Branch CI for U06 candidate 6735be144ffda491d5de80fa41d91d3753bd6cc0 passed the targeted save-lifecycle selector after the prior v15 expectation correction, then failed two assertions in apps/api/tests/test_runtime_metadata_persistence.py:
- line 77 expects the migrated current WorldState schema to remain v14 (actual v15);
- line 361 uses v15 as a future/invalid WorldState version (v15 is now current, so the future-version rejection fixture must use v16).

A extends exclusive test-only ownership to exactly apps/api/tests/test_runtime_metadata_persistence.py, limited to these two direct schema-version fixture corrections (14 -> 15; 15 -> 16). No runtime metadata production behavior or other tests are authorized. This is part of the same U06 schema-v15 compatibility regression, not a new task or timebox; hard stop remains 10:14 +08.


### 2026-12-04 09:41 +08 — U06 saved consumer handoff / exact CI status

Current U06 code/test candidate is 3535aa1f1c7528b0544123ada38afa7a137e499e on feature/ure2-u01-math-core; PR #268 remains Open/Draft, base main 9003dc784b3fa688629db21ba848ed57e48af7f3. No merge or main mutation.

Implementation delta in this batch:
- F2 routes only an explicitly selected, reviewed saved Progress Work through the U06 candidate while retaining canonical Work-v1 result checks and legacy non-zero progress fallback.
- F3 independently recomputes the same saved candidate; only an exact player-selected Progress Work action enters this adapter. Model-authored unrelated Progress Work proposals continue the prior path.
- A malformed/invalid U06 candidate or F3 candidate mismatch produces a rejected whole-turn outcome before append_turn, preventing fallback narrative/turn-count/time/state persistence. The new consumer regression test test_f3_mismatch_rejects_entire_saved_turn_without_append asserts HTTP 409 and unchanged WorldState, turn_count and history.
- PERSIST-A four helper/test files remain byte-identical to source branch feature/ure2-u06-persist-a (blob SHAs individually checked).

Migration regression evidence on exact code SHA:
- Branch CI #47245057222, PR-event CI #47245064914: Web and Windows jobs SUCCESS in both.
- API migration/save-lifecycle group (test_runtime_metadata_persistence.py, test_database_migrations.py, test_f3_save_lifecycle.py, test_backup_restore.py) completed 81 passed, 1 warning after the v15 expectation updates.
- API then failed in the later F7 retained-event/story-graph/story-thread/opportunity regression group: 404 failed, 219 passed. Failures include F7 graph/thread/opportunity expectations and one old schema-v14 assertion in test_story_graph.py; these files are not in the U06 write scope and are not modified here. Do not label the whole API suite green or attribute the whole F7 failure set to U06 without separate evidence.
- The workflow reaches the F7 group before its final full-suite command; because F7 fails, apps/api/tests/test_ure_progress_saved_consumer.py is not reached by this CI run. No local test execution was performed (Chat/GitHub only). Thus the new U06 consumer/F3 mismatch regression is present but not yet independently executed by CI. Do not claim it passed.
- No complete three-job CI gate, non-author U06 batch review, or U06 module/main acceptance. Keep PR Draft.

Original U06 timebox remains 08:14–10:14 +08. At 10:14 stop and mark the batch PARTIAL with unexecuted U06 consumer test and outstanding F7 CI failure; do not reset the clock. Next independent U07 Production remains NOT READY per E's prior read-only result: its single missing prerequisite is a frozen real F2/F3 production-consumer contract. Pass that exact handoff to A after U06 stop; do not rescan or invent an adapter.


### 2026-12-04 09:51 +08 — U06 timebox stop / PARTIAL

Stop U06-CORE-RUNTIME-SAVED-CONSUMER-01 without resetting its original 08:14–10:14 +08 timebox. Final code candidate SHA: c43129ee0b5a2daa837c00de7255fd9852772863. The last commit after this code SHA is documentation-only (this coordination update). PR #268 remains Open/Draft on main 9003dc784b3fa688629db21ba848ed57e48af7f3; do not merge.

Final bounded code result:
- F2 ActionExecutor now invokes the U06 saved Progress Work adapter only when the player explicitly selected the exact reviewed rule label. Model-authored unrelated Progress Work proposals retain the old path.
- F3 independently recomputes the U06 candidate under the same explicit-player gate. Invalid U06 candidate or F3 mismatch returns a rejected whole-turn outcome, so turn_coordinator raises TurnRejected before append_turn.
- Saved candidate/checkpoint remains part of the existing WorldState snapshot and append_turn SQLite CAS. First commit/reload/resume, duplicate request rejection, malformed checkpoint, false gate and legacy non-zero fallback test coverage exists in the current consumer/helper tests.
- Added real-route F3 mismatch regression asserting 409 and unchanged WorldState, turn_count and history.
- Direct schema-v15 compatibility test fixes: test_f3_save_lifecycle.py (one current-version assertion) and test_runtime_metadata_persistence.py (current v15 and future v16). Their ownership was explicitly registered above.
- Only the six paths changed after the task's initial 7d034fb base are action_executor.py, state_transition.py, test_f3_save_lifecycle.py, test_runtime_metadata_persistence.py, test_ure_progress_saved_consumer.py and this coordination document. No other window files, F5/F8 security code, U05 code, main, or local workspace touched.

Validation:
- Branch #47246301320 and PR-event #47246308011 on exact code SHA c43129e: Web SUCCESS, Windows SUCCESS, API FAILURE.
- API migration/save-lifecycle focused group: 81 passed, 1 warning.
- API F7 retained-event/story-graph/story-thread/opportunity group: 404 failed, 219 passed. Same failure family persists after the F2/F3 explicit-player gate. Main baseline CI #47231760056 is fully green, so the failure set is specific to the #268 integration tree; root cause is not proven to be U06. One story_graph test also retains a schema-v14 expectation, outside this U06 file ownership.
- The U06 consumer test file was not reached by these CI workflows because the earlier F7 test group fails before the final full-suite command. No local pytest was run. Therefore the new U06 consumer/F3 mismatch regression is unexecuted, not passed.
- No complete API CI gate, no non-author U06 batch review, no main acceptance. This batch is **PARTIAL / ABANDONED_REMAINDER**, not U06 complete.

Remaining abandoned work: obtain a permitted targeted execution of test_ure_progress_saved_consumer.py and complete one non-author U06 batch review after the API/F7 blocker is resolved. Do not expand into F7 files from this task. U05 remains permanently stopped.

Next candidate handoff only: U07 Production remains NOT READY. E's existing read-only result has one missing prerequisite: freeze the real F2/F3 production-consumer contract. Do not rescan or invent a substitute interface; return this blocker to A for the next scheduling decision.


### 2026-12-04 10:11 +08 — F7-SCHEMA15-OPENING-COMPAT-01 (B-owned, independent)

- **Status:** B has the sole implementation/write ownership. This is a separate F7 repair and does not reopen or extend U06.
- **Fixed base:** `11cc9463e502cf492faf60b755cee007948424cd` (the exact #268 HEAD at registration).
- **Independent branch:** `feature/f7-worldstate-schema-compat-b` (verified present remotely).
- **Exact implementation HEAD:** `3fa8468b81fecc8a20a11e51d930c85107c7ffa3`; compare against fixed base reports `ahead_by=1`, `behind_by=0`, with exactly one commit. B reports its parent as the fixed base `11cc9463e502cf492faf60de7255fd9852772863`.
- **Verified diff:** exactly two files: `apps/api/app/services/narrative_consistency.py` (+7/-1) and `apps/api/tests/test_director_opportunities.py` (+4/-1). No U06, main, U05, or other-window file is changed.
- **Exclusive write ownership:** B alone owns those two files for this task. This corrects the initial test-path estimate (`test_story_graph.py`) to the actual B diff (`test_director_opportunities.py`).
- **Timebox:** start 10:11 +08; hard stop 12:11 +08. No reset by branch/PR/Chat changes.
- **Objective:** replace the hard-coded schema-v14 equality in `reconcile_director_opening` with the current WorldState schema constant, preserving exact accepted-opening and turn-index checks. The targeted test now asserts the opportunity consumer starts from the current schema constant.
- **Automatic CI on exact SHA:** Branch run `#47251307803` is **in progress**. At last job refresh, API, Web and Windows jobs were still running; the F7 retained-event regression step was in progress. No PR-event run for this SHA was present at refresh. No same-SHA CI was manually rerun.
- **Validation gate:** wait for this exact Branch run and the automatically triggered PR-event run, each with API/Web/Windows green. No manual rerun of unchanged SHA; no full unrelated review or merge is implied by this registration.
- **Integration boundary:** B's branch remains independent of #268's U06 integration branch. After exact SHA and CI evidence are complete, hand to A for controlled integration; do not change #268 or main directly.

### 2026-12-04 10:11 +08 — U06 known residual risk (closed timebox; record only)

C's read-only incremental review of U06 code SHA `c43129ee0b5a2daa837c00de7255fd9852772863` against #268 documentation HEAD `11cc9463e502cf492faf60b755cee007948424cd` reports **STILL PRESENT**: on the first F2 ActionExecutor pass, a U06 saved Progress Work candidate that is blocked or raises during preparation can still reach the F3 blocked branch as an ordinary warning/continue path rather than a whole-Saved-Turn rejection. Consequently the Saved Turn may advance `turn_index`, reach `append_turn`, and consume `request_id` despite no valid progress settlement.

Evidence locations supplied by C:
- `action_executor.py:469–493`
- `state_transition.py:2272–2286, 1084–1092, 4245`
- `turn_coordinator.py:302–314`
- `main.py:680–703`

The missing proof is a Saved API first-F2 blocked/exception regression asserting whole-turn rejection and zero writes (including unchanged state/checkpoint, turn index, session history/turn_count and request-id consumption).

**Disposition:** retain this solely as a known U06 **PARTIAL / ABANDONED_REMAINDER** residual risk. U06's original timebox remains closed. Do not reopen, develop, patch, add tests, independently accept, or change its recorded code SHA `c43129ee0b5a2daa837c00de7255fd9852772863`. No production code is modified by this handoff. U05 remains permanently stopped.


### 2026-12-04 10:33–11:00 +08 — F7 CI classification, NPL2 N01 integration, and B next Ready slice

#### Exact PR #268 state at the code pin

- PR #268 remains **Open / Draft**, base main `9003dc784b3fa688629db21ba848ed57e48af7f3`.
- Exact code HEAD before this coordination-only update: `90ce3bc155b4e3a6c44485e1dc5244d0830d51b7`.
- No merge, no main mutation.

#### B's F7-SCHEMA15-OPENING-COMPAT-01 CI classification

- Unpatched #268 code head `425cec570e7216c13135da97416163ffa8a36148`: Branch #47251604869 and PR-event #47251610952 both API **404 failed / 219 passed**; Web and Windows succeeded.
- B candidate `3fa8468b81fecc8a20a11e51d930c85107c7ffa3` on `feature/f7-worldstate-schema-compat-b`: Branch #47251307803 API **292 failed / 331 passed**; Windows succeeded; Web was still in progress at last refresh.
- Thus the candidate API failure is a failure of the complete API workflow, not proof that B's patch necessarily introduced the failures. Relative to the unpatched #268 baseline, the candidate run had 112 more passing and 112 fewer failing tests. The remaining failures are not yet attributed. Do not rerun the unchanged SHA or merge the candidate.
- B's original branch, files, and 10:11–12:11 +08 timebox remain unchanged.

#### A-owned NPL2 N01 selective integration

**Feature ID:** `NPL2-N01-SELECTIVE-INTEGRATION-01`  
**Timebox:** first write 10:43 +08; hard stop 12:43 +08.  
**Branch:** `feature/ure2-u01-math-core`.

Integrated selectively from N01 candidate `4cd782934ac7a8e9a7d11d586fa3d8ebd0b91860`:
- `apps/api/app/services/external_pair.py`
- new `apps/api/app/services/npl_capability_registry.py`
- new `apps/api/tests/test_npl2_capability_registry.py`

A also made current-base compatibility changes:
- `apps/api/app/services/external_resource_grant.py`: use the current WorldState schema constant instead of hard-coded v14; distinguish exact V4 `ResourceDebitConfig` from its V5 `ComposableResourceDebitConfig` subclass so V5's reviewed URE allocation-gate path is not rejected as ordinary V4.
- `.github/workflows/ci.yml`: run the focused NPL2 N01 registry consumer regression before the F7 suite, so an earlier F7 failure cannot skip this independent module proof.

Exact code SHA `90ce3bc155b4e3a6c44485e1dc5244d0830d51b7`:
- Branch runs #47255427039 and #47255486208 and PR-event #47255431718 all show API failure, Web success, Windows success.
- The focused `pytest -q tests/test_npl2_capability_registry.py` step passed: **5 passed, 1 warning** in each API run.
- The subsequent F7 retained-event suite failed: **342 failed / 281 passed**. Exact failing consumers include story graph, story threads, opportunity opening presentation, external composer, and multi-NPC. Therefore N01 has focused current-tree execution evidence, but #268 is not an all-green API candidate or accepted module; keep PR Draft.

#### B's next independent Ready implementation

**Feature ID:** `F7-SCHEMA15-GRAPH-THREADS-COMPAT-01`  
**Branch:** `feature/f7-schema15-graph-threads-b`  
**Exact Base:** `90ce3bc155b4e3a6c44485e1dc5244d0830d51b7`  
**Start / hard stop:** 10:57–12:57 +08.

B's sole write ownership is exactly:
- `apps/api/app/services/story_graph.py`
- `apps/api/app/services/story_threads.py`
- `apps/api/tests/test_story_graph.py`
- `apps/api/tests/test_story_threads.py`

Ready evidence on the exact base:
- `story_graph.py:211` caps supported WorldState at v14; lines 225 and 328 enable goal/plan/task and anchor projections only for schemas {13,14}.
- `story_threads.py:68,251` rejects graph schemas outside {13,14}; line 375 returns no persistent thread context unless state schema is exactly 14.
- The exact #268 API run fails in these real consumers: e.g. `test_story_graph.py::test_actual_accepted_goal_plan_task_links_not_historical_receipts`, `test_graph_caps_and_deterministic_record_ties`, `test_old_schema_is_event_only_until_existing_migration_and_future_is_empty`, plus multiple `test_story_threads.py` lifecycle, persistence and prompt-consumer cases. Migration now correctly returns schema 15, while these F7 readers still treat 15 as unsupported.

Required behavior: process current schema 15 across graph construction, accepted goal/plan/task projection, thread summaries and persistent thread context; preserve legacy 13/14; reject future schema 16. Use `CURRENT_WORLD_STATE_SCHEMA_VERSION`; do not change `STORY_THREAD_SCHEMA_VERSION=14`, invent global endings, alter F3 authority, or widen into unrelated lifecycle behavior.

This branch has no code commits at registration and is independent of B's opening-candidate files and A's NPL2 integration files. No new PR or merge. The earlier N04-O1 read-only assignment was cancelled and must not be performed; this is the sole new B assignment.

U05 remains permanently stopped. U06 remains **PARTIAL / ABANDONED_REMAINDER** at its original recorded SHA and is not reopened.
