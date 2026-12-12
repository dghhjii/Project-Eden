
"""WP1 actual saved/ephemeral confirmation, binding and read-only regressions."""
import pytest
from app import main as api
from app.repositories.sessions import get_session
from app.services.mock_jev_client import MockJevClient
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.semantic_repair import route_with_semantic_repair
from test_structured_actions import (
    semantic_world, world_fixture, saved_fixture, saved_turn, ephemeral_turn,
    offline, ok, configure_api, NEUTRAL, RULE,
)


def test_wp1_saved_low_confidence_confirmation_reaches_real_f3(offline,monkeypatch):
    world=semantic_world()
    sid,before=saved_fixture(world)
    other,_=saved_fixture(world)
    fake,calls=configure_api(monkeypatch,{"time_advance_minutes":0})
    jev=MockJevClient([{"answers":{"route":{"type":"choice","choice":"local_1","confidence":.7}},
        "usage":{"input_tokens":12,"output_tokens":2}}])
    primary=MockDeepSeekClient([])
    async def route(request,*,runtime_metadata=None):
        return await route_with_semantic_repair(request,runtime_metadata=runtime_metadata,
            jev_client=jev,completion_client=primary)
    monkeypatch.setattr(api,"_route_runtime_player",route)
    preview=ok(offline.post(f"/api/sessions/{sid}/turns",json={
        "player_action":"我想歇一会儿","request_id":"wp1-confirm-preview"}))
    assert preview["disposition"]=="confirm"
    assert preview["execution_status"]=="read_only"
    assert preview["world_state"]==before
    assert get_session(sid)["turn_count"]==before["turn_index"]
    option=preview["confirmation_option"]
    assert option["selection"]["action_id"]=="rest"
    assert option["minutes"]==10
    assert len(jev.calls)==1 and not primary.calls and not fake.calls
    assert saved_turn(offline,other,option["selection"],"cross-save").status_code==409
    result=ok(saved_turn(offline,sid,option["selection"],"wp1-confirm-accepted"))
    assert result["world_state"]["turn_index"]==before["turn_index"]+1
    assert result["world_state"]["entity_attributes"]["character:hero"]["supply"]==3
    assert result["world_state"]["minute_of_day"]==before["minute_of_day"]+10
    assert any(e["id"]=="turn-1-rule-rest" for e in result["world_state"]["events"])
    assert get_session(sid)["world_state"].model_dump(mode="json")==result["world_state"]
    assert saved_turn(offline,sid,option["selection"],"wp1-confirm-stale").status_code==409
    assert len(jev.calls)==1 and not primary.calls and not fake.calls


@pytest.mark.parametrize("saved",[False,True])
def test_wp1_exact_discovery_is_readonly_then_actual_confirm(offline,monkeypatch,saved):
    world=semantic_world()
    sid,before=saved_fixture(world)
    fake,calls=configure_api(monkeypatch,{"time_advance_minutes":0})
    body={"player_action":"查找行动：休息"}
    if saved:
        preview=ok(offline.post(f"/api/sessions/{sid}/turns",
            json={**body,"request_id":"wp1-find"}))
    else:
        preview=ok(offline.post("/api/game/turn",json={**body,
            "world":world.model_dump(mode="json"),"world_state":before}))
    assert preview["disposition"]=="confirm" and not preview["provider_attempted"]
    assert preview["world_state"]["turn_index"]==before["turn_index"]
    assert preview["world_state"]["entity_attributes"]==before["entity_attributes"]
    option=preview["confirmation_option"]["selection"]
    result=ok(saved_turn(offline,sid,option,"wp1-find-confirm") if saved
              else ephemeral_turn(offline,world,preview["world_state"],option))
    assert result["world_state"]["entity_attributes"]["character:hero"]["supply"]==3
    assert result["world_state"]["turn_index"]==before["turn_index"]+1
    assert not fake.calls


def test_wp1_unavailable_explicit_composition_remains_preview(offline,monkeypatch):
    world=semantic_world()
    sid,before=saved_fixture(world)
    fake,calls=configure_api(monkeypatch,{"time_advance_minutes":0})
    result=ok(offline.post(f"/api/sessions/{sid}/turns",json={
        "player_action":"组合方案：先「休息」，再「检查库存」","request_id":"wp1-plan"}))
    assert result["disposition"]=="preview" and not result["provider_attempted"]
    assert result["recipe_proposal"] is None
    assert result["world_state"]==before
    assert get_session(sid)["turn_count"]==before["turn_index"]
    assert not fake.calls and not calls


def test_wp1_coverage_is_actual_preflight_not_fabricated_acceptance():
    from app.services.urc_catalogue import player_entry_coverage
    from app.services.state_engine import create_initial_world_state
    world=world_fixture()
    state=create_initial_world_state(world,NEUTRAL)
    before=state.model_dump_json()
    result=player_entry_coverage(world,state,("ephemeral",))
    rows=[row for row in result["rows"] if row["kind"]=="configured_rule"]
    rule=next(row for row in rows if row["id"]==RULE)
    assert rule["consumer"]=="f2.rule_package_action_handler"
    assert rule["discoverable"] and rule["bound"] and rule["authorized_preflight"]
    assert all(row["executed"] is None and row["settled"] is None and row["persisted"] is None
               for row in result["rows"])
    assert state.model_dump_json()==before
    state.entity_attributes["character:hero"]["supply"]=0
    blocked=player_entry_coverage(world,state,("ephemeral",))
    row=next(row for row in blocked["rows"] if row["kind"]=="configured_rule" and row["id"]==RULE)
    assert row["configured"] and row["registered"] and not row["bound"]


