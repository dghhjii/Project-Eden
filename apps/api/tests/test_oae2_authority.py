"""D08/D09: formal title vs real control, scoped economics and hierarchy."""
import pytest
from app import main as api
from app.schemas import CacheMetrics,StateDelta,WorldState,WorldFaction
from app.repositories.sessions import create_session,append_turn,get_session
from app.services.state_transition import StateTransitionService,migrate_world_state
from app.services.state_engine import create_initial_world_state
from app.services.oae_organization import CONFIG,policies,organization_roster,permitted,power_profile,perceived_power
from app.services.oae2_authority import records,identity,active_grants,operation_allowed,validate_snapshot,validate_continuation
from app.services.oae2_opportunity import records as work_records,merit
from app.services.oae_management import organization_view
from app.services.oae2_order_opportunity import records as order_records
from test_oae2_opportunity import case as work_case,stocks
from test_oae2_order_opportunity import case as order_case
from test_oae2_lifecycle import primary
from test_oae_operations import OPENING
from test_local_npc_behavior import offline
from test_npl3_orders import cash,stock

SCOPE=("ephemeral","ephemeral")


def case(genre="现代企业",*,term=120):
    world,state=work_case(genre,second=False)
    p=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    p["governance"]["autonomous"]=False
    p["offices"]["sovereign"]={"title":"名义领导人","rank":100,"actions":["other","trade","internal_reform"]}
    p["offices"]["clerk"]["rank"]=70
    p["offices"]["clerk"]["reports_to"]="sovereign"
    p["offices"]["clerk"]["jurisdictions"]={"other":{"debit_limits":{"原料":2}}}
    p["offices"]["junior"]={"title":"下属","rank":10,"actions":["other"],"reports_to":"clerk"}
    p["assignments"].update(hero="sovereign",advisor="junior")
    p["institution"]={"controls":{"other":{"office":"sovereign","delegate_minutes":term}}}
    p["controlled_resources"]={"other":"原料"}
    # Work fixture intentionally zeroes incoming worker trust to test merit.
    # This fixture explicitly establishes a real loyal subordinate instead.
    next(r for r in state.npc_relationships if r.source_character_id=="advisor" and r.target_character_id=="worker").trust=70
    return world,state


def command(world,state,text,ok=True):
    baseline=primary(world,state,0)
    after,event=StateTransitionService.apply_oae2_authority(world,state,baseline,player_action=text)
    assert (event is not None)==ok,text
    if not ok:
        assert after==baseline
    else:
        assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    return after,event


def work(world,state,minutes=15):
    baseline=primary(world,state,minutes)
    after,event=StateTransitionService.apply_oae2_opportunity(world,state,baseline,scope=SCOPE)
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    return after,event


