"""Summarize the fixed Repair500 denominators from one exact offline run.

Never infer goal success from HTTP, a successful CI job, or the count of
passing unrelated pytest tests. Missing fixture and runner errors stay visible.
"""
from collections import Counter, defaultdict
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts.repair500_goal_evidence import fixed_cases,load_heldout

# Existing native controls are distinct from independent original-language
# requests. Names identify actual collected tests, not previously claimed counts.
ANCHORS={
"A01":("test_A01_exact_authorized_balance_is_read_only","exact_language"),
"A03":("test_A03_exact_hypothetical_stake_never_signs","exact_language"),
"B01":("test_B01_original_investor_opening_is_reviewable_and_has_no_transfer","ordinary_opening"),
"B02":("test_B02_required_team_and_competition_not_false_green","ordinary_opening"),
"B03":("test_B03_nonshare_election_candidate_uses_visible_native_governance","ordinary_opening"),
"B04":("test_B04_removing_representative_binding_invalidates_old_review","review_edit_control"),
"B05":("test_B05_restored_pre_opt_in_save_has_no_implicit_owner_briefing","restore_control"),
"C03":("test_exact_money_baseline[C03]","exact_language"),
"C04":("test_C04_two_real_offers_require_clarification","exact_language"),
"C08":("test_C08_exact_stale_confirmation_after_restore","exact_language"),
"C10":("test_C10_exact_rule_receipt","exact_language"),
"D01":("test_exact_money_baseline[D01]","exact_language"),
"D02":("test_D02_nonzero_cash_conflict_after_real_round55_settlement","configured_injected_dialogue_control"),
"E01":("test_absent_worker_does_not_block_other_work","configured_schedule_control"),
"E02":("test_E02_shared_inventory_only_one_real_settlement","configured_schedule_control"),
}
# Ancillary controls supplement, never replace, the original case result.
CONTROLS={
"A02":"test_A02_committed_salary_chat_does_not_complete_recruitment",
"B02":"test_reviewed_team_and_shared_market_have_actual_local_receipts",
"C02":"test_round58_78_substitution_cannot_rescue_original_draft",
"C07":"test_C07_native_same_request_settlement_control",
"D07":"test_real_saved_http_repeated_opening_reset_and_actor_isolation",
"F03":"test_restore_same_round_invalidates_previous_view",
"F04":"test_200_committed_actions_with_rejections_and_backup",
"G02":"test_restore_same_round_invalidates_previous_view",
}
def state(test):
    if test.find("error") is not None:return "error"
    if test.find("failure") is not None:return "failed"
    if test.find("skipped") is not None:return "skipped"
    return "passed"

