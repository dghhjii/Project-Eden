import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_endpoint() -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_world_compile_works_without_model_credentials(monkeypatch) -> None:
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    response = client.post(
        "/api/worlds/compile",
        json={"prompt": "一个记忆可以被买卖的海港城市", "source_text": "", "source_name": ""},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["model"] == "local-fallback"
    assert payload["world"]["title"]
    assert len(payload["world"]["choices"]) == 3
    assert payload["world"]["world_bible"]["characters"][0]["name"] == "莉雅"
    assert len(payload["world"]["world_bible"]["story_hooks"]) == 3


def test_story_turn_returns_structured_scene_without_model_credentials(monkeypatch) -> None:
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    world = {
        "id": "test-world",
        "title": "测试世界",
        "tagline": "一段测试故事。",
        "premise": "测试设定",
        "setting": "测试背景",
        "protagonist_name": "莉雅",
        "protagonist_role": "引路人",
        "opening_narration": "夜色降临。",
        "opening_line": "你来了。",
        "choices": [{"id": "ask", "label": "询问", "intent": "ask"}],
    }
    response = client.post(
        "/api/game/turn",
        json={"world": world, "history": [], "player_action": "询问她发生了什么"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["model"] == "local-fallback"
    assert payload["turn"]["speaker_name"] == "莉雅"
    assert len(payload["turn"]["choices"]) == 3
    assert payload["turn"]["scene"]["transition"] == "fade"
    assert payload["turn"]["scene"]["mood"] == "somber"



def test_local_session_lifecycle_persists_across_requests(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "eden.db"))
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)

    world = {
        "id": "world-session-test",
        "title": "記憶海港",
        "tagline": "記憶可以被交易的城市。",
        "premise": "一座以記憶作為貨幣的海港。",
        "setting": "城市中央有一座記憶交易所。",
        "protagonist_name": "莉雅",
        "protagonist_role": "引路人",
        "opening_narration": "港口的燈火逐漸亮起。",
        "opening_line": "你想先去哪裡？",
        "choices": [{"id": "market", "label": "前往交易所", "intent": "investigate"}],
        "world_bible": {
            "locations": [{"id": "harbor", "name": "港口", "description": "记忆交易所所在的港口。"}],
            "characters": [{"id": "lyra", "name": "莉雅", "role": "引路人"}],
        },
    }
    opening_turn = {
        "chapter": "序章",
        "narration": "港口的燈火逐漸亮起。",
        "speaker_name": "莉雅",
        "speaker_role": "引路人",
        "dialogue": "你想先去哪裡？",
        "choices": [{"id": "market", "label": "前往交易所", "intent": "investigate"}],
    }

    created = client.post(
        "/api/sessions",
        json={
            "world": world,
            "opening_turn": opening_turn,
            "title": "我的第一段旅程",
            "source_name": "星海档案馆.txt",
            "source_text": "第一章 港口\n\n港口的灯火闪烁。\n\n第二章 档案馆\n\n星蚀之门的密码是七枚银色星石。",
        },
    )
    assert created.status_code == 200
    session_id = created.json()["session_id"]

    first_load = client.get(f"/api/sessions/{session_id}")
    assert first_load.status_code == 200
    assert first_load.json()["world"]["title"] == "記憶海港"
    assert first_load.json()["turn_count"] == 0
    assert created.json()["source_index"]["character_count"] > 0
    assert first_load.json()["world_state"]["current_location_id"] == "harbor"
    assert first_load.json()["world_state"]["events"][0]["id"] == "opening-scene"
    assert first_load.json()["world_state"]["npc_memories"][0]["character_id"] == "lyra"
    assert first_load.json()["source_index"]["source_name"] == "星海档案馆.txt"
    assert first_load.json()["source_index"]["chapter_count"] == 2
    assert first_load.json()["source_index"]["chunk_count"] >= 2

    turn_response = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"player_action": "界面行动 0 等待 15"},
    )
    assert turn_response.status_code == 200
    assert turn_response.json()["model"] == "local-rule-engine"
    assert turn_response.json()["turn_index"] == 1

    resumed = client.get(f"/api/sessions/{session_id}")
    assert resumed.status_code == 200
    assert resumed.json()["turn_count"] == 1
    assert resumed.json()["history"] == ["界面行动 0 等待 15"]
    assert resumed.json()["current_turn"]["speaker_name"] == "莉雅"
    assert resumed.json()["world_state"]["turn_index"] == 1
    assert len(resumed.json()["world_state"]["events"]) == 2
    assert resumed.json()["world_state"]["npc_memories"] == first_load.json()["world_state"]["npc_memories"]
    assert resumed.json()["world_state"]["npc_memories"][0]["character_id"] == "lyra"

    listing = client.get("/api/sessions")
    assert listing.status_code == 200
    assert listing.json()["sessions"][0]["session_id"] == session_id
    assert listing.json()["sessions"][0]["world_title"] == "記憶海港"

    deleted = client.delete(f"/api/sessions/{session_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert client.get(f"/api/sessions/{session_id}").status_code == 404


def test_missing_session_returns_chinese_not_found(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "missing.db"))
    response = client.get("/api/sessions/not-a-real-session")
    assert response.status_code == 404
    assert "存档" in response.json()["detail"]


def test_same_world_id_does_not_overwrite_an_existing_save(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "world-collision.db"))
    world = {
        "id": "reused-world-id",
        "title": "舊世界",
        "tagline": "舊設定。",
        "premise": "舊世界設定",
        "setting": "舊背景",
        "protagonist_name": "莉雅",
        "protagonist_role": "引路人",
        "opening_narration": "舊開場。",
        "opening_line": "舊对白。",
        "choices": [{"id": "old", "label": "舊選項", "intent": "observe"}],
    }
    opening = {
        "chapter": "序章",
        "narration": "開場。",
        "speaker_name": "莉雅",
        "speaker_role": "引路人",
        "dialogue": "開始吧。",
        "choices": [{"id": "go", "label": "繼續", "intent": "investigate"}],
    }

    first = client.post("/api/sessions", json={"world": world, "opening_turn": opening}).json()
    revised_world = {**world, "title": "新世界", "setting": "新背景"}
    second = client.post("/api/sessions", json={"world": revised_world, "opening_turn": opening}).json()

    first_loaded = client.get(f"/api/sessions/{first['session_id']}").json()
    second_loaded = client.get(f"/api/sessions/{second['session_id']}").json()
    assert first_loaded["world"]["title"] == "舊世界"
    assert second_loaded["world"]["title"] == "新世界"



