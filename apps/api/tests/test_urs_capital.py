"""R05A: standing distributions from actual AME transactions, no fake profits."""
from fractions import Fraction
import pytest

from app import main as api
from app.schemas import CacheMetrics, StateDelta, WorldState
from app.services import ame_market as ame, urs_rights as u, urs_capital as cap
from app.services import urs_transactions as tx
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService as F3, migrate_world_state
from app.repositories.sessions import create_session,get_session
from test_urs_integration import H,M,G,B,amount
from test_urs_rights import pool as rights_pool
from test_ame_market import case as market_case, base, pool as market_pool, advance
from test_oae_operations import primary,OPENING
from test_local_npc_behavior import offline


def case(**overrides):
    spec=base(period_minutes=60,base_price=10,min_price=10,max_price=10,
        traders=[dict(faction="guild",actor="worker",side="sell",quantity=10,limit_price=1,unit_value=2)])
    spec.update(overrides)
    world,_=market_case(spec)
    world.world_bible.entities.append(rights_pool("equity",G,[(H,60),(M,40)],
        ["ownership","vote","revenue"],cash_attribute="money",representatives={"guild":"manager"},
        standing_distribution={"market":"local","rate_bp":5000,"cash_reserve":20,"max_payment":100}))
    return world,create_initial_world_state(world,OPENING)


def payout(world,before,minutes=15):
    candidate=primary(world,before,minutes)
    out,event=F3.apply_urs_capital(world,before,candidate)
    cap.validate_continuation(world,before,out)
    assert migrate_world_state(world,out.model_dump(mode="json"))[0]==out
    return out,event


def total(world,state):
    return sum(amount(state,r) for r in (H,M,G,B))+market_pool(world,state).cash


def test_real_market_margin_drives_repeated_passive_shareholder_income():
    world,start=case()
    assert u.direct_fraction(world,start,H,G,"ownership")==Fraction(3,5)
    market=advance(world,start,60)
    assert market_pool(world,market).last.trades["guild"].net==48
    assert amount(market,G)==amount(start,G)+60
    assert cap._payment(market,"equity") is None
    out,event=payout(world,market)
    assert event is not None
    r=cap._payment(out,"equity")
    assert r.amount==24 and r.paid=={"character:hero":14,"character:mira":10}
    assert amount(out,H)==amount(start,H)+14
    assert amount(out,G)==amount(market,G)-24
    assert total(world,out)==total(world,start)
    unchanged,event=payout(world,out)
    assert event is None and cap._payment(unchanged,"equity")==r
    later=advance(world,unchanged,30)
    assert market_pool(world,later).last.period==2
    out2,event=payout(world,later)
    assert event is not None and cap._payment(out2,"equity").cumulative==40
    assert amount(out2,H)==amount(start,H)+24
    assert total(world,out2)==total(world,start)


def test_actual_outward_cashflow_is_deducted_and_reserve_is_preserved():
    world,start=case(cash_flows=[dict(faction="guild",actor="worker",direction="faction_to_market",amount=18)])
    market=advance(world,start,60)
    r=market_pool(world,market).last
    assert r.trades["guild"].net==48
    assert r.changes["guild"].cash==42
    out,event=payout(world,market)
    assert event and cap._payment(out,"equity").amount==15
    assert amount(out,G)>=20
    assert total(world,out)==total(world,start)


def test_no_unrealized_profit_or_forged_source():
    world,start=case(demand=0)
    market=advance(world,start,60)
    state,event=payout(world,market)
    assert event is None and cap._payment(state,"equity") is None
    assert amount(state,H)==amount(start,H)


