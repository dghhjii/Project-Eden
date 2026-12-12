"""UI03/04 read-side and exact local actions; actual saved/ephemeral HTTP."""
from app.services.ui_actions import catalogue,local_turn
from app.services.state_engine import create_initial_world_state
from test_urs_rights import world_case
from test_local_npc_behavior import offline
import pytest


def test_read_only_and_stale_action():
    world=world_case()
    state=create_initial_world_state(world)
    before=state.model_dump(mode="json")
    data=catalogue(world,state)
    assert data["revision"]==state.turn_index
    turn,delta=local_turn(world,state,f"界面行动 {state.turn_index} 等待 35")
    assert delta.time_advance_minutes==35 and turn.chapter=="时间与移动"
    with pytest.raises(ValueError):
        local_turn(world,state,f"界面行动 {state.turn_index+1} 等待 35")
    with pytest.raises(ValueError):
        local_turn(world,state,f"界面行动 {state.turn_index} 等待 721")
    assert state.model_dump(mode="json")==before


def test_actual_ephemeral_wait(offline):
    world=world_case()
    state=create_initial_world_state(world)
    body={"world":world.model_dump(mode="json"),"world_state":state.model_dump(mode="json")}
    response=offline.post("/api/game/ui-actions",json=body)
    assert response.status_code==200,response.text
    result=offline.post("/api/game/turn",json={**body,"player_action":f"界面行动 {state.turn_index} 等待 35"})
    assert result.status_code==200,result.text
    after=result.json()["world_state"]
    assert after["turn_index"]==state.turn_index+1
    assert (after["day_index"]-state.day_index)*1440+after["minute_of_day"]-state.minute_of_day==35


def test_map_visibility_and_exact_move(offline):
    from app.schemas import WorldLocation
    world=world_case()
    current=world.world_bible.locations[0]
    current.connections=["ui-neighbor"]
    world.world_bible.locations.extend([WorldLocation(id="ui-neighbor",name="邻地",description="可到达"),
                                        WorldLocation(id="ui-hidden",name="隐秘地点",description="不应公开")])
    state=create_initial_world_state(world)
    before=state.model_dump(mode="json")
    known=catalogue(world,state)
    full=catalogue(world,state,all_information=True)
    assert "ui-hidden" not in {x["id"] for x in known["locations"]}
    assert next(x for x in full["locations"] if x["id"]=="ui-hidden")["move"] is None
    move=next(x["move"] for x in known["locations"] if x["id"]=="ui-neighbor")
    assert move
    body={"world":world.model_dump(mode="json"),"world_state":before}
    result=offline.post("/api/game/turn",json={**body,"player_action":move})
    assert result.status_code==200,result.text
    assert result.json()["world_state"]["current_location_id"]=="ui-neighbor"
    assert state.model_dump(mode="json")==before
    with pytest.raises(ValueError):
        local_turn(world,state,f"界面行动 {state.turn_index} 移动 ui-hidden")


@pytest.mark.parametrize("genre,root",[("现代企业",False),("古代朝堂",True),("修仙宗门",True),("校园学生会",False)])
def test_external_governance_is_playable_without_management(offline,genre,root):
    from test_urs_integration import governance_world
    from app.services import oae2_governance as gov
    from app.schemas import WorldState
    world,state=governance_world(genre,root)
    before=state.model_dump(mode="json")
    known=catalogue(world,state)
    full=catalogue(world,state,all_information=True)
    assert known["actions"]==full["actions"]
    commands={a["command"] for a in known["actions"]}
    assert "组织治理 罢免 guild worker" in commands
    assert "组织治理 罢免 guild mira" not in commands
    assert "组织 guild 召开会议" not in commands
    assert not any(f["organization"]=="guild" for f in known["forms"])
    assert state.model_dump(mode="json")==before
    result=offline.post("/api/game/turn",json={"world":world.model_dump(mode="json"),
        "world_state":before,"player_action":"组织治理 罢免 guild worker",
        "director_preference":"no_intervention"})
    assert result.status_code==200,result.text
    after=WorldState.model_validate(result.json()["world_state"])
    assert gov.records(after)[-1].motion.electorate=={"hero":1 if root else 100}
    from app.services.ui_information import project
    snapshot=project(world,after)
    motion=next(row for row in snapshot["organizations"] if "治理议案" in row["title"])
    assert any(row["label"]=="本人表决权重" for row in motion["rows"])
    assert not any(row["label"].startswith("表决 · ") for row in motion["rows"])
    # The same pending motion must not leave other new-motion commands
    # visible. Voting stays available; raw stale submission remains rejected.
    pending=catalogue(world,after,institutions=True,focus="organization:guild")
    commands={x["command"] for x in pending["actions"]}
    assert not any(x.startswith(("组织治理 罢免 guild ","组织治理 交接 guild ","组织治理 任命 guild ")) for x in commands)
    assert any(x.startswith("组织治理 表决 ") for x in commands)
    denied=offline.post("/api/game/turn",json={"world":world.model_dump(mode="json"),
        "world_state":after.model_dump(mode="json"),"player_action":"组织治理 罢免 guild worker",
        "director_preference":"no_intervention"})
    assert denied.status_code==409


