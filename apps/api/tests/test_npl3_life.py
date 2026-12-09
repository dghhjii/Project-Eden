"""Real protagonist death gate, regeneration, immunity, revival and persistence."""
import pytest
from app.domain.entities import EntityDefinition,EntityRef,EntityProvenance,ComponentInstance
from app.schemas import StateDelta,RuleActionProposal,WorldState
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService,migrate_world_state
from app.services import npl3_life as life
from app.repositories.sessions import create_session,get_session
from test_npl3_effects import world_case,bundle,configure,use
from test_npl3_mechanism import const,configuration,SCOPE,OPENING
from test_local_npc_behavior import offline


def case():
    world,_=world_case()
    world.world_bible.mechanics["attributes"]["hp"]={"label":"生命","kind":"integer","default":10,"minimum":0,"maximum":10}
    world.world_bible.mechanics["actions"]["risk"]={"label":"冒险","minutes":15,"success_percent":100,
        "success_effects":[{"role":"actor","attribute":"hp","op":"add","value":-10}]}
    world.world_bible.entities=[EntityDefinition(ref=EntityRef(kind=life.KIND,id="life"),name="生命规则",
        provenance=EntityProvenance(note="Synthetic reviewed life policy"),
        components={life.CONFIG:ComponentInstance(type_id=life.CONFIG,data={
            "owner_id":"hero","health_attribute":"hp","initial_age_years":20,"lifespan_years":80})})]
    return world,create_initial_world_state(world)


def cfg(kind,**kwargs):
    return bundle(effects=[{"kind":kind,**kwargs}])


def risk(world,state):
    return StateTransitionService.apply_with_outcome(world,state,StateDelta(time_advance_minutes=15,
        rule_actions=[RuleActionProposal(action_id="risk",summary="冒险")]),state.turn_index+1,player_action="冒险")


def test_real_rule_death_and_preconfigured_revival():
    world,state=case()
    state=configure(world,state,"revive",cfg("life_revive"))
    state=configure(world,state,"other",bundle(effects=[{"kind":"credit","attribute":"money","amount":const(1)}]))
    assert use(world,state,"revive")[1] is None
    outcome=risk(world,state)
    assert outcome.status=="accepted",outcome.warnings
    dead=outcome.state
    assert life.dead(world,dead) and dead.entity_attributes["character:hero"]["hp"]==0
    assert risk(world,dead).state==dead
    assert use(world,dead,"other")== (dead,None)
    assert StateTransitionService.apply_npl3_command(world,dead,configuration("late",cfg("life_revive")),scope=SCOPE)==(dead,None)
    restored,view=use(world,dead,"revive")
    assert view and not life.dead(world,restored) and restored.entity_attributes["character:hero"]["hp"]==10
    assert restored.minute_of_day==dead.minute_of_day
    assert migrate_world_state(world,restored.model_dump(mode="json"))[0]==restored
    assert use(world,restored,"revive")== (restored,None)


def test_guard_and_regeneration_keep_actual_damage():
    world,state=case()
    state=configure(world,state,"guard",cfg("life_protect",duration_minutes=60))
    state=configure(world,state,"restore",cfg("life_restore",amount=const(4)))
    protected,_=use(world,state,"guard")
    wounded=risk(world,protected).state
    assert wounded.entity_attributes["character:hero"]["hp"]==0 and not life.dead(world,wounded)
    healed,view=use(world,wounded,"restore")
    assert view and healed.entity_attributes["character:hero"]["hp"]==4
    elapsed=StateTransitionService.apply_with_outcome(world,wounded,StateDelta(time_advance_minutes=60),
        wounded.turn_index+1,player_action="等待")
    assert elapsed.status=="accepted" and life.dead(world,elapsed.state)
    assert risk(world,elapsed.state).status=="rejected"


def test_lifespan_and_extension_use_same_clock():
    world,state=case()
    state=configure(world,state,"extend",cfg("life_extend",duration_minutes=1440))
    state=configure(world,state,"revive",cfg("life_revive",duration_minutes=2880))
    # Set the real clock close to the configured age boundary; no separate clock.
    state.day_index=60*365+1
    state.minute_of_day=479
    state.world_time=f"第 {state.day_index} 天 07:59"
    assert not life.dead(world,state)
    extended,view=use(world,state,"extend")
    assert view and life.status(world,extended)["lifespan_minutes"]==80*life.YEAR+1440
    expired=StateTransitionService.apply_with_outcome(world,state,StateDelta(time_advance_minutes=1),
        state.turn_index+1,player_action="等待").state
    assert life.dead(world,expired)
    after,view=use(world,expired,"revive")
    assert view and not life.dead(world,after)