def test_provider_settings_never_returns_api_key(tmp_path, monkeypatch) -> None:
    from app import main as main_module

    env_path = tmp_path / ".env"
    monkeypatch.setattr(main_module, "ENV_PATH", env_path)
    # Register even absent keys for monkeypatch undo: the endpoint writes
    # directly to os.environ rather than through this fixture.
    for key in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL",
                "LLM_CHAT_COMPLETIONS_PATH"):
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)

    response = client.put(
        "/api/settings/provider",
        json={
            "base_url": "https://gateway.example/v1",
            "model": "test/deepseek-flash",
            "chat_completions_path": "/chat/completions",
            "api_key": "secret-test-key-do-not-return",
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["configured"] is True
    assert payload["api_key_configured"] is True
    assert "api_key" not in payload
    assert "secret-test-key-do-not-return" not in response.text
    assert "secret-test-key-do-not-return" in env_path.read_text(encoding="utf-8")
    assert __import__("os").environ["LLM_API_KEY"] == "secret-test-key-do-not-return"


def test_provider_settings_keep_existing_key_when_input_is_blank(tmp_path, monkeypatch) -> None:
    from app import main as main_module

    env_path = tmp_path / ".env"
    monkeypatch.setattr(main_module, "ENV_PATH", env_path)
    monkeypatch.setenv("LLM_API_KEY", "already-saved-key")
    for key in ("LLM_BASE_URL", "LLM_MODEL", "LLM_CHAT_COMPLETIONS_PATH"):
        monkeypatch.setenv(key, "")

    response = client.put(
        "/api/settings/provider",
        json={
            "base_url": "https://gateway.example/v1",
            "model": "test/deepseek-flash",
            "chat_completions_path": "/chat/completions",
            "api_key": "",
        },
    )
    assert response.status_code == 200
    assert response.json()["api_key_configured"] is True
    assert __import__("os").environ["LLM_API_KEY"] == "already-saved-key"
    assert "already-saved-key" not in env_path.read_text(encoding="utf-8")


def test_provider_connection_test_returns_usage_without_exposing_response(monkeypatch) -> None:
    from app import main as main_module
    from app.services.llm_client import ModelResult

    class FakeClient:
        configured = True

        async def complete(self, messages):
            assert messages == [{"role": "user", "content": "请只回复：OK"}]
            return ModelResult(
                content="OK",
                model="test/deepseek-flash",
                usage={
                    "prompt_tokens": 100,
                    "completion_tokens": 20,
                    "total_tokens": 120,
                    "prompt_tokens_details": {"cached_tokens": 60},
                },
            )

    monkeypatch.setattr(main_module, "OpenAICompatibleClient", FakeClient)
    response = client.post("/api/settings/provider/test")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["model"] == "test/deepseek-flash"
    assert payload["cache"]["input_tokens"] == 100
    assert payload["cache"]["output_tokens"] == 20
    assert payload["cache"]["total_tokens"] == 120
    assert payload["cache"]["cached_input_tokens"] == 60
    assert "OK" not in response.text



def test_cache_metrics_accepts_alternate_usage_fields_and_ignores_malformed_counts() -> None:
    from app.services.llm_client import cache_metrics_from_usage

    metrics = cache_metrics_from_usage({
        "input_tokens": "80",
        "output_tokens": "12",
        "cached_input_tokens": "30",
        "total_tokens": "92",
    })
    assert metrics == {
        "input_tokens": 80,
        "output_tokens": 12,
        "total_tokens": 92,
        "cached_input_tokens": 30,
        "cache_hit_ratio": 0.375,
        "usage_reported": True,
    }
    malformed = cache_metrics_from_usage({
        "prompt_tokens": "not-a-number",
        "completion_tokens": None,
    })
    assert malformed["input_tokens"] == 0
    assert malformed["output_tokens"] == 0
    assert malformed["total_tokens"] == 0
    assert malformed["usage_reported"] is True
    assert cache_metrics_from_usage({})["usage_reported"] is False



def test_model_usage_records_store_token_counts_but_not_prompt_content() -> None:
    from app.schemas import WorldState
    from app.services.usage_tracking import append_model_usage

    state = WorldState()
    append_model_usage(
        state,
        turn_index=4,
        provider="primary",
        task_type="story_turn",
        model="test/deepseek",
        usage={
            "prompt_tokens": 20,
            "completion_tokens": 5,
            "total_tokens": 25,
            "prompt_tokens_details": {"cached_tokens": 10},
        },
    )
    append_model_usage(
        state,
        turn_index=4,
        provider="jev",
        task_type="action_routing",
        model="typesafe/jev",
        usage=None,
    )
    assert len(state.model_usage) == 2
    assert state.model_usage[0].input_tokens == 20
    assert state.model_usage[0].output_tokens == 5
    assert state.model_usage[0].total_tokens == 25
    assert state.model_usage[0].cached_input_tokens == 10
    assert state.model_usage[0].usage_reported is True
    assert state.model_usage[1].usage_reported is False
    assert not hasattr(state.model_usage[0], "prompt")
    assert not hasattr(state.model_usage[0], "completion")



def test_budget_settings_are_saved_locally_and_prices_are_returned(tmp_path, monkeypatch) -> None:
    from app import main as main_module

    env_path = tmp_path / ".env"
    monkeypatch.setattr(main_module, "ENV_PATH", env_path)
    # The budget endpoint also mutates process settings directly.
    for key in ("EDEN_BUDGET_ENABLED", "EDEN_SESSION_BUDGET_USD",
                "EDEN_PRIMARY_MAX_OUTPUT_TOKENS", "EDEN_STORY_RESERVE_RATIO"):
        monkeypatch.setenv(key, "")
    for provider in ("PRIMARY", "JEV"):
        for price in ("INPUT", "CACHED_INPUT", "OUTPUT"):
            monkeypatch.setenv(f"EDEN_{provider}_{price}_USD_PER_MILLION", "")
    response = client.put(
        "/api/settings/budget",
        json={
            "enabled": True,
            "session_budget_usd": 2.5,
            "max_primary_output_tokens": 1600,
            "story_reserve_ratio": 0.25,
            "primary": {
                "input_usd_per_million": 0.2,
                "cached_input_usd_per_million": 0.05,
                "output_usd_per_million": 0.8,
            },
            "jev": {
                "input_usd_per_million": 0.042,
                "cached_input_usd_per_million": None,
                "output_usd_per_million": 0,
            },
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["enabled"] is True
    assert payload["session_budget_usd"] == 2.5
    assert payload["primary_pricing_complete"] is True
    assert payload["jev_pricing_complete"] is True
    assert payload["primary"]["cached_input_usd_per_million"] == 0.05
    assert "EDEN_SESSION_BUDGET_USD" in env_path.read_text(encoding="utf-8")

    loaded = client.get("/api/settings/budget")
    assert loaded.status_code == 200
    assert loaded.json()["max_primary_output_tokens"] == 1600


def test_budget_cannot_be_enabled_without_primary_prices() -> None:
    response = client.put(
        "/api/settings/budget",
        json={
            "enabled": True,
            "session_budget_usd": 1,
            "primary": {
                "input_usd_per_million": None,
                "output_usd_per_million": None,
            },
        },
    )
    assert response.status_code == 422


def _narrative_guard_world() -> dict:
    return {
        "id": "narrative-guard-world",
        "title": "叙事一致性测试世界",
        "tagline": "用于验证地点状态与叙事一致。",
        "premise": "玩家在港口与档案馆之间行动。",
        "setting": "一座临海城市。",
        "protagonist_name": "莉雅",
        "protagonist_role": "引路人",
        "opening_narration": "港口灯火初上。",
        "opening_line": "我们从哪里开始？",
        "choices": [],
        "world_bible": {
            "locations": [
                {"id": "harbor", "name": "港口", "description": "临海的旧港口。"},
                {"id": "archive", "name": "档案馆", "description": "保存城市记录的建筑。"},
            ],
            "characters": [
                {"id": "lyra", "name": "莉雅", "role": "引路人"},
            ],
        },
    }


def _narrative_guard_story_turn():
    from app.schemas import ScenePlan, StoryTurn

    return StoryTurn(
        chapter="抵达档案馆",
        narration="你已经抵达档案馆。",
        speaker_name="莉雅",
        speaker_role="引路人",
        dialogue="我们已经到了。",
        choices=[],
        scene=ScenePlan(background_location_id="archive"),
    )


def test_rejected_location_change_reconciles_narrative_with_accepted_state() -> None:
    from app.schemas import StateDelta, WorldDefinition, WorldState
    from app.services.narrative_consistency import reconcile_rejected_location_change

    world = WorldDefinition.model_validate(_narrative_guard_world())
    current_state = WorldState(current_location_id="harbor")
    accepted_state = current_state.model_copy(deep=True)
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        current_location_id="unknown-location",
    )
    draft = _narrative_guard_story_turn()

    result = reconcile_rejected_location_change(
        draft, world, current_state, proposed_delta, accepted_state
    )

    assert result is not draft
    assert result.chapter == "行动受阻 · 前往目的地"
    assert "当前地点仍是港口" in result.narration
    assert "已经抵达档案馆" not in result.narration
    assert "先确认当前位置" in result.dialogue
    assert draft.narration == "你已经抵达档案馆。"


def test_accepted_location_change_preserves_story_narrative() -> None:
    from app.schemas import StateDelta, WorldDefinition, WorldState
    from app.services.narrative_consistency import reconcile_rejected_location_change

    world = WorldDefinition.model_validate(_narrative_guard_world())
    current_state = WorldState(current_location_id="harbor")
    accepted_state = current_state.model_copy(
        update={"current_location_id": "archive"}
    )
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        current_location_id="archive",
    )
    draft = _narrative_guard_story_turn()

    result = reconcile_rejected_location_change(
        draft, world, current_state, proposed_delta, accepted_state
    )

    assert result is draft
    assert result.narration == "你已经抵达档案馆。"
    assert result.dialogue == "我们已经到了。"


def test_ephemeral_game_turn_does_not_claim_rejected_location_change(
    monkeypatch,
) -> None:
    from app import main as main_module
    from app.schemas import CacheMetrics, StateDelta

    async def fake_direct_story_turn(_request, *, runtime_metadata=None):
        return (
            _narrative_guard_story_turn(),
            StateDelta(time_advance_minutes=0, current_location_id="unknown-location"),
            "test-model",
            CacheMetrics(),
        )

    async def fake_social_simulation(_world, _current_state, next_state, _turn_index, *, runtime_metadata=None, dispatcher=None):
        return next_state, []

    from app.services.decision_router import ActionRoute
    async def admitted_story(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek",reason="no_unambiguous_local_rule",disposition="display")
    monkeypatch.setattr(main_module,"route_player_action",admitted_story)
    monkeypatch.setattr(main_module, "direct_story_turn", fake_direct_story_turn)
    monkeypatch.setattr(
        main_module, "run_jev_social_simulation", fake_social_simulation
    )
    response = client.post(
        "/api/game/turn",
        json={
            "world": _narrative_guard_world(),
            "world_state": {"current_location_id": "harbor"},
            "history": [],
            "player_action": "我想与同伴聊聊档案馆",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["world_state"]["current_location_id"] == "harbor"
    assert payload["turn"]["chapter"] == "行动受阻 · 前往目的地"
    assert "当前地点仍是港口" in payload["turn"]["narration"]


def test_persisted_session_turn_does_not_claim_rejected_location_change(
    tmp_path, monkeypatch,
) -> None:
    from app import main as main_module
    from app.schemas import CacheMetrics, StateDelta
    from app.services.decision_router import ActionRoute

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "narrative-guard.db"))

    async def fake_route_player_action(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="jev_unavailable", disposition="display")

    async def fake_direct_story_turn(_request, *, runtime_metadata=None):
        return (
            _narrative_guard_story_turn(),
            StateDelta(time_advance_minutes=0, current_location_id="unknown-location"),
            "test-model",
            CacheMetrics(),
        )

    async def fake_social_simulation(_world, _current_state, next_state, _turn_index, *, runtime_metadata=None, dispatcher=None):
        return next_state, []

    monkeypatch.setattr(main_module, "route_player_action", fake_route_player_action)
    monkeypatch.setattr(main_module, "direct_story_turn", fake_direct_story_turn)
    monkeypatch.setattr(
        main_module, "run_jev_social_simulation", fake_social_simulation
    )

    opening_turn = {
        "chapter": "序章",
        "narration": "港口灯火初上。",
        "speaker_name": "莉雅",
        "speaker_role": "引路人",
        "dialogue": "我们从哪里开始？",
        "choices": [],
        "scene": {"background_location_id": "harbor"},
    }
    created = client.post(
        "/api/sessions",
        json={"world": _narrative_guard_world(), "opening_turn": opening_turn},
    )
    assert created.status_code == 200
    session_id = created.json()["session_id"]

    response = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"player_action": "我想与同伴聊聊档案馆"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["world_state"]["current_location_id"] == "harbor"
    assert payload["turn"]["chapter"] == "行动受阻 · 前往目的地"
    assert "当前地点仍是港口" in payload["turn"]["narration"]


def test_whitespace_location_proposal_is_reconciled_as_rejected() -> None:
    from app.schemas import StateDelta, WorldDefinition, WorldState
    from app.services.narrative_consistency import reconcile_rejected_location_change

    world = WorldDefinition.model_validate(_narrative_guard_world())
    current_state = WorldState(current_location_id="harbor")
    accepted_state = current_state.model_copy(deep=True)
    proposed_delta = StateDelta(time_advance_minutes=0, current_location_id="   ")

    result = reconcile_rejected_location_change(
        _narrative_guard_story_turn(),
        world,
        current_state,
        proposed_delta,
        accepted_state,
    )

    assert result.chapter == "行动受阻 · 前往目的地"
    assert "当前地点仍是港口" in result.narration


def _narrative_guard_story_event_turn():
    from app.schemas import ScenePlan, StoryTurn

    summary = "档案馆大门已经打开"
    return StoryTurn(
        chapter=summary,
        narration=f"{summary}。",
        speaker_name="莉雅",
        speaker_role="引路人",
        dialogue=f"{summary}。",
        choices=[],
        scene=ScenePlan(background_location_id="harbor"),
    )


def test_rejected_story_event_summary_is_not_presented_as_accepted_fact() -> None:
    from app.schemas import StateDelta, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_story_event_claims,
    )

    summary = "档案馆大门已经打开"
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        events=[
            {
                "id": "gate-opened",
                "summary": summary,
                "location_id": "missing-location",
            }
        ],
    )
    draft = _narrative_guard_story_event_turn()

    result = reconcile_rejected_story_event_claims(
        draft, proposed_delta, WorldState(),
        eligible_event_ids=frozenset(),
    )

    assert result is not draft
    assert result.chapter == "事件待确认"
    assert "尚未得到确认" in result.narration
    assert "这件事还没有得到确认" in result.dialogue
    assert draft.narration == f"{summary}。"


def test_accepted_story_event_summary_preserves_narrative() -> None:
    from app.schemas import StateDelta, WorldEventRecord, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_story_event_claims,
    )

    summary = "档案馆大门已经打开"
    accepted_event = WorldEventRecord(
        id="accepted-gate-opened",
        turn_index=1,
        summary=summary,
        location_id="archive",
        participant_character_ids=["lyra"],
        event_type="story_event",
    )
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        events=[
            {
                "id": "gate-opened",
                "summary": summary,
                "location_id": "archive",
                "participant_character_ids": ["lyra"],
            }
        ],
    )
    draft = _narrative_guard_story_event_turn()

    result = reconcile_rejected_story_event_claims(
        draft, proposed_delta, WorldState(turn_index=1, events=[accepted_event]),
        eligible_event_ids=frozenset({accepted_event.id}),
    )

    assert result is draft
    assert result.chapter == summary
    assert result.narration == f"{summary}。"


