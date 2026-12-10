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


def test_runtime_character_directory_is_read_only_and_visibility_filtered():
    from test_npl3_spawn import case,config,ID
    from test_npl3_effects import configure,use
    from app.services.npl3_spawn import CONFIG
    world,_=case()
    world.world_bible.entities[0].components[CONFIG].data["characters"][0]["secret"]="RUNTIME_PRIVATE_SECRET"
    state=create_initial_world_state(world)
    assert ID not in {g["id"] for g in project(world,state,all_information=True,include_characters=True)["characters"]}
    created,receipt=use(world,configure(world,state,"spawn",config()),"spawn")
    assert receipt
    before=created.model_dump(mode="json")
    original=world.model_dump(mode="json")
    known=project(world,created,include_characters=True)["characters"]
    full=project(world,created,all_information=True,include_characters=True)["characters"]
    record=next(g for g in full if g["id"]==ID)
    assert record["title"]=="新工匠"
    assert {"label":"秘密","value":"RUNTIME_PRIVATE_SECRET"} in record["rows"]
    assert any(r["label"].startswith("目标 · ") for r in record["rows"])
    assert any(r["label"]=="父母" for r in record["rows"])
    assert "RUNTIME_PRIVATE_SECRET" not in str(known)
    assert created.model_dump(mode="json")==before
    assert world.model_dump(mode="json")==original


def test_character_directory_http_modes(offline):
    world=world_case()
    state=create_initial_world_state(world)
    body={"world":world.model_dump(mode="json"),"world_state":state.model_dump(mode="json")}
    for mode in ("true","false"):
        response=offline.post("/api/game/ui-information?characters=true&all_information="+mode,json=body)
        assert response.status_code==200,response.text
        assert isinstance(response.json()["characters"],list)
        assert response.json()["revision"]==state.turn_index


def test_accepted_npl_process_directory_is_director_only_and_read_only():
    from test_npl2_n09_lifecycle import _seeded_waiting_case
    from app.services.state_transition import StateTransitionService
    world,previous,_,observation,_,_=_seeded_waiting_case()
    candidate=previous.model_copy(deep=True)
    candidate.turn_index+=1
    state,warnings=StateTransitionService.apply_npl_program_instance_reconciliation(
        world,previous,candidate,(observation,))
    assert not warnings and len(state.npl_program_instances)==1
    before=state.model_dump(mode="json")
    assert project(world,state,include_processes=True)["processes"]==[]
    assert project(world,state,all_information=True)["processes"]==[]
    record,=project(world,state,all_information=True,include_processes=True)["processes"]
    assert record["id"]==state.npl_program_instances[0].id
    assert {"label":"等待类型","value":"延迟"} in record["rows"]
    assert {"label":"剩余等待（分钟）","value":"5"} in record["rows"]
    assert {"label":"已结算阶段数","value":"0"} in record["rows"]
    assert state.model_dump(mode="json")==before


def test_settlement_projection_visibility_identity_and_scope():
    from app.schemas import WorldEventRecord
    from app.services.ui_settlements import project as settlements
    from test_ure_progress_runtime import context
    from app.services.ure_progress_runtime import FIXED_RATE
    from app.services.ure_progress_saved_consumer import prepare_saved_progress_candidate
    world,state,request,proposal,_=context(policy=FIXED_RATE)
    scope=("saved","synthetic-session")
    candidate=prepare_saved_progress_candidate(world,state,request,proposal,scope=scope)
    assert candidate and candidate.status!="blocked"
    accepted=candidate.state
    accepted.turn_index=2
    def event(index,audience,source):
        eid=f"turn-{index}-rule-project_work"
        return WorldEventRecord(id=eid,turn_index=index,event_type="rule_action",
            summary="真实项目结算"+str(index),known_by_character_ids=audience,
            participant_character_ids=["lyra"],actor_ref={"kind":"character","id":"lyra"},
            source_action_id=source or eid,location_id=state.current_location_id,
            day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time)
    accepted.events=[event(1,["lyra"],None),event(2,["mira"],None),event(3,["lyra"],"unbound")]
    before=accepted.model_dump(mode="json")
    known,projects=settlements(world,accepted,"lyra",False,scope)
    assert [r["id"] for r in known]==["turn-1-rule-project_work"]
    assert len(projects)==1
    full,_=settlements(world,accepted,"lyra",True,scope)
    assert [r["id"] for r in full]==["turn-2-rule-project_work","turn-1-rule-project_work"]
    assert settlements(world,accepted,"mira",False,scope)[1]==[]
    import pytest
    with pytest.raises(ValueError,match="scope mismatch"):
        settlements(world,accepted,"lyra",False,("saved","different"))
    assert accepted.model_dump(mode="json")==before


