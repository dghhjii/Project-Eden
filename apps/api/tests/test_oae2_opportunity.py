"""D06/D07: real opportunity selection, URE stock, merit, and D04 promotion."""
import pytest
from app import main as api
from app.schemas import CacheMetrics, StateDelta, WorldState
from app.repositories.sessions import create_session, append_turn, get_session
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService,migrate_world_state
from app.services.oae_organization import CONFIG,organization_roster,permitted,power_profile,perceived_power
from app.services.oae2_opportunity import records,identity,history,merit,validate_snapshot,validate_continuation
from app.services.oae2_governance import history as gov_history
from app.services.oae_management import organization_view
from app.services.oae_operations import pause_key
from test_oae2_governance import case as gov_case
from test_oae2_lifecycle import primary
from test_oae_operations import OPENING
from test_local_npc_behavior import offline

SCOPE=("ephemeral","ephemeral")


def case(genre="现代企业",*,mode="vote",report=True,risk=0,second=True):
    world,old=gov_case(genre,mode=mode,autonomous=True,
        weights={"hero":0,"worker":1,"mira":3,"advisor":2},voting_minutes=90,
        offices=["senior"])
    world.world_bible.factions[0].resources=["原料","成果"]
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["offices"]["clerk"]={"title":"初级职员","rank":10,"actions":["other"]}
    org["offices"]["senior"]={"title":"高级职员","rank":60,"actions":["other","trade","internal_reform"]}
    org["assignments"]["worker"]="clerk"
    org["opportunities"]={"local":{"title":"满足短缺需求","action":"other",
        "location_id":"port","minutes":30,"cooldown":60,"inputs":{"原料":2},
        "outputs":{"成果":5},"demand":{"成果":25},"values":{"原料":1,"成果":5},
        "standard_weight":100,"failure_weight":risk,"ability_attribute":"money","minimum_ability":70}}
    if second:
        org["opportunities"]["senior"]={**org["opportunities"]["local"],
            "title":"更高权限的发展任务","action":"trade","demand":{"成果":50}}
    org["merit"]={"nomination_minimum":10,"report_to_members":report}
    state=create_initial_world_state(world,OPENING)
    state.faction_states[0].resource_levels={"原料":50,"成果":20}
    state.entity_attributes["character:worker"]["money"]=80
    state.npc_relationships=old.npc_relationships
    for rel in state.npc_relationships:
        if rel.target_character_id=="worker":
            rel.trust=45 if mode=="appointment" else 0
            rel.respect=0
        if rel.source_character_id=="worker":
            rel.trust=60
            rel.respect=50
    # The vote test needs the others to have no prior reason to prefer worker.
    # The appointment test needs prior trust below the authorization policy's 60.
    return world,state


def work(world,state,minutes=15,*,scope=SCOPE):
    baseline=primary(world,state,minutes)
    after,event=StateTransitionService.apply_oae2_opportunity(world,state,baseline,scope=scope)
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    return after,event


def stocks(state):
    return state.faction_states[0].resource_levels


@pytest.mark.parametrize("genre",["现代企业","古代朝堂","修仙宗门","学校社团"])
@pytest.mark.parametrize("saved",[False,True])
def test_http_autonomous_work_earns_promotion_and_unlocks_bigger_opportunity(offline,monkeypatch,genre,saved):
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
    call()
    assert records(state)[0].stage=="start"
    assert records(state)[0].actor=="worker"
    assert records(state)[0].opportunity=="local"
    assert stocks(state)=={"原料":50,"成果":20}
    assert merit(state,"guild","worker")==0
    assert not permitted(world,state,"guild","worker","trade")
    call()
    assert len(records(state))==1
    call()
    start,result=records(state)
    assert result.stage=="success" and result.project==identity(start)
    assert result.net==23 and result.merit==23 and result.proof
    assert stocks(state)=={"原料":48,"成果":25}
    assert merit(state,"guild","worker")==23
    assert power_profile(world,state,"guild","worker","other")["earned_influence"]==23
    assert perceived_power(world,state,"guild","hero","worker","other")["known_merit"]==23
    assert organization_view(world,state,"guild")["known_merit"]["worker"]==23
    for _ in range(12):
        call()
        if permitted(world,state,"guild","worker","trade"):
            break
    assert organization_roster(world,state,"guild")[1]["worker"]=="senior"
    motions,ballots,closed=gov_history(state)
    key=next(k for k,m in motions.items() if m.motion.candidate=="worker")
    assert closed[key].status=="passed"
    assert ballots[key]["mira"]=="yes" and ballots[key]["advisor"]=="yes"
    assert "hero" not in ballots[key]
    for _ in range(10):
        call()
        if any(r.opportunity=="senior" and r.stage=="success" for r in records(state)):
            break
    assert any(r.opportunity=="senior" and r.stage=="success" for r in records(state))
    assert stocks(state)["成果"]>=30 and merit(state,"guild","worker")>=46
    validate_snapshot(world,state)


