"""Private, explicit insight grants consume real actor facts, not model prose."""
import pytest
from app.domain.entities import EntityDefinition,EntityRef,EntityProvenance,ComponentInstance
from app.domain.psychology import PsychologyProfile
from app.schemas import WorldEventRecord,NPCScheduleEntry,WorldLocation,WorldState,StateDelta
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService,migrate_world_state
from app.services.actor_evidence import actor_known_events
from app.services import npl3_insight as i
from app.repositories.sessions import create_session,get_session
from test_npl3_effects import world_case,bundle,configure,use
from test_npl3_mechanism import configuration,SCOPE,OPENING
from test_local_npc_behavior import offline


def grant(key,field,fact=None):
    return EntityDefinition(ref=EntityRef(kind=i.KIND,id=key),name="审核洞察",
        provenance=EntityProvenance(note="Synthetic reviewed access"),
        components={i.CONFIG:ComponentInstance(type_id=i.CONFIG,data={
            "owner_id":"hero","target_id":"mira","field":field,"fact_id":fact})})


def case():
    world,_=world_case()
    world.world_bible.locations.append(WorldLocation(id="away",name="远处",description="远处"))
    actor=next(c for c in world.world_bible.characters if c.id=="mira")
    actor.secret="隐秘的约定"
    actor.motivation="寻找老师"
    actor.psychology=PsychologyProfile(facets={"trust":90})
    actor.daily_schedule=[NPCScheduleEntry(id="stay",start_minute=0,end_minute=1440,location_id="port",activity="休息")]
    world.world_bible.entities=[grant("secret","secret"),grant("mind","psychology"),grant("event","known_event","private-fact")]
    return world,create_initial_world_state(world)


def spec(key):
    return bundle(effects=[{"kind":"inspect_mind","template_id":key}])


def notice(state):
    return next(e for e in reversed(state.events) if e.actor_ref is not None
        and e.actor_ref.kind=="custom_mechanism" and e.turn_index==state.turn_index)


def test_scope_privacy_and_real_psychology():
    world,state=case()
    state=configure(world,state,"mind",spec("mind"))
    after,view=use(world,state,"mind")
    assert view and "trust=90" in notice(after).summary
    assert "50" not in notice(after).summary and "隐秘的约定" not in notice(after).summary
    assert notice(after).known_by_character_ids==["hero"]
    assert notice(after) not in actor_known_events(after,"mira")
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    denied,view=StateTransitionService.apply_npl3_command(world,after,configuration("bad",spec("missing")),scope=SCOPE)
    assert denied==after and view is None
    after=configure(world,after,"secret",spec("secret"))
    moved=StateTransitionService.apply_with_outcome(world,after,StateDelta(current_location_id="away"),
        after.turn_index+1,player_action="离开").state
    denied,view=use(world,moved,"secret")
    assert denied==moved and view is None


def test_event_grant_reads_only_target_known_fact():
    world,state=case()
    state.events.append(WorldEventRecord(id="private-fact",turn_index=0,summary="实际发生的秘密约定",known_by_character_ids=["worker"]))
    state=configure(world,state,"event",spec("event"))
    denied,view=use(world,state,"event")
    assert denied==state and view is None
    state.events[0].known_by_character_ids=["mira"]
    after,view=use(world,state,"event")
    assert view and "实际发生的秘密约定" in notice(after).summary
    assert state.events[0].known_by_character_ids==["mira"] and after.events[0].known_by_character_ids==["mira"]


@pytest.mark.parametrize("saved",[False,True])
def test_actual_api_reviewed_secret(offline,saved):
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
    state=call(state,configuration("secret",spec("secret")))
    after=call(state,"机制 live-secret 使用")
    assert "隐秘的约定" in notice(after).summary
    assert after.entity_attributes==state.entity_attributes and after.npc_goals==state.npc_goals
    if saved:
        assert get_session(sid)["world_state"]==after
