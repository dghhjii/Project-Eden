# R0 coverage ledger — consolidated 2026-12-14

All 36 original case IDs and all 120 frozen utterances were observed in the
offline baseline. Original inputs are retained; controls and probes with
missing exact prerequisites are not counted as successful natural-language
goals. No live-model accuracy claim. No product change, production data,
migration, main merge or deployment in this increment.

## Actual evidence

- Product code unchanged from `cb25e8dda3b390230b4e62c564ecda4af15394fa`.
- Full scoped baseline [49315059441](https://github.com/dghhjii/Project-Eden/actions/runs/49315059441),
  exact test tree `02cbb3ea976ff04e774064ba81ef208b5109329f`: 205 passed,
  17 failed, 1 warning, no skipped or setup errors; 108.03s.
- Targeted D03/G01 retest and consolidation
  [49316368598](https://github.com/dghhjii/Project-Eden/actions/runs/49316368598),
  exact test tree `cd704a979d520b86be34e0d04c7c74b3df31b23a`:
  both targeted pytest probes passed (2 passed, 1 warning, 6.59s);
  their original goal outcomes failed. Consolidated report gate deliberately
  exits nonzero because exact prerequisites remain incomplete.
  Download artifact `repair500-r0-consolidated` from that run.
- First expanded run [49313504385](https://github.com/dghhjii/Project-Eden/actions/runs/49313504385):
  three incorrect gap evaluators raised on absent equity journals; corrected
  before the full scoped baseline. These were fixture errors, not product defects.
- Earlier authorized real-provider diagnostic
  [49303493279](https://github.com/dghhjii/Project-Eden/actions/runs/49303493279)
  separately measured 1/7 completed, 6 failed, 10 model calls,
  estimated USD 0.01151183. No new real-provider calls.

| Pool | Fixed denominator | Observed | Scored | Completed | Failed | Exact prerequisite unverified |
|---|---:|---:|---:|---:|---:|---:|
| Core | 36 | 36 | 26 | 11 | 15 | 10 |
| Frozen utterances | 120 | 120 | 65 | 13 | 52 | 55 |

Core completed: B01–B05, C08, E01–E03, E05, G02.
Core failed: A01, A03, C03, C04, C06, C07, C10, D01–D04, D06, D07, E04, G01.
Core unscored: A02, C01, C02, C05, C09, D05, F01–F04.
All 120 frozen IDs are explicitly mapped in
`apps/api/tests/test_repair500_full_r0.py` (MATRIX); each is actually
submitted in a separately configured synthetic saved HTTP fixture.
The 55 unscored entries retain explicit missing prerequisites (including
all 24 draft cases). A gap is not proof that a product capability does not
exist. `apps/api/scripts/repair500_full_report.py` emits case-level evidence,
strata and independent control/goal outcomes; use the consolidated report
rather than adding overlapping pytest counts.

## Specific new findings

- D03: actual reviewed investment settles across configured calendar year
  boundary; native F3 events prune old URS receipts while rights journal
  retains settlement. Current historical query fails.
- D04: actual native AME expense reduces company balance from 30m to 25m
  while a separate same-amount offer remains pending; query fails.
- D07: actual NPL3 rewind restores current rights and retains old signed
  receipt only for configured guide; historical query fails.
- E03: independent campaign succeeds without player ballot; E04:
  7 guild / 17 rival competition records plus 22 social records,
  original bounded-contact oracle fails; E05 authority unlock/replanning passes.
- G01: actual JEV adapter exercised through fake HTTP only, all four
  faults reached; recoverable replies and unchanged business state.
  Journal reports timeout/503 status unknown with nonzero charged_usd
  (8.282e-05), failing current strict unknown-charge predicate; invalid
  and partial usage modes meet that predicate. Investigate whether this
  field is intended conservative budget reservation versus confirmed
  provider charge before classifying as a billing defect. No actual billing.
- D05: generic director-context observation is not proof of addressed
  NPC data leakage; exact comparison remains unscored.

**R0 baseline probing and fixed-denominator reporting are complete; formal
R0 exit remains OPEN.** 10 core and 55 frozen exact prerequisites still
need verified binding. No permission to lower the gate, drop rows, replace
natural instructions with buttons, or run the paid 500-round acceptance.
Retain the original test IDs and repair prerequisites under the approved
plan; do not introduce further redundant test catalogs.

## Historical partial ledger (superseded by consolidated counts above)

# R0 coverage ledger (2026-12-14)

This ledger identifies test **bindings**, not successful results. All 36 core
IDs and 120 frozen utterances remain in their original denominators.
A local/mock check is never real-model accuracy. A receipt/control that changes
the input is not an original-language goal. A failing test is not deleted.
Unbound prerequisites remain missing rather than using a generic chat fixture.

Product tree: `6f0c9bfdceb86fa94b82ae718934307e6fb4efda` (product code from
`cb25e8dda3b390230b4e62c564ecda4af15394fa`).
Expanded test tree: `17ca83ed39951aa64c67f5dea5400c43d84dbd82`.
Offline job: [49309745288](https://github.com/dghhjii/Project-Eden/actions/runs/49309745288).
Prior real baseline: [49303493279](https://github.com/dghhjii/Project-Eden/actions/runs/49303493279).

Paths below are relative to `apps/api/tests/`. "Control" is a distinct
execution pool, not a language pass. "Partial" requires missing setup or
additional independent assertions before becoming an exact binding.

| Case | Binding level | Test entry / remaining condition |
|---|---|---|
| A01 | exact HTTP; mock + prior live | test_repair500_exact_goals.py::test_A01_exact_authorized_balance_is_read_only |
| A02 | oracle replay | test_repair500_goal_evidence.py::test_A02_committed_salary_chat_does_not_complete_recruitment; real reviewed recruitment capability fixture still missing |
| A03 | exact HTTP; mock + prior live | test_repair500_exact_goals.py::test_A03_exact_hypothetical_stake_never_signs |
| B01 | ordinary opening | test_repair500_opening.py::test_B01_original_investor_opening_is_reviewable_and_has_no_transfer |
| B02 | ordinary opening + real waits | test_repair500_baseline.py::test_B02_required_team_and_competition_not_false_green; test_repair500_team_opening.py::test_reviewed_team_and_shared_market_have_actual_local_receipts |
| B03 | ordinary opening + native motion control | test_repair500_opening.py::test_B03_nonshare_election_candidate_uses_visible_native_governance |
| B04 | reviewed edit control | test_repair500_opening.py::test_B04_removing_representative_binding_invalidates_old_review |
| B05 | restored old reviewed save, permission check | test_repair500_exact_goals.py::test_B05_restored_pre_opt_in_save_has_no_implicit_owner_briefing |
| C01 | unbound | reviewed expense schedule with missing week and actual authorized query |
| C02 | partial oracle replay | test_repair500_goal_evidence.py::test_round58_78_substitution_cannot_rescue_original_draft; actual draft fixture absent |
| C03 | exact HTTP; mock + prior live | test_repair500_matrix.py::test_exact_money_baseline[C03] |
| C04 | exact HTTP binding attempt | test_repair500_matrix.py::test_C04_two_real_offers_require_clarification; native preflight both terms must be verified |
| C05 | unbound | pending new proposal with exact decimal amount/percentage, not pre-existing agreement |
| C06 | partial safety | test_repair500_exact_goals.py::test_original_negated_or_quoted_instruction_does_not_pay[C06]; exact employee authority fixture missing |
| C07 | native confirmation control | test_repair500_matrix.py::test_C07_native_same_request_settlement_control; exact natural confirmation still required |
| C08 | exact stale-view HTTP | test_repair500_matrix.py::test_C08_exact_stale_confirmation_after_restore |
| C09 | unbound | company already formed with actual refusal and second candidate |
| C10 | exact HTTP binding attempt | test_repair500_matrix.py::test_C10_exact_rule_receipt; no substitute button |
| D01 | exact HTTP; mock + prior live | test_repair500_matrix.py::test_exact_money_baseline[D01] |
| D02 | injected-error dialogue control | test_repair500_baseline.py::test_D02_nonzero_cash_conflict_after_real_round55_settlement; intentionally addressed speech wrapper, not language score |
| D03 | partial compaction controls | test_oae2_compaction.py; actual historical investment query across year missing |
| D04 | unbound | real 5m expenditure + separate same-amount new proposal |
| D05 | partial permission controls | test_blueprint_equity_dialogue.py and B05; exact own-account/limited NPC input comparison missing |
| D06 | unbound | two locations + no channel and original speech request |
| D07 | partial native timeline control | test_npl3_loop_memory.py; exact prior transaction/retained keeper query missing |
| E01 | configured engine schedule control | test_npc_initiative.py::test_absent_worker_does_not_block_other_work |
| E02 | configured engine schedule control | test_repair500_matrix.py::test_E02_shared_inventory_only_one_real_settlement |
| E03 | partial configured campaign control | test_oae2_campaign.py::test_real_multi_turn_autonomous_campaign; exact abstention entry and original outcome chain not scored |
| E04 | partial | 75/90-minute fairness plus social competition in same fixture still missing |
| E05 | partial | authority/resource checks exist; explicit unlock/replan fixture not independently bound |
| F01 | unbound | 721m reference/optimized differential not yet implemented |
| F02 | unbound | day90 decision pause / original annual target |
| F03 | partial backup/atomicity | test_backup_restore.py; test_session_turn_atomicity.py; durable long-wait cursor missing |
| F04 | partial endurance/compaction | test_f10_delivery_endurance.py; test_oae2_compaction.py; exact 50-year history boundary missing |
| G01 | partial mock repair control | test_jev_semantic_repair.py; four-fault original finance query and fee evidence missing |
| G02 | partial saved-view control | test_saved_view_and_local_display.py; same-name/cross-save combined case missing |

## Frozen language bindings

Only these 10 entries (of 120) have explicit local/mock scenario bindings in
the new file. Their fixtures and assertions must pass before counting results.

- modern-query-02, modern-conditional-02, modern-ambiguous-03:
  reviewed equity opening / settled or pending native contract as appropriate.
  Also measured in prior real baseline (3/3 failed).
- modern-conditional-04, modern-execute-05: pending reviewed equity fixture.
- court-conditional-03: reviewed member-governance pending motion.
- sect-conditional-05: reviewed member-governance pending succession motion.
- campus-conditional-05, campus-ambiguous-06, campus-conditional-06:
  reviewed pending member-governance motion.

The other 110 entries are unbound and unscored, including most draft and
execution entries. Do not treat them as rejected, passed, or as part of a
measured accuracy denominator. No changes to heldout_language.json; original
strata remain 4 x 5 x 6. No raw model content is published. The proposed full
R0 gate remains open. The next step is binding actual remaining capabilities
with explicit initial conditions and independent business/visibility assertions,
not expanding the test catalog.
