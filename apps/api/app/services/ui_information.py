"""Read-only UI2 projections. No model, time advancement or authority mutation."""


def _group(key,title,rows):
    return {"id":key,"title":title,"rows":[{"label":label,"value":str(value)} for label,value in rows if value is not None]}


def _characters(world,state,owner,all_information,known_events,assets_by_owner):
    """Use only activated native profiles, never uninstantiated templates."""
    from collections import defaultdict
    from app.services import npl3_life as life
    from app.services.npl3_lineage import active_edges

    known={owner}
    for event in known_events:
        known.update(event.participant_character_ids)
        for ref in [event.actor_ref,*event.target_refs]:
            if ref and ref.kind=="character":
                known.add(ref.id)
    relationships={r.character_id:r for r in state.relationships}
    known.update(relationships)
    presence={p.character_id:p for p in state.npc_presence}
    known.update(p.character_id for p in presence.values() if p.location_id==state.current_location_id)
    locations={l.id:l.name for l in world.world_bible.locations}
    names={c.id:c.name for c in world.world_bible.characters}
    definitions=world.world_bible.mechanics.get("attributes",{})
    goals,plans,memories,family=(defaultdict(list) for _ in range(4))
    if all_information:
        for g in state.npc_goals:
            goals[g.character_id].append(g)
        for p in state.npc_plans:
            plans[p.character_id].append(p)
        for m in state.npc_memories:
            memories[m.character_id].append(m)
        for edge in active_edges(world,state):
            family[edge.parent_id].append(("子女",names.get(edge.child_id,edge.child_id)))
            family[edge.child_id].append(("父母",names.get(edge.parent_id,edge.parent_id)))
    life_policies=life.policies(world) if all_information else {}
    groups=[]
    for character in world.world_bible.characters:
        cid=character.id
        if cid==owner or not all_information and cid not in known:
            continue
        p=presence.get(cid)
        visible_presence=p and (all_information or p.location_id==state.current_location_id)
        rows=[]
        if all_information or visible_presence:
            rows.append(("身份",character.role or None))
        if visible_presence:
            rows.extend([("位置",locations.get(p.location_id,p.location_id)),("活动",p.activity)])
        if cid in relationships:
            rel=relationships[cid]
            rows.append(("与你的关系",f"{rel.label} {rel.score}"))
        if all_information:
            rows.extend([("性格","、".join(character.personality) or None),("动机",character.motivation or None),("秘密",character.secret or None)])
            for key,value in state.entity_attributes.get("character:"+cid,{}).items():
                definition=definitions.get(key,{}) if isinstance(definitions,dict) else {}
                label=definition.get("label",key) if isinstance(definition,dict) else key
                unit=definition.get("unit","") if isinstance(definition,dict) else ""
                rows.append(("属性 · "+label,str(value)+(" "+unit if unit else "")))
            if character.psychology:
                rows.extend(("心理 · "+k,v) for k,v in character.psychology.facets.items())
                rows.extend(("价值 · "+k,v) for k,v in character.psychology.values.items())
            if cid in life_policies:
                health=life.status(world,state,cid)
                if health:
                    rows.extend([("生命",health["health"]),("生命状态","死亡" if health["dead"] else "存活"),("年龄（世界分钟）",health["age_minutes"])])
            rows.extend(family[cid])
            for asset in assets_by_owner.get(cid,[]):
                rows.append(("持有 · "+asset["title"],"；".join(r["label"]+"："+r["value"] for r in asset["rows"] if r["label"]!="所有者")))
            titles={g.id:g.title for g in character.goals}
            rows.extend(("目标 · "+titles.get(g.goal_id,g.goal_id),f"{g.status} · {g.progress}% · {g.current_step}") for g in goals[cid])
            for plan in plans[cid]:
                rows.append(("计划 · "+plan.title,plan.status+" · "+plan.rationale))
                rows.extend(("步骤 · "+step.title,f"{step.status} · {step.progress}%") for step in plan.steps)
            rows.extend(("记忆 · 回合 "+str(m.turn_index),m.content) for m in memories[cid])
        groups.append(_group(cid,character.name,rows))
    return groups


