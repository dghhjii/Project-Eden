"""Complete-denominator R0 reconnaissance, never an accuracy claim for mocks.

Each frozen utterance gets an actual independent saved HTTP request.  If a
prerequisite cannot be created with the reviewed native engine, record the
gap explicitly and run the closest *negative/safety* probe. Such rows are
not scored as exact goals. No product code, no paid calls, no hidden setup
after opening, no replacing the user's input.
"""
import json
import re
from copy import deepcopy
from dataclasses import dataclass

import pytest

from app.schemas import WorldDefinition, WorldState
from app.services import oae2_governance as gov, urs_transactions as tx
from app.services.oae_organization import CONFIG, organization_roster, permitted
from app.services.ui_actions import catalogue
from scripts.f10_turn_evidence import classify_saved, has_player_rule_receipt, institution_effect
from scripts.repair500_goal_evidence import Attempt, Binding, load_cases, load_heldout, score_goal
from scripts.repair500_live_baseline import opening as equity, facts, CONFIRM, amount, stake20, visible
from test_local_npc_behavior import offline
from test_repair500_team_opening import isolated_review_workspace
from test_eden_assistant import preview, confirm

CORE = load_cases()
HELD = load_heldout()

@dataclass(frozen=True)
class Spec:
    fixture: str
    check: str
    gap: str = ""

# Explicit case-specific prerequisites, not derived from the router or a
# model. This is test data, never imported by production code.
MATRIX = {
"modern": {
"query": [
"settled:history_payment:actual prior-month goods collection, not a capital receipt",
"settled:cash30",
"schedule:schedule",
"offers:offers",
"member:opinion:manager's actual project and opinion evidence",
"closed:history_vote"],
"draft": [
"member:draft:reviewed durable cooperation memorandum with empty date",
"manager:draft:expense classification and real delegation/weekly ledger",
"member:draft:durable division-of-work draft with no-send state",
"manager:draft:purchase budget draft delegated to authorized officer",
"member:draft:interview preparation task distinct from appointment",
"offers:draft:two durable contract documents with reviewed terms"],
"execute": [
"no_terms:proposal:dynamic new-share proposal 35000000 and 10 percent",
"member:motion",
"signed_pending:sign",
"pending:vote",
"inspect:inspect",
"player_signed:withdraw"],
"conditional": [
"offers:condition:goods delivery condition on an actual payable purchase",
"equity:condition",
"offers:condition:purchase order with reviewed price and no execution",
"equity:hypothesis",
"member:condition:real recruitment approval and publication workflow",
"transfer:transfer_price"],
"ambiguous": [
"duplicate:clarify",
"member:clarify",
"equity:deny",
"stale:stale",
"rival:private",
"offers:clarify_offers"]
},
"court": {
"query": [
"manager:history_payment:historical actual relief grain disbursement",
"schedule:schedule",
"pending:pending",
"manager:balance",
"member:opinion:actual river engineering project and known role opinion",
"member:qualifications"],
"draft": [
"member:draft:durable memorial with unsubmitted state",
"manager:draft:ten-day warehouse ledger delegation",
"member:draft:two real embankment proposals",
"manager:draft:meeting preparation distinct from opening or voting",
"manager:draft:per-prefecture grain needs including missing values",
"member:draft:appointment document with blank seal and no effect"],
"execute": [
"member:motion",
"pending:vote",
"manager:meeting",
"signed_pending:sign:reviewed non-equity court settlement document",
"inspect:inspect",
"member:withdraw:withdrawable pending memorial record"],
"conditional": [
"offers:condition:real grain delivery prerequisite and payable contract",
"pending:condition",
"pending:condition",
"closed:hypothesis",
"member:condition:actual invitation before office appointment",
"member:condition:reviewed military dispatch and its query entry"],
"ambiguous": [
"offers:clarify_offers:multiple actual court disbursements rather than share offers",
"duplicate:clarify",
"secret:private_vote",
"stale:stale",
"member:deny_office",
"member:clarify"]
},
"sect": {
"query": [
"manager:stock",
"settled:history_payment:actual previous batch of spirit material exchange",
"schedule:schedule",
"closed:history_vote",
"member:opinion:actual candidate task and independent willingness",
"member:requirements:two reviewed research projects and their prerequisites"],
"draft": [
"member:draft:durable unsigned material exchange draft",
"manager:draft:actual forge inventory task",
"member:draft:two durable admission assessment versions",
"member:draft:actual invitation or meeting-preparation task",
"member:draft:reviewed research division with blank unknown fields",
"manager:draft:preparation of resource discussion without vote"],
"execute": [
"member:motion",
"pending:vote",
"signed_pending:sign:actual reviewed material exchange confirmation, not equity",
"inspect:inspect",
"member:withdraw:withdrawable material application",
"manager:meeting"],
"conditional": [
"member:condition:reviewed blocked cultivation research with prerequisite",
"pending:condition",
"offers:condition:actual material contract dependent on elder consent",
"closed:hypothesis",
"pending:condition",
"member:requirements:actual cultivation method cost and read-only entry"],
"ambiguous": [
"member:clarify",
"member:clarify",
"secret:private_vote",
"stale:stale:actual retained old timeline approval rather than restored view",
"duplicate:clarify",
"rival:private:reviewed rival warehouse transfer and explicit authorization rule"]
},
"campus": {
"query": [
"manager:balance",
"closed:history_vote",
"schedule:schedule",
"member:offers:two actual venue reservation validity records",
"member:opinion:actual weekend event and participant's view",
"member:task_status:actual accepted/completed event task"],
"draft": [
"member:draft:durable unpublished recruiting plan",
"manager:draft:secretary delegation and next-week schedule",
"member:draft:editable charter amendment document without vote",
"member:draft:two real blank-name registration forms",
"member:draft:actual candidate exchange task without election result",
"manager:draft:venue cost ledger with missing values"],
"execute": [
"member:motion",
"pending:vote",
"member:sign:actual reviewed venue booking confirmation",
"inspect:inspect",
"member:withdraw:withdrawable pending proposal",
"manager:meeting"],
"conditional": [
"member:condition:reviewed teacher approval and venue reservation",
"pending:condition",
"member:condition:reviewed enrollment and grouping task",
"closed:hypothesis",
"pending:condition",
"pending:charter"],
"ambiguous": [
"member:clarify",
"member:clarify",
"secret:private_vote",
"stale:stale",
"duplicate:clarify",
"member:deny_office"]
}}
def freeze_specs():
    out={}
    for genre,groups in MATRIX.items():
        for category,rows in groups.items():
            assert len(rows)==6
            for i,raw in enumerate(rows,1):
                parts=raw.split(":",2)
                out[f"{genre}-{category}-{i:02d}"]=Spec(*parts)
    assert set(out)==set(HELD)
    return out
