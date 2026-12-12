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

@pytest.mark.parametrize("approved",[True,False])
def test_reviewed_social_bundle_precedes_default_only_with_exact_actor_evidence(offline,monkeypatch,approved):
    from test_npl2_n03_social_information import contract
    from test_story_patterns import prepare
    from test_director_opportunities import both,configure_api
    from test_f6_exit_matrix import seed
    world,initial,_=prepare()
    initial.current_location_id="port"
    base,_=world_case()
    world.world_bible.mechanics=base.world_bible.mechanics
    for c in world.world_bible.characters:
        initial.entity_attributes["character:"+c.id]={"money":20,"skill":0}
    for faction in world.world_bible.factions:
        initial.entity_attributes["faction:"+faction.id]={"money":20,"skill":0}
    contract(world,"meeting","relationship_change","turn-5-npc-interaction-meeting")
    expr=m.Expression(op="known_event_count",key="npc_interaction")
    count=m.evaluate(expr,world,initial,"mira")
    spec={"owner_id":"mira","authority":"bundle","trigger":{"kind":"condition","condition":{
        "op":"gte","args":[expr.model_dump(mode="json"),const(count+1)]}},
        "bundle":{"effects":[{"kind":"reviewed_capability","capability":"social_information",
        "operation":"relationship_change","template_id":"meeting"},credit("money",7)]}}
    world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=m.KIND,id="social-bonus"),
        name="reviewed social bonus",provenance=EntityProvenance(note="Reviewed synthetic social binding"),
        components={m.CONFIG:ComponentInstance(type_id=m.CONFIG,data=spec)}))
    configure_api(monkeypatch,{"time_advance_minutes":0,"npc_interactions":[{
        "id":"meeting","actor_character_id":"mira" if approved else "worker",
        "target_character_id":"worker" if approved else "mira","interaction_type":"conversation",
        "location_id":"port","summary":"自主选择交流"}]})
    sid=seed(world,initial)
    result=both(offline,world,initial.model_dump(mode="json"),sid,"我想与在场同伴谈谈近况","npl3-social-"+str(approved))
    state=WorldState.model_validate(result["world_state"])
    assert balance(state,"mira")==20+7*int(approved)
    own=[event for event in state.events if event.actor_ref==EntityRef(kind=m.KIND,id="social-bonus")]
    assert len(own)==int(approved)
    if approved:
        record=next(r for r in state.npc_relationships if r.source_character_id=="mira" and r.target_character_id=="worker")
        assert record.familiarity>=1


def test_actual_batched_entity_instances_and_owned_scope():
    world,state=world_case()
    world.world_bible.entities=[template("worker-token","asset")]
    state=create_initial_world_state(world)
    state=configure(world,state,"mint",bundle(effects=[dict(kind="create_asset",template_id="worker-token",quantity=const(3))]))
    state,view=use(world,state,"mint")
    assert view
    created={r.ref.id for r,_ in e.owned_assets(world,state,"hero","worker-token")}
    assert len(created)==3
    state=configure(world,state,"copy",bundle(effects=[dict(kind="copy_asset",template_id="worker-token",quantity=const(2))]))
    state,view=use(world,state,"copy")
    assert view
    copies={r.ref.id for r,_ in e.owned_assets(world,state,"hero","worker-token")}
    assert len(copies)==5 and created<=copies
    state=configure(world,state,"convert",bundle(costs=[dict(kind="consume_asset",template_id="worker-token",quantity=const(2))],
        effects=[credit("money",10)]))
    state,view=use(world,state,"convert")
    assert view and balance(state)==30 and len(e.owned_assets(world,state,"hero"))==3
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state

def test_actual_random_multiplier_and_attribute_transfer():
    world,state=world_case()
    state=configure(world,state,"multiply",bundle(effects=[credit("money",10,multiplier_min_bp=const(20000),multiplier_max_bp=const(30000)),
        dict(kind="transfer",attribute="money",target_id="mira",amount=const(4))]))
    after,view=use(world,state,"multiply")
    assert view and 36<=balance(after)<=46 and balance(after,"mira")==24
    assert use(world,state,"multiply")[0]==after

