"""One real-model construction/checkpoint run; no fallback or paid second run."""
from scripts import ancient_200 as game

CASE = "enterprise-1992-opening"
TARGET = 8
WORLD = (
    "原创架空写实创业《潮起九二》：玩家是2026年的经济学本科毕业生，穿越到1992年中国珠三角，"
    "从留在临街工作间帮忙核清账货的配件修理合作组起步，心愿是建成商业帝国，但没有预定成功。"
    "伙伴是开场发言且在工作间当值，开局在同一合作组。配置真实会议：主角职位 internal_reform，"
    "伙伴职位 other 和 trade，是在场的非玩家市场代表，同一现有组织。"
    "必须实现一项可结算的开局玩法：一个单品市场，真实存档时间经过短市场周期后，该合作组向市场"
    "卖出少量现有配件，能读到原生数量、价格和到账凭证，不用剧情替代成交。"
    "市场周期宜15至60分钟，明确池的需求、资金及库容、角色、同名组织库存资源与现金属性；"
    "现金是有明确上限的普通整数账户，分清市场池资金和组织资金。不要借贷、发股、研究、形成交易、"
    "宏观政策、多个市场或模板；那些留待后续。不设预制世界和替代默认开局。"
    "另提供可用普通行动核账、验货、歇息，用声明的查验进度与精力，整数变化小且开局就能做。"
)
CHAPTERS = (("配件作坊的账货", "按实物对回单", "买方只给口头承诺"),)
PLAN = game.plan
RECORD = game.record
PLAY = game.play


def actual_settlements(before,saved):
    from app.schemas import WorldDefinition,WorldState
    from app.services import ame_market as ame
    world=WorldDefinition.model_validate(saved["world"])
    old,state=(WorldState.model_validate(x["world_state"]) for x in (before,saved))
    ame.validate_continuation(world,old,state)
    rows=[]
    for r in ame.known_market_trades(world,state):
        if r.turn!=state.turn_index:
            continue
        account="faction:"+r.faction_id
        delta=(state.entity_attributes.get(account,{}).get(r.cash_attribute,0)
               -old.entity_attributes.get(account,{}).get(r.cash_attribute,0))
        rows.append(dict(turn=r.turn,side=r.side,quantity=r.quantity,unit_price=r.unit_price,
                         gross=r.settled_gross_cash,trade_cash=r.faction_trade_cash_delta,
                         actual_cash_delta=delta,fully_reconciled=delta==r.faction_trade_cash_delta))
    return rows


def plan(client,path,before,coverage,n,preferred,retry):
    if not retry and n==2:
        menu=game.audit.get(client,path+"/ui-actions?institutions=true&opportunities=true")
        if menu["revision"]!=n-1:
            raise RuntimeError("stale meeting menu")
        action=next((x for x in menu["actions"] if x["command"].startswith("组织 ") and x["command"].endswith(" 会议")),None)
        if action:
            return "meeting",action["label"],{"player_action":action["command"]}
        coverage["unavailable"].append([n,"opening_meeting_missing"])
    if not retry and n in (3,5):
        return "wait","等待市场推进一个小时",{"player_action":f"界面行动 {n-1} 等待 60"}
    return PLAN(client,path,before,coverage,n,preferred,retry)


def record(coverage,row,body,preferred,before,saved,seen):
    coverage["trade_receipts"].extend(actual_settlements(before,saved))
    if row["lane"]=="wait":
        delta=game.clock(saved["world_state"])-game.clock(before["world_state"])
        coverage["lanes"]["wait"]+=1
        coverage["minutes"]+=delta
        row["minutes"],row["receipt"]=delta,delta==60
        if not row["receipt"]:
            coverage["findings"].append([saved["turn_count"],"unexpected_wait_delta"])
        return
    RECORD(coverage,row,body,preferred,before,saved,seen)


def play(client,sid,result,coverage,deadline):
    coverage["trade_receipts"]=[]
    PLAY(client,sid,result,coverage,deadline,target=TARGET)
    result["meeting_receipts"]=sum(r["lane"]=="meeting" and r.get("receipt") is True for r in result["turns"])
    result["market_trade_verified"]=any(r["side"]=="sell" and r["fully_reconciled"]
                                       for r in coverage["trade_receipts"])
    if not result["market_trade_verified"] or not result["meeting_receipts"]:
        coverage["findings"].append([result["committed"],"opening_meeting_or_market_trade_unproved"])
        result["status"]="findings"
    game.flush(result,coverage)


def main():
    for key in ("CASE","TARGET","WORLD","CHAPTERS"):
        setattr(game,key,globals()[key])
    game.OFFER,game.QUESTIONS,game.PROBES,game.TERMS={},{},{},{}
    game.MAX_CALLS,game.MAX_ATTEMPTS,game.SECONDS,game.LIMIT=40,15,35*60,0.75
    game.plan,game.record,game.play=plan,record,play
    return game.main()


if __name__=="__main__":
    raise SystemExit(main())
