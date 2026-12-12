"""D03: actual F3/HTTP contests, independent choices, and scope replay."""
from dataclasses import replace
import pytest
from app import main as api
from app.schemas import CacheMetrics, StateDelta, WorldFaction, WorldState, NPCRelationshipRecord
from app.repositories.sessions import create_session, append_turn, get_session
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.oae_organization import CONFIG, policies, permitted
from app.services.oae2_politics import PREFIX, proposals_for, actual_power, candidate_state
from test_oae2_lifecycle import case as life_case, primary, row, total
from test_oae_operations import OPENING
from test_local_npc_behavior import offline


def case(genre="古代朝堂"):
    world,original=life_case(genre,autonomous=False)
    advisor=next(c for c in world.world_bible.characters if c.id=="advisor")
    advisor.faction_ids=["rival"]
    advisor.simulation_tier="core"
    world.world_bible.factions.append(WorldFaction(id="rival",name="竞争组织",goal="扩大影响",
        resources=["资金"]))
    orgs=world.world_bible.mechanics[CONFIG]["organizations"]
    rule={"interval_minutes":15,"rivalry_threshold":20,"opponent_prior":1,
        "weights":{"influence":10},"personal_reward":100,"organization_reward":100,
        "failure_loss":0,"stake":2}
    orgs["guild"]["assignments"].pop("advisor")
    orgs["guild"]["offices"]["manager"]["actions"]=["diplomacy"]
    orgs["guild"]["politics"]=rule
    orgs["rival"]={"offices":{"manager":{"title":"代表","rank":50,"actions":["diplomacy"]}},
        "assignments":{"advisor":"manager"},"politics":dict(rule,autonomous=False)}
    state=create_initial_world_state(world,OPENING)
    state.npc_relationships=[NPCRelationshipRecord(source_character_id="mira",
        target_character_id="advisor",trust=-60,respect=0)]
    row(state,"guild").influence=row(state,"rival").influence=50
    return world,state


def settle(world,state,scope=("ephemeral","ephemeral")):
    baseline=primary(world,state,15)
    proposal,=proposals_for(world,state,baseline)
    after,event=StateTransitionService.apply_oae2_politics(world,state,baseline,proposal,scope=scope)
    assert event is not None
    return baseline,proposal,after,event


@pytest.mark.parametrize("genre",["古代朝堂","现代企业","校园社团","修仙宗门"])
def test_real_f3_competition_changes_influence_not_authority_or_resources(genre):
    world,state=case(genre)
    before=total(state)
    baseline,p,after,event=settle(world,state)
    assert p.actor=="mira" and p.opponent=="advisor"
    assert abs(row(after,"guild").influence-row(baseline,"guild").influence)==2
    assert row(after,"guild").influence+row(after,"rival").influence==100
    assert total(after)==before
    assert permitted(world,after,"guild","mira","diplomacy")
    assert not permitted(world,after,"rival","mira","diplomacy")
    assert event.known_by_character_ids==["mira","advisor"]
    assert "hero" not in event.known_by_character_ids
    assert candidate_state(world,state,baseline,p,scope=("ephemeral","ephemeral"))==(after,event)
    assert StateTransitionService.apply_oae2_politics(world,state,after,p,scope=("ephemeral","ephemeral"))==(after,None)
    assert StateTransitionService.apply_oae2_politics(world,state,baseline,replace(p,stake=10),
        scope=("ephemeral","ephemeral"))==(baseline,None)
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after


def test_actual_strength_and_reviewed_scene_weights():
    world,state=case()
    orgs=world.world_bible.mechanics[CONFIG]["organizations"]
    for p in orgs.values():
        p["politics"]["weights"]={"strength":1}
        p["strength_attributes"]={"diplomacy":"money"}
    state.entity_attributes["character:mira"]["money"]=1000
    state.entity_attributes["character:advisor"]["money"]=0
    baseline=primary(world,state,15)
    p,=proposals_for(world,state,baseline)
    assert actual_power(world,baseline,p)==(1001,1)
    for rule in orgs.values():
        rule["politics"]["weights"]={"influence":1}
    assert actual_power(world,baseline,p)==(51,51)


def test_independent_wait_and_legacy_opt_out():
    world,state=case()
    baseline=primary(world,state,15)
    orgs=world.world_bible.mechanics[CONFIG]["organizations"]
    orgs["guild"]["politics"]["personal_reward"]=0
    orgs["guild"]["politics"]["organization_reward"]=0
    orgs["guild"]["politics"]["ambition_weight"]=0
    orgs["guild"]["decision"]={"personal_weight":0,"action_cost":1000}
    assert not proposals_for(world,state,baseline)
    orgs["guild"].pop("politics")
    assert not proposals_for(world,state,baseline)
    orgs["rival"]["politics"]["weights"]={"strength":-1}
    with pytest.raises(ValueError):
        policies(world)


