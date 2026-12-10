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
    entries=ame.configurations(world,state)
    for key,entry in sorted(entries.items()):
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
        related=[k.faction for k in ([s.society.knowledge] if s.society and s.society.knowledge else [])+ (s.society.projects if s.society else [])]
        related.extend(v.faction for v in [s.credit,s.obligation,s.society.development if s.society else None,*s.obligations.values()] if v)
        if not facts and not all_information and not any(manage(fid) for fid in related):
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
                    if p.last and p.last.evolution:
                        receipt=p.last.evolution
                        rows.extend(("迁入 · "+market+":"+cohort,n) for market,counts in sorted(receipt.inbound.items()) for cohort,n in sorted(counts.items()))
                        rows.extend(("迁出 · "+market+":"+cohort,n) for market,counts in sorted(receipt.outbound.items()) for cohort,n in sorted(counts.items()))
                        rows.extend(("权益分配 · "+k,n) for k,n in sorted(receipt.rations.items()))
                        rows.extend(("社会压力（基点） · "+k,n) for k,n in sorted(receipt.social_pressure.items()))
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
                rows.extend([("每期审核材料",k.material_per_period),("审核产出增益（基点）",k.yield_bonus_bp),("研究资金/期",k.cash_per_period),("资金储备下限",k.cash_reserve),("研究责任组织",names.get(k.faction,k.faction))])
                if p.last and p.last.evolution:
                    er=p.last.evolution
                    spend=er.project_spending.get(k.key)
                    rows.extend([("最近一期实际研究材料",spend.materials if spend else er.research_used if k is society.knowledge else 0),("最近一期实际研究资金",spend.cash if spend else er.research_cash if k is society.knowledge else 0)])
                result.append(_group(key+":knowledge:"+str(k.key),e.name+" · 技术 "+str(k.key or "基础研究"),rows))
            if society.development and manage(society.development.faction):
                d=society.development
                result.append(_group(key+":development",e.name+" · 建设",[
                    ("已完成阶段",p.society.development_stages),("计划阶段",d.stages),("每阶段资金",d.cash_per_stage),("每阶段材料",d.materials_per_stage),
                    ("最近一期实际资金",p.last.evolution.investment_cash if p.last and p.last.evolution else None),("最近一期实际材料",p.last.evolution.investment_materials if p.last and p.last.evolution else None),("审核产出增益（基点）",d.yield_bonus_bp)]))
        if s.credit and p.credit and manage(s.credit.faction):
            c=s.credit
            rows=[("借款组织",names.get(c.faction,c.faction)),("约定本金",c.principal),("约定利率（基点）",c.interest_bp),("实际余额",p.credit.balance),
                ("累计偿还",p.credit.repaid),("漏期次数",p.credit.missed_periods),("托管现金担保",p.credit.escrow),("实际借款期",p.credit.draw_period),("约定分期付款",c.installment),("延迟期数",c.delay_periods),("担保执行漏期门槛",c.enforce_after_misses)]
            if c.property_pledge:
                rows.extend([("财产权担保",c.property_pledge.pool),("审核抵偿价值",c.property_pledge.value),("已实际抵偿","是" if p.credit.property_realized else "否")])
            if p.last and p.last.credit:
                rows.extend([("本期应付",p.last.credit.due),("本期实付",p.last.credit.paid),("本期抵销",p.last.credit.mutual_offset),("本期实际放款",p.last.credit.draw),("本期现金担保抵偿",p.last.credit.setoff),("本期财产权抵偿",p.last.credit.property_offset),("本期解除担保",p.last.credit.released)])
            result.append(_group(key+":credit",e.name+" · 信贷与担保",rows))
        contracts=[("base",s.obligation,p.obligation,p.last.obligation if p.last else None)] if s.obligation else []
        contracts.extend((k,v,p.obligations[k],p.last.obligations.get(k) if p.last else None) for k,v in s.obligations.items())
        for k,v,cursor,receipt in contracts:
            if not cursor or not manage(v.faction):continue
            result.append(_group(key+":obligation:"+k,e.name+" · 履约 "+k,[("组织",names.get(v.faction,v.faction)),
                ("方向","组织向市场" if v.direction=="faction_to_market" else "市场向组织"),("单位","现金" if v.unit=="cash" else s.resource),
                ("累计已付",cursor.paid),("累计欠付",cursor.arrears),("已计费期数",cursor.billed_periods),("约定期限",v.periods),
                ("本期应付",receipt.due if receipt else None),("本期实付",receipt.paid if receipt else None),("约定每期",v.amount),("每期支付上限",v.payment_limit),("开始期",v.start_period),("漏付次数",cursor.missed_settlements),("本期抵销",receipt.mutual_offset if receipt else None)]))
        if "policy_active" in facts and s.adaptive and p.last and p.last.adaptive:
            result.append(_group(key+":policy",e.name+" · 条件政策",[("政策状态","已启用" if p.last.adaptive.active else "常态"),
                ("结算期",p.last.period),("审核指标",s.adaptive.metric),("审核触发条件",s.adaptive.comparison+" "+str(s.adaptive.threshold)),("实际判断依据",p.last.adaptive.basis),("本期生产系数（基点）",p.last.adaptive.production_bp),("本期税费系数（基点）",p.last.adaptive.fiscal_bp)]))
    return result


