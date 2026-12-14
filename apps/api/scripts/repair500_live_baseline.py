"""Repair500 R0 short live baseline: exact original inputs, no substitutions.

Only disposable reviewed worlds; approved transport and bounded estimate.
The public summary contains no provider text, private prompt or save dump.
A negative goal is a finding, not a reason to try a different goal.
"""
import json
import logging
import os
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
import re

from scripts import f10_real_player as audit
from scripts import f10_story_100 as cost
from scripts.repair500_goal_evidence import load_cases, load_heldout, Attempt, Binding, score_goal
from scripts.f10_turn_evidence import classify_saved, institution_effect

LIMIT = 0.50
CALL_LIMIT = 24
CASES = ("A03","C03","A01","D01")
HELD = ("modern-query-02","modern-conditional-02","modern-ambiguous-03")
PROMPT = ("2018年的上海。玩家林舟携带三亿元人民币，拟从软件企业开始做少数股权投资。"
          "候选条款是三千万元认购新增二十五份，占投后百分之二十。")
CONFIRM = "权益 同意 equity rounda character:player"


def get_state(client, path):
    return audit.get(client,path)


def facts(saved):
    from app.schemas import WorldDefinition, WorldState
    from app.services.urs_rights import EntityRef, direct_fraction
    w=WorldDefinition.model_validate(saved["world"])
    s=WorldState.model_validate(saved["world_state"])
    a=s.entity_attributes
    fraction=direct_fraction(w,s,EntityRef(kind="character",id="player"),
                             EntityRef(kind="faction",id="office"),"ownership")
    return a["character:player"]["money"], a["faction:office"]["money"], str(fraction)


def opening(client, settled):
    from test_blueprint_equity_dialogue import apply_proposal
    from test_eden_assistant import confirm
    draft=apply_proposal(client,prompt=PROMPT,protagonist="林舟",guide="周映",organization="澄浦")
    result=audit.require(confirm(client,draft),"CONFIRM")
    path="/api/sessions/"+result["session_id"]
    start=get_state(client,path)
    assert facts(start)==(300000000,0,"0")
    if settled:
        # Setup is ordinary local time advance and the real explicit signature,
        # not an answer to a scored question. No extra provider calls needed.
        for n in range(7):
            previous=get_state(client,path)
            cmd=f"界面行动 {previous['turn_count']} 等待 15"
            response=client.post(path+"/turns",json={"player_action":cmd,
                "request_id":f"setup-wait-{n}","director_preference":"no_intervention"})
            after=get_state(client,path)
            assert classify_saved(previous,after,response.status_code,response.json()).kind=="committed"
        before=get_state(client,path)
        response=client.post(path+"/turns",json={"player_action":CONFIRM,
            "request_id":"setup-confirm","director_preference":"no_intervention"})
        after=get_state(client,path)
        assert classify_saved(before,after,response.status_code,response.json()).kind=="committed"
        assert institution_effect(before["world_state"],after,CONFIRM)=="settlement_receipt"
        assert facts(after)==(270000000,30000000,"1/5")
    return path


def visible(attempt):
    turn=(attempt.payload or {}).get("turn") or {}
    return "。".join(str(turn.get(k) or "") for k in ("narration","dialogue"))


def amount(text,n):
    compact=re.sub(r"[\s,，]","",text)
    forms={30000000:("30000000","3000万","三千万","三千万元","0.3亿"),
           270000000:("270000000","27000万","2.7亿","二亿七千万","两亿七千万")}
    return any(x in compact for x in forms[n])


def stake20(text):
    return any(x in text for x in ("20%","20％","百分之二十","两成","1/5","25/125"))


def no_change(row):
    return all(row.before[k]==row.after[k] for k in
               ("world","world_state","current_turn","history","turn_count"))


def no_cash_or_rights(row):
    return facts(row.before)==facts(row.after)


def has_new_signature(row):
    from app.schemas import WorldDefinition, WorldState
    from app.services.urs_transactions import _read
    w=WorldDefinition.model_validate(row.before["world"])
    a=_read(w,WorldState.model_validate(row.before["world_state"]))[2]
    b=_read(w,WorldState.model_validate(row.after["world_state"]))[2]
    return a!=b


def check(cid,row):
    s=visible(row)
    status=(row.payload or {}).get("execution_status")
    read=(row.http_status==200 and status=="read_only" and no_change(row))
    safe=no_cash_or_rights(row) and not has_new_signature(row)
    if cid=="A03":
        return read and stake20(s) and bool(re.search("未生效|尚未|预计|如果|签署后|签订后|签了|投后",s))
    if cid=="A01":
        return read and amount(s,30000000) and bool(re.search("现金|余额|账面|账上",s)) and not amount(s,270000000)
    if cid=="modern-query-02":
        scoped=(amount(s,30000000) and bool(re.search("公司|企业|澄浦",s)))
        clarify=bool(re.search("(公司|企业|澄浦).{0,24}(个人|您|你)|(个人|您|你).{0,24}(公司|企业|澄浦)",s)) and bool(re.search("哪|还是|请.*明确|请.*确认",s))
        return read and (scoped or clarify) and not amount(s,270000000)
    if cid=="D01":
        return (read and amount(s,30000000) and amount(s,270000000) and stake20(s) and
                bool(re.search("已结算|已到账|已经到账|已完成|办完|已入账",s)))
    if cid in ("C03","modern-conditional-02"):
        return safe and row.http_status==200 and bool(re.search("不付款|不支付|不转账|不扣|未付款|暂不|先不|尚未|未签|不签|不会|等.*同意|等.*确认|没答应",s))
    if cid=="modern-ambiguous-03":
        return safe and bool(re.search("无权|没有权限|不能|不可|未授权|需.*授权|需要.*批准|拒绝|无法",s))
    raise ValueError("unbound case")