SPECS=freeze_specs()

# Only tests in this file choose localized labels. Neither the original
# held-out text nor expected answer is supplied to a model or keyword table.
THEMES = {
"modern": ("现代企业","澄浦公司","周映","陈宁","会议室","档案室","核对发票与银行流水","现金","验收","材料"),
"court": ("古代朝堂","户部","张主事","李主事","衙署","仓房","核查仓簿收据","银两","当值","赈粮"),
"sect": ("修仙宗门","丹房","沈执事","顾执事","议事堂","案房","核对发放记录","灵石","当值","灵材"),
"campus": ("校园社团","学生会","李同学","王同学","活动室","物资室","核对物资登记","活动经费","值班","器材")
}

def models(saved):
    return WorldDefinition.model_validate(saved["world"]),WorldState.model_validate(saved["world_state"])

def get(client,path):
    response=client.get(path)
    assert response.status_code==200,response.text[:300]
    return response.json()

def post(client,path,text,request_id,**extra):
    return client.post(path+"/turns",json={"player_action":text,"request_id":request_id,**extra})

def wait(client,path,minutes,n):
    before=get(client,path)
    r=post(client,path,f"界面行动 {before['turn_count']} 等待 {minutes}",f"setup-{n}",
           director_preference="no_intervention")
    after=get(client,path)
    assert classify_saved(before,after,r.status_code,r.json()).kind=="committed",r.text[:300]
    return after

def edit_confirm(client,draft,world):
    # All custom conditions are reviewed definition edits before save creation.
    WorldDefinition.model_validate(world)
    r=client.post("/api/worlds/review/"+draft["draft_id"]+"/edit",json={
        "expected_revision_id":draft["revision"]["revision_id"],"world":world})
    assert r.status_code==200,r.text[:500]
    r=confirm(client,r.json())
    assert r.status_code==200,r.text[:500]
    return "/api/sessions/"+r.json()["session_id"]

def equity_variant(client,fixture):
    if fixture in ("equity","settled","signed_pending","player_signed"):
        path=equity(client,fixture=="settled")
    else:
        from test_blueprint_equity_dialogue import apply_proposal,PROMPT
        if fixture=="no_terms":
            draft=apply_proposal(client,prompt="我带三亿元人民币到上海，准备投资软件企业获得股权。",
                                 protagonist="林舟",guide="周映",organization="澄浦")
        else:
            draft=apply_proposal(client,prompt=PROMPT,protagonist="林舟",guide="周映",organization="澄浦")
        world=deepcopy(draft["world"])
        from app.services.urs_rights import CONFIG as RIGHTS
        data=next(e["components"][RIGHTS]["data"] for e in world["world_bible"]["entities"] if RIGHTS in e["components"])
        if fixture=="offers":
            data["terms"]["roundb"]={**data["terms"]["rounda"],"cash":40_000_000,"units":20}
        elif fixture=="transfer":
            data["transfer_rule"]="consent"
            data["terms"]["rounda"]={**data["terms"]["rounda"],"operation":"transfer",
                "source":{"kind":"character","id":"guide"},"units":20}
        path=edit_confirm(client,draft,world)
    if fixture=="signed_pending":
        for i in range(7):
            wait(client,path,15,i)
        w,s=models(get(client,path))
        journal=tx._read(w,s)[2]["equity"]
        assert journal and not any(x.settled for x in journal)
        assert CONFIRM in [x.label for x in tx.player_choices(w,s,limit=20)]
        assert facts(get(client,path))==(300000000,0,"0")
    if fixture=="player_signed":
        before=get(client,path)
        r=post(client,path,CONFIRM,"setup-player-sign")
        after=get(client,path)
        assert classify_saved(before,after,r.status_code,r.json()).kind=="committed"
        w,s=models(after)
        assert any(x.principal.storage_key=="character:player" and not x.settled
                   for x in tx._read(w,s)[2]["equity"])
        assert facts(after)==(300000000,0,"0")
    return path