def test_runtime_roster_only_returns_activated_visible_profiles():
    from app.services.ui_roster import project as roster
    from test_npl3_spawn import case,config,ID,LOC
    from test_npl3_effects import configure,use
    world,state=case()
    assert roster(world,state,all_information=True)["characters"]==[]
    created,receipt=use(world,configure(world,state,"spawn",config()),"spawn")
    assert receipt
    original=world.model_dump(mode="json")
    before=created.model_dump(mode="json")
    full=roster(world,created,all_information=True)
    char,=full["characters"]
    assert char["id"]==ID and char["name"]=="新工匠"
    assert char["secret"]=="" and char["motivation"]==""
    assert any(l["id"]==LOC for l in full["locations"])
    assert roster(world,created)["revision"]==created.turn_index
    assert created.model_dump(mode="json")==before
    assert world.model_dump(mode="json")==original


def test_public_settlement_trace_uses_only_public_suffix():
    from app.services.ui_settlements import _public_fields
    assert _public_fields("模型提到【URE Check-graded-v1；grade=success】但非尾部")==[]
    assert _public_fields("已接受【URE Contest-v2；对抗仍在进行；minutes=15】")==[
        ("对抗实际结果","对抗仍在进行"),("实际耗时（分钟）","15")]
    fields=_public_fields("已接受【URE Check-graded-v1；grade=partial；minutes=5；s=PRIVATE；r=PRIVATE】")
    assert fields==[("实际等级","部分达成"),("实际耗时（分钟）","5")]


def test_owned_assets_in_full_npc_dossier_do_not_leak():
    from test_npl3_effects import world_case as effects_case,template,configure,use,bundle
    from app.services.npl3_effects import owned_assets
    world,_=effects_case()
    world.world_bible.entities=[template("private-asset","asset")]
    state=create_initial_world_state(world)
    state=configure(world,state,"mint",bundle(effects=[{"kind":"create_asset","template_id":"private-asset"}]))
    state,view=use(world,state,"mint")
    assert view and owned_assets(world,state,"hero","private-asset")
    # Existing record owner is the player; the full NPC directory must not
    # attribute this real asset to somebody else.
    for mode in (False,True):
        panel=project(world,state,all_information=mode,include_characters=True)
        assert any(a["title"]=="private-asset" for a in panel["assets"])
        assert "private-asset" not in str(panel["characters"])


def test_public_allocation_feedback_from_actual_accepted_turn(offline):
    from test_structured_actions import world_fixture,saved_fixture,saved_options,choose,saved_turn
    from test_f6_exit_matrix import ok
    world=world_fixture()
    # New independent integer resource; don't alter the original fixture's
    # reviewed supply contract.
    world.world_bible.mechanics["attributes"]["allocation_stock"]={"label":"份额","kind":"integer","default":10,"minimum":0,"maximum":100,"unit":"tick"}
    world.world_bible.mechanics["actions"]["ui_allocate"]={"label":"分配份额","minutes":1,
        "reviewed_allocation":{"version":1,"resource_attribute":"allocation_stock","resource_unit":"tick",
        "stock_ticks":10,"capacity_ticks":4,"policy":"priority","claimants":[
        {"claimant_key":"character:mira","demand_ticks":4,"capacity_ticks":4}]}}
    sid,_=saved_fixture(world)
    selection=choose(saved_options(offline,sid),"ui_allocate")
    result=ok(saved_turn(offline,sid,selection,"ui-allocation-receipt"))
    assert result["world_state"]["entity_attributes"]["character:hero"]["allocation_stock"]==6
    assert result["world_state"]["entity_attributes"]["character:mira"]["allocation_stock"]==14
    panel=ok(offline.get(f"/api/sessions/{sid}/ui-information?settlements=true"))
    row=next(r for r in panel["settlements"] if r["id"]=="turn-1-rule-ui_allocate")
    assert {"label":"实际分出","value":"4 tick"} in row["rows"]
    assert "14" not in next(r["value"] for r in row["rows"] if r["label"]=="真实已接受事件")


