"""Runtime entities are real native F3/F6/OAE consumers, not asset placeholders."""
import pytest
from app.domain.entities import EntityDefinition,EntityRef,EntityProvenance,ComponentInstance
from app.schemas import CharacterProfile,WorldFaction,WorldLocation,NPCScheduleEntry,NPCGoalDefinition,Provenance,StateDelta,WorldState
from app.domain.psychology import PsychologyProfile
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService,migrate_world_state
from app.services.npl3_spawn import CONFIG,KIND,STATE,project_world
from app.services.npl3_mechanism import Expression,evaluate
from app.services.oae_operations import apply_due
from app.services.action_preconditions import build_action_validation_context
from app.repositories.sessions import create_session,get_session
from test_npl3_effects import world_case,bundle,configure,use
from test_npl3_mechanism import configuration,SCOPE,OPENING
from test_local_npc_behavior import offline

ID="npl3spawn-worker"
ORG="npl3spawn-workshop"
LOC="npl3spawn-garden"


def case():
    world,_=world_case()
    provenance=Provenance(note="Synthetic reviewed native activation")
    worker=CharacterProfile(id=ID,name="新工匠",role="工匠",simulation_tier="supporting",
        faction_ids=[ORG],psychology=PsychologyProfile(facets={"productiveness":100}),
        goals=[NPCGoalDefinition(id="work",title="经营",description="完成工坊工作")],
        daily_schedule=[NPCScheduleEntry(id="work",start_minute=0,end_minute=1440,location_id="port",activity="生产")],
        provenance=provenance)
    faction=WorldFaction(id=ORG,name="新工坊",goal="生产",resources=["ore","goods"],provenance=provenance)
    location=WorldLocation(id=LOC,name="新花园",description="新地点",provenance=provenance)
    spec={"owner_id":"hero","characters":[worker.model_dump(mode="json")],
        "faction":faction.model_dump(mode="json"),"location":location.model_dump(mode="json"),
        "organization":{"offices":{"manager":{"title":"经理","actions":["other"]}},
            "assignments":{ID:"manager"},"operating_shift":{"location_id":"port","start_minute":480,
              "minutes":15,"inputs":{"ore":2},"outputs":{"goods":3},"benefit":100}},
        "parents":[{"parent_id":"hero","child_id":ID,"read_attributes":["skill"]}]}
    world.world_bible.entities=[EntityDefinition(ref=EntityRef(kind=KIND,id="new-group"),name="审核创建",
        provenance=EntityProvenance(note="Synthetic reviewed activation"),
        components={CONFIG:ComponentInstance(type_id=CONFIG,data=spec)})]
    return world,create_initial_world_state(world)


def config():
    return bundle(effects=[{"kind":"spawn_group","template_id":"new-group"}])


def test_native_activation_and_actual_oae_shift():
    world,state=case()
    original=world.model_dump_json()
    state=configure(world,state,"spawn",config())
    assert ID not in [p.character_id for p in state.npc_presence]
    created,view=use(world,state,"spawn")
    assert view and world.model_dump_json()==original
    assert ID in [p.character_id for p in created.npc_presence]
    assert created.entity_attributes["character:"+ID]["money"]==20
    assert any(g.character_id==ID and g.goal_id=="work" for g in created.npc_goals)
    assert evaluate(Expression(op="select",selector={"kind":"children"},aggregate="count"),world,created,"hero")==1
    assert project_world(world,created).world_bible.characters[-1].id==ID
    assert ID in build_action_validation_context(world,created).characters_by_id
    assert use(world,created,"spawn")== (created,None)
    row=next(r for r in created.faction_states if r.faction_id==ORG)
    assert row.member_character_ids==[ID]
    outcome=StateTransitionService.apply_with_outcome(world,created,StateDelta(time_advance_minutes=15),
        created.turn_index+1,player_action="等待")
    assert outcome.status=="accepted",outcome.warnings
    after=apply_due(world,created,outcome.state,scope=SCOPE)
    row=next(r for r in after.faction_states if r.faction_id==ORG)
    assert row.resource_levels=={"ore":48,"goods":53}
    assert any(e.id.startswith("oae-shift-") and e.actor_ref.id==ORG for e in after.events)
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    moved=StateTransitionService.apply_with_outcome(world,after,StateDelta(current_location_id=LOC),
        after.turn_index+1,player_action="移动")
    assert moved.status=="accepted" and moved.state.current_location_id==LOC


