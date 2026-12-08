# NPL2-N03 — Social and information actor-evidence consumer

**State (2026-12-05): FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED.**
Branch `feature/npl2-n03-social-information-20261205`; accepted N02 base `7cc7b62cb7e4896a93bbf986ea7545d186e74a91`.
**Production and targeted-test checkpoint:** `970a08c77f40ccfe3a5da4a68f3c157781508638`.
The handoff document and project status commits follow this checkpoint. Run the **exact final branch HEAD** in a detached Windows worktree, not a moving ref.
No project pytest or Windows run was performed in the developer chat. No GitHub Actions.

## N02 acceptance prerequisite (user-provided independent Windows evidence)

- First complete finite N02 acceptance at `569e592278c36540a6c21bb9b26fe626e80d0298`: N02 62, affected history 337, affected review/compiler 144 tests passed; Web typecheck, real-browser product-flow and isolated Windows saved/backup/retry/shutdown passed. Saved injected SQLite append failure rolled back whole turn; same request retry worked, repeat 409.
- Only three authorization-coverage gaps, not failures, were remedied at `7cc7b62cb7e4896a93bbf986ea7545d186e74a91`: targeted 6 passed in 4.79s, affected files 61 passed in 4.71s. Diff from first accepted SHA modifies only 3 test files and 4 docs. Full backend run was manually stopped and **did not pass or fail**; migration specialist and other browser suites not run. N02 **LOCAL_ACCEPTED within finite documented scope**; no main merge or full backend assertion.

## Actual N03 v1 implementation

Eight-capability-family catalog remains 25 total named operations. N03 enables exactly the **three social and three information** operations under `reviewed_system` plus the new typed `social_information` parameter. This is a consequence executor of independent F6/F3 **already accepted actor choices**, NOT a director ability to change a person's beliefs, loyalty or secret knowledge on request.

A `WorldBible.entities` definition of kind `npl_social_info`, owning one strict `eden_npl_social_information` v1 configuration with source/action IDs, actor and recipient identities, optional subject/organization/independent consent, and provenance, is mandatory. Maximum 8 definitions, unique source IDs, stable configuration digest and operation-family match. Models cannot author a new N03 entitlement; the compiler drops their entire unsolicited definition and manual review verifies both source and people. Any actor choice/source may bind at most one effect.

- `social.relationship_change`: only a one-point familiarity increase on the **initiating** NPC's `NPCRelationshipRecord`, after a real accepted co-present `npc_interaction`. Does not modify target's feelings, trust, love, loyalty or coerce a response.
- `social.membership_change`: only an approved member admission with separate accepted character consent and actual group approval. Writes existing `FactionStateRecord.member_character_ids` in the detached state, not WorldBible identity. Disallow duplicates, overflow and unknown factions.
- `social.authority_change`: finite delegation to an actual member, with independent actor consent + accepted faction authorization. A nonmember cannot receive office. Existing group F2 role validation consumes the **two accepted membership and office receipts** and current durable member roster; pruned/missing receipts fail closed for new representative actions.
- `information.introduce`: records an **unverified claim/rumor**, only known to initiating actor. No automatic conversion to a world fact.
- `information.reveal` and `information.transmit`: require a distinct retained subject event already known to sender and a source-bound actor-owned interaction. New accepted occurrence is known only to sender and one recipient; its accepted causal link includes the subject event. The original hidden event's known-by list remains unchanged. Actual F6 `actor_known_events` / `plan_trigger_matches` now observe scoped receipts.
- F2 creates a detached candidate via typed `ActionExecutor` and shared preconditions; F3 independently reproduces the exact candidate, source, receipt, event, rights and chronology before accepting. No new clock, scheduler, schema, SQL table or write path. `turn_coordinator` collects already-accepted F6 actions and stages at most eight N03 effects in the existing Saved Turn SQLite transaction. Exact digest, reviewed operation, identity and receipt enforce replay refusal.
- `migrate_world_state` checks durable N03 record shape, configuration/source identity and any still-retained receipt without changing legacy version-17 snapshot defaults. Historical worlds without N03 components retain legacy behavior.