def test_actual_production_yield_uses_resource_limits():
    world,_=world_case()
    world.world_bible.mechanics=mechanics("production")
    world.world_bible.mechanics["attributes"]["progress"]["maximum"]=100
    state=create_initial_world_state(world)
    state=configure(world,state,"yield",mods(modifier("objective_work.yield_per_batch","multiply_bp",30000,rule="practice")))
    outcome=StateTransitionService.apply_with_outcome(world,state,StateDelta(time_advance_minutes=6,
        rule_actions=[RuleActionProposal(action_id="practice",summary="练习")]),state.turn_index+1,player_action="练习")
    assert outcome.status=="accepted",outcome.warnings
    assert outcome.state.entity_attributes["character:hero"]=={"energy":1,"progress":6}

def test_existing_opportunity_not_free_claim_and_replay():
    from test_director_opportunities import prepare,configure as authored_opportunity
    from app.services.opportunity_rules import claim_available
    world,state,_=prepare()
    authored_opportunity(world,goal="g2")
    state.entity_attributes["character:hero"]={"credit":0}
    state=configure(world,state,"offer",bundle(effects=[dict(kind="reviewed_capability",capability="opportunity_open",
        operation="opportunity_open",template_id="slot")]))
    after,view=use(world,state,"offer")
    assert view and claim_available(world,after,"slot")
    assert after.entity_attributes["character:hero"]["credit"]==0
    denied,view=use(world,after,"offer")
    assert view is None and denied==after
    outcome=StateTransitionService.apply_with_outcome(world,after,StateDelta(time_advance_minutes=0,
        rule_actions=[RuleActionProposal(action_id="opportunity_slot",summary="领取试行名额")]),
        after.turn_index+1,player_action="领取试行名额")
    assert outcome.state.entity_attributes["character:hero"]["credit"]==1
    assert not claim_available(world,outcome.state,"slot")


@pytest.mark.parametrize("scope",[("ephemeral","ephemeral"),("saved","synthetic-npl3-check")])
def test_v2_check_modifier_actual_f3_replay_and_pause(scope):
    from test_objective_resolution import mechanics as check_mechanics
    from app.services.objective_resolution import replay_public_check
    from app.services.world_profile import resolve_world_profile
    from app.services.npl3_modifiers import project_package

    world,_=world_case()
    world.world_bible.mechanics=check_mechanics(
        formula_version=2, probability_exponent=2, difficulty=90, efficiency_bp=0)
    state=create_initial_world_state(world)
    actor="character:hero"

    def attempt(snapshot, expected):
        result=StateTransitionService.apply_with_outcome(
            world,snapshot,StateDelta(time_advance_minutes=15,rule_actions=[
                RuleActionProposal(action_id="practice",summary="练习")]),
            snapshot.turn_index+1,player_action="练习",replay_scope=scope)
        assert result.status=="accepted",result.warnings
        after=result.state
        event=next(e for e in after.events if e.turn_index==after.turn_index and e.event_type=="rule_action")
        sample=replay_public_check(event.summary,world_id=world.id,scope=scope,
            attempt_id=event.id,actor_key=actor)
        assert sample.accepted is expected
        assert after.entity_attributes[actor]["energy"]==snapshot.entity_attributes[actor]["energy"]-5
        assert after.entity_attributes[actor]["progress"]==snapshot.entity_attributes[actor]["progress"]+(10 if expected else 1)
        return after

    attempt(state,False)
    state=configure(world,state,"v2-boost",mods(
        modifier("objective_check.efficiency_bp","override",20000,rule="practice"),
        modifier("objective_check.difficulty","override",0,rule="practice"),
        modifier("objective_check.probability_exponent","override",4,rule="practice")),scope)
    base=resolve_world_profile(world.world_bible).rule_package
    effective=project_package(world,state,base,"hero","practice")
    assert effective.actions["practice"].objective_check.probability_exponent==4
    assert base.actions["practice"].objective_check.probability_exponent==2
    after=attempt(state,True)
    after,view=StateTransitionService.apply_npl3_command(world,after,"机制 live-v2-boost 暂停",scope=scope)
    assert view
    assert project_package(world,after,base,"hero","practice") is base
    attempt(after,False)


