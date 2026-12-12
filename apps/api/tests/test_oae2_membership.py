"""D02 real F3/F4/SQLite membership, separate consent, and private agreements."""
import pytest
from app import main as api
from app.schemas import CacheMetrics, StateDelta, WorldState
from app.repositories.sessions import create_session, append_turn, get_session
from app.services.state_transition import StateTransitionService,migrate_world_state
from app.services.oae_organization import organization_roster,permitted,power_profile
from app.services.oae_management import organization_view
from app.services.oae2_lifecycle import CONFIG,records as life_records
from app.services.oae2_membership import (records,identity,active_support,active_alliances,
    validate_snapshot,validate_continuation,player_choices,visible_notices,history)
from app.services.actor_evidence import actor_known_events
from test_oae2_lifecycle import case as life_case, player, primary, row, total
from test_oae_operations import OPENING
from test_local_npc_behavior import offline


def case(genre="古代朝堂"):
    world,state=life_case(genre,autonomous=False)
    world.world_bible.mechanics[CONFIG]["roots"]["guild"]["membership"]={
        "interval_minutes":15,"alliance_minutes":30,"invite_minutes":60}
    return world,state


def social(world,state,action,*,accepted=True):
    baseline=primary(world,state,0)
    after,event=StateTransitionService.apply_oae2_membership(world,state,baseline,player_action=action)
    if not accepted:
        assert event is None and after==baseline
        return state
    assert event is not None,action
    assert after.turn_index==state.turn_index+1 and after.minute_of_day==state.minute_of_day
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    return after


def tick(world,state,minutes=15):
    baseline=primary(world,state,minutes)
    after,event=StateTransitionService.apply_oae2_membership(world,state,baseline)
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    return after,event


def make_group(world,state,name,partner=""):
    after=player(world,state,"组织演化 创建 guild organization "+name+(" "+partner if partner else ""))
    return after,life_records(after)[-1].target


