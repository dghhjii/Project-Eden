"""Read-only UI2 projections. No model, time advancement or authority mutation."""


def _group(key,title,rows):
    return {"id":key,"title":title,"rows":[{"label":label,"value":str(value)} for label,value in rows if value is not None]}


def project(world,state,*,all_information=False):
    from app.services.npl3_spawn import project_world
    from app.services.oae_organization import policies,organization_roster
    from app.services.oae_management import organization_view
    from app.services import ame_market as ame,urs_rights as rights,urs_governance as ug
    from app.services.npl3_mechanism import player
    world=project_world(world,state)
    owner=player(world)
    result={"revision":state.turn_index,"all_information":all_information,"organizations":[],"economy":[],"rights":[],"assets":[],"player":[]}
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
            result["assets"].append(_group(row.ref.id,entity.name,rows))
    markets={}
    for row in state.faction_states:
        fid=row.faction_id
        if not all_information and fid not in cfg:
            continue
        view=organization_view(world,state,fid) if owner and fid in cfg else None
        if not all_information and view is None:
            continue
        details=[]
        if view:
            details.extend([("本人职位",view["office"]),("管理权限","具备" if view["can_manage"] else "锁定：当前无内部改革权限")])
            for action,profile in view.get("own_authority",{}).items():
                details.append((action,"名义："+str(profile["nominal_authority"])+"；实际："+str(profile["effective_authority"])))
            details.extend(("已知功绩 · "+names.get(key,key),value) for key,value in view.get("known_merit",{}).items() if value)
            for market in view.get("markets",[]):
                markets[market["id"]]=market
            details.extend(("已知事件",x) for x in view["known_events"])
        if all_information or view and view["can_manage"]:
            details.extend([("成员数",len(row.member_character_ids)),("影响力",row.influence),("凝聚力",row.cohesion)])
            details.extend(("资源 · "+key,value) for key,value in row.resource_levels.items())
            # Existing authorization is the sole gate for the hidden-mode management view.
            details.extend(("账户 · "+key,value) for key,value in state.entity_attributes.get("faction:"+fid,{}).items())
            if all_information:
                if fid in cfg:
                    members,offices=organization_roster(world,state,fid)
                    details.extend(("成员",names.get(cid,cid)+" · "+(cfg[fid].offices[offices[cid]].title if cid in offices else "普通成员")) for cid in sorted(members))
                else:
                    details.extend(("成员",names.get(cid,cid)) for cid in row.member_character_ids)
        result["organizations"].append(_group(fid,factions.get(fid,fid),details))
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
            rows.extend([("本人可知成交量",trade["quantity"]),("净收益评价",trade["net"]),("功绩",trade["points"])])
        result["economy"].append(_group(key,m["name"],rows))
    if all_information:
        labels={"ownership":"所有者权益","revenue":"收益权","vote":"表决权","root_authority":"最高制度权力","use":"使用资格"}
        for key,(entity,spec) in sorted(rights.current_entries(world,state).items()):
            rows=[("权益类型","、".join(labels[r] for r in spec.rights)),("发行单位",spec.issued_units)]
            for holding in spec.holders:
                h=holding.holder
                rows.append(("持有人",str((names if h.kind=="character" else factions).get(h.id,h.id))+" · "+str(holding.units)))
            result["rights"].append(_group(key,entity.name,rows))
    elif owner:
        for index,line in enumerate(ug.player_view(world,state)):
            result["rights"].append(_group(str(index),"本人权益",[("权益",line)]))
    return result
