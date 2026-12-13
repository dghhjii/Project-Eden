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


def test_exact_task_routing_local_action_carries_reviewed_binding(monkeypatch):
    from app.services.decision_router import route_player_action

    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world, state = fixture()
    request = GameTurnRequest(world=world, world_state=state, player_action="练习")
    request._action_scope = ("ephemeral",)
    route = asyncio.run(route_player_action(request, jev_client=MockJevClient([])))
    assert route.mode == "local"
    assert route.action_id == "practice"
    assert route.binding is not None
    assert route.binding.source_entry == "natural_language"
    assert route.binding.capability_id == "practice"
    assert route.binding.consumer_id == "f2.rule_package_action_handler"
    assert route.binding.scope == ("ephemeral",)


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
        assert route.binding is not None and route.binding.source_entry == "natural_language"
        candidates = json.loads(jev.calls[0].state)["candidate_actions"]
        practice = next(row for row in candidates if row["id"] == "practice")
        assert practice["parameters"].startswith("fixed reviewed action")
        assert "conditions" in practice and "costs" in practice
        assert "success_effects" in practice and "failure_effects" in practice
    else:
        assert route.semantic_unresolved == (mode != "repair")
        if len(jev.calls) == 2:
            payload = json.loads(jev.calls[1].state)
            assert payload["player_action"] == "我想练习"
            assert payload["clarified_player_action"] == "玩家明确希望进行练习"
            assert jev.calls[0].questions == jev.calls[1].questions
        if mode == "repair":
            assert route.action_id == "practice"
            assert route.binding is not None and route.binding.source_entry == "natural_language"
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
    # Explicitly non-executable input never needs a paid paraphrase.
    assert len(jev.calls) == 1 and not primary.calls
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
    ("能不能练习",True),
    ("我可以执行练习吗",True),
    ("我不想练习",True),
    ("练习还是休息",True),
    ("先练习然后休息",True),
    ("如果我执行练习",True),
    ("我想明天练习",True),
])
def test_nonexecution_veto(text,expected):
    from app.services.decision_router import explicit_nonexecution_intent
    assert explicit_nonexecution_intent(text)==expected


@pytest.mark.parametrize("text,expected", [
    ("玩家要求立即练习", None),
    ("无法明确。", None),
    ("请确认您是否想练习", None),
    ("玩家想练习，对吗？", None),
    ("玩家想练习，对吗", None),
    ("我想练习。", None),
    ("玩家只查询报价，未授权交易", None),
])
def test_repair_statement_not_confirmation(text,expected):
    from app.services.semantic_repair import _wording
    assert _wording(text,"我想练习")==expected


