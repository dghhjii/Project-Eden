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
