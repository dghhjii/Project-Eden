# NPL2-N08 composition execution — finite stage implementation candidate (2026-12-06)

Status: **POST-REPORT FIX CANDIDATE / TARGETED LOCAL RECHECK PENDING**. The user-forwarded OpenCode log for exact SHA `31a64d34561dfe203f4151964aaecb13339e700d` reports N08 44 passed / 3 failed and the unchanged coordinator/API group 306 passed. The three failures were (a) nested Repeat N06 effect budget under-declared, (b) nested Saved/Ephemeral review stale child fingerprint after canonical world normalization, and (c) a no-op test incorrectly suppressing unrelated N04/N05 actor-derived effects. Test-only correction at `26cc8cf2a3410ffe5106ff91fb698aa801136a8e` addresses all three; it has **not** been run locally. No production source changed in this follow-up. Earlier 683 at b7627b6, 37 at d9c89c4, and 348 at 0a4ba7c are historical evidence only. No N09/N10 advancement.

## Baseline and continuation
- N07 tested SHA c80a3c55af95a3e1ba9c9aea369fe2835ced0023: finite LOCAL_ACCEPTED (220 unique local passes, 52+102+66, user-forwarded OpenCode final report work/eden-n07-recheck-c80a3c5.md). Documentation-only acceptance successor ddd219218cc35aae74d9a23709e5c9702414dc4f.
- Previous N08 incomplete checkpoint 0bccca3730c24c6c0cd8bd9426628f3e2d55f5e0, preserved in ancestry.
- Same serial feature branch feature/npl2-n08-composition-execution-20261206; final production/test checkpoint f44d031cd32a32002196bd8a1722cb39db942d12. Subsequent documentation-only commits record this handoff. No force-push, merge, Actions acceptance or real provider/save.

## Implemented applicable N08 contract
- Explicit reviewed V2 execution_mode=atomic_stage; legacy preview-only V2 and V5 semantics unchanged. Static exact capability/version/scope/audience binding, source ownership across active roots, pinned nested fingerprints, cycle/depth/effect/time horizon limits. Active nested roots cannot also claim independent ownership.
- Actual F2/F3 owner effects: system resource grant/debit, item lifecycle, actor-owned social/info, environment/task, constraint/scheduling and opportunity operations; mandatory V2/V3/V5 resource+opening pairs remain indivisible. Reuse existing owner proposal and receipt validation. No direct arbitrary attributes, forced actor action or new writer.
- Sequence: each next node uses the actual detached accepted result, not guessed outcomes. N07 root trigger admits once; descendant branch/stop predicates re-evaluate current state, nested roots admit independently. UNKNOWN cannot authorize a required branch.
- Parallel: all required legs probe the same pre-stage snapshot; conservative observed-write conflict rejection, disjoint append merging, actual F3 reexecution and exact candidate agreement. Optional unavailable/conflicting effects may be omitted but never defeat required legs or mandatory pairs. Sequence and nested late failure discard the entire detached group. Same-stage replay and bounded invocation visits.
- Branch and nested: reviewed graph edges only, actual current condition decisions, exact child fingerprint and inherited scope/audience. Explicit no-op/stop, unknown blocks. No generic VM.
- Delay and repeat: typed game-time due boundary and remaining iteration count, no artificial clock advance or prefix persistence; bounded single-stage repetition/stop behavior. System graphs may report a detached waiting boundary, but player entries requiring future continuation remain rejected. N09/N10 own the durable process/clock handoff. N08 is not an independent scheduler.
- **Player resource transfer**: compiler recognizes one explicit time-bearing player entry (root effect or first direct effect of root sequence), exact reviewed ordinary transfer rule, fixed distinct recipient character/faction, typed conserved resource. F8 options and resolution bind world/snapshot/scope/target and label the selection as a composition; semantic JEV/free text cannot select it. Existing normal transfer remains unchanged outside active programs. F2 candidate probe checks real preconditions and conservation. Shared F3 entry fence rejects standalone/model deltas for reserved transfers, and only receives the internal plan from the existing trusted structured-choice coordinator. Canonical primary F3 action performs the transfer, charges its ordinary action minutes once and yields exact RuleActionAcceptance; N08 rechecks the F2 balances, receipt, time, target and revision before consuming the subsequent graph on the accepted candidate. Required late failure rejects the entire turn before social/provider dispatch, including balances, clock and history. This is not a fabricated zero-time system transfer or permission inferred from an AST.
- Player composition can include real natural actor-owned consequences, conditional branches, parallel groups, nested graphs and a legal local director step subject to the existing single slot and no-intervention policy. A time-bearing player action is not an arbitrary parallel leg or later automatic action; existing F3 one-rule-action-per-turn architecture owns its interval. Subsequent required actor/director effects must be lawful on that actual stage. No new public mutation endpoint or persistent process state.
- Shared Saved/Ephemeral coordinator: reserve authored effects before independent legacy owner loops (N05 due/expiry preserved); no standalone leakage from blocked active groups. Existing Saved Turn SQLite transaction remains sole durable owner. Actual retained receipts remain exact until final acceptance; player-visible non-director summaries derived only from scoped accepted receipts. F7 director evidence and F8 final action eligibility remain owning consumers. Real providers not called by development.
- New test source: tests/test_npl2_n08_composition.py covers three or more real owner primitives, required and optional parallel/sequence, branch re-evaluation, UNKNOWN, nested fingerprint, replay and temporal boundary, real reviewed session creation, dual API, V5 pair, SQLite rollback/retry, explicit character/faction transfer, same-unit conservation, one action interval, actor consequences after numerical condition change, scoped narration, direct F3 and forged/model selection rejection, late failure, transfer+grant and no-intervention. Tests committed, not executed here.

