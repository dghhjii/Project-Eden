"""WSI01: real market + standing rights on the same game turn."""
import pytest

from app import main as api
from app.schemas import CacheMetrics, StateDelta, WorldState
from app.repositories.sessions import create_session,get_session
from app.services.world_integration import settle_economic_tail,validate_economic_tail
from app.services import urs_capital as cap
from test_urs_capital import case,total
from test_urs_integration import H,G,amount
from test_ame_market import pool
from test_oae_operations import primary,OPENING
from test_local_npc_behavior import offline


def test_ordered_market_and_rights_replay():
    world,start=case(period_minutes=15)
    one,event=settle_economic_tail(world,start,primary(world,start,15))
    assert event is None and pool(world,one).last.period==1
    candidate=primary(world,one,15)
    # Isolate the actual legal intermediate result and require the two
    # existing F3 settlers to compose before checking the public scheduler.
    from app.services.state_transition import StateTransitionService as F3
    from app.services import ame_market
    from app.services.world_integration import _canonical
    institutional,receipt=F3.apply_urs_capital(world,one,candidate)
    assert receipt is not None
    combined=F3.apply_ame_market_periods(world,one,institutional)
    assert pool(world,combined).last.period==2
    reconstructed=ame_market.before_market_for_rights(world,one,combined)
    parties=set(pool(world,combined).last.changes)
    assert _canonical(reconstructed,parties)==_canonical(institutional,parties)
    validate_economic_tail(world,one,combined)
    two,event=settle_economic_tail(world,one,candidate)
    assert event is not None
    assert pool(world,two).last.period==2
    assert cap._payment(two,"equity").amount==24
    assert amount(two,H)==amount(start,H)+14
    assert total(world,two)==total(world,start)
    validate_economic_tail(world,one,two)
    forged=two.model_copy(deep=True)
    forged.entity_attributes[H.storage_key]["money"]+=1
    with pytest.raises(ValueError):
        validate_economic_tail(world,one,forged)


@pytest.mark.parametrize("saved",[False,True])
def test_continuous_market_does_not_starve_rights(offline,monkeypatch,saved):
    world,state=case(period_minutes=15)
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    initial=amount(state,H)
    money=total(world,state)
    for period in (1,2):
        body={"player_action":"观察","director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        response=offline.post(endpoint,json=body)
        assert response.status_code==200,response.text
        state=WorldState.model_validate(response.json()["world_state"])
        assert pool(world,state).last.period==period
        assert total(world,state)==money
    assert cap._payment(state,"equity").amount==24
    assert amount(state,H)==initial+14
    if saved:
        assert get_session(sid)["world_state"]==state



def test_saturated_history_keeps_both_market_and_rights():
    from app.schemas import WorldEventProposal
    from app.services.state_transition import StateTransitionService as F3,MAX_WORLD_EVENTS
    world,start=case(period_minutes=15)
    state=start
    for _ in range(MAX_WORLD_EVENTS//8+1):
        delta=StateDelta(time_advance_minutes=0,events=[
            WorldEventProposal(id=f"routine-{n}",summary="例行记录",
                participant_character_ids=["hero"],known_by_character_ids=["hero"])
            for n in range(8)])
        outcome=F3.apply_with_outcome(world,state,delta,state.turn_index+1)
        assert outcome.status=="accepted",outcome.warnings
        state=outcome.state
    assert len(state.events)==MAX_WORLD_EVENTS
    one,event=settle_economic_tail(world,state,primary(world,state,15))
    assert event is None and pool(world,one).last.period==1
    two,event=settle_economic_tail(world,one,primary(world,one,15))
    assert event is not None
    assert len(two.events)==MAX_WORLD_EVENTS and pool(world,two).last.period==2
    assert amount(two,H)==amount(state,H)+14
    assert total(world,two)==total(world,state)
    validate_economic_tail(world,one,two)


def test_market_report_scoped_to_actual_actor_and_director():
    from app.schemas import GameTurnRequest
    from app.services.ame_market import known_trade_reports
    from app.services.oae2_politics import _intelligence
    from app.services.prompt_builder import build_story_messages
    world,start=case(period_minutes=15)
    state,_=settle_economic_tail(world,start,primary(world,start,15))
    reports=known_trade_reports(world,state,"worker")
    assert len(reports)==1 and reports[0]["faction_id"]=="guild"
    assert reports[0]["net"]==48
    assert known_trade_reports(world,state,"hero")==[]
    assert _intelligence(state,"worker","guild",world=world)==5
    assert _intelligence(state,"hero","guild",world=world)==0
    messages=build_story_messages(GameTurnRequest(world=world,world_state=state,player_action="观察"))
    assert any("director_market_trade_reports" in m["content"] and reports[0]["event_id"] in m["content"] for m in messages)
    stripped=state.model_copy(update={"events":[e for e in state.events if e.id!=reports[0]["event_id"]]})
    assert known_trade_reports(world,stripped,"worker")==[]
    assert _intelligence(stripped,"worker","guild",world=world)==0
