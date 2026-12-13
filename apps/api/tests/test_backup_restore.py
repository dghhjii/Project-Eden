import sqlite3

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _create_test_session() -> str:
    world = {
        "id": "backup-world",
        "title": "备份测试世界",
        "tagline": "用于验证本地备份。",
        "premise": "测试存档恢复。",
        "setting": "本机测试。",
        "protagonist_name": "莉雅",
        "protagonist_role": "引路人",
        "opening_narration": "港口的灯亮了。",
        "opening_line": "欢迎回来。",
        "choices": [{"id": "observe", "label": "观察港口", "intent": "observe"}],
        "world_bible": {
            "locations": [{"id": "harbor", "name": "港口", "description": "海边港口。"}],
            "characters": [{"id": "lyra", "name": "莉雅", "role": "引路人"}],
        },
    }
    opening = {
        "chapter": "序章",
        "narration": "港口的灯亮了。",
        "speaker_name": "莉雅",
        "speaker_role": "引路人",
        "dialogue": "欢迎回来。",
        "choices": [{"id": "observe", "label": "观察港口", "intent": "observe"}],
    }
    response = client.post(
        "/api/sessions",
        json={
            "world": world,
            "opening_turn": opening,
            "title": "备份测试存档",
            "source_text": "第一章 港口\n\n港口的灯火在海雾中闪烁。",
            "source_name": "港口故事.txt",
        },
    )
    assert response.status_code == 200
    return response.json()["session_id"]


def test_database_backup_restore_round_trip_preserves_saves_and_source_index(
    tmp_path, monkeypatch
) -> None:
    from app import main as main_module

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "eden.db"))
    env_path = tmp_path / ".env"
    env_path.write_text("LLM_API_KEY=keep-this-local-secret\n", encoding="utf-8")
    monkeypatch.setattr(main_module, "ENV_PATH", env_path)

    session_id = _create_test_session()
    backup = client.get("/api/system/backup")

    assert backup.status_code == 200
    assert backup.headers["content-type"].startswith("application/vnd.sqlite3")
    assert "project-eden-backup-" in backup.headers["content-disposition"]
    assert len(backup.content) > 0
    assert b"keep-this-local-secret" not in backup.content

    deleted = client.delete("/api/sessions/" + session_id)
    assert deleted.status_code == 200
    assert client.get("/api/sessions/" + session_id).status_code == 404

    restored = client.post(
        "/api/system/restore",
        content=backup.content,
        headers={"Content-Type": "application/vnd.sqlite3"},
    )
    assert restored.status_code == 200
    assert restored.json() == {"restored": True, "session_count": 1}

    loaded = client.get("/api/sessions/" + session_id)
    assert loaded.status_code == 200
    assert loaded.json()["title"] == "备份测试存档"
    assert loaded.json()["source_index"]["source_name"] == "港口故事.txt"
    assert env_path.read_text(encoding="utf-8") == "LLM_API_KEY=keep-this-local-secret\n"


def test_invalid_backup_is_rejected_without_changing_current_database(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "eden.db"))
    session_id = _create_test_session()

    response = client.post(
        "/api/system/restore",
        content=b"this is not a SQLite database",
        headers={"Content-Type": "application/vnd.sqlite3"},
    )

    assert response.status_code == 422
    assert client.get("/api/sessions/" + session_id).status_code == 200


def test_backup_from_a_newer_schema_is_rejected_without_replacing_current_data(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "eden.db"))
    session_id = _create_test_session()
    backup = client.get("/api/system/backup")
    assert backup.status_code == 200

    future_path = tmp_path / "future-schema.sqlite3"
    future_path.write_bytes(backup.content)
    connection = sqlite3.connect(str(future_path))
    connection.execute("PRAGMA user_version = 999")
    connection.commit()
    connection.close()

    response = client.post(
        "/api/system/restore",
        content=future_path.read_bytes(),
        headers={"Content-Type": "application/vnd.sqlite3"},
    )

    assert response.status_code == 422
    assert "版本不兼容" in response.json()["detail"]
    assert client.get("/api/sessions/" + session_id).status_code == 200


def test_oversized_backup_is_rejected(tmp_path, monkeypatch) -> None:
    from app import database as database_module
    from app import main as main_module

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "eden.db"))
    monkeypatch.setattr(database_module, "MAX_DATABASE_BACKUP_BYTES", 16)
    monkeypatch.setattr(main_module, "MAX_DATABASE_BACKUP_BYTES", 16)

    response = client.post(
        "/api/system/restore",
        content=b"x" * 17,
        headers={"Content-Type": "application/vnd.sqlite3"},
    )

    assert response.status_code == 413


def test_export_never_downloads_an_ordinary_backup_too_large_to_restore(tmp_path, monkeypatch):
    from app import database as database_module, main as main_module

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "ordinary.db"))
    sid = _create_test_session()  # No played turns, hence no protected audit rows.
    loaded = client.get(f"/api/sessions/{sid}").json()
    good = client.get("/api/system/backup")
    assert good.status_code == 200
    file_size = len(good.content)

    # Restore accepts an exact-boundary copy; export uses the same strict > check.
    monkeypatch.setattr(database_module, "MAX_DATABASE_BACKUP_BYTES", file_size)
    monkeypatch.setattr(main_module, "MAX_DATABASE_BACKUP_BYTES", file_size)
    assert client.get("/api/system/backup").status_code == 200
    assert client.post("/api/system/restore", content=good.content).status_code == 200

    monkeypatch.setattr(database_module, "MAX_DATABASE_BACKUP_BYTES", file_size - 1)
    monkeypatch.setattr(main_module, "MAX_DATABASE_BACKUP_BYTES", file_size - 1)
    refused = client.get("/api/system/backup")
    assert refused.status_code == 409
    assert "未生成文件" in refused.json()["detail"] and "原存档未改动" in refused.json()["detail"]
    assert "content-disposition" not in refused.headers
    assert client.post("/api/system/restore", content=good.content).status_code == 413
    assert client.get(f"/api/sessions/{sid}").json() == loaded
