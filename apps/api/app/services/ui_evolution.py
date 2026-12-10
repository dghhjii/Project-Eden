"""UI world workbench: actual accepted UWE facts and authorized detail."""
from app.services import ame_market as ame, uwe_evolution as uwe
from app.services.oae_organization import permitted, organization_roster

def details(world,state,owner,all_information):
    from app.services.ui_information import _group
    result=[]
    names={f.id:f.name for f in world.world_bible.factions}
    locations={l.id:l.name for l in world.world_bible.locations}
    def manage(fid):
        return all_information or bool(owner and fid and owner in organization_roster(world,state,fid)[0]
                                      and permitted(world,state,fid,owner,"internal_reform"))
    for key,entry in sorted(ame.configurations(world,state).items()):
        e,s,_,fp=entry
        if not ame.uses_evolution(s):
            continue
        p=ame._pool(state,e,s,fp)
        facts={}
        for k in sorted(ame.metric_keys(s)):
            if all_information:
                if k.startswith("knowledge:"):
                    facts[k]=int(uwe.mastery_turn(s.society,p.society,k[10:]) is not None)
                elif k in ame.evolution_keys(s):
                    facts[k]=ame._evolution_metrics(s,p).get(k)
                else:
                    facts[k]=ame._metrics(p).get(k)
            else:
                try:
                    facts[k]=ame._metric(world,state,owner,entry,k,pool=p)
                except (ValueError,KeyError,StopIteration):
                    continue
        if not facts and not all_information:
            continue
        if s.society and p.society:
            society=s.society
            if "population" in facts:
                rows=[("地区",locations.get(society.region_id,society.region_id)),
                      ("匿名聚合人口",sum(p.society.populations.values())),("承载上限",society.carrying_capacity)]
                if p.last and p.last.evolution:
                    receipt=p.last.evolution
                    rows.extend([("最近一期出生",receipt.births),("最近一期死亡",receipt.deaths),
                                 ("内部流动人数",receipt.moved),("跨区迁入",sum(sum(x.values()) for x in receipt.inbound.values())),
                                 ("跨区迁出",sum(sum(x.values()) for x in receipt.outbound.values())),
                                 ("生活物资缺口",p.last.household_shortfall)])
                if all_information:
                    rows.extend(("群体 · "+k,v) for k,v in sorted(p.society.populations.items()))
                    rows.extend(("群体收入 · "+k,v) for k,v in sorted(p.society.income.items()))
                if society.natural and all_information:
                    rows.extend([("自然资源储量",p.society.natural_stock),("资源容量",society.natural.capacity)])
                    if p.last and p.last.evolution:rows.extend([("最近一期再生",p.last.evolution.natural_regenerated),("最近一期开采",p.last.evolution.natural_extracted)])
                result.append(_group(key+":population",e.name+" · 人口与地区",rows))
            for k in [*([society.knowledge] if society.knowledge else []),*society.projects]:
                # Research budgets/progress are only visible to their own
                # managers, or explicitly in all-information mode.
                if not manage(k.faction):
                    continue
                cursor=p.society.projects.get(k.key)
                materials=cursor.materials if cursor else p.society.research_materials
                mastery=cursor.mastered_turn if cursor else p.society.mastered_turn
                rows=[("实际研究材料",materials),("所需研究材料",k.materials_required),("掌握状态","已掌握" if mastery is not None else "研究中"),
                      ("掌握回合",mastery),("前置技术","、".join(getattr(k,"prerequisites",[]))),("传播来源",k.source_market),("使用资格权益池",k.use_rights_pool)]
                result.append(_group(key+":knowledge:"+str(k.key),e.name+" · 技术 "+str(k.key or "基础研究"),rows))
            if society.development and manage(society.development.faction):
                d=society.development
                result.append(_group(key+":development",e.name+" · 建设",[
                    ("已完成阶段",p.society.development_stages),("计划阶段",d.stages),("每阶段资金",d.cash_per_stage),("每阶段材料",d.materials_per_stage),
                    ("最近一期实际资金",p.last.evolution.investment_cash if p.last and p.last.evolution else None)]))
        if s.credit and p.credit and manage(s.credit.faction):
            c=s.credit
            rows=[("借款组织",names.get(c.faction,c.faction)),("约定本金",c.principal),("约定利率（基点）",c.interest_bp),("实际余额",p.credit.balance),
                ("累计偿还",p.credit.repaid),("漏期次数",p.credit.missed_periods),("托管现金担保",p.credit.escrow)]
            if c.property_pledge:
                rows.extend([("财产权担保",c.property_pledge.pool),("审核抵偿价值",c.property_pledge.value),("已实际抵偿","是" if p.credit.property_realized else "否")])
            if p.last and p.last.credit:
                rows.extend([("本期应付",p.last.credit.due),("本期实付",p.last.credit.paid),("本期抵销",p.last.credit.mutual_offset)])
            result.append(_group(key+":credit",e.name+" · 信贷与担保",rows))
        contracts=[("base",s.obligation,p.obligation,p.last.obligation if p.last else None)] if s.obligation else []
        contracts.extend((k,v,p.obligations[k],p.last.obligations.get(k) if p.last else None) for k,v in s.obligations.items())
        for k,v,cursor,receipt in contracts:
            if not cursor or not manage(v.faction):continue
            result.append(_group(key+":obligation:"+k,e.name+" · 履约 "+k,[("组织",names.get(v.faction,v.faction)),
                ("方向","组织向市场" if v.direction=="faction_to_market" else "市场向组织"),("单位","现金" if v.unit=="cash" else s.resource),
                ("累计已付",cursor.paid),("累计欠付",cursor.arrears),("已计费期数",cursor.billed_periods),("约定期限",v.periods),
                ("本期应付",receipt.due if receipt else None),("本期实付",receipt.paid if receipt else None)]))
        if "policy_active" in facts and s.adaptive and p.last and p.last.adaptive:
            result.append(_group(key+":policy",e.name+" · 条件政策",[("政策状态","已启用" if p.last.adaptive.active else "常态"),
                ("结算期",p.last.period)]))
    return result