@pytest.mark.parametrize("saved",[False,True])
def test_wp1_duration_exact_binding_executes_real_reviewed_rule(offline,monkeypatch,saved):
    world=semantic_world()
    sid,before=saved_fixture(world)
    fake,calls=configure_api(monkeypatch,{"time_advance_minutes":0})
    def submit(phrase,request_id):
        body={"player_action":phrase}
        if saved:
            return ok(offline.post(f"/api/sessions/{sid}/turns",json={
                **body,"request_id":request_id}))
        return ok(offline.post("/api/game/turn",json={**body,
            "world":world.model_dump(mode="json"),"world_state":before}))
    refused=submit("休息十一分钟","wp1-duration-reject")
    assert refused["execution_status"]=="read_only"
    assert refused["world_state"]["turn_index"]==before["turn_index"]
    assert refused["world_state"]["entity_attributes"]==before["entity_attributes"]
    accepted=submit("休息十分钟","wp1-duration-accept")
    assert accepted["execution_status"]=="accepted"
    assert accepted["world_state"]["turn_index"]==before["turn_index"]+1
    assert accepted["world_state"]["minute_of_day"]==before["minute_of_day"]+10
    assert accepted["world_state"]["entity_attributes"]["character:hero"]["supply"]==3
    assert not fake.calls
    if saved:
        assert get_session(sid)["world_state"].model_dump(mode="json")==accepted["world_state"]


def test_wp1_confirmation_single_use_expiration_and_identity(monkeypatch):
    from app.services import action_confirmation as offers
    from app.services.structured_actions import _action_options
    from app.services.state_engine import create_initial_world_state
    world=semantic_world()
    state=create_initial_world_state(world,NEUTRAL)
    scope=("ephemeral",)
    option=next(o for o in _action_options(world,state,scope,
        rule_keys={"rest"},catalogue=True,include_cohort_promotions=False)
        if o.selection.action_id=="rest")
    clock=[100.0]
    monkeypatch.setattr(offers,"monotonic",lambda:clock[0])
    issued=offers.issue(option,scope,"preview-1")
    assert issued.selection.option_id!=option.selection.option_id
    assert offers.resolve(world,state,issued.selection,("saved","other","generation"))==(True,None)
    forged=issued.selection.model_copy(update={"action_id":"inspect"})
    assert offers.resolve(world,state,forged,scope)==(True,None)
    recognized,route=offers.resolve(world,state,issued.selection,scope)
    assert recognized and route.binding.selection==option.selection
    assert offers.resolve(world,state,issued.selection,scope)==(False,None)
    expired=offers.issue(option,scope,"preview-2")
    clock[0]+=offers.TTL_SECONDS
    assert offers.resolve(world,state,expired.selection,scope)==(True,None)


@pytest.mark.parametrize("phrase,accepted",[
    ("执行「休息」",True),
    ("我要执行「休息」，时长十分钟",True),
    ("执行「休息」，时长十一分钟",False),
    ("执行「休息」，产出「补给」1piece",True),
    ("执行「休息」，产出「补给」2piece",False),
    ("执行「休息」，产出「补给」1yuan",False),
    ("执行「休息」，对象「不存在的人」",False),
    ("执行「休」",False),
    ("执行「休息」然后去打听",False),
])
def test_wp1_explicit_reviewed_parameter_preview_is_exact(phrase,accepted):
    from app.services.jse_discovery import discover
    from app.services.state_engine import create_initial_world_state
    world=semantic_world()
    world.world_bible.mechanics["attributes"]["supply"]["unit"]="piece"
    state=create_initial_world_state(world,NEUTRAL)
    before=state.model_dump_json()
    found=discover(world,state,phrase,scope=("ephemeral",))
    assert bool(found) is accepted
    if found:
        assert found[0].selection.action_id=="rest"
    assert state.model_dump_json()==before


@pytest.mark.parametrize("saved",[False,True])
def test_wp1_named_rights_query_and_malformed_wait_do_not_advance(offline,monkeypatch,saved):
    world=semantic_world()
    sid,before=saved_fixture(world)
    fake,calls=configure_api(monkeypatch,{"time_advance_minutes":0})
    for index,phrase in enumerate(("查看我的权益","等待零分钟","休息一百二十分钟")):
        body={"player_action":phrase}
        if saved:
            result=ok(offline.post(f"/api/sessions/{sid}/turns",json={
                **body,"request_id":f"wp1-readonly-{index}"}))
        else:
            result=ok(offline.post("/api/game/turn",json={**body,
                "world":world.model_dump(mode="json"),"world_state":before}))
        assert result["execution_status"]=="read_only"
        assert result["world_state"]["turn_index"]==before["turn_index"]
        assert result["world_state"]["entity_attributes"]==before["entity_attributes"]
    assert not fake.calls and not calls
    assert get_session(sid)["turn_count"]==before["turn_index"]


@pytest.mark.parametrize("phrase,reason",[
    ("执行「不存在的规则」","binding_rule_not_found"),
    ("执行「休息」，时长十一分钟","binding_invalid_argument"),
    ("执行「休息」，对象「未知目标」","binding_target_unavailable"),
    ("执行「休息」，产出「补给」2piece","binding_invalid_argument"),
])
def test_wp1_exact_discovery_diagnostics_are_not_execution(phrase,reason):
    from app.schemas import GameTurnRequest
    from app.services.jse_discovery import discover,diagnose_request
    from app.services.state_engine import create_initial_world_state
    world=semantic_world()
    world.world_bible.mechanics["attributes"]["supply"]["unit"]="piece"
    state=create_initial_world_state(world,NEUTRAL)
    before=state.model_dump_json()
    assert not discover(world,state,phrase,scope=("ephemeral",))
    assert diagnose_request(GameTurnRequest(world=world,world_state=state,player_action=phrase))[0]==reason
    assert state.model_dump_json()==before