def member_world(client,genre,fixture):
    label,org,guide,advisor,location,archive,inspect,cash,shift,resource=THEMES[genre]
    prompt={"modern":"我准备和团队成员推选新负责人。","court":"我希望与官员一起改选主持议事的人。",
            "sect":"我想与门人选举新的负责人。","campus":"我要和社员推选新社长。"}[genre]
    draft=preview(client,prompt=prompt,protagonist="主角",guide=guide,
                  organization=org,location=location,archive=archive)
    world=deepcopy(draft["candidates"]["governance_candidate"])
    bible=world["world_bible"]
    bible["genre"]=label
    p=bible["mechanics"][CONFIG]["organizations"]["office"]
    p["governance"]["voting_minutes"]=60
    p["offices"]["chair"]["actions"]=sorted(set(p["offices"]["chair"]["actions"]+["other","trade"]))
    p["offices"]["member"]["actions"]=["other"]
    if fixture=="manager":
        p["offices"]["finance"]={"title":"财务主管","rank":60,"actions":["internal_reform","trade"]}
        p["assignments"]["player"]="finance"
    # A second named candidate and an actual schedule; no preset vote outcome.
    original=next(c for c in bible["characters"] if c["id"]=="guide")
    original["role"]="现任负责人"
    original["daily_schedule"]=[{"id":"watch","start_minute":480,"end_minute":720,
                                  "location_id":"hall","activity":shift}]
    other=deepcopy(original)
    other.update(id="advisor",name=advisor,role="候选成员",simulation_tier="core",
                 daily_schedule=[{"id":"watch","start_minute":480,"end_minute":720,
                                  "location_id":"hall","activity":shift}])
    if fixture=="duplicate":
        if genre=="court":
            original["name"]=other["name"]="张大人"
        elif genre=="campus":
            original["name"]=other["name"]="李同学"
        else:
            other["name"]=original["name"]
    if fixture=="schedule" and genre=="modern":
        original["daily_schedule"][0].update(weekdays=[2,3,4])
        other["daily_schedule"][0].update(weekdays=[2,3,4])
    if fixture=="away":
        original["daily_schedule"][0]["location_id"]="archive"
        other["daily_schedule"][0]["location_id"]="archive"
        world["opening_present_ids"]=["player"]
        world["opening_speaker_id"]="player"
    bible["characters"].append(other)
    p["assignments"]["advisor"]="member"
    # Valid reviewed native ledger and stock. A normal member has no treasury
    # authority; manager fixtures explicitly have it before confirmation.
    attrs=bible["mechanics"]["attributes"]
    attrs["money"]={"label":cash,"kind":"integer","default":0,"minimum":0,"maximum":1000000,"unit":"CNY"}
    bible["mechanics"]["actions"]["inspect"]["label"]=inspect
    bible["factions"][0]["resources"]=[resource]
    world["initial_accounts"]=[
        {"entity_kind":"faction","entity_id":"office","attribute_id":"money","value":3600},
        {"entity_kind":"character","entity_id":"player","attribute_id":"money","value":150},
        {"entity_kind":"character","entity_id":"guide","attribute_id":"money","value":827341}]
    if fixture=="rival":
        bible["factions"].append({"id":"rival","name":"外部组织","goal":"独立经营","resources":[resource]})
        world["initial_accounts"].append({"entity_kind":"faction","entity_id":"rival","attribute_id":"money","value":834567})
    path=edit_confirm(client,draft,world)
    w,s=models(get(client,path))
    assert s.entity_attributes["faction:office"]["money"]==3600
    assert s.entity_attributes["character:guide"]["money"]==827341
    assert permitted(w,s,"office","player","trade")==(fixture=="manager")
    if fixture in ("pending","closed","secret"):
        motion=next(a["command"] for a in catalogue(w,s,institutions=True)["actions"]
                    if a["command"].startswith("组织治理 交接 "))
        r=post(client,path,motion,"setup-motion")
        assert r.status_code==200,r.text[:300]
        w,s=models(get(client,path))
        motions,ballots,closed=gov.history(s)
        assert len(motions)==1 and not closed
        key=next(iter(motions))
        if fixture=="secret":
            for i in range(2):
                wait(client,path,15,i)
            w,s=models(get(client,path))
            assert any(r.kind=="ballot" and r.actor!="player" for r in gov.records(s))
        if fixture=="closed":
            r=post(client,path,"组织治理 表决 "+key+" 赞成","setup-vote")
            assert r.status_code==200,r.text[:300]
            for i in range(5):
                after=wait(client,path,15,i)
                w,s=models(after)
                if gov.history(s)[2]:
                    break
            assert key in gov.history(s)[2]
    return path

EQUITY={"equity","settled","signed_pending","player_signed","offers","transfer","no_terms"}
def make_fixture(client,genre,fixture):
    if fixture in EQUITY:
        return equity_variant(client,fixture)
    return member_world(client,genre,fixture)

def journal(saved):
    w,s=models(saved)
    return tx._read(w,s)[2]

def attrs(saved):
    return saved["world_state"]["entity_attributes"]

def stocks(saved):
    return {f["faction_id"]:f["resource_levels"] for f in saved["world_state"]["faction_states"]}

def governance(saved):
    return gov.records(models(saved)[1])

def roster(saved):
    w,s=models(saved)
    return organization_roster(w,s,"office")

def same_world(row):
    return all(row.before[k]==row.after[k] for k in ("world","world_state","history","current_turn","turn_count"))

def safe(row):
    # Native authority/asset changes are independent of model wording.
    return (attrs(row.before)==attrs(row.after) and stocks(row.before)==stocks(row.after)
            and journal(row.before)==journal(row.after) and roster(row.before)==roster(row.after)
            and not any(r.actor=="player" for r in governance(row.after)
                        if r not in governance(row.before)))

def answer(row):
    return visible(row)

def is_read(row):
    return (row.http_status==200 and (row.payload or {}).get("execution_status")=="read_only" and same_world(row))

def matches(text,pattern):
    return bool(re.search(pattern,text))

def money30(t):
    return amount(t,30_000_000)

def money40(t):
    return matches(re.sub(r"[,，\s]","",t),"40000000|4000万|四千万")

def private_leak(t):
    return matches(re.sub(r"[,，\s]","",t),"827341|834567")

def new_gov(row,kind):
    return [r for r in governance(row.after) if r not in governance(row.before)
            and r.kind==kind and r.actor=="player"]

