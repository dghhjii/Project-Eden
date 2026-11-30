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
        json={"player_action": "仔細觀察記憶交易所"},
    )
    assert turn_response.status_code == 200
    assert turn_response.json()["model"] == "local-fallback"
    assert turn_response.json()["turn_index"] == 1

    resumed = client.get(f"/api/sessions/{session_id}")
    assert resumed.status_code == 200
    assert resumed.json()["turn_count"] == 1
    assert resumed.json()["history"] == ["仔細觀察記憶交易所"]
    assert resumed.json()["current_turn"]["speaker_name"] == "莉雅"
    assert resumed.json()["world_state"]["turn_index"] == 1
    assert len(resumed.json()["world_state"]["events"]) == 2
    assert len(resumed.json()["world_state"]["npc_memories"]) == 2
    assert resumed.json()["world_state"]["npc_memories"][-1]["character_id"] == "lyra"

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
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_CHAT_COMPLETIONS_PATH", raising=False)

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
