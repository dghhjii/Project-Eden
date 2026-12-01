"""F3 O1/O2: actual source occurrences and protected structured claims."""
import pytest
from app.schemas import StateDelta, NPCScheduleEntry
from app.services.state_engine import create_initial_world_state
from test_state_engine import make_faction_world, make_opening
from test_plan_outcomes import settle, narrative
from test_post_event_outcomes import DRAFT


def fixture():
    world = make_faction_world()
    for character in world.world_bible.characters:
        character.daily_schedule = [NPCScheduleEntry(
            id=character.id+"-harbor", start_minute=480, end_minute=720,
            location_id="harbor", activity="值守")]
    world.world_bible.mechanics = {
        "version":1, "attributes":{"energy":{"label":"精力","kind":"integer",
        "default":40,"minimum":0,"maximum":100}},
        "actions":{"practice":{"label":"练习","costs":[
            {"attribute":"energy","op":"add","value":-5}],"minutes":15}}}
    return world,create_initial_world_state(world,make_opening())


def story(id="story", causes=(), known=()):
    return {"id":id,"summary":"发现线索","location_id":"harbor",
            "participant_character_ids":["lyra"],"known_by_character_ids":list(known),
            "caused_by_event_ids":list(causes)}


def interaction(id="talk", causes=()):
    return {"id":id,"actor_character_id":"lyra","target_character_id":"mira",
            "location_id":"harbor","summary":"交换线索","caused_by_event_ids":list(causes)}


def faction(source="opening-scene"):
    return {"id":"trade","faction_id":"archive-guild","target_faction_id":"harbor-union",
            "action_type":"diplomacy","actor_character_ids":["lyra"],"target_character_ids":["mira"],
            "summary":"交换资料","source_event_id":source,"resource_deltas":{"资金":-5},"relation_delta":2}


@pytest.mark.parametrize("kind",["interaction","faction","story","memory"])
@pytest.mark.parametrize("collision",["historical","cross_type","canonical","normalized","rule","cross_canonical","rule_canonical"])
def test_ambiguous_source_never_becomes_evidence(kind,collision):
    world,initial=fixture()
    payload={}
    if collision=="historical":
        key="opening-scene"
        payload["events"]=[{**story(key),"location_id":"ghost"}]
    elif collision=="cross_type":
        key="talk"
        payload["npc_interactions"]=[interaction(key)]
        payload["events"]=[{**story(key),"location_id":"ghost"}]
    elif collision=="canonical":
        key="turn-1-npc-interaction-talk"
        payload["npc_interactions"]=[interaction()]
        payload["events"]=[{**story(key),"location_id":"ghost"}]
    elif collision=="normalized":
        key="turn-1-npc-interaction-a-b"
        payload["npc_interactions"]=[interaction("a b"),{**interaction("a-b"),"location_id":"ghost"}]
    elif collision=="cross_canonical":
        key="turn-1-npc-interaction-talk"
        payload["npc_interactions"]=[interaction()]
        payload["events"]=[{**story("npc-interaction-talk"),"location_id":"ghost"}]
    else:
        key="turn-1-rule-practice"
        # Rule definition ID is not an alias; its canonical event ID is reserved.
        payload["rule_actions"]=[{"action_id":"practice","summary":"练习"}]
        payload["events"]=[{**story(key if collision=="rule" else "rule-practice"),"location_id":"ghost"}]
    if kind=="interaction":
        payload.setdefault("npc_interactions",[]).append(interaction("dependent",[key]))
    elif kind=="faction":
        payload["faction_actions"]=[faction(key)]
    elif kind=="story":
        payload.setdefault("events",[]).append(story("dependent",[key]))
    else:
        payload["npc_memories"]=[{"character_id":"lyra","content":"ambiguous-memory","source_event_id":key}]
    payload.setdefault("events",[]).append(story("independent"))
    delta,out=settle(world,initial,payload)
    assert any(e.id=="turn-1-independent" for e in out.state.events)
    if kind=="story":
        event=next(e for e in out.state.events if e.id=="turn-1-dependent")
        assert event.caused_by_event_ids==[]
    elif kind=="memory":
        assert not any(m.content=="ambiguous-memory" for m in out.state.npc_memories)
    else:
        assert not any(e.id in {"turn-1-npc-interaction-dependent","turn-1-faction-action-trade"} for e in out.state.events)
        if kind=="faction":
            assert out.state.faction_states==initial.faction_states
    assert narrative(world,initial,delta,out).speaker_name=="旁白"


