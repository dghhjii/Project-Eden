"""F5-H fixed synthetic lexical relevance judgments; no user text or provider."""
import json
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import CURRENT_SCHEMA_VERSION, create_database_backup, get_connection, restore_database_backup
from app.repositories.sessions import create_session, get_session
from app.repositories.sources import retrieve_source_context
from app.schemas import StoryTurn, WorldDefinition
from app.services import llm_client, story_director
from app.services.decision_router import ActionRoute
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.source_indexer import split_source_into_chunks
from test_completion_port import envelope
from test_world_bible import make_legacy_world

CORPUS = (
    "第一章 星港\r\n\r\nNova beacon transmits amber signals.\r\n\r\n"
    "Chapter II Workshop\r\n\r\nA renovation manual describes paint.\r\n\r\n"
    "第三章 回声\r\n\r\nNova beacon transmits amber signals.\r\n\r\n"
    "Chapter IV Observatory\r\n\r\nNova beacon unlocks a telescope.\r\n\r\n"
    "第五章 旧钥匙\r\n\r\n🗝 星蚀钥匙藏于密室。\r\n\r\n"
    "第六章 新钥匙\r\n\r\n星蚀钥匙已经交给守卫。\r\n\r\n"
    "第七章 異文\r\n\r\n星蝕鑰匙藏於鐘樓。\r\n\r\n"
    "第八章 闲谈\r\n\r\n我们可以看看一下，然后继续。"
)

@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "synthetic.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    def no_http(*args, **kwargs):
        pytest.fail("real provider HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)


def save(source, *, narration="开场", dialogue="你好"):
    world = WorldDefinition.model_validate(make_legacy_world())
    opening = StoryTurn(chapter="序章", narration=narration, speaker_name=world.protagonist_name,
                        speaker_role=world.protagonist_role, dialogue=dialogue)
    return create_session(world, opening, source_text=source, source_name="fixture.txt")["session_id"]


def exact(source, excerpts):
    for item in excerpts:
        assert 0 <= item.char_start < item.char_end <= len(source)
        assert item.char_end - item.char_start == len(item.content) <= 1400
        assert source[item.char_start:item.char_end] == item.content


# Relevance judgments are unique *passages*: duplicate chapter III is a
# redundant copy of chapter I, not another relevant passage. Exact lexical
# match to the query, not an arbitrary semantic truth judgment.
@pytest.mark.parametrize("query,expected", [
    ("Nova", [0, 3]),
    ("ＮＯＶＡ", [0, 3]),
    ("星蚀钥匙", [4, 5]),
    ("星蝕鑰匙", [6]),
    ("renovation", [1]),
    ("nova beacon", [0, 3]),
    ("我们可以看看一下然后继续", []),
    ("the and", []),
    ("", []),
    ("🗝", []),
    ("不存在的词项", []),
])
def test_fixed_corpus_relevance(query, expected):
    sid = save(CORPUS)
    found = retrieve_source_context(sid, query)
    actual = [item.chunk_index for item in found]
    exact(CORPUS, found)
    tp = len(set(actual) & set(expected))
    fp, fn = len(actual) - tp, len(expected) - tp
    print(f"F5-H fixture {query!r}: hits={actual}; TP={tp} FP={fp} FN={fn}")
    assert actual == expected
    assert fp == fn == 0
    assert retrieve_source_context(sid, query) == found


def test_overlap_redundancy_does_not_hide_independent_evidence():
    # First occurrence is entirely in the 120-character overlap.
    source = "第一章\n\n" + "甲"*1320 + "星蚀钥匙" + "乙"*600 + "\n\n第二章\n\n星蚀钥匙"
    sid = save(source)
    result = retrieve_source_context(sid, "星蚀钥匙")
    exact(source, result)
    assert [item.chunk_index for item in result] == [0, 2]
    assert result[0].char_start < result[1].char_start
    # Distinct matching evidence outside the shared overlap is retained.
    source2 = "第一章\n\n" + "星蚀钥匙" + "甲"*1396 + "乙"*120 + "星蚀钥匙"
    sid2 = save(source2)
    result2 = retrieve_source_context(sid2, "星蚀钥匙")
    exact(source2, result2)
    assert [item.chunk_index for item in result2] == [0, 1]


def test_bounds_ties_and_exact_coordinates():
    source = "\r\n".join(f"Chapter {i}\r\n\r\n{'x'*1300} Nova {i} 🗝\r\n" for i in range(1, 7))
    sid = save(source)
    result = retrieve_source_context(sid, "nova", limit=999)
    assert [item.chunk_index for item in result] == [0, 1, 2]
    exact(source, result)
    assert retrieve_source_context(sid, "nova", limit=1) == result[:1]
    # Existing lower clamp remains 1, not an undocumented new API.
    assert retrieve_source_context(sid, "nova", limit=0) == result[:1]
    assert retrieve_source_context(sid, "x" * 10000) == []
    chunks, count = split_source_into_chunks(source)
    assert count == 6
    assert len(chunks) == 6
    assert all(source[c["char_start"]:c["char_end"]] == c["content"] for c in chunks)


def test_corrupt_chunk_cannot_be_sent_as_original_evidence():
    sid = save(CORPUS)
    with get_connection() as c:
        c.execute("UPDATE source_chunks SET char_start=char_start+1 WHERE session_id=? AND chunk_index=0", (sid,))
        c.execute("UPDATE source_chunks SET content='Nova fabricated' WHERE session_id=? AND chunk_index=3", (sid,))
    result = retrieve_source_context(sid, "nova")
    exact(CORPUS, result)
    assert [item.chunk_index for item in result] == [2]


def test_old_v5_index_is_reused_and_other_saves_are_isolated(tmp_path, monkeypatch):
    sid = save(CORPUS)
    other = save("Chapter 1\n\nNova private unrelated text.")
    empty = save("")
    with get_connection() as c:
        before = [tuple(r) for r in c.execute("SELECT * FROM source_chunks ORDER BY session_id,chunk_index")]
    old = tmp_path / "old-v5.db"
    old.write_bytes(create_database_backup())
    with closing(sqlite3.connect(old)) as c:
        c.execute("PRAGMA journal_mode=DELETE")
        for column in ("graded_audit_json", "graded_audit_action_id", "graded_audit_commitment",
                     "contest_audit_json", "contest_audit_action_id", "contest_audit_commitment",
                     "composition_audit_json", "composition_audit_action_id",
                     "composition_audit_commitment",
                     "accepted_state_commitment"):
            c.execute(f"ALTER TABLE session_turns DROP COLUMN {column}")
        c.execute("DROP TABLE world_reviews")
        c.execute("PRAGMA user_version=5")
        c.commit()
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "restored.db"))
    assert restore_database_backup(old.read_bytes()) == 3
    assert get_session(sid)["source_index"].chapter_count == 8
    assert [x.chunk_index for x in retrieve_source_context(sid, "Nova")] == [0, 3]
    assert "private unrelated" in retrieve_source_context(other, "Nova")[0].content
    assert retrieve_source_context(empty, "Nova") == []
    with get_connection() as c:
        assert [tuple(r) for r in c.execute("SELECT * FROM source_chunks ORDER BY session_id,chunk_index")] == before
        assert c.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION


def test_saved_turn_preserves_current_action_and_dynamic_prompt(monkeypatch):
    source = "Chapter 1\n\nNOVACODE opens the vault.\n\nChapter 2\n\nDISTRACTOR is a painting."
    sid = save(source, narration="DISTRACTOR "*130, dialogue="DISTRACTOR "*130)
    calls = []
    turn = StoryTurn(chapter="新章", narration="记录。", speaker_name="莉雅", speaker_role="引路人", dialogue="继续。")
    fake = MockDeepSeekClient([envelope(json.dumps({"turn": turn.model_dump(mode="json"), "state_delta": {}}, ensure_ascii=False)) for _ in range(2)])
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, **kwargs):
        calls.append(request)
        return ActionRoute(mode="deepseek", reason="no_unambiguous_local_rule", disposition="display")
    async def social(world, previous, state, turn_index, **kwargs):
        return state, []
    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    client = TestClient(main_module.app)
    for action in ("NOVACODE", "继续"):
        response = client.post(f"/api/sessions/{sid}/turns", json={"player_action": action})
        assert response.status_code == 200, response.text
    assert len(fake.calls) == 2
    assert calls[0].source_context[0].chunk_index == 0
    assert calls[1].source_context[0].chunk_index == 0  # recent action fallback
    for req in calls:
        exact(source, req.source_context)
        assert len(req.source_context) <= 3
    for i, call in enumerate(fake.calls):
        messages = call.messages
        assert messages[3]["content"].startswith("RETRIEVED NOVEL SOURCE")
        assert json.loads(messages[3]["content"].split("\n", 1)[1]) == [x.model_dump(mode="json") for x in calls[i].source_context]
    assert fake.calls[0].messages[:2] == fake.calls[1].messages[:2]
    assert get_session(sid)["turn_count"] == 2


def test_context_is_tie_break_or_fallback_not_extra_unrelated_hits():
    sid = save("Chapter I\n\nNova signals.\n\nChapter II\n\nNova opens a telescope.\n\nChapter III\n\nDISTRACTOR paintings.")
    assert [x.chunk_index for x in retrieve_source_context(sid, "Nova", context="telescope DISTRACTOR")] == [1, 0]
    assert [x.chunk_index for x in retrieve_source_context(sid, "继续", context="telescope")] == [1]
    assert retrieve_source_context(sid, "继续", context="the and") == []


def test_index_chunk_cap_and_heading_scopes(monkeypatch):
    from app.services import source_indexer
    monkeypatch.setattr(source_indexer, "MAX_SOURCE_CHUNKS", 3)
    source = "前置正文\r\n\r\n# 序章\r\n\r\n甲"*1 + "。" + "乙"*2800 + "\r\n\r\nChapter II\r\n\r\n独立的末章"
    chunks, count = split_source_into_chunks(source)
    assert count == 2
    assert len(chunks) == 3
    assert [x["chunk_index"] for x in chunks] == [0, 1, 2]
    assert chunks[0]["chapter_title"] == "正文"
    assert all(x["chapter_title"] == "序章" for x in chunks[1:])
    assert all(source[x["char_start"]:x["char_end"]] == x["content"] for x in chunks)