## User-forwarded OpenCode final report — pre-fix SHA b7627b6

Exact tested SHA: `b7627b61feecd916b81e06bbb0fabcdb253bda59`. Five Windows local groups completed at that same SHA: N08 35, DSL/conditions 154, owner consumers 123, director/external pair 134, review/F8 Saved/Ephemeral 237; total **683 passed, 0 failed, 0 skipped**. This evidence belongs to the pre-correction SHA only.

Confirmed real behavior:
- F8 explicit structured selection, F2 precondition/conservation check, canonical F3 settlement and receipt, Saved/Ephemeral parity.
- Player transfer to both character and faction; exact balance conservation and 15-minute action interval.
- Forged/model-authored transfer rejection; required late failure does not leak state; SQLite injected failure rolls back and same-request retry succeeds; replay is rejected.
- Three actual owner primitive families and mandatory V5 pair are exercised.

Limitations and unproven assertions (retain; do not describe N08 as globally complete):
- For an ordinary non-player active composition with missing required evidence, the composition is not applied, but the API request completes normally and the game turn advances. This is not a whole-turn HTTP rejection. Reserved owner legs remain withheld; no partial composition effects are claimed.
- Delay direct execution returns only a waiting boundary with unchanged state/receipts. The pre-fix activity-plan gate prevented active Delay/Repeat graphs from entering the N08 activity path; the post-report patch below addresses only this finite entry gap.
- Cross-turn cursor persistence, due-time resume, and actual multi-turn Repeat execution remain N09/N10 work and were not verified by the report.
- A single-point mutation of the internal balance/clock third recheck and the internal parallel-merge conflict raise still left the 35 N08 tests passing; independent failure assertions for those exact internal guards are therefore not established. In contrast, mutations of the F3 entry fence and same-stage receipt fence were detected by existing tests.
- No real model/provider or real player save, frontend/browser, full backend suite, or 25-primitive-per-operation end-to-end matrix was run.

The 683 pre-fix passes remain historical evidence. The temporal activity-entry correction must pass the focused N08 file at the new exact branch HEAD before finite N08 LOCAL_ACCEPTED is recorded.

## Post-report N08 temporal activity-entry correction (2026-12-06)

The formal NPL2 §8 N08 exit row requires all six composition structures. The prior `_activation_plans` gate rejected every program with `max_wait_minutes > 0`, so typed Delay and multi-iteration Repeat could produce an internal detached waiting boundary in direct executor tests but could not enter the actual reviewed N08 activity-plan path. That was narrower than the finite N08 contract.

Correction at source/test SHA `056548275fe0dce83576f2456f2cf3bd916bebcd`:
- System-authorized, finite active programs may now enter N08 with Delay or Repeat and produce the existing typed `WaitBoundary`.
- N08 still runs the whole current-stage invocation detached. If a future continuation is reached, it returns `waiting` with the original state, zero receipts and no clock advance; any earlier speculative prefix is discarded. No pending process is persisted or resumed by N08.
- Player-owned transfer programs with any future temporal continuation remain rejected at activation. The existing F3 player action is one atomic time-bearing turn; exposing a transfer and then suspending it without the N09 durable handoff would either lose the continuation or commit a partial player action.
- New tests exercise Delay and Repeat through `activation_plans` + `execute_activated`, and preserve the player-temporal rejection. The minimum local recheck is the complete N08 test file (no default full suite or Actions).