@pytest.mark.parametrize("choice_name,confidence,repair_expected", [
    ("none",.60,False), ("none",.59,True),
    ("narrative",.49,True), ("narrative",.50,False), ("narrative",.70,False),
    ("local_0",.74,False), ("local_0",.75,False),
])
def test_runtime_nonexecution_calibration(choice_name,confidence,repair_expected,monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","false")
    world,state=fixture()
    request=GameTurnRequest(world=world,world_state=state,player_action="我想练习")
    jev=MockJevClient([choice(choice_name,confidence)])
    primary=MockDeepSeekClient([_reply("无法明确")])
    route=asyncio.run(route_with_semantic_repair(request,jev_client=jev,completion_client=primary))
    assert len(jev.calls)==1
    assert len(primary.calls)==int(repair_expected)
    assert (route.mode=="local")== (choice_name=="local_0" and confidence>=.75)


def test_benchmark_calibration_does_not_read_gold():
    from jev_semantic_v3_benchmark import _admit, _needs_repair
    row={"group":"scheduling","options":{"delay":"推迟","query":"查询","none":"不执行"},
         "input":"办理推迟手续"}
    assert _admit(row,"delay",.74)=="UNRESOLVED"
    assert _admit(row,"delay",.75)=="delay"
    assert _admit(row,"query",.65)=="query"
    assert _admit(row,"none",.60)=="none"
    assert not _needs_repair(row,"none",.60,"none")
    assert _needs_repair(row,"delay",.74,"UNRESOLVED")
    row["group"]="dialogue_ambiguity"
    assert _admit(row,"delay",.60)=="delay"


@pytest.mark.parametrize("text,selected,expected", [
    ("观察当前情况","none","narrative"),
    ("我向在场人物了解目前的职责，不直接改变状态。","none","narrative"),
    ("我想讨论观察记录","story","story"),
    ("我想练习","none","unresolved"),
    ("我希望有人送我一把钥匙","story","unresolved"),
    ("我想讨论并转账","story","unresolved"),
])
def test_distinct_narrative_and_stop_routes(text,selected,expected,monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","false")
    world,state=fixture()
    request=GameTurnRequest(world=world,world_state=state,player_action=text)
    jev=MockJevClient([choice(selected,.99)])
    primary=MockDeepSeekClient([_reply("无法明确")])
    route=asyncio.run(route_with_semantic_repair(request,jev_client=jev,completion_client=primary))
    actual=("story" if route.semantic_story_interaction else
            "narrative" if route.semantic_narrative_only else
            "unresolved" if route.semantic_unresolved else "other")
    assert actual==expected
    assert not route.action_id
    if expected in {"story","narrative"}:
        assert len(jev.calls)==1 and not primary.calls


def test_interaction_projection_never_grants_mechanical_authority():
    from app.schemas import StateDelta, WorldEventProposal, RuleActionProposal
    from app.services.turn_coordinator import _interaction_only_delta
    world,state=fixture()
    request=GameTurnRequest(world=world,world_state=state,player_action="我想讨论记录")
    actor=next(c.id for c in world.world_bible.characters if c.name==world.protagonist_name)
    event=WorldEventProposal(id="ev-conversation",summary="谈论已知的事情",
        location_id=state.current_location_id,participant_character_ids=[actor],
        known_by_character_ids=[actor])
    proposed=StateDelta(time_advance_minutes=120,current_location_id="other",
        events=[event],rule_actions=[RuleActionProposal(action_id="practice",summary="练习")])
    result=_interaction_only_delta(request,proposed)
    assert result==StateDelta(time_advance_minutes=15,events=[event])
    assert proposed.time_advance_minutes==120 and proposed.rule_actions


@pytest.mark.parametrize("text,selected,confidence,expected", [
    ("回顾一下已经发生的事情","narrative",.49,"unresolved"),
    ("回顾一下已经发生的事情","narrative",.50,"narrative"),
    ("我想讨论观察记录","story",.54,"unresolved"),
    ("我想讨论观察记录","story",.55,"story"),
    ("我想讨论并转账","story",.55,"unresolved"),
    ("我想练习","local_0",.65,"unresolved"),
    ("我想练习","local_0",.74,"unresolved"),
    ("我想练习","local_0",.75,"local"),
    ("练习还是休息","none",.60,"unresolved"),
])
def test_lower_presentation_thresholds_preserve_mechanical_gate(text,selected,confidence,expected,monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","false")
    world,state=fixture()
    request=GameTurnRequest(world=world,world_state=state,player_action=text)
    jev=MockJevClient([choice(selected,confidence)])
    primary=MockDeepSeekClient([_reply("无法明确")])
    route=asyncio.run(route_with_semantic_repair(request,jev_client=jev,completion_client=primary))
    actual=("local" if route.mode=="local" else "story" if route.semantic_story_interaction else
            "narrative" if route.semantic_narrative_only else "unresolved" if route.semantic_unresolved else "other")
    assert actual==expected
    if expected in {"local","story","narrative"}:
        assert len(jev.calls)==1 and not primary.calls
    if expected!="local":
        assert not route.action_id


def test_v4_thresholds_use_candidate_roles_not_gold():
    from jev_gameplay_v4_benchmark import _admit
    row={"group":"synthetic","options":{"read":"查询","write":"执行","narrative":"回顾","none":"不执行"},
         "roles":{"read":"read","write":"write","narrative":"narrative","none":"stop"},
         "input":"处理当前事项"}
    assert _admit(row,"read",.49)=="UNRESOLVED"
    assert _admit(row,"read",.50)=="read"
    assert _admit(row,"narrative",.50)=="narrative"
    assert _admit(row,"write",.65)=="UNRESOLVED"
    assert _admit(row,"write",.75)=="write"
    assert _admit(row,"none",.59)=="UNRESOLVED"
    assert _admit(row,"none",.60)=="none"


@pytest.mark.parametrize("original,rewritten", [
    ("我不想练习", "玩家明确希望进行练习"),
    ("练习还是休息", "玩家明确希望进行练习"),
    ("先练习然后和她谈谈", "玩家明确希望进行练习"),
    ("我想练习15分钟", "玩家明确希望进行练习20分钟"),
    ("如果我成为掌门", "我将成为掌门"),
    ("请按“练习”这个按钮", "请执行练习"),
])
def test_semantic_rewrite_cannot_drop_protected_intent(original, rewritten):
    from app.services.semantic_repair import _rewrite_preserves_constraints, _wording
    assert not _rewrite_preserves_constraints(original, rewritten)
    assert _wording(rewritten, original) is None



def test_semantic_rewrite_preserves_person_and_target_references():
    from app.services.semantic_repair import _rewrite_preserves_constraints
    assert not _rewrite_preserves_constraints("我想让她练习", "玩家希望让他练习")
    assert _rewrite_preserves_constraints("我想让她练习", "玩家希望让她练习")
    assert not _rewrite_preserves_constraints("我让下属准备报告", "玩家让董事准备报告")


def test_explicit_wish_does_not_pay_for_semantic_rewrite_even_with_candidate(monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world, state = fixture()
    request = GameTurnRequest(world=world, world_state=state, player_action="我希望练习")
    jev = MockJevClient([choice("local_0", .50)])
    primary = MockDeepSeekClient([])
    route = asyncio.run(route_with_semantic_repair(
        request, jev_client=jev, completion_client=primary))
    assert route.semantic_unresolved
    assert not route.semantic_confirmation_required
    assert route.action_id == ""
    assert len(jev.calls) == 1 and not primary.calls


def test_low_confidence_safe_candidate_requires_confirmation_without_second_provider(monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world, state = fixture()
    request = GameTurnRequest(world=world, world_state=state, player_action="我想练习")
    jev = MockJevClient([choice("local_0", .74)])
    primary = MockDeepSeekClient([])
    route = asyncio.run(route_with_semantic_repair(
        request, jev_client=jev, completion_client=primary))
    assert route.semantic_unresolved and route.semantic_confirmation_required
    assert route.semantic_candidate_label == "练习"
    assert route.disposition == "confirm"
    assert len(jev.calls) == 1 and not primary.calls


def test_repaired_same_candidate_in_confirmation_band_does_not_execute(monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world, state = fixture()
    request = GameTurnRequest(world=world, world_state=state, player_action="我想练习")
    jev = MockJevClient([choice("local_0", .50), choice("local_0", .65)])
    primary = MockDeepSeekClient([_reply("玩家明确希望进行练习")])
    route = asyncio.run(route_with_semantic_repair(
        request, jev_client=jev, completion_client=primary))
    assert route.semantic_unresolved and route.semantic_confirmation_required
    assert route.semantic_candidate_id == "practice"
    assert route.semantic_candidate_label == "练习"
    assert route.disposition == "confirm"
    assert len(jev.calls) == 2 and len(primary.calls) == 1
    assert route.action_id == ""


def test_high_confidence_candidate_cannot_override_explicit_wish(monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world, state = fixture()
    request = GameTurnRequest(world=world, world_state=state, player_action="我希望练习")
    jev = MockJevClient([choice("local_0", .99)])
    primary = MockDeepSeekClient([])
    route = asyncio.run(route_with_semantic_repair(
        request, jev_client=jev, completion_client=primary))
    assert route.mode == "deepseek"
    assert route.reason == "semantic_non_execution_intent"
    assert route.semantic_unresolved and route.action_id == ""
    assert route.disposition == "unresolved"
    assert route.binding is None
    assert len(jev.calls) == 1 and not primary.calls


def test_wp1_large_reviewed_effect_needs_confirmation_at_high_confidence(monkeypatch):
    from app.services.decision_router import route_player_action
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","false")
    world,state=fixture()
    world.world_bible.mechanics["attributes"]["energy"].update(minimum=30,maximum=50)
    request=GameTurnRequest(world=world,world_state=state,player_action="我想练习")
    jev=MockJevClient([choice("local_0",.99)])
    route=asyncio.run(route_player_action(request,jev_client=jev,extended_semantics=True))
    assert route.disposition=="confirm" and route.reason=="binding_confirmation_required"
    assert route.mode!="local" and not route.action_id


def test_wp1_ordinary_risk_classification_is_based_on_reviewed_bounds():
    from app.services.decision_router import automatic_ordinary
    from app.services.world_profile import resolve_world_profile
    world,state=fixture()
    package=resolve_world_profile(world.world_bible).rule_package
    assert automatic_ordinary(package,"practice")
    world.world_bible.mechanics["actions"]["practice"]["costs"][0]["value"]=-25
    package=resolve_world_profile(world.world_bible).rule_package
    assert not automatic_ordinary(package,"practice")


@pytest.mark.parametrize("phrase",["他说执行练习","她建议我执行练习","我昨天练习","我明天执行练习"])
def test_wp1_report_and_future_never_grant_mechanical_authority(phrase):
    from app.services.decision_router import explicit_nonexecution_intent
    assert explicit_nonexecution_intent(phrase)


def test_wp1_invalid_model_response_is_not_paid_repair(monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","false")
    world,state=fixture()
    request=GameTurnRequest(world=world,world_state=state,player_action="我想练习")
    jev=MockJevClient([choice("not_a_candidate",.99)])
    primary=MockDeepSeekClient([])
    route=asyncio.run(route_with_semantic_repair(request,jev_client=jev,completion_client=primary))
    assert route.reason=="jev_invalid_response" and route.semantic_unresolved
    assert len(jev.calls)==1 and not primary.calls
    assert route.semantic_decisions[0][-1]=="unknown_choice"


def test_wp1_colloquial_single_action_is_discovered_but_compound_is_not(monkeypatch):
    from app.services.structured_actions import semantic_intent_discovery
    from test_structured_actions import semantic_world,NEUTRAL
    from app.services.state_engine import create_initial_world_state
    world=semantic_world()
    state=create_initial_world_state(world,NEUTRAL)
    text="我想先缓一缓，歇息片刻"
    req=GameTurnRequest(world=world,world_state=state,player_action=text)
    assert any(key=="rest" for key,_,_ in semantic_intent_discovery(req))
    for phrase in ("我想先休息，然后检查库存","我想先休息，检查库存","我不想先休息"):
        req=GameTurnRequest(world=world,world_state=state,player_action=phrase)
        assert not semantic_intent_discovery(req)


@pytest.mark.parametrize("text", [
    "我找同事当面谈初步方案，问她是否同意。",
    "我向掌柜提出预付款三成、余款月底结清，请他提出修改。",
    "我跟师姐讨论新章程，不签约。",
    "我问她：“预付三成可以吗？”",
    "我找同学碰面，告诉她活动安排，再听她的意见。",
    "我找同事讨论练习和休息的安排。",
])
def test_addressed_speech_only_offers_conversation(text, monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world, state = fixture()
    request = GameTurnRequest(world=world, world_state=state, player_action=text)
    jev = MockJevClient([choice("story", .8)])
    primary = MockDeepSeekClient([])
    route = asyncio.run(route_with_semantic_repair(request, jev_client=jev, completion_client=primary))
    assert route.semantic_story_interaction and not route.binding and not route.action_id
    assert len(jev.calls) == 1 and not primary.calls
    assert not any(key.startswith("local_") for key in jev.calls[0].questions["route"]["criteria"])


@pytest.mark.parametrize("text", [
    "我不想和她讨论这件事", "我没有找她谈谈", "我跟她讨论并转账",
    "我想知道是否可以练习", "我找掌柜谈谈并签署合同", "如果我找她谈谈会怎样？",
])
def test_non_speech_is_not_a_conversation(text):
    from app.services.decision_router import explicit_story_interaction
    assert not explicit_story_interaction(text)