**Explicit finite-v1 limitations:** Does not enable arbitrary NPC psychology editing, forced group membership, unreviewed position changes, automatic global facts, rumor verification, new world actors, free-form model secrets, or generic membership expulsion/office revocation. These higher-impact variations need separately reviewed source/consent semantics and actual consumers, not implicit access through this v1 contract. At most eight one-shot reviewed definitions per world. Full NPL 2.0 stage N01–N15 not complete.

## Changed production/tests versus accepted N02 base

Production: `apps/api/app/domain/actions.py`,
`apps/api/app/services/{npl_social_information,npl_capability_registry,action_executor,action_preconditions,state_transition,turn_coordinator,world_compiler,world_review}.py`.

Tests: `apps/api/tests/{test_npl2_n03_social_information,test_npl2_capability_registry,test_world_review_lifecycle,test_compiler_source_evidence}.py`.

## OpenCode read-only local acceptance matrix — choose based on N03 risk

1. Fetch exact handoff HEAD, create a **fresh detached** worktree; preserve original project/older accepted worktrees. Fake/mock primary and temporary SQLite only. Verify `git rev-parse HEAD` and record both SHA and `git status --porcelain`.
2. N03 true capability and Saved/Ephemeral consumer:
```powershell
cd apps/api
python -m pytest -q tests/test_npl2_n03_social_information.py tests/test_npl2_capability_registry.py
```
3. Affected historical authority and review/compiled input paths (no full-suite rerun):
```powershell
python -m pytest -q tests/test_action_preconditions.py tests/test_group_operation_handler.py tests/test_world_review_lifecycle.py::test_n03_review_rejects_unreviewed_actor_authority_without_revision_write tests/test_compiler_source_evidence.py::test_n03_model_compilation_cannot_self_authorize_social_or_secret_access
```
4. One selective N02 backward-compatibility batch to guard the new shared F2/F3/migration/registry touch:
```powershell
python -m pytest -q tests/test_npl2_entity_lifecycle.py tests/test_npl2_n02_consumers.py tests/test_npl2_resource_capabilities.py
```
5. Confirm actual independence and exact rights: F6 source accepted vs wrong actor, F2/F3 candidate forgery, scoped rumor knowledge and recipient-trigger evidence, two independent group consent receipts, real faction roster plus representative permissions, fake model unauthorized config stripped, actual world-review 409 and revision unchanged, Saved SQLite failure whole-turn rollback, same request retry then 409. Record any unsupported or unreachable real F6 consent path instead of claiming complete autonomy.
6. `apps/web` was unchanged: Web `npm run typecheck` and `npm run test:product-flow` only if necessary to establish that the new API behavior does not break the player flow; otherwise mark untested with rationale. Windows isolated saved/start/backup smoke is warranted if the N03 Saved tests do not sufficiently exercise the existing process/backup path. **Do not run backend full pytest, U12 perf, all browser suites or GitHub Actions by default.** Broaden only on an actual detected cross-module risk or stage integration.
7. Return exact SHA, commands, logs, pass/fail/skip, elapsed, original worktree unchanged, any discovered gap and `PASS`/`NOT PASS`/`INCOMPLETE`. OpenCode must never fix code; developer chat owns every new SHA.

No real provider / real player save / live factual world is permitted. Important downstream repair included at this checkpoint: legacy F3 faction
normalization previously reset every member roster to static WorldBible
affiliations, and the faction-action facade rejected newly consented representatives
before reaching F2. N03 now carries reviewed durable membership through this
normalization, while group actor admission still requires the **two** legitimate
membership/office receipts. `test_dynamic_group_representative_permission_uses_two_accepted_roles`
now checks an actual following-turn `StateTransitionService.apply_with_outcome`
faction action and retained member roster. A pruned receipt can preserve old
membership while new delegation/action fails closed. F3 roster normalization
is a high-risk changed consumer, so include the following additional focused
historical group facade test if present:
```powershell
python -m pytest -q tests/test_group_facade_migration_audit.py tests/test_group_operation_handler.py
```
No independent N03 local pass has been reported at this point.