def test_paged_rules_preserve_shortcut_limit_and_exact_selection(offline):
    from test_structured_actions import world_fixture,saved_fixture,saved_turn
    world=world_fixture()
    for i in range(24):
        world.world_bible.mechanics["actions"][f"ui{i:02d}"]={"label":f"审核行动{i:02d}","minutes":1}
    sid,before=saved_fixture(world)
    assert offline.get(f"/api/sessions/{sid}/action-options").json()["options"]==[]
    first=offline.get(f"/api/sessions/{sid}/action-options?page=0").json()
    second=offline.get(f"/api/sessions/{sid}/action-options?page=1").json()
    assert first["next_page"]==1 and len(first["options"])<=16
    assert len(second["options"])>0
    search=offline.get(f"/api/sessions/{sid}/action-options?page=0&q=ui23").json()
    assert len(search["options"])==1
    selected=search["options"][0]["selection"]
    assert selected["action_id"]=="ui23"
    assert offline.get(f"/api/sessions/{sid}").json()["world_state"]["turn_index"]==before["turn_index"]
    result=saved_turn(offline,sid,selected,request_id="ui-catalogue")
    assert result.status_code==200,result.text
    assert result.json()["world_state"]["turn_index"]==before["turn_index"]+1
    stale=saved_turn(offline,sid,selected,request_id="ui-stale")
    assert stale.status_code==409


def test_opportunity_workbench_uses_real_open_claim_and_saved_revision(offline,monkeypatch):
    from test_director_opportunities import prepare,configure,configure_api,LABEL
    from test_f6_exit_matrix import seed,ok
    from test_structured_actions import saved_options,choose,saved_turn
    from app.repositories.sessions import get_session
    world,initial,payload=prepare()
    configure(world,goal="g2")
    configure_api(monkeypatch,payload)
    sid=seed(world,initial)
    url=f"/api/sessions/{sid}/ui-actions?opportunities=true"
    assert ok(offline.get(url))["opportunities"]==[]
    observed=ok(offline.post(f"/api/sessions/{sid}/turns",json={"player_action":"观察","request_id":"ui-view"}))
    assert observed["execution_status"]=="read_only"
    assert ok(offline.get(url))["opportunities"]==[]
    opened=ok(offline.post(f"/api/sessions/{sid}/turns",json={
        "player_action":"与米拉共同推进当前剧情任务","request_id":"ui-open"}))
    before=get_session(sid)["world_state"]
    for mode in ("true","false"):
        panel=ok(offline.get(url+"&all_information="+mode))
        offer,=panel["opportunities"]
        assert panel["revision"]==opened["world_state"]["turn_index"]
        assert offer["status"]=="可领取" and offer["claim"]["label"]==LABEL
        assert offer["remaining_minutes"]==120
        assert "积分 +1" in offer["reward"]
    assert get_session(sid)["world_state"]==before
    option=choose(saved_options(offline,sid),"opportunity_slot")
    result=ok(saved_turn(offline,sid,option,"ui-claim"))
    offer,=ok(offline.get(url))["opportunities"]
    assert offer["status"]=="本人已领取" and offer["claim"] is None
    assert result["world_state"]["entity_attributes"]["character:hero"]["credit"]==1


def test_focused_governance_commands_keep_external_authority_and_readonly(offline):
    from test_urs_integration import governance_world
    from app.services.ui_actions import catalogue
    world,state=governance_world("现代企业",False)
    before=state.model_dump(mode="json")
    known=catalogue(world,state,institutions=True,focus="organization:guild",person="worker")
    full=catalogue(world,state,institutions=True,focus="organization:guild",person="worker",all_information=True)
    assert known["actions"]==full["actions"]
    assert any(x["id"]=="guild" for x in known["institution_targets"]["organizations"])
    assert "组织治理 罢免 guild worker" in {a["command"] for a in known["actions"]}
    assert not any(a["command"]=="组织 guild 会议" for a in known["actions"])
    assert catalogue(world,state,institutions=True,focus="organization:missing")["actions"]==[]
    assert state.model_dump(mode="json")==before


