"""Actual NPL3-02 F2/F3 consumers, not mock effect dispatch."""
from dataclasses import replace
import json
import pytest
from app.domain.entities import EntityDefinition, EntityRef, ComponentInstance, EntityProvenance
from app.schemas import RuleActionProposal, StateDelta, WorldState
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services import npl3_mechanism as m, npl3_effects as e
from app.repositories.sessions import create_session, get_session
from test_npl3_mechanism import case, step, const, balance, configuration, OPENING, SCOPE
from test_local_npc_behavior import offline
from test_objective_work import mechanics

def world_case():
    world,_=case()
    world.world_bible.entities=[]
    return world,create_initial_world_state(world)

def credit(attribute,n,**kwargs):
    return dict(kind="credit",attribute=attribute,amount=const(n),**kwargs)

def bundle(**kwargs):
    return {"owner_id":"hero","authority":"bundle","trigger":{"kind":"manual"},"bundle":kwargs}

def configure(world,state,key,spec,scope=SCOPE):
    state,view=StateTransitionService.apply_npl3_command(world,state,configuration(key,spec),scope=scope)
    assert view is not None
    return state

def use(world,state,key,scope=SCOPE):
    return StateTransitionService.apply_npl3_command(world,state,"机制 live-"+key+" 使用",scope=scope)

def modifier(slot,mode,n,rule="train",**kwargs):
    return dict(rule_id=rule,slot=slot,mode=mode,amount=const(n),**kwargs)

def mods(*items):
    return dict(owner_id="hero",authority="modifier",trigger={"kind":"manual"},modifiers=list(items))

def template(key,kind,rule=None):
    return EntityDefinition(ref=EntityRef(kind=kind,id=key),name=key,
        provenance=EntityProvenance(note="Synthetic reviewed template"),
        components={e.TEMPLATE:ComponentInstance(type_id=e.TEMPLATE,data={"kind":kind,"rule_id":rule})})

