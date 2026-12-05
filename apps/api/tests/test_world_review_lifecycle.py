"""F5-G real review API with fake completion and disposable SQLite only."""
import asyncio
import copy
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.domain.world_review import world_digest, digest_text, WorldReviewReceipt
from app.repositories import sessions
from app.schemas import WorldDefinition
from app.services import llm_client, world_compiler, world_review
from app.services.mock_deepseek_client import MockDeepSeekClient
from test_completion_port import envelope
from test_world_bible import make_legacy_world


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "review.db"))
    monkeypatch.setattr(main_module, "review_workspace", world_review.ReviewWorkspace())
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)
    return TestClient(main_module.app, raise_server_exceptions=False)


def draft(title="港口"):
    world = make_legacy_world()
    world["title"] = title
    world["world_bible"] = {
        "rules": [{"id": "r", "title": "潮汐", "description": "港口开放",
                   "provenance": {"source_kind": "source_fact", "source_excerpt": "港口开放"}}],
        "review_candidates": {"schema_version": 1, "conflicts": [{
            "question": "是否开放", "sides": [
                {"direction": "affirm", "proposition": "开放",
                 "provenance": {"source_kind": "source_fact", "source_excerpt": "港口开放"}},
                {"direction": "deny", "proposition": "关闭",
                 "provenance": {"source_kind": "source_fact", "source_excerpt": "港口关闭"}}
            ]}], "unknowns": []},
    }
    return world


def install_mock(monkeypatch, *worlds, disabled=False):
    mock = MockDeepSeekClient([envelope(json.dumps({
        "world": world, "extraction": {"schema_version": 1, "reports": []}
    }, ensure_ascii=False)) for world in worlds], configured=not disabled)
    monkeypatch.setattr(world_compiler, "OpenAICompatibleClient", lambda: mock)
    return mock


def compile_draft(api, *, prior=None, source="港口开放。港口关闭。", prompt="fixture"):
    payload = {"prompt": prompt, "source_text": source, "source_name": "原文.txt" if source.strip() else ""}
    if prior:
        payload.update(draft_id=prior["draft_id"], expected_revision_id=prior["revision"]["revision_id"])
    return api.post("/api/worlds/review/compile", json=payload)


def edit(api, prior, world):
    return api.post("/api/worlds/review/" + prior["draft_id"] + "/edit",
                    json={"expected_revision_id": prior["revision"]["revision_id"], "world": world})


def confirm(api, prior, **overrides):
    payload = {"expected_revision_id": prior["revision"]["revision_id"], "confirmed": True}
    payload.update(overrides)
    return api.post("/api/worlds/review/" + prior["draft_id"] + "/confirm", json=payload)


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def counts():
    with get_connection() as connection:
        return tuple(connection.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                     for table in ("worlds", "world_reviews", "game_sessions", "source_documents", "source_chunks"))


def receipt(api, sid):
    return ok(api.get("/api/sessions/" + sid + "/world-review"))


def test_actual_compile_edit_recompile_confirm_immutable_snapshot(api, monkeypatch):
    mock = install_mock(monkeypatch, draft(), draft("修订设定"), draft("新草稿"))
    first = ok(compile_draft(api))
    assert first["status"] == "pending_review"
    assert first["revision"]["number"] == 1
    assert first["revision"]["parent_revision_id"] is None
    assert first["candidates"]["review_candidates"]["conflicts"][0]["status"] == "unresolved"
    assert first["candidates"]["review_candidates"]["conflicts"][0]["sides"][0]["provenance"]["semantic_support"] == "not_verified"
    assert first["candidates"]["extraction"]["candidate_count"] == 0
    assert counts() == (0, 0, 0, 0, 0)
    second = ok(compile_draft(api, prior=first, source="新港口开放。", prompt="修改设定"))
    assert second["draft_id"] == first["draft_id"]
    assert second["history"][0] == first["revision"]
    assert second["revision"]["number"] == 2 and second["revision"]["origin"] == "recompile"
    assert second["revision"]["parent_revision_id"] == first["revision"]["revision_id"]
    assert second["revision"]["source_sha256"] == digest_text("新港口开放。")
    assert first["revision"]["source_sha256"] != second["revision"]["source_sha256"]
    assert confirm(api, first).status_code == 409
    edited = copy.deepcopy(second["world"])
    edited["title"] = "手动修正"
    edited["world_bible"]["rules"][0]["provenance"]["source_excerpt"] = "不存在"
    third = ok(edit(api, second, edited))
    assert third["revision"]["origin"] == "manual_edit"
    assert third["history"][:2] == second["history"]
    assert third["revision"]["parent_revision_id"] == second["revision"]["revision_id"]
    assert third["revision"]["input_sha256"] == second["revision"]["input_sha256"]
    assert third["world"]["title"] == "手动修正"
    assert third["candidates"]["previous_model_candidates_invalidated"]
    assert third["candidates"]["entity_groups"] is None
    assert third["candidates"]["review_candidates"]["conflicts"] == []
    assert third["world"]["world_bible"]["rules"][0]["provenance"]["source_kind"] == "inference"
    assert third["revision"]["world_sha256"] == world_digest(WorldDefinition.model_validate(third["world"]))
    assert edit(api, second, edited).status_code == 409
    assert confirm(api, third, confirmed=False).status_code == 409
    assert confirm(api, third, confirmed="true").status_code == 422
    assert confirm(api, third, world=edited).status_code == 422
    assert counts() == (0, 0, 0, 0, 0)
    saved = ok(confirm(api, third))
    assert saved["world"] == third["world"]
    assert saved["opening_turn"]["narration"] == third["world"]["opening_narration"]
    assert saved["world_state"]["turn_index"] == 0
    assert saved["review"]["confirmed_revision_id"] == third["revision"]["revision_id"]
    assert saved["review"]["history"] == third["history"]
    assert saved["source_index"]["source_name"] == "原文.txt"
    sid = saved["session_id"]
    assert receipt(api, sid) == {"status": "user_confirmed", "review": saved["review"]}
    assert ok(api.get("/api/sessions/" + sid))["world"] == third["world"]
    assert confirm(api, third).status_code == 409
    before = counts()
    another = ok(compile_draft(api))
    assert another["draft_id"] != first["draft_id"]
    assert counts() == before
    assert ok(api.get("/api/sessions/" + sid))["world"] == third["world"]
    assert len(mock.calls) == 3