def test_signable_rights_terms_use_current_reviewed_terms_and_real_signatures(offline):
    from test_urs_rights import world_case,pool,ref
    from app.services.ui_actions import catalogue
    from app.services.state_engine import create_initial_world_state
    from app.services.urs_transactions import settle,parse_command
    from app.services.urs_rights import current_entries
    world=world_case()
    hero,mira,guild=ref("character","hero"),ref("character","mira"),ref("faction","guild")
    world.world_bible.entities=[pool("equity",guild,[(hero,40),(mira,60)],["ownership"],transfer_rule="consent",
        terms={"grant":{"operation":"grant","source":hero.model_dump(mode="json"),"recipient":mira.model_dump(mode="json"),"units":5,"npc_values":{"mira":100}}})]
    state=create_initial_world_state(world)
    before=state.model_dump(mode="json")
    panel=catalogue(world,state,institutions=True,focus="rights:equity")
    term,=panel["terms"]
    assert term["units"]==5 and term["cash"]==0 and term["required_count"]==2 and term["operation"]=="授予"
    assert term["command"]=="权益 同意 equity grant character:hero"
    assert "npc_values" not in str(term)
    assert state.model_dump(mode="json")==before
    probe=state.model_copy(update={"turn_index":state.turn_index+1},deep=True)
    signed,event=settle(world,probe,"hero",parse_command(term["command"]))
    assert event and current_entries(world,signed)["equity"][1].holders==current_entries(world,state)["equity"][1].holders
    pending=catalogue(world,signed,institutions=True,focus="rights:equity")
    withdrawal,=pending["terms"]
    assert withdrawal["withdraw"] and withdrawal["known_signatures"] and withdrawal["deadline_minute"] is not None
    probe=signed.model_copy(update={"turn_index":signed.turn_index+1},deep=True)
    after,_=settle(world,probe,"hero",parse_command(withdrawal["command"]))
    assert current_entries(world,after)["equity"][1].holders==current_entries(world,state)["equity"][1].holders


def test_f10_model_institution_suggestion_is_player_known_and_revalidated():
    import json
    from app.schemas import Choice,GameTurnRequest
    from app.services.director_system_context import player_known_institution_actions,confirmed_suggestions
    from app.services.prompt_builder import build_story_messages
    from test_urs_integration import governance_world
    world,state=governance_world()
    before=state.model_dump(mode="json")
    allowed="组织治理 罢免 guild worker"
    forbidden="组织治理 罢免 guild mira"
    rows=player_known_institution_actions(world,state)
    assert allowed in {r["command"] for r in rows}
    assert forbidden not in {r["command"] for r in rows}
    messages=build_story_messages(GameTurnRequest(world=world,world_state=state,player_action="我希望更换董事，先给我方案"))
    dynamic=json.loads(messages[2]["content"].split("\n",1)[1])
    assert dynamic["local_institution_action_candidates"]==rows
    assert "明确选择" in dynamic["local_institution_action_policy"]
    requested=[Choice(id="native-proposal-1",label=allowed),Choice(id="native-proposal-2",label=forbidden),
               Choice(id="native-proposal-3",label=allowed)]
    assert [c.label for c in confirmed_suggestions(world,state,state,requested)]==[allowed]
    assert confirmed_suggestions(world,state,state,[Choice(id="native-proposal-4",label="权益 同意 invented forged character:hero")])==[]
    assert state.model_dump(mode="json")==before

def test_f10_director_receives_actual_rights_terms_without_npc_utility():
    from app.services.director_system_context import player_known_institution_actions,confirmed_suggestions
    from app.schemas import Choice
    from test_urs_rights import world_case,pool,ref
    world=world_case()
    hero,mira,guild=ref("character","hero"),ref("character","mira"),ref("faction","guild")
    world.world_bible.entities=[pool("equity",guild,[(hero,40),(mira,60)],["ownership"],transfer_rule="consent",
        terms={"grant":{"operation":"grant","source":hero.model_dump(mode="json"),"recipient":mira.model_dump(mode="json"),"units":5,"npc_values":{"mira":100}}})]
    state=create_initial_world_state(world)
    before=state.model_dump(mode="json")
    command="权益 同意 equity grant character:hero"
    item=next(r for r in player_known_institution_actions(world,state) if r["command"]==command)
    term=item["rights_term"]
    assert term["operation"]=="授予" and term["units"]==5 and term["cash"]==0
    assert term["source"]==world.protagonist_name
    assert term["recipient"]==next(c.name for c in world.world_bible.characters if c.id=="mira")
    assert "npc_values" not in str(item)
    assert [c.label for c in confirmed_suggestions(world,state,state,[Choice(id="native-proposal-1",label=command)])]==[command]
    assert state.model_dump(mode="json")==before