@pytest.mark.parametrize("saved",[False,True])
def test_atomic_conversion_actual_http(offline,saved):
    world,state=world_case()
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    def call(state,action,ok=True):
        body={"player_action":action,"director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        response=offline.post(endpoint,json=body)
        if not ok:
            assert response.status_code!=200
            return state
        assert response.status_code==200,response.text
        return WorldState.model_validate(response.json()["world_state"])
    state=call(state,configuration("convert",bundle(costs=[dict(kind="debit",attribute="money",amount=const(7))],
        effects=[credit("skill",3),credit("money",2)])))
    state=call(state,"机制 live-convert 使用")
    assert balance(state)==15 and state.entity_attributes["character:hero"]["skill"]==3
    state=call(state,configuration("bad",bundle(costs=[dict(kind="debit",attribute="money",amount=const(1))],
        effects=[credit("skill",1000)])))
    prior=state.model_copy(deep=True)
    call(state,"机制 live-bad 使用",False)
    if saved:
        assert get_session(sid)["world_state"]==prior

def test_replay_growth_pity_and_forged_commitment():
    world,state=world_case()
    state=configure(world,state,"draw",bundle(effects=[credit("skill",4,minimum_level=2)],
        rewards={"pity_after":2,"pity_id":"rare","options":[
            {"id":"common","weight":const(1),"effects":[credit("money",2,random_max=const(5))]},
            {"id":"rare","weight":const(0),"effects":[credit("money",20)]}]},
        growth={"experience":const(5),"thresholds":[5,20]}))
    end=step(world,state,0)
    proposal,=m.proposals_for(world,state,end,manual="live-draw")
    denied,event=StateTransitionService.apply_npl3_occurrence(world,state,end,replace(proposal,bundle_digest="0"*64),manual="live-draw")
    assert denied==end and event is None
    first,view=use(world,state,"draw")
    assert view and 22<=balance(first)<=25
    assert use(world,state,"draw")[0]==first
    second,view=use(world,first,"draw")
    assert view and balance(second)==balance(first)+20
    assert second.entity_attributes["character:hero"]["skill"]==4
    ent,_,_,fp=m.configs(world,second)["live-draw"]
    cursor=m.cursor_for(second,ent,fp)
    assert (cursor.experience,cursor.pity,cursor.last_reward,cursor.count)==(10,0,"rare",2)
    assert migrate_world_state(world,second.model_dump(mode="json"))[0]==second

def test_actual_inventory_ability_consumption_and_lease():
    world,state=world_case()
    world.world_bible.entities=[template("ore","item"),template("talent","ability","train")]
    state=create_initial_world_state(world)
    assert step(world,state,train=True).entity_attributes["character:hero"]["skill"]==0
    state=configure(world,state,"mint",bundle(effects=[dict(kind="create_asset",template_id="ore"),dict(kind="lease_ability",template_id="talent",duration_minutes=30)]))
    state,view=use(world,state,"mint")
    assert view and len(state.inventory)==1 and len(e.owned_assets(world,state,"hero"))==2
    assert state.inventory[0].item_id.startswith(e.PREFIX)
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
    state=step(world,state,train=True)
    assert state.entity_attributes["character:hero"]["skill"]==1
    state=configure(world,state,"consume",bundle(costs=[dict(kind="consume_asset",template_id="ore")],effects=[credit("money",7)]))
    state,view=use(world,state,"consume")
    assert view and not state.inventory and balance(state)==27
    state=step(world,state,30)
    assert not e.ability_rule_available(world,state,"hero","train")
    assert step(world,state,train=True).entity_attributes["character:hero"]["skill"]==1

def test_real_rule_stack_cost_waiver_and_pause():
    world,state=world_case()
    rule=world.world_bible.mechanics["actions"]["train"]
    rule["success_percent"]=0
    rule["costs"]=[{"role":"actor","attribute":"money","op":"add","value":-3}]
    state=create_initial_world_state(world)
    state=configure(world,state,"power",mods(modifier("success_percent","override",100),
        modifier("success_effects.0.value","add",1),modifier("success_effects.0.value","percent_bp",5000),
        modifier("success_effects.0.value","multiply_bp",20000),modifier("costs.0.value","override",0)))
    state=step(world,state,train=True)
    assert state.entity_attributes["character:hero"]["skill"]==6 and balance(state)==20
    state,view=StateTransitionService.apply_npl3_command(world,state,"机制 live-power 暂停",scope=SCOPE)
    assert view
    state=step(world,state,train=True)
    assert state.entity_attributes["character:hero"]["skill"]==6
    assert world.world_bible.mechanics["actions"]["train"]["costs"][0]["value"]==-3

def test_real_work_rate_checkpoint_resume():
    world,_=world_case()
    world.world_bible.mechanics=mechanics()
    world.world_bible.mechanics["attributes"]["energy"]["default"]=100
    world.world_bible.mechanics["attributes"]["progress"].update(default=0,maximum=1000)
    world.world_bible.mechanics["actions"]["practice"]["minutes"]=2
    state=create_initial_world_state(world)
    scope=("saved","synthetic")
    state=configure(world,state,"speed",mods(modifier("objective_work.base_rate","multiply_bp",1000000,rule="practice")),scope)
    def work(state):
        outcome=StateTransitionService.apply_with_outcome(world,state,
            StateDelta(time_advance_minutes=2,rule_actions=[RuleActionProposal(action_id="practice",summary="练习")]),
            state.turn_index+1,player_action="练习",replay_scope=scope)
        assert outcome.status=="accepted",outcome.warnings
        return outcome.state
    state=work(state)
    assert state.entity_attributes["character:hero"]["progress"]==200
    assert state.entity_attributes["character:hero"]["energy"]==98
    state,view=StateTransitionService.apply_npl3_command(world,state,"机制 live-speed 暂停",scope=scope)
    assert view
    state=work(state)
    assert state.entity_attributes["character:hero"]["progress"]==202
    assert state.entity_attributes["character:hero"]["energy"]==96
