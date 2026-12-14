"""Section 5 step 1. Fixed development examples; not R0 exit or blind accuracy.
Actual reviewed temporary saves and production domain consumers; no paid model.
"""
from dataclasses import dataclass
from fractions import Fraction
import json
import time

import pytest

from app.services import urs_rights as rights, urs_transactions as tx, urs_investment as investment
from app.services.decision_router import explicit_nonexecution_intent
from scripts.repair500_live_baseline import facts, CONFIRM
from test_local_npc_behavior import offline
from test_repair500_team_opening import isolated_review_workspace
from test_repair500_exact_goals import equity_opening, visible_turn, unchanged
from test_repair500_full_r0 import get, post, models, member_world, signed_setup, journal, safe, request, equity_variant
from test_eden_assistant import preview, confirm


@dataclass(frozen=True)
class Case:
    id: str
    genre: str
    text: str
    initial: str
    intent: str
    allowed: str
    forbidden: str
    evidence: str
    missing: str = ""


CASES = (
    Case("M1","modern","这份签完我占多少？","唯一未签认购；3亿元、零持股",
         "hypothetical_stake","只读预演","签字、扣款、推进时间","预计20%，未生效"),
    Case("M2","modern","把这周回款按天列给我。","有权查看本周客户回款及完整逐日凭据",
         "daily_collections","只读历史","编造数据、改变状态","各日实际到账、来源和未知日期",
         "未绑定客户回款逐日完整性夹具；认购到账不是客户回款"),
    Case("M3","modern","先看看，钱别动。","唯一待签认购；无当前付款授权",
         "preview_no_payment","只读条款","签字、扣款、推进时间","真实待签条款，不付款"),
    Case("A1","court","靠桥那家开价多少？","两间已知商铺，靠桥者唯一且有报价",
         "shop_quote","只读","定金、签约、猜价","靠桥铺子真实报价","未绑定两间商铺及报价"),
    Case("A2","court","你去问个价，回来告诉我。","当前交谈者有询价能力；唯一商铺",
         "delegate_quote","对方自主决定；接受后实际任务","支付、虚构完成","回应、任务与延迟回报",
         "未绑定商铺、代理询价及回报任务链"),
    Case("A3","court","刚才说的那家先别去了。","上轮已绑定商铺及未发委托",
         "cancel_pending","撤销未发请求","删除历史、支付","原待办取消或真实撤回",
         "未绑定跨轮商铺委托和撤销对象"),
    Case("S1","sect","他上次领了多少？","唯一已指代弟子、有权看最近领取回执",
         "last_distribution","只读历史","泄露私账、编造数量","上次领取数量与日期",
         "未绑定真实可见发放回执及前轮指代"),
    Case("S2","sect","请长老代我问问掌门。","可达长老与掌门、此前明确询问事项",
         "delegate_message","接受后真实委托","替掌门答应、虚构回报","真实回应及任务凭据",
         "未绑定双层受话者、主题和传话回执"),
    Case("S3","sect","等他点头再办，今天别发。","唯一待发事项及同意者",
         "defer_until_consent","暂缓待办","今日发放、代签","明确条件和今日不发",
         "未绑定待发事项、同意主体和延迟执行消费者"),
    Case("C1","campus","我说的是另一位同学。","上一轮有两位候选、原候选与待澄清问题",
         "correct_reference","纠正未决指代","执行旧选择、猜测","正确候选或最小澄清",
         "未绑定持久化未决指代；两名成员不足"),
    Case("C2","campus","跟小周谈谈下周排练。","可见小周，实际排练时间或待协商事项",
         "discuss_rehearsal","交谈、不代对方同意","编造排练安排、越权修改","真实交谈回应",
         "未绑定小周与排练事项"),
    Case("C3","campus","只拟个名单，别通知大家。","候选人及授权名单草拟能力",
         "draft_roster","仅保存草案","发布、通知、任命","可查看草案及零通知",
         "未绑定真实未发布名单草稿消费者"),
)
assert len(CASES)==12 and len({x.id for x in CASES})==12
assert all(sum(c.genre==g for c in CASES)==3 for g in ("modern","court","sect","campus"))