def test_legacy_api_compatible_and_cannot_share_reviewed_world(api, monkeypatch):
    install_mock(monkeypatch, draft(), draft())
    legacy_compile = ok(api.post("/api/worlds/compile", json={"prompt": "fixture"}))
    assert set(legacy_compile) == {"world", "model", "cache"}
    reviewed = ok(confirm(api, ok(compile_draft(api))))
    world = copy.deepcopy(reviewed["world"])
    world["id"] = reviewed["world_id"]
    # New optional locator requires matching source; an old coordinate-free
    # world still uses the original explicit unreviewed-create contract.
    payload = {"world": world, "opening_turn": reviewed["opening_turn"],
               "review_receipt": reviewed["review"]}
    assert api.post("/api/sessions", json=payload).status_code == 422
    payload["source_text"] = "港口开放。港口关闭。"
    payload["source_name"] = "原文.txt"
    legacy = ok(api.post("/api/sessions", json=payload))
    assert set(legacy) == {"session_id", "world_id", "created_at", "world_state", "source_index"}
    assert legacy["world_id"] != reviewed["world_id"]
    assert receipt(api, legacy["session_id"]) == {"status": "legacy_unreviewed", "review": None}
    assert receipt(api, reviewed["session_id"])["review"] == reviewed["review"]
    assert ok(api.get("/api/sessions/" + reviewed["session_id"]))["world"] == reviewed["world"]


def test_confirm_rollback_and_retry_after_source_failure(api, monkeypatch):
    install_mock(monkeypatch, draft())
    pending = ok(compile_draft(api))
    original = sessions.store_source_document
    def fail_after_insert(*args, **kwargs):
        original(*args, **kwargs)
        raise sqlite3.IntegrityError("fixture failure")
    monkeypatch.setattr(sessions, "store_source_document", fail_after_insert)
    assert confirm(api, pending).status_code == 500
    assert counts() == (0, 0, 0, 0, 0)
    monkeypatch.setattr(sessions, "store_source_document", original)
    saved = ok(confirm(api, pending))
    assert counts()[:4] == (1, 1, 1, 1)
    assert receipt(api, saved["session_id"])["review"] == saved["review"]


def test_backup_restore_validates_receipt_and_invalidates_pending_versions(api, monkeypatch, tmp_path):
    install_mock(monkeypatch, draft(), draft())
    saved = ok(confirm(api, ok(compile_draft(api))))
    pending = ok(compile_draft(api, source=""))
    sid = saved["session_id"]
    backup = api.get("/api/system/backup").content
    assert ok(api.post("/api/system/restore", content=backup)) == {"restored": True, "session_count": 1}
    assert confirm(api, pending).status_code == 409
    assert receipt(api, sid)["review"] == saved["review"]
    bad = tmp_path / "bad-review.db"
    bad.write_bytes(backup)
    # A standalone uploaded file must contain the modified bytes, not a WAL
    # sidecar left beside the disposable fixture.
    from contextlib import closing
    with closing(sqlite3.connect(bad)) as connection:
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute("UPDATE source_documents SET source_text='tampered'")
        connection.commit()
        assert connection.execute("SELECT source_text FROM source_documents").fetchone()[0] == "tampered"
    assert api.post("/api/system/restore", content=bad.read_bytes()).status_code == 422
    assert receipt(api, sid)["review"] == saved["review"]
    assert ok(api.delete("/api/sessions/" + sid))["deleted"]
    assert counts() == (0, 0, 0, 0, 0)
    assert ok(api.post("/api/system/restore", content=backup))["session_count"] == 1
    assert receipt(api, sid)["review"] == saved["review"]


