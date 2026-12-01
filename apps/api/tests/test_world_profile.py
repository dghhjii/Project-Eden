"""F5-A: derived profile, optional mechanics and real compiler/runtime consumers."""
import json
from functools import partial

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.compat.legacy_entities import build_legacy_entity_catalog
from app.repositories.sessions import create_session, get_session
from app.schemas import GameTurnRequest, StateDelta, WorldBible, WorldDefinition
from app.services import llm_client, world_compiler
from app.services.decision_router import route_player_action
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.prompt_builder import build_story_messages
from app.services.social_transition import run_jev_social_simulation
from app.services.state_transition import StateTransitionService
from app.services.story_director import direct_story_turn
from app.services.task_routing import classify_player_task
from app.services.world_profile import resolve_world_profile
from test_completion_port import envelope, story_payload
from test_source_claim_integrity import fixture
from test_state_engine import make_opening
from test_world_bible import make_legacy_world


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "profile.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    for prefix in ("EDEN_PRIMARY", "EDEN_JEV"):
        for suffix in ("_INPUT_USD_PER_MILLION", "_OUTPUT_USD_PER_MILLION",
                       "_CACHED_INPUT_USD_PER_MILLION"):
            monkeypatch.setenv(prefix + suffix, "")
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)


@pytest.mark.parametrize("mode", ["disabled", "attributes_only", "enabled", "time_only", "invalid"])
def test_profile_is_detached_derived_and_never_invents_mechanics(mode):
    world, _ = fixture()
    bible = world.world_bible
    bible.genre, bible.era, bible.tone = "  任意混合题材  ", "", ""
    if mode == "disabled":
        bible.mechanics = {}
    elif mode == "attributes_only":
        bible.mechanics.pop("actions")
    elif mode == "time_only":
        bible.mechanics = {"actions": {"wait": {"label": "等待", "minutes": 10}}}
    elif mode == "invalid":
        bible.mechanics["actions"]["practice"]["costs"][0]["attribute"] = "undefined"
    before = world.model_dump_json()
    profile = resolve_world_profile(bible)
    assert profile.profile_version == 1
    assert profile.genre == "任意混合题材" and profile.era == "未明确"
    assert profile.tone == "待由故事确定"
    assert profile.mechanics_mode == ("enabled" if mode == "time_only" else mode)
    assert profile.rule_version == (None if mode == "invalid" else 1)
    assert profile.model_dump(mode="json")["mechanics_mode"] == profile.mechanics_mode
    assert world.model_dump_json() == before
    if profile.rule_package is not None:
        profile.rule_package.actions.clear()
        profile.rule_package.attributes.clear()
    assert world.model_dump_json() == before  # detached nested model, no competing authority
    assert "profile" not in world.model_dump(mode="json")["world_bible"]


def test_legacy_missing_bible_profile_and_no_genre_based_rule_injection():
    world = WorldDefinition.model_validate(make_legacy_world())
    for genre in ("高魔奇幻", "科幻", "现代", "校园恋爱", "混合"):
        world.world_bible.genre = genre
        profile = resolve_world_profile(world.world_bible)
        assert profile.genre == genre and profile.mechanics_mode == "disabled"
        assert not profile.rule_package.actions and not profile.rule_package.attributes
        assert world.world_bible.mechanics == {}
    assert world.world_bible.characters == []