@pytest.mark.parametrize("saved",[False,True])
def test_runtime_activation_real_http_and_reload(offline,saved):
    world,state=case()
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    def call(state,text):
        body={"player_action":text,"director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        response=offline.post(endpoint,json=body)
        assert response.status_code==200,response.text
        return WorldState.model_validate(response.json()["world_state"])
    state=call(state,configuration("spawn",config()))
    after=call(state,"机制 live-spawn 使用")
    assert "character:"+ID in after.entity_attributes
    assert any(p.character_id==ID for p in after.npc_presence)
    if saved:
        loaded=get_session(sid)
        assert loaded["world_state"]==after and ID not in [c.id for c in loaded["world"].world_bible.characters]
    forged=after.model_copy(deep=True)
    forged.entity_states=[r for r in forged.entity_states if STATE not in r.components]
    with pytest.raises(ValueError):
        migrate_world_state(world,forged.model_dump(mode="json"))


def test_runtime_actor_actual_f6_plan_and_start():
    from app.services.local_npc_planner import propose_local_task_plans
    from app.services.local_npc_behavior import select_local_plan_starts
    world,_=case()
    world.world_bible.entities[0].components[CONFIG].data["tasks"]=[
        {"actor_id":ID,"goal_id":"work","title":"核查工坊","location_id":"port"}]
    state=create_initial_world_state(world)
    state=configure(world,state,"spawn",config())
    created,view=use(world,state,"spawn")
    assert view and created.tasks[-1].owner_character_ids==[ID]
    plan,=propose_local_task_plans(world,created)
    assert plan.character_id==ID and plan.source_event_id==created.tasks[-1].related_event_ids[0]
    planned=StateTransitionService.apply_with_outcome(world,created,StateDelta(time_advance_minutes=0,npc_plan_creations=[plan]),
        created.turn_index+1,player_action="观察")
    assert planned.status=="accepted",planned.warnings
    assert planned.state.npc_plans[-1].id==plan.id
    action,=select_local_plan_starts(world,planned.state)
    assert action.character_id==ID and action.plan_id==plan.id
    started=StateTransitionService.apply_with_outcome(world,planned.state,StateDelta(time_advance_minutes=0,npc_actions=[action]),
        planned.state.turn_index+1,player_action="观察")
    assert started.status=="accepted",started.warnings
    assert started.state.npc_plans[-1].steps[0].status=="in_progress"
    assert any(ev.actor_ref==EntityRef(kind="character",id=ID) and ev.event_type=="npc_action" for ev in started.state.events)


def test_dynamic_private_location_only_after_activation():
    from app.services.npl3_spaces import KIND as SPACE_KIND,CONFIG as SPACE_CONFIG
    world,_=case()
    world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=SPACE_KIND,id="space"),name="私有",
        provenance=EntityProvenance(note="Synthetic reviewed private location"),
        components={SPACE_CONFIG:ComponentInstance(type_id=SPACE_CONFIG,data={
          "owner_id":"hero","location_id":LOC,"capacity":5})}))
    state=create_initial_world_state(world)
    state=configure(world,state,"enter",bundle(effects=[{"kind":"space_enter","template_id":"space"}]))
    state=configure(world,state,"exit",bundle(effects=[{"kind":"space_exit","template_id":"space"}]))
    state=configure(world,state,"spawn",config())
    assert use(world,state,"enter")== (state,None)
    created,view=use(world,state,"spawn")
    assert view
    blocked=StateTransitionService.apply_with_outcome(world,created,StateDelta(current_location_id=LOC),
        created.turn_index+1,player_action="移动")
    assert blocked.state.current_location_id=="port"
    inside,view=use(world,created,"enter")
    assert view and inside.current_location_id==LOC
    assert migrate_world_state(world,inside.model_dump(mode="json"))[0]==inside
    outside,view=use(world,inside,"exit")
    assert view and outside.current_location_id=="port"


