"""Finite F5 exit regressions through actual reviewed compile/save, fake provider."""
import copy
import json

from app.database import get_connection
from app.domain.world_review import stored_world_digest
from app.services.compilation_source import build_compilation_source_input
from test_world_review_lifecycle import (
    api, compile_draft, confirm, edit, install_mock, ok, counts, receipt,
)
from test_world_bible import make_legacy_world


def proposed_world(source):
    quote = "莉雅站在门口。"
    manifest = build_compilation_source_input(source)
    unit_index = next(i for i, unit in enumerate(manifest.units) if unit.char_start <= source.rindex(quote) < unit.char_end)
    unit = manifest.units[unit_index]
    start = source.rindex(quote)
    evidence = {"unit_index": unit_index, "section_index": unit.section_index,
                "char_start": start, "char_end": start + len(quote)}
    world = make_legacy_world()
    world["world_bible"] = {
        "characters": [{"id": "lyra", "name": "莉雅", "role": "引路人",
            "faction_ids": ["guild"], "relationships": ["与甲是朋友"],
            "provenance": {"source_kind": "source_fact", "source_excerpt": quote, "evidence": evidence}}],
        "factions": [{"id": "guild", "name": "协会", "goal": "保护资料",
            "leader": "莉雅", "relations": ["与乙势力敌对"]}],
    }
    return world, {"char_start": start, "char_end": start + len(quote)}


SOURCE = "# 第一章\r\n莉雅站在门口。\r\n# 第二章\r\n🗝莉雅站在门口。"


def test_explicit_repeated_quote_retains_exact_location_after_edit_confirm_restore(api, monkeypatch):
    world, span = proposed_world(SOURCE)
    mock = install_mock(monkeypatch, world)
    pending = ok(compile_draft(api, source=SOURCE))
    p = pending["world"]["world_bible"]["characters"][0]["provenance"]
    assert p["source_kind"] == "source_fact"
    assert p["source_span"] == span
    assert SOURCE[span["char_start"]:span["char_end"]] == p["source_excerpt"]
    assert counts() == (0, 0, 0, 0, 0)
    revised = copy.deepcopy(pending["world"])
    revised["title"] = "手动更正标题"
    next_version = ok(edit(api, pending, revised))
    p2 = next_version["world"]["world_bible"]["characters"][0]["provenance"]
    assert p2["source_span"] == span
    assert p2["source_kind"] == "source_fact"
    saved = ok(confirm(api, next_version))
    sid = saved["session_id"]
    loaded = ok(api.get("/api/sessions/" + sid))
    assert loaded["world"]["world_bible"]["characters"][0]["provenance"]["source_span"] == span
    backup = api.get("/api/system/backup")
    assert backup.status_code == 200
    assert ok(api.post("/api/system/restore", content=backup.content))["session_count"] == 1
    assert ok(api.get("/api/sessions/" + sid))["world"] == saved["world"]
    assert receipt(api, sid)["review"] == saved["review"]
    assert len(mock.calls) == 1


def test_valid_id_is_not_authority_for_model_links_and_manual_revision_is_explicit(api, monkeypatch):
    world, _ = proposed_world(SOURCE)
    mock = install_mock(monkeypatch, world, world)
    pending = ok(compile_draft(api, source=SOURCE))
    bible = pending["world"]["world_bible"]
    assert bible["characters"][0]["faction_ids"] == []
    assert bible["characters"][0]["relationships"] == []
    assert bible["factions"][0]["leader"] == ""
    assert bible["factions"][0]["relations"] == []
    report = pending["candidates"]["unreviewed_links"]
    assert {(item["field"], item["value"]) for item in report["items"]} == {
        ("faction_ids", "guild"), ("relationships", "与甲是朋友"),
        ("leader", "莉雅"), ("relations", "与乙势力敌对")}
    assert all(item["status"] == "unresolved" for item in report["items"])
    saved = ok(confirm(api, pending))
    sid = saved["session_id"]
    assert saved["world_state"]["faction_states"][0]["member_character_ids"] == []
    next_draft = ok(compile_draft(api, source=SOURCE))
    revised = copy.deepcopy(next_draft["world"])
    revised["world_bible"]["characters"][0]["faction_ids"] = ["guild", "missing"]
    revised["world_bible"]["characters"][0]["relationships"] = ["由玩家指定的朋友"]
    revised["world_bible"]["factions"][0]["leader"] = "莉雅"
    updated = ok(edit(api, next_draft, revised))
    assert updated["candidates"]["unreviewed_links"] is None
    assert updated["revision"]["origin"] == "manual_edit"
    assert updated["world"]["world_bible"]["characters"][0]["faction_ids"] == ["guild"]
    assert counts()[:4] == (1, 1, 1, 1)
    assert confirm(api, next_draft).status_code == 409
    accepted = ok(confirm(api, updated))
    assert accepted["world_state"]["faction_states"][0]["member_character_ids"] == ["lyra"]
    assert accepted["world"]["world_bible"]["characters"][0]["relationships"] == ["由玩家指定的朋友"]
    assert ok(api.get("/api/sessions/" + sid))["world"] == saved["world"]
    assert len(mock.calls) == 2