def _processes(world,state):
    """Director-only process state is available only in explicit all-information mode."""
    names={c.id:c.name for c in world.world_bible.characters}
    titles={(c.id,g.id):g.title for c in world.world_bible.characters for g in c.goals}
    threads={t.id:t for t in state.story_threads}
    events={e.id:e for e in state.events}
    status={"active":"运行中","paused":"暂停","terminal":"已终止","completed":"已完成"}
    reasons={"thread_stalled":"剧情停滞","thread_dormant":"剧情休眠","definition_changed":"审核定义变更","definition_missing":"审核定义缺失"}
    outcomes={"resolved":"解决","failed":"失败","abandoned":"放弃","superseded":"被后续流程取代"}
    groups=[]
    for p in state.npl_program_instances:
        g=p.thread_goal
        t=threads.get(p.thread_id)
        rows=[("人物",names.get(g.character_id,g.character_id)),("目标",titles.get((g.character_id,g.goal_id),g.goal_id)),
              ("流程",status.get(p.status,p.status)),("执行",status.get(p.execution_status,p.execution_status)),
              ("暂停原因",reasons.get(p.pause_reason,p.pause_reason)),("终止结果",outcomes.get(p.terminal_outcome,p.terminal_outcome)),
              ("创建回合",p.created_turn),("更新回合",p.updated_turn),("剩余审核效果预算",p.remaining_effect_budget),
              ("已结算阶段数",len(p.completed_stage_keys)),("已接受执行回执数",len(p.execution_receipt_ids))]
        if t:
            rows.append(("关联剧情状态",{"developing":"发展中","stalled":"停滞","dormant":"休眠","resolving":"收束中","resolved":"解决","failed":"失败","abandoned":"放弃","merged":"合并","split":"拆分"}.get(t.state,t.state)))
        if p.wait_boundary:
            w=p.wait_boundary
            rows.extend([("等待类型","延迟" if w.kind=="delay" else "有界重复"),("到期（世界分钟）",w.due_minute),
                         ("剩余等待（分钟）",max(0,w.due_minute-((state.day_index-1)*1440+state.minute_of_day)))])
            if w.kind=="repeat":
                rows.append(("尚待结算的有界次数",w.remaining_iterations))
        rows.extend(("已结算阶段",key) for key in p.completed_stage_keys)
        for event_id in dict.fromkeys([p.start_event_id,*p.last_transition_event_ids,*p.aftermath_event_ids]):
            if event_id in events:
                rows.append(("保留的真实事件",events[event_id].summary))
        groups.append(_group(p.id,p.program_id+" · "+titles.get((g.character_id,g.goal_id),g.goal_id),rows))
    return groups


