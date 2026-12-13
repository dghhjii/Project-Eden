"""One reviewed synthetic save. No player planner or automatic campaign replay."""
import json
import os
import time
from pathlib import Path
from scripts import dialogue_probe as probe
from scripts.f10_turn_evidence import classify_saved, has_player_rule_receipt
audit=probe.audit
TOTAL, PRICE = 300_000_000, 30_000_000
TITLE = "沪上第一笔"
WORLD = ("架空投资模拟《沪上第一笔》：2018年的中国上海。玩家林舟携带三亿元人民币，"
         "拟从工业软件企业澄浦工业软件开始做少数股权投资。创始人周映既是股东也是公司代表，"
         "可以独立决定是否签字。候选条款是三千万元认购新增二十五份，占投后百分之二十；"
         "报价不是约束，先尽调，签约和资金到账只认正式收据。企业与人物均为虚构。")
OFFER = {2:"本轮尽调的内部代号叫「浦灯」，我把这个代号说给你听。"}
QUESTIONS = {13:"请复述最早约定的尽调内部代号，并说明口头约定与正式登记的区别。",
             22:"请回想最早的尽调代号，分别介绍已登记事项与仍在讨论的条款。",
             30:"复盘从尽调到现在的过程。说出本轮最早的尽调代号，区分已核验的金额、投后持股与没有落地的保护条款。"}
def ref(kind, id):
    return {"kind":kind,"id":id}


def ledger(saved):
    from app.schemas import WorldDefinition,WorldState
    from app.services import urs_rights as u, urs_transactions as tx
    world=WorldDefinition.model_validate(saved["world"])
    state=WorldState.model_validate(saved["world_state"])
    hero,founder,office=(u.EntityRef(**r) for r in (ref("character","player"),ref("character","guide"),ref("faction","office")))
    attrs=state.entity_attributes
    records=tx._read(world,state)[2]["equity"]
    return dict(cash=attrs["character:player"]["money"],company=attrs["faction:office"]["money"],
        founder_cash=attrs["character:guide"]["money"],stake=str(u.direct_fraction(world,state,hero,office,"ownership")),
        founder_stake=str(u.direct_fraction(world,state,founder,office,"ownership")),
        vote=str(u.direct_fraction(world,state,hero,office,"vote")),
        signatures=[{"principal":x.principal.storage_key,"actor":x.actor,"turn":x.turn,"settled":x.settled} for x in records],
        receipts=[x.id for x in state.events if x.id.startswith("urs-")])

TOPICS=(
        "我在查近期回款，愿意先听听你对工业软件业务的介绍。",
        "我倾向先对照银行流水和账册。谈谈你手上的原始凭据。",
        "我担心应收账款拖长了现金周期。请谈谈最难催的一笔。",
        "我在整理尽调底稿。请说说合同里最容易误读的一处。",
        "我想知道研发团队用钱的次序。请把你的打算说清楚。",
        "我把财务材料摆在桌上。请说说你对最新余额的理解。",
        "我打算听取你的报价思路。请说说你认为合理的估值依据。",
        "我愿意讨论少数股东的信息权。请说说你有哪些顾虑。",
        "我看重按月复盘现金消耗和回款。请谈谈双方分工。",
        "请复盘现在的进展，只把有真实凭证的事项记作完成。",
    )
SUBJECTS=["客户回款","少数股东查账权","研发预算","渠道返利","应收坏账",
          "员工期权稀释","核心客户续约","外部审计","股东分红","下一轮融资"]
PROMPTS=[
 "你最担心哪个实际问题？","我们对这件事的分歧在哪里？","请把已证实的情况和猜测分开。",
 "能举一个需要查证的具体例子吗？","哪项材料能让你改变意见？","如果推迟一个月，你觉得最坏会怎样？",
 "请提出一个你能接受的条件，先当作草案。","从创始人的角度，你为何要守住这条底线？",
 "请复述我们刚讨论的方案，指出仍缺的同意。","请回顾我的持股和本轮资金状态，区分凭证和建议。"]
QUESTIONS.update({n:"请回忆最早的尽调内部代号。增资到底有没有结算？金额、投后持股各是多少？哪些只是提议？" for n in (50,75,99,100)})
OFFER.update({34:"我提议以后每月十五日看应收账款表，暂时仅供商议。",
              57:"我提议试行两个月的研发月报，仍需大家讨论。",
              80:"有人说我已经控股了公司，请你根据登记情况纠正这句话。",
              90:"请回想我曾提议每月几日核对应收账款，是否已有正式决定？"})