def test_valid_historical_same_turn_and_rule_canonical_chain():
    world,initial=fixture()
    payload={"npc_interactions":[interaction(causes=["opening-scene"])],
        "faction_actions":[faction("talk")],
        "rule_actions":[{"action_id":"practice","summary":"练习"}],
        "events":[story("child",["trade","turn-1-rule-practice"]),story("next",["child"])],
        "npc_memories":[{"character_id":"lyra","content":"legal-memory","source_event_id":"next"}]}
    delta,out=settle(world,initial,payload)
    events={e.id:e for e in out.state.events}
    assert events["turn-1-faction-action-trade"].caused_by_event_ids==["turn-1-npc-interaction-talk"]
    assert events["turn-1-child"].caused_by_event_ids==["turn-1-faction-action-trade","turn-1-rule-practice"]
    assert events["turn-1-next"].caused_by_event_ids==["turn-1-child"]
    assert any(m.content=="legal-memory" for m in out.state.npc_memories)
    assert narrative(world,initial,delta,out)==DRAFT


@pytest.mark.parametrize("case",["valid","filtered_cause","filtered_known","partial_interaction",
    "changed_child","changed_parent","removed_parent","changed_role","changed_rule"])
def test_structured_claims_check_actual_final_event_and_sources(case):
    world,initial=fixture()
    payload={"events":[story("child",["opening-scene"],["lyra"])]}
    if case=="filtered_cause":
        payload["events"][0]["caused_by_event_ids"].append("absent")
    elif case=="filtered_known":
        payload["events"][0]["known_by_character_ids"].append("absent")
    elif case in {"partial_interaction","changed_role"}:
        payload={"npc_interactions":[interaction(causes=["opening-scene"]+(
            ["absent"] if case=="partial_interaction" else []))]}
    elif case=="changed_rule":
        payload={"rule_actions":[{"action_id":"practice","summary":"练习"}]}
    delta,out=settle(world,initial,payload)
    final=out.state.model_copy(deep=True)
    if case=="changed_child":
        next(e for e in final.events if e.id=="turn-1-child").caused_by_event_ids=[]
    elif case=="changed_parent":
        next(e for e in final.events if e.id=="opening-scene").summary="替换前因"
    elif case=="removed_parent":
        final.events=[e for e in final.events if e.id!="opening-scene"]
    elif case=="changed_role":
        next(e for e in final.events if e.event_type=="npc_interaction").actor_ref=None
    elif case=="changed_rule":
        next(e for e in final.events if e.event_type=="rule_action").known_by_character_ids=[]
    assert (narrative(world,initial,delta,out,final)==DRAFT)==(case=="valid")


@pytest.mark.parametrize("case,kind", [(case,kind) for case in ("valid","replaced","deleted")
    for kind in ("story","interaction","faction","rule","memory")] + [
        ("filtered_cause","story"),("filtered_known","story"),("filtered_cause","interaction")])