@pytest.mark.parametrize("genre,attribute,action", [
    ("奇幻", "魔力", "练习法术"), ("科幻", "能源", "调试系统"),
    ("现代", "精力", "练习技能"), ("校园", "时间精力", "复习功课"),
    ("混合", "行动资源", "训练"),
])
def test_compiled_profile_drives_real_runtime_and_same_rule_semantics(monkeypatch, genre, attribute, action):
    world, _ = fixture()
    world.world_bible.genre = genre
    world.world_bible.era = "自定义时代"
    world.world_bible.mechanics["attributes"]["energy"]["label"] = attribute
    world.world_bible.mechanics["actions"]["practice"]["label"] = action
    compile_mock = MockDeepSeekClient([envelope(world.model_dump_json())])
    monkeypatch.setattr(world_compiler, "OpenAICompatibleClient", lambda: compile_mock)
    client = TestClient(main_module.app)
    compiled = client.post("/api/worlds/compile", json={"prompt": "fixture", "source_text": ""})
    assert compiled.status_code == 200, compiled.text
    wire = compiled.json()
    assert wire["model"] == "mock-deepseek" and len(compile_mock.calls) == 1
    assert set(wire) == {"world", "model", "cache"}
    world = WorldDefinition.model_validate(wire["world"])
    assert set(wire["world"]["world_bible"]) == set(WorldBible.model_fields)
    profile = resolve_world_profile(world.world_bible)
    assert profile.genre == genre and profile.era == "自定义时代"
    assert profile.mechanics_mode == "enabled"
    assert profile.rule_package.attributes["energy"].label == attribute
    assert profile.rule_package.actions["practice"].label == action

    sid = create_session(world, make_opening())["session_id"]
    initial = get_session(sid)
    initial_world = initial["world"]
    assert resolve_world_profile(initial_world.world_bible).model_dump() == profile.model_dump()
    assert initial["world_state"].entity_attributes["character:lyra"]["energy"] == 40
    request = GameTurnRequest(world=initial_world, world_state=initial["world_state"], player_action=action)
    route = classify_player_task(request)
    assert route.route == "local" and route.candidate.action_id == "practice"
    dynamic = json.loads(build_story_messages(request)[2]["content"].split("\n", 1)[1])
    assert dynamic["available_rule_actions"] == [
        {"action_id": "practice", "label": action, "requires_target": False,
         "same_location": False, "minutes": 15}
    ]
    catalog = build_legacy_entity_catalog(initial_world)
    definition = next(item for item in catalog.definitions if item.ref.storage_key == "character:lyra")
    assert definition.attribute_schema["energy"].label == attribute

    jev = MockJevClient(configured=False)
    primary = MockDeepSeekClient([envelope(story_payload())])
    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=jev))
    monkeypatch.setattr(main_module, "direct_story_turn", partial(direct_story_turn, completion_client=primary))
    monkeypatch.setattr(main_module, "run_jev_social_simulation", partial(run_jev_social_simulation, jev_client=jev))
    saved = client.post(f"/api/sessions/{sid}/turns", json={"player_action": action, "request_id": "profile"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["model"] == "local-rule-engine" and not primary.calls and not jev.calls
    ephemeral = client.post("/api/game/turn", json={
        "world": initial_world.model_dump(mode="json"),
        "world_state": initial["world_state"].model_dump(mode="json"),
        "player_action": action,
    })
    assert ephemeral.status_code == 200, ephemeral.text
    assert len(primary.calls) == 1 and not jev.calls
    for result in (saved.json(), ephemeral.json()):
        state = result["world_state"]
        assert state["entity_attributes"]["character:lyra"]["energy"] == 35
        assert any(e["id"] == "turn-1-rule-practice" for e in state["events"])
    assert get_session(sid)["world_state"].model_dump(mode="json") == saved.json()["world_state"]


@pytest.mark.parametrize("mode", ["empty", "attributes_only", "invalid", "legacy_invalid", "fallback", "bad_model"])
def test_unavailable_actions_remain_unavailable_through_compile_and_transition(monkeypatch, mode):
    world, _ = fixture()
    world.world_bible.genre = "校园恋爱"
    if mode == "empty":
        world.world_bible.mechanics = {}
    elif mode == "attributes_only":
        world.world_bible.mechanics.pop("actions")
    elif mode in {"invalid", "legacy_invalid"}:
        world.world_bible.mechanics["actions"]["practice"]["costs"][0]["attribute"] = "undefined"
    mock = MockDeepSeekClient(
        [envelope("{invalid}") if mode == "bad_model" else envelope(world.model_dump_json())],
        configured=mode != "fallback",
    )
    monkeypatch.setattr(world_compiler, "OpenAICompatibleClient", lambda: mock)
    if mode != "legacy_invalid":
        response = TestClient(main_module.app).post("/api/worlds/compile", json={"prompt": "无数值机制的世界"})
        assert response.status_code == 200
        world = WorldDefinition.model_validate(response.json()["world"])
        assert len(mock.calls) == int(mode != "fallback")
        assert response.json()["model"] == ("local-fallback" if mode in {"fallback", "bad_model"} else "mock-deepseek")
        if mode == "invalid":
            assert world.world_bible.mechanics == {}
            assert any("通用行动规则" in note for note in world.world_bible.unresolved_questions)
    profile = resolve_world_profile(world.world_bible)
    assert profile.mechanics_mode == (
        "attributes_only" if mode == "attributes_only" else "invalid" if mode == "legacy_invalid" else "disabled"
    )
    sid = create_session(world, make_opening())["session_id"]
    initial = get_session(sid)
    state = initial["world_state"]
    before = state.model_dump_json()
    request = GameTurnRequest(world=initial["world"], world_state=state, player_action="练习")
    assert classify_player_task(request).route == "deepseek"
    dynamic = json.loads(build_story_messages(request)[2]["content"].split("\n", 1)[1])
    assert dynamic["available_rule_actions"] == []
    outcome = StateTransitionService.apply_with_outcome(
        initial["world"], state,
        StateDelta(time_advance_minutes=0, rule_actions=[{"action_id": "practice", "summary": "未获授权"}]),
        state.turn_index + 1,
    )
    assert outcome.status == "accepted"
    assert not any(event.event_type == "rule_action" for event in outcome.state.events)
    assert outcome.state.entity_attributes == state.entity_attributes
    assert state.model_dump_json() == before
    if mode == "attributes_only":
        assert state.entity_attributes["character:lyra"]["energy"] == 40
    else:
        assert not state.entity_attributes.get("character:lyra", {})
