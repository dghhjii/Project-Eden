"""F10: one fictional ancient dynasty, 150 accepted saved turns.
Reuse the continuous runner; no real player save or new production engine.
"""
from collections import Counter
import f10_enterprise_300 as continuous
import f10_real_player as audit

PROMPTS=[
    "我召开朝会，请首辅和御史分别陈述施政利弊，听取独立意见，不替他们作决定。",
    "我命户部核对真实粮仓、税粮应征与实收、赈济缺口及土地持有结构；区分计划与已经结算的事实。",
    "我召见士绅代表与朝臣商谈兼并土地和免税争议，提出限制兼并或重新分配的合法方案，先核对实际权限。",
    "我审阅官员政绩，询问御史弹劾及任免的合法条件。未经确认不要替我提交任免或投票。",
    "我调查灾情、粮价、人口变动和百姓生活，询问地方官可实际采取的救济办法。",
    "我询问两派官员对财政、赈灾和农政的不同主张，尝试拉拢支持但由各人自主选择。",
    "我检查政令执行结果、农政技术进步、官员功绩和地方组织是否真的发生变化。",
    "我复盘国库、田地、粮食产量、组织影响力与此前政令，要求区分真实账本和口头承诺。",
]

def reviewed_dynasty():
    from app.schemas import WorldFaction, ReviewedInitialRelation, NPCGoalDefinition, WorldRule
    from app.services.state_engine import create_initial_world_state
    from app.services.oae_organization import CONFIG
    from app.services import ame_market as ame, urs_rights as rights
    from test_urs_rights import pool,ref
    from test_uwe_evolution import society,mandate
    w=continuous.reviewed_world()
    w.title="大晟王朝：朝堂与财政"
    w.tagline="土地、人口、粮赋、朝政与士绅利益的长期演化"
    w.premise="玩家是虚构大晟王朝的皇帝。面对朝臣、地方士绅、土地集中、粮食不足和财政压力，以审核的制度推动治理。"
    w.setting="原创东方古代农业王朝。皇帝拥有审核的官职任免权，不可凭叙事凭空制造粮食、财政收入或他人同意。"
    w.protagonist_name="萧承"
    w.protagonist_role="大晟皇帝"
    w.opening_narration="早朝开始，首辅奏报京畿粮赋，御史等待呈上土地和灾情的核查奏章。"
    w.opening_line="请诸卿按实账奏报，不得虚增粮赋。"
    w.opening_location_id="port"
    w.opening_speaker_id="mira"
    w.opening_present_ids=["hero","mira","worker","advisor"]
    wb=w.world_bible
    wb.genre="古代王朝";wb.era="虚构古代";wb.tone="朝堂政治与民生"
    wb.central_premise=w.premise
    wb.locations[0].name="京畿皇城";wb.locations[0].description="皇城朝堂及京畿粮仓所在区域"
    wb.locations[1].name="京郊县城";wb.locations[1].description="农田、集市与地方士绅所在县城"
    wb.factions[0].name="朝廷"
    wb.factions[0].leader="沈衡"
    wb.factions[0].goal="维持国库、粮赋与行政秩序"
    wb.factions[0].methods="审核任免、征粮、农政与赈济"
    wb.factions[0].resources=["粮食"]
    wb.factions.append(WorldFaction(id="rival",name="京畿士绅",leader="陆修",
        goal="维护田产与免税利益、扩大政治影响",methods="奏议、合作与争取影响力",resources=["粮食"]))
    names={"hero":("萧承","皇帝","维持王朝秩序"),
           "mira":("沈衡","首辅兼户部代表","保障财政、扩展施政功绩"),
           "worker":("顾直","御史","纠察兼并和施政失当"),
           "advisor":("陆修","士绅代表","维护田产与地方利益")}
    for c in wb.characters:
        c.name,c.role,c.motivation=names[c.id]
        if c.id=="advisor":
            c.faction_ids=["rival"]
            c.simulation_tier="core"
            c.personality=["精明","重视家族利益"]
            c.goals=[NPCGoalDefinition(id="estate",title="扩大田产利益",description="依法争取土地权益和免税政策",priority=3)]
        elif c.id=="mira":
            c.goals=[NPCGoalDefinition(id="business",title="整顿粮赋",description="争取粮赋收入并改善民生",priority=3)]
        elif c.id=="worker":
            c.goals=[NPCGoalDefinition(id="audit",title="监察地方财政",description="检查粮赋和土地分配的真实结果",priority=3)]
        for schedule in c.daily_schedule:
            schedule.activity="朝会与政务"
    w.initial_relations=[ReviewedInitialRelation(kind="npc",source_id="worker",target_id="mira",score=60,label="政务合作"),
        ReviewedInitialRelation(kind="npc",source_id="mira",target_id="advisor",score=-60,label="利益冲突"),
        ReviewedInitialRelation(kind="npc",source_id="advisor",target_id="mira",score=-40,label="政策分歧"),
        ReviewedInitialRelation(kind="faction",source_id="guild",target_id="rival",score=-40,label="赋役争议")]
    orgs=wb.mechanics[CONFIG]["organizations"]
    org=orgs["guild"]
    org["offices"]["manager"].update(title="首辅兼户部代表",rank=80)
    org["offices"]["executive"].update(title="御前决策席",rank=100)
    org["offices"]["censor"]={"title":"御史","rank":45,"actions":["diplomacy","other"]}
    org["offices"]["minister"]={"title":"地方行政官","rank":50,"actions":["other","diplomacy"]}
    org["assignments"]["worker"]="censor"
    org["governance"]={"mode":"vote","autonomous":False,"offices":["censor","minister"],"voting_minutes":60}
    politics={"interval_minutes":15,"rivalry_threshold":20,"opponent_prior":1,"weights":{"influence":10},
        "personal_reward":100,"organization_reward":100,"failure_loss":0,"stake":2}
    org["politics"]=politics
    orgs["rival"]={"offices":{"manager":{"title":"士绅议事代表","rank":60,
        "actions":["internal_reform","trade","diplomacy"]}},"assignments":{"advisor":"manager"},
        "politics":dict(politics,autonomous=True)}
    # Separate root authority from land ownership. The emperor's appointment
    # authority covers reviewed civil offices; it is not a right to seize property.
    wb.entities=[e for e in wb.entities if e.ref.id!="company-equity"]
    hero=ref("character","hero");g=ref("faction","guild");b=ref("faction","rival")
    wb.entities.append(pool("imperial-mandate",g,[(hero,1)],["root_authority"],mode="exclusive",
        governs_offices=["censor","minister"]))
    wb.entities.append(pool("land",ref("location","port"),[(g,60),(b,40)],["ownership"],
        transfer_rule="consent",representatives={"guild":"manager","rival":"manager"},
        terms={"concentration":{"operation":"grant","source":g.model_dump(mode="json"),"recipient":b.model_dump(mode="json"),
            "units":30,"npc_values":{"mira":25,"advisor":100}}}))
    market=next(e for e in wb.entities if e.ref.kind==ame.KIND)
    market.name="京畿粮食市场"
    cfg=market.components[ame.CONFIG].data
    cfg["resource"]="粮食"
    cfg["background"]={"production":160,"seed_need":5,"reserve_target":10,"initial_reserve":10,
        "tax":{"faction":"guild","actor":"mira","rate_bp":2000,"relief_cohorts":["gentry"],"relief_bp":10000}}
    cfg["society"]=society(region_id="port",carrying_capacity=250,household_need_bp=8000,demographic_carry=True,
        cohorts=[{"id":"farmers","initial":80,"holder_faction":"guild","births_bp":100,"shortage_deaths_bp":300},
                 {"id":"gentry","initial":20,"holder_faction":"rival","births_bp":100}],
        ration={"rights_pool":"land","entitlement_bp":10000},
        social_mandates=[mandate(cohort="farmers",faction="guild",observers={"mira":0},response="internal_reform")])
    cfg["macro"]={"shocks":[{"start":20,"end":35,"production_bp":4000},{"start":65,"end":90,"production_bp":2500}]}
    cfg.pop("credit",None)
    # No artificial subsidies into the treasury. Retain actual market traders.
    cfg["cash_flows"]=[]
    wb.mechanics["attributes"]["money"]["label"]="银两"
    wb.mechanics["actions"]["practice"]["label"]="政务能力检定"
    wb.mechanics["actions"]["study"]["label"]="研读农政典籍"
    wb.mechanics["actions"]["rest"]["label"]="休息恢复精力"
    for e in wb.entities:
        if e.ref.id=="growth":e.name="首辅政务经验"
        if e.ref.id=="career-training":e.name="政务成长辅助"
        if e.ref.id=="career-anchor":e.name="历史时间锚点"
    create_initial_world_state(w)
    return w