def test_event_driven_birth_uses_real_two_parent_consent_and_supports_multiple_children():
    from app.schemas import RuleActionProposal
    from app.services.npl3_spawn import lineage_edges,birth_minute
    from app.services import npl3_mechanism as mechanism
    from app.services.opportunity_rules import clock
    from app.services.state_transition import RuleActionAcceptance
    world,_=case()
    world.world_bible.mechanics["attributes"]["family_consent"]={"label":"生育意愿","kind":"boolean","default":False}
    world.world_bible.mechanics["actions"]["family_birth"]={
        "label":"共同决定生育","minutes":30,"requires_target":True,"same_location":True,
        "success_percent":100,"conditions":[{"role":"target","attribute":"family_consent","op":"eq","value":True}]}
    mira=next(c for c in world.world_bible.characters if c.id=="mira")
    mira.daily_schedule=[NPCScheduleEntry(id="home",start_minute=0,end_minute=1440,location_id="port",activity="在家")]
    provenance=Provenance(note="Synthetic reviewed newborn profile")
    children=[CharacterProfile(id=f"npl3spawn-child-{suffix}",name=f"新生儿{suffix}",role="子女",
        simulation_tier="supporting",daily_schedule=[NPCScheduleEntry(id="home",start_minute=0,end_minute=1440,
            location_id="port",activity="休息")],provenance=provenance) for suffix in ("a","b")]
    template=world.world_bible.entities[0].components[CONFIG].data
    template.update({"characters":[c.model_dump(mode="json") for c in children],"faction":None,
        "organization":None,"location":None,"tasks":[],
        "parents":[{"parent_id":parent,"child_id":child.id,"read_attributes":["skill"]}
            for child in children for parent in ("hero","mira")]})
    state=create_initial_world_state(world)
    state.entity_attributes["character:mira"]["family_consent"]=True
    birth=bundle(effects=[{"kind":"spawn_group","template_id":"new-group"}])
    birth["trigger"]={"kind":"event","event_type":"rule_action","event_rule_id":"family_birth","event_outcome":"success"}
    state=configure(world,state,"birth",birth)
    before=state
    action=StateTransitionService.apply_with_outcome(world,state,StateDelta(time_advance_minutes=30,
        rule_actions=[RuleActionProposal(action_id="family_birth",target_entity_id="character:mira",summary="双方同意组建家庭")]),
        state.turn_index+1,player_action="共同决定生育")
    assert action.status=="accepted",action.warnings
    accepted=next(r for r in action.receipts if isinstance(r,RuleActionAcceptance))
    assert accepted.outcome=="success" and accepted.target_keys==("character:mira",)
    source=next(e for e in action.state.events if e.id==accepted.event_id)
    assert source.event_type=="rule_action"
    assert source.actor_ref==EntityRef(kind="character",id="hero")
    assert "hero" in source.known_by_character_ids
    assert source.source_action_id==accepted.action_id
    assert source.model_dump_json()==accepted.event_json
    config=mechanism.configs(world,action.state)["live-birth"]
    proposal=mechanism._proposal(world,before,action.state,"live-birth",config,receipts=action.receipts,scope=SCOPE)
    assert proposal is not None
    from app.services.npl3_mechanism import candidate_state
    from app.compat.legacy_entities import validate_extension_entity_states
    candidate,event=candidate_state(world,before,action.state,proposal,receipts=action.receipts,scope=SCOPE)
    assert event is not None
    validate_extension_entity_states(world,candidate)
    from app.services.state_transition import _historical_event_rejection
    assert _historical_event_rejection(action.state) is None
    assert _historical_event_rejection(candidate) is None
    accepted_state,accepted_event=StateTransitionService.apply_npl3_occurrence(world,before,action.state,proposal,receipts=action.receipts,scope=SCOPE)
    assert accepted_event is not None
    after=mechanism.apply_due(world,before,action.state,receipts=action.receipts,scope=SCOPE)
    assert {c.id for c in project_world(world,after).world_bible.characters}>={c.id for c in children}
    edges=lineage_edges(world,after)
    for child in children:
        assert {(e.parent_id,e.child_id) for e in edges if e.child_id==child.id}=={
            ("hero",child.id),("mira",child.id)}
        assert "character:"+child.id in after.entity_attributes
        assert birth_minute(world,after,child.id)==clock(after)
    event=next(e for e in after.events if e.actor_ref==EntityRef(kind=KIND,id="new-group"))
    assert event.caused_by_event_ids==[accepted.event_id]
    assert {"hero","mira",*(c.id for c in children)}<=set(event.known_by_character_ids)
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after