@pytest.mark.parametrize("saved",[False,True])
def test_actual_http_autonomous_rivalry(offline,monkeypatch,saved):
    world,state=case()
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
    body={"player_action":f"界面行动 {state.turn_index} 等待 15","director_preference":"no_intervention"}
    if not saved:
        body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
    response=offline.post(endpoint,json=body)
    assert response.status_code==200,response.text
    after=WorldState.model_validate(response.json()["world_state"])
    events=[e for e in after.events if e.id.startswith(PREFIX)]
    assert len(events)==1,after.events
    assert abs(row(after,"guild").influence-row(state,"guild").influence)==2
    assert row(after,"guild").influence+row(after,"rival").influence==100
    if saved:
        assert get_session(sid)["world_state"]==after


def test_secret_dual_support_is_neutral_in_actual_power_but_not_leaked():
    from app.services.oae2_lifecycle import CONFIG as LIFE
    from test_oae2_membership import social
    world,state=case()
    orgs=world.world_bible.mechanics[CONFIG]["organizations"]
    roots=world.world_bible.mechanics[LIFE]["roots"]
    roots["guild"]["membership"]={"autonomous":False}
    roots["rival"]={"autonomous":False,"membership":{"autonomous":False}}
    for p in orgs.values():
        p["offices"]["manager"]["actions"].append("internal_reform")
        p["politics"]["weights"]={"influence":10,"support":1}
    # Both commitments are actual, separate accepted D02 receipts.
    one=social(world,state,"组织关系 支持 guild")
    base=primary(world,one,15)
    p,=proposals_for(world,one,base)
    assert actual_power(world,base,p)==(511,501)
    two=social(world,one,"组织关系 支持 rival")
    base2=primary(world,two,15)
    q,=proposals_for(world,two,base2)
    assert actual_power(world,base2,q)==(501,501)
    assert p.score==q.score  # Mira does not know the private rival pledge.


def test_zero_influence_dynamic_faction_can_risk_cohesion_and_win_or_lose():
    from app.services.oae2_lifecycle import records
    from test_oae2_lifecycle import player
    world,state=case()
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["offices"]["manager"]["actions"].append("internal_reform")
    org["politics"]["weights"]={"authority":10}
    other=world.world_bible.mechanics[CONFIG]["organizations"]["rival"]
    other["politics"]["weights"]={"authority":10}
    # Founder and Mira have independent consent, then Mira leads the split.
    state.npc_relationships.append(NPCRelationshipRecord(source_character_id="mira",
        target_character_id="hero",trust=80,respect=80))
    state=player(world,state,"组织演化 分裂 guild faction 新派系 mira")
    fid=records(state)[-1].target
    assert row(state,fid).influence==0
    baseline=primary(world,state,15)
    proposal,=proposals_for(world,state,baseline)
    assert proposal.source==fid and proposal.actor=="mira"
    outcomes=set()
    for i in range(24):
        after,event=StateTransitionService.apply_oae2_politics(world,state,baseline,proposal,
            scope=("saved","synthetic-"+str(i)))
        assert event is not None
        assert row(after,fid).influence+row(after,"rival").influence==50
        if row(after,fid).influence:
            outcomes.add("win")
            assert row(after,fid).influence==2 and row(after,fid).cohesion==50
        else:
            outcomes.add("loss")
            assert row(after,fid).cohesion==48
        assert total(after)==total(baseline)
        if len(outcomes)==2:
            break
    assert outcomes=={"win","loss"}


def test_accepted_rivalry_creates_bounded_personally_known_intelligence():
    from app.services.oae2_politics import _intelligence
    world,state=case()
    for p in world.world_bible.mechanics[CONFIG]["organizations"].values():
        p["politics"]["weights"]={"influence":10,"intelligence":1}
    assert _intelligence(state,"mira","rival")==0
    _,_,after,event=settle(world,state)
    assert _intelligence(after,"mira","rival")==5
    assert _intelligence(after,"advisor","guild")==5
    assert _intelligence(after,"hero","rival")==0
    baseline=primary(world,after,15)
    p,=proposals_for(world,after,baseline)
    assert actual_power(world,baseline,p)==(
        1+10*row(baseline,"guild").influence+5,
        1+10*row(baseline,"rival").influence+5)
