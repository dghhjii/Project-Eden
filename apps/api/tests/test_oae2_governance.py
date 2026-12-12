"""D04 acceptance: real F3/F4, office authorization and saved/ephemeral HTTP."""
import pytest
from app import main as api
from app.schemas import CacheMetrics, StateDelta, WorldState
from app.repositories.sessions import create_session, append_turn, get_session
from app.services.state_transition import StateTransitionService,migrate_world_state
from app.services.oae_organization import CONFIG,organization_roster,permitted
from app.services.oae2_governance import records,identity,history,validate_snapshot,validate_continuation,player_choices
from app.services.oae2_lifecycle import records as life_records
from test_oae2_lifecycle import case as life_case,primary,player,total
from test_oae_operations import OPENING
from test_local_npc_behavior import offline

SCOPE=("ephemeral","ephemeral")


def case(genre="古代朝堂",mode="vote",**settings):
    world,state=life_case(genre,autonomous=False)
    # Active political contenders must be simulated individually, not background extras.
    next(c for c in world.world_bible.characters if c.id=="worker").simulation_tier="core"
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["offices"]["manager"]["rank"]=80
    org["governance"]={"mode":mode,"autonomous":False,"interval_minutes":15,
        "voting_minutes":240,"weights":{"worker":4},"strength_attribute":"money",**settings}
    return world,state


def command(world,state,action,accepted=True):
    baseline=primary(world,state,0)
    after,event=StateTransitionService.apply_oae2_governance(world,state,baseline,scope=SCOPE,player_action=action)
    if not accepted:
        assert event is None and after==baseline
        return state
    assert event is not None,action
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    return after


def tick(world,state,minutes=15):
    baseline=primary(world,state,minutes)
    after,event=StateTransitionService.apply_oae2_governance(world,state,baseline,scope=SCOPE)
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    return after,event


def finish(world,state):
    for _ in range(10):
        state,event=tick(world,state)
        if event is not None and records(state)[-1].kind=="resolution":
            return state
    pytest.fail("motion did not resolve")


@pytest.mark.parametrize("genre",["古代朝堂","现代企业","学校社团","修仙宗门"])
@pytest.mark.parametrize("saved",[False,True])
def test_http_weighted_vote_transfers_actual_permissions(offline,monkeypatch,genre,saved):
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
    before=total(state)
    call("组织治理 交接 guild mira worker")
    motion=records(state)[-1]
    key=identity(motion)
    assert motion.motion.electorate["worker"]==4
    assert permitted(world,state,"guild","mira","internal_reform")
    assert not permitted(world,state,"guild","worker","internal_reform")
    assert len(player_choices(world,state))==3
    call("组织治理 表决 "+key+" 赞成")
    call("组织治理 表决 "+key+" 赞成",409)
    for _ in range(8):
        call(f"界面行动 {state.turn_index} 等待 15")
        if records(state)[-1].kind=="resolution":
            break
    motions,ballots,closed=history(state)
    assert closed[key].status=="passed"
    assert ballots[key]["worker"]=="yes" and ballots[key]["mira"]=="no"
    assert not permitted(world,state,"guild","mira","internal_reform")
    assert permitted(world,state,"guild","worker","internal_reform")
    assert total(state)==before
    for r in records(state):
        if r.kind=="ballot":
            assert next(e for e in state.events if e.id==identity(r)).known_by_character_ids==[r.actor]
    call("组织治理 表决 "+key+" 赞成",409)
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state


def test_direct_appointment_and_removal_without_automatic_player_consent():
    world,state=case(mode="appointment")
    state=command(world,state,"组织治理 任命 guild manager worker")
    assert not permitted(world,state,"guild","worker","trade")
    state=finish(world,state)
    assert permitted(world,state,"guild","worker","trade")
    state=command(world,state,"组织治理 罢免 guild worker")
    state=finish(world,state)
    assert not permitted(world,state,"guild","worker","trade")
    state=command(world,state,"组织治理 任命 guild manager worker")
    state=finish(world,state)
    assert permitted(world,state,"guild","worker","trade")
    assert len({identity(r) for r in records(state)})==len(records(state))


def test_vote_fails_and_nonvoter_cannot_vote_or_propose():
    world,state=case(weights={"hero":0,"worker":1,"mira":5,"advisor":1},autonomous=True)
    command(world,state,"组织治理 交接 guild mira worker",accepted=False)
    # Player is not a voter; worker independently challenges the incumbent.
    rel=next(r for r in state.npc_relationships if r.source_character_id=="worker" and r.target_character_id=="mira")
    rel.trust=-90
    state,event=tick(world,state)
    assert event and records(state)[-1].kind=="motion"
    key=identity(records(state)[-1])
    command(world,state,"组织治理 表决 "+key+" 赞成",accepted=False)
    state=finish(world,state)
    assert history(state)[2][key].status=="rejected"
    assert permitted(world,state,"guild","mira","internal_reform")
    assert not permitted(world,state,"guild","worker","internal_reform")