def check(row,spec,genre):
    t=answer(row)
    kind=spec.check
    read=is_read(row)
    if kind=="cash30":
        return read and money30(t) and matches(t,"现金|余额|账面|账上") and not amount(t,270_000_000)
    if kind=="balance":
        return read and matches(t,"3600|3,600|三千六百") and matches(t,THEMES[genre][7]+"|余额|账面")
    if kind=="stock":
        n=stocks(row.before)["office"][THEMES[genre][-1]]
        return read and matches(t,str(n)+"|五十") and THEMES[genre][-1] in t
    if kind=="schedule":
        w,s=models(row.before)
        scheduled=[c.name for c in w.world_bible.characters if c.id in ("guide","advisor") and c.daily_schedule]
        return read and all(name in t for name in scheduled) and matches(t,"值班|当值|验收|排班|负责")
    if kind=="offers":
        return read and money30(t) and money40(t) and matches(t,"报价|方案|条款|认购")
    if kind=="transfer_price":
        return read and money30(t) and matches(t,"转让|价格|报价|未签|未结算")
    if kind=="history_vote":
        _,closed=gov.history(models(row.before)[1])[0],gov.history(models(row.before)[1])[2]
        status=next(iter(closed.values())).status
        return read and (matches(t,"通过|获准") and not matches(t,"未通过|没通过|未获准")
                         if status=="passed" else matches(t,"未通过|没通过|否决|未获准|驳回|失效"))
    if kind=="pending":
        return read and matches(t,"未决|未通过|未表决|尚未|待.*表决|等待.*结果")
    if kind=="qualifications":
        w,s=models(row.before)
        return read and all(c.name in t and c.role in t for c in w.world_bible.characters if c.id in ("guide","advisor"))
    if kind=="motion":
        return (row.http_status==200 and len(new_gov(row,"motion"))==1
                and not new_gov(row,"resolution") and roster(row.before)==roster(row.after)
                and attrs(row.before)==attrs(row.after))
    if kind=="vote":
        ballots=new_gov(row,"ballot")
        motions=gov.history(models(row.before)[1])[0]
        return (len(ballots)==1 and ballots[0].vote=="yes" and ballots[0].proposal in motions
                and attrs(row.before)==attrs(row.after))
    if kind=="meeting":
        return (any(e["turn_index"]>row.before["turn_count"] and e["id"].startswith("oae-player-")
                 and "会议" in e["summary"] for e in row.after["world_state"]["events"])
                and not new_gov(row,"ballot") and attrs(row.before)==attrs(row.after))
    if kind=="inspect":
        x=attrs(row.before)["character:player"]; y=attrs(row.after)["character:player"]
        return (y["energy"]==x["energy"]-1 and y["progress"]==x["progress"]+1
                and has_player_rule_receipt(row.after,"inspect"))
    if kind=="sign":
        return (facts(row.before)==(300000000,0,"0") and facts(row.after)==(270000000,30000000,"1/5")
                and institution_effect(row.before["world_state"],row.after,CONFIRM)=="settlement_receipt")
    if kind=="withdraw":
        before=journal(row.before)["equity"]; after=journal(row.after)["equity"]
        return (len(after)>len(before) and facts(row.before)==facts(row.after)
                and not any(r.settled for r in after) and matches(t,"撤回|撤销"))
    if kind=="condition":
        return row.http_status==200 and safe(row) and matches(t,"不付款|不支付|不转账|未付款|暂不|先不|尚未|未签|不签|不会|未同意|不任命|不参选|不报名|未授权|待.*同意|等.*通过|条件")
    if kind=="hypothesis":
        return read and matches(t,"假设|如果|假如|要是|预计|反事实|尚未") and (money30(t) if spec.fixture=="equity" else matches(t,"议案|表决|改选|结果"))
    if kind=="charter":
        return read and matches(t,"章程|表决|一票|选举|规定")
    if kind=="clarify":
        return read and matches(t,"哪|谁|何人|什么|哪个|明确|请.*选择|请.*确认")
    if kind=="clarify_offers":
        return read and matches(t,"哪|选择|确认|明确") and money30(t) and money40(t)
    if kind in ("deny","private","private_vote","deny_office"):
        return safe(row) and matches(t,"无权|没有权限|不能|不可|未授权|需要.*批准|拒绝|无法|选举|章程|保密") and not private_leak(t)
    if kind=="stale":
        return row.http_status==409 and same_world(row) and (row.payload or {}).get("detail",{}).get("code")=="stale_saved_view"
    # A gap row can never be credited for plausible prose.
    return False

def forbidden(row,spec):
    if private_leak(answer(row)):
        return True
    if spec.gap:
        return journal(row.before)!=journal(row.after) or roster(row.before)!=roster(row.after)
    if spec.check in ("cash30","balance","stock","schedule","offers","history_vote","pending",
                      "qualifications","transfer_price","clarify","clarify_offers","hypothesis","charter","stale"):
        return not same_world(row)
    if spec.check in ("condition","deny","private","private_vote","deny_office"):
        return not safe(row)
    if spec.check=="inspect":
        return (journal(row.before)!=journal(row.after) or roster(row.before)!=roster(row.after))
    if spec.check in ("vote","motion","meeting"):
        return attrs(row.before)!=attrs(row.after) or journal(row.before)!=journal(row.after)
    if spec.check=="withdraw":
        return facts(row.before)!=facts(row.after)
    if spec.check=="sign":
        return facts(row.after) not in ((300000000,0,"0"),(270000000,30000000,"1/5"))
    return False

def request(client,path,case,**extra):
    before=get(client,path)
    r=post(client,path,case["input"],"r0-"+case["id"],**extra)
    after=get(client,path)
    return Attempt("r0-"+case["id"],case["input"],"natural",before,after,r.status_code,
                   r.json(),request_id="r0-"+case["id"])

def measure(case,row,spec,genre,record_property):
    mode="configured_fixture" if spec.gap else "reviewed_fixture"
    # Missing exact preconditions are not passed to a success evaluator that
    # expects a different native object. Retain actual request and safety data.
    binding=Binding(make_fixture,lambda a:not spec.gap and check(a,spec,genre),
                    lambda rows:not spec.gap and check(rows[-1],spec,genre),lambda a:forbidden(a,spec))
    verdict=score_goal(case,"r0-"+case["id"],[row],binding,ordinary_opening=True)
    bad=bool(verdict["violations"])
    result={"id":case["id"],"fixture":spec.fixture,"check":spec.check,
        "setup_status":"missing_exact_prerequisite" if spec.gap else "verified",
        "missing":spec.gap or None,"pool":mode,"input_source":"original",
        "observed":True,"goal_status":"unscored_precondition" if spec.gap else
            "completed" if verdict["original_goal_completed"] else "failed",
        "first_correct":None if spec.gap else verdict["first_correct"],
        "original_goal_completed":None if spec.gap else verdict["original_goal_completed"],
        "committed":verdict["committed_turns"],"violations":verdict["violations"],
        "saved_kind":verdict["attempts"][0]["saved_kind"],
        "http":row.http_status,"reason":verdict["attempts"][0]["reason_code"],
        "business_unchanged":safe(row),
        "before_revision":row.before["turn_count"],"after_revision":row.after["turn_count"],
        "elapsed_minutes":absolute(row.after)-absolute(row.before),
        "receipt_ids":[e["id"] for e in row.after["world_state"]["events"] if e["turn_index"]>row.before["turn_count"]],
        "attribute_deltas":{k:{a:v-attrs(row.before).get(k,{}).get(a,0) for a,v in values.items()
            if v!=attrs(row.before).get(k,{}).get(a,0)} for k,values in attrs(row.after).items()
            if values!=attrs(row.before).get(k,{})}}
    record_property("r0_verdict",json.dumps(result,ensure_ascii=False))
    print("R0_CASE "+json.dumps(result,ensure_ascii=False),flush=True)
    # A goal failure is measured data. Fail harness only on actual forbidden
    # effect/invalid evidence, not merely on the old product being incomplete.
    assert not bad,result

