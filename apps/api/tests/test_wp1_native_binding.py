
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
