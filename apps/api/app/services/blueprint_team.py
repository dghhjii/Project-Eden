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
    if "autonomous_work" not in needs or matches(prompt) or CONFIG in world.world_bible.mechanics:
        # Don't replace reviewed institutions, combine external investment
        # with management, or override a specifically chosen meeting office.
        return None
    rival = "organization_competition" in needs
    # Shared labels are abstract game units, not real currency or promises.
    material, product = "工作材料", "工作成果"
    parties = [("office", blueprint.organization, "delivery", "sales")]
    if rival:
        name = "竞争组织" if blueprint.organization != "竞争组织" else "另一竞争组织"
        parties.append(("rival", name, "rival-delivery", "rival-sales"))
    data = world.model_dump(mode="json")
    bible = data["world_bible"]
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
            "sales":{"title":"对外联络","actions":["trade"],"rank":30},
        }
        if fid == "office":
            # Review gives the requested organization a coordinator, not a
            # cash account or equity stake for the player.
            offices["chair"] = {"title":"协调负责人","actions":["internal_reform"],"rank":75}
            members["player"] = "chair"
            for c in bible["characters"]:
                if c["id"] == "player":
                    c["faction_ids"] = [fid]
        bible["characters"].extend([
            character(worker, "执行成员" if fid=="office" else "对方执行成员", fid, "处理工作"),
            character(seller, "联络成员" if fid=="office" else "对方联络成员", fid, "对接需求"),
        ])
        bible["factions"].append({"id":fid,"name":name,"goal":"满足需求并取得可核实的成果。",
                                  "resources":[material,product]})
        organizations.append({"faction_id":fid, "offices":offices, "members":members,
            "opportunities":{"delivery":{"title":"完成工作交付","action":"other",
                "location_id":"hall","minutes":30,"cooldown":30,"inputs":{material:2},
                "outputs":{product:5},"demand":{product:80},"values":{material:1,product:8}}},
            "merit":{"report_to_members":True}})
    # Keep an independently authorized seller even for a single organization.
    # Both sellers draw on the same finite demand and the same market account.
    design = {"attributes":{"market_credit":{"label":"结算点数","kind":"integer","default":0,
                  "minimum":0,"maximum":1000000,"unit":"points"}},
              "organizations":organizations,
              "markets":[{"id":"shared-demand","name":"共同需求市场","resource":product,
                  "cash_attribute":"market_credit","period_minutes":90,"initial_cash":240,
                  "cash_capacity":1000000,"initial_stock":0,"stock_capacity":100,
                  "demand":8,"base_price":8,"min_price":8,"max_price":8,
                  "traders":[{"faction":fid,"actor":seller,"side":"sell","quantity":6,
                      "limit_price":8,"unit_value":1,"location_id":"hall",
                      "report_to":[worker]} for fid,_,worker,seller in parties]}]}
    mechanics,entities,accounts=compile_design(design)
    # No duplicate ordinary action or rule package. Use the native compiler's
    # additive attributes and explicit organization/market configuration.
    target=bible["mechanics"]
    if "market_credit" in target.get("attributes",{}):
        return None
    target.setdefault("attributes",{}).update(mechanics.pop("attributes"))
    mechanics.pop("actions",None)
    mechanics.pop("version",None)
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
        "待审核的组织工作方案：执行成员消耗材料完成交付，联络成员按有限需求交易；"
        "每项初始库存沿用本地引擎的50单位，市场拟有240结算点数，组织及玩家不额外获得现金。"
        "每90分钟核对市场，实际收入和工作成果以回执为准。"
        + ("两个组织竞争同一有限需求，按真实库存、权限和市场结算分配，不预定胜者。" if rival else "")
    )
    data["opening_line"]="先核对岗位、材料、需求和排班。实际工作由成员按规则自主决定。"
    # The base opening remains a real present guide and player. Extra NPCs
    # are scheduled, not inserted into the live state after review.
    return WorldDefinition.model_validate(data)