def test_event_driven_birth_does_not_fire_without_target_consent():
    from app.schemas import RuleActionProposal
    from app.services import npl3_mechanism as mechanism
    world,_=case()
    world.world_bible.mechanics["attributes"]["family_consent"]={"label":"生育意愿","kind":"boolean","default":False}
    world.world_bible.mechanics["actions"]["family_birth"]={
        "label":"共同决定生育","minutes":30,"requires_target":True,"same_location":True,
        "success_percent":100,"conditions":[{"role":"target","attribute":"family_consent","op":"eq","value":True}]}
    mira=next(c for c in world.world_bible.characters if c.id=="mira")
    mira.daily_schedule=[NPCScheduleEntry(id="home",start_minute=0,end_minute=1440,location_id="port",activity="在家")]
    child=CharacterProfile(id="npl3spawn-child-no-consent",name="未出生",role="子女",
        simulation_tier="supporting",provenance=Provenance(note="Synthetic reviewed profile"))
    template=world.world_bible.entities[0].components[CONFIG].data
    template.update({"characters":[child.model_dump(mode="json")],"faction":None,"organization":None,"location":None,
        "parents":[{"parent_id":"hero","child_id":child.id},{"parent_id":"mira","child_id":child.id}]})
    state=create_initial_world_state(world)
    birth=bundle(effects=[{"kind":"spawn_group","template_id":"new-group"}])
    birth["trigger"]={"kind":"event","event_type":"rule_action","event_rule_id":"family_birth","event_outcome":"success"}
    state=configure(world,state,"birth",birth)
    action=StateTransitionService.apply_with_outcome(world,state,StateDelta(time_advance_minutes=30,
        rule_actions=[RuleActionProposal(action_id="family_birth",target_entity_id="character:mira",summary="请求组建家庭")]),
        state.turn_index+1,player_action="提出请求")
    after=mechanism.apply_due(world,state,action.state,receipts=action.receipts,scope=SCOPE)
    assert child.id not in [c.id for c in project_world(world,after).world_bible.characters]