def test_appointment_from_earned_merit_not_hostility():
    world,state=case(mode="appointment",second=False)
    baseline=primary(world,state,15)
    unchanged,event=StateTransitionService.apply_oae2_governance(world,state,baseline,scope=SCOPE)
    assert event is None and unchanged==baseline
    for _ in range(3):
        state,_=work(world,state)
    assert merit(state,"guild","worker")==23
    for _ in range(8):
        baseline=primary(world,state,15)
        state,_=StateTransitionService.apply_oae2_governance(world,state,baseline,scope=SCOPE)
        if permitted(world,state,"guild","worker","trade"):
            break
    assert organization_roster(world,state,"guild")[1]["worker"]=="senior"
    motions,_,closed=gov_history(state)
    key=next(k for k,m in motions.items() if m.motion.candidate=="worker")
    assert motions[key].actor=="mira" and closed[key].status=="passed"


def test_private_merit_does_not_affect_other_voters():
    world,state=case(report=False,second=False)
    for _ in range(3):
        state,_=work(world,state)
    assert merit(state,"guild","worker")==23
    assert merit(state,"guild","worker",viewer="worker")==23
    assert merit(state,"guild","worker",viewer="mira")==0
    assert perceived_power(world,state,"guild","hero","worker","other")["known_merit"]==0
    for _ in range(10):
        baseline=primary(world,state,15)
        state,_=StateTransitionService.apply_oae2_governance(world,state,baseline,scope=SCOPE)
        if gov_history(state)[2]:
            break
    motions,ballots,closed=gov_history(state)
    key=next(k for k,m in motions.items() if m.motion.candidate=="worker")
    assert closed[key].status=="rejected"
    assert ballots[key]["mira"]=="abstain"
    assert not permitted(world,state,"guild","worker","trade")


def test_failed_ure_work_debits_inputs_and_negative_merit():
    # A profitable risky opportunity may really fail; use deterministic
    # independent saved replay scopes, not mocked solver or fabricated result.
    world,state=case(risk=180,second=False)
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["decision"]={"action_cost":1,"risk_weight":0}
    for _ in range(2):
        state,_=work(world,state)
    baseline=primary(world,state,15)
    for i in range(30):
        scope=("saved",f"synthetic-{i}")
        after,event=StateTransitionService.apply_oae2_opportunity(world,state,baseline,scope=scope)
        if event and records(after)[-1].stage=="failure":
            break
    else:
        pytest.fail("no deterministic failure in bounded replay scopes")
    result=records(after)[-1]
    assert result.net==-2 and result.merit==-2 and result.proof
    assert stocks(after)=={"原料":48,"成果":20}
    assert merit(after,"guild","worker")==-2
    assert power_profile(world,after,"guild","worker","other")["earned_influence"]==0
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    assert StateTransitionService.apply_oae2_opportunity(world,state,after,scope=scope)==(after,None)
    with pytest.raises(ValueError):
        validate_continuation(state,after,scope=("saved","other"))


@pytest.mark.parametrize("reason",["input","demand","pause","authority"])
def test_rechecks_real_execution_conditions_no_free_credit(reason):
    world,state=case(second=False)
    state,_=work(world,state)
    if reason=="input":
        stocks(state)["原料"]=1
    elif reason=="demand":
        stocks(state)["成果"]=25
    elif reason=="pause":
        state.flags[pause_key("guild")]="paused"
    else:
        # Use actual D04 governance revocation, not a second membership ledger.
        from test_oae2_governance import command,finish
        policy=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
        policy["governance"]["offices"].append("clerk")
        policy["governance"]["weights"]["hero"]=10
        state=command(world,state,"组织治理 罢免 guild worker")
        motion=next(reversed(gov_history(state)[0]))
        state=command(world,state,"组织治理 表决 "+motion+" 赞成")
        state=finish(world,state)
        assert not permitted(world,state,"guild","worker","other")
    before=dict(stocks(state))
    for _ in range(4):
        state,_=work(world,state)
        if records(state)[-1].stage=="cancel":
            break
    assert records(state)[-1].stage=="cancel"
    assert stocks(state)==before and merit(state,"guild","worker")==0


def test_receipt_replay_and_tamper_rejected():
    world,state=case(second=False)
    state,_=work(world,state)
    state,_=work(world,state)
    after,_=work(world,state)
    bad=after.model_copy(deep=True)
    item=next(r for r in bad.entity_states if r.ref.id==identity(records(after)[-1]))
    item.components["eden_oae2_opportunity_receipt"].data["merit"]=99
    with pytest.raises(ValueError):
        validate_snapshot(world,bad)
    bad=after.model_copy(deep=True)
    bad.entity_states=[r for r in bad.entity_states if r.ref.kind!="oae_opportunity"]
    with pytest.raises(ValueError):
        validate_continuation(state,bad)
    assert StateTransitionService.apply_oae2_opportunity(world,state,after,scope=SCOPE)==(after,None)
    before=after
    after,_=work(world,after,0)
    assert records(after)==records(before) and stocks(after)==stocks(before)
