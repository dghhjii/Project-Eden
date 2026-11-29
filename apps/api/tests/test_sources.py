from app.database import get_connection
from app.repositories.sources import retrieve_source_context, store_source_document


def _create_session_with_source(tmp_path, monkeypatch, source_text: str) -> str:
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "source-index.db"))
    session_id = "session-source-test"
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO worlds (id, title, world_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("world-source-test", "测试世界", "{}", "now", "now"),
        )
        connection.execute(
            """
            INSERT INTO game_sessions (
                id, world_id, title, current_turn_json, history_json,
                turn_count, world_state_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, '[]', 0, '{}', ?, ?)
            """,
            (session_id, "world-source-test", "测试存档", "{}", "now", "now"),
        )
        summary = store_source_document(
            connection, session_id, "星海档案馆.txt", source_text
        )
    assert summary is not None
    return session_id


def test_source_document_is_indexed_and_retrieved_by_relevant_chapter(
    tmp_path, monkeypatch
) -> None:
    source = (
        "第一章 港口\n\n"
        "港口的灯火在海雾中闪烁，商人们交换古老的航海图。\n\n"
        "第二章 星蚀之门\n\n"
        "星蚀之门的密码是七枚银色星石，只有月光照到石阶时才能看见。"
    )
    session_id = _create_session_with_source(tmp_path, monkeypatch, source)

    excerpts = retrieve_source_context(session_id, "星蚀之门的密码和银色星石")

    assert excerpts
    assert excerpts[0].chapter_title == "第二章 星蚀之门"
    assert "七枚银色星石" in excerpts[0].content
    assert source[excerpts[0].char_start:excerpts[0].char_end] == excerpts[0].content


def test_source_index_cascades_when_save_is_deleted(tmp_path, monkeypatch) -> None:
    source = "第一章\n\n" + ("旧档案记录。" * 100)
    session_id = _create_session_with_source(tmp_path, monkeypatch, source)

    with get_connection() as connection:
        connection.execute("DELETE FROM game_sessions WHERE id = ?", (session_id,))
        document_count = connection.execute(
            "SELECT COUNT(*) FROM source_documents WHERE session_id = ?",
            (session_id,),
        ).fetchone()[0]
        chunk_count = connection.execute(
            "SELECT COUNT(*) FROM source_chunks WHERE session_id = ?",
            (session_id,),
        ).fetchone()[0]

    assert document_count == 0
    assert chunk_count == 0