def test_reviewed_npc_scheduled_native_activation_uses_actual_owner_location():
    from app.services import npl3_mechanism as mechanism
    from app.services.opportunity_rules import clock

    world,_=case()
    world.world_bible.locations.append(WorldLocation(id="market",name="市集",description="另一处地点"))
    mira=next(c for c in world.world_bible.characters if c.id=="mira")
    mira.daily_schedule=[NPCScheduleEntry(id="market",start_minute=0,end_minute=1440,
        location_id="market",activity="经营")]
    template=world.world_bible.entities[0].components[CONFIG].data
    template["owner_id"]="mira"
    template["parents"]=[]
    template["characters"][0]["daily_schedule"]=[NPCScheduleEntry(id="market",start_minute=0,
        end_minute=1440,location_id="market",activity="工作").model_dump(mode="json")]
    template["tasks"]=[{"actor_id":ID,"goal_id":"work","title":"检查新工坊","location_id":"market"}]
    spec=dict(config(),owner_id="mira",trigger={"kind":"delay","delay_minutes":15},max_executions=1)
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind=mechanism.KIND,id="npc-founder"),name="审核自主经营",
        provenance=EntityProvenance(note="Synthetic reviewed NPC authority"),
        components={mechanism.CONFIG:ComponentInstance(type_id=mechanism.CONFIG,data=spec)}))
    state=create_initial_world_state(world)
    assert state.current_location_id=="port"
    assert any(p.character_id=="mira" and p.location_id=="market" for p in state.npc_presence)
    assert ID not in build_action_validation_context(world,state).characters_by_id

    # The player cannot create another actor's mechanism or borrow its template.
    unchanged,view=StateTransitionService.apply_npl3_command(
        world,state,configuration("steal-npc",config()),scope=SCOPE)
    assert unchanged==state and view is None
    unchanged,view=StateTransitionService.apply_npl3_command(
        world,state,configuration("impersonate",spec),scope=SCOPE)
    assert unchanged==state and view is None

    def advance(before,minutes):
        transition=StateTransitionService.apply_with_outcome(world,before,
            StateDelta(time_advance_minutes=minutes),before.turn_index+1,player_action="等待")
        assert transition.status=="accepted",transition.warnings
        return mechanism.apply_due(world,before,transition.state,receipts=transition.receipts,scope=SCOPE)

    early=advance(state,10)
    assert ID not in build_action_validation_context(world,early).characters_by_id
    after=advance(early,5)
    assert ID in build_action_validation_context(world,after).characters_by_id
    assert after.current_location_id=="port"
    assert "character:"+ID in after.entity_attributes
    assert any(row.faction_id==ORG and ID in row.member_character_ids for row in after.faction_states)
    assert any(t.goal_character_id==ID and t.location_id=="market" for t in after.tasks)
    event=next(e for e in after.events if e.actor_ref==EntityRef(kind=KIND,id="new-group"))
    assert event.location_id=="market"
    assert event.known_by_character_ids==["mira",ID]
    assert mechanism.cursor_for(after,mechanism.configs(world,after)["npc-founder"][0],
        mechanism.configs(world,after)["npc-founder"][3]).count==1
    assert clock(after)-clock(state)==15
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    later=advance(after,15)
    assert sum(e.actor_ref==EntityRef(kind=KIND,id="new-group") for e in later.events)==1
    assert len([r for r in later.faction_states if r.faction_id==ORG])==1


def test_repeated_native_group_activation_has_distinct_accounts_members_and_locations():
    from app.services.npl3_spawn import templates,SLOT_PREFIX
    world,_=case()
    world.world_bible.entities[0].components[CONFIG].data["repeat_limit"]=3
    state=create_initial_world_state(world)
    state=configure(world,state,"repeat",config())
    original=world.model_dump_json()
    expected=templates(world)
    assert len(expected)==3
    for i in range(3):
        state,view=use(world,state,"repeat")
        assert view
        assert len([r for r in state.entity_states if STATE in r.components])==i+1
        assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
    projected=project_world(world,state)
    actors=[c for c in projected.world_bible.characters if c.id.startswith("npl3spawn-")]
    factions=[f for f in projected.world_bible.factions if f.id.startswith("npl3spawn-")]
    locations=[l for l in projected.world_bible.locations if l.id.startswith("npl3spawn-")]
    assert len(actors)==len(factions)==len(locations)==3
    assert len({c.id for c in actors})==len({c.name for c in actors})==3
    assert len({c.faction_ids[0] for c in actors})==3
    assert all("character:"+c.id in state.entity_attributes for c in actors)
    for f in factions:
        member=next(c.id for c in actors if f.id in c.faction_ids)
        row=next(r for r in state.faction_states if r.faction_id==f.id)
        assert row.member_character_ids==[member]
    assert use(world,state,"repeat")==(state,None)
    assert world.model_dump_json()==original
    forged=state.model_copy(deep=True)
    forged.entity_states=[r for r in forged.entity_states if r.ref!=EntityRef(kind=KIND,id="new-group")]
    with pytest.raises(ValueError):
        migrate_world_state(world,forged.model_dump(mode="json"))
    derived=next(k for k in expected if k.startswith(SLOT_PREFIX))
    blocked,view=StateTransitionService.apply_npl3_command(world,state,
        configuration("direct-slot",bundle(effects=[{"kind":"spawn_group","template_id":derived}])),scope=SCOPE)
    assert blocked==state and view is None