@pytest.mark.parametrize("saved",[False,True])
def test_real_http_death_gate_and_revive(offline,saved):
    world,state=case()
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
    state=call(state,configuration("revive",cfg("life_revive")))
    state=call(state,configuration("fatal",bundle(effects=[{"kind":"debit","attribute":"hp","amount":const(10)}])))
    state=call(state,"机制 live-fatal 使用")
    assert life.dead(world,state)
    call(state,"练习",False)
    if saved:
        assert get_session(sid)["world_state"]==state
    state=call(state,"机制 live-revive 使用")
    assert not life.dead(world,state)
    if saved:
        assert get_session(sid)["world_state"]==state


def test_npc_death_blocks_real_rules_and_presence_and_authorized_revival():
    from app.schemas import NPCScheduleEntry
    world,_=case()
    npc=next(c for c in world.world_bible.characters if c.id=="mira")
    npc.daily_schedule=[NPCScheduleEntry(id="work",start_minute=0,end_minute=1440,location_id="port",activity="工作")]
    world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=life.KIND,id="mira-life"),name="人物生命",
        provenance=EntityProvenance(note="Synthetic reviewed life"),
        components={life.CONFIG:ComponentInstance(type_id=life.CONFIG,data={
          "owner_id":"mira","controller_id":"hero","health_attribute":"hp","initial_age_years":20,"lifespan_years":80})}))
    actions=world.world_bible.mechanics["actions"]
    actions["hit"]={"label":"打击","minutes":15,"requires_target":True,"same_location":True,"success_percent":100,
        "success_effects":[{"role":"target","attribute":"hp","op":"add","value":-10}]}
    actions["heal"]={"label":"治疗","minutes":15,"requires_target":True,"success_percent":100,
        "success_effects":[{"role":"target","attribute":"hp","op":"add","value":5}]}
    state=create_initial_world_state(world)
    state=configure(world,state,"revive-npc",cfg("life_revive",target_id="mira"))
    def action(state,key):
        return StateTransitionService.apply_with_outcome(world,state,StateDelta(time_advance_minutes=15,
            rule_actions=[RuleActionProposal(action_id=key,target_entity_id="character:mira",summary=actions[key]["label"])]),
            state.turn_index+1,player_action=actions[key]["label"]).state
    killed=action(state,"hit")
    assert life.dead(world,killed,"mira") and not life.dead(world,killed)
    assert "mira" not in [p.character_id for p in killed.npc_presence]
    denied=action(killed,"heal")
    assert life.dead(world,denied,"mira")
    assert denied.entity_attributes["character:mira"]["hp"]==0
    revived,view=use(world,denied,"revive-npc")
    assert view and not life.dead(world,revived,"mira")
    assert revived.entity_attributes["character:mira"]["hp"]==10
    assert "mira" in [p.character_id for p in revived.npc_presence]
    assert migrate_world_state(world,revived.model_dump(mode="json"))[0]==revived


def test_spawned_child_age_starts_at_actual_birth():
    from test_npl3_spawn import case as spawn_case,config,ID
    world,_=spawn_case()
    world.world_bible.mechanics["attributes"]["hp"]={"label":"生命","kind":"integer","default":10,"minimum":0,"maximum":10}
    world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=life.KIND,id="new-life"),name="出生生命",
        provenance=EntityProvenance(note="Synthetic reviewed child"),
        components={life.CONFIG:ComponentInstance(type_id=life.CONFIG,data={
          "owner_id":ID,"controller_id":"hero","health_attribute":"hp","initial_age_years":0,"lifespan_years":80})}))
    state=create_initial_world_state(world)
    assert life.status(world,state,ID) is None
    state.day_index=365*10+1
    state.minute_of_day=480
    state.world_time=f"第 {state.day_index} 天 08:00"
    state=configure(world,state,"spawn",config())
    born,view=use(world,state,"spawn")
    assert view and life.status(world,born,ID)["age_minutes"]==0
    assert migrate_world_state(world,born.model_dump(mode="json"))[0]==born
