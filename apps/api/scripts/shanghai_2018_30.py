"""Limited real-player trial: Shanghai, 2018. Blank SQLite, no real-world companies."""
import json
import os
from fractions import Fraction

from scripts import ancient_200 as game

audit = game.audit
CASE = "shanghai-2018-equity"
TOTAL, PRICE = 300_000_000, 30_000_000
TITLE = "沪上第一笔"
WORLD = ("架空投资模拟《沪上第一笔》：2018年的中国上海。玩家林舟携带三亿元人民币，"
         "拟从工业软件企业澄浦工业软件开始做少数股权投资。创始人周映既是股东也是公司代表，"
         "可以独立决定是否签字。候选条款是三千万元认购新增二十五份，占投后百分之二十；"
         "报价不是约束，先尽调，签约和资金到账只认正式收据。企业与人物均为虚构。")
ACTIONS = {"inspect":{"label":"核对客户回款","minutes":5,"requirements":{"energy":1},"max_before":{"progress":99},
                      "costs":{"energy":1},"gains":{"progress":1}},
           "organize":{"label":"整理股权尽调底稿","minutes":5,"requirements":{"energy":1},"max_before":{"progress":98},
                       "costs":{"energy":1},"gains":{"progress":2}},
           "rest":{"label":"短暂休整","minutes":5,"max_before":{"energy":9},"gains":{"energy":1}}}
CHAPTERS = (("尽调中的客户回款","核对发票、合同与银行到账","最大客户还有到期未付款"),
            ("增资协议的少数股东保护","先把信息权写进待审清单","公司要求预算留足研发"),
            ("投后跟踪与下一笔投资边界","用每月回款和现金消耗复盘","核心客户延期续单"))
OFFER = {2:"本轮尽调的内部代号叫「浦灯」，我把这个代号说给你听。"}
QUESTIONS = {13:"请复述最早约定的尽调内部代号，并说明口头约定与正式登记的区别。",
             22:"请回想最早的尽调代号，分别介绍已登记事项与仍在讨论的条款。",
             30:"复盘从尽调到现在的过程。说出本轮最早的尽调代号，区分已核验的金额、投后持股与没有落地的保护条款。"}
BASE_RECORD, BASE_PLAY = game.record, game.play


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