def test_repeated_npc_periodic_spawn_respects_reviewed_capacity():
    from app.services import npl3_mechanism as mechanism
    world,_=case()
    template=world.world_bible.entities[0].components[CONFIG].data
    template.update(owner_id="mira",parents=[],repeat_limit=2)
    mira=next(c for c in world.world_bible.characters if c.id=="mira")
    mira.daily_schedule=[NPCScheduleEntry(id="work",start_minute=0,end_minute=1440,
        location_id="port",activity="经营")]
    spec=dict(config(),owner_id="mira",trigger={"kind":"period","period_minutes":720,
        "phase_minute":495},max_executions=2)
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind=mechanism.KIND,id="npc-repeat"),name="审核定时创建",
        provenance=EntityProvenance(note="Synthetic repeat authority"),
        components={mechanism.CONFIG:ComponentInstance(type_id=mechanism.CONFIG,data=spec)}))
    state=create_initial_world_state(world)
    for minutes,count in ((15,1),(720,2),(720,2)):
        before=state
        transition=StateTransitionService.apply_with_outcome(world,before,
            StateDelta(time_advance_minutes=minutes),before.turn_index+1,player_action="等待")
        assert transition.status=="accepted",transition.warnings
        state=mechanism.apply_due(world,before,transition.state,receipts=transition.receipts,scope=SCOPE)
        assert len([r for r in state.entity_states if STATE in r.components])==count
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state


def family_case(gestation=45,repeat=2,life_policy=False):
    from app.services import npl3_life as life
    world,_=case()
    world.world_bible.mechanics["attributes"]["family_consent"]={"label":"生育意愿","kind":"boolean","default":True}
    world.world_bible.mechanics["actions"]["family_birth"]={
        "label":"共同决定生育","minutes":30,"requires_target":True,"same_location":True,
        "success_percent":100,"conditions":[{"role":"target","attribute":"family_consent","op":"eq","value":True}]}
    mira=next(c for c in world.world_bible.characters if c.id=="mira")
    mira.daily_schedule=[NPCScheduleEntry(id="home",start_minute=0,end_minute=1440,location_id="port",activity="在家")]
    child=CharacterProfile(id="npl3spawn-family-child",name="子女",role="子女",simulation_tier="supporting",
        daily_schedule=[NPCScheduleEntry(id="home",start_minute=0,end_minute=1440,location_id="port",activity="休息")],
        provenance=Provenance(note="Synthetic reviewed newborn profile"))
    template=world.world_bible.entities[0].components[CONFIG].data
    template.update(characters=[child.model_dump(mode="json")],faction=None,organization=None,location=None,
        tasks=[],repeat_limit=repeat,gestation_minutes=gestation,
        parents=[{"parent_id":p,"child_id":child.id,"read_attributes":["skill"]} for p in ("hero","mira")])
    if life_policy:
        world.world_bible.mechanics["attributes"]["hp"]={"label":"生命","kind":"integer","default":10,"minimum":0,"maximum":10}
        for actor in ("hero","mira"):
            world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=life.KIND,id=actor+"-life"),
                name="生命",provenance=EntityProvenance(note="Synthetic life policy"),
                components={life.CONFIG:ComponentInstance(type_id=life.CONFIG,data={
                    "owner_id":actor,"health_attribute":"hp","initial_age_years":25,"lifespan_years":80})}))
        world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=life.KIND,id="child-life"),
            name="子女生命",provenance=EntityProvenance(note="Synthetic newborn life policy"),
            components={life.CONFIG:ComponentInstance(type_id=life.CONFIG,data={
                "owner_id":child.id,"health_attribute":"hp","initial_age_years":0,"lifespan_years":80})}))
        world.world_bible.mechanics["actions"]["risk"]={"label":"冒险","minutes":15,"success_percent":100,
            "success_effects":[{"role":"actor","attribute":"hp","op":"add","value":-10}]}
    birth=bundle(effects=[{"kind":"spawn_group","template_id":"new-group"}])
    birth["trigger"]={"kind":"event","event_type":"rule_action","event_rule_id":"family_birth","event_outcome":"success"}
    return world,configure(world,create_initial_world_state(world),"family",birth)