N09 must persist the process identity and exact waiting cursor/boundary; N10 must own due-time revalidation and actual cross-turn resume/repeat. The N08 fix does not claim either capability.
 
## Post-report waiting-consumer correction — 2026-12-06

The 37-pass log at d9c89c4 establishes the executor activity-entry correction, not the real consumer. Source review showed the two shared coordinator branches previously discarded waiting results and CandidateTurn/API carried no boundary. User authorized the minimum real-consumer repair without waiting for the final report.

Production/test checkpoint `6afcc77d31ff6fc3fd53204c7156879a09ab5cda`:
- Both actual system attempt paths (natural and local director) retain a typed NplCompositionObservation in CandidateTurn. The explicitly accepted player composition is also reported. Only attempted roots appear; accepted, waiting, blocked and no_op are distinct. Waiting must carry a boundary and leave the input candidate state, receipts and director steps unchanged; otherwise reject the candidate. Existing reservation, accepted-effect and player-authority semantics are unchanged.
- Saved and Ephemeral return the same additive response-only `npl_composition_observations`. An ordinary turn can complete while an attempted composition waits; no speculative owner effect, resource debit, choice or time advance is published. Saved returns its observation only after successful append_turn. It is not added to WorldState, not stored as a process, and never authorizes resumption. No new request input or mutation API.
- A multi-iteration Repeat's detached trial is not a committed iteration: trial_iterations=1, committed_iterations=0, remaining_iterations=the original maximum (not maximum-1). Delay has all three counts zero. due_minute is provisional from the observed game clock, resumable=false; it is neither a durable deadline nor a valid child-entry token. Restart/revalidate the reviewed root until N09/N10 provide the actual continuation.
- Real reviewed-world Saved/Ephemeral tests now compare both response observations and stored snapshot, covering Delay, Repeat, blocked, no_op, and a real V5 debit/open pair preceding Delay (no debit/open/choice or accepted event leaks). Existing direct temporal assertions updated to retain the full iteration bound; prior player guards remain.
- No new execution evidence here. OpenCode final report for d9c89c4 remains pending; preserve its further findings. All original report limits remain, including internal mutation sensitivity, real provider/save, UI, full suite and per-primitive formal exit. N09 owns durable identity/cursor, N10 owns real due-time resume, not this response-only observation.

Minimum affected local matrix at exact final HEAD (from apps/api, isolated read-only OpenCode detached worktree):
```powershell
python -m pytest -q tests/test_npl2_n08_composition.py
python -m pytest -q tests/test_director_opportunities.py tests/test_npl_narrative_program.py tests/test_structured_actions.py tests/test_world_review_lifecycle.py
```
The second group covers the shared coordinator and API/structured/review consumer changes; no default full suite. Record collection/pass/fail/skip, exit, elapsed, actual dual API observations, no partial effects, exact SHA and remaining limitations. Prior counts are historical and must not be attributed to this candidate. Commits carry [skip ci] to avoid automatic push workflow; never use Actions for acceptance.

## Final OpenCode report at 0a4ba7c and minimum assurance closure (2026-12-06)

Exact OpenCode report `work/eden-n08-recheck-0a4ba7c.md`, tested SHA `0a4ba7c58007f0ce73bf93c7690a0aae278f03f0`: N08 42 + coordinator/API and existing consumers 306 = **348 passed, 0 failed, 0 skipped**. This is the only evidence count directly bound to that shared-coordinator/response-schema candidate; do not add the earlier 683 from b7627b6 or 37 from d9c89c4 to it.