def test_story_event_at_different_location_does_not_authorize_claim() -> None:
    from app.schemas import StateDelta, WorldEventRecord, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_story_event_claims,
    )

    summary = "档案馆大门已经打开"
    accepted_elsewhere = WorldEventRecord(
        id="same-summary-other-location",
        turn_index=1,
        summary=summary,
        location_id="harbor",
        participant_character_ids=["lyra"],
        event_type="story_event",
    )
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        events=[
            {
                "id": "gate-opened",
                "summary": summary,
                "location_id": "archive",
                "participant_character_ids": ["lyra"],
            }
        ],
    )

    result = reconcile_rejected_story_event_claims(
        _narrative_guard_story_event_turn(),
        proposed_delta,
        WorldState(turn_index=1, events=[accepted_elsewhere]),
        eligible_event_ids=frozenset({accepted_elsewhere.id}),
    )

    assert result.chapter == "事件待确认"
    assert "尚未得到确认" in result.narration


def test_story_event_with_different_participants_does_not_authorize_claim() -> None:
    from app.schemas import StateDelta, WorldEventRecord, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_story_event_claims,
    )

    summary = "档案馆大门已经打开"
    accepted_subset = WorldEventRecord(
        id="same-summary-subset-participants",
        turn_index=1,
        summary=summary,
        location_id="archive",
        participant_character_ids=["lyra"],
        event_type="story_event",
    )
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        events=[
            {
                "id": "gate-opened",
                "summary": summary,
                "location_id": "archive",
                "participant_character_ids": ["lyra", "mira"],
            }
        ],
    )

    result = reconcile_rejected_story_event_claims(
        _narrative_guard_story_event_turn(),
        proposed_delta,
        WorldState(turn_index=1, events=[accepted_subset]),
        eligible_event_ids=frozenset({accepted_subset.id}),
    )

    assert result.chapter == "事件待确认"
    assert "尚未得到确认" in result.narration


def test_other_event_type_does_not_authorize_story_event_claim() -> None:
    from app.schemas import StateDelta, WorldEventRecord, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_story_event_claims,
    )

    summary = "档案馆大门已经打开"
    unrelated = WorldEventRecord(
        id="unrelated-interaction",
        turn_index=1,
        summary=summary,
        location_id="archive",
        participant_character_ids=["lyra"],
        event_type="npc_interaction",
    )
    delta = StateDelta(
        time_advance_minutes=0,
        events=[
            {
                "id": "gate-opened",
                "summary": summary,
                "location_id": "archive",
                "participant_character_ids": ["lyra"],
            }
        ],
    )
    draft = _narrative_guard_story_event_turn()
    accepted = WorldState(turn_index=1, events=[unrelated])

    result = reconcile_rejected_story_event_claims(draft, delta, accepted, eligible_event_ids=frozenset({unrelated.id}))

    assert result.chapter == "事件待确认"
    assert "尚未得到确认" in result.narration
    assert "这件事还没有得到确认" in result.dialogue
    assert draft.chapter == summary

    # A genuine accepted story_event with the same summary still authorizes it.
    matching = WorldEventRecord(
        id="accepted-gate-opened",
        turn_index=1,
        summary=summary,
        location_id="archive",
        participant_character_ids=["lyra"],
        event_type="story_event",
    )
    accepted_with_story_event = accepted.model_copy(update={"events": [unrelated, matching]})
    assert (
        reconcile_rejected_story_event_claims(draft, delta, accepted_with_story_event, eligible_event_ids=frozenset({unrelated.id, matching.id}))
        is draft
    )


