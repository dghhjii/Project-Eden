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
