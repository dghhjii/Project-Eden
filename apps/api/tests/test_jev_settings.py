from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_jev_settings_store_key_without_returning_it(tmp_path, monkeypatch) -> None:
    from app import main as main_module

    env_path = tmp_path / ".env"
    monkeypatch.setattr(main_module, "ENV_PATH", env_path)
    # The settings endpoint writes directly to os.environ. Register every
    # key before deleting it, including keys initially absent on clean CI.
    # delenv(..., raising=False) alone does not track absent keys for undo.
    for key in ("JEV_API_KEY", "JEV_ENABLED", "JEV_MODEL"):
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)
    monkeypatch.setenv("LLM_BASE_URL", "https://gateway.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "unrelated-main-key")

    response = client.put(
        "/api/settings/jev",
        json={
            "enabled": True,
            "model": "typesafe/jev",
            "api_key": "jev-secret-do-not-return",
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["enabled"] is True
    assert payload["configured"] is True
    assert payload["api_key_source"] == "dedicated"
    assert "api_key" not in payload
    assert "jev-secret-do-not-return" not in response.text
    assert "jev-secret-do-not-return" in env_path.read_text(encoding="utf-8")
    assert __import__("os").environ["JEV_API_KEY"] == "jev-secret-do-not-return"


def test_jev_settings_can_reuse_official_command_code_provider_key(monkeypatch) -> None:
    monkeypatch.delenv("JEV_API_KEY", raising=False)
    monkeypatch.setenv("JEV_ENABLED", "true")
    monkeypatch.setenv("JEV_MODEL", "typesafe/jev")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.commandcode.ai/provider/v1")
    monkeypatch.setenv("LLM_API_KEY", "shared-command-code-key")

    response = client.get("/api/settings/jev")
    assert response.status_code == 200
    payload = response.json()
    assert payload["api_key_configured"] is True
    assert payload["api_key_source"] == "shared_command_code"
    assert payload["configured"] is True
    assert payload["endpoint"].endswith("/systemone")


def test_jev_connection_test_reports_usage_without_exposing_answer(monkeypatch) -> None:
    from app import main as main_module
    from app.services.jev_client import JevResult

    class FakeJevClient:
        available = True

        async def test_connection(self):
            return JevResult(
                answers={"connection_ok": {"type": "noul", "noul": 0.99}},
                model="typesafe/jev",
                usage={"input_tokens": 80, "output_tokens": 2},
            )

    monkeypatch.setattr(main_module, "JevClient", FakeJevClient)
    response = client.post("/api/settings/jev/test")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["model"] == "typesafe/jev"
    assert payload["input_tokens"] == 80
    assert payload["output_tokens"] == 2
    assert "0.99" not in response.text