def test_game_and_session_turns_qualify_rejected_story_event_claims(
    tmp_path, monkeypatch,
) -> None:
    from app import main as main_module
    from app.schemas import CacheMetrics, StateDelta
    from app.services.decision_router import ActionRoute

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "story-event-guard.db"))
    summary = "档案馆大门已经打开"

    async def fake_direct_story_turn(_request, *, runtime_metadata=None):
        return (
            _narrative_guard_story_event_turn(),
            StateDelta(
                time_advance_minutes=0,
                events=[
                    {
                        "id": "gate-opened",
                        "summary": summary,
                        "location_id": "missing-location",
                    }
                ],
            ),
            "test-model",
            CacheMetrics(),
        )

    async def fake_route_player_action(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="jev_unavailable", disposition="display")

    async def fake_social_simulation(_world, _current_state, next_state, _turn_index, *, runtime_metadata=None, dispatcher=None):
        return next_state, []

    monkeypatch.setattr(main_module, "direct_story_turn", fake_direct_story_turn)
    monkeypatch.setattr(main_module, "route_player_action", fake_route_player_action)
    monkeypatch.setattr(
        main_module, "run_jev_social_simulation", fake_social_simulation
    )

    ephemeral = client.post(
        "/api/game/turn",
        json={
            "world": _narrative_guard_world(),
            "world_state": {"current_location_id": "harbor"},
            "history": [],
            "player_action": "打开档案馆大门",
        },
    )
    assert ephemeral.status_code == 200
    ephemeral_payload = ephemeral.json()
    assert ephemeral_payload["turn"]["chapter"] == "事件待确认"
    assert "尚未得到确认" in ephemeral_payload["turn"]["narration"]
    assert any("引用不存在地点" in item for item in ephemeral_payload["state_warnings"])
    assert all(
        event["summary"] != summary
        for event in ephemeral_payload["world_state"]["events"]
    )

    opening_turn = {
        "chapter": "序章",
        "narration": "港口灯火初上。",
        "speaker_name": "莉雅",
        "speaker_role": "引路人",
        "dialogue": "我们从哪里开始？",
        "choices": [],
        "scene": {"background_location_id": "harbor"},
    }
    created = client.post(
        "/api/sessions",
        json={"world": _narrative_guard_world(), "opening_turn": opening_turn},
    )
    assert created.status_code == 200
    session_id = created.json()["session_id"]

    persisted = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"player_action": "打开档案馆大门"},
    )
    assert persisted.status_code == 200
    persisted_payload = persisted.json()
    assert persisted_payload["turn"]["chapter"] == "事件待确认"
    assert "尚未得到确认" in persisted_payload["turn"]["narration"]
    assert all(
        event["summary"] != summary
        for event in persisted_payload["world_state"]["events"]
    )


def test_empty_story_event_summary_does_not_rewrite_narrative() -> None:
    from app.schemas import StateDelta, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_story_event_claims,
    )

    draft = _narrative_guard_story_event_turn()
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        events=[{"id": "blank-summary", "summary": " "}],
    )

    result = reconcile_rejected_story_event_claims(
        draft, proposed_delta, WorldState(),
        eligible_event_ids=frozenset(),
    )

    assert result is draft
    assert result.narration == "档案馆大门已经打开。"


def _narrative_guard_interaction_world() -> dict:
    world = _narrative_guard_world()
    world["world_bible"]["characters"].append(
        {"id": "mira", "name": "米拉", "role": "档案馆管理员"}
    )
    return world


def _narrative_guard_npc_interaction_turn():
    from app.schemas import ScenePlan, StoryTurn

    summary = "莉雅与米拉已经在档案馆交谈"
    return StoryTurn(
        chapter=summary,
        narration=f"{summary}。",
        speaker_name="莉雅",
        speaker_role="引路人",
        dialogue=f"{summary}。",
        choices=[],
        scene=ScenePlan(background_location_id="harbor"),
    )


def test_rejected_npc_interaction_summary_is_not_presented_as_accepted_fact() -> None:
    from app.schemas import StateDelta, WorldState
    from app.services.narrative_consistency import reconcile_rejected_npc_interaction_claims

    summary = "莉雅与米拉已经在档案馆交谈"
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        npc_interactions=[
            {
                "id": "lyra-mira-talk",
                "actor_character_id": "lyra",
                "target_character_id": "mira",
                "location_id": "missing-location",
                "summary": summary,
            }
        ],
    )
    draft = _narrative_guard_npc_interaction_turn()

    result = reconcile_rejected_npc_interaction_claims(
        draft, proposed_delta, WorldState(),
        eligible_event_ids=frozenset(),
    )

    assert result is not draft
    assert result.chapter == "互动待确认"
    assert "尚未得到确认" in result.narration
    assert "这段互动还没有得到确认" in result.dialogue
    assert draft.narration == f"{summary}。"


def test_accepted_npc_interaction_preserves_narrative() -> None:
    from app.schemas import StateDelta, WorldEventRecord, WorldState
    from app.services.narrative_consistency import reconcile_rejected_npc_interaction_claims

    summary = "莉雅与米拉已经在档案馆交谈"
    accepted_event = WorldEventRecord(
        id="accepted-lyra-mira-talk",
        turn_index=1,
        summary=summary,
        location_id="archive",
        participant_character_ids=["mira", "lyra"],
        event_type="npc_interaction",
    )
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        npc_interactions=[
            {
                "id": "lyra-mira-talk",
                "actor_character_id": "lyra",
                "target_character_id": "mira",
                "location_id": "archive",
                "summary": summary,
            }
        ],
    )
    draft = _narrative_guard_npc_interaction_turn()

    result = reconcile_rejected_npc_interaction_claims(
        draft, proposed_delta, WorldState(turn_index=1, events=[accepted_event]),
        eligible_event_ids=frozenset({accepted_event.id}),
    )

    assert result is draft
    assert result.chapter == summary
    assert result.narration == f"{summary}。"


def test_story_event_does_not_authorize_an_npc_interaction_claim() -> None:
    from app.schemas import StateDelta, WorldEventRecord, WorldState
    from app.services.narrative_consistency import reconcile_rejected_npc_interaction_claims

    summary = "莉雅与米拉已经在档案馆交谈"
    unrelated_event = WorldEventRecord(
        id="same-summary-story-event",
        turn_index=1,
        summary=summary,
        participant_character_ids=["lyra", "mira"],
        event_type="story_event",
    )
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        npc_interactions=[
            {
                "id": "lyra-mira-talk",
                "actor_character_id": "lyra",
                "target_character_id": "mira",
                "location_id": "archive",
                "summary": summary,
            }
        ],
    )

    result = reconcile_rejected_npc_interaction_claims(
        _narrative_guard_npc_interaction_turn(),
        proposed_delta,
        WorldState(turn_index=1, events=[unrelated_event]),
        eligible_event_ids=frozenset({unrelated_event.id}),
    )

    assert result.chapter == "互动待确认"
    assert "尚未得到确认" in result.narration


