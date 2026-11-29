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
        json={"world": world, "opening_turn": opening_turn, "title": "我的第一段旅程"},
    )
    assert created.status_code == 200
    session_id = created.json()["session_id"]

    first_load = client.get(f"/api/sessions/{session_id}")
    assert first_load.status_code == 200
    assert first_load.json()["world"]["title"] == "記憶海港"
    assert first_load.json()["turn_count"] == 0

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
