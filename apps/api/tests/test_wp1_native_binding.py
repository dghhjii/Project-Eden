
"""WP1 selected JSE parameter port; only existing native/F8 consumers."""
import pytest
from app.services.native_intent import duration_minutes, split_duration
from app.services.jse_native_binding import reserved_input, resolve
from app.services.state_engine import create_initial_world_state
from test_structured_actions import semantic_world, NEUTRAL


@pytest.mark.parametrize("text,minutes", [("半小时",30),("两小时",120),
    ("一小时三十分钟",90),("45分钟",45),("零分钟",None),("一小时六十分钟",None)])
def test_exact_duration(text,minutes):
    assert duration_minutes(text)==minutes


def test_explicit_move_binding_is_unique_and_uses_existing_consumer(monkeypatch):
    from app.services import ui_actions
    from app.services.decision_router import native_action_binding_for_command
    world=semantic_world()
    state=create_initial_world_state(world,NEUTRAL)
    location=world.world_bible.locations[0]
    monkeypatch.setattr(ui_actions,"_known_locations",lambda *a:{location.id})
    monkeypatch.setattr(ui_actions,"_destinations",lambda *a:{location.id})
    monkeypatch.setattr(ui_actions,"local_turn",lambda *a:None)
    phrase="我准备前往「"+location.name+"」"
    before=state.model_dump_json()
    command=resolve(world,state,phrase)
    assert command==f"界面行动 {state.turn_index} 移动 {location.id}"
    binding=native_action_binding_for_command(world,state,phrase,command,scope=("ephemeral",))
    assert binding.target_entity_id==location.id
    assert dict(binding.normalized_parameters)["target_kind"]=="location"
    assert resolve(world,state,"我准备前往「不存在的地点」") is None
    assert reserved_input("我准备前往「不存在的地点」")
    assert state.model_dump_json()==before


def test_exact_reviewed_duration_reuses_rule_and_rejects_wrong_value():
    from app.services.native_intent import resolve_exact_reviewed_duration
    world=semantic_world()
    state=create_initial_world_state(world,NEUTRAL)
    scope=("ephemeral",)
    assert split_duration("休息十分钟")==("休息",10)
    assert resolve_exact_reviewed_duration(world,state,"休息十分钟",scope=scope)=="休息"
    assert resolve_exact_reviewed_duration(world,state,"休息十一分钟",scope=scope) is None


@pytest.mark.parametrize("operation,units,cash,period,withdraw",[
    ("转让",3,50,None,False),("增发",4,60,2,False),
    ("授予",3,0,None,False),("收益分配",0,20,None,False),
    ("转让",3,50,None,True),
])
def test_wp1_complete_financial_term_matches_one_visible_current_command(
        monkeypatch,operation,units,cash,period,withdraw):
    from app.services import jse_native_binding as binding
    from test_urs_rights import world_case
    world=world_case()
    state=create_initial_world_state(world,NEUTRAL)
    hero=next(c.name for c in world.world_bible.characters if c.id=="hero")
    mira=next(c.name for c in world.world_bible.characters if c.id=="mira")
    command=f"权益 {'撤回' if withdraw else '同意'} equity reviewed character:hero"
    term={"command":command,"pool":"equity","name":"测试权益","operation":operation,
          "principal":hero,"target":"测试标的","source":hero,"recipient":mira,
          "units":units,"cash":cash,"cash_unit":"元","quote_period":period,"withdraw":withdraw}
    visible={"actions":[{"command":command}],"terms":[term]}
    monkeypatch.setattr(binding,"_panel",lambda *a,**k:{"institution_targets":{"pools":[{"id":"equity","name":"测试权益"}]}})
    monkeypatch.setattr(binding,"_institution_panel",lambda *a,**k:visible)
    phrase=(f"以「{hero}」身份{'撤回' if withdraw else '确认'}「测试权益」的{operation}条款，"
            f"标的「测试标的」，转出方「{hero}」，接收方「{mira}」，份额{units}份，金额{cash}元")
    if period is not None:
        phrase+=f"，报价周期{period}"
    before=state.model_dump_json()
    assert binding.resolve_reviewed_term(world,state,phrase)==command
    assert binding.resolve_reviewed_term(world,state,phrase.replace(f"金额{cash}元",f"金额{cash+1}元")) is None
    assert binding.resolve_reviewed_term(world,state,phrase.replace(f"金额{cash}元",f"金额{cash}美元")) is None
    assert binding.resolve_reviewed_term(world,state,"不要"+phrase) is None
    if period is not None:
        assert binding.resolve_reviewed_term(world,state,phrase.replace(f"报价周期{period}","报价周期99")) is None
    visible["actions"].append({"command":"another"})
    visible["terms"].append({**term,"command":"another"})
    assert binding.resolve_reviewed_term(world,state,phrase) is None
    assert state.model_dump_json()==before