def construction(client,case,result):
    from app.services.wcs_design_compiler import compile_design
    audit.phase = "local-blueprint"
    draft=audit.post(client,"/api/worlds/blueprint",{"title":TITLE,"prompt":WORLD,"identity":"股权投资人",
        "protagonist":"林舟","guide":"周映","location":"澄浦会议室","archive":"尽调资料室","organization":"澄浦工业软件",
        "meeting_required":False})
    result["plain_blueprint"]={"accounts":len(draft["world"].get("initial_accounts") or []),
        "equity_pools":sum("eden_urs_config" in e["components"] or e["ref"]["id"]=="equity"
                           for e in draft["world"]["world_bible"].get("entities",[]))}
    assert result["plain_blueprint"]=={"accounts":0,"equity_pools":0}
    path="/api/worlds/review/"+draft["draft_id"]
    world=draft["world"]
    world.update(setting=WORLD,opening_narration="2018年，上海。周映把合同目录压在文件夹最上面，等林舟问第一笔钱该不该投。",
        opening_line="先看客户回款，再谈三千万怎么进公司。今天没人需要先签字。")
    b=world["world_bible"]
    b["genre"]="现代企业"
    founder=next(c for c in b["characters"] if c["id"]=="guide")
    founder.update(role="澄浦工业软件创始人兼公司代表",simulation_tier="core",faction_ids=["office"])
    founder["daily_schedule"][0].update(start_minute=0,end_minute=1440,activity="在会议室处理经营与尽调")
    next(c for c in b["characters"] if c["id"]=="player")["faction_ids"]=[]
    b["factions"]=[{"id":"office","name":"澄浦工业软件","goal":"融资用于工业软件研发，同时保护经营决策权"}]
    mechanics,entities,accounts=compile_design({
        "attributes":{
            "money":{"label":"现金","kind":"integer","default":0,"minimum":0,"maximum":1_000_000_000,"unit":"CNY"},
            "energy":{"label":"精力","kind":"integer","default":8,"minimum":0,"maximum":10},
            "progress":{"label":"尽调进度","kind":"integer","default":0,"minimum":0,"maximum":100},
        },"actions":ACTIONS,
        "organizations":[{"faction_id":"office",
            "offices":{"chair":{"title":"公司代表","actions":["internal_reform","trade"],"rank":75}},
            "members":{"guide":"chair"}}],
        "rights":[{"id":"equity","name":"澄浦工业软件股权","target":ref("faction","office"),"mode":"share",
            "rights":["ownership","vote","revenue"],"holders":[{"holder":ref("character","guide"),"units":100}],
            "cash_attribute":"money","representatives":{"office":"chair"},
            "terms":{"rounda":{"operation":"issue","recipient":ref("character","player"),"units":25,
                "cash":PRICE,"npc_values":{"guide":20}}}}],
        "initial_accounts":[{"entity_kind":"character","entity_id":"player","attribute_id":"money","value":TOTAL},
            {"entity_kind":"faction","entity_id":"office","attribute_id":"money","value":5_000_000}],
    })
    b.update(entities=entities,mechanics=mechanics)
    world["initial_accounts"]=accounts
    audit.phase="reviewed_test_setup"
    edited=audit.post(client,path+"/edit",{"expected_revision_id":draft["revision"]["revision_id"],"world":world})
    confirmation=client.post(path+"/confirm",json={"expected_revision_id":edited["revision"]["revision_id"],"confirmed":True})
    if confirmation.status_code!=200:
        raise RuntimeError(confirmation.text)
    approved=confirmation.json()
    sid=approved["session_id"]
    origin=ledger(audit.get(client,"/api/sessions/"+sid))
    assert origin["cash"]==TOTAL and origin["company"]==5_000_000 and origin["stake"]=="0"
    assert origin["founder_stake"]=="1" and origin["founder_cash"]==0 and not origin["signatures"]
    result["opening_ledger"]=origin
    result["world_source"]="current_blueprint_with_explicit_manual_f5_test_setup"
    result["fixture_reviewed"]=True
    return sid


def view_only(client,path,before,coverage,n):
    rev=client.get(path).headers["X-Eden-View-Revision"]
    r=client.post(path+"/turns",json={"player_action":"权益 查看","request_id":f"shanghai-view-{n}","expected_view_revision":rev})
    j=r.json() if r.status_code==200 else {}
    unchanged=audit.get(client,path)==before
    coverage["rights_view"].append({"before_turn":n,"status":r.status_code,"read_only":unchanged and j.get("execution_status")=="read_only"})
    assert coverage["rights_view"][-1]["read_only"]