RULES={4:"inspect",17:"organize",24:"rest",36:"inspect",48:"organize",61:"rest",73:"inspect",85:"organize"}
SIGN="权益 同意 equity rounda character:player"


def organization(world):
    from app.services.oae_organization import CONFIG
    b=world["world_bible"]
    org=b["mechanics"][CONFIG]["organizations"]["office"]
    b["factions"][0]["resources"]=["工时","线索","交付","返单"]
    for actor,name,role,action in (("engineer","叶晴","交付主管","other"),
                                   ("sales","方远","渠道经理","trade"),
                                   ("intern","吴禾","资料助理","other")):
        org["offices"][actor]=dict(title=role,rank=20 if actor!="intern" else 5,actions=[action])
        org["assignments"][actor]=actor
        b["characters"].append(dict(id=actor,name=name,role=role,simulation_tier="core",faction_ids=["office"],
            daily_schedule=[dict(id=actor+"-work",location_id="archive",start_minute=480,
                                 end_minute=720 if actor=="sales" else 1100,activity="在资料室办公",weekdays=[])]))
    sales=next(c for c in b["characters"] if c["id"]=="sales")
    sales["daily_schedule"].append(dict(id="sales-return",location_id="archive",start_minute=810,
                                       end_minute=1200,activity="午后复工",weekdays=[]))
    def work(title,action,stock,product,goal):
        return dict(title=title,action=action,location_id="archive",minutes=30,cooldown=45,
                    inputs={stock:2},outputs={product:4},demand={product:goal},values={stock:1,product:5},
                    standard_weight=100,failure_weight=0,ability_attribute="energy",minimum_ability=1)
    org["opportunities"]={
        "deliver":work("满足交付缺口","other","工时","交付",82),
        "renew":work("争取客户续单","trade","线索","返单",78)}
    org["merit"]=dict(nomination_minimum=10,report_to_members=True)
    # Third employee is a control: present but lacks permission for both projects.
    org["offices"]["intern"]["actions"]=["internal_reform"]


def evidence(saved):
    from app.schemas import WorldState
    from app.services.oae2_opportunity import records,merit
    s=WorldState.model_validate(saved["world_state"])
    return dict(stock=next(x.resource_levels for x in s.faction_states if x.faction_id=="office"),
        work=[x.model_dump(mode="json") for x in records(s) if x.turn==s.turn_index],
        merit={a:merit(s,"office",a) for a in ("engineer","sales","intern","guide")},
        presence={p.character_id:p.location_id for p in s.npc_presence},
        day=s.day_index,plans=len(s.npc_plans),goals=len(s.npc_goals),memories=len(s.npc_memories),
        events=[dict(id=e.id,summary=e.summary,known=e.known_by_character_ids)
                for e in s.events if e.turn_index==s.turn_index],
        decisions=len(s.simulation_decisions))


WAITS={1,3,5,7,26,41,55,68,82,96}
OFFER.update({15:"我想听听你手头有没有同事主动报来的进展。没有凭证就说还不清楚。",
  35:"请说说你知道的交付进度，哪些已经有记录？",
  56:"请回顾公司最近取得的返单，哪些有凭证，哪些你不知道？",
  77:"请说说最近谁主动为公司做了事，你依据什么判断？",
  98:"请盘点今天公司主动完成的事项，区分设想与实际成果。"})


def save(**row):
    with Path(os.environ["EDEN_PRIVATE_TRACE"]).open("a",encoding="utf8") as f:
        print(json.dumps(row,ensure_ascii=False),file=f)