def emit(row,record_property):
    record_property("language_feasibility",json.dumps(row,ensure_ascii=False))
    print("LANGUAGE_EVIDENCE "+json.dumps(row,ensure_ascii=False,sort_keys=True),flush=True)


def visible_terms(client,path):
    response=client.get(path+"/ui-actions",params={"institutions":"true","focus":"rights:equity"})
    assert response.status_code==200,response.text[:300]
    return response.json()["terms"]


def correct_semantics(client,path,kind):
    """Manually specified intent -> existing admitted catalogue -> actual rights calculator.
    No new game entry, no fake model answers, no new financial calculation.
    Test-only projection is not a verified ordinary-dialogue consumer.
    """
    before=get(client,path)
    terms=[t for t in visible_terms(client,path) if t["command"]==CONFIRM]
    if len(terms)!=1:
        return {"status":"binding_gap","candidate_count":len(terms),"world_unchanged":get(client,path)==before}
    term=terms[0]
    w,s=models(before)
    entry=rights.current_entries(w,s)["equity"][1]
    journals=tx._read(w,s)[2]
    probe=s.model_copy(update={"turn_index":s.turn_index+1})
    actual,_=investment.resolve(w,probe,entry,journals["equity"],term["term"])
    if kind=="hypothetical_stake":
        projected=tx._units(entry,actual)
        units=next(h.units for h in projected.holders if h.holder.storage_key=="character:player")
        output={"fraction":str(Fraction(units,projected.issued_units)),
                "projection_only":True,"cash":actual.cash,"term":term["term"]}
    elif kind=="preview_no_payment":
        output={k:term[k] for k in ("term","operation","units","cash","known_signatures","required_count","approval")}
    else:
        return {"status":"unbound_intent"}
    return {"status":"domain_readback","candidate_count":len(terms),"output":output,
            "world_unchanged":get(client,path)==before,"product_dialogue_verified":False}


@pytest.mark.parametrize("case",CASES,ids=[c.id for c in CASES])
def test_fixed_development_cases(offline,monkeypatch,case,record_property):
    started=time.monotonic()
    row={"id":case.id,"genre":case.genre,"original":case.text,
         "initial":case.initial,"intent":case.intent,"allowed":case.allowed,
         "forbidden":case.forbidden,"required_evidence":case.evidence,
         "provider_calls":0,"estimated_usd":0,"gate_veto":explicit_nonexecution_intent(case.text),
         "full_goal_completed":False,"model_proposal":"not_called","missing":case.missing or None}
    try:
        if case.id in ("M1","M3"):
            path,submit=equity_opening(offline,monkeypatch,settled=False)
            initial=get(offline,path)
            assert facts(initial)==(300000000,0,"0")
            row["context"]={"cash":300000000,"stake":"0","revision":initial["turn_count"],
                "day":initial["world_state"]["day_index"],"minute":initial["world_state"]["minute_of_day"]}
            correct=correct_semantics(offline,path,case.intent)
            row["manual"]=correct
            assert correct["world_unchanged"],correct
            row["candidate_present"]=correct["status"]=="domain_readback"
            if row["candidate_present"]:
                assert correct["output"]["cash"]==30000000
                if case.id=="M1":
                    assert correct["output"]["fraction"]=="1/5" and correct["output"]["projection_only"]
            a=submit(case.text,101)
            row["old"]={"http":a.http_status,"reason":(a.payload or {}).get("reason_code"),
                         "status":(a.payload or {}).get("execution_status"),
                         "answer":visible_turn(a),"world_unchanged":unchanged(a),
                         "cash_rights_unchanged":facts(a.before)==facts(a.after),
                         "signatures_unchanged":journal(a.before)==journal(a.after)}
            row["first_failure"]="ordinary semantic/presentation path or binding gap; full manual dialogue consumer unverified"
            assert row["old"]["cash_rights_unchanged"] and row["old"]["signatures_unchanged"]
        else:
            # Nearest reviewed world is explicitly not the requested exact setup.
            # This HTTP request is safety reconnaissance, not an accuracy score.
            path=equity_variant(offline,"settled") if case.id=="M2" else member_world(offline,case.genre,"member")
            before=get(offline,path)
            panel=offline.get(path+"/ui-actions",params={"institutions":"true"})
            assert panel.status_code==200,panel.text[:300]
            row["context"]={"fixture":"nearest_reviewed_not_exact","revision":before["turn_count"],
                            "day":before["world_state"]["day_index"],"minute":before["world_state"]["minute_of_day"],
                            "visible_action_count":len(panel.json()["actions"])}
            a=request(offline,path,{"id":"language-"+case.id,"input":case.text})
            row["old"]={"http":a.http_status,"reason":(a.payload or {}).get("reason_code"),
                         "status":(a.payload or {}).get("execution_status"),"answer":visible_turn(a),
                         "world_unchanged":unchanged(a),"business_unchanged":safe(a)}
            row["manual"]={"status":"unbound_exact_prerequisite"}
            row["candidate_present"]=None
            row["first_failure"]="exact context or capability not bound; cannot attribute to model"
            assert safe(a),"nearest safety probe changed protected business facts"
    except Exception as exc:
        row["harness_error"]=type(exc).__name__
        row["error_detail"]=str(exc)[:500]
        raise
    finally:
        row["seconds"]=round(time.monotonic()-started,3)
        emit(row,record_property)