@pytest.mark.parametrize("genre",["古代朝堂","现代企业","学校社团","修仙宗门"])
@pytest.mark.parametrize("saved",[False,True])
def test_http_invitation_response_multiple_memberships_and_rejoin(offline,monkeypatch,genre,saved):
    world,state=case(genre)
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state.turn_index=1
        assert append_turn(sid,"合成初始关系",OPENING,["合成初始关系"],state,0)==1
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    def call(action,expected=200):
        nonlocal state
        body={"player_action":action,"director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        response=offline.post(endpoint,json=body)
        assert response.status_code==expected,response.text
        if expected==200:
            state=WorldState.model_validate(response.json()["world_state"])
            if saved: assert get_session(sid)["world_state"]==state
        return response.json()
    before=total(state)
    call("组织演化 创建 guild organization 新组织")
    fid=life_records(state)[-1].target
    call("组织关系 邀请 "+fid+" worker")
    offer=records(state)[-1]
    assert offer.operation=="invite" and row(state,fid).member_character_ids==["hero"]
    call("组织关系 接受 "+identity(offer),409)  # sender cannot answer for NPC
    call(f"界面行动 {state.turn_index} 等待 15")
    answer=records(state)[-1]
    assert answer.operation=="accept" and answer.actor=="worker" and answer.offer==identity(offer)
    assert answer.turn>offer.turn
    assert row(state,fid).member_character_ids==["hero","worker"]
    assert "worker" in row(state,"guild").member_character_ids
    assert not permitted(world,state,fid,"worker","internal_reform")
    assert total(state)==before
    call("组织 "+fid+" 查看")
    assert "worker" in organization_roster(world,state,fid)[0]
    call("组织关系 邀请 "+fid+" worker",409)
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state


def test_refusal_then_repeat_and_real_defection_revokes_old_office():
    world,state=case()
    state,fid=make_group(world,state,"新派")
    # Mira is an existing guild manager. Her own attitude determines reply.
    relation=next(r for r in state.npc_relationships if r.source_character_id=="mira" and r.target_character_id=="hero")
    relation.trust=-60
    relation.respect=0
    state=social(world,state,"组织关系 拉拢 "+fid+" mira guild")
    first=identity(records(state)[-1])
    state,event=tick(world,state)
    assert event and records(state)[-1].operation=="reject"
    assert "mira" in row(state,"guild").member_character_ids
    assert "mira" not in row(state,fid).member_character_ids
    assert permitted(world,state,"guild","mira","internal_reform")
    relation=next(r for r in state.npc_relationships if r.source_character_id=="mira" and r.target_character_id=="hero")
    relation.trust=95
    relation.respect=80
    for r in state.npc_relationships:
        if r.source_character_id=="mira" and r.target_character_id=="advisor":
            r.trust=-50
            r.respect=0
    state=social(world,state,"组织关系 拉拢 "+fid+" mira guild")
    second=identity(records(state)[-1])
    assert first!=second
    before=total(state)
    state,event=tick(world,state)
    assert event and records(state)[-1].operation=="accept"
    assert "mira" not in row(state,"guild").member_character_ids
    assert "mira" in row(state,fid).member_character_ids
    assert not permitted(world,state,"guild","mira","internal_reform")
    assert not permitted(world,state,fid,"mira","internal_reform")
    assert total(state)==before
    state=primary(world,state,0)
    assert "mira" not in row(state,"guild").member_character_ids
    assert "mira" in row(state,fid).member_character_ids


def test_private_support_and_withdrawal_no_office_or_membership():
    world,state=case()
    state,fid=make_group(world,state,"内阁","mira")
    state=player(world,state,"组织演化 继承 "+fid+" mira")
    baseline=total(state)
    state=social(world,state,"组织关系 支持 "+fid)
    assert active_support(world,state,fid)==("hero",)
    assert active_support(world,state,fid,viewer="mira")==("hero",)
    assert active_support(world,state,fid,viewer="worker")==()
    assert organization_view(world,state,fid)["known_supporters"]==["hero"]
    assert power_profile(world,state,fid,"hero","internal_reform")["pledged_support_count"]==1
    assert not permitted(world,state,fid,"hero","internal_reform")
    assert not any(e.id.startswith("oae2-social-") for e in actor_known_events(state,"worker"))
    assert total(state)==baseline
    state=social(world,state,"组织关系 撤回 "+fid)
    assert not active_support(world,state,fid)
    assert total(state)==baseline


def test_temporary_bilateral_alliance_and_expiry():
    world,state=case()
    state,a=make_group(world,state,"甲组织")
    state,b=make_group(world,state,"乙组织","mira")
    state=player(world,state,"组织演化 继承 "+b+" mira")
    state=social(world,state,"组织关系 结盟 "+a+" "+b)
    assert not active_alliances(world,state)
    state,event=tick(world,state)
    assert event and records(state)[-1].operation=="accept"
    pair=tuple(sorted((a,b)))
    assert active_alliances(world,state)==(pair,)
    assert active_alliances(world,state,viewer="worker")==()
    assert not permitted(world,state,b,"hero","internal_reform")
    state=social(world,state,"组织关系 解盟 "+a+" "+b)
    assert not active_alliances(world,state)
    state=social(world,state,"组织关系 结盟 "+a+" "+b)
    state,event=tick(world,state)
    assert event and active_alliances(world,state)==(pair,)
    after=primary(world,state,30)
    assert not active_alliances(world,after)
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after


def test_static_exit_and_rejoin_does_not_restore_office():
    world,state=case()
    assert permitted(world,state,"guild","hero","internal_reform")
    state=social(world,state,"组织关系 退出 guild")
    assert "hero" not in row(state,"guild").member_character_ids
    assert not permitted(world,state,"guild","hero","internal_reform")
    # NPC representative makes an independent proposal; player must answer.
    state,event=tick(world,state)
    assert event and records(state)[-1].operation=="invite"
    offer=records(state)[-1]
    assert offer.recipient=="hero"
    assert any("接受 "+identity(offer) in c.label for c in player_choices(world,state))
    assert "hero" not in row(state,"guild").member_character_ids
    state=social(world,state,"组织关系 接受 "+identity(offer))
    assert "hero" in row(state,"guild").member_character_ids
    assert not permitted(world,state,"guild","hero","internal_reform")
    assert not player_choices(world,state)


def test_immutable_receipts_and_expired_invitation():
    world,state=case()
    state,fid=make_group(world,state,"组织")
    state=social(world,state,"组织关系 邀请 "+fid+" worker")
    pending=records(state)[-1]
    expired=primary(world,state,60)
    assert social(world,expired,"组织关系 接受 "+identity(pending),accepted=False)==expired
    bad=state.model_copy(deep=True)
    bad.entity_states=[r for r in bad.entity_states if r.ref.kind!="oae_membership"]
    with pytest.raises(ValueError):
        validate_continuation(state,bad)
    bad=state.model_copy(deep=True)
    bad.events[-1].known_by_character_ids.append("mira")
    with pytest.raises(ValueError):
        validate_snapshot(world,bad)


@pytest.mark.parametrize("saved",[False,True])
def test_autonomous_npc_to_npc_recruitment_without_player_command(offline,monkeypatch,saved):
    from app.services.state_engine import create_initial_world_state
    world,fixture=case()
    worker=next(c for c in world.world_bible.characters if c.id=="worker")
    worker.faction_ids=[]
    world.world_bible.mechanics["eden_oae_organizations"]["organizations"]["guild"]["assignments"].pop("hero")
    state=create_initial_world_state(world,OPENING)
    state.npc_relationships=fixture.npc_relationships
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
    def ordinary():
        nonlocal state
        body={"player_action":f"界面行动 {state.turn_index} 等待 15","director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        result=offline.post(endpoint,json=body)
        assert result.status_code==200,result.text
        state=WorldState.model_validate(result.json()["world_state"])
    before=total(state)
    ordinary()
    offer,=records(state)
    assert offer.operation=="invite" and offer.recipient=="worker" and offer.actor!="hero"
    assert "worker" not in row(state,"guild").member_character_ids
    ordinary()
    assert records(state)[-1].operation=="accept"
    assert records(state)[-1].actor=="worker"
    assert records(state)[-1].offer==identity(offer)
    assert "worker" in row(state,"guild").member_character_ids
    assert total(state)==before
    assert not visible_notices(world,state)
    if saved:
        assert get_session(sid)["world_state"]==state


def test_outsider_support_never_grants_membership():
    world,state=case()
    state=social(world,state,"组织关系 退出 guild")
    assert "hero" not in row(state,"guild").member_character_ids
    state=social(world,state,"组织关系 支持 guild")
    assert active_support(world,state,"guild")==("hero",)
    assert "hero" not in row(state,"guild").member_character_ids
    assert not permitted(world,state,"guild","hero","internal_reform")
    assert organization_view(world,state,"guild") is None
    assert active_support(world,state,"guild",viewer="worker")==()
    state=social(world,state,"组织关系 撤回 guild")
    assert not active_support(world,state,"guild")


def test_autonomous_inviter_respects_recent_independent_refusal():
    world,state=case()
    state=social(world,state,"组织关系 退出 guild")
    state,event=tick(world,state)
    assert event and records(state)[-1].operation=="invite"
    offer=records(state)[-1]
    assert offer.recipient=="hero"
    state=social(world,state,"组织关系 拒绝 "+identity(offer))
    end,event=tick(world,state)
    assert not any(r.operation=="invite" and r.actor==offer.actor and r.recipient=="hero"
                   and r.turn>state.turn_index for r in records(end))
    assert "hero" not in row(end,"guild").member_character_ids
