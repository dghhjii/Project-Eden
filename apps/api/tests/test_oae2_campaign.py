"""D05: actual F6 preparation -> D04 motion -> independent outcome and F7 goal."""
import pytest
from app import main as api
from app.schemas import CacheMetrics, NPCGoalDefinition, StateDelta, WorldState
from app.repositories.sessions import create_session, append_turn, get_session
from app.services.state_transition import StateTransitionService,migrate_world_state
from app.services.state_engine import create_initial_world_state
from app.services.oae_organization import CONFIG,organization_roster,permitted
from app.services.oae2_campaign import histories,records,identity,validate_snapshot,validate_continuation
from app.services.oae2_governance import history as governance_history
from app.services.actor_evidence import actor_known_events
from test_oae2_governance import case as governance_case
from test_oae2_lifecycle import primary,total
from test_oae_operations import OPENING
from test_local_npc_behavior import offline

SCOPE=("ephemeral","ephemeral")

def case(genre="古代朝堂",*,win=True,contacts=1,mode="vote"):
    world,old=governance_case(genre,mode=mode,autonomous=True,
        weights={"hero":0,"worker":4,"advisor":3,"mira":2},voting_minutes=90)
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["campaign"]={"goal_id":"promotion","interval_minutes":15,"prepare_minutes":30,
        "deadline_minutes":240,"retry_minutes":60,"contacts":contacts}
    # Existing organization membership and office configuration remain authoritative.
    worker=next(c for c in world.world_bible.characters if c.id=="worker")
    worker.goals=[NPCGoalDefinition(id="promotion",title="争取职位",description="成为组织管理者",priority=5)]
    advisor=next(c for c in world.world_bible.characters if c.id=="advisor")
    advisor.simulation_tier="supporting"
    state=create_initial_world_state(world,OPENING)
    state.npc_relationships=old.npc_relationships
    for rel in state.npc_relationships:
        if rel.source_character_id=="worker" and rel.target_character_id=="mira":
            rel.trust=-100
            rel.respect=0
        if rel.source_character_id=="advisor" and rel.target_character_id=="worker":
            rel.trust=69 if win else -70
            rel.respect=50
    return world,state


def step(world,state,minutes=15):
    baseline=primary(world,state,minutes)
    after,_=StateTransitionService.apply_oae2_governance(world,state,baseline,scope=SCOPE)
    after,event=StateTransitionService.apply_oae2_campaign(world,state,after,scope=SCOPE)
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    return after,event


def plan(state):
    return next(p for p in state.npc_plans if p.id.startswith("oae2-campaign-"))


@pytest.mark.parametrize("genre",["古代朝堂","现代企业","学校社团","修仙宗门"])
@pytest.mark.parametrize("saved",[False,True])
def test_real_multi_turn_autonomous_campaign(offline,monkeypatch,genre,saved):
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
    def call():
        nonlocal state
        body={"player_action":f"界面行动 {state.turn_index} 等待 15","director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        response=offline.post(endpoint,json=body)
        assert response.status_code==200,response.text
        state=WorldState.model_validate(response.json()["world_state"])
        if saved:
            assert get_session(sid)["world_state"]==state
    initial=total(state)
    for _ in range(3):
        call()
        assert not permitted(world,state,"guild","worker","trade")
    assert [r.stage for r in records(state)]==["start","contact","submit"]
    assert records(state)[1].accepted
    assert plan(state).status=="active"
    assert plan(state).current_step_id=="result"
    assert not any(e.id.startswith("oae2-campaign-") for e in actor_known_events(state,"hero"))
    assert next(r for r in state.npc_relationships if r.source_character_id=="advisor"
        and r.target_character_id=="worker").trust==72
    for _ in range(12):
        call()
        if records(state)[-1].stage in {"won","lost"}:
            break
    assert records(state)[-1].stage=="won"
    motions,ballots,closed=governance_history(state)
    key=records(state)[2].evidence
    assert closed[key].status=="passed"
    assert ballots[key]["advisor"]=="yes" and "hero" not in ballots[key]
    assert plan(state).status=="completed"
    assert permitted(world,state,"guild","worker","trade")
    assert not permitted(world,state,"guild","mira","trade")
    assert next(g for g in state.npc_goals if g.character_id=="worker" and g.goal_id=="promotion").status=="completed"
    assert total(state)==initial
    validate_snapshot(world,state)


def test_failed_campaign_preserves_authority_and_replans_after_cooldown():
    world,state=case(win=False)
    for _ in range(16):
        state,_=step(world,state)
        if records(state) and records(state)[-1].stage=="lost":
            break
    assert records(state)[-1].stage=="lost"
    assert not records(state)[1].accepted
    assert plan(state).status=="abandoned"
    assert permitted(world,state,"guild","mira","trade")
    assert not permitted(world,state,"guild","worker","trade")
    assert next(g for g in state.npc_goals if g.character_id=="worker" and g.goal_id=="promotion").status=="active"
    for _ in range(3):
        state,_=step(world,state)
    assert len(histories(state))==1
    state,_=step(world,state)
    assert len(histories(state))==2
    assert records(state)[-1].stage=="start"


def test_campaign_waits_for_real_resources_then_expires_without_minting():
    world,state=case(contacts=0)
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["campaign"].update(resource="资金",minimum_resource=100,deadline_minutes=60)
    initial=total(state)
    for _ in range(6):
        state,_=step(world,state)
    assert [r.stage for r in records(state)][:2]==["start","abandon"]
    assert not governance_history(state)[0]
    assert total(state)==initial


def test_receipts_and_projected_plan_are_not_forgeable():
    world,state=case(contacts=0)
    state,_=step(world,state)
    assert records(state)[0].stage=="start"
    bad=state.model_copy(deep=True)
    bad.npc_plans[0].status="completed"
    with pytest.raises(ValueError):
        validate_snapshot(world,bad)
    bad=state.model_copy(deep=True)
    bad.entity_states=[r for r in bad.entity_states if r.ref.kind!="oae_campaign"]
    with pytest.raises(ValueError):
        validate_continuation(state,bad)
    with pytest.raises(ValueError):
        validate_snapshot(world,bad)
    old=state
    baseline=primary(world,state,0)
    after,event=StateTransitionService.apply_oae2_campaign(world,state,baseline,scope=SCOPE)
    assert event is None and after==baseline
    assert migrate_world_state(world,old.model_dump(mode="json"))[0]==old
