"""F4-A: common candidate execution without real provider or user save."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.domain.runtime import SessionRuntimeMetadata
from app.repositories.sessions import create_session, get_session
from app.schemas import CacheMetrics, GameTurnRequest, StateDelta
from app.services.decision_router import ActionRoute
from app.services.turn_coordinator import coordinate_turn
from app.services.usage_tracking import append_model_usage, append_runtime_usage
from test_source_claim_integrity import fixture, story
from test_state_engine import make_opening


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "coordinator.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "10")
    for prefix in ("EDEN_PRIMARY", "EDEN_JEV"):
        for suffix in ("_INPUT_USD_PER_MILLION", "_OUTPUT_USD_PER_MILLION",
                       "_CACHED_INPUT_USD_PER_MILLION"):
            monkeypatch.setenv(prefix + suffix, "")


@pytest.mark.parametrize("case", [
    "normal", "budget_blocked", "social_usage", "wrong_revision",
    "story_exception", "social_exception", "route_cost", "route_unavailable",
    "route_budget_skipped",
])
def test_common_pipeline_and_legacy_route_policy(monkeypatch, case):
    world, _ = fixture()
    created = create_session(world, make_opening())
    sid = created["session_id"]
    initial = get_session(sid)
    calls = []
    invocations = []
    real_coordinator = coordinate_turn

    async def spy(request, **kwargs):
        invocations.append((request.world_state.turn_index, kwargs.get("runtime_metadata") is not None))
        return await real_coordinator(request, **kwargs)

    async def route(request, *, runtime_metadata):
        calls.append(("route", runtime_metadata.total_calls))
        return ActionRoute(
            mode="deepseek",
            reason={"route_unavailable": "jev_unavailable",
                    "route_budget_skipped": "budget_skipped_jev"}.get(case, "test"),
            estimated_cost_usd=0.1 if case == "route_cost" else None,
        )

    async def direct(request, *, runtime_metadata=None):
        calls.append(("story", request.world_state.model_usage_total_calls))
        if case == "story_exception":
            raise RuntimeError("fake story failure")
        blocked = case == "budget_blocked"
        return (
            make_opening(),
            StateDelta.model_validate({"time_advance_minutes": 0, "events": [story("primary")]}),
            "budget-fallback" if blocked else "fake-story",
            CacheMetrics(budget_blocked=blocked, estimated_cost_usd=0.25),
        )

    async def social(world, previous, state, turn_index, *, runtime_metadata=None, dispatcher=None):
        calls.append(("social", state.model_usage_total_calls))
        if case == "social_exception":
            raise RuntimeError("fake social failure")
        if case == "wrong_revision":
            return state.model_copy(update={"turn_index": previous.turn_index}), []
        if case == "social_usage":
            kwargs = dict(turn_index=turn_index, provider="jev", task_type="social_simulation",
                          model="fake-jev", usage=None, estimated_cost_usd=0.05)
            if runtime_metadata is None:
                append_model_usage(state, **kwargs)
            else:
                append_runtime_usage(runtime_metadata, **kwargs)
                # The final projection must preserve the ledger, not this
                # stale compatibility view returned by the background adapter.
                state.model_usage_total_calls = 0
            return state, ["fake social warning"]
        return state, []

    monkeypatch.setattr(main_module, "coordinate_turn", spy)
    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "direct_story_turn", direct)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    client = TestClient(main_module.app, raise_server_exceptions=False)
    saved_url = f"/api/sessions/{sid}/turns"
    saved_payload = {"player_action": "核验", "request_id": "shared"}
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": initial["world_state"].model_dump(mode="json"),
        "history": [], "player_action": "核验",
    })
    saved = client.post(saved_url, json=saved_payload)
    assert invocations == [(0, False), (0, True)]
    expected = 409 if case == "wrong_revision" else 500 if case.endswith("_exception") else 200
    assert ephemeral.status_code == saved.status_code == expected, (ephemeral.text, saved.text)
    expected_calls = ["story"]
    if case not in {"budget_blocked", "story_exception"}:
        expected_calls.append("social")
    if case in {"route_unavailable","route_budget_skipped"}:
        assert [name for name,_ in calls]==expected_calls+["route"]
        assert saved.json()["execution_status"]=="read_only"
        assert saved.json()["disposition"]=="unavailable"
        assert saved.json()["world_state"]==initial["world_state"].model_dump(mode="json")
        assert get_session(sid)["turn_count"]==0
        assert get_session(sid)["runtime_metadata"]==initial["runtime_metadata"]
        if case=="route_budget_skipped":
            assert saved.json()["cache"]["budget_blocked"]
            assert any("预算" in w for w in saved.json()["state_warnings"])
        prior_calls=list(calls)
        assert client.post(saved_url,json=saved_payload).status_code==409
        assert calls==prior_calls
        return
    assert [name for name, _ in calls] == expected_calls + ["route"] + expected_calls
    if expected != 200:
        loaded = get_session(sid)
        assert loaded["turn_count"] == 0
        assert loaded["world_state"] == initial["world_state"]
        assert loaded["runtime_metadata"] == initial["runtime_metadata"]
        if expected == 409:
            assert ephemeral.json()["detail"] == saved.json()["detail"]
        # Failed candidates never consume the request identity. A fresh attempt
        # reaches routing again rather than being rejected by preflight.
        assert client.post(saved_url, json=saved_payload).status_code == expected
        assert [name for name, _ in calls].count("route") == 2
        return

    ephemeral_data, saved_data = ephemeral.json(), saved.json()
    for field in ("turn", "model", "cache"):
        assert ephemeral_data[field] == saved_data[field]
    if case == "route_cost":
        assert saved_data["world_state"]["model_usage_total_calls"] == 2
        assert ephemeral_data["world_state"]["model_usage_total_calls"] == 1
        assert [entry["task_type"] for entry in saved_data["world_state"]["model_usage"]] == [
            "action_routing", "story_turn",
        ]
        assert calls == [("story", 0), ("social", 1), ("route", 0), ("story", 1), ("social", 2)]
    else:
        assert ephemeral_data["world_state"] == saved_data["world_state"]
    if case in {"route_unavailable", "route_budget_skipped"}:
        assert len(saved_data["state_warnings"]) == len(ephemeral_data["state_warnings"]) + 1
    else:
        assert ephemeral_data["state_warnings"] == saved_data["state_warnings"]
    if case == "budget_blocked":
        assert saved_data["world_state"]["model_usage_total_calls"] == 0
        assert any("暂停后台 JEV" in w for w in saved_data["state_warnings"])
    if case == "social_usage":
        assert saved_data["world_state"]["model_usage_total_calls"] == 2
        assert saved_data["world_state"]["budget_spent_usd"] == pytest.approx(0.30)
    loaded = get_session(sid)
    assert loaded["world_state"].model_dump(mode="json") == saved_data["world_state"]
    assert loaded["current_turn"].model_dump(mode="json") == saved_data["turn"]
    assert loaded["runtime_metadata"].total_calls == saved_data["world_state"]["model_usage_total_calls"]
    assert loaded["turn_count"] == 1
    before_retry = list(calls)
    assert client.post(saved_url, json=saved_payload).status_code == 409
    assert calls == before_retry


@pytest.mark.parametrize("success_percent", [0, 100])
def test_candidate_local_rule_does_not_call_story_or_mutate_input(success_percent):
    world, state = fixture()
    world.world_bible.mechanics["actions"]["practice"]["success_percent"] = success_percent
    request = GameTurnRequest(world=world, world_state=state, player_action="练习")
    runtime = SessionRuntimeMetadata()
    before = request.model_dump(mode="json")
    runtime_before = runtime.model_dump(mode="json")

    async def route(request, *, runtime_metadata):
        return ActionRoute(mode="local", reason="test", action_id="practice",
                           action_label="练习", estimated_cost_usd=0.1)

    async def no_story(*args, **kwargs):
        pytest.fail("local route must not call StoryDirector")

    async def social(world, previous, state, turn_index, *, runtime_metadata, dispatcher=None):
        assert runtime_metadata.total_calls == 1
        return state, []

    result = asyncio.run(coordinate_turn(
        request, direct_story=no_story, run_social=social, route_player=route,
        runtime_metadata=runtime,
    ))
    assert result.runtime_metadata is not runtime
    assert result.runtime_metadata.total_calls == 1
    assert result.world_state.turn_index == 1
    assert result.world_state.entity_attributes["character:lyra"]["energy"] == 35
    assert result.world_state.minute_of_day == state.minute_of_day + 15
    assert ("未达成预期" in result.turn.narration) == (success_percent == 0)
    assert request.model_dump(mode="json") == before
    assert runtime.model_dump(mode="json") == runtime_before


@pytest.mark.parametrize("case", ["disabled", "accepted", "stale"])
def test_actual_social_bridge_both_apis_with_fake_jev(monkeypatch, case):
    from dataclasses import replace
    from types import SimpleNamespace

    from app.repositories.sessions import append_turn
    from app.schemas import StoryTurn, WorldEventRecord
    from app.services import jev_simulation, social_transition
    from app.services.jev_client import JevResult
    from test_jev_simulation import make_state, make_world

    world = make_world()
    summary = "港口商会在米拉的倡议下，开始调整内部制度与分工。"
    draft = StoryTurn(
        chapter=summary, narration=summary, speaker_name="虚构见证者",
        speaker_role="见证者", dialogue="玩家行动成功。",
    )
    created = create_session(world, draft)
    sid = created["session_id"]
    prior = created["world_state"].model_copy(deep=True)
    prior.turn_index = 1
    prior.day_index = 1
    prior.minute_of_day = 1430
    prior.world_time = "第 1 天 23:50"
    prior.events = [WorldEventRecord(
        id="market-dispute", turn_index=1, day_index=1, minute_of_day=1300,
        summary="商会的货物运输受到阻碍。", known_by_character_ids=["mira"],
        importance=3,
    )]
    prior.faction_states = make_state().faction_states
    assert append_turn(sid, "历史行动", draft, ["历史行动"], prior, 0, "prior") == 1
    prior = get_session(sid)["world_state"]
    delta = StateDelta(time_advance_minutes=20, events=[{
        "id": "unaccepted-player-claim", "summary": summary, "location_id": "missing",
    }])

    async def direct(_request, *, runtime_metadata=None):
        return draft, delta, "local-fallback", CacheMetrics()

    async def route(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="test")

    provider_calls = []

    class FakeJevClient:
        configured = case != "disabled"

        async def evaluate(self, payload, questions):
            assert self.configured
            provider_calls.append(questions)
            return JevResult(
                answers={"faction_guild": {"type": "choice", "choice": "internal_reform",
                                          "confidence": 0.93}},
                model="fake-jev", usage={"input_tokens": 10, "output_tokens": 2},
            )

    original_propose = social_transition.propose_jev_social_simulation

    async def propose(*args, **kwargs):
        candidate = await original_propose(*args, **kwargs)
        if case == "stale":
            assert candidate is not None
            candidate = replace(candidate, base_digest="stale")
        return candidate

    monkeypatch.setattr(main_module, "direct_story_turn", direct)
    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
                        lambda *args, **kwargs: SimpleNamespace(allowed=True, estimated_cost_usd=0.001))
    monkeypatch.setattr(social_transition, "propose_jev_social_simulation", propose)
    client = TestClient(main_module.app)
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": prior.model_dump(mode="json"),
        "history": ["历史行动"], "player_action": "调整制度",
    })
    saved = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "调整制度", "request_id": "social-bridge",
    })
    assert ephemeral.status_code == saved.status_code == 200, (ephemeral.text, saved.text)
    a, b = ephemeral.json(), saved.json()
    for field in ("turn", "world_state", "model", "cache", "state_warnings"):
        assert a[field] == b[field]
    assert len(provider_calls) == (0 if case == "disabled" else 2)
    state = b["world_state"]
    assert (state["turn_index"], state["day_index"], state["minute_of_day"]) == (2, 2, 10)
    assert state["faction_states"][0]["cohesion"] == (64 if case == "accepted" else 62)
    assert state["last_jev_evaluation_turn"] == (2 if case == "accepted" else 0)
    assert len(state["simulation_decisions"]) == (1 if case == "accepted" else 0)
    assert len([e for e in state["events"] if e["event_type"] == "faction_action"]) == (
        1 if case == "accepted" else 0
    )
    assert state["model_usage_total_calls"] == (0 if case == "disabled" else 1)
    assert any("过期或重复" in w for w in b["state_warnings"]) == (case == "stale")
    assert b["turn"]["chapter"] == "事件待确认"
    assert get_session(sid)["world_state"].model_dump(mode="json") == state
    assert get_session(sid)["runtime_metadata"].total_calls == state["model_usage_total_calls"]



def test_semantic_read_only_keeps_ephemeral_and_saved_turns_uncommitted(monkeypatch):
    from types import SimpleNamespace
    from app.services import task_routing, turn_coordinator as coordinator_module
    from app.services.ure_recipe_preview_usage import load_pending

    monkeypatch.setattr(
        task_routing, "classify_player_task",
        lambda _request: SimpleNamespace(route="deepseek"),
    )
    world, _ = fixture()
    created = create_session(world, make_opening())
    sid = created["session_id"]
    initial = get_session(sid)
    route_calls = []
    attempts = (
        ("jev", "fake-jev", {"input_tokens": 10, "output_tokens": 1}, 0.001),
        ("primary", "fake-deepseek", {"input_tokens": 12, "output_tokens": 2}, 0.002),
        ("jev", "fake-jev", {"input_tokens": 11, "output_tokens": 1}, 0.001),
    )

    async def route(request, *, runtime_metadata=None):
        route_calls.append(request.player_action)
        if request.player_action == "练习":
            from app.services.decision_router import _binding_for_local_candidate
            binding = _binding_for_local_candidate(
                request, "practice", request._action_scope,
            )
            assert binding is not None
            return ActionRoute(
                mode="local", reason="deterministic_rule", action_id="practice",
                action_label="练习", confidence=1.0, model="local-rule-engine",
                task_category="deterministic_rule", initial_route="local",
                eligibility_reason="exact_rule", binding=binding,
            )
        return ActionRoute(
            mode="deepseek", reason="jev_low_confidence", model="fake-jev",
            semantic_unresolved=True, semantic_attempts=attempts,
        )

    async def forbidden(*args, **kwargs):
        pytest.fail("unresolved semantic input must not call StoryDirector or NPC dispatch")

    async def social(world, previous, state, turn_index, *, runtime_metadata=None, dispatcher=None):
        return state, []

    monkeypatch.setattr(coordinator_module, "runtime_semantics_enabled", lambda: True)
    monkeypatch.setattr(main_module, "runtime_semantics_enabled", lambda: True)
    monkeypatch.setattr(main_module, "_route_runtime_player", route)
    monkeypatch.setattr(main_module, "direct_story_turn", forbidden)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", forbidden)
    client = TestClient(main_module.app, raise_server_exceptions=False)
    action = "我想做一个无法匹配的行动"

    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": initial["world_state"].model_dump(mode="json"),
        "history": [],
        "player_action": action,
    })
    assert ephemeral.status_code == 200, ephemeral.text
    ephemeral_data = ephemeral.json()
    assert ephemeral_data["world_state"]["turn_index"] == initial["turn_count"]
    assert ephemeral_data["world_state"]["minute_of_day"] == initial["world_state"].minute_of_day
    assert ephemeral_data["world_state"]["model_usage_total_calls"] == 3
    assert ephemeral_data["recipe_usage"]["pending_calls"] == 3
    assert ephemeral_data["recipe_usage"]["semantic_read_only"] is True
    assert ephemeral_data["disposition"] == "unresolved"
    assert ephemeral_data["reason_code"] == "jev_low_confidence"
    assert ephemeral_data["execution_status"] == "read_only"
    assert ephemeral_data["provider_attempted"] is True

    saved_url = f"/api/sessions/{sid}/turns"
    payload = {"player_action": action, "request_id": "semantic-read-only-001"}
    saved = client.post(saved_url, json=payload)
    assert saved.status_code == 200, saved.text
    saved_data = saved.json()
    assert saved_data["turn_index"] == initial["turn_count"]
    assert saved_data["world_state"] == initial["world_state"].model_dump(mode="json")
    assert saved_data["recipe_usage"]["pending_calls"] == 3
    assert saved_data["recipe_usage"]["semantic_read_only"] is True
    assert saved_data["disposition"] == "unresolved"
    assert saved_data["reason_code"] == "jev_low_confidence"
    assert saved_data["execution_status"] == "read_only"
    assert saved_data["provider_attempted"] is True

    unchanged = get_session(sid)
    assert unchanged["turn_count"] == initial["turn_count"]
    assert unchanged["world_state"] == initial["world_state"]
    assert unchanged["runtime_metadata"] == initial["runtime_metadata"]
    assert client.post(saved_url, json=payload).status_code == 409
    assert route_calls == [action, action]

    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    accepted = client.post(saved_url, json={
        "player_action": "练习", "request_id": "semantic-read-only-followup",
    })
    assert accepted.status_code == 200, accepted.text
    committed = get_session(sid)
    assert committed["turn_count"] == 1
    assert committed["runtime_metadata"].total_calls == 3
    assert committed["world_state"].model_usage_total_calls == 3
    assert accepted.json()["disposition"] == "execute"
    assert accepted.json()["execution_status"] == "accepted"
    pending, journal = load_pending(sid, committed)
    assert journal is None
    assert pending.total_calls == 3


def test_semantic_narrative_only_discards_proposed_world_delta(monkeypatch):
    from app.services import turn_coordinator as coordinator_module
    from app.schemas import StoryTurn

    world, state = fixture()
    request = GameTurnRequest(
        world=world, world_state=state, player_action="我想了解当前情况",
    )
    route = ActionRoute(
        mode="deepseek", reason="jev_escalated", semantic_narrative_only=True,
    )

    async def route_read_only(_request, *, runtime_metadata=None):
        return route

    async def narrative(_request, *, runtime_metadata=None, narrative_only=False):
        assert narrative_only is True
        return (
            StoryTurn(
                chapter="场景观察", narration="当前场景信息已整理。",
                speaker_name=world.protagonist_name, speaker_role=world.protagonist_role,
                dialogue="这只是观察反馈。", choices=[],
            ),
            StateDelta(time_advance_minutes=90),
            "fake-story",
            CacheMetrics(estimated_cost_usd=0.01),
        )

    async def forbidden(*args, **kwargs):
        pytest.fail("read-only narrative must not run NPC dispatch")

    monkeypatch.setattr(coordinator_module, "runtime_semantics_enabled", lambda: True)
    result = asyncio.run(coordinate_turn(
        request, direct_story=narrative, run_social=forbidden,
        ephemeral_semantic_route=route_read_only,
    ))
    assert result.semantic_read_only is True
    assert result.world_state.turn_index == state.turn_index
    assert result.world_state.minute_of_day == state.minute_of_day
    assert result.world_state.day_index == state.day_index
    assert result.world_state.events == state.events
    assert result.world_state.model_usage_total_calls == 1
    assert result.turn.narration == "当前场景信息已整理。"


def test_native_wait_binding_rejects_a_changed_snapshot():
    from app.services.decision_router import native_action_binding_for_command
    from app.services.native_intent import resolve_explicit_wait
    from app.services.turn_coordinator import TurnRejected, _revalidate_native_action_binding

    world, state = fixture()
    original = "等待15分钟"
    command = resolve_explicit_wait(world, state, original)
    assert command is not None
    scope = ("ephemeral",)
    binding = native_action_binding_for_command(
        world, state, original, command, scope=scope,
    )
    assert binding is not None
    request = GameTurnRequest(world=world, world_state=state, player_action=command)
    request._action_scope = scope
    _revalidate_native_action_binding(request, state, binding, original)

    changed = state.model_copy(deep=True)
    changed.minute_of_day = (state.minute_of_day + 1) % 1440
    stale_request = GameTurnRequest(world=world, world_state=changed, player_action=command)
    stale_request._action_scope = scope
    with pytest.raises(TurnRejected):
        _revalidate_native_action_binding(stale_request, changed, binding, original)


def test_action_route_exposes_explicit_disposition_and_reason():
    from app.services.decision_router import ActionRoute

    execute = ActionRoute(mode="local", reason="deterministic_rule")
    assert execute.disposition == "execute"
    assert execute.reason_code == "deterministic_rule"
    assert execute.provider_attempted is False

    display = ActionRoute(mode="deepseek", reason="jev_escalated", semantic_narrative_only=True)
    assert display.disposition == "display"
    unresolved = ActionRoute(mode="deepseek", reason="no_unambiguous_local_rule")
    assert unresolved.disposition == "unresolved"

    unavailable = ActionRoute(mode="deepseek", reason="jev_unavailable")
    assert unavailable.disposition == "unavailable"

    confirmation = ActionRoute(
        mode="deepseek", reason="jev_low_confidence",
        semantic_unresolved=True, semantic_confirmation_required=True,
    )
    assert confirmation.disposition == "confirm"
    assert confirmation.provider_attempted is False

    attempted = ActionRoute(
        mode="deepseek", reason="jev_low_confidence", usage={"input_tokens": 2},
    )
    assert attempted.provider_attempted is True


def test_read_only_request_id_is_journaled_even_without_provider_usage():
    from app.services.ure_recipe_preview_usage import (
        check_preview_capacity, load_pending, store_preview_usage,
    )

    world, _ = fixture()
    created = create_session(world, make_opening())
    sid = created["session_id"]
    session = get_session(sid)
    pending, journal = load_pending(sid, session)
    request_id = "read-only-no-provider-001"
    stored = store_preview_usage(
        sid, session, pending, journal, request_id, None,
        runtime_metadata=pending,
    )
    assert stored.total_calls == pending.total_calls
    _, updated_journal = load_pending(sid, session)
    assert updated_journal is not None
    with pytest.raises(ValueError):
        check_preview_capacity(session, stored, updated_journal, request_id)


@pytest.mark.parametrize("reason", [
    "jev_unavailable", "budget_skipped_jev", "jev_request_failed",
    "jev_invalid_request", "no_unambiguous_local_rule",
])
def test_unavailable_or_unresolved_route_never_falls_through_to_story(reason, monkeypatch):
    from app.services import turn_coordinator as coordinator_module

    world, state = fixture()
    request = GameTurnRequest(world=world, world_state=state, player_action="尝试一个未知行动")
    route = ActionRoute(mode="deepseek", reason=reason, model="fake-jev")

    async def route_read_only(_request, *, runtime_metadata=None):
        return route

    async def forbidden(*args, **kwargs):
        pytest.fail("unresolved/unavailable routing must not enter StoryDirector or NPC dispatch")

    monkeypatch.setattr(coordinator_module, "runtime_semantics_enabled", lambda: True)
    result = asyncio.run(coordinate_turn(
        request, direct_story=forbidden, run_social=forbidden,
        ephemeral_semantic_route=route_read_only,
    ))
    assert result.semantic_read_only is True
    assert result.world_state.turn_index == state.turn_index
    assert result.world_state.minute_of_day == state.minute_of_day


def test_semantic_route_replacement_recomputes_derived_status():
    from app.services.semantic_repair import _replace_route
    base = ActionRoute(mode="deepseek", reason="jev_low_confidence")
    confirm = _replace_route(base, semantic_unresolved=True, semantic_confirmation_required=True)
    assert confirm.disposition == "confirm"
    denied = _replace_route(confirm, reason="semantic_non_execution_intent", semantic_confirmation_required=False)
    assert denied.disposition == "unresolved"
    assert denied.reason_code == "semantic_non_execution_intent"