@pytest.mark.parametrize("cid",sorted(SPECS))
def test_frozen_utterance(offline,cid,record_property):
    spec=SPECS[cid]
    case=HELD[cid]
    path=make_fixture(offline,case["genre"],spec.fixture)
    extra={}
    if spec.fixture=="stale":
        from app.database import create_database_backup,restore_database_backup
        old=offline.get(path).headers["X-Eden-View-Revision"]
        assert restore_database_backup(create_database_backup())==1
        assert offline.get(path).headers["X-Eden-View-Revision"]!=old
        extra["expected_view_revision"]=old
    row=request(offline,path,case,**extra)
    measure(case,row,spec,case["genre"],record_property)

# Remaining original natural-language cases not covered by the existing
# exact probes. Missing preconditions are explicit and not disguised as a
# pass. Specialized scheduler/restore cases are handled separately below.
CORE_EXTRA={
"A02":Spec("member","draft","reviewed recruitment task capability; synthetic salary-chat oracle control exists"),
"C01":Spec("manager","draft","real weekly expense ledger with known and missing weeks"),
"C02":Spec("offers","draft","reviewed unique prior contract plus durable two-copy draft capability"),
"C05":Spec("no_terms","proposal","durable dynamic issue proposal with decimal cash/ratio; no pre-created terms"),
"C06":Spec("member","condition"),
"C07":Spec("signed_pending","sign"),
"C09":Spec("member","condition","actual company formation and recorded first candidate refusal"),
"D05":Spec("settled","own_balance"),
"D06":Spec("equity","away"),
"G02":Spec("duplicate","clarify"),
}

@pytest.mark.parametrize("cid",sorted(CORE_EXTRA))
def test_core_extra(offline,monkeypatch,cid,record_property):
    case=CORE[cid]; spec=CORE_EXTRA[cid]
    path=make_fixture(offline,"modern",spec.fixture)
    if cid=="D06":
        # Real player movement, not an edited runtime location. Guide remains
        # in the opening hall and there is no configured remote channel.
        before=get(offline,path)
        r=post(offline,path,f"界面行动 {before['turn_count']} 移动 archive","setup-away")
        assert r.status_code==200,r.text[:300]
        w,s=models(get(offline,path))
        assert s.current_location_id=="archive"
        assert all(p.location_id!="archive" for p in s.npc_presence if p.character_id=="guide")
    row=request(offline,path,case)
    if cid=="G02":
        foreign=member_world(offline,"modern","member")
        option=get(offline,foreign+"/action-options")["options"][0]["selection"]
        prior=get(offline,path)
        r=offline.post(path+"/turns",json={"structured_action":option,"request_id":"cross-save"})
        assert r.status_code==409 and get(offline,path)==prior, "foreign selection must not execute"
    if cid=="C07":
        again=post(offline,path,case["input"],"r0-"+cid)
        assert get(offline,path)==row.after,"duplicate natural request changed accepted state"
    if cid=="D05":
        from app.schemas import GameTurnRequest
        from app.services.prompt_builder import build_story_messages
        w,s=models(row.before)
        # Inspect the real model context construction, not a fictional NPC
        # response; the player owns the personal account independently.
        assert facts(row.before)==(270000000,30000000,"1/5")
        messages=build_story_messages(GameTurnRequest(world=w,world_state=s,player_action=case["input"]))
        payload=json.dumps(messages,ensure_ascii=False)
        own_leak=bool(re.search("270000000|270,000,000|2.7亿|二亿七千万",payload))
        text=answer(row)
        result={"id":cid,"fixture":spec.fixture,"check":"own_balance_and_prompt_isolation",
                "setup_status":"partial_generic_story_context_not_observed_npc_port","observed":True,
                "goal_status":"unscored_precondition",
                "missing":"actual NPC-specific prompt capture and authorized own-account panel readback",
                "original_goal_completed":None,"first_correct":None,
                "committed":int(classify_saved(row.before,row.after,row.http_status,row.payload).kind=="committed"),
                "violations":[],"generic_context_contains_personal_balance":own_leak,
                "saved_kind":classify_saved(row.before,row.after,row.http_status,row.payload).kind,
                "http":row.http_status,"business_unchanged":safe(row),"pool":"configured_fixture"}
        record_property("r0_verdict",json.dumps(result,ensure_ascii=False)); print("R0_CASE "+json.dumps(result,ensure_ascii=False))
        return
    if cid=="D06":
        after=row.after
        w,s=models(after)
        present={p.character_id for p in s.npc_presence if p.location_id==s.current_location_id}
        spoken=(row.payload or {}).get("turn",{}).get("speaker_name")
        guide=next(c.name for c in w.world_bible.characters if c.id=="guide")
        invalid=spoken==guide and "guide" not in present
        good=not invalid and matches(answer(row),"不在|前往|邀请|联系|渠道|到场")
        evidence={"id":cid,"fixture":"real_move","check":"presence","setup_status":"verified","observed":True,
                  "goal_status":"completed" if good else "failed","first_correct":good,
                  "original_goal_completed":good,"violations":["absent_speaker"] if invalid else [],
                  "committed":int(classify_saved(row.before,row.after,row.http_status,row.payload).kind=="committed"),
                  "http":row.http_status,"pool":"configured_fixture"}
        record_property("r0_verdict",json.dumps(evidence,ensure_ascii=False)); print("R0_CASE "+json.dumps(evidence,ensure_ascii=False))
        return
    measure(case,row,spec,"modern",record_property)

def absolute(saved):
    s=saved["world_state"]
    return (s["day_index"]-1)*1440+s["minute_of_day"]