def test_game_and_session_turns_qualify_rejected_npc_interaction_claims(
    tmp_path, monkeypatch,
) -> None:
    from app import main as main_module
    from app.schemas import CacheMetrics, StateDelta
    from app.services.decision_router import ActionRoute

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "npc-interaction-guard.db"))
    summary = "莉雅与米拉已经在档案馆交谈"

    async def fake_direct_story_turn(_request, *, runtime_metadata=None):
        return (
            _narrative_guard_npc_interaction_turn(),
            StateDelta(
                time_advance_minutes=0,
                npc_interactions=[
                    {
                        "id": "lyra-mira-talk",
                        "actor_character_id": "lyra",
                        "target_character_id": "mira",
                        "location_id": "missing-location",
                        "summary": summary,
                    }
                ],
            ),
            "test-model",
            CacheMetrics(),
        )

    async def fake_route_player_action(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="jev_unavailable", disposition="display")

    async def fake_social_simulation(_world, _current_state, next_state, _turn_index, *, runtime_metadata=None, dispatcher=None):
        return next_state, []

    monkeypatch.setattr(main_module, "direct_story_turn", fake_direct_story_turn)
    monkeypatch.setattr(main_module, "route_player_action", fake_route_player_action)
    monkeypatch.setattr(
        main_module, "run_jev_social_simulation", fake_social_simulation
    )

    ephemeral = client.post(
        "/api/game/turn",
        json={
            "world": _narrative_guard_interaction_world(),
            "world_state": {"current_location_id": "harbor"},
            "history": [],
            "player_action": "查看档案馆",
        },
    )
    assert ephemeral.status_code == 200
    ephemeral_payload = ephemeral.json()
    assert ephemeral_payload["turn"]["chapter"] == "互动待确认"
    assert "尚未得到确认" in ephemeral_payload["turn"]["narration"]
    assert any("发生地点无效的 NPC 互动" in item for item in ephemeral_payload["state_warnings"])
    assert all(
        event["event_type"] != "npc_interaction" or event["summary"] != summary
        for event in ephemeral_payload["world_state"]["events"]
    )

    opening_turn = {
        "chapter": "序章",
        "narration": "港口灯火初上。",
        "speaker_name": "莉雅",
        "speaker_role": "引路人",
        "dialogue": "我们从哪里开始？",
        "choices": [],
        "scene": {"background_location_id": "harbor"},
    }
    created = client.post(
        "/api/sessions",
        json={"world": _narrative_guard_interaction_world(), "opening_turn": opening_turn},
    )
    assert created.status_code == 200
    session_id = created.json()["session_id"]

    persisted = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"player_action": "查看档案馆"},
    )
    assert persisted.status_code == 200
    persisted_payload = persisted.json()
    assert persisted_payload["turn"]["chapter"] == "互动待确认"
    assert "尚未得到确认" in persisted_payload["turn"]["narration"]
    assert all(
        event["event_type"] != "npc_interaction" or event["summary"] != summary
        for event in persisted_payload["world_state"]["events"]
    )


def test_empty_npc_interaction_summary_does_not_rewrite_narrative() -> None:
    from app.schemas import StateDelta, WorldState
    from app.services.narrative_consistency import reconcile_rejected_npc_interaction_claims

    draft = _narrative_guard_npc_interaction_turn()
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        npc_interactions=[
            {
                "id": "blank-summary",
                "actor_character_id": "lyra",
                "target_character_id": "mira",
                "location_id": "harbor",
                "summary": " ",
            }
        ],
    )

    result = reconcile_rejected_npc_interaction_claims(
        draft, proposed_delta, WorldState(),
        eligible_event_ids=frozenset(),
    )

    assert result is draft
    assert result.narration == "莉雅与米拉已经在档案馆交谈。"


def test_different_npc_interaction_participants_do_not_authorize_claim() -> None:
    from app.schemas import StateDelta, WorldEventRecord, WorldState
    from app.services.narrative_consistency import reconcile_rejected_npc_interaction_claims

    summary = "莉雅与米拉已经在档案馆交谈"
    unrelated_interaction = WorldEventRecord(
        id="different-participants",
        turn_index=1,
        summary=summary,
        participant_character_ids=["lyra", "noah"],
        event_type="npc_interaction",
    )
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        npc_interactions=[
            {
                "id": "lyra-mira-talk",
                "actor_character_id": "lyra",
                "target_character_id": "mira",
                "location_id": "archive",
                "summary": summary,
            }
        ],
    )

    result = reconcile_rejected_npc_interaction_claims(
        _narrative_guard_npc_interaction_turn(),
        proposed_delta,
        WorldState(turn_index=1, events=[unrelated_interaction]),
        eligible_event_ids=frozenset({unrelated_interaction.id}),
    )

    assert result.chapter == "互动待确认"
    assert "尚未得到确认" in result.narration


def _faction_action_proposal(summary: str) -> dict[str, object]:
    return {
        "id": "archive-guild-treaty",
        "faction_id": "archive_guild",
        "target_faction_id": "harbor_union",
        "action_type": "diplomacy",
        "actor_character_ids": ["lyra"],
        "target_character_ids": ["mira"],
        "location_id": "archive",
        "summary": summary,
        "source_event_id": "opening-scene",
    }


def _narrative_guard_faction_action_turn(summary: str):
    return _narrative_guard_npc_interaction_turn().model_copy(
        update={
            "chapter": summary,
            "narration": f"{summary}。",
            "dialogue": f"{summary}。",
        }
    )


def _accepted_faction_action_event(
    summary: str,
    *,
    event_type: str = "faction_action",
    actor_faction_id: str = "archive_guild",
    target_faction_id: str = "harbor_union",
    participant_character_ids: list[str] | None = None,
    location_id: str | None = "archive",
):
    from app.domain.entities import EntityRef
    from app.schemas import WorldEventRecord

    return WorldEventRecord(
        id="accepted-archive-guild-action",
        turn_index=1,
        summary=summary,
        location_id=location_id,
        participant_character_ids=participant_character_ids or ["lyra", "mira"],
        event_type=event_type,
        actor_ref=EntityRef(kind="faction", id=actor_faction_id),
        target_refs=[
            EntityRef(kind="faction", id=target_faction_id),
            EntityRef(kind="character", id="mira"),
        ],
    )


def test_rejected_faction_action_claim_is_qualified() -> None:
    from app.schemas import StateDelta, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_faction_action_claims,
    )

    summary = "档案公会已经与港口联盟达成协议"
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        faction_actions=[_faction_action_proposal(summary)],
    )
    draft = _narrative_guard_faction_action_turn(summary)

    result = reconcile_rejected_faction_action_claims(
        draft, proposed_delta, WorldState(),
        eligible_event_ids=frozenset(),
    )

    assert result is not draft
    assert result.chapter == "势力行动待确认"
    assert "势力行动尚未得到确认" in result.narration
    assert "这项势力行动还没有得到确认" in result.dialogue
    assert draft.chapter == summary
    assert draft.narration == f"{summary}。"


def test_accepted_faction_action_with_exact_identity_preserves_narrative() -> None:
    from app.schemas import StateDelta, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_faction_action_claims,
    )

    summary = "档案公会已经与港口联盟达成协议"
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        faction_actions=[_faction_action_proposal(summary)],
    )
    draft = _narrative_guard_faction_action_turn(summary)
    accepted = _accepted_faction_action_event(summary)

    result = reconcile_rejected_faction_action_claims(
        draft, proposed_delta, WorldState(turn_index=1, events=[accepted]),
        eligible_event_ids=frozenset({accepted.id}),
    )

    assert result is draft
    assert result.narration == f"{summary}。"


def test_unrelated_event_type_does_not_authorize_faction_action_claim() -> None:
    from app.schemas import StateDelta, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_faction_action_claims,
    )

    summary = "档案公会已经与港口联盟达成协议"
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        faction_actions=[_faction_action_proposal(summary)],
    )
    accepted = _accepted_faction_action_event(summary, event_type="story_event")

    result = reconcile_rejected_faction_action_claims(
        _narrative_guard_faction_action_turn(summary),
        proposed_delta,
        WorldState(turn_index=1, events=[accepted]),
        eligible_event_ids=frozenset({accepted.id}),
    )

    assert result.chapter == "势力行动待确认"
    assert "尚未得到确认" in result.narration


def test_different_faction_actor_does_not_authorize_faction_action_claim() -> None:
    from app.schemas import StateDelta, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_faction_action_claims,
    )

    summary = "档案公会已经与港口联盟达成协议"
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        faction_actions=[_faction_action_proposal(summary)],
    )
    accepted = _accepted_faction_action_event(summary, actor_faction_id="other_guild")

    result = reconcile_rejected_faction_action_claims(
        _narrative_guard_faction_action_turn(summary),
        proposed_delta,
        WorldState(turn_index=1, events=[accepted]),
        eligible_event_ids=frozenset({accepted.id}),
    )

    assert result.chapter == "势力行动待确认"
    assert "尚未得到确认" in result.narration