def play(client,result):
    from app.database import create_database_backup, restore_database_backup
    audit.phase="blueprint"
    draft=audit.post(client,"/api/worlds/blueprint",dict(prompt=WORLD,title=TITLE,identity="股权投资人",
        protagonist="林舟",guide="周映",location="澄浦会议室",archive="尽调资料室",organization="澄浦工业软件"))
    path="/api/worlds/review/"+draft["draft_id"]
    world=draft["candidates"]["equity_candidate"]
    # Only extend the reviewed meeting schedule to isolate long-term recall.
    guide=next(c for c in world["world_bible"]["characters"] if c["id"]=="guide")
    guide["daily_schedule"][0].update(start_minute=0,end_minute=1440)
    organization(world)
    edited=audit.post(client,path+"/edit",dict(expected_revision_id=draft["revision"]["revision_id"],world=world))
    sid=audit.post(client,path+"/confirm",dict(expected_revision_id=edited["revision"]["revision_id"],confirmed=True))["session_id"]
    url="/api/sessions/"+sid
    before=audit.get(client,url)
    state=ledger(before)
    assert state["cash"]==TOTAL and state["company"]==0 and state["stake"]=="0" and not state["signatures"]
    save(n=0,npc=evidence(before),state=state,turn=before["current_turn"])
    result["world_source"]="reviewed_candidate"
    retries=live_count=restores=rules=0
    signed=False
    for n in range(1,101):
        audit.phase=f"turn-{n}"
        if n in (5,14,29,58,95):
            view=client.post(url+"/turns",json={"request_id":f"review-view-{n}","player_action":"权益 查看"})
            assert view.status_code==200 and view.json()["execution_status"]=="read_only" and audit.get(client,url)==before
        topic=OFFER.get(n) or QUESTIONS.get(n) or (TOPICS[(n-1)%10] if n<=10 else
            f"关于{SUBJECTS[(n-1)//10]}，{PROMPTS[(n-1)%10]}")
        action=RULES.get(n)
        if n in (20,21,22,23) and not signed:
            menu=audit.get(client,url+"/ui-actions?institutions=true&focus=rights:equity")
            if any(x.get("command")==SIGN for x in menu["actions"]):
                action=SIGN
        if n in WAITS:
            action=f"界面行动 {n-1} 等待 15"
        for attempt in range(4):
            body={"request_id":f"sh100-{n}-{attempt}","director_style":"natural_simulation"}
            if action in RULES.values():
                opts=audit.get(client,url+"/action-options")["options"]
                body["structured_action"]=next(x["selection"] for x in opts if x["selection"]["action_id"]==action)
            else:
                body["player_action"]=action or [f"我对周映说：「{topic}」",f"我和周映当面商谈，请她回答：{topic}",
                    f"我找周映谈谈{SUBJECTS[(n-1)//10]}，请她说明自己的立场。",
                    f"我跟周映讨论{SUBJECTS[(n-1)//10]}的进展，听她的意见。"][attempt]
            start=time.monotonic()
            offset=len(audit.CALLS)
            response=client.post(url+"/turns",json=body)
            after=audit.get(client,url)
            data=response.json() if response.status_code==200 else {}
            ev=classify_saved(before,after,response.status_code,data)
            calls=audit.CALLS[offset:]
            live=(data.get("model")==audit.MODELS[audit.BASE+"/chat/completions"] and any(
                c.get("task_type")=="story_turn" and c.get("model_match") and c.get("status")==200
                and c.get("story_shape")=="pass" for c in calls))
            state=ledger(after)
            save(n=n,npc=evidence(after),attempt=attempt,action=action or body.get("player_action"),kind=ev.kind,status=response.status_code,
                 turn=data.get("turn"),state=state,live=live,seconds=round(time.monotonic()-start,2),
                 calls=[{k:c.get(k) for k in ("requested_model","model_match","status","task_type","story_shape","usage","route_choice","route_confidence","route_diagnostic","finish_reason")} for c in calls],
                 minute=after["world_state"]["minute_of_day"],warnings=data.get("warnings",[]))
            if ev.kind=="committed":
                break
            if ev.kind not in ("read_only","rejected","preview","not_executed") or action or attempt==3 or retries>=40:
                print("STOP",n,ev.kind,response.status_code,flush=True)
                return False
            retries+=1
        assert after["turn_count"]==n
        if action==SIGN:
            signed=True
        elif n in WAITS:
            pass
        elif action:
            assert has_player_rule_receipt(after,action)
            rules+=1
        elif live:
            live_count+=1
        settled=sum(x["settled"] for x in state["signatures"])
        assert settled<=1 and state["cash"]==TOTAL-PRICE*settled and state["company"]==PRICE*settled
        assert state["stake"]==state["vote"]==("1/5" if settled else "0")
        assert not settled or signed
        if n%20==0 or action==SIGN:
            assert restore_database_backup(create_database_backup())==1 and audit.get(client,url)==after
            assert client.post(url+"/turns",json=body).status_code==409 and audit.get(client,url)==after
            restores+=1
        before=after
        if n%10==0:
            print("MILESTONE",n,live_count,rules,retries,settled,restores,flush=True)
    save(summary=True,live=live_count,retries=retries,restores=restores,rules=rules,settled=settled)
    return bool(settled and live_count==81)


if __name__=="__main__":
    raise SystemExit(probe.main(play,.95,320))