@pytest.mark.parametrize("genre",["现代企业","古代朝堂","修仙宗门","学校社团"])
@pytest.mark.parametrize("saved",[False,True])
def test_http_actual_control_delegation_then_revoke_without_title_change(offline,monkeypatch,genre,saved):
    world,state=case(genre)
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state.turn_index=1
        assert append_turn(sid,"fixture",OPENING,["fixture"],state,0)==1
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    def call(action,status=200):
        nonlocal state
        body={"player_action":action,"director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        response=offline.post(endpoint,json=body)
        assert response.status_code==status,response.text
        if status==200:
            state=WorldState.model_validate(response.json()["world_state"])
            if saved:
                assert get_session(sid)["world_state"]==state
    assert permitted(world,state,"guild","hero","other")
    assert not permitted(world,state,"guild","worker","other")
    call(f"界面行动 {state.turn_index} 等待 15")
    assert not work_records(state)
    call("组织权限 委托 guild worker other")
    grant=records(state)[-1]
    assert grant.kind=="delegate"
    assert organization_roster(world,state,"guild")[1]["hero"]=="sovereign"
    assert organization_roster(world,state,"guild")[1]["worker"]=="clerk"
    assert not permitted(world,state,"guild","hero","other")
    assert permitted(world,state,"guild","hero","trade")
    assert permitted(world,state,"guild","worker","other")
    assert not permitted(world,state,"guild","worker","trade")
    actual=power_profile(world,state,"guild","worker","other")
    nominal=power_profile(world,state,"guild","hero","other")
    assert actual["office_rank"]==70 and actual["controlled_resource"]==2
    assert nominal["office_rank"]==100 and nominal["nominal_authority"] and not nominal["effective_authority"]
    assert nominal["controlled_resource"] is None
    assert actual["subordinate_count"]>=1
    assert perceived_power(world,state,"guild","mira","worker","other")["known_authority_events"]==[]
    assert not organization_view(world,state,"guild")["own_authority"]["other"]["effective_authority"]
    call("组织权限 委托 guild advisor other",409)
    for _ in range(3):
        call(f"界面行动 {state.turn_index} 等待 15")
    assert work_records(state)[-1].stage=="success"
    assert stocks(state)=={"原料":48,"成果":25}
    assert merit(state,"guild","worker")==23
    call("组织权限 撤销 "+identity(grant))
    assert permitted(world,state,"guild","hero","other")
    assert not permitted(world,state,"guild","worker","other")
    assert active_grants(world,state)=={}
    call("组织权限 撤销 "+identity(grant),409)
    validate_snapshot(world,state)


def test_expired_grant_is_not_reused_and_no_unearned_merit():
    world,state=case(term=15)
    state,_=command(world,state,"组织权限 委托 guild worker other")
    before=state
    after,_=work(world,state)
    assert not active_grants(world,after)
    assert permitted(world,after,"guild","hero","other")
    assert not permitted(world,after,"guild","worker","other")
    assert not work_records(after) and stocks(after)==stocks(before)
    assert merit(after,"guild","worker")==0
    assert len(records(after))==1


def test_delegation_cannot_expand_issuer_limit():
    world,state=case()
    p=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    p["offices"]["sovereign"]["jurisdictions"]={"other":{"debit_limits":{"原料":1}}}
    after,event=command(world,state,"组织权限 委托 guild worker other",ok=False)
    assert event is None and not records(after)
    assert operation_allowed(world,after,"guild","hero","other",debits={"原料":1})
    assert not operation_allowed(world,after,"guild","hero","other",debits={"原料":2})


def parent_case(*,npc=False,cap=2):
    world,old=work_case(second=False)
    world.world_bible.factions.append(WorldFaction(id="hq",name="上级机构",goal="监督经营"))
    parent_actor="mira" if npc else "hero"
    next(c for c in world.world_bible.characters if c.id==parent_actor).faction_ids.append("hq")
    orgs=world.world_bible.mechanics[CONFIG]["organizations"]
    orgs["hq"]={"offices":{"board":{"title":"上级主管","actions":["internal_reform"],"rank":90}},
        "assignments":{parent_actor:"board"}}
    p=orgs["guild"]
    p["parent_id"]="hq"
    p["governance"]["autonomous"]=False
    p["institution"]={"autonomous_approval":npc,"approval_trust":50,"interval_minutes":15}
    p["offices"]["clerk"]["jurisdictions"]={"other":{"parent_approval":True,"approver_office":"board",
        "approval_minutes":120,"debit_limits":{"原料":cap}}}
    state=create_initial_world_state(world,OPENING)
    state.faction_states[0].resource_levels={"原料":50,"成果":20}
    state.entity_attributes["character:worker"]["money"]=80
    state.npc_relationships=old.npc_relationships
    if npc:
        next(r for r in state.npc_relationships if r.source_character_id=="mira" and r.target_character_id=="worker").trust=80
    return world,state


@pytest.mark.parametrize("cap",[1,2])
def test_parent_approval_controls_real_production_but_never_expands_budget(cap):
    world,state=parent_case(cap=cap)
    state,_=work(world,state)
    assert not work_records(state)
    assert not permitted(world,state,"guild","worker","other")
    assert not permitted(world,state,"hq","worker","internal_reform")
    state,_=command(world,state,"组织权限 审批 guild worker other")
    r=records(state)[-1]
    assert r.issuer_faction=="hq" and r.issuer=="hero"
    assert permitted(world,state,"guild","worker","other")
    assert not operation_allowed(world,state,"guild","worker","other",debits={"原料":cap+1})
    assert not operation_allowed(world,state,"guild","worker","other",debits={"unknown":1})
    assert not operation_allowed(world,state,"guild","worker","other")
    for _ in range(3):
        state,_=work(world,state)
    if cap==2:
        assert work_records(state)[-1].stage=="success"
        assert stocks(state)["成果"]==25
    else:
        assert not work_records(state)
        assert stocks(state)["成果"]==20


def test_npc_supervisor_independent_approval_and_revoke():
    world,state=parent_case(npc=True)
    baseline=primary(world,state,15)
    state,event=StateTransitionService.apply_oae2_authority(world,state,baseline)
    assert event and records(state)[-1].issuer=="mira"
    assert permitted(world,state,"guild","worker","other")
    next(r for r in state.npc_relationships if r.source_character_id=="mira" and r.target_character_id=="worker").trust=-90
    baseline=primary(world,state,15)
    state,event=StateTransitionService.apply_oae2_authority(world,state,baseline)
    assert event and records(state)[-1].kind=="revoke"
    assert not permitted(world,state,"guild","worker","other")


def test_budget_and_target_limits_in_real_funded_order_consumer():
    world,state=order_case()
    orgs=world.world_bible.mechanics[CONFIG]["organizations"]
    for key in ("guild","buyer"):
        orgs[key]["institution"]={}
    orgs["guild"]["offices"]["manager"]["jurisdictions"]={"trade":{"targets":["buyer"],"debit_limits":{"goods":2}}}
    orgs["buyer"]["offices"]["manager"]["jurisdictions"]={"trade":{"targets":["guild"],"debit_limits":{"money":10}}}
    for _ in range(3):
        baseline=primary(world,state,15)
        state,_=StateTransitionService.apply_oae2_order_opportunity(world,state,baseline)
    assert order_records(state)[0].quantity==2
    assert order_records(state)[-1].stage=="delivered"
    assert (cash(state,"guild"),cash(state,"buyer"))==(30,10)
    assert (stock(state,"guild"),stock(state,"buyer"))==(48,52)
    assert not operation_allowed(world,state,"guild","worker","trade",target="hq",debits={"goods":1})


def test_direct_f2_group_handler_cannot_bypass_caps_or_target_scope():
    from test_group_operation_handler import make_case
    from app.services.action_preconditions import build_action_validation_context,validate_action_preconditions
    from app.services.action_executor import ActionExecutor
    context,request,proposal=make_case()
    world,state=context.world,context.state
    state.faction_states[0].member_character_ids=["member"]
    org={"institution":{},"offices":{"manager":{"title":"经理","actions":["trade"],
        "jurisdictions":{"trade":{"targets":["b"],"debit_limits":{"food":9}}}}},
        "assignments":{"member":"manager"}}
    world.world_bible.mechanics[CONFIG]={"version":1,"organizations":{"a":org}}
    def check():
        ctx=build_action_validation_context(world,state)
        return ctx,validate_action_preconditions(ctx,request,proposal)
    ctx,checked=check()
    assert not checked.is_valid
    org["offices"]["manager"]["jurisdictions"]["trade"]["debit_limits"]["food"]=10
    ctx,checked=check()
    assert checked.is_valid,checked.model_dump(mode="json")
    result=ActionExecutor().execute(ctx,request,proposal,checked)
    assert result.status=="accepted"
    assert result.candidate_state.faction_states[0].resource_levels["food"]==40
    org["offices"]["manager"]["jurisdictions"]["trade"]["targets"]=[]
    ctx,checked=check()
    assert not checked.is_valid


def test_history_rejects_tamper_and_invalid_institution():
    world,state=case()
    after,_=command(world,state,"组织权限 委托 guild worker other")
    bad=after.model_copy(deep=True)
    row=next(r for r in bad.entity_states if r.ref.id==identity(records(after)[-1]))
    row.components["eden_oae2_authority_receipt"].data["expires"]+=1
    with pytest.raises(ValueError):
        validate_snapshot(world,bad)
    bad=after.model_copy(deep=True)
    bad.entity_states=[r for r in bad.entity_states if r.ref.kind!="oae_authority"]
    with pytest.raises(ValueError):
        validate_continuation(after,bad)
    p=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    p["offices"]["sovereign"]["reports_to"]="clerk"
    with pytest.raises(ValueError):
        policies(world)


def test_accepted_office_change_permanently_invalidates_previous_delegation():
    from test_oae2_governance import command as gov,finish
    from app.services.oae2_governance import history
    world,state=case(term=10080)
    p=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    p["governance"].update(weights={"hero":10,"worker":1,"mira":1,"advisor":1},offices=["clerk"])
    state,_=command(world,state,"组织权限 委托 guild worker other")
    assert permitted(world,state,"guild","worker","other")
    state=gov(world,state,"组织治理 罢免 guild worker")
    key=next(reversed(history(state)[0]))
    state=gov(world,state,"组织治理 表决 "+key+" 赞成")
    state=finish(world,state)
    assert history(state)[2][key].status=="passed"
    assert active_grants(world,state)=={}
    assert permitted(world,state,"guild","hero","other")
    state=gov(world,state,"组织治理 任命 guild clerk worker")
    key=next(reversed(history(state)[0]))
    state=gov(world,state,"组织治理 表决 "+key+" 赞成")
    state=finish(world,state)
    assert history(state)[2][key].status=="passed"
    assert organization_roster(world,state,"guild")[1]["worker"]=="clerk"
    assert active_grants(world,state)=={}
    assert permitted(world,state,"guild","hero","other")
    assert not permitted(world,state,"guild","worker","other")


def test_npc_can_delegate_control_without_transferring_title():
    world,state=case()
    p=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    p["assignments"].update(hero="manager",mira="sovereign")
    p["institution"]["interval_minutes"]=15
    p["institution"]["controls"]["other"].update(autonomous=True,trust_threshold=50)
    # Trust helper includes half respect minus tension. Give the intended
    # delegate an unambiguous subjective advantage, not just raw trust.
    for rel in state.npc_relationships:
        if rel.source_character_id=="mira":
            rel.trust=90 if rel.target_character_id=="worker" else -40
            rel.respect=90 if rel.target_character_id=="worker" else 0
            rel.tension=0
    baseline=primary(world,state,15)
    state,event=StateTransitionService.apply_oae2_authority(world,state,baseline)
    assert event and records(state)[-1].kind=="delegate"
    assert records(state)[-1].issuer=="mira" and records(state)[-1].recipient=="worker"
    assert organization_roster(world,state,"guild")[1]["mira"]=="sovereign"
    assert not permitted(world,state,"guild","mira","other")
    assert permitted(world,state,"guild","worker","other")


def test_three_level_approval_chain_enforces_current_upstream_authority():
    world,old=parent_case(npc=True)
    world.world_bible.factions.append(WorldFaction(id="central",name="最高机构",goal="监督"))
    next(c for c in world.world_bible.characters if c.id=="hero").faction_ids.append("central")
    orgs=world.world_bible.mechanics[CONFIG]["organizations"]
    orgs["central"]={"offices":{"chief":{"title":"最高主管","actions":["internal_reform"],"rank":100}},
        "assignments":{"hero":"chief"}}
    orgs["hq"]["parent_id"]="central"
    orgs["hq"]["institution"]={}
    orgs["hq"]["offices"]["board"]["jurisdictions"]={"internal_reform":{
        "approver_office":"chief","parent_approval":True,"approval_minutes":240}}
    state=create_initial_world_state(world,OPENING)
    state.faction_states[0].resource_levels={"原料":50,"成果":20}
    state.entity_attributes["character:worker"]["money"]=80
    state.npc_relationships=old.npc_relationships
    assert not permitted(world,state,"hq","mira","internal_reform")
    baseline=primary(world,state,15)
    state,event=StateTransitionService.apply_oae2_authority(world,state,baseline)
    assert event is None
    state,_=command(world,state,"组织权限 审批 hq mira internal_reform")
    upper=records(state)[-1]
    assert permitted(world,state,"hq","mira","internal_reform")
    baseline=primary(world,state,15)
    state,event=StateTransitionService.apply_oae2_authority(world,state,baseline)
    assert event and records(state)[-1].issuer=="mira"
    assert permitted(world,state,"guild","worker","other")
    state,_=command(world,state,"组织权限 撤销 "+identity(upper))
    assert not permitted(world,state,"hq","mira","internal_reform")
    assert not permitted(world,state,"guild","worker","other")
    state,_=work(world,state)
    assert not work_records(state) and stocks(state)["成果"]==20


def test_fixed_contract_promotion_cannot_strip_trade_jurisdiction():
    from app.services.oae2_membership import contract_safe_office_change
    world,state=order_case()
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["institution"]={}
    scope={"targets":["buyer"],"debit_limits":{"goods":4}}
    org["offices"]["senior"]["jurisdictions"]={"trade":scope}
    assert contract_safe_office_change(world,state,"guild","worker","senior")
    scope["debit_limits"]["goods"]=1
    assert not contract_safe_office_change(world,state,"guild","worker","senior")
    scope["debit_limits"]["goods"]=4
    scope["targets"]=[]
    assert not contract_safe_office_change(world,state,"guild","worker","senior")