@pytest.mark.parametrize("kind",["mixed","layered","graded"])
def test_advanced_check_modifier_real_f3_settlement(kind):
    from test_mixed_attributes import mixed_world,layered_world
    from test_ure_check_settlement import graded_world
    from app.services.objective_resolution import replay_public_check
    from app.services.world_profile import resolve_world_profile
    from app.services.npl3_modifiers import project_package
    from app.services.rule_engine import GradedActionRule

    world=graded_world(40,200) if kind=="graded" else (mixed_world() if kind=="mixed" else layered_world())
    check=world.world_bible.mechanics["actions"]["practice"]["objective_check"]
    check["efficiency_bp"]=0
    state=create_initial_world_state(world)
    scope=("ephemeral","ephemeral")
    actor="character:lyra"
    spec=dict(mods(modifier("objective_check.efficiency_bp","override",20000,rule="practice"),
                   modifier("objective_check.difficulty","override",0,rule="practice")),owner_id="lyra")
    state=configure(world,state,"advanced-boost",spec,scope)
    package=resolve_world_profile(world.world_bible).rule_package
    effective=project_package(world,state,package,"lyra","practice",graded_source=True)
    assert type(effective.actions["practice"].objective_check) is type(package.actions["practice"].objective_check)
    assert effective.actions["practice"].objective_check.efficiency_bp==20000
    assert effective.actions["practice"].objective_check.difficulty==(40 if kind=="graded" else 0)
    outcome=StateTransitionService.apply_with_outcome(world,state,
        StateDelta(time_advance_minutes=15,rule_actions=[RuleActionProposal(action_id="practice",summary="练习")]),
        state.turn_index+1,player_action="练习",replay_scope=scope)
    assert outcome.status=="accepted",outcome.warnings
    event=next(e for e in outcome.state.events if e.turn_index==outcome.state.turn_index and e.event_type=="rule_action")
    if kind=="graded":
        assert "grade=success" in event.summary
        assert outcome.state.entity_attributes[actor]["progress"]==state.entity_attributes[actor]["progress"]+3
    else:
        assert replay_public_check(event.summary,world_id=world.id,scope=scope,attempt_id=event.id,actor_key=actor).accepted
    assert check["efficiency_bp"]==0


def test_actual_ability_copy_has_unique_identity_and_cannot_launder_temporary_lease():
    world,_=world_case()
    world.world_bible.entities=[template("talent","ability","train")]
    state=create_initial_world_state(world)
    state=configure(world,state,"copy",bundle(effects=[{"kind":"copy_asset","template_id":"talent"}]))
    assert use(world,state,"copy")== (state,None)
    state=configure(world,state,"lease",bundle(effects=[{"kind":"lease_ability","template_id":"talent","duration_minutes":15}]))
    state,view=use(world,state,"lease")
    assert view and e.ability_rule_available(world,state,"hero","train")
    assert use(world,state,"copy")== (state,None)
    state=step(world,state,15)
    assert not e.ability_rule_available(world,state,"hero","train")
    state=configure(world,state,"grant",bundle(effects=[{"kind":"create_asset","template_id":"talent"}]))
    state,view=use(world,state,"grant")
    assert view
    original,=e.owned_assets(world,state,"hero","talent")
    state,view=use(world,state,"copy")
    assert view
    copies=e.owned_assets(world,state,"hero","talent")
    assert len(copies)==2 and len({row.ref.storage_key for row,_ in copies})==2
    assert original[0].ref.storage_key in {row.ref.storage_key for row,_ in copies}
    state=configure(world,state,"consume",bundle(costs=[{"kind":"consume_asset","template_id":"talent"}],
        effects=[credit("money",1)]))
    state,view=use(world,state,"consume")
    assert view and len(e.owned_assets(world,state,"hero","talent"))==1
    assert e.ability_rule_available(world,state,"hero","train")
    trained=step(world,state,train=True)
    assert trained.entity_attributes["character:hero"]["skill"]==1
    assert migrate_world_state(world,trained.model_dump(mode="json"))[0]==trained