def summary(xml, out, base=None):
    tests=list(ET.parse(xml).getroot().iter("testcase"))
    core=fixed_cases(); held=load_heldout()
    all_cases={**core,**held}
    rows={}
    for t in tests:
        for prop in t.findall("./properties/property"):
            if prop.get("name")!="r0_verdict":continue
            row=json.loads(prop.attrib["value"])
            cid=row["id"]
            if cid not in all_cases or cid in rows:
                raise ValueError("unknown or duplicate verdict "+cid)
            row["pytest_status"]=state(t)
            rows[cid]=row
    for cid,(anchor,pool) in ANCHORS.items():
        found=[t for t in tests if t.get("name")==anchor or t.get("name","").startswith(anchor+"[")]
        if not found:
            continue
        if cid=="B03":
            # The exact campus input is one of four independently worded
            # controls. All variants must pass for this aggregate.
            assert len(found)==4
        status=[state(t) for t in found]
        evaluated=all(s in ("passed","failed") for s in status)
        good=evaluated and all(s=="passed" for s in status)
        if cid in rows:raise ValueError("duplicate anchor "+cid)
        rows[cid]={"id":cid,"fixture":"existing_explicit_test","check":anchor,
                   "setup_status":"verified_by_anchor" if evaluated else "runner_error",
                   "observed":evaluated,"pool":pool,
                   "goal_status":"completed" if good else "failed" if evaluated else "unscored_runner",
                   "first_correct":good if evaluated else None,
                   "original_goal_completed":good if evaluated else None,
                   "pytest_status":",".join(status)}
    if base:
        prior=json.loads(Path(base).read_text(encoding="utf-8"))
        old={r["id"]:r for r in prior["results"]}
        if set(old)!=set(all_cases) or len(prior["results"])!=156:
            raise ValueError("invalid previous denominator")
        # Only this explicitly scoped retest replaces prior observations.
        targets={"D03","G01"}
        if set(rows)-targets:
            raise ValueError("unexpected targeted verdict")
        for cid,row in old.items():
            if cid not in targets:
                rows[cid]={**row,"evidence_run":"49315059441","tested_sha":"02cbb3ea976ff04e774064ba81ef208b5109329f"}
    for cid,case in all_cases.items():
        if cid not in rows:
            # Parameter IDs make setup failures distinguishable from not-run.
            found=[t for t in tests if t.get("name","").endswith("["+cid+"]")
                   or t.get("name","").startswith("test_"+cid+"_")]
            rows[cid]={"id":cid,"fixture":"setup_not_verified","setup_status":"runner_or_fixture_error" if found else "not_run",
                       "observed":False,"goal_status":"unscored_runner" if found else "unscored_not_run",
                       "first_correct":None,"original_goal_completed":None,
                       "pytest_status":",".join(state(t) for t in found)}
        row=rows[cid]
        if base and cid in targets:
            row["evidence_run"]="targeted_retest"
        row["original_input"]=case["input"]
        row["expected"]=case.get("expect",case.get("expected"))
        row["forbidden"]=case.get("forbid")
        if cid in CONTROLS:
            anchor=CONTROLS[cid]
            row["supplemental_controls"]=[{"name":t.get("name"),"status":state(t)} for t in tests
                if t.get("name")==anchor or t.get("name","").startswith(anchor+"[")]
    def bucket(ids):
        subset=[rows[c] for c in ids]
        return {"total":len(subset),"observed":sum(bool(r.get("observed")) for r in subset),
            "scored":sum(type(r.get("original_goal_completed")) is bool for r in subset),
            "completed":sum(r.get("original_goal_completed") is True for r in subset),
            "first_correct":sum(r.get("first_correct") is True for r in subset),
            "violations":sum(bool(r.get("violations")) for r in subset),
            "status":dict(Counter(r["goal_status"] for r in subset))}
    strata={}
    for genre in ("modern","court","sect","campus"):
        strata[genre]={cat:bucket([cid for cid,c in held.items() if c["genre"]==genre and c["category"]==cat])
                       for cat in ("query","draft","execute","conditional","ambiguous")}
    result={"scope":"offline baseline, no real-model language-accuracy claim",
            "core":bucket(core),"heldout":bucket(held),
            "modules":{mod:bucket([cid for cid,c in core.items() if c["module"]==mod])
                       for mod in sorted({c["module"] for c in core.values()})},
            "strata":strata,"pytest":dict(Counter(state(t) for t in tests)),
            "pytest_scope":"D03/G01 targeted retest only" if base else "full R0 scoped suite",
            "prior_evidence_run":"49315059441" if base else None,
            "unscored":[{"id":c,"status":rows[c]["goal_status"],"missing":rows[c].get("missing")} for c in all_cases
                         if rows[c].get("original_goal_completed") is None],
            "results":[rows[c] for c in all_cases]}
    result["exact_gate_complete"]=(result["core"]["scored"]==36 and result["heldout"]["scored"]==120
        and result["core"]["observed"]==36 and result["heldout"]["observed"]==120)
    Path(out).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    # Public console contains counts and case IDs only, not raw state or model responses.
    print("R0_FULL_SUMMARY "+json.dumps({k:v for k,v in result.items() if k not in ("results","unscored","strata","modules")},ensure_ascii=False))
    print("R0_UNSCORED "+json.dumps(result["unscored"],ensure_ascii=False))
    print("R0_CORE "+json.dumps([{k:row.get(k) for k in ("id","goal_status","setup_status","reason","violations","faults","competition","social_records","current_balance","previous_timeline_receipt")} for row in result["results"] if row["id"] in core],ensure_ascii=False))
    print("R0_VIOLATIONS "+json.dumps([{k:row.get(k) for k in ("id","goal_status","violations","reason")} for row in result["results"] if row.get("violations")],ensure_ascii=False))
    for genre,groups in strata.items():
        print("R0_STRATUM "+json.dumps({"genre":genre,"groups":groups},ensure_ascii=False))
    return 0 if result["exact_gate_complete"] else 1

if __name__=="__main__":
    raise SystemExit(summary(sys.argv[1],sys.argv[2],sys.argv[3] if len(sys.argv)>3 else None))