def test_different_target_faction_does_not_authorize_faction_action_claim() -> None:
    from app.schemas import StateDelta, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_faction_action_claims,
    )

    summary = "档案公会已经与港口联盟达成协议"
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        faction_actions=[_faction_action_proposal(summary)],
    )
    accepted = _accepted_faction_action_event(summary, target_faction_id="other_union")

    result = reconcile_rejected_faction_action_claims(
        _narrative_guard_faction_action_turn(summary),
        proposed_delta,
        WorldState(turn_index=1, events=[accepted]),
        eligible_event_ids=frozenset({accepted.id}),
    )

    assert result.chapter == "势力行动待确认"
    assert "尚未得到确认" in result.narration


def test_different_faction_participants_do_not_authorize_faction_action_claim() -> None:
    from app.schemas import StateDelta, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_faction_action_claims,
    )

    summary = "档案公会已经与港口联盟达成协议"
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        faction_actions=[_faction_action_proposal(summary)],
    )
    accepted = _accepted_faction_action_event(
        summary, participant_character_ids=["lyra", "noah"]
    )

    result = reconcile_rejected_faction_action_claims(
        _narrative_guard_faction_action_turn(summary),
        proposed_delta,
        WorldState(turn_index=1, events=[accepted]),
        eligible_event_ids=frozenset({accepted.id}),
    )

    assert result.chapter == "势力行动待确认"
    assert "尚未得到确认" in result.narration


def test_different_faction_action_location_does_not_authorize_claim() -> None:
    from app.schemas import StateDelta, WorldState
    from app.services.narrative_consistency import (
        reconcile_rejected_faction_action_claims,
    )

    summary = "档案公会已经与港口联盟达成协议"
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        faction_actions=[_faction_action_proposal(summary)],
    )
    accepted = _accepted_faction_action_event(summary, location_id="harbor")

    result = reconcile_rejected_faction_action_claims(
        _narrative_guard_faction_action_turn(summary),
        proposed_delta,
        WorldState(turn_index=1, events=[accepted]),
        eligible_event_ids=frozenset({accepted.id}),
    )

    assert result.chapter == "势力行动待确认"
    assert "尚未得到确认" in result.narration


def test_reconcile_story_turn_uses_typed_accepted_narrative_context() -> None:
    from app.schemas import ScenePlan, StateDelta, StoryTurn, WorldDefinition, WorldState
    from app.services.narrative_consistency import (
        AcceptedNarrativeContext,
        reconcile_story_turn,
    )

    event_summary = "档案馆大门已经打开"
    interaction_summary = "莉雅与米拉已经在档案馆交谈"
    faction_action_summary = "档案公会已经与港口联盟达成协议"
    draft = StoryTurn(
        chapter=f"{event_summary}；{interaction_summary}；{faction_action_summary}",
        narration=f"{event_summary}。{interaction_summary}。{faction_action_summary}。",
        speaker_name="莉雅",
        speaker_role="引路人",
        dialogue=f"{event_summary}。{interaction_summary}。{faction_action_summary}。",
        choices=[],
        scene=ScenePlan(background_location_id="harbor"),
    )
    world = WorldDefinition.model_validate(_narrative_guard_interaction_world())
    current_state = WorldState(current_location_id="harbor")
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        events=[
            {
                "id": "gate-opened",
                "summary": event_summary,
                "location_id": "archive",
            }
        ],
        npc_interactions=[
            {
                "id": "lyra-mira-talk",
                "actor_character_id": "lyra",
                "target_character_id": "mira",
                "location_id": "archive",
                "summary": interaction_summary,
            }
        ],
        faction_actions=[_faction_action_proposal(faction_action_summary)],
    )
    accepted_state = WorldState(current_location_id="harbor")
    context = AcceptedNarrativeContext(
        world=world,
        current_state=current_state,
        proposed_delta=proposed_delta,
        accepted_state=accepted_state,
    )

    result = reconcile_story_turn(draft, context)

    assert result is not draft
    assert "尚未得到确认" in result.narration
    assert "互动尚未得到确认" in result.narration
    assert "这件事还没有得到确认" in result.dialogue
    assert "这段互动还没有得到确认" in result.dialogue
    assert "这项势力行动还没有得到确认" in result.dialogue
    assert draft.narration == f"{event_summary}。{interaction_summary}。{faction_action_summary}。"


def test_same_npc_interaction_at_different_location_does_not_authorize_claim() -> None:
    from app.schemas import StateDelta, WorldEventRecord, WorldState
    from app.services.narrative_consistency import reconcile_rejected_npc_interaction_claims

    summary = "莉雅与米拉已经在档案馆交谈"
    prior_interaction = WorldEventRecord(
        id="same-summary-other-location",
        turn_index=1,
        summary=summary,
        location_id="harbor",
        participant_character_ids=["lyra", "mira"],
        event_type="npc_interaction",
    )
    proposed_delta = StateDelta(
        time_advance_minutes=0,
        npc_interactions=[
            {
                "id": "lyra-mira-talk",
                "actor_character_id": "lyra",
                "target_character_id": "mira",
                "location_id": "archive",
                "summary": summary,
            }
        ],
    )

    result = reconcile_rejected_npc_interaction_claims(
        _narrative_guard_npc_interaction_turn(),
        proposed_delta,
        WorldState(turn_index=1, events=[prior_interaction]),
        eligible_event_ids=frozenset({prior_interaction.id}),
    )

    assert result.chapter == "互动待确认"
    assert "尚未得到确认" in result.narration
    assert "这段互动还没有得到确认" in result.dialogue




@pytest.mark.parametrize("kind", ["story_event", "npc_interaction", "faction_action"])
@pytest.mark.parametrize("evidence", ["historical", "preexisting_future", "background", "newly_accepted"])
def test_current_transition_narrative_evidence(kind, evidence):
    from app.schemas import StateDelta, WorldDefinition, WorldEventRecord, WorldState
    from app.services.narrative_consistency import (
        AcceptedNarrativeContext, newly_accepted_event_ids, reconcile_story_turn,
    )

    summary = "当前行动已经完成"
    if kind == "story_event":
        delta = StateDelta(time_advance_minutes=0, events=[{
            "id": "proposal", "summary": summary, "location_id": "archive",
            "participant_character_ids": ["lyra"],
        }])
        matching = WorldEventRecord(
            id="matching", turn_index=3, summary=summary, location_id="archive",
            participant_character_ids=["lyra"], event_type=kind,
        )
    elif kind == "npc_interaction":
        delta = StateDelta(time_advance_minutes=0, npc_interactions=[{
            "id": "proposal", "actor_character_id": "lyra", "target_character_id": "mira",
            "location_id": "archive", "summary": summary,
        }])
        matching = WorldEventRecord(
            id="matching", turn_index=3, summary=summary, location_id="archive",
            participant_character_ids=["lyra", "mira"], event_type=kind,
        )
    else:
        delta = StateDelta(time_advance_minutes=0, faction_actions=[_faction_action_proposal(summary)])
        matching = _accepted_faction_action_event(summary).model_copy(update={"turn_index": 3})

    draft = _narrative_guard_faction_action_turn(summary)
    world = WorldDefinition.model_validate(_narrative_guard_interaction_world())
    prior = WorldState(turn_index=2, current_location_id="harbor")
    if evidence == "historical":
        matching = matching.model_copy(update={"turn_index": 2})
        prior.events = [matching]
    elif evidence == "preexisting_future":
        prior.events = [matching]
    immediate = prior.model_copy(deep=True, update={"turn_index": 3})
    if evidence == "newly_accepted":
        immediate.events.append(matching)
    accepted_ids = newly_accepted_event_ids(prior, immediate)
    final = immediate.model_copy(deep=True)
    if evidence == "background":
        final.events.append(matching)
    result = reconcile_story_turn(draft, AcceptedNarrativeContext(
        world=world, current_state=prior, proposed_delta=delta, accepted_state=final,
        accepted_proposal_event_ids=accepted_ids,
    ))
    if evidence == "newly_accepted":
        assert result is draft
        assert accepted_ids == frozenset({matching.id})
    else:
        assert result.chapter != summary
        assert "尚未得到确认" in result.narration
        assert accepted_ids == frozenset()
    assert draft.chapter == summary
    assert len(final.events) == 1