def test_reject_duplicate_payment_and_forged_balance_in_cas():
    world,start=case()
    market=advance(world,start,60)
    out,event=payout(world,market)
    assert event
    forged=out.model_copy(deep=True)
    forged.entity_attributes[H.storage_key]["money"]+=1
    with pytest.raises(ValueError,match="conserved"):
        cap.validate_continuation(world,market,forged)
    erased=out.model_copy(deep=True)
    row=next(x for x in erased.entity_states if x.ref.kind==u.KIND)
    row.components[u.STATE].data.pop("capital")
    with pytest.raises(ValueError,match="deleted"):
        cap.validate_continuation(world,out,erased)


def test_reject_subsidy_as_distributable_earnings():
    with pytest.raises(ValueError,match="without subsidy"):
        case(cash_flows=[dict(faction="guild",actor="worker",direction="market_to_faction",amount=20)])


@pytest.mark.parametrize("saved",[False,True])
def test_http_passive_shareholder_income_without_office(offline,monkeypatch,saved):
    world,state=case()
    ticks=iter([60,15,15])
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=next(ticks)),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    initial=amount(state,H)
    def call():
        nonlocal state
        body={"player_action":"观察","director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        r=offline.post(endpoint,json=body)
        assert r.status_code==200,r.text
        state=WorldState.model_validate(r.json()["world_state"])
        return r.json()
    call()
    assert amount(state,H)==initial
    call()
    assert amount(state,H)==initial+14
    assert cap._payment(state,"equity").amount==24
    call()
    assert amount(state,H)==initial+14
    if saved:
        assert get_session(sid)["world_state"]==state


def finance_case(approval=5001,quorum=5000):
    from test_urs_integration import governance_world,term
    from app.services.oae_organization import CONFIG
    world,_=governance_world()
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["governance"]["approval_bp"]=approval
    org["governance"]["quorum_bp"]=quorum
    world.world_bible.mechanics["attributes"]["surplus"]={"label":"批准可分配额","kind":"integer","default":12,"minimum":0,"maximum":1000}
    raw=world.world_bible.entities[0].components[u.CONFIG].data
    raw.update(holders=[{"holder":H.model_dump(mode="json"),"units":60},
                        {"holder":M.model_dump(mode="json"),"units":40}],
        rights=["ownership","vote","revenue"],cash_attribute="money",financial_approval="charter",
        distribution_budget_attribute="surplus",representatives={"guild":"manager"},
        terms={"div":term("distribute",cash=9,npc={"mira":30}),
               "issue":term("issue",recipient=M,units=100,cash=10,npc={"mira":30})})
    return world,create_initial_world_state(world,OPENING)


def test_charter_majority_can_approve_distribution_without_minority_consent():
    from test_urs_integration import consent
    world,start=finance_case()
    pending=consent(world,start,"charter","div",H)
    assert amount(pending,H)==amount(start,H)
    # The company representative signs for the issuer, not herself as owner.
    out=consent(world,pending,"charter","div",G,"mira")
    assert tx._read(world,out)[2]["charter"][-1].settled
    assert amount(out,H)==amount(start,H)+5
    assert amount(out,M)==amount(start,M)+4
    assert amount(out,G)==amount(start,G)-9
    assert amount(out,G,"surplus")==3
    assert sum(amount(out,r) for r in (H,M,G))==sum(amount(start,r) for r in (H,M,G))


@pytest.mark.parametrize("approval,quorum",[(6667,5000),(5001,7500)])
def test_charter_supermajority_and_quorum_cannot_be_bypassed(approval,quorum):
    from test_urs_integration import consent
    world,start=finance_case(approval,quorum)
    state=consent(world,start,"charter","div",H)
    state=consent(world,state,"charter","div",G,"mira")
    assert not tx._read(world,state)[2]["charter"][-1].settled
    assert amount(state,G)==amount(start,G)
    state=consent(world,state,"charter","div",M)
    assert tx._read(world,state)[2]["charter"][-1].settled
    assert amount(state,G)==amount(start,G)-9


def test_charter_financing_needs_actual_investor_consent_even_with_majority():
    from test_urs_integration import consent
    world,start=finance_case()
    state=consent(world,start,"charter","issue",H)
    state=consent(world,state,"charter","issue",G,"mira")
    assert not tx._read(world,state)[2]["charter"][-1].settled
    assert u.direct_fraction(world,state,H,G,"vote")==Fraction(3,5)
    assert amount(state,M)==amount(start,M)
    state=consent(world,state,"charter","issue",M)
    assert tx._read(world,state)[2]["charter"][-1].settled
    assert u.direct_fraction(world,state,H,G,"vote")==Fraction(3,10)
    assert u.direct_fraction(world,state,M,G,"vote")==Fraction(7,10)
    assert amount(state,G)==amount(start,G)+10
    assert amount(state,M)==amount(start,M)-10


def test_default_r05_policy_keeps_r04_governance_commitment():
    from test_urs_integration import governance_world
    from app.services import urs_governance as ug, oae2_governance as gov
    from app.services.oae_operations import digest
    world,state=governance_world()
    key,s=ug.binding(world,"guild")
    rule=gov._config(world,"guild","director")
    legacy=s.model_dump(mode="json")
    legacy.pop("standing_distribution")
    legacy.pop("financial_approval")
    legacy.pop("investment_policy")
    assert ug.commitment(world,"guild","director",rule)==digest([rule.model_dump(mode="json"),key,"director",legacy])


def test_periodic_nonmarket_allocation_from_reviewed_resource_budget():
    from test_urs_integration import individual_world
    from app.services.oae_organization import CONFIG
    world=individual_world("修仙宗门")
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"]={"worker":"manager"}
    world.world_bible.mechanics["attributes"]["spirit"]={"label":"灵石","kind":"integer","default":20,"minimum":0,"maximum":1000}
    world.world_bible.mechanics["attributes"]["quota"]={"label":"可分配灵石额度","kind":"integer","default":12,"minimum":0,"maximum":1000}
    world.world_bible.entities=[rights_pool("mine",G,[(H,60),(M,40)],["revenue"],
        cash_attribute="spirit",distribution_budget_attribute="quota",representatives={"guild":"manager"},
        standing_distribution={"interval_minutes":15,"rate_bp":5000,"cash_reserve":10,"max_payment":20})]
    start=create_initial_world_state(world,OPENING)
    before=primary(world,start,1)
    out,event=payout(world,before,15)
    assert event and cap._payment(out,"mine").amount==6
    assert amount(out,H,"spirit")==amount(start,H,"spirit")+4
    assert amount(out,M,"spirit")==amount(start,M,"spirit")+2
    assert amount(out,G,"spirit")==amount(start,G,"spirit")-6
    assert amount(out,G,"quota")==6
    again,event=payout(world,out,1)
    assert event is None
    assert amount(again,H,"spirit")==amount(out,H,"spirit")


def test_nonmarket_eligibility_issue_without_property_or_cash():
    from test_urs_integration import individual_world,consent,W
    from app.services.oae_organization import CONFIG
    from app.services import urs_investment as opp
    world=individual_world("校园社团")
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"]={"worker":"manager"}
    world.world_bible.mechanics["attributes"]["qualification"]={"label":"资格评分","kind":"integer","default":20,"minimum":0,"maximum":1000}
    world.world_bible.entities=[rights_pool("access",G,[(H,1)],["use"],mode="eligibility",
        representatives={"guild":"manager"},investment_policy={
          "signal_attribute":"qualification","candidate_attribute":"qualification",
          "minimum_candidate_value":10,"action":"internal_reform","interval_minutes":15,
          "subscribers":[M.model_dump(mode="json")],"issue_units":1,"min_payment":0,"max_payment":0})]
    start=create_initial_world_state(world,OPENING)
    before=primary(world,start,15)
    probe=primary(world,before,0)
    spec=u.current_entries(world,probe)["access"][1]
    options=opp.discover(world,probe,spec,[])
    assert len(options)==1
    key=next(iter(options))
    state=consent(world,before,"access",key,H)
    state=consent(world,state,"access",key,M)
    state=consent(world,state,"access",key,G,"worker")
    assert u.has_right(world,state,M,G,"use")
    assert not u.has_right(world,state,M,G,"ownership")
    assert state.entity_attributes==before.entity_attributes
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state


@pytest.mark.parametrize("genre,rights,mode,funding",[
    ("现代企业",["ownership","vote","revenue"],"share",7),
    ("古代王朝",["root_authority"],"exclusive",0),
    ("修仙宗门",["vote","use"],"exclusive",7),
    ("校园社团",["use"],"eligibility",0),
])
def test_formation_registers_explicit_institutional_rights_not_leader_property(genre,rights,mode,funding):
    from test_oae2_lifecycle import case as lifecycle_case,player,total,cash
    from app.services.oae2_lifecycle import CONFIG as LIFE,records
    from app.services.oae_organization import CONFIG as OAE,organization_roster
    from app.services import urs_foundation as formation
    from test_urs_rights import ref
    world,before=lifecycle_case(genre,autonomous=False)
    org=world.world_bible.mechanics[OAE]["organizations"]["guild"]
    org["assignments"]={"hero":"manager"}
    org["governance"]={"mode":"vote","autonomous":False,"voting_minutes":240}
    mandate={"kind":"organization","rights":rights,"mode":mode,
             "representative_office":"manager"}
    if funding:
        mandate.update(resource_attribute="money",initial_amount=funding,reserve=10)
    world.world_bible.mechanics[LIFE]["roots"]["guild"]["formation_rights"]=mandate
    after=player(world,before,"组织演化 创建 guild organization 新组织 mira")
    occurrence=records(after)[-1]
    child=ref("faction",occurrence.target)
    assert occurrence.operation=="create"
    assert total(after)==total(before)
    assert cash(after,"guild")==cash(before,"guild")-funding
    assert cash(after,child.id)==funding
    for right in rights:
        assert u.has_right(world,after,G,child,right)
        assert not u.has_right(world,after,H,child,right)
    assert u.has_right(world,after,G,child,"ownership")==("ownership" in rights)
    assert organization_roster(world,after,child.id)[1]["hero"]=="leader"
    formation.validate_continuation(world,before,after)
    tx.validate_continuation(world,before,after)
    forged=after.model_copy(deep=True)
    forged.entity_states=[r for r in forged.entity_states if r.ref.id!="formation-"+child.id]
    with pytest.raises(ValueError):
        migrate_world_state(world,forged.model_dump(mode="json"))
    # Ordinary dissolution cannot silently erase a separate mandate.
    player(world,after,"组织演化 解散 "+child.id,accepted=False)


def test_nonproperty_formation_authority_survives_actual_leader_replacement():
    from test_oae2_lifecycle import case as lifecycle_case,player
    from app.services.oae2_lifecycle import CONFIG as LIFE,records
    from app.services.oae_organization import CONFIG as OAE,organization_roster,permitted
    from app.services import urs_governance as ug,oae2_governance as gov
    from app.services.npl3_spawn import project_world
    from test_urs_rights import ref
    from test_urs_integration import command,tick,SCOPE
    world,state=lifecycle_case("古代王朝",autonomous=False)
    org=world.world_bible.mechanics[OAE]["organizations"]["guild"]
    org["assignments"]={"hero":"manager"}
    org["governance"]={"mode":"vote","autonomous":False,"voting_minutes":240}
    world.world_bible.mechanics[LIFE]["roots"]["guild"]["formation_rights"]={
        "kind":"department","rights":["root_authority"],"representative_office":"manager"}
    state=player(world,state,"组织演化 创建 guild department 地方官署 mira")
    fid=records(state)[-1].target
    child=ref("faction",fid)
    assert u.has_right(world,state,G,child,"root_authority")
    assert not u.has_right(world,state,G,child,"ownership")
    state=command(world,state,f"组织治理 交接 {fid} hero mira")
    m=gov.records(state)[-1]
    assert m.motion.electorate=={"hero":1}
    key=gov.identity(m)
    state=command(world,state,f"组织治理 表决 {key} 赞成")
    for _ in range(4):
        state,event=tick(world,state)
        if event and gov.records(state)[-1].kind=="resolution":
            break
    assert gov.records(state)[-1].status=="passed"
    assert organization_roster(world,state,fid)[1]=={"mira":"leader"}
    assert u.has_right(world,state,G,child,"root_authority")
    assert not u.has_right(world,state,M,child,"root_authority")
    assert permitted(world,state,fid,"mira","internal_reform")
    assert not permitted(world,state,fid,"hero","internal_reform")


def test_actual_autonomous_nonmarket_opportunity_without_player_consent():
    from test_urs_integration import individual_world,W
    from app.services.oae_organization import CONFIG
    world=individual_world("修仙宗门")
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"]={"worker":"manager"}
    world.world_bible.mechanics["attributes"]["qualification"]={"label":"贡献与资格","kind":"integer","default":80,"minimum":0,"maximum":1000}
    world.world_bible.entities=[rights_pool("access",G,[(M,1)],["use"],mode="eligibility",
        representatives={"guild":"manager"},investment_policy={
          "signal_attribute":"qualification","candidate_attribute":"qualification",
          "minimum_candidate_value":50,"action":"internal_reform","interval_minutes":15,
          "subscribers":[W.model_dump(mode="json")],"issue_units":1,"min_payment":0,"max_payment":0})]
    start=create_initial_world_state(world,OPENING)
    state=primary(world,start,1)
    for _ in range(8):
        previous=state
        candidate=primary(world,state,15)
        state,event=F3.apply_urs_rights(world,previous,candidate)
        if u.has_right(world,state,W,G,"use"):
            break
    assert u.has_right(world,state,W,G,"use")
    assert not u.has_right(world,state,H,G,"use")
    assert not u.has_right(world,state,W,G,"ownership")
    assert state.entity_attributes==start.entity_attributes
    records=tx._read(world,state)[2]["access"]
    assert len(records)==3 and all(r.actor!="hero" for r in records)
    assert records[-1].settled
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state


def test_actual_market_discovered_issue_reuses_generic_offer_and_consent():
    from app.services.oae_organization import CONFIG
    from app.services import urs_investment as opp
    from test_urs_integration import consent
    world,_=case()
    raw=world.world_bible.entities[-1].components[u.CONFIG].data
    raw.pop("standing_distribution")
    raw["governs_offices"]=["manager"]
    raw["financial_approval"]="charter"
    raw["investment_policy"]={"market":"local","subscribers":[M.model_dump(mode="json")],
        "issue_units":25,"min_payment":1,"max_payment":20,"cash_target":200}
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["governance"]={
        "mode":"vote","autonomous":False}
    start=create_initial_world_state(world,OPENING)
    state=advance(world,start,60)
    probe=primary(world,state,0)
    spec=u.current_entries(world,probe)["equity"][1]
    options=opp.discover(world,probe,spec,[])
    assert len(options)==1
    key,(term,quote)=next(iter(options.items()))
    assert term.units==25 and term.cash==12
    state=consent(world,state,"equity",key,H)
    state=consent(world,state,"equity",key,M)
    assert not tx._read(world,state)[2]["equity"][-1].settled
    state=consent(world,state,"equity",key,G,"worker")
    assert tx._read(world,state)[2]["equity"][-1].settled
    assert u.direct_fraction(world,state,H,G,"vote")==Fraction(60,125)
    assert amount(state,M)==amount(start,M)-12
    assert amount(state,G)==amount(start,G)+60+12
    assert total(world,state)==total(world,start)


@pytest.mark.parametrize("saved",[False,True])
def test_npc_creates_noncommercial_organization_with_explicit_mandate_in_real_http(offline,monkeypatch,saved):
    from test_oae2_lifecycle import case as lifecycle_case,total as lifecycle_total
    from app.repositories.sessions import append_turn
    from app.services.oae2_lifecycle import CONFIG as LIFE,records
    from app.services.oae_organization import CONFIG as OAE
    from test_urs_rights import ref
    world,state=lifecycle_case("修仙宗门")
    org=world.world_bible.mechanics[OAE]["organizations"]["guild"]
    org["assignments"]={"mira":"manager"}
    org["governance"]={"mode":"vote","autonomous":False}
    world.world_bible.mechanics[LIFE]["roots"]["guild"]["formation_rights"]={
        "kind":"organization","rights":["root_authority"],"representative_office":"manager",
        "resource_attribute":"money","initial_amount":5,"reserve":10,"resource_action":"internal_reform"}
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state.turn_index=1
        assert append_turn(sid,"fixture",OPENING,["fixture"],state,0)==1
        endpoint=f"/api/sessions/{sid}/turns"
        body={"player_action":"观察","director_preference":"no_intervention"}
    else:
        endpoint="/api/game/turn"
        body={"player_action":"观察","director_preference":"no_intervention",
            "world":world.model_dump(mode="json"),"world_state":state.model_dump(mode="json")}
    response=offline.post(endpoint,json=body)
    assert response.status_code==200,response.text
    result=WorldState.model_validate(response.json()["world_state"])
    r,=records(result)
    assert r.autonomous and r.actor=="mira" and "hero" not in r.members
    child=ref("faction",r.target)
    assert u.has_right(world,result,G,child,"root_authority")
    assert not u.has_right(world,result,M,child,"root_authority")
    assert not u.has_right(world,result,G,child,"ownership")
    assert lifecycle_total(result)==lifecycle_total(state)
    assert amount(result,child)==5
    if saved:
        assert get_session(sid)["world_state"]==result


def delegation_case(genre="现代企业", root=False):
    from test_oae2_lifecycle import case as lifecycle_case
    from app.services.oae2_lifecycle import CONFIG as LIFE
    from app.services.oae_organization import CONFIG as OAE
    world,state=lifecycle_case(genre,autonomous=False)
    p=world.world_bible.mechanics[OAE]["organizations"]["guild"]
    p["assignments"]={"hero":"manager"}
    p["governance"]={"mode":"vote","autonomous":True,"voting_minutes":240}
    mandate={"kind":"organization","rights":["root_authority"] if root else ["ownership","vote","revenue"],
        "mode":"exclusive" if root else "share","initial_units":1 if root else 100,
        "representative_office":"manager","delegation":True,"responsibility_weight":3,
        "offices":{"leader":{"title":"初始负责人","actions":["internal_reform"],"rank":60},
                   "seat":{"title":"议事席位","actions":["internal_reform"],"rank":80},
                   "executive":{"title":"执行负责人","actions":["trade"],"rank":40}},
        "board_offices":["seat"],"managed_offices":["executive"]}
    if not root:
        mandate["coholders"]=[{"holder":M.model_dump(mode="json"),"units":30}]
        mandate.update(resource_attribute="money",initial_amount=7,reserve=10)
    world.world_bible.mechanics[LIFE]["roots"]["guild"]["formation_rights"]=mandate
    return world,state


def close_motion(world,state):
    from test_urs_integration import tick
    from app.services import oae2_governance as gov
    for _ in range(20):
        state,event=tick(world,state)
        if event and gov.records(state)[-1].kind=="resolution":
            return state
    pytest.fail("no governance resolution")


@pytest.mark.parametrize("genre,root",[("现代企业",False),("古代王朝",True),("修仙宗门",True)])
def test_majority_formation_dispatch_and_independent_board(genre,root):
    from test_oae2_lifecycle import player,total as lifecycle_total
    from test_urs_integration import command
    from app.services.oae2_lifecycle import records
    from app.services.oae_organization import organization_roster,permitted,CONFIG as OAE
    from app.services import urs_foundation as formation,urs_governance as ug,oae2_governance as gov
    from test_urs_rights import ref
    world,start=delegation_case(genre,root)
    state=player(world,start,"组织演化 创建 guild organization 新组织 mira")
    fid=records(state)[-1].target
    child=ref("faction",fid)
    if root:
        assert u.has_right(world,state,G,child,"root_authority")
        assert not u.has_right(world,state,G,child,"ownership")
    else:
        assert u.direct_fraction(world,state,G,child,"ownership")==Fraction(7,10)
        assert u.direct_fraction(world,state,M,child,"ownership")==Fraction(3,10)
        assert ug.majority_control(world,state,G,child)
    assert lifecycle_total(state)==lifecycle_total(start)
    assert "worker" not in organization_roster(world,state,fid)[0]
    state=command(world,state,f"组织治理 任命 {fid} seat worker")
    motion=gov.records(state)[-1]
    assert motion.motion.sponsor=="guild"
    assert motion.motion.electorate==({"hero":1} if root else {"hero":70,"mira":30})
    assert "worker" not in organization_roster(world,state,fid)[0]
    state=command(world,state,f"组织治理 表决 {gov.identity(motion)} 赞成")
    state=close_motion(world,state)
    assert gov.records(state)[-1].status=="passed"
    assert organization_roster(world,state,fid)[1]["worker"]=="seat"
    assert formation.mandate_for(world,state,fid)[0]["delegates"]["worker"]=="guild"
    assert "worker" in organization_roster(world,state,"guild")[0]
    assert not permitted(world,state,fid,"worker","trade")
    assert not permitted(world,state,fid,"hero","trade")
    command(world,state,f"组织治理 任命 {fid} executive mira",ok=False)
    # Board actor independently nominates a target-organization member.
    before=state
    candidate=primary(world,state,1)
    state,event=gov.settle(world,candidate,"worker",("appoint",(fid,"executive","mira")),
        scope=("ephemeral","ephemeral"),autonomous=True)
    assert event
    ug.validate_continuation(world,before,state)
    m=gov.records(state)[-1].motion
    assert m.electorate=={"worker":1} and m.sponsor is None
    state=close_motion(world,state)
    assert gov.records(state)[-1].status=="passed"
    assert organization_roster(world,state,fid)[1]["mira"]=="executive"
    assert permitted(world,state,fid,"mira","trade")
    assert not permitted(world,state,fid,"hero","trade")
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
    state=command(world,state,f"组织治理 罢免 {fid} worker")
    motion=gov.records(state)[-1]
    state=command(world,state,f"组织治理 表决 {gov.identity(motion)} 赞成")
    state=close_motion(world,state)
    assert gov.records(state)[-1].status=="passed"
    assert "worker" not in organization_roster(world,state,fid)[1]
    assert "worker" not in formation.mandate_for(world,state,fid)[0]["delegates"]
    assert not permitted(world,state,fid,"worker","internal_reform")


def test_dispatch_requires_candidate_consent_and_refuses_unrelated_outsider():
    from test_oae2_lifecycle import player
    from test_urs_integration import command
    from app.services.oae2_lifecycle import records
    from app.services.oae_organization import organization_roster
    from app.services import oae2_governance as gov,urs_foundation as formation
    world,state=delegation_case()
    state=player(world,state,"组织演化 创建 guild organization 新组织 mira")
    fid=records(state)[-1].target
    state=command(world,state,f"组织治理 任命 {fid} seat worker")
    original=gov.records(state)[-1]
    key=gov.identity(original)
    state=command(world,state,f"组织治理 表决 {key} 赞成")
    # Explicit autonomous candidate refusal on the actual D04 ballot path.
    candidate=primary(world,state,1)
    state,event=gov.settle(world,candidate,"worker",("ballot",(key,"no")),
        scope=("ephemeral","ephemeral"),autonomous=True)
    assert event
    state=close_motion(world,state)
    assert gov.records(state)[-1].status=="rejected"
    assert "worker" not in organization_roster(world,state,fid)[0]
    assert not formation.mandate_for(world,state,fid)[0]["delegates"]


def test_delegate_interest_changes_with_actual_relationship_and_stops_after_revoke():
    from test_oae2_lifecycle import player
    from test_urs_integration import command
    from app.services.oae2_lifecycle import records
    from app.services import oae2_governance as gov,urs_foundation as formation
    world,state=delegation_case()
    state=player(world,state,"组织演化 创建 guild organization 新组织 mira")
    fid=records(state)[-1].target
    state=command(world,state,f"组织治理 任命 {fid} seat worker")
    key=gov.identity(gov.records(state)[-1])
    state=command(world,state,f"组织治理 表决 {key} 赞成")
    state=close_motion(world,state)
    relation=next(r for r in state.npc_relationships if r.source_character_id=="worker" and r.target_character_id=="hero")
    relation.trust=90
    good=formation.delegated_utility(world,state,fid,"worker",20)
    assert good>0
    relation.trust=10
    bad=formation.delegated_utility(world,state,fid,"worker",20)
    assert bad<0
    state=command(world,state,f"组织治理 罢免 {fid} worker")
    key=gov.identity(gov.records(state)[-1])
    state=command(world,state,f"组织治理 表决 {key} 赞成")
    state=close_motion(world,state)
    assert formation.delegated_utility(world,state,fid,"worker",20)==0


@pytest.mark.parametrize("saved",[False,True])
def test_dispatch_actual_http_and_authorized_oversight(offline,monkeypatch,saved):
    from app.repositories.sessions import append_turn
    from app.services.oae2_lifecycle import records
    from app.services.oae_organization import organization_roster
    from app.services.oae_management import organization_view
    from app.services import oae2_governance as gov,urs_foundation as formation
    world,state=delegation_case()
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state.turn_index=1
        assert append_turn(sid,"fixture",OPENING,["fixture"],state,0)==1
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    def call(action):
        nonlocal state
        body={"player_action":action,"director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        response=offline.post(endpoint,json=body)
        assert response.status_code==200,response.text
        state=WorldState.model_validate(response.json()["world_state"])
        if saved:
            assert get_session(sid)["world_state"]==state
    call("组织演化 创建 guild organization 新组织 mira")
    fid=records(state)[-1].target
    call(f"组织治理 任命 {fid} seat worker")
    key=gov.identity(gov.records(state)[-1])
    call(f"组织治理 表决 {key} 赞成")
    for _ in range(20):
        call("观察")
        if key in gov.history(state)[2]:
            break
    assert gov.history(state)[2][key].status=="passed"
    assert organization_roster(world,state,fid)[1]["worker"]=="seat"
    assert organization_view(world,state,"guild")["delegated_offices"]==[
        {"organization":fid,"actor":"worker","office":"seat","known_merit":0}]
    assert formation.responsibility_view(world,state,"guild","mira")==[]
    from app.services import oae2_compaction as compact,oae2_lifecycle as life
    # Force the same actual trusted compactor used by saved turns to rebase
    # this small fixture rather than manufacturing dozens of journal rows.
    monkeypatch.setattr(life,"MAX_RECEIPTS",2)
    rebased=compact.compact_saved_state(world,state)
    assert compact.roster_bases(rebased)
    assert formation.mandate_for(world,rebased,fid)[0]["delegates"]=={"worker":"guild"}
    assert organization_roster(world,rebased,fid)[1]["worker"]=="seat"
    assert organization_view(world,rebased,"guild")["delegated_offices"]==organization_view(world,state,"guild")["delegated_offices"]
    assert migrate_world_state(world,rebased.model_dump(mode="json"))[0]==rebased