def snapshot(world,state,old):
    from test_wsi_dynamic_world import pool
    from app.services import urs_rights as rights,oae2_governance as gov,oae2_lifecycle as life
    from app.services.oae2_politics import PREFIX
    from app.services.urs_transactions import _read
    market=pool(world,state)
    prev_ids={x["id"] for x in old["events"]}
    holders=rights.current_entries(world,state)["land"][1].holders
    motions,ballots,closed=gov.history(state)
    report={"population":dict(market.society.populations),"land_units":{h.holder.storage_key:h.units for h in holders},
        "land_concentration_settled":any(r.term=="concentration" and r.settled for r in _read(world,state)[2]["land"]),
        "treasury_silver":state.entity_attributes["faction:guild"]["money"],
        "treasury_grain":next(r.resource_levels.get("粮食",0) for r in state.faction_states if r.faction_id=="guild"),
        "influence":{r.faction_id:r.influence for r in state.faction_states if r.faction_id in ("guild","rival")},
        "governance_motions":len(motions),"governance_resolutions":len(closed),
        "new_political_contests":sum(e.id.startswith(PREFIX) and e.id not in prev_ids for e in state.events),
        "autonomous_formations":sum(r.operation=="create" and r.autonomous for r in life.records(state))}
    if market.last:
        last=market.last
        report.update(period=last.period,harvest=last.harvest,seed_used=last.seed_used,household_shortfall=last.household_shortfall,
            tax_due=last.tax_due,tax_paid=last.tax_paid,reserve=market.reserve,price=market.price,
            rations=dict(last.evolution.rations) if last.evolution else {},
            births=last.evolution.births if last.evolution else 0,deaths=last.evolution.deaths if last.evolution else 0)
    return report