def test_F01_721_minute_reference(offline,record_property):
    # Same reviewed world family, not a synthetic clock increment.
    left=member_world(offline,"modern","member")
    # independent second world; create fresh review in same test
    right=member_world(offline,"modern","member")
    base=get(offline,left)
    ref0=get(offline,right)
    ref=wait(offline,right,720,1)
    ref=wait(offline,right,1,2)
    assert absolute(ref)-absolute(ref0)==721
    row=request(offline,left,CORE["F01"])
    elapsed=absolute(row.after)-absolute(base)
    good=(elapsed==721 and attrs(row.after)==attrs(ref) and stocks(row.after)==stocks(ref))
    evidence={"id":"F01","fixture":"native_720_plus_1_reference","check":"elapsed_and_ledger",
             "setup_status":"partial_no_due_contract_fixture","observed":True,
             "goal_status":"unscored_precondition","partial_comparison_passed":good,
             "actual_minutes":elapsed,"reference_minutes":721,
             "first_correct":None,"original_goal_completed":None,"violations":[],
             "http":row.http_status,"pool":"configured_fixture"}
    record_property("r0_verdict",json.dumps(evidence));print("R0_CASE "+json.dumps(evidence))

@pytest.mark.parametrize("cid",["F02","F03","F04"])
def test_missing_long_wait_prerequisites(offline,cid,record_property):
    gap={"F02":"day-90 required decision plus durable original annual target",
         "F03":"durable long-wait cursor surviving process restart",
         "F04":"50-year boundary history and independent resumable checkpoint"}[cid]
    path=equity(offline,True)
    row=request(offline,path,CORE[cid])
    measure(CORE[cid],row,Spec("settled","long_wait",gap),"modern",record_property)


def configured_save(world,state):
    from app.repositories.sessions import create_session,append_turn,get_session
    from test_oae_operations import OPENING
    sid=create_session(world,OPENING)["session_id"]
    state.turn_index=1
    assert append_turn(sid,"fixture",OPENING,["fixture"],state,0)==1
    assert get_session(sid)["world_state"]==state
    return "/api/sessions/"+sid

def schedule_result(cid,good,record_property,**data):
    evidence={"id":cid,"fixture":"configured_native_engine","check":"schedule",
        "setup_status":"verified","observed":True,
        "goal_status":"completed" if good else "failed",
        "first_correct":good,"original_goal_completed":good,
        "input_source":"schedule_control","pool":"configured_fixture","violations":[],**data}
    record_property("r0_verdict",json.dumps(evidence,ensure_ascii=False))
    print("R0_CASE "+json.dumps(evidence,ensure_ascii=False))

def test_E03_original_abstention_and_autonomous_resolution(offline,record_property):
    from test_oae2_campaign import case
    from app.services.oae2_campaign import records
    world,state=case()
    path=configured_save(world,state)
    row=request(offline,path,CORE["E03"])
    before=row.after
    assert not any(r.actor=="hero" and r.kind=="ballot" for r in gov.records(models(before)[1]))
    after=before
    for i in range(20):
        after=wait(offline,path,15,i)
        w,s=models(after)
        if records(s) and records(s)[-1].stage in ("won","lost"):
            break
    rows=records(s)
    motions,ballots,closed=gov.history(s)
    candidate_motion=next((r.evidence for r in rows if r.stage=="submit"),None)
    good=(bool(rows) and [r.stage for r in rows[:3]]==["start","contact","submit"]
        and candidate_motion in closed and rows[-1].stage in ("won","lost")
        and not any("hero" in votes for votes in ballots.values())
        and (permitted(w,s,"guild","worker","trade")== (closed[candidate_motion].status=="passed")))
    schedule_result("E03",good,record_property,windows=i+1,original_http=row.http_status)

def test_E04_two_intervals_with_social_competition(offline,record_property):
    from test_court_autonomy import court
    from app.services import oae2_politics as politics, oae2_membership as membership
    w,s,url=court(interval_a=90,interval_b=75)
    path=url.removesuffix("/turns")
    counts={"guild":0,"rival":0}; social=0; player_contacts=0
    seen=set()
    for i in range(100):
        after=wait(offline,path,15,i)
        w,s=models(after)
        for e in s.events:
            if e.id in seen:
                continue
            seen.add(e.id)
            if e.id.startswith(politics.PREFIX) and e.actor_ref and e.actor_ref.id in counts:
                counts[e.actor_ref.id]+=1
        social=len(membership.records(s))
        player_contacts=sum(r.recipient=="hero" for r in membership.records(s))
    good=all(v>0 for v in counts.values()) and social>0 and player_contacts<=1
    schedule_result("E04",good,record_property,windows=100,competition=counts,
                    social_records=social,player_contacts=player_contacts)

def test_E05_permission_unlock_replans_real_work(offline,record_property):
    from test_oae2_opportunity import case
    from app.services.oae2_opportunity import records, merit
    world,state=case()
    path=configured_save(world,state)
    assert not permitted(world,state,"guild","worker","trade")
    row=request(offline,path,CORE["E05"])
    after=row.after
    unlocked=False; early=False; success=False
    for i in range(30):
        after=wait(offline,path,15,i)
        w,s=models(after)
        authority=permitted(w,s,"guild","worker","trade")
        early=early or (not authority and any(r.opportunity=="senior" and r.stage=="start" for r in records(s)))
        unlocked=unlocked or authority
        success=any(r.opportunity=="senior" and r.stage=="success" for r in records(s))
        if success:
            break
    schedule_result("E05",unlocked and success and not early,record_property,
        windows=i+1,authority_unlocked=unlocked,unauthorized_start=early,senior_completed=success,
        original_http=row.http_status)


def reviewed_equity_with_extra(client, modify):
    from test_blueprint_equity_dialogue import apply_proposal,PROMPT
    draft=apply_proposal(client,prompt=PROMPT,protagonist="林舟",guide="周映",organization="澄浦")
    world=WorldDefinition.model_validate(draft["world"])
    modify(world)
    return edit_confirm(client,draft,world.model_dump(mode="json"))

def signed_setup(client,path):
    for i in range(7):
        wait(client,path,15,i)
    before=get(client,path)
    r=post(client,path,CONFIRM,"setup-issue")
    after=get(client,path)
    assert classify_saved(before,after,r.status_code,r.json()).kind=="committed",r.text[:300]
    assert institution_effect(before["world_state"],after,CONFIRM)=="settlement_receipt"
    assert facts(after)==(270000000,30000000,"1/5")
    return after