def technology_graph(world,state,owner,all_information):
    """Only visible research nodes; external dependency readiness is taken from
    the recipient's latest accepted receipt, not a speculative source probe."""
    from app.domain.entities import EntityRef
    from app.services.urs_rights import current_entries
    entries=ame.configurations(world,state)
    names={f.id:f.name for f in world.world_bible.factions}
    def manage(fid):
        return bool(owner and fid and owner in organization_roster(world,state,fid)[0] and permitted(world,state,fid,owner,"internal_reform"))
    rights=current_entries(world,state) if any(s.society and any(k.use_rights_pool for k in ([s.society.knowledge] if s.society.knowledge else [])+s.society.projects) for _,s,_,_ in entries.values()) else {}
    nodes=[]
    edges=[]
    visible={}
    for market,(e,s,_,fp) in sorted(entries.items()):
        if not s.society:
            continue
        p=ame._pool(state,e,s,fp)
        for k in ([s.society.knowledge] if s.society.knowledge else [])+s.society.projects:
            if not all_information and not manage(k.faction):
                continue
            ident=market+":knowledge:"+str(k.key)
            cursor=p.society.projects.get(k.key)
            mastered=(cursor.mastered_turn if cursor else p.society.mastered_turn) is not None
            access="未设额外资格"
            if k.use_rights_pool:
                spec=rights[k.use_rights_pool][1]
                eligible={"character:"+owner} if owner else set()
                if k.faction and manage(k.faction):
                    eligible.add("faction:"+k.faction)
                access="本人或本管理组织具备" if any(h.holder.storage_key in eligible for h in spec.holders) else "本人或本管理组织尚无已确认资格"
            node={"id":ident,"name":e.name+" · "+str(k.key or "基础研究"),"market":market,
                  "mastered":mastered,"materials":cursor.materials if cursor else p.society.research_materials,
                  "required":k.materials_required,"bonus_bp":k.yield_bonus_bp,
                  "sponsor":names.get(k.faction,k.faction),"rights_pool":k.use_rights_pool,"access":access}
            nodes.append(node)
            visible[ident]=node
            for prerequisite in getattr(k,"prerequisites",[]):
                source=market+":knowledge:"+prerequisite
                edges.append({"source":source,"target":ident,"kind":"prerequisite","label":prerequisite,"status":"待核对"})
            if k.source_market:
                source=k.source_market+":knowledge:"+str(k.key)
                er=p.last.evolution if p.last else None
                ready=(er.project_sources.get(k.key) if cursor else er.source_ready) if er else None
                edges.append({"source":source,"target":ident,"kind":"source","label":k.source_market+" · "+str(k.key),
                              "status":"上期传播条件满足" if ready is True else "上期传播条件未满足" if ready is False else "尚无已接受传播记录"})
    for edge in edges:
        if edge["kind"]=="prerequisite":
            source=visible.get(edge["source"])
            edge["status"]="已掌握" if source and source["mastered"] else "尚未掌握" if source else "未获知前置状态"
    return {"nodes":nodes,"edges":edges}
