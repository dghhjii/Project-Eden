"""Bounded JEV -> DeepSeek clarification -> JEV; no live provider."""
import asyncio
import json

import pytest

from app.schemas import GameTurnRequest
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.semantic_repair import route_with_semantic_repair
from app.services.turn_coordinator import _route_usage
from test_source_claim_integrity import fixture
from test_task_routing import choice


def _reply(text):
    return {"choices": [{"message": {"content": text}}], "usage": {
        "prompt_tokens": 20, "completion_tokens": 5}}


@pytest.mark.parametrize("mode,expected", [
    ("first", (1, 0, "local")),
    ("repair", (2, 1, "local")),
    ("unresolved", (2, 1, "deepseek")),
    ("invalid", (1, 1, "deepseek")),
    ("timeout", (1, 1, "deepseek")),
])
def test_bounded_route(mode, expected, monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world, state = fixture()
    request = GameTurnRequest(world=world, world_state=state, player_action="我想练习")
    before = request.model_dump_json()
    jev = MockJevClient([choice()] if mode == "first" else [
        choice("deepseek", .99), choice("deepseek" if mode == "unresolved" else "local_0", .99)])
    primary = MockDeepSeekClient([TimeoutError("fixture")] if mode == "timeout"
        else [_reply("无法明确" if mode == "invalid" else "玩家明确希望进行练习")])
    route = asyncio.run(route_with_semantic_repair(request, jev_client=jev, completion_client=primary))
    assert (len(jev.calls), len(primary.calls), route.mode) == expected
    assert request.model_dump_json() == before
    assert len(_route_usage(route)) == expected[0] + expected[1]
    if mode == "first":
        assert route.action_id == "practice" and not route.semantic_unresolved
    else:
        assert route.semantic_unresolved == (mode != "repair")
        if len(jev.calls) == 2:
            payload = json.loads(jev.calls[1].state)
            assert payload["player_action"] == "我想练习"
            assert payload["clarified_player_action"] == "玩家明确希望进行练习"
            assert jev.calls[0].questions == jev.calls[1].questions
        if mode == "repair":
            assert route.action_id == "practice"
            assert [a[0] for a in _route_usage(route)] == ["jev", "primary", "jev"]


@pytest.mark.parametrize("text", ["我不想练习", "练习还是休息", "先练习然后和她谈谈"])
def test_repair_never_widens_protected_original_intent(text, monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world, state = fixture()
    jev = MockJevClient([choice("deepseek", .99), choice("local_0", .99)])
    primary = MockDeepSeekClient([_reply("玩家明确希望进行练习")])
    route = asyncio.run(route_with_semantic_repair(
        GameTurnRequest(world=world, world_state=state, player_action=text),
        jev_client=jev, completion_client=primary))
    assert route.mode == "deepseek" and not route.action_id
    assert route.semantic_unresolved
    assert len(jev.calls) == 2 and len(primary.calls) == 1
    assert all(not any(k.startswith("local_") for k in c.questions["route"]["criteria"])
               for c in jev.calls)


def test_unsupported_does_not_call_deepseek(monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world, state = fixture()
    jev = MockJevClient([choice("none", .99)])
    primary = MockDeepSeekClient([])
    route = asyncio.run(route_with_semantic_repair(
        GameTurnRequest(world=world, world_state=state, player_action="练习还是休息"),
        jev_client=jev, completion_client=primary))
    assert route.semantic_unresolved and not route.action_id
    assert len(jev.calls) == 1 and not primary.calls


def test_narrative_only_is_explicit_jev_decision(monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world, state = fixture()
    jev = MockJevClient([choice("narrative", .99)])
    primary = MockDeepSeekClient([])
    route = asyncio.run(route_with_semantic_repair(
        GameTurnRequest(world=world, world_state=state, player_action="回顾一下已经发生的事情"),
        jev_client=jev, completion_client=primary))
    assert route.semantic_narrative_only and not route.semantic_unresolved
    assert len(jev.calls) == 1 and not primary.calls



@pytest.mark.parametrize("answer,reason", [
    ({}, "wrong_type"),
    ({"type":"choice","choice":"missing","confidence":.99}, "unknown_choice"),
    ({"type":"choice","choice":"a","confidence":True}, "invalid_confidence"),
    ({"type":"choice","choice":"a","confidence":.99,"amount":100}, "unexpected_fields"),
    ({"type":"choice","choice":"a","confidence":.99,"probabilities":{"a":.55,"b":.45}}, "low_confidence"),
    ({"type":"choice","choice":"a","confidence":.99,"probabilities":{"a":.5,"b":.5}}, "inconsistent_choice"),
    ({"type":"choice","choice":"a","confidence":.99,"probabilities":{"a":.9,"b":.1}}, "valid"),
])
def test_strict_diagnostics(answer,reason):
    from app.services.decision_router import semantic_answer_diagnostic
    selected, confidence, code = semantic_answer_diagnostic(answer, {"a":"A","b":"B"})
    assert code == reason
    assert (selected is not None and confidence >= .75) == (reason == "valid")


def test_deepseek_repair_limit_and_rejected_usage(monkeypatch):
    from app.services.semantic_repair import SEMANTIC_REPAIR_MAX_TOKENS
    from app.services.completion_port import CompletionResponseError, parse_completion_response
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","false")
    world,state=fixture()
    req=GameTurnRequest(world=world,world_state=state,player_action="我想练习")
    truncated={"choices":[{"finish_reason":"length","message":{"content":"不完整"}}],
               "usage":{"prompt_tokens":50,"completion_tokens":256}}
    with pytest.raises(CompletionResponseError) as error:
        parse_completion_response(truncated,"mock")
    assert error.value.code=="length"
    primary=MockDeepSeekClient([truncated])
    jev=MockJevClient([choice("deepseek",.99)])
    route=asyncio.run(route_with_semantic_repair(req,jev_client=jev,completion_client=primary))
    assert route.semantic_unresolved and not route.action_id
    assert len(jev.calls)==len(primary.calls)==1
    assert primary.calls[0].max_tokens==SEMANTIC_REPAIR_MAX_TOKENS==4096
    assert _route_usage(route)[1][2]["completion_tokens"]==256


@pytest.mark.parametrize("text,expected", [
    ("我希望下属未来都能主动贡献",True),
    ("我希望有人送我一把钥匙",True),
    ("我想了解延长工时会有什么影响",True),
    ("我希望登记长期学习目标",False),
    ("我想练习",False),
    ("我决定执行工作",False),
])
def test_nonexecution_veto(text,expected):
    from app.services.decision_router import explicit_nonexecution_intent
    assert explicit_nonexecution_intent(text)==expected
