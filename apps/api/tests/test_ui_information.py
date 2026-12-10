"""UI02 projections reuse true consumers without advancing state."""
from app.services.ui_information import project
from app.services.state_engine import create_initial_world_state
from test_urs_rights import world_case,pool,ref
from test_local_npc_behavior import offline


def test_information_own_rights_and_all_mode_are_read_only():
    world=world_case()
    hero,mira,guild=ref("character","hero"),ref("character","mira"),ref("faction","guild")
    world.world_bible.entities=[pool("equity",guild,[(hero,40),(mira,60)],["ownership","revenue"])]
    state=create_initial_world_state(world)
    before=state.model_dump(mode="json")
    known=project(world,state)
    full=project(world,state,all_information=True)
    assert known["revision"]==full["revision"]==state.turn_index
    assert "40/100" in str(known["rights"])
    assert "mira" not in str(known["rights"])
    assert "60" in str(full["rights"])
    assert state.model_dump(mode="json")==before


def test_ephemeral_information_http(offline):
    world=world_case()
    state=create_initial_world_state(world)
    body={"world":world.model_dump(mode="json"),"world_state":state.model_dump(mode="json")}
    for mode in ("true","false"):
        response=offline.post("/api/game/ui-information?all_information="+mode,json=body)
        assert response.status_code==200,response.text
        assert response.json()["revision"]==state.turn_index
        assert response.json()["all_information"]==(mode=="true")


def test_saved_information_does_not_advance_or_mutate(offline):
    from app.repositories.sessions import create_session,get_session
    from test_oae_operations import OPENING
    world=world_case()
    sid=create_session(world,OPENING)["session_id"]
    before=get_session(sid,read_only=True)["world_state"]
    for mode in ("true","false"):
        response=offline.get(f"/api/sessions/{sid}/ui-information?all_information={mode}")
        assert response.status_code==200,response.text
        assert response.json()["revision"]==before.turn_index
        assert get_session(sid,read_only=True)["world_state"]==before


def test_evolution_workbench_uses_real_facts_and_manager_gate():
    from test_uwe_evolution import case,base,credit,society,mandate,advance,OPENING,CONFIG
    w,_=case(base(demand=0,background={"production":0},credit=credit(),
        society=society(cohorts=[{"id":"owners","initial":100}],social_mandates=[mandate(observers={"worker":0,"hero":0})])))
    org=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"]["hero"]="manager"
    s=advance(w,create_initial_world_state(w,OPENING))
    before=s.model_dump(mode="json")
    rows=project(w,s,include_evolution=True)["evolution"]
    assert any(g["id"]=="local:population" and {"label":"匿名聚合人口","value":"100"} in g["rows"] for g in rows)
    assert any(g["id"]=="local:credit" and {"label":"实际余额","value":"12"} in g["rows"] for g in rows)
    assert s.model_dump(mode="json")==before
    org["offices"]["manager"]["actions"]=["trade"]
    assert project(w,s,include_evolution=True)["evolution"]==[]
    assert project(w,s,all_information=True,include_evolution=True)["evolution"]