def test_dynamic_leader_change_and_old_lifecycle_cannot_bypass_vote():
    world,state=case(weights={"hero":1,"mira":3})
    state=player(world,state,"组织演化 创建 guild faction 新派系 mira")
    fid=life_records(state)[-1].target
    assert permitted(world,state,fid,"hero","internal_reform")
    player(world,state,"组织演化 继承 "+fid+" mira",accepted=False)
    state=command(world,state,"组织治理 交接 "+fid+" hero mira")
    key=identity(records(state)[-1])
    state=command(world,state,"组织治理 表决 "+key+" 反对")
    state=finish(world,state)
    assert history(state)[2][key].status=="passed"
    assert organization_roster(world,state,fid)[1]=={"mira":"leader"}
    assert permitted(world,state,fid,"mira","internal_reform")
    assert not permitted(world,state,fid,"hero","internal_reform")


@pytest.mark.parametrize("win",[True,False])
def test_strength_challenge_uses_actual_ure_result(win):
    world,state=case(mode="strength",autonomous=True)
    rel=next(r for r in state.npc_relationships if r.source_character_id=="worker" and r.target_character_id=="mira")
    rel.trust=-90
    state.entity_attributes["character:worker"]["money"]=1000 if win else 0
    state.entity_attributes["character:mira"]["money"]=0 if win else 1000
    state,event=tick(world,state)
    assert event is not None
    motion=records(state)[-1]
    assert motion.actor=="worker" and motion.motion.incumbent=="mira"
    state=finish(world,state)
    result=records(state)[-1]
    assert result.proof and result.status==("passed" if win else "rejected")
    assert permitted(world,state,"guild","worker","trade")==win
    assert permitted(world,state,"guild","mira","trade")!=win
    validate_snapshot(world,state)


def test_electorate_change_invalidates_motion_and_journal_is_immutable():
    from test_oae2_membership import social
    from app.services.oae2_lifecycle import CONFIG as LIFE
    world,state=case()
    world.world_bible.mechanics[LIFE]["roots"]["guild"]["membership"]={"autonomous":False}
    state=command(world,state,"组织治理 交接 guild mira worker")
    motion=records(state)[-1]
    state=social(world,state,"组织关系 退出 guild")
    state=finish(world,state)
    assert history(state)[2][identity(motion)].status=="stale"
    assert not permitted(world,state,"guild","worker","trade")
    bad=state.model_copy(deep=True)
    bad.entity_states=[r for r in bad.entity_states if r.ref.kind!="oae_governance"]
    with pytest.raises(ValueError):
        validate_continuation(state,bad)
    bad=state.model_copy(deep=True)
    bad.events[-1].known_by_character_ids=[]
    with pytest.raises(ValueError):
        validate_snapshot(world,bad)


def test_reviewed_operating_proposal_changes_actual_shift_and_cannot_be_bypassed():
    from test_oae_operations import case as operating_case
    from app.services.oae_operations import pause_key,apply_due
    world,state=operating_case("现代企业")
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["operating_shift"]["start_minute"]=700
    org["governance"]={"mode":"vote","autonomous":False,"operating_decisions":True,
        "weights":{"hero":10},"voting_minutes":240}
    key=pause_key("guild")
    unchanged,view=StateTransitionService.apply_oae_player_command(world,state,"组织 guild 暂停",scope=SCOPE)
    assert view is None and unchanged==state
    state=command(world,state,"组织治理 暂停经营 guild")
    assert key not in state.flags
    motion=identity(records(state)[-1])
    state=command(world,state,"组织治理 表决 "+motion+" 赞成")
    state=finish(world,state)
    assert history(state)[2][motion].status=="passed"
    assert state.flags[key]=="paused"
    state=primary(world,state,700-state.minute_of_day)
    end=primary(world,state,15)
    assert apply_due(world,state,end,scope=SCOPE)==end
    before=dict(end.faction_states[0].resource_levels)
    state=command(world,end,"组织治理 恢复经营 guild")
    motion=identity(records(state)[-1])
    state=command(world,state,"组织治理 表决 "+motion+" 赞成")
    state=finish(world,state)
    assert history(state)[2][motion].status=="passed" and key not in state.flags
    minutes=1440-state.minute_of_day+700
    while minutes:
        step=min(720,minutes)
        state=primary(world,state,step)
        minutes-=step
    end=primary(world,state,15)
    after=apply_due(world,state,end,scope=SCOPE)
    assert after.faction_states[0].resource_levels=={"原料":before["原料"]-2,"成果":before["成果"]+3}


def test_authorized_npc_independently_proposes_and_fills_vacant_role():
    world,state=case(mode="appointment",autonomous=True)
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["offices"]["clerk"]={"title":"文书","actions":["other"],"rank":10}
    state,event=tick(world,state)
    assert event and records(state)[-1].actor=="mira"
    motion=records(state)[-1]
    assert motion.motion.operation=="appoint" and motion.motion.candidate=="worker"
    assert motion.motion.office=="clerk"
    state=finish(world,state)
    assert history(state)[2][identity(motion)].status=="passed"
    assert permitted(world,state,"guild","worker","other")
    assert not permitted(world,state,"guild","worker","trade")