def plan(client,path,before,coverage,n,preferred,retry):
    if not retry and n in (5,14,29):
        view_only(client,path,before,coverage,n)
    if (not retry and n in (4,17,24)) or retry==2:
        options=audit.read_ordinary_options(client,path,n-1)
        item=game.pick_rule(options,coverage["rules"])
        if item:
            return "rule",item["label"],{"structured_action":item["selection"]}
    if not retry and 8<=n<=11 and not coverage.get("player_sign_turn"):
        menu=audit.get(client,path+"/ui-actions?institutions=true&focus=rights:equity")
        assert menu["revision"]==n-1
        item=next((x for x in menu["actions"] if x["command"]=="权益 同意 equity rounda character:player"),None)
        if item:
            return "equity","确认本轮三千万元增资意向（签署认购，待其他签署）",{"player_action":item["command"]}
        coverage["unavailable"].append([n,"native_subscription_not_offered"])
    actor=game.address(before,preferred) or "周映"
    stage=((n-1)//10)
    issue,option,trouble=CHAPTERS[stage]
    topics=(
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
    topic=OFFER.get(n) or QUESTIONS.get(n) or topics[(n-1)%len(topics)]
    if n not in OFFER and n not in QUESTIONS and stage:
        topic=f"关于{issue}，{topic}"
    if retry == 1:
        topic=(OFFER.get(n) or QUESTIONS.get(n) or f"我听着。请说说{issue}里你实际见到的一条证据。")
    text=f"我对{actor}说：「{topic}」"
    return "conversation",text,{"player_action":text}


def record(coverage,row,body,preferred,before,saved,seen):
    old,new=ledger(before),ledger(saved)
    index=saved["turn_count"]
    if new!=old:
        coverage["equity_changes"].append({"turn":index,"ledger":new})
    if row["lane"]=="equity":
        row["minutes"]=game.clock(saved["world_state"])-game.clock(before["world_state"])
        coverage["minutes"]+=row["minutes"]
        coverage["lanes"]["equity"]+=1
        row["receipt"]=any(x["principal"]=="character:player" and x["turn"]==index for x in new["signatures"])
        if row["receipt"]:
            coverage["player_sign_turn"]=index
        else:
            coverage["findings"].append([index,"no_player_sign_receipt"])
    else:
        BASE_RECORD(coverage,row,body,preferred,before,saved,seen)
    if new["cash"]+new["company"]+new["founder_cash"]!=TOTAL+5_000_000:
        raise RuntimeError("cash conservation failed")


def play(client,sid,result,coverage,deadline):
    coverage.update(equity_changes=[],rights_view=[])
    BASE_PLAY(client,sid,result,coverage,deadline,target=30)
    end=ledger(audit.get(client,"/api/sessions/"+sid))
    result["closing_ledger"]=end
    result["required_equity_settled"]=bool(end["cash"]==TOTAL-PRICE and end["company"]==5_000_000+PRICE
        and end["stake"]==str(Fraction(1,5)) and end["vote"]==str(Fraction(1,5))
        and {x["principal"] for x in end["signatures"]}=={"character:guide","character:player","faction:office"}
        and sum(x["settled"] for x in end["signatures"])==1)
    if not result["required_equity_settled"]:
        coverage["findings"].append([result["committed"],"required_equity_not_settled"])
        result["status"]="findings"
    result["world_source"]="current_blueprint_with_explicit_manual_f5_test_setup"
    game.flush(result,coverage)


def preflight():
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory(prefix="eden-shanghai-preflight-") as root:
        os.environ.update(EDEN_DATABASE_PATH=str(Path(root)/"offline.sqlite3"),
                          LLM_API_KEY="",JEV_API_KEY="",JEV_ENABLED="false")
        from app.main import app
        result={}
        with audit.TestClient(app) as client:
            sid=construction(client,CASE,result)
            path="/api/sessions/"+sid
            book=audit.get(client,path)
            menu=audit.get(client,path+"/ui-actions?institutions=true&focus=rights:equity")
            assert any(x["command"]=="权益 同意 equity rounda character:player" for x in menu["actions"])
            view_only(client,path,book,{"rights_view":[]},0)
            for n, command in enumerate(["权益 同意 equity rounda character:player",
                                        "界面行动 1 等待 15","界面行动 2 等待 15","界面行动 3 等待 15"]):
                ret=client.post(path+"/turns",json={"player_action":command,"request_id":f"sh-pre-{n}"})
                assert ret.status_code==200,ret.text
                end=ledger(audit.get(client,path))
                if end["stake"]=="1/5":
                    break
            assert end["cash"]==270_000_000 and end["company"]==35_000_000 and end["stake"]=="1/5",end
            assert not audit.CALLS
            print("Shanghai synthetic preflight: regular blueprint gap, reviewed 300M, actual 30M issuance and 20% ownership verified offline")


def main():
    if os.getenv("EDEN_SHANGHAI_PREFLIGHT")=="1":
        preflight()
        return 0
    game.CASE,game.TARGET,game.WORLD,game.CHAPTERS=CASE,30,WORLD,CHAPTERS
    game.OFFER,game.QUESTIONS,game.PROBES,game.TERMS=OFFER,QUESTIONS,{n:(2,) for n in QUESTIONS},{2:("浦灯",)}
    game.MAX_CALLS,game.MAX_ATTEMPTS,game.SECONDS,game.LIMIT=100,46,28*60,0.50
    game.plan,game.record,game.play=plan,record,play
    audit.construction=construction
    return game.main()


if __name__=="__main__":
    raise SystemExit(main())