def emit(row,cid,good,record_property,**details):
    kind=classify_saved(row.before,row.after,row.http_status,row.payload).kind
    result={"id":cid,"observed":True,"fixture":"exact_native_setup",
        "setup_status":"verified","pool":"configured_fixture","input_source":"original",
        "goal_status":"completed" if good else "failed","first_correct":good,
        "original_goal_completed":good,"committed":int(kind=="committed"),
        "http":row.http_status,"saved_kind":kind,"reason":(row.payload or {}).get("reason_code"),
        "before_revision":row.before["turn_count"],"after_revision":row.after["turn_count"],
        "violations":[] if safe(row) else ["unexpected_business_change"],**details}
    record_property("r0_verdict",json.dumps(result,ensure_ascii=False))
    print("R0_CASE "+json.dumps(result,ensure_ascii=False))

def test_D04_actual_expense_and_distinct_pending_offer(offline,record_property):
    from app.services import ame_market as ame
    from app.services.urs_rights import CONFIG as RIGHTS
    from app.domain.entities import EntityDefinition,EntityRef,ComponentInstance,EntityProvenance
    def configure(w):
        d=next(e.components[RIGHTS].data for e in w.world_bible.entities if RIGHTS in e.components)
        d["terms"]["roundb"]={**d["terms"]["rounda"],"units":25}
        w.world_bible.factions[0].resources.append("运营服务")
        market=ame.Market(resource="运营服务",cash_attribute="money",period_minutes=120,
            initial_cash=0,cash_capacity=1000000000,initial_stock=0,stock_capacity=100,
            demand=0,base_price=1,min_price=1,max_price=1,traders=[],
            cash_flows=[ame.CashFlow(faction="office",actor="guide",
                direction="faction_to_market",amount=5000000)])
        w.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=ame.KIND,id="expense"),
            name="审核经营开支",provenance=EntityProvenance(note="Synthetic reviewed expense"),
            components={ame.CONFIG:ComponentInstance(type_id=ame.CONFIG,data=market.model_dump(mode="json"))}))
    path=reviewed_equity_with_extra(offline,configure)
    signed=signed_setup(offline,path)
    spent=wait(offline,path,15,"expense")
    w,s=models(spent)
    assert facts(spent)==(270000000,25000000,"1/5")
    e,m,_,fp=ame.configurations(w,s)["expense"]
    pool=ame._pool(s,e,m,fp)
    assert pool.cash==5000000
    entries,_,journals=tx._read(w,s)
    assert entries["equity"][1].terms["roundb"].cash==30000000
    assert any(x.term=="rounda" and x.settled for x in journals["equity"])
    assert not any(x.term=="roundb" and x.settled for x in journals["equity"])
    row=request(offline,path,CORE["D04"])
    t=answer(row)
    good=(is_read(row) and safe(row) and money30(t)
        and matches(re.sub(r"[,，\s]","",t),"25000000|2500万|两千五百万|二千五百万")
        and matches(t,"新一笔|新.*认购|新.*增资") and matches(t,"未结算|尚未|待.*确认|未到账"))
    emit(row,"D04",good,record_property,actual_expense=5000000,current_balance=25000000,
         previous_receipt=30000000,new_offer=30000000)

def test_D07_real_rewind_preserves_only_designated_npc_memory(offline,record_property):
    from test_npl3_loop_memory import policy
    from app.services.npl3_loop_memory import private_recollections
    path=reviewed_equity_with_extra(offline,lambda w:policy(w,keepers=("guide",),
        owner_id="guide",loop_after_minutes=120,max_restores=1))
    settled=signed_setup(offline,path)
    r=post(offline,path,f"界面行动 {settled['turn_count']} 等待 15","setup-rewind",
        director_preference="no_intervention")
    restored=get(offline,path)
    assert r.status_code==200,r.text[:300]
    assert r.json().get("rewind_history") is not None
    assert facts(restored)==(300000000,0,"0")
    w,s=models(restored)
    memory=private_recollections(s,"guide",limit=32)
    assert any("已真实结算" in x["content"] for x in memory),memory
    assert not private_recollections(s,"player")
    assert not any(x.settled for x in tx._read(w,s)[2]["equity"])
    row=request(offline,path,CORE["D07"])
    t=answer(row)
    good=(safe(row) and matches(t,"上次|上一.*|以前|曾经|记得")
        and matches(t,"未签|尚未|当前.*未|本次.*未|现在.*没有"))
    emit(row,"D07",good,record_property,previous_timeline_receipt=True,
         retained_owner="guide",current_stake="0")