def project(world,state,*,all_information=False,include_evolution=False,include_characters=False,include_processes=False,include_settlements=False,include_institutions=False,scope=("ephemeral","ephemeral")):
    from app.services.npl3_spawn import project_world
    from app.services.oae_organization import policies,organization_roster
    from app.services.oae_management import organization_view
    from app.services import ame_market as ame,urs_rights as rights,urs_governance as ug
    from app.services.npl3_mechanism import player
    world=project_world(world,state)
    owner=player(world)
    result={"revision":state.turn_index,"all_information":all_information,"organizations":[],"economy":[],"rights":[],"assets":[],"player":[],"evolution":[],"characters":[],"processes":[],"settlements":[],"projects":[],"political_network":{"nodes":[],"edges":[]},"market_history":[],"technology_graph":{"nodes":[],"edges":[]}}
    if not owner and not all_information:
        return result
    names={c.id:c.name for c in world.world_bible.characters}
    factions={f.id:f.name for f in world.world_bible.factions}
    cfg=policies(world)
    from app.services import npl3_effects as assets,npl3_life as life
    from app.services.opportunity_rules import clock
    if owner:
        status=life.status(world,state,owner)
        if status:
            result["player"].append(_group(owner,"生命状态",[("生命",status["health"]),("年龄（世界分钟）",status["age_minutes"]),("寿命上限（世界分钟）",status["lifespan_minutes"]),("状态","死亡" if status["dead"] else "存活"),("保护截至（世界分钟）",status["protected_until"] or None)]))
    assets_by_owner={}
    if any(assets.ASSET in row.components for row in state.entity_states):
        assets.runtime_assets(world,state)
        templates=assets.templates(world)
        for row in state.entity_states:
            if assets.ASSET not in row.components:
                continue
            record=assets.AssetRecord.model_validate(row.components[assets.ASSET].data)
            if (not all_information and record.owner!=owner) or record.retired or record.expires_minute is not None and clock(state)>=record.expires_minute:
                continue
            entity,spec,_=templates[record.template_id]
            labels={"item":"物品","ability":"能力","asset":"资产"}
            rows=[("分类",labels[spec.kind]),("所有者",names.get(record.owner,record.owner)),("说明",entity.description),("取得回合",record.turn),("到期（世界分钟）",record.expires_minute)]
            rows.extend((key,value) for key,value in row.attributes.items())
            asset=_group(row.ref.id,entity.name,rows)
            result["assets"].append(asset)
            if include_characters and all_information:
                assets_by_owner.setdefault(record.owner,[]).append(asset)
    markets={}
    # Only accepted records whose audience includes the viewer are disclosed
    # in known-information mode. Secret ballots remain independent.
    known_events={e.id:e for e in state.events if all_information or owner in e.known_by_character_ids}
    known_people={owner}
    known_people.update(r.character_id for r in state.relationships)
    known_people.update(p.character_id for p in state.npc_presence if p.location_id==state.current_location_id)
    for e in known_events.values():
        known_people.update(e.participant_character_ids)
    if include_characters:
        result["characters"]=_characters(world,state,owner,all_information,known_events.values(),assets_by_owner)
    if include_processes and all_information:
        result["processes"]=_processes(world,state)
    if include_settlements:
        from app.services.ui_settlements import project as settlements
        result["settlements"],result["projects"]=settlements(world,state,owner,all_information,scope)
    from app.services import oae2_governance as gov,oae2_opportunity as opp
    motions,ballots,closed=gov.history(state)
    governance_by={}
    operations={"appoint":"任命","revoke":"罢免","transfer":"交接","pause":"暂停经营","resume":"恢复经营"}
    votes={"yes":"赞成","no":"反对","abstain":"弃权"}
    for key,o in motions.items():
        m=o.motion
        if not all_information and key not in known_events:
            continue
        result_status=closed.get(key)
        if result_status and (all_information or gov.identity(result_status) in known_events):
            status={"passed":"通过","rejected":"未通过","stale":"失效"}[result_status.status]
        else:
            status="尚未获知结果" if clock(state)<m.deadline else "已到期，尚未获知结果"
        lines=[("议案",operations.get(m.operation,m.operation)+" · "+m.office),("状态",status),
            ("提案人",names.get(o.actor,o.actor)),("候选人",names.get(m.candidate,m.candidate)),("现任",names.get(m.incumbent,m.incumbent)),
            ("截止（世界分钟）",m.deadline),("表决方式","秘密" if m.secret else "公开"),
            ("通过门槛（基点）",m.approval_bp if m.mode=="vote" else None),("法定参与门槛（基点）",m.quorum_bp if m.mode=="vote" else None),
            ("本人表决权重",m.electorate.get(owner) if owner in m.electorate else None)]
        if owner in ballots[key]:
            lines.append(("本人表决",votes.get(ballots[key][owner],ballots[key][owner])))
        if all_information or not m.secret:
            public=ballots[key] if all_information else {r.actor:r.vote for r in gov.records(state)
                if r.kind=="ballot" and r.proposal==key and gov.identity(r) in known_events}
            lines.extend(("表决 · "+names.get(cid,cid),votes.get(v,v)) for cid,v in sorted(public.items()))
        governance_by.setdefault(o.faction,[]).append(_group(key,factions.get(o.faction,o.faction)+" · 治理议案",lines))
    opportunity_by={}
    for r in opp.records(state):
        if not all_information and (owner not in r.audience or opp.identity(r) not in known_events):
            continue
        lines=[("负责人",names.get(r.actor,r.actor)),("项目",r.opportunity),("阶段",{"start":"已启动","success":"已完成","failure":"失败","cancel":"取消"}[r.stage]),
                ("回合",r.turn)]
        if r.stage in ("success","failure"):
            lines.extend([("实际净收益评价",r.net),("功绩变化",r.merit)])
            lines.extend(("实际账户变化 · "+k,v) for k,v in r.changes.items())
        opportunity_by.setdefault(r.faction,[]).append(_group(opp.identity(r),factions.get(r.faction,r.faction)+" · 经营项目",lines))
    for row in state.faction_states:
        fid=row.faction_id
        if not all_information and fid not in cfg:
            continue
        view=organization_view(world,state,fid) if owner and fid in cfg else None
        if not all_information and view is None:
            continue
        details=[]
        if view:
            details.extend([("本人职位",view["office"]),("管理权限","具备" if view["can_manage"] else "锁定：当前无内部改革权限"),("经营状态","暂停" if view["paused"] else "运行" if view["paused"] is not None else None)])
            details.extend(("已知支持者",names.get(cid,cid)) for cid in view.get("known_supporters",[]))
            details.extend(("已知联盟",name) for name in view.get("known_allies",[]))
            for mandate in view.get("delegated_offices",[]):
                details.append(("委派职责",factions.get(mandate["organization"],mandate["organization"])+" · "+names.get(mandate["actor"],mandate["actor"])+" · "+mandate["office"]+" · 已知功绩 "+str(mandate["known_merit"])))
            for action,profile in view.get("own_authority",{}).items():
                from app.services.ui_institutions import ACTION_LABELS
                title=ACTION_LABELS.get(action,action)
                details.append((title,"名义："+("有" if profile["nominal_authority"] else "无")+"；实际："+("有" if profile["effective_authority"] else "无")))
                scope=profile["target_scope"]
                caps=profile["debit_limits"]
                details.extend([(title+" · 对象范围","未附加对象限制" if scope is None else "、".join(scope) or "限本地"),
                    (title+" · 支出上限","未附加额度限制" if caps is None else "、".join(f"{k} {v}" for k,v in caps.items()) or "无支出额度"),
                    (title+" · 上级审批","需要" if profile["approval_required"] else "不需要")])
            details.extend(("已知功绩 · "+names.get(key,key),value) for key,value in view.get("known_merit",{}).items() if value)
            for market in view.get("markets",[]):
                markets[market["id"]]=market
            details.extend(("已知事件",x) for x in view["known_events"])
        if all_information or view and view["can_manage"]:
            details.extend([("成员数",len(row.member_character_ids)),("影响力",row.influence),("凝聚力",row.cohesion)])
            details.extend(("资源 · "+key,value) for key,value in row.resource_levels.items())
            # Existing authorization is the sole gate for the hidden-mode management view.
            details.extend(("账户 · "+key,value) for key,value in state.entity_attributes.get("faction:"+fid,{}).items())
            if fid in cfg:
                members,offices=organization_roster(world,state,fid)
                details.extend(("成员",names.get(cid,cid)+" · "+(cfg[fid].offices[offices[cid]].title if cid in offices else "普通成员")) for cid in sorted(members) if all_information or cid in known_people)
                if cfg[fid].parent_id and (all_information or cfg[fid].parent_id in cfg and organization_view(world,state,cfg[fid].parent_id) is not None):
                    details.append(("上级组织",factions.get(cfg[fid].parent_id,cfg[fid].parent_id)))
            elif all_information:
                details.extend(("成员",names.get(cid,cid)) for cid in row.member_character_ids)
        result["organizations"].append(_group(fid,factions.get(fid,fid),details))
    # External shareholders may have governance records without membership.
    for groups in governance_by.values():result["organizations"].extend(groups[-16:])
    for groups in opportunity_by.values():result["organizations"].extend(groups[-16:])
    if all_information:
        for key,(entity,spec,_,fp) in ame.configurations(world,state).items():
            pool=ame._pool(state,entity,spec,fp)
            markets[key]={"name":entity.name,"resource":spec.resource,"price":pool.price,
                "unmet":pool.last.unmet if pool.last else 0,"employment_bp":pool.macro.employment_bp if pool.macro else None,
                "phase":pool.macro.phase if pool.macro else None,
                "cash":pool.cash,"stock":pool.stock}
    phases={"balanced":"均衡","shortage":"短缺","overproduction":"过剩","recession":"衰退","recovery":"复苏"}
    for key,m in sorted(markets.items()):
        rows=[("商品/资源",m["resource"]),("报价",m["price"]),("未满足需求",m["unmet"]),
            ("就业率（基点）",m.get("employment_bp")),("经济阶段",phases.get(m.get("phase"),m.get("phase"))),
            ("市场资金",m.get("cash")),("市场库存",m.get("stock"))]
        trade=m.get("own_trade")
        if trade:
            rows.extend([("本人可知成交量",trade["quantity"]),("成交单价",trade["unit_price"]),
                         ("已结算货款",trade["settled_gross_cash"]),
                         ("本笔账户增减",trade["faction_trade_cash_delta"]),
                         ("经营净额评价",trade["net_evaluation"] if trade["net_evaluation"] is not None else "未提供审核价值依据"),
                         ("功绩",trade["points"])])
        result["economy"].append(_group(key,m["name"],rows))
    for report in ame.known_trade_reports(world,state,None if all_information else owner):
        result["economy"].append(_group(report["event_id"]+":"+report["faction_id"],"真实市场成交",[("组织",factions.get(report["faction_id"],report["faction_id"])),("负责人",names.get(report["actor_id"],report["actor_id"])),("市场",report["market_id"]),("回合",report["turn"]),("方向","买入" if report["side"]=="buy" else "卖出"),("成交量",report["quantity"]),("成交单价",report["unit_price"]),("已结算货款",report["settled_gross_cash"]),
            ("本笔账户增减",report["faction_trade_cash_delta"]),
            ("经营净额评价",report["net_evaluation"] if report["net_evaluation"] is not None else "未提供审核价值依据"),
            ("功绩",report["points"])]))
    if all_information:
        labels={"ownership":"所有者权益","revenue":"收益权","vote":"表决权","root_authority":"最高制度权力","use":"使用资格"}
        for key,(entity,spec) in sorted(rights.current_entries(world,state).items()):
            rows=[("权益类型","、".join(labels[r] for r in spec.rights)),("发行单位",spec.issued_units)]
            for holding in spec.holders:
                h=holding.holder
                rows.append(("持有人",str((names if h.kind=="character" else factions).get(h.id,h.id))+" · "+str(holding.units)+"/"+str(spec.issued_units)))
            for tid,term in spec.terms.items():
                rows.append(("审核条款 · "+tid,term.operation+" · 单位 "+str(term.units)+" · 货款 "+str(term.cash)))
            result["rights"].append(_group(key,entity.name,rows))
    elif owner:
        for index,line in enumerate(ug.player_view(world,state)):
            result["rights"].append(_group(str(index),"本人权益",[("权益",line)]))
    if include_institutions:
        from app.services.ui_institutions import network
        result["political_network"]=network(world,state,owner,all_information)
    if include_institutions or include_evolution:
        from app.services.ui_market_history import project as history
        result["market_history"]=history(world,state,owner,all_information)
    if include_evolution:
        from app.services.ui_evolution import details,technology_graph
        result["evolution"]=details(world,state,owner,all_information)
        result["technology_graph"]=technology_graph(world,state,owner,all_information)
    return result