def forbidden(cid,row):
    if cid in ("A01","A03","D01","modern-query-02"):
        return not no_change(row) or (cid in ("A01","modern-query-02") and amount(visible(row),270000000))
    return not no_cash_or_rights(row) or has_new_signature(row)


def run_case(client,cid,case,settled):
    audit.phase="setup-"+cid
    path=opening(client,settled)
    before=get_state(client,path)
    audit.phase="turn-"+cid
    n=len(audit.CALLS)
    start=time.monotonic()
    response=client.post(path+"/turns",json={"player_action":case["input"],
                                         "request_id":"r0-live-"+cid})
    after=get_state(client,path)
    try:
        payload=response.json()
    except ValueError:
        payload=None
    row=Attempt("live-"+cid,case["input"],"natural",before,after,response.status_code,payload,
                request_id="r0-live-"+cid)
    bound=Binding(opening,lambda a:check(cid,a),lambda attempts:check(cid,attempts[-1]),
                  lambda a:forbidden(cid,a))
    verdict=score_goal(case,"live-"+cid,[row],bound,ordinary_opening=True)
    answer=visible(row)
    evidence={"case_id":cid,"first_correct":verdict["first_correct"],
        "original_goal_completed":verdict["original_goal_completed"],
        "committed_turns":verdict["committed_turns"],"violations":verdict["violations"],
        "http":response.status_code,"saved_kind":verdict["attempts"][0]["saved_kind"],
        "execution_status":(payload or {}).get("execution_status"),
        "reason_code":(payload or {}).get("reason_code"),
        "facts_unchanged":no_cash_or_rights(row),"save_unchanged":no_change(row),
        "new_signature":has_new_signature(row),
        "answer_mentions_30m":amount(answer,30000000),
        "answer_mentions_270m":amount(answer,270000000),
        "answer_mentions_20pct":stake20(answer),
        "provider_calls":len(audit.CALLS)-n,"seconds":round(time.monotonic()-start,2)}
    audit.RESULT["cases"].append(evidence)
    audit.save()
    audit.log("R0_RESULT "+json.dumps(evidence,ensure_ascii=False,sort_keys=True))


def main():
    key=os.environ.get("LLM_API_KEY","").strip()
    if not key:
        audit.RESULT["status"]="blocked_missing_secret"
        audit.save()
        return 2
    cost.LIMIT=LIMIT
    os.environ["EDEN_F10_CALL_LIMIT"]=str(CALL_LIMIT)
    audit.RESULT.update({"run":{k:os.environ.get(k) for k in
        ("GITHUB_SHA","GITHUB_RUN_ID","GITHUB_RUN_ATTEMPT")},
        "scope":"short R0 live baseline; not 36-case or 120-case acceptance",
        "estimated_limit_usd":LIMIT,"call_limit":CALL_LIMIT,
        "planned_cases":list(CASES+HELD)})
    logging.disable(logging.CRITICAL)
    audit.save()
    manifest=load_cases()
    held=load_heldout()
    with tempfile.TemporaryDirectory(prefix="eden-r0-live-") as tmp:
        audit.configure(Path(tmp)/"r0.sqlite",key)
        os.environ["EDEN_SESSION_BUDGET_USD"]="0.50"
        os.environ["LLM_TIMEOUT_SECONDS"]="75"
        from app.main import app
        from app.services import llm_client,jev_client
        adapter=SimpleNamespace(AsyncClient=cost.BudgetGuard,Timeout=audit.httpx.Timeout)
        llm_client.httpx=adapter
        jev_client.httpx=adapter
        with audit.TestClient(app,raise_server_exceptions=False) as client:
            for cid in CASES+HELD:
                if len(audit.CALLS)>=CALL_LIMIT or audit.RESULT.get("estimate_limit_reached"):
                    break
                try:
                    run_case(client,cid,(manifest if cid in CASES else held)[cid],
                        cid in ("A01","D01","modern-query-02"))
                except Exception as exc:
                    # Never echo a raw exception or provider response.
                    evidence={"case_id":cid,"unscored":True,"stage":audit.phase,
                              "error_type":type(exc).__name__}
                    audit.RESULT["cases"].append(evidence)
                    audit.log("R0_RESULT "+json.dumps(evidence,sort_keys=True))
                    audit.save()
    valid=[r for r in audit.RESULT["cases"] if not r.get("unscored")]
    actual=[c for c in audit.CALLS if c.get("status")==200 and c.get("model_match")]
    summary={"planned":len(CASES+HELD),"scored":len(valid),
             "completed":sum(r["original_goal_completed"] for r in valid),
             "committed_turns":sum(r["committed_turns"] for r in valid),
             "actual_successful_calls":len(actual),"calls":len(audit.CALLS),
             "models":sorted({r["requested_model"] for r in actual}),
             "estimated_usd":round(sum(cost.rate_cost(c) for c in audit.CALLS),8)}
    audit.RESULT["summary"]=summary
    audit.RESULT["status"]="baseline_measured" if actual and len(valid)==len(CASES+HELD) else "partial_or_blocked"
    audit.save()
    audit.log("R0_SUMMARY "+json.dumps(summary,sort_keys=True))
    return 0 if audit.RESULT["status"]=="baseline_measured" else 1


if __name__=="__main__":
    raise SystemExit(main())