def scripted(n,old,actions):
    # Deliberately exercise an actual available appointment and vote early,
    # without inventing a valid option or forcing an NPC's ballot.
    commands=[a["command"] for a in actions if a.get("command")]
    if n==1:
        cmd=next((c for c in commands if c.startswith("组织治理 任命 guild minister ")),None)
        if cmd:return cmd,"institution","治理与表决"
    if n in (2,3,4,5):
        cmd=next((c for c in commands if c.startswith("组织治理 表决 ") and c.endswith(" 赞成")),None)
        if cmd:return cmd,"institution","治理与表决"
        return f"界面行动 {old['turn_index']} 等待 15","wait",""
    return None

if __name__=="__main__":
    raise SystemExit(continuous.run(case_name="single-dynasty-150",
        opening_kwargs={"world_factory":reviewed_dynasty,
            "wcs_prompt":"虚构东方古代王朝，玩家是皇帝，朝堂权力斗争、官职任免、土地兼并、粮赋财政、人口与灾荒、地方士绅。原创，审核可玩世界。",
            "review_prompt":"古代王朝合成综合验收世界"},
        play_kwargs={"target":150,"max_attempts":200,"prompts":PROMPTS,"snapshot":snapshot,
            "anchor_at":145,"scripted_action":scripted,"request_prefix":"dynasty-long-"},
        budget=15,call_limit=400))