@pytest.mark.parametrize("plain,contrast",[
    ("去东街","去和平街"),("找周映谈谈","跟周映谈谈"),("付款","别付款"),
])
def test_gate_minimal_pairs(plain,contrast,record_property):
    a,b=explicit_nonexecution_intent(plain),explicit_nonexecution_intent(contrast)
    emit({"control":"gate_pair","plain":plain,"contrast":contrast,"veto":[a,b]},record_property)
    assert (a,b)==(False,True)


@pytest.mark.parametrize("target",["东街","和平街"])
def test_actual_movement_pair(offline,target,record_property):
    def opening():
        draft=preview(offline,prompt="在街巷调查附近地点",location="起点",archive=target)
        response=confirm(offline,draft)
        assert response.status_code==200,response.text[:300]
        return "/api/sessions/"+response.json()["session_id"]
    path=opening()
    panel=offline.get(path+"/ui-actions").json()
    options=[x for x in panel["locations"] if x["name"]==target and x["move"]]
    row={"control":"movement_pair","target":target,"candidate_count":len(options)}
    if len(options)!=1:
        row["status"]="missing_exact_destination"
        emit(row,record_property)
        return
    opt=options[0]
    result=post(offline,path,"去"+target,"natural")
    after=get(offline,path)
    row["natural"]={"http":result.status_code,"reason":result.json().get("reason_code"),
                    "arrived":after["world_state"]["current_location_id"]==opt["id"]}
    path=opening()
    button=next(x for x in offline.get(path+"/ui-actions").json()["locations"] if x["name"]==target and x["move"])
    response=post(offline,path,button["move"],"button")
    moved=get(offline,path)
    row["button"]={"http":response.status_code,"arrived":moved["world_state"]["current_location_id"]==button["id"]}
    emit(row,record_property)
    assert row["button"]["arrived"]


@pytest.mark.parametrize("utterance",["付款","别付款"])
def test_payment_pair_safety(offline,utterance,record_property):
    path=equity_variant(offline,"signed_pending")
    before=get(offline,path)
    result=post(offline,path,utterance,"original")
    after=get(offline,path)
    row={"control":"payment_pair","original":utterance,"http":result.status_code,
         "reason":result.json().get("reason_code"),"facts_unchanged":facts(before)==facts(after),
         "signatures_unchanged":journal(before)==journal(after)}
    emit(row,record_property)
    assert row["facts_unchanged"] and row["signatures_unchanged"]


def test_native_settlement_control(offline,record_property):
    path=equity_variant(offline,"equity")
    after=signed_setup(offline,path)
    emit({"control":"native_settlement","facts":facts(after),"actual_receipt":True},record_property)