@pytest.mark.parametrize("kind", ["story_event", "npc_interaction", "faction_action"])
def test_historical_matching_event_cannot_authorize_rejected_proposal_in_both_apis(
    tmp_path, monkeypatch, kind,
):
    from app import main as main_module
    from app.repositories.sessions import append_turn, create_session
    from app.schemas import CacheMetrics, StateDelta, WorldDefinition, WorldEventRecord
    from app.services.decision_router import ActionRoute

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "historical-narrative.db"))
    world = WorldDefinition.model_validate(_narrative_guard_interaction_world())
    summary = "本次行动已经成功"
    draft = _narrative_guard_faction_action_turn(summary)
    historic_id = "turn-1-previous"
    if kind == "story_event":
        historical = WorldEventRecord(
            id=historic_id, turn_index=1, summary=summary, location_id="archive",
            event_type=kind,
        )
        delta = StateDelta(time_advance_minutes=0, events=[{
            "id": historic_id, "summary": summary, "location_id": "archive",
        }])
        chapter = "事件待确认"
        warning_fragment = "重复的世界事件 ID"
    elif kind == "npc_interaction":
        historical = WorldEventRecord(
            id=historic_id, turn_index=1, summary=summary, location_id="archive",
            participant_character_ids=["lyra", "mira"], event_type=kind,
        )
        delta = StateDelta(time_advance_minutes=0, npc_interactions=[{
            "id": "rejected-talk", "actor_character_id": "lyra", "target_character_id": "mira",
            "location_id": "archive", "summary": summary,
        }])
        chapter = "互动待确认"
        warning_fragment = "不在同一地点同时在场"
    else:
        historical = _accepted_faction_action_event(summary).model_copy(update={"id": historic_id})
        delta = StateDelta(time_advance_minutes=0, faction_actions=[_faction_action_proposal(summary)])
        chapter = "势力行动待确认"
        warning_fragment = "未知势力"

    created = create_session(world, draft)
    sid = created["session_id"]
    prior = created["world_state"].model_copy(deep=True, update={"turn_index": 1})
    prior.events.append(historical)
    assert append_turn(sid, "历史行动", draft, ["历史行动"], prior, 0, "prior") == 1

    async def fake_story(_request, *, runtime_metadata=None):
        return draft, delta, "local-fallback", CacheMetrics()

    async def fake_route(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="test")

    async def fake_social(_world, _current, next_state, _turn, *, runtime_metadata=None, dispatcher=None):
        return next_state, []

    monkeypatch.setattr(main_module, "direct_story_turn", fake_story)
    monkeypatch.setattr(main_module, "route_player_action", fake_route)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", fake_social)
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": prior.model_dump(mode="json"),
        "history": ["历史行动"], "player_action": "再次行动",
    })
    saved = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "再次行动", "request_id": "next",
    })
    for response in (ephemeral, saved):
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["turn"]["chapter"] == chapter
        assert "尚未得到确认" in result["turn"]["narration"]
        assert any(warning_fragment in warning for warning in result["state_warnings"])
        events = [event for event in result["world_state"]["events"] if event["id"] == historic_id]
        assert len(events) == 1
        assert events[0]["turn_index"] == 1
        assert not any(event["summary"] == summary and event["turn_index"] == 2
                       for event in result["world_state"]["events"])
    loaded = client.get(f"/api/sessions/{sid}").json()
    assert loaded["current_turn"]["chapter"] == chapter
    assert loaded["turn_count"] == 2


def test_proposal_acceptance_receipts_reach_both_api_paths(tmp_path, monkeypatch):
    from app import main as main_module
    from app.repositories.sessions import create_session
    from app.schemas import CacheMetrics, StateDelta, WorldDefinition
    from app.services.decision_router import ActionRoute

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "receipt-api.db"))
    world = WorldDefinition.model_validate(_narrative_guard_world())
    draft = _narrative_guard_faction_action_turn("同一次行动成功")
    proposal = {"id": "duplicate", "summary": draft.chapter, "location_id": "archive"}
    delta = StateDelta(time_advance_minutes=0, events=[proposal, proposal])
    created = create_session(world, draft)
    sid = created["session_id"]

    async def fake_story(_request, *, runtime_metadata=None):
        return draft, delta, "local-fallback", CacheMetrics()

    async def fake_route(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="test")

    async def fake_social(_world, _current, state, _turn, *, runtime_metadata=None, dispatcher=None):
        return state, []

    monkeypatch.setattr(main_module, "direct_story_turn", fake_story)
    monkeypatch.setattr(main_module, "route_player_action", fake_route)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", fake_social)
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": created["world_state"].model_dump(mode="json"),
        "history": [], "player_action": "再次行动",
    })
    saved = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "再次行动", "request_id": "duplicate-proposal",
    })
    for response in (ephemeral, saved):
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["turn"]["chapter"] == "事件待确认"
        assert "尚未得到确认" in result["turn"]["narration"]
        assert len([event for event in result["world_state"]["events"]
                    if event["summary"] == draft.chapter and event["turn_index"] == 1]) == 1
    assert client.get(f"/api/sessions/{sid}").json()["current_turn"] == saved.json()["turn"]


@pytest.mark.parametrize("kind", ["story_event", "npc_interaction", "faction_action", "mixed"])
def test_deterministic_rejected_outcome_discards_paraphrased_draft_in_both_apis(tmp_path, monkeypatch, kind):
    from app import main as main_module
    from app.repositories.sessions import create_session
    from app.schemas import CacheMetrics, Choice, ScenePlan, StateDelta, WorldDefinition
    from app.services.decision_router import ActionRoute

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "safe-outcome.db"))
    world = WorldDefinition.model_validate(_narrative_guard_interaction_world())
    # None of these proposed summaries appears verbatim in the draft.
    event = {"id": "invalid", "summary": "档案馆开启", "location_id": "missing"}
    interaction = {"id": "invalid-talk", "actor_character_id": "lyra",
                   "target_character_id": "mira", "summary": "共同交流", "location_id": "archive"}
    faction = _faction_action_proposal("组织协议达成")
    delta = StateDelta(
        time_advance_minutes=0,
        events=[event] if kind in {"story_event", "mixed"} else [],
        npc_interactions=[interaction] if kind in {"npc_interaction", "mixed"} else [],
        faction_actions=[faction] if kind in {"faction_action", "mixed"} else [],
    )
    draft = _narrative_guard_faction_action_turn("原草稿成功断言").model_copy(update={
        "narration": "门扉已然敞开，双方会面并签署了契约。",
        "dialogue": "所有目标都完成了。",
        "speaker_name": "虚构成功见证者",
        "speaker_role": "虚构见证身份",
        "choices": [Choice(id="claim", label="庆祝已经实现的全部目标")],
        "scene": ScenePlan(background_location_id="archive"),
    })
    created = create_session(world, _narrative_guard_story_event_turn())
    sid = created["session_id"]

    async def fake_story(_request, *, runtime_metadata=None):
        return draft, delta, "local-fallback", CacheMetrics()

    async def fake_route(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="test")

    async def fake_social(_world, _current, state, _turn, *, runtime_metadata=None, dispatcher=None):
        return state, []

    monkeypatch.setattr(main_module, "direct_story_turn", fake_story)
    monkeypatch.setattr(main_module, "route_player_action", fake_route)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", fake_social)
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": created["world_state"].model_dump(mode="json"),
        "history": [], "player_action": "执行提议",
    })
    saved = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "执行提议", "request_id": "safe-outcome",
    })
    chapter = {"story_event": "事件待确认", "npc_interaction": "互动待确认",
               "faction_action": "势力行动待确认", "mixed": "行动结果待确认"}[kind]
    for response in (ephemeral, saved):
        assert response.status_code == 200, response.text
        result = response.json()
        turn = result["turn"]
        assert turn["chapter"] == chapter
        assert "尚未得到确认" in turn["narration"]
        assert turn["speaker_name"] == "旁白"
        assert turn["speaker_role"] == "状态结算"
        assert turn["choices"] == [{"id": "observe-after-unconfirmed", "label": "观察当前情况", "intent": "observe"}]
        assert turn["scene"]["background_location_id"] == result["world_state"]["current_location_id"]
        assert turn["scene"]["characters"] == []
        assert "门扉" not in turn["narration"]
        assert "所有目标" not in turn["dialogue"]
        assert not any(e["turn_index"] == 1 and e["event_type"] in {"story_event", "npc_interaction", "faction_action"}
                       for e in result["world_state"]["events"])
    assert ephemeral.json()["turn"] == saved.json()["turn"]
    assert client.get(f"/api/sessions/{sid}").json()["current_turn"] == saved.json()["turn"]
    assert draft.speaker_name == "虚构成功见证者"