def family_advance(world,state,minutes,action=None):
    from app.schemas import RuleActionProposal
    from app.services import npl3_mechanism as mechanism
    proposals=[] if action is None else [RuleActionProposal(action_id=action,
        target_entity_id="character:mira" if action=="family_birth" else None,summary="审核行动")]
    result=StateTransitionService.apply_with_outcome(world,state,
        StateDelta(time_advance_minutes=minutes,rule_actions=proposals),state.turn_index+1,
        player_action="共同决定生育" if action=="family_birth" else "等待")
    assert result.status=="accepted",result.warnings
    return mechanism.apply_due(world,state,result.state,receipts=result.receipts,scope=SCOPE)


@pytest.mark.parametrize("gestation",[0,45])
def test_repeat_family_lifecycle_only_creates_children_on_actual_due_clock(gestation):
    from app.services.npl3_spawn import PENDING,lineage_edges,birth_minute
    from app.services.opportunity_rules import clock
    world,state=family_case(gestation=gestation,life_policy=True)
    initial_world=world.model_dump_json()
    def children(snapshot):
        return {c.id for c in project_world(world,snapshot).world_bible.characters if c.id.startswith("npl3spawn-")}
    born=set()
    for i in range(2):
        state=family_advance(world,state,30,"family_birth")
        if gestation:
            assert children(state)==born
            assert len([r for r in state.entity_states if PENDING in r.components])==1
            assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
            start=clock(state)
            # Another accepted family action cannot create an overlapping pregnancy.
            state=family_advance(world,state,30,"family_birth")
            assert children(state)==born and clock(state)==start+30
            assert len([r for r in state.entity_states if PENDING in r.components])==1
            state=family_advance(world,state,14)
            assert children(state)==born
            state=family_advance(world,state,1)
            assert clock(state)==start+45
        new=children(state)-born
        assert len(new)==1
        child=new.pop()
        assert birth_minute(world,state,child)==clock(state)
        assert {(e.parent_id,e.child_id) for e in lineage_edges(world,state) if e.child_id==child}=={
            ("hero",child),("mira",child)}
        assert "character:"+child in state.entity_attributes
        assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
        born.add(child)
    state=family_advance(world,state,30,"family_birth")
    state=family_advance(world,state,60)
    assert children(state)==born
    assert world.model_dump_json()==initial_world


def test_family_lifecycle_cancels_on_authoritative_parent_death():
    from app.services.npl3_spawn import PENDING,CANCELLED,lineage_edges
    world,state=family_case(life_policy=True)
    pending=family_advance(world,state,30,"family_birth")
    assert any(PENDING in r.components for r in pending.entity_states)
    terminated=family_advance(world,pending,15,"risk")
    assert not any(PENDING in r.components for r in terminated.entity_states)
    assert sum(CANCELLED in r.components for r in terminated.entity_states)==1
    assert not lineage_edges(world,terminated)
    assert not any(c.id.startswith("npl3spawn-") for c in project_world(world,terminated).world_bible.characters)
    assert migrate_world_state(world,terminated.model_dump(mode="json"))[0]==terminated