Report findings and disposition:
1. Removing the coordinator's `waiting` result-state-equals-input guard left 42 tests green, including an added simulated leak. This does not prove a production fault: the real executor currently returns the original input state on wait, and the coordinator never adopts a waiting state. It does show the trust-boundary guard lacked a direct negative test. The current test successor adds a real Saved/Ephemeral coordinator test that injects a malformed waiting result with a mutated candidate, expects both API paths to reject (409), and proves no saved state/history/runtime metadata commit.
2. Nested wait identity was ambiguous. It is now explicit: outer `NplCompositionObservation.program_id` is the active root; `boundary.root_program_id` must match that root; `boundary.program_id` is the program that owns the wait node and may be a nested child; boundary fingerprint and node ID are local to that owning program. The response schema validates root identity. New direct Delay/Repeat nested tests and an actual Saved/Ephemeral nested Delay test assert this contract and reject mismatched root identity. The existing character/faction player-transfer dual-API test now asserts the accepted player-entry observation on both APIs, and the real dual-API no-op matrix now includes a Repeat-stop no-op.
3. Still not covered by this follow-up: every non-wait source of `no_op`, player-entry observations, and multiple simultaneous waiting roots/capacity. Other no-op origins and multiple simultaneous waiting-root capacity remain untested; the player-entry accepted observation is now covered for both character and faction transfer. No real provider/save, frontend, full backend, cross-turn resume, persisted process cursor or N10 scheduler.

Code/test checkpoint: `25defeb526119849398df55d13d0455a4e287a32`. Production files changed: `npl_composition_executor.py` (propagate root identity through nested invocation and boundary), `schemas.py` (root/owner distinction and consistency validator). Tests changed only in `test_npl2_n08_composition.py` (mutated-wait consumer rejection, nested Delay/Repeat identity, actual dual API nested wait and schema mismatch). This is a narrow assurance/schema contract closure, not a scheduler or persistence implementation.

Required new exact-SHA local matrix (from `apps/api`, read-only OpenCode detached worktree):
```powershell
python -m pytest -q tests/test_npl2_n08_composition.py
python -m pytest -q tests/test_director_opportunities.py tests/test_npl_narrative_program.py tests/test_structured_actions.py tests/test_world_review_lifecycle.py
```
The first file had 42 passes at the previous SHA and now adds five test instances (two nested Delay/Repeat cases, corrupted-wait consumer, actual nested Saved/Ephemeral case, and Repeat-stop no-op; expected collection 47; actual collection is authoritative). The second group had 306 passes at the previous SHA and must be rerun because the shared schema/executor changed. No other historical batch is automatically carried forward. Require 0 failed/skipped and exit 0 for both commands; inspect real Saved/Ephemeral parity, corrupted waiting rejection, unchanged saved snapshot, nested root/owner identity, and no partial effects. No default full backend, no Actions acceptance, no real credentials or saves.

## OpenCode recheck at 31a64d3 — three failures and test-only correction (2026-12-06)

User-forwarded exact-SHA evidence at `31a64d34561dfe203f4151964aaecb13339e700d`: N08 file 44 passed / 3 failed; coordinator/API group 306 passed. Do not count these three failures as production defects until their causes are distinguished.

1. **Nested Repeat budget — fixture defect, N06 guard is correct.** The child Repeat has `maximum=2` and one effect in its child, so N06 statically expands its maximum effects to 2. The child program budget was 1; the enclosing parent budget was also 1. The test helper now assigns effect budget 2 to both child and parent for Repeat, retaining 1 for Delay. No compiler budget, expansion cap or runtime guard was weakened.
2. **Nested Saved/Ephemeral review 409 — stale fixture dependency pin across canonicalization.** The test calculated the child fingerprint before the real manual review edit. `ReviewWorkspace.edit` validates the raw definition, then calls `world_compiler._normalize_world` (which canonicalizes `RulePackage` mechanics), then `normalize_reviewed_definitions` recompiles all N06 programs and checks nested dependency digests. A digest calculated against pre-normalized raw mechanics is stale after canonicalization, so the real review correctly rejects it. The fixture now applies the exact same world normalization before pinning the child fingerprint and asserts that the pin survives the subsequent normalization/recompile. No review validation or stale-digest guard was relaxed.
3. **Repeat-stop no-op — test expected a global turn no-op, not an N08 leak.** The root Repeat stop condition is already true, so N08 returns `no_op` without running its social child. Its activation plan reserves only that social capability. The separate accepted NPC actor events for N04 closure and N05 constraint are not owned by this N08 graph; the existing coordinator deliberately continues their independent F2/F3 consumers after N08. Thus `(False, True, True)` is the correct result: no N08 social effect, while the exact N04 and N05 receipts are caused by their respective independent actor events. The test now asserts those exact receipt IDs, target owners and causal source IDs. For waiting/blocked compositions that actually own the N04/N05 legs, their reservation and no-partial-effect assertions remain unchanged. No coordinator short-circuit was added.
4. **Scope of patch:** only `apps/api/tests/test_npl2_n08_composition.py` changed at code/test SHA `26cc8cf2a3410ffe5106ff91fb698aa801136a8e`; production code, N06 limits, review guards, coordinator ordering and effect semantics are unchanged. The branch has not been locally re-run at this SHA. The 306 coordinator/API passes at 31a remain evidence for unchanged production paths, not a new execution on this test-only successor.