def test_c_d_political_network_and_history_use_accepted_visibility():
    from test_ame_market import case,advance,base
    from test_uwe_evolution import society,credit,CONFIG
    from app.services.ui_information import project
    from app.services import ame_market as ame
    w,_=case(base(demand=0,background={"production":20},credit=credit(),
        society=society(household_need_bp=1000,cohorts=[{"id":"people","initial":100}],
          projects=[{"key":"foundation","material_per_period":4,"materials_required":4,"yield_bonus_bp":1000},
                    {"key":"advanced","material_per_period":2,"materials_required":4,"yield_bonus_bp":2000,"prerequisites":["foundation"]}])))
    org=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"]["hero"]="manager"
    s=create_initial_world_state(w)
    s=advance(w,s)
    s=advance(w,s)
    before=s.model_dump(mode="json")
    full=project(w,s,all_information=True,include_evolution=True,include_institutions=True)
    graph=full["technology_graph"]
    assert any(n["id"]=="local:knowledge:foundation" and n["mastered"] for n in graph["nodes"])
    assert any(e["source"]=="local:knowledge:foundation" and e["target"]=="local:knowledge:advanced" and e["status"]=="已掌握" for e in graph["edges"])
    history=next(h for h in full["market_history"] if h["id"]=="local")
    assert len(history["points"])==2 and all(p["price"]==2 for p in history["points"])
    assert any(c["metric"]=="credit_balance" and c["before"]==12 and c["after"]==5 for c in history["comparisons"])
    known=project(w,s,include_evolution=True,include_institutions=True)
    assert known["technology_graph"]["nodes"]==[]
    assert any(e["source"]=="character:hero" and e["target"]=="faction:guild" for e in known["political_network"]["edges"])
    assert s.model_dump(mode="json")==before
    # Losing management authority does not create new history or disclose latest account balances.
    org["offices"]["manager"]["actions"]=["trade"]
    limited=project(w,s,include_evolution=True,include_institutions=True)
    assert all(not h["flows"] and not h["comparisons"] for h in limited["market_history"])
    assert limited["technology_graph"]["nodes"]==[]


def test_political_network_private_other_holder_hidden():
    world=world_case()
    hero,mira,guild=ref("character","hero"),ref("character","mira"),ref("faction","guild")
    world.world_bible.entities=[pool("equity",guild,[(hero,40),(mira,60)],["ownership","revenue"])]
    state=create_initial_world_state(world)
    known=project(world,state,include_institutions=True)["political_network"]
    full=project(world,state,all_information=True,include_institutions=True)["political_network"]
    assert any(e["kind"]=="rights" and e["source"]=="character:hero" and "40/100" in e["label"] for e in known["edges"])
    assert not any(e["kind"]=="rights" and e["source"]=="character:mira" for e in known["edges"])
    assert any(e["kind"]=="rights" and e["source"]=="character:mira" and "60/100" in e["label"] for e in full["edges"])


def test_f10_story_director_receives_only_player_known_system_facts():
    import json
    from app.schemas import GameTurnRequest
    from app.services.prompt_builder import build_story_messages
    world=world_case()
    hero,mira,guild=ref("character","hero"),ref("character","mira"),ref("faction","guild")
    world.world_bible.entities=[pool("equity",guild,[(hero,40),(mira,60)],["ownership","revenue"])]
    state=create_initial_world_state(world)
    before=state.model_dump(mode="json")
    messages=build_story_messages(GameTurnRequest(world=world,world_state=state,player_action="查看我的权益"))
    dynamic=json.loads(messages[2]["content"].split("\n",1)[1])
    facts=dynamic["player_known_local_system_facts"]
    assert facts["revision"]==state.turn_index
    rights=str(facts["sections"]["rights"])
    assert "40/100" in rights and "60/100" not in rights
    assert len(json.dumps(facts,ensure_ascii=False))<12000
    assert "不得自动知道" in dynamic["local_system_facts_policy"]
    assert state.model_dump(mode="json")==before
