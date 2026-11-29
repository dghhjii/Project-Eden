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