A passing selective matrix means local acceptance only for the **finite reviewed v1 capability** described above; it does not assert completion of every possible social or information scenario or NPL2 full stage.


## 2026-12-05 — targeted local acceptance repair

**Old candidate `d5cfbefdd859947c020c32197bb5171847dc5c3d`: NOT PASS.** User-forwarded preliminary Windows logs: first batch 176 passed / 1 failed / 3 errors; second batch 7 passed; third batch 49 passed. The missing offline fixture prevented both real Ephemeral/Saved parameter cases and the SQLite rollback case from executing. The dynamic group test failed the exact migration equality assertion at line 82. Full detailed local report not read by this chat.

**Repair checkpoint `376e26ddd2fe2632bf5bbcdd877ba0d757b3a106`, pending local recheck.** Static source diagnosis: the dynamic group test appends newcomer to legacy known_by_character_ids after constructing its events, leaving derived known_by_refs stale. migrate_world_state intentionally reprojects these references. Fix the synthetic fixture to compare the original stale state with an independently constructed exact expected canonical projection; assert the migration only repairs those derived refs, leaves faction/entity/relationship state intact, and is idempotent. Keep the existing exact post-settlement migration equality assertion, and additionally assert accepted delegation survives JSON save reload without migration and the reloaded snapshot can execute the real following-turn F3 faction action. Import the same isolated offline fixture used by earlier accepted API tests. No production code or authority standard changes in this repair. The exact failure diff was not supplied, so the source diagnosis remains subject to local execution.

**Required local recheck at final exact handoff HEAD**, in a separate detached Windows worktree, from apps/api:
```powershell
python -m pytest -vv --tb=long tests/test_npl2_n03_social_information.py::test_dynamic_group_representative_permission_uses_two_accepted_roles tests/test_npl2_n03_social_information.py::test_real_ephemeral_saved_apis_apply_only_accepted_actor_meeting tests/test_npl2_n03_social_information.py::test_real_n03_saved_turn_sqlite_injected_append_failure_is_atomic
python -m pytest -q tests/test_npl2_n03_social_information.py
```
The first command selects four test instances. Require all four and the complete changed test file to pass, no errors/skips masking a required consumer. If an assertion still fails, capture the complete traceback and exact state-field diff without changing tests or production code in OpenCode. Existing old-candidate pass counts outside the changed test file remain evidence for identical code; do not repeat unrelated batches or full backend pytest without a specific new risk. No GitHub Actions, real provider, real saves, or N04. **N03 remains NOT LOCAL_ACCEPTED.**

## 2026-12-05 — final bounded local disposition

**2026-12-05 NPL2-N03 LOCAL_ACCEPTED:** exact `f004cc5d22a19ec5fcac390dae1553bf4550e0cc`, user-forwarded OpenCode bounded PASS; original four failed/unexecuted instances all passed, changed file 19 passed/0 skipped, production tree unchanged vs d5cfbef, previous 7 and 49 passes retained. Migration only projected known_by_refs; authorized JSON reload/real F3 representative and dual APIs/SQLite rollback-retry-409 passed; original worktree unchanged. Full backend, historical schema upgrade, Web, real model and real saves not run. No main merge implied.

**2026-12-05 NPL2-N04:** serial branch `feature/npl2-n04-environment-task-20261205` directly inherits accepted N03, current code/test checkpoint `475a1e2963694b841fabd7615bf6fa01dd50f42c`. Actual reviewed finite environment/task v1 (six new operations plus existing F7 open), F2/F3, clock-scoped location/ordinary-rule eligibility, issuer closure, voluntary task offer and owner objective state, real API tests and persisted receipts. **FROZEN_LOCAL_ACCEPTANCE_CANDIDATE / NOT LOCAL_ACCEPTED**. Scope, limitations, changed files and selected Windows commands in `docs/NPL_2_N04_EXECUTION.md`. No test execution by development chat, no GitHub Actions, no default backend full or N05 pending disposition.