def test_model_cannot_supply_persisted_span_or_rescue_invalid_evidence(api, monkeypatch):
    world, span = proposed_world(SOURCE)
    provenance = world["world_bible"]["characters"][0]["provenance"]
    provenance.pop("evidence")
    provenance["source_span"] = span
    install_mock(monkeypatch, world)
    pending = ok(compile_draft(api, source=SOURCE))
    result = pending["world"]["world_bible"]["characters"][0]["provenance"]
    assert result["source_kind"] == "inference"
    assert result["source_span"] is None and result["source_excerpt"] == ""


def test_invalid_manual_span_cannot_pick_other_occurrence(api, monkeypatch):
    world, _ = proposed_world(SOURCE)
    install_mock(monkeypatch, world)
    pending = ok(compile_draft(api, source=SOURCE))
    revised = copy.deepcopy(pending["world"])
    provenance = revised["world_bible"]["characters"][0]["provenance"]
    provenance["source_span"]["char_start"] -= 1
    updated = ok(edit(api, pending, revised))
    p = updated["world"]["world_bible"]["characters"][0]["provenance"]
    assert p["source_kind"] == "inference"
    assert p["source_span"] is None
    assert p["source_excerpt"] == ""


def test_old_reviewed_world_without_locator_still_verifies_exact_old_digest(api, monkeypatch):
    world, _ = proposed_world(SOURCE)
    install_mock(monkeypatch, world)
    saved = ok(confirm(api, ok(compile_draft(api, source=SOURCE))))
    sid, wid = saved["session_id"], saved["world_id"]
    def remove_span(value):
        if isinstance(value, dict):
            value.pop("source_span", None)
            for item in value.values():
                remove_span(item)
        elif isinstance(value, list):
            for item in value:
                remove_span(item)
    # Synthetic historical fixture: remove new defaults from stored JSON
    # and record its matching historical receipt. Never touches user saves.
    with get_connection() as conn:
        raw = json.loads(conn.execute("SELECT world_json FROM worlds WHERE id=?", (wid,)).fetchone()[0])
        remove_span(raw)
        old = json.dumps(raw, ensure_ascii=False)
        rec = json.loads(conn.execute("SELECT receipt_json FROM world_reviews WHERE world_id=?", (wid,)).fetchone()[0])
        rec["history"][-1]["world_sha256"] = stored_world_digest(old)
        conn.execute("UPDATE worlds SET world_json=? WHERE id=?", (old, wid))
        conn.execute("UPDATE world_reviews SET receipt_json=? WHERE world_id=?", (json.dumps(rec), wid))
    assert ok(api.get("/api/sessions/" + sid))["world"]["world_bible"]["characters"][0]["provenance"]["source_span"] is None
    backup = api.get("/api/system/backup")
    assert backup.status_code == 200
    assert ok(api.post("/api/system/restore", content=backup.content))["session_count"] == 1
    assert receipt(api, sid)["review"] == rec
    with get_connection() as conn:
        assert conn.execute("SELECT world_json FROM worlds WHERE id=?", (wid,)).fetchone()[0] == old