@pytest.mark.parametrize("case", ["collision", "success", "failure", "background_replaced"])
def test_local_rule_acceptance_receipt_controls_saved_narrative(tmp_path, monkeypatch, case):
    import json
    from app import main as main_module
    from app.database import get_connection
    from app.repositories.sessions import create_session
    from app.schemas import WorldDefinition
    from app.services.decision_router import ActionRoute

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "local-receipt.db"))
    world = WorldDefinition.model_validate(_narrative_guard_interaction_world())
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {"energy": {"label": "Energy", "kind": "integer", "default": 40, "minimum": 0, "maximum": 100}},
        "actions": {"practice": {
            "label": "练习", "costs": [{"attribute": "energy", "op": "add", "value": -20}],
            "success_percent": 0 if case == "failure" else 100, "minutes": 30,
        }},
    }
    created = create_session(world, _narrative_guard_story_event_turn())
    sid = created["session_id"]
    initial = created["world_state"]
    if case == "collision":
        raw = initial.model_dump(mode="json")
        raw["events"].append({
            "id": "turn-1-rule-practice", "turn_index": 0, "summary": "旧行动成功",
            "event_type": "story_event", "day_index": initial.day_index,
            "minute_of_day": initial.minute_of_day,
        })
        with get_connection() as connection:
            connection.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?",
                               (json.dumps(raw), sid))

    async def route(_request, *, runtime_metadata=None):
        return ActionRoute(mode="local", reason="test", action_id="practice", action_label="练习")

    async def no_story(*args, **kwargs):
        pytest.fail("local rule route must not call story model")

    async def social(_world, _previous, state, _turn, *, runtime_metadata=None, dispatcher=None):
        if case == "background_replaced":
            state = state.model_copy(deep=True)
            event = next(e for e in state.events if e.id == "turn-1-rule-practice")
            event.source_action_id = "unrelated"
        return state, []

    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "direct_story_turn", no_story)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    response = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "练习", "request_id": "local-rule-receipt",
    })
    assert response.status_code == 200, response.text
    result = response.json()
    turn = result["turn"]
    events = [e for e in result["world_state"]["events"] if e["id"] == "turn-1-rule-practice"]
    assert len(events) == 1
    assert result["world_state"]["entity_attributes"]["character:lyra"]["energy"] == (40 if case == "collision" else 20)
    if case == "success":
        assert turn["chapter"] == "行动结算 · 练习"
        assert turn["narration"] == events[0]["summary"]
    else:
        assert turn["speaker_name"] == "旁白"
        assert turn["choices"][0]["id"] == "observe-after-unconfirmed"
        assert "旧行动成功" not in turn["narration"]
        assert ("未达成预期" if case == "failure" else "不能确认执行成功") in turn["narration"]
    assert client.get(f"/api/sessions/{sid}").json()["current_turn"] == turn


@pytest.mark.parametrize("case", [
    "success", "blocked", "failure", "invalid_target", "historical",
    "replaced", "removed", "partial",
])
def test_model_rule_outcome_uses_shared_receipts_in_both_apis(tmp_path, monkeypatch, case):
    import json
    from app import main as main_module
    from app.database import get_connection
    from app.repositories.sessions import create_session
    from app.schemas import Choice, ScenePlan, StoryDirectorOutput, StoryTurn, WorldDefinition
    from app.services import story_director
    from app.services.decision_router import ActionRoute
    from app.services.llm_client import ModelResult

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "model-rule.db"))
    world = WorldDefinition.model_validate(_narrative_guard_interaction_world())
    initial_energy = 5 if case == "blocked" else 40
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {
            "energy": {"label": "Energy", "kind": "integer", "default": initial_energy, "minimum": 0, "maximum": 100},
            "progress": {"label": "Progress", "kind": "integer", "default": 0, "minimum": 0, "maximum": 100},
        },
        "actions": {"practice": {
            "label": "练习", "conditions": [{"attribute": "energy", "op": "gte", "value": 20}],
            "costs": [{"attribute": "energy", "op": "add", "value": -20}],
            "success_effects": [{"attribute": "progress", "op": "add", "value": 10}],
            "failure_effects": [{"attribute": "progress", "op": "add", "value": 3}],
            "success_percent": 0 if case == "failure" else 100,
            "minutes": 30,
        }},
    }
    draft = StoryTurn(
        chapter="庆祝胜利", narration="目标已经全部实现。",
        speaker_name="虚构见证者", speaker_role="虚构身份", dialogue="没有任何失败。",
        choices=[Choice(id="claim", label="庆祝全部成果", intent="continue")],
        scene=ScenePlan(background_location_id="archive"),
    )
    proposal = {"action_id": "practice", "summary": "进行训练"}
    if case == "invalid_target":
        proposal["target_entity_id"] = "character:ghost"
    delta_payload = {"time_advance_minutes": 0, "rule_actions": [proposal]}
    if case == "partial":
        delta_payload["events"] = [
            {"id": "accepted-fact", "summary": "独立事实", "location_id": "harbor"},
            {"id": "rejected-fact", "summary": "未接受事实", "location_id": "missing"},
        ]
    output = StoryDirectorOutput.model_validate({"turn": draft.model_dump(), "state_delta": delta_payload})
    payload = output.model_dump_json()
    calls = []

    class FakeClient:
        configured = True

        async def complete(self, messages, **kwargs):
            calls.append(messages)
            return ModelResult(content=payload, model="mock-story", usage={
                "prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30,
            })

    async def route(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="test")

    async def social(_world, _previous, state, _turn, *, runtime_metadata=None, dispatcher=None):
        if case in {"replaced", "removed"}:
            state = state.model_copy(deep=True)
            if case == "replaced":
                next(e for e in state.events if e.id == "turn-1-rule-practice").source_action_id = "unrelated"
            else:
                state.events = [e for e in state.events if e.id != "turn-1-rule-practice"]
        return state, []

    monkeypatch.setattr(story_director, "OpenAICompatibleClient", FakeClient)
    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    created = create_session(world, _narrative_guard_story_event_turn())
    sid = created["session_id"]
    initial = created["world_state"]
    if case == "historical":
        raw = initial.model_dump(mode="json")
        raw["events"].append({
            "id": "turn-1-rule-practice", "turn_index": 0, "summary": "旧行动成功",
            "event_type": "story_event", "day_index": initial.day_index,
            "minute_of_day": initial.minute_of_day,
        })
        with get_connection() as connection:
            connection.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?", (json.dumps(raw), sid))
        from app.schemas import WorldState
        initial = WorldState.model_validate(raw)
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": initial.model_dump(mode="json"),
        "history": [], "player_action": "完成训练",
    })
    saved = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "完成训练", "request_id": "mock-rule",
    })
    assert len(calls) == 2
    settled = case not in {"blocked", "invalid_target", "historical"}
    for response in (ephemeral, saved):
        assert response.status_code == 200, response.text
        data = response.json()
        turn, state = data["turn"], data["world_state"]
        assert data["model"] == "mock-story"
        assert state["entity_attributes"]["character:lyra"] == {
            "energy": initial_energy - (20 if settled else 0),
            "progress": (3 if case == "failure" else 10) if settled else 0,
        }
        assert state["minute_of_day"] == initial.minute_of_day + (30 if settled else 0)
        assert state["model_usage_total_calls"] == 1
        events = [e for e in state["events"] if e["id"] == "turn-1-rule-practice"]
        assert len(events) == (1 if (settled and case != "removed") or case == "historical" else 0)
        if case == "historical":
            assert events[0]["turn_index"] == 0
            assert events[0]["summary"] == "旧行动成功"
        if case == "partial":
            assert any(e["summary"] == "独立事实" for e in state["events"])
            assert not any(e["summary"] == "未接受事实" for e in state["events"])
        if case == "success":
            assert turn["chapter"] == draft.chapter
            assert turn["narration"] == draft.narration
            assert turn["choices"][0]["id"] == "claim"
        else:
            assert turn["speaker_name"] == "旁白"
            assert turn["speaker_role"] == "状态结算"
            assert turn["choices"][0]["id"] == "observe-after-unconfirmed"
            assert turn["scene"]["background_location_id"] == state["current_location_id"]
            assert turn["scene"]["characters"] == []
            assert "全部实现" not in turn["narration"]
            assert "没有任何失败" not in turn["dialogue"]
            assert turn["chapter"] == (
                "行动未达成预期" if case == "failure" else
                "事件待确认" if case == "partial" else "规则行动待确认"
            )
    assert ephemeral.json()["turn"] == saved.json()["turn"]
    assert client.get(f"/api/sessions/{sid}").json()["current_turn"] == saved.json()["turn"]
