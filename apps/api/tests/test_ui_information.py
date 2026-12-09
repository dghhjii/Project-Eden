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
