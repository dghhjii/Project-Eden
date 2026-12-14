"""Optional reviewed team + finite shared-market design using existing engines.

This creates only a detached proposal. No player assets, live membership,
contracts, permissions or NPC receipts are silently installed. The fictional
market endowment, initial inventory convention, role division and schedule are
visible for editing before the ordinary review confirmation.
"""
from app.schemas import WorldDefinition


def propose(world, blueprint, prompt):
    from app.services.blueprint_requirements import requested
    from app.services.blueprint_equity import matches
    from app.services.wcs_design_compiler import compile_design
    from app.services.oae_organization import CONFIG
    needs = {r.capability for r in requested(prompt)}
    if "autonomous_work" not in needs:
        return None
    from app.services.urs_rights import configurations as rights
    from app.services.oae_organization import policies
    base_orgs = policies(world)
    # Only extend our bounded starter, not an arbitrary reviewed world.
    if set(base_orgs)-{"office"} or any(p.opportunities for p in base_orgs.values()):
        return None
    pools = rights(world)
    if matches(prompt) and not pools:
        return None
    # If the reviewed investment proposal already has an account, use that
    # same currency/ledger for market receipts. Never introduce a second
    # company cash ledger or change its declared opening balance.
    rival = "organization_competition" in needs
    market = rival or "market_exchange" in needs
    account = "market_credit"
    attrs = {"market_credit":{"label":"结算点数","kind":"integer","default":0,
                             "minimum":0,"maximum":1000000,"unit":"points"}}
    unit = "结算点数"
    if pools and market:
        accounts = {pool.cash_attribute for _,pool in pools.values()
                    if pool.target.kind=="faction" and pool.target.id=="office"}
        if len(accounts)!=1 or None in accounts:
            return None
        account = accounts.pop()
        attrs = {}
        unit = "原审核账户单位"
    if not market:
        attrs = {}
    material, product = "工作材料", "工作成果"
    resources = [material, product] + ([] if market else ["需求线索", "需求清单"])
    data = world.model_dump(mode="json")
    bible = data["world_bible"]
    existing = next((f for f in bible["factions"] if f["id"]=="office"), None)
    if bool(existing)!=bool(base_orgs):
        return None
    name = existing["name"] if existing else blueprint.organization
    parties = [("office", name, "delivery", "sales")]
    if rival:
        rival_name = "竞争组织" if name!="竞争组织" else "另一竞争组织"
        parties.append(("rival", rival_name, "rival-delivery", "rival-sales"))
    if {c["id"] for c in bible["characters"]}&{cid for _,_,a,b in parties for cid in (a,b)}:
        return None
    used_names = {c["name"] for c in bible["characters"]}
    def unique(label):
        name, n = label, 2
        while name in used_names:
            name = f"{label}{n}"
            n += 1
        used_names.add(name)
        return name
    def character(cid, label, fid, activity):
        return {"id":cid, "name":unique(label), "role":label, "faction_ids":[fid],
                "simulation_tier":"core",
                "daily_schedule":[{"id":"work-shift", "start_minute":480, "end_minute":1200,
                    "location_id":"hall", "activity":activity}]}
    organizations = []
    for fid,name,worker,seller in parties:
        members = {worker:"delivery", seller:"sales"}
        offices = {
            "delivery":{"title":"工作执行","actions":["other"],"rank":30},
            "sales":{"title":"对外联络" if market else "需求协调","actions":["trade" if market else "intelligence"],"rank":30},
        }
        if fid == "office" and not base_orgs:
            # A new team-only proposal visibly offers the coordinator role.
            # Existing investor/meeting/voting identities are never changed.
            offices["chair"] = {"title":"协调负责人","actions":["internal_reform"],"rank":75}
            members["player"] = "chair"
            for c in bible["characters"]:
                if c["id"] == "player":
                    c["faction_ids"] = [fid]
        bible["characters"].extend([
            character(worker, "执行成员" if fid=="office" else "对方执行成员", fid, "处理工作"),
            character(seller, ("联络成员" if fid=="office" else "对方联络成员") if market else "协调成员", fid, "对接需求" if market else "整理需求"),
        ])
        if fid=="office" and existing:
            existing["resources"] = list(dict.fromkeys([*existing["resources"],*resources]))
        else:
            bible["factions"].append({"id":fid,"name":name,"goal":"满足需求并取得可核实的成果。",
                                      "resources":resources})
        opportunities = {"delivery":{"title":"完成工作交付","action":"other",
            "location_id":"hall","minutes":30,"cooldown":30,"inputs":{material:2},
            "outputs":{product:5},"demand":{product:80},"values":{material:1,product:8}}}
        if not market:
            opportunities["coordination"] = {"title":"整理需求信息","action":"intelligence",
                "location_id":"hall","minutes":30,"cooldown":30,"inputs":{"需求线索":2},
                "outputs":{"需求清单":5},"demand":{"需求清单":80},"values":{"需求线索":1,"需求清单":8}}
        organizations.append({"faction_id":fid, "offices":offices, "members":members,
            "opportunities":opportunities, "merit":{"report_to_members":True}})
    # Keep an independently authorized seller even for a single organization.
    # Both sellers draw on the same finite demand and the same market account.
    design = {"attributes":attrs,
              "organizations":organizations,
              "markets":[{"id":"shared-demand","name":"共同需求市场","resource":product,
                  "cash_attribute":account,"period_minutes":90,"initial_cash":240,
                  "cash_capacity":1000000,"initial_stock":0,"stock_capacity":100,
                  "demand":8,"base_price":8,"min_price":8,"max_price":8,
                  "traders":[{"faction":fid,"actor":seller,"side":"sell","quantity":6,
                      "limit_price":8,"unit_value":1,"location_id":"hall",
                      "report_to":[worker]} for fid,_,worker,seller in parties]}] if market else []}
    mechanics,entities,accounts=compile_design(design)
    # No duplicate ordinary action or rule package. Use the native compiler's
    # additive attributes and explicit organization/market configuration.
    target=bible["mechanics"]
    new_attributes=mechanics.pop("attributes",{})
    if set(new_attributes)&set(target.get("attributes",{})):
        return None
    target.setdefault("attributes",{}).update(new_attributes)
    mechanics.pop("actions",None)
    mechanics.pop("version",None)
    if base_orgs:
        # Merge just the additional offices, assignments and work recipes;
        # all existing rights, signers, rules, accounts and office powers stay.
        orgs=target[CONFIG]["organizations"]
        additional=mechanics.pop(CONFIG)["organizations"]
        for fid,extra in additional.items():
            if fid not in orgs:
                orgs[fid]=extra
                continue
            current=orgs[fid]
            for key in ("offices","assignments","opportunities"):
                old=current.setdefault(key,{})
                new=extra.get(key,{})
                if set(old)&set(new):
                    return None
                old.update(new)
            if current.get("merit") is None:
                current["merit"]=extra.get("merit")
    if set(mechanics)&set(target):
        return None
    target.update(mechanics)
    bible["entities"].extend(entities)
    data.setdefault("initial_accounts",[]).extend(accounts)
    if rival:
        data.setdefault("initial_relations",[]).append({
            "kind":"faction","source_id":"office","target_id":"rival",
            "label":"争取共同需求","score":-20,"note":"待审核的市场竞争关系，不预定胜负。"})
    data["opening_narration"]=(
        (world.opening_narration+" " if base_orgs else "") +
        "待审核的组织工作方案：执行成员消耗材料完成交付，"
        + (f"联络成员按有限需求交易；新增库存项目沿用本地引擎的50单位，市场拟有240{unit}，组织及玩家不额外获得现金。每90分钟核对市场，实际收入和工作成果以回执为准。" if market else
           "协调成员整理需求信息；新增资源沿用本地引擎的50单位，不新增货币账户或市场。工作成果以实际回执为准。")
        + ("两个组织竞争同一有限需求，按真实库存、权限和市场结算分配，不预定胜者。" if rival else "")
    )
    if not base_orgs:
        data["opening_line"]="先核对岗位、材料、需求和排班。实际工作由成员按规则自主决定。"
    # The base opening remains a real present guide and player. Extra NPCs
    # are scheduled, not inserted into the live state after review.
    return WorldDefinition.model_validate(data)