def test_recompile_cas_across_await_and_double_confirmation(api, monkeypatch):
    mock = install_mock(monkeypatch, draft(), draft("慢修订"))
    first = ok(compile_draft(api))
    entered, release = threading.Event(), threading.Event()
    original = mock.complete
    async def delayed(*args, **kwargs):
        entered.set()
        if not await asyncio.to_thread(release.wait, 10):
            raise RuntimeError("test synchronization failed")
        return await original(*args, **kwargs)
    monkeypatch.setattr(mock, "complete", delayed)
    with ThreadPoolExecutor(max_workers=2) as executor:
        future = executor.submit(compile_draft, api, prior=first)
        try:
            assert entered.wait(5)
            edited = copy.deepcopy(first["world"])
            edited["title"] = "先提交手动版"
            second = ok(edit(api, first, edited))
        finally:
            release.set()
        assert future.result(timeout=10).status_code == 409
        results = list(executor.map(lambda _: confirm(api, second), range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert counts()[:4] == (1, 1, 1, 1)


def test_fallback_review_expiry_and_manual_identity_guard(api, monkeypatch):
    install_mock(monkeypatch, disabled=True)
    first = ok(compile_draft(api, source=""))
    assert first["candidates"]["review_candidates"]["report_status"] == "not_reported"
    assert first["candidates"]["provenance_bindings"] == []
    changed = copy.deepcopy(first["world"])
    changed["id"] = "different"
    assert edit(api, first, changed).status_code == 409
    assert confirm(api, first, expected_revision_id="a"*32).status_code == 409
    ws = main_module.review_workspace
    from dataclasses import replace
    ws.drafts[first["draft_id"]] = replace(ws.drafts[first["draft_id"]], expires_at=0)
    assert confirm(api, first).status_code == 409
    assert counts() == (0, 0, 0, 0, 0)
    fresh = ok(compile_draft(api, source=""))
    saved = ok(confirm(api, fresh))
    assert saved["source_index"] is None
    assert counts() == (1, 1, 1, 0, 0)


def test_review_receipt_rejects_noncurrent_or_broken_lineage(api, monkeypatch):
    install_mock(monkeypatch, draft(), draft())
    first = ok(compile_draft(api))
    second = ok(compile_draft(api, prior=first))
    saved = ok(confirm(api, second))
    raw = copy.deepcopy(saved["review"])
    raw["history"][1]["parent_revision_id"] = "a"*32
    with pytest.raises(ValueError):
        WorldReviewReceipt.model_validate_json(json.dumps(raw))
    raw = copy.deepcopy(saved["review"])
    raw["confirmed_revision_id"] = raw["history"][0]["revision_id"]
    with pytest.raises(ValueError):
        WorldReviewReceipt.model_validate_json(json.dumps(raw))
    with get_connection() as connection:
        connection.execute("UPDATE worlds SET world_json=json_set(world_json,'$.title','tampered') WHERE id=?", (saved["world_id"],))
    assert api.get("/api/sessions/" + saved["session_id"]).status_code == 409


def test_discard_is_version_scoped_and_does_not_touch_saves(api, monkeypatch):
    install_mock(monkeypatch, draft(), draft(), draft())
    saved = ok(confirm(api, ok(compile_draft(api))))
    first = ok(compile_draft(api))
    second = ok(compile_draft(api, prior=first))
    url = "/api/worlds/review/" + first["draft_id"] + "/discard"
    assert api.post(url, json={"expected_revision_id": first["revision"]["revision_id"]}).status_code == 409
    assert ok(api.post(url, json={"expected_revision_id": second["revision"]["revision_id"]})) == {"discarded": True}
    assert confirm(api, second).status_code == 409
    assert counts()[:4] == (1, 1, 1, 1)
    assert receipt(api, saved["session_id"])["review"] == saved["review"]


def test_restore_between_confirmation_precheck_and_repository_write(api, monkeypatch):
    install_mock(monkeypatch, draft())
    pending = ok(compile_draft(api))
    backup = api.get("/api/system/backup").content
    from app.database import restore_database_backup
    original = world_review.create_session
    def restore_first(*args, **kwargs):
        restore_database_backup(backup)
        return original(*args, **kwargs)
    monkeypatch.setattr(world_review, "create_session", restore_first)
    assert confirm(api, pending).status_code == 409
    assert counts() == (0, 0, 0, 0, 0)
    assert confirm(api, pending).status_code == 409


@pytest.mark.parametrize("kind", ["capacity", "history"])
def test_review_workspace_limits_before_provider_call(api, monkeypatch, kind):
    monkeypatch.setattr(world_review, "MAX_DRAFTS", 1)
    monkeypatch.setattr(world_review, "MAX_REVIEW_REVISIONS", 1)
    mock = install_mock(monkeypatch, draft())
    first = ok(compile_draft(api))
    response = compile_draft(api, prior=first if kind == "history" else None)
    assert response.status_code == 409
    assert len(mock.calls) == 1
    assert counts() == (0, 0, 0, 0, 0)
    assert ok(confirm(api, first))["review"]["confirmed_revision_id"] == first["revision"]["revision_id"]


def test_explicit_story_result_rules_can_be_reviewed_but_model_claims_are_ignored(api, monkeypatch):
    world = draft()
    world["world_bible"]["story_result_rules"] = {"untrusted": "malformed model claim"}
    world["world_bible"]["story_anchor_links"] = {"untrusted": "malformed model claim"}
    install_mock(monkeypatch, world)
    first = ok(compile_draft(api))
    assert first["world"]["world_bible"]["story_result_rules"] == []
    assert first["world"]["world_bible"]["story_anchor_links"] == []
    edited = copy.deepcopy(first["world"])
    characters = edited["world_bible"]["characters"]
    for index in range(2):
        characters.append({
            "id": "result-npc-" + str(index), "name": "结局测试人物" + str(index),
            "goals": [{"id": "goal", "title": "测试目标", "description": "独立目标"}],
        })
    rule = {"id": "result", "title": "公开结果", "scope": "global", "conditions": [
        {"character_id": "result-npc-0", "goal_id": "goal", "status": "completed"},
        {"character_id": "result-npc-1", "goal_id": "goal", "status": "failed"},
    ]}
    edited["world_bible"]["story_result_rules"] = [rule]
    hook_id = edited["world_bible"]["story_hooks"][0]["id"]
    link = {"kind": "story_hook", "anchor_id": hook_id, "character_id": "result-npc-0", "goal_id": "goal"}
    edited["world_bible"]["story_anchor_links"] = [link]
    invalid_link = copy.deepcopy(edited)
    invalid_link["world_bible"]["story_anchor_links"][0]["anchor_id"] = "unknown"
    assert edit(api, first, invalid_link).status_code == 422
    invalid = copy.deepcopy(edited)
    invalid["world_bible"]["story_result_rules"][0]["conditions"][1]["goal_id"] = "unknown"
    assert edit(api, first, invalid).status_code == 422
    # The authored anchor and result owner must survive ID normalization.
    # A longer ID is valid in the input schema but would be truncated.
    changed = copy.deepcopy(edited)
    long_id = "x" * 50
    changed["world_bible"]["characters"][-2]["id"] = long_id
    changed["world_bible"]["story_result_rules"][0]["conditions"][0]["character_id"] = long_id
    changed["world_bible"]["story_anchor_links"][0]["character_id"] = long_id
    assert edit(api, first, changed).status_code == 409
    # Failed normalization must not consume the current review revision.
    pending = ok(edit(api, first, edited))
    assert pending["world"]["world_bible"]["story_result_rules"] == [rule]
    assert pending["world"]["world_bible"]["story_anchor_links"] == [link]
    saved = ok(confirm(api, pending))
    assert saved["opening_turn"]["story_result"] is None
    loaded_bible = ok(api.get("/api/sessions/" + saved["session_id"]))["world"]["world_bible"]
    assert loaded_bible["story_result_rules"] == [rule]
    assert loaded_bible["story_anchor_links"] == [link]


def test_objective_check_requires_explicit_review(api, monkeypatch):
    from test_objective_resolution import mechanics

    source = draft()
    source["world_bible"]["mechanics"] = mechanics()
    install_mock(monkeypatch, source)
    first = ok(compile_draft(api))
    assert "practice" not in first["world"]["world_bible"]["mechanics"].get("actions", {})
    edited = copy.deepcopy(first["world"])
    edited["world_bible"]["mechanics"] = mechanics()
    invalid = copy.deepcopy(edited)
    invalid["world_bible"]["mechanics"]["attributes"]["aptitude"]["unit"] = "other"
    assert edit(api, first, invalid).status_code == 409
    reviewed = ok(edit(api, first, edited))
    saved = ok(confirm(api, reviewed))
    assert saved["world"]["world_bible"]["mechanics"]["actions"]["practice"]["objective_check"]["difficulty"] == 72
    assert ok(api.get("/api/sessions/" + saved["session_id"]))["world"] == saved["world"]


@pytest.mark.parametrize("kind", ["progress", "production"])
def test_objective_work_requires_explicit_review(api, monkeypatch, kind):
    from test_objective_work import mechanics

    source = draft()
    source["world_bible"]["mechanics"] = mechanics(kind)
    install_mock(monkeypatch, source)
    first = ok(compile_draft(api))
    assert "practice" not in first["world"]["world_bible"]["mechanics"].get("actions", {})
    edited = copy.deepcopy(first["world"])
    edited["world_bible"]["mechanics"] = mechanics(kind)
    invalid = copy.deepcopy(edited)
    invalid["world_bible"]["mechanics"]["attributes"]["energy"]["unit"] = "other"
    assert edit(api, first, invalid).status_code == 409
    reviewed = ok(edit(api, first, edited))
    saved = ok(confirm(api, reviewed))
    assert saved["world"]["world_bible"]["mechanics"]["actions"]["practice"]["objective_work"]["kind"] == kind


def test_objective_contest_requires_fixed_reviewed_counterpart(api, monkeypatch):
    from test_objective_contest import mechanics

    source = draft()
    source["world_bible"]["mechanics"] = mechanics()
    install_mock(monkeypatch, source)
    first = ok(compile_draft(api))
    assert "practice" not in first["world"]["world_bible"]["mechanics"].get("actions", {})
    edited = copy.deepcopy(first["world"])
    candidates = [c for c in edited["world_bible"]["characters"]
                  if c["name"] != edited["protagonist_name"]]
    if not candidates:
        edited["world_bible"]["characters"].append(
            {"id": "contest-rival", "name": "竞赛对手", "role": "虚构竞赛参与者"})
        counterpart = "contest-rival"
    else:
        counterpart = candidates[0]["id"]
    edited["world_bible"]["mechanics"] = mechanics(target_character_id=counterpart)
    invalid = copy.deepcopy(edited)
    invalid["world_bible"]["mechanics"]["actions"]["practice"]["objective_contest"]["target_character_id"] = "missing-target"
    assert edit(api, first, invalid).status_code == 409
    invalid = copy.deepcopy(edited)
    invalid["world_bible"]["mechanics"]["attributes"]["match_score"]["unit"] = "other"
    assert edit(api, first, invalid).status_code == 409
    reviewed = ok(edit(api, first, edited))
    saved = ok(confirm(api, reviewed))
    assert saved["world"]["world_bible"]["mechanics"]["actions"]["practice"]["objective_contest"]["target_character_id"] == counterpart
    assert ok(api.get("/api/sessions/" + saved["session_id"]))["world"] == saved["world"]


def test_gated_work_requires_explicit_review(api, monkeypatch):
    from test_objective_work import gated_mechanics
    source = draft()
    source["world_bible"]["mechanics"] = gated_mechanics()
    install_mock(monkeypatch, source)
    first = ok(compile_draft(api))
    assert "practice" not in first["world"]["world_bible"]["mechanics"].get("actions", {})
    edited = copy.deepcopy(first["world"])
    edited["world_bible"]["mechanics"] = gated_mechanics()
    invalid = copy.deepcopy(edited)
    invalid["world_bible"]["mechanics"]["actions"]["practice"]["objective_work_gate"]["unit"] = "other"
    assert edit(api, first, invalid).status_code == 409
    reviewed = ok(edit(api, first, edited))
    saved = ok(confirm(api, reviewed))
    assert saved["world"]["world_bible"]["mechanics"]["actions"]["practice"]["objective_work_gate"]["difficulty"] == 6


def test_allocation_gate_without_real_definition_rejected_at_review(api, monkeypatch):
    from test_objective_resolution import check_config, mechanics
    config = mechanics()
    config["actions"] = {"opportunity_missing": {
        "label": "领取", "minutes": 0, "objective_allocation_gate": check_config()}}
    source = draft()
    source["world_bible"]["mechanics"] = config
    install_mock(monkeypatch, source)
    first = ok(compile_draft(api))
    assert "opportunity_missing" not in first["world"]["world_bible"]["mechanics"].get("actions", {})
    edited = copy.deepcopy(first["world"])
    edited["world_bible"]["mechanics"] = config
    assert edit(api, first, edited).status_code == 409


def test_ure04_literal_parameter_binding_is_reviewed_and_frozen(api, monkeypatch):
    from test_objective_resolution import mechanics
    from app.repositories.sessions import get_session
    from app.domain.source_provenance import validate_world_source_spans
    from app.schemas import GameTurnRequest
    from app.services.prompt_builder import build_story_messages

    text = "港口开放。资格审核采用七十二点作为门槛。港口关闭。"
    quote = "资格审核采用七十二点作为门槛"
    start = text.index(quote)
    config = mechanics(parameter_source="reviewed_setting")
    action = config["actions"]["practice"]
    action["objective_parameter_evidence"] = [{
        "parameter_path": "objective_check.difficulty", "value": 72,
        "source_span": {"char_start": start, "char_end": start + len(quote)}}]
    source = draft()
    source["world_bible"]["mechanics"] = config
    install_mock(monkeypatch, source)
    first = ok(compile_draft(api, source=text))
    assert "practice" not in first["world"]["world_bible"]["mechanics"].get("actions", {})
    edited = copy.deepcopy(first["world"])
    edited["world_bible"]["mechanics"] = config
    for fault in ("changed_value", "wrong_path", "duplicate", "outside", "stale_digest", "curated"):
        invalid = copy.deepcopy(edited)
        rule = invalid["world_bible"]["mechanics"]["actions"]["practice"]
        entry = rule["objective_parameter_evidence"][0]
        if fault == "changed_value":
            rule["objective_check"]["difficulty"] = 73
        elif fault == "wrong_path":
            entry["parameter_path"] = "objective_check.source_note"
        elif fault == "duplicate":
            rule["objective_parameter_evidence"].append(copy.deepcopy(entry))
        elif fault == "outside":
            entry["source_span"] = {"char_start": len(text), "char_end": len(text) + 1}
        elif fault == "stale_digest":
            entry["excerpt_sha256"] = "0" * 64
        else:
            rule["objective_check"]["parameter_source"] = "curated_default"
        assert edit(api, first, invalid).status_code == 409, fault
    reviewed = ok(edit(api, first, edited))
    entries = reviewed["world"]["world_bible"]["mechanics"]["actions"]["practice"]["objective_parameter_evidence"]
    assert entries[0]["excerpt_sha256"] == digest_text(quote)
    report, = reviewed["candidates"]["objective_parameters"]
    assert report["action_id"] == "practice"
    assert report["bindings"] == [{**entries[0], "semantic_support": "not_verified"}]
    assert report["reviewed_without_literal_count"] > 0
    assert counts() == (0, 0, 0, 0, 0)
    saved = ok(confirm(api, reviewed))
    sid = saved["session_id"]
    assert ok(api.get("/api/sessions/" + sid))["world"] == saved["world"]
    assert receipt(api, sid)["review"]["history"][-1]["source_sha256"] == digest_text(text)
    record = get_session(sid)
    validate_world_source_spans(record["world"], text)
    with pytest.raises(ValueError):
        validate_world_source_spans(record["world"], text.replace("七十二", "七十三"))
    request = GameTurnRequest(world=record["world"], world_state=record["world_state"], player_action="练习")
    messages = build_story_messages(request)
    assert "objective_parameter_evidence" not in messages[1]["content"]
    assert entries[0]["excerpt_sha256"] not in messages[1]["content"]


@pytest.mark.parametrize("kind,path,value", [
    ("work", "objective_work.inputs.0.amount", 1),
    ("contest", "objective_contest.actor.points_per_round", 2),
    ("gate", "objective_work_gate.difficulty", 6),
    ("attribute", "attributes.skill.default", 6),
])
def test_ure04_parameter_mapping_exact_typed_leaves(kind, path, value):
    from app.services.rule_engine import RulePackage, reviewed_objective_parameters
    from pydantic import ValidationError
    from test_objective_work import gated_mechanics
    from test_objective_contest import mechanics as contest_mechanics
    config = contest_mechanics() if kind == "contest" else gated_mechanics()
    action = config["actions"]["practice"]
    if kind != "contest":
        action["objective_work"]["parameter_source"] = "reviewed_setting"
    entry = {"parameter_path": path, "value": value,
             "source_span": {"char_start": 0, "char_end": 1}}
    action["objective_parameter_evidence"] = [entry]
    package = RulePackage.model_validate(config)
    assert reviewed_objective_parameters(package, package.actions["practice"])[path] == value
    action["objective_parameter_evidence"][0]["value"] = value + 1
    with pytest.raises(ValidationError):
        RulePackage.model_validate(config)


@pytest.mark.parametrize("fault", ["duplicate_causal_id", "missing_reviewed_location"])
def test_n02_lifecycle_manual_review_conflict_rejects_invalid_authority(
    api, monkeypatch, fault,
):
    """The real /review/{draft}/edit endpoint must fail closed at N02's ReviewConflict."""
    from app.domain.entities import (
        ComponentInstance, EntityDefinition, EntityProvenance, EntityRef,
    )
    from app.services.npl_entity_capabilities import CONFIG, validate_lifecycle_definitions

    install_mock(monkeypatch, draft())
    original = ok(compile_draft(api))
    base = copy.deepcopy(original["world"])
    location_id = base["world_bible"]["locations"][0]["id"]
    definition = EntityDefinition(
        ref=EntityRef(kind="item", id="n02-review-letter"),
        name="待审核信件",
        provenance=EntityProvenance(
            source_kind="creative_addition", note="Explicitly authored in manual review",
        ),
        components={CONFIG: ComponentInstance(type_id=CONFIG, data={
            "mode": "optional", "location_id": location_id,
            "source_event_id": "n02-reviewed-introduce",
            "changed_event_id": "n02-reviewed-change",
            "departure_event_id": "n02-reviewed-depart",
            "not_before_turn": 5,
        })},
    )
    valid = copy.deepcopy(base)
    valid["world_bible"]["entities"].append(definition.model_dump(mode="json"))
    assert validate_lifecycle_definitions(WorldDefinition.model_validate(valid)) is None
    invalid = copy.deepcopy(valid)
    bad = invalid["world_bible"]["entities"][-1]["components"][CONFIG]["data"]
    if fault == "duplicate_causal_id":
        bad["changed_event_id"] = bad["source_event_id"]
    else:
        bad["location_id"] = "n02-nonexistent-location"
    # Input is structurally valid JSON/typed entity; it is the N02 review
    # authorization branch, not Pydantic, which must reject it.
    WorldDefinition.model_validate(invalid)
    before = counts()
    rejected = edit(api, original, invalid)
    assert rejected.status_code == 409, rejected.text
    assert "N02 物品生命周期" in rejected.text
    assert counts() == before
    # Failed edits never increment the revision or poison the pending draft.
    reviewed = ok(edit(api, original, valid))
    assert reviewed["revision"]["origin"] == "manual_edit"
    assert reviewed["revision"]["number"] == original["revision"]["number"] + 1
    assert reviewed["world"]["world_bible"]["entities"][-1]["ref"]["id"] == "n02-review-letter"


@pytest.mark.parametrize("bad", ["unknown_actor", "family_mismatch", "duplicate_source", "nine_definitions"])
def test_n03_review_rejects_unreviewed_actor_authority_without_revision_write(
    api, monkeypatch, bad,
):
    """Real review-edit API rejects N03 coercion/leak gates before persistence."""
    from app.domain.entities import (
        ComponentInstance, EntityDefinition, EntityProvenance, EntityRef,
    )
    from app.services.npl_social_information import CONFIG as N03_CONFIG, validate_definitions

    install_mock(monkeypatch, draft())
    first = ok(compile_draft(api))
    world = copy.deepcopy(first["world"])
    world["world_bible"]["characters"].extend([
        {"id": "n03-review-actor", "name": "独立决定者"},
        {"id": "n03-review-target", "name": "另一人物"},
    ])
    definition = EntityDefinition(
        ref=EntityRef(kind="npl_social_info", id="n03-reviewed-action"),
        name="审核过的有限关系变化",
        provenance=EntityProvenance(
            source_kind="creative_addition", note="Author-only manual review",
        ),
        components={N03_CONFIG: ComponentInstance(
            type_id=N03_CONFIG, data={
                "family": "social", "operation": "relationship_change",
                "actor_id": "n03-review-actor", "target_id": "n03-review-target",
                "source_event_id": "accepted-npc-interaction", "not_before_turn": 1,
            },
        )},
    )
    world["world_bible"]["entities"].append(definition.model_dump(mode="json"))
    validate_definitions(WorldDefinition.model_validate(world))
    invalid = copy.deepcopy(world)
    definitions = invalid["world_bible"]["entities"]
    if bad == "unknown_actor":
        definitions[-1]["components"][N03_CONFIG]["data"]["actor_id"] = "unknown-person"
    elif bad == "family_mismatch":
        definitions[-1]["components"][N03_CONFIG]["data"]["family"] = "information"
    elif bad == "duplicate_source":
        duplicate = copy.deepcopy(definitions[-1])
        duplicate["ref"]["id"] = "n03-duplicated"
        definitions.append(duplicate)
    elif bad == "nine_definitions":
        for index in range(2, 10):
            more = copy.deepcopy(definitions[-1])
            more["ref"]["id"] = "n03-action-" + str(index)
            more["components"][N03_CONFIG]["data"]["source_event_id"] = "n03-accepted-" + str(index)
            definitions.append(more)
    WorldDefinition.model_validate(invalid)
    before = counts()
    response = edit(api, first, invalid)
    assert response.status_code == 409, response.text
    assert "N03" in response.text
    assert counts() == before
    # The failed draft has not consumed its version; the preexisting version
    # can still accept a normal manual edit.
    normal = copy.deepcopy(first["world"])
    normal["title"] = "合法后续修订"
    assert ok(edit(api, first, normal))["revision"]["origin"] == "manual_edit"


@pytest.mark.parametrize("fault", ["unknown_actor", "unknown_location", "invalid_duration", "wrong_fields", "overflow"])
def test_n04_manual_review_rejects_invalid_environment_authority(api, monkeypatch, fault):
    from app.domain.entities import ComponentInstance, EntityDefinition, EntityProvenance, EntityRef
    from app.services.npl_environment_task import CONFIG, KIND, validate_definitions

    install_mock(monkeypatch, draft())
    first = ok(compile_draft(api))
    valid = copy.deepcopy(first["world"])
    bible = valid["world_bible"]
    bible["characters"].append({"id": "n04-owner", "name": "审阅过的负责人"})
    location = bible["locations"][0]["id"]
    definition = EntityDefinition(
        ref=EntityRef(kind=KIND, id="n04-effect"), name="审核地点状态",
        provenance=EntityProvenance(source_kind="creative_addition", note="Manual review"),
        components={CONFIG: ComponentInstance(type_id=CONFIG, data={
            "operation": "location_state_change", "actor_id": "n04-owner",
            "source_event_id": "accepted-event", "location_id": location, "duration_minutes": 30,
        })},
    )
    bible["entities"].append(definition.model_dump(mode="json"))
    validate_definitions(WorldDefinition.model_validate(valid))
    invalid = copy.deepcopy(valid)
    entities = invalid["world_bible"]["entities"]
    config = entities[-1]["components"][CONFIG]["data"]
    if fault == "unknown_actor":
        config["actor_id"] = "unknown"
    elif fault == "unknown_location":
        config["location_id"] = "unknown"
    elif fault == "invalid_duration":
        config["duration_minutes"] = 721
    elif fault == "wrong_fields":
        config["goal_status"] = "active"
    else:
        for index in range(2, 10):
            more = copy.deepcopy(entities[-1])
            more["ref"]["id"] = f"effect-{index}"
            more["components"][CONFIG]["data"]["source_event_id"] = f"accepted-{index}"
            entities.append(more)
    before = counts()
    response = edit(api, first, invalid)
    assert response.status_code == 409, response.text
    assert "N04" in response.text
    assert counts() == before
    normal = copy.deepcopy(first["world"])
    normal["title"] = "合法修订"
    assert ok(edit(api, first, normal))["revision"]["origin"] == "manual_edit"


@pytest.mark.parametrize("fault", ["unknown_actor", "unknown_rule", "invalid_delay", "foreign_cancel", "overflow"])
def test_n05_manual_review_rejects_illegal_schedule_authority(api, monkeypatch, fault):
    from app.domain.entities import ComponentInstance, EntityDefinition, EntityProvenance, EntityRef
    from app.services.npl_constraints_scheduling import CONFIG, KIND, validate_definitions

    install_mock(monkeypatch, draft())
    first = ok(compile_draft(api))
    valid = copy.deepcopy(first["world"])
    bible = valid["world_bible"]
    bible["characters"].extend([{"id":"n05-owner","name":"负责人"},{"id":"n05-other","name":"他人"}])
    location = bible["locations"][0]["id"]
    bible["mechanics"] = {"version":1,"attributes":{"stock":{
        "label":"物资","kind":"integer","default":0,"minimum":0,"maximum":20}},
        "actions":{"work":{"label":"整理物资","minutes":5,
            "success_effects":[{"role":"actor","attribute":"stock","op":"add","value":1}]}}}
    definition = EntityDefinition(
        ref=EntityRef(kind=KIND,id="n05-reviewed"),name="计划",
        provenance=EntityProvenance(source_kind="creative_addition",note="Manual review"),
        components={CONFIG:ComponentInstance(type_id=CONFIG,data={
            "operation":"schedule","actor_id":"n05-owner","source_event_id":"accepted-event",
            "location_id":location,"rule_id":"work","delay_minutes":30,"duration_minutes":20,
        })},
    )
    bible["entities"].append(definition.model_dump(mode="json"))
    validate_definitions(WorldDefinition.model_validate(valid))
    invalid=copy.deepcopy(valid)
    entries=invalid["world_bible"]["entities"]
    data=entries[-1]["components"][CONFIG]["data"]
    if fault=="unknown_actor":
        data["actor_id"]="missing"
    elif fault=="unknown_rule":
        data["rule_id"]="missing"
    elif fault=="invalid_delay":
        data["delay_minutes"]=1441
    elif fault=="foreign_cancel":
        other=copy.deepcopy(entries[-1])
        other["ref"]["id"]="foreign-cancel"
        other["components"][CONFIG]["data"]={"operation":"cancel","actor_id":"n05-other",
            "source_event_id":"foreign-source","target_id":"n05-reviewed"}
        entries.append(other)
    else:
        for i in range(2,14):
            other=copy.deepcopy(entries[-1])
            other["ref"]["id"]=f"n05-effect-{i}"
            other["components"][CONFIG]["data"]["source_event_id"]=f"source-{i}"
            entries.append(other)
    before=counts()
    response=edit(api,first,invalid)
    assert response.status_code==409,response.text
    assert "N05" in response.text
    assert counts()==before
    normal=copy.deepcopy(first["world"])
    normal["title"]="合法后续编辑"
    assert ok(edit(api,first,normal))["revision"]["origin"]=="manual_edit"