Minimum selective Windows local recheck from `apps/api`, exact code/test SHA `26cc8cf2a3410ffe5106ff91fb698aa801136a8e`, in a read-only detached worktree:
```powershell
python -m pytest -q tests/test_npl2_n08_composition.py
python -m pytest -q tests/test_npl2_n06_typed_dsl.py tests/test_npl2_n07_conditions.py
```
Expected N08 collection is 47; report actual collection, passed/failed/skipped, exit codes and elapsed time. The first command must prove both nested Delay and Repeat direct execution, actual Saved/Ephemeral nested review, root/owner identity, and Repeat-stop no-op with no N08 social effect but exactly the independent N04/N05 causal receipts. The second command ensures the unchanged N06 budget and N07 stop-condition contracts remain intact. The previously passing 306 coordinator/API group need not be repeated because this patch changes only the N08 test file; do not claim its old count as a run on this new SHA. No full backend, no GitHub Actions, no real provider or real save. N09 remains blocked until this exact candidate passes.

## Explicit phase boundary and limitations
- N09 owns durable process identity, F7 linkage, execution cursor, lifecycle and restore. N10 owns actual game-time due scheduling, cross-turn delay/repeat/condition re-evaluation, resumption, cancellation and termination. N08 returns a detached waiting boundary without claiming an accepted partial prefix or persisted cursor. Do not count future-time execution as completed in N08.
- The existing single explicit player action/turn must be the entry to a player composition, not an automatically authorized later/parallel action. All subsequent effects retain their owning authority, not arbitrary player transfer permutations. Parallel conflict policy is conservative rejection, not unrestricted merge. Representative combinations do not establish every possible combination or all 25 per-operation end-to-end proofs (formal N15 scope).
- No full backend, frontend/browser, Windows end-to-end, real provider, real save, or cross-turn resume tests have been executed by this chat. No N08 LOCAL_ACCEPTED until actual local evidence confirms applicable requirements; any failure stays open. No full suite by default.

## OpenCode selective local acceptance matrix
Use isolated Windows detached worktree at the exact final branch HEAD supplied in the handoff. Confirm SHA and ancestry, original worktree unchanged. Use project's isolated test environment, fake/mock providers and temporary databases; never live credentials or real saves. From apps/api:

```powershell
# A: N08 actual composition, player authorization, clock/receipt and atomic rollback
python -m pytest -q tests/test_npl2_n08_composition.py
# B: compiler, conditions, existing V5 and prior narrative contract
python -m pytest -q tests/test_npl2_n06_typed_dsl.py tests/test_npl2_n07_conditions.py tests/test_npl_narrative_program.py
# C: affected actual N01–N05 owner consumers and F2 transfer
python -m pytest -q tests/test_npl2_entity_lifecycle.py tests/test_npl2_resource_capabilities.py tests/test_npl2_n03_social_information.py tests/test_npl2_n04_environment_task.py tests/test_npl2_n05_constraints_scheduling.py tests/test_rule_package_action_executor.py
# D: director slot and external-resource/mandatory pair
python -m pytest -q tests/test_director_opportunities.py tests/test_external_resource_grant.py tests/test_external_composer.py tests/test_npl_resource_debit.py
# E: actual review and F8 structured Saved/Ephemeral path
python -m pytest -q tests/test_world_review_lifecycle.py tests/test_structured_actions.py
```

Record exact SHA, commands, exit codes, counts and elapsed time, tracebacks on failure; distinguish real state changes from static tests, verify actual debit/credit + time, required-group rollback, no unauthorized/model entry or independent leakage, real review, visibility, dual API and SQL rollback/retry. Check that negative or targeted mutation evidence actually detects the affected behavior when appropriate. Do not edit or weaken tests in the verification worktree. Return limitations and all findings. No N09 start without N08 local acceptance. No Actions acceptance.