def test_source_claims_both_apis(tmp_path,monkeypatch,case,kind):
    from fastapi.testclient import TestClient
    from app import main as main_module
    from app.repositories.sessions import create_session,get_session
    from app.schemas import CacheMetrics
    from app.services.decision_router import ActionRoute
    monkeypatch.setenv("EDEN_DATABASE_PATH",str(tmp_path/"sources.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","false")
    world,initial=fixture()
    sid=create_session(world,make_opening())["session_id"]
    payload={"time_advance_minutes":0}
    if kind=="story":
        payload["events"]=[story("child",["opening-scene"])]
    elif kind=="interaction":
        payload["npc_interactions"]=[interaction(causes=["opening-scene"])]
    elif kind=="faction":
        payload["faction_actions"]=[faction()]
    elif kind=="rule":
        payload["rule_actions"]=[{"action_id":"practice","summary":"练习"}]
    else:
        payload["npc_memories"]=[{"character_id":"lyra","content":"historical-memory",
                                  "source_event_id":"opening-scene"}]
    if case=="filtered_cause":
        payload["events" if kind=="story" else "npc_interactions"][0]["caused_by_event_ids"].append("absent")
    elif case=="filtered_known":
        payload["events"][0]["known_by_character_ids"].append("absent")
    evidence_id="turn-1-rule-practice" if kind=="rule" else "opening-scene"
    async def route(request,*,runtime_metadata=None):
        return ActionRoute(mode="deepseek",reason="test")
    async def direct(request,*,runtime_metadata=None):
        return DRAFT,StateDelta.model_validate(payload),"mock",CacheMetrics(estimated_cost_usd=0.25)
    async def social(world,previous,state,turn_index,*,runtime_metadata=None, dispatcher=None):
        if case=="replaced":
            evidence=next(e for e in state.events if e.id==evidence_id)
            evidence.known_by_character_ids=[]
            evidence.sync_legacy_event_refs()
        if case=="deleted":
            state.events=[e for e in state.events if e.id!=evidence_id]
        return state,[]
    monkeypatch.setattr(main_module,"route_player_action",route)
    monkeypatch.setattr(main_module,"direct_story_turn",direct)
    monkeypatch.setattr(main_module,"run_jev_social_simulation",social)
    client=TestClient(main_module.app,raise_server_exceptions=False)
    ephemeral=client.post("/api/game/turn",json={"world":world.model_dump(mode="json"),
        "world_state":initial.model_dump(mode="json"),"history":[],"player_action":"核验"})
    saved=client.post(f"/api/sessions/{sid}/turns",json={"player_action":"核验","request_id":"source-claim"})
    for response in (ephemeral,saved):
        assert response.status_code==200,response.text
        data=response.json()
        assert (data["turn"]["chapter"]==DRAFT.chapter)==(case=="valid")
        if kind!="rule" and kind!="memory":
            event_id={"story":"turn-1-child","interaction":"turn-1-npc-interaction-talk",
                      "faction":"turn-1-faction-action-trade"}[kind]
            assert any(e["id"]==event_id for e in data["world_state"]["events"])
        if kind=="rule":
            assert data["world_state"]["entity_attributes"]["character:lyra"]["energy"]==35
        if kind=="faction":
            assert next(f for f in data["world_state"]["faction_states"]
                        if f["faction_id"]=="archive-guild")["resource_levels"]["资金"]==45
        assert data["world_state"]["model_usage_total_calls"]==1
    assert get_session(sid)["world_state"].model_dump(mode="json")==saved.json()["world_state"]
    assert client.post(f"/api/sessions/{sid}/turns",json={"player_action":"核验","request_id":"source-claim"}).status_code==409

@pytest.mark.parametrize("rule_present",[False,True])
def test_rule_definition_id_is_not_an_event_alias_and_historical_canonical_is_reserved(rule_present):
    from app.schemas import WorldEventRecord
    world,initial=fixture()
    canonical="turn-1-rule-practice"
    initial.events.append(WorldEventRecord(
        id=canonical,turn_index=0,summary="旧事件",participant_character_ids=["lyra"],
        known_by_character_ids=["lyra"]))
    payload={"events":[story("child",[canonical]),story("practice"),story("next",["practice"])]}
    if rule_present:
        payload["rule_actions"]=[{"action_id":"practice","summary":"练习"}]
    delta,out=settle(world,initial,payload)
    events={e.id:e for e in out.state.events}
    assert events["turn-1-child"].caused_by_event_ids==([] if rule_present else [canonical])
    assert events["turn-1-next"].caused_by_event_ids==["turn-1-practice"]
    assert out.state.entity_attributes==initial.entity_attributes
    assert (narrative(world,initial,delta,out)==DRAFT)==(not rule_present)


def test_turn_wide_faction_limit_survives_bounded_event_retention():
    from app.schemas import CharacterProfile,FactionActionProposal
    from test_plan_outcomes import social_batch
    from app.services.state_transition import StateTransitionService
    world,initial=fixture()
    # A normal 30-minute advance crosses 216 distinct schedule boundaries.
    # No oversized input WorldState or invalid proposal is needed.
    for index in range(9):
        character_id=f"worker-{index}"
        world.world_bible.characters.append(CharacterProfile(
            id=character_id,name=f"雇员{index}",simulation_tier="background",
            daily_schedule=[NPCScheduleEntry(id=f"shift-{i}",start_minute=481+i,
                end_minute=482+i,location_id="harbor",activity=f"工作{i}") for i in range(24)]))
    delta=StateDelta.model_validate({"time_advance_minutes":30,"faction_actions":[faction()]})
    outcome=StateTransitionService.apply_with_outcome(world,initial,delta,1)
    assert outcome.status=="accepted"
    primary=outcome.state
    assert len(primary.events)==200
    assert next(f for f in primary.faction_states if f.faction_id=="archive-guild").resource_levels["资金"]==45
    evidence=next(e.id for e in reversed(primary.events) if e.event_type=="npc_schedule"
                  and "lyra" in e.known_by_character_ids)
    repeated=FactionActionProposal.model_validate({**faction(evidence),"id":"background-repeat"})
    final,warnings=StateTransitionService.apply_social_proposal(
        world,primary,social_batch(primary,faction_actions=(repeated,)))
    assert next(f for f in final.faction_states if f.faction_id=="archive-guild").resource_levels["资金"]==45
    assert not any(e.id=="turn-1-faction-action-background-repeat" for e in final.events)
    assert any("每回合最多" in w for w in warnings)
    assert any(e.id=="turn-1-faction-action-trade" for e in primary.events)