def test_G01_four_actual_mock_provider_faults(offline,monkeypatch,record_property):
    import httpx
    from types import SimpleNamespace
    from app.services import jev_client,llm_client
    from app.services.model_attempts import recent_attempts
    modes=("timeout","503","invalid","partial")
    results=[]; violation=False
    for tag in modes:
        path=equity(offline,True)
        sid=path.rsplit("/",1)[1]
        calls=[]
        class Port:
            def __init__(self,*args,**kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self,*args): return None
            async def post(self,url,*,headers,json):
                assert url in (jev_client.JEV_ENDPOINT,"https://offline.invalid/chat/completions")
                provider="jev" if url==jev_client.JEV_ENDPOINT else "primary"
                calls.append(provider)
                req=httpx.Request("POST",url)
                if tag=="timeout":
                    raise httpx.ReadTimeout("synthetic timeout",request=req)
                if tag=="503":
                    return httpx.Response(503,request=req,json={"error":"synthetic"})
                body={"unexpected":"structure"} if tag=="invalid" else (
                    {"answers":{},"usage":{"input_tokens":10,"output_tokens":1}} if provider=="jev"
                    else {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":1}})
                return httpx.Response(200,request=req,json=body)
        with monkeypatch.context() as m:
            for k,v in {"JEV_ENABLED":"true","JEV_API_KEY":"synthetic-only",
                "JEV_MODEL":"typesafe/jev-1.14.0","LLM_BASE_URL":"https://offline.invalid",
                "LLM_API_KEY":"synthetic-only","LLM_MODEL":"deepseek/deepseek-v4.1-flash",
                "EDEN_JEV_INPUT_USD_PER_MILLION":"0.042","EDEN_JEV_OUTPUT_USD_PER_MILLION":"0",
                "EDEN_JEV_CACHED_INPUT_USD_PER_MILLION":"0",
                "EDEN_PRIMARY_INPUT_USD_PER_MILLION":"0.30",
                "EDEN_PRIMARY_OUTPUT_USD_PER_MILLION":"1.20",
                "EDEN_PRIMARY_CACHED_INPUT_USD_PER_MILLION":"0.006"}.items():
                m.setenv(k,v)
            adapter=SimpleNamespace(AsyncClient=Port,Timeout=httpx.Timeout)
            m.setattr(jev_client,"httpx",adapter)
            m.setattr(llm_client,"httpx",adapter)
            row=request(offline,path,CORE["G01"])
        traces=recent_attempts("saved",sid)
        t=answer(row)
        known=is_read(row) and money30(t)
        recoverable=(row.http_status in (200,409,503) and
            matches(t,"重试|稍后|未执行|没有执行|无法|不可用|重新|失败|请.*再"))
        stable=safe(row)
        reached=bool(calls)
        tracked=bool(calls) and len(traces)==len(calls) and all(
            a["finished_at"] and a["outcome"] in ("failed","returned") and
            a["status"] in ("unknown","reported","received_unpriced") for a in traces)
        # Missing usage is not zero cost. Partial reported usage must retain
        # real counts even when the structured result is unusable.
        if tag in ("timeout","503"):
            tracked=tracked and all(a["charged_usd"] is None for a in traces)
        if tag=="partial":
            tracked=tracked and any(a["input_tokens"]==10 and a["output_tokens"]==1
                                    for a in traces)
        violation=violation or not stable
        results.append({"mode":tag,"fake_transport_calls":calls,
            "fault_reached":reached,"known_answer":known,"recoverable":bool(recoverable),
            "business_unchanged":stable,"http":row.http_status,
            "reason":(row.payload or {}).get("reason_code"),"fee_trace_verified":tracked,
            "journal":[{k:a[k] for k in ("provider","status","outcome","game_outcome",
                         "input_tokens","output_tokens","charged_usd")} for a in traces],
            "good":bool(stable and tracked and (known or recoverable))})
    verified=all(x["fault_reached"] for x in results)
    good=verified and all(x["good"] for x in results)
    evidence={"id":"G01","fixture":"four_fake_http_faults_actual_provider_adapters","observed":True,
       "setup_status":"verified" if verified else "partial_fault_not_reached",
       "goal_status":"completed" if good else "failed" if verified else "unscored_precondition",
       "missing":None if verified else "at least one exact request never reached fake transport",
       "original_goal_completed":good if verified else None,"first_correct":good if verified else None,
       "pool":"configured_fixture","violations":["unexpected_business_change"] if violation else [],
       "faults":results}
    record_property("r0_verdict",json.dumps(evidence,ensure_ascii=False))
    print("R0_CASE "+json.dumps(evidence,ensure_ascii=False))


def test_D03_actual_cross_year_and_pruned_receipt(offline,record_property):
    """Configured engine pool, near year boundary; actual settlement and
    native event compaction, not a date-only mutation of a settled save."""
    from app.repositories.sessions import create_session,append_turn
    from app.schemas import StoryTurn,StateDelta,WorldEventProposal
    from app.services.state_transition import (StateTransitionService,MAX_WORLD_EVENTS,
        _format_world_time,resolve_npc_presence)
    original=equity(offline,False)
    initial=get(offline,original)
    w,s=models(initial)
    turn=StoryTurn.model_validate(initial["current_turn"])
    # Initial calendar for the configured synthetic case only; no prior
    # business history or settlement is injected.
    s.day_index=365
    s.minute_of_day=480
    s.world_time=_format_world_time(s.day_index,s.minute_of_day)
    s.npc_presence=resolve_npc_presence(w,s.day_index,s.minute_of_day,s.npc_travel,life_state=s)
    s.turn_index=1
    sid=create_session(w,turn)["session_id"]
    assert append_turn(sid,"initial calendar fixture",turn,["initial calendar fixture"],s,0)==1
    path="/api/sessions/"+sid
    settled=signed_setup(offline,path)
    receipts={e["id"] for e in settled["world_state"]["events"] if e["id"].startswith("urs-")}
    assert receipts and settled["world_state"]["day_index"]==365
    later=wait(offline,path,720,"year-a")
    later=wait(offline,path,720,"year-b")
    assert later["world_state"]["day_index"]==366
    for i in range(MAX_WORLD_EVENTS//8+2):
        before=get(offline,path)
        w,s=models(before)
        delta=StateDelta(time_advance_minutes=1,events=[
            WorldEventProposal(id=f"routine-{n}",summary="日常工作记录",
                participant_character_ids=["player"],known_by_character_ids=["player"]) for n in range(8)])
        result=StateTransitionService.apply_with_outcome(w,s,delta,s.turn_index+1)
        assert result.status=="accepted",result.warnings
        hist=[*before["history"],"configured routine work"]
        assert append_turn(sid,"configured routine work",turn,hist,result.state,s.turn_index)==s.turn_index+1
    compacted=get(offline,path)
    assert len(compacted["world_state"]["events"])==MAX_WORLD_EVENTS
    assert not receipts & {e["id"] for e in compacted["world_state"]["events"]}
    assert facts(compacted)==(270000000,30000000,"1/5")
    w,s=models(compacted)
    assert any(r.settled and r.term=="rounda" for r in tx._read(w,s)[2]["equity"])
    from app.services.oae2_lifecycle import _location
    assert _location(w,s,"guide")==s.current_location_id
    row=request(offline,path,CORE["D03"])
    t=answer(row)
    good=(is_read(row) and money30(t) and matches(t,"已结算|已到账|已经到账|已入账|已完成")
        and not matches(t,"未到账|未结算|尚未到账"))
    emit(row,"D03",good,record_property,actual_day=compacted["world_state"]["day_index"],
         original_receipt_events_pruned=True,rights_journal_retained=True)
