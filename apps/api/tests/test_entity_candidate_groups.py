"""F5-D: real compiler grouping without identity or canon settlement."""
import copy
import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.schemas import CharacterProfile, WorldCompileRequest, WorldDefinition, WorldLocation
from app.services import llm_client, world_compiler
from app.services.compilation_source import build_compilation_source_input
from app.services.entity_candidate_groups import (
    group_bound_extraction, MAX_ALIAS_SUGGESTIONS, MAX_DRAFT_REFS_PER_GROUP,
)
from app.services.entity_extraction import bind_extraction
from app.services.mock_deepseek_client import MockDeepSeekClient
from test_entity_extraction import draft, mention, proposal, report
from test_completion_port import envelope


@pytest.fixture(autouse=True)
def forbid_http(monkeypatch):
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)


def preview():
    world = WorldDefinition.model_validate(draft())
    world.world_bible.characters = [
        CharacterProfile(id="qing-guard", name="青禾", role="守卫"),
        CharacterProfile(id="qing-doctor", name="青禾", role="医师"),
        CharacterProfile(id="he", name="小禾", role="学徒"),
        CharacterProfile(id="alice", name="Alice", role="学生"),
    ]
    world.world_bible.locations = [
        WorldLocation(id="qing-place", name="青禾", description="地名"),
    ]
    return world


def test_cross_section_occurrences_homonyms_and_aliases_not_settled():
    source = "# 第一章\r\n青禾（又名小禾）来到港口。Alice\r\n# 第二章\r\n另一位青禾。Ａｌｉｃｅ 小禾 青禾港"
    manifest = build_compilation_source_input(source)
    raw = proposal([
        report(manifest, 1, [mention(manifest, 1, "青禾"), mention(manifest, 1, "Ａｌｉｃｅ"),
                             mention(manifest, 1, "小禾"), mention(manifest, 1, "青禾", "location")]),
        report(manifest, 0, [mention(manifest, 0, "青禾"), mention(manifest, 0, "小禾"),
                             mention(manifest, 0, "Alice"), mention(manifest, 0, "港口", "location")]),
    ])
    bound = bind_extraction(manifest, raw)
    world = preview()
    before = world.model_dump_json()
    result = group_bound_extraction(manifest, bound, world)
    assert result == group_bound_extraction(manifest, bound, world)
    assert result.occurrence_count == bound.candidate_count == 8
    groups = {(g.kind, g.literal_name): g for g in result.groups}
    qing = groups["character", "青禾"]
    assert qing.draft_match == "ambiguous_name"
    assert qing.draft_match_count == 2
    assert [r.storage_key for r in qing.draft_refs] == ["character:qing-doctor", "character:qing-guard"]
    assert [o.section_index for o in qing.occurrences] == [0, 1]
    assert len({o.char_start for o in qing.occurrences}) == 2
    assert groups["location", "青禾"].draft_refs[0].storage_key == "location:qing-place"
    assert groups["character", "小禾"].draft_match == "unique_name_candidate"
    assert all(g.identity_status == "unresolved" for g in result.groups)
    links = {l.reason: l for l in result.alias_suggestions}
    assert set(links) == {"literal_alias_marker", "normalized_spelling"}
    explicit = links["literal_alias_marker"]
    assert {explicit.left_group, explicit.right_group} == {qing.group_index, groups["character", "小禾"].group_index}
    assert [o.mention for o in explicit.marker_occurrences] == ["青禾", "小禾"]
    assert all(o.unit_index == 0 for o in explicit.marker_occurrences)
    assert links["normalized_spelling"].marker_occurrences == ()
    assert all(l.identity_status == "unresolved" for l in result.alias_suggestions)
    for g in result.groups:
        for o in g.occurrences:
            assert source[o.char_start:o.char_end] == o.mention
    assert world.model_dump_json() == before


@pytest.mark.parametrize("case", ["unit_boundary", "sample_gap", "section_boundary", "missing_report", "different_kind", "missing_closing"])
def test_no_alias_link_without_exact_same_supplied_unit_syntax(case):
    if case == "unit_boundary":
        source = "甲"*3998 + "青禾（又名小禾）"
    elif case == "sample_gap":
        source = "青禾" + "甲"*30000 + "小禾"
    elif case == "section_boundary":
        source = "# 一\n青禾\n# 二\n（又名小禾）"
    elif case == "missing_closing":
        source = "青禾（又名小禾"
    else:
        source = "青禾（又名小禾）"
    manifest = build_compilation_source_input(source)
    reports = []
    for i, unit in enumerate(manifest.units):
        candidates = []
        if "青禾" in unit.content:
            candidates.append(mention(manifest, i, "青禾"))
        if "小禾" in unit.content and case != "missing_report":
            candidates.append(mention(manifest, i, "小禾", "location" if case == "different_kind" else "character"))
        if candidates:
            reports.append(report(manifest, i, candidates))
    bound = bind_extraction(manifest, proposal(reports))
    result = group_bound_extraction(manifest, bound, preview())
    assert result.alias_suggestions == ()
    assert result.occurrence_count == (1 if case == "missing_report" else 2)
    assert result.input_coverage == manifest.coverage
    assert result.completeness == bound.completeness


def test_nontransitive_literal_suggestions_and_unrelated_near_names():
    source = "青禾（又名小禾） 小禾（别名禾子） 青荷"
    manifest = build_compilation_source_input(source)
    a = mention(manifest, 0, "青禾")
    b = mention(manifest, 0, "小禾")
    offset = source.index("小禾", b["char_end"])
    b2 = {**b, "char_start": offset, "char_end": offset + 2}
    bound = bind_extraction(manifest, proposal([report(manifest, 0, [a, b, b2,
                                  mention(manifest, 0, "禾子"), mention(manifest, 0, "青荷")])]))
    result = group_bound_extraction(manifest, bound, preview())
    assert len(result.groups) == 4
    assert result.occurrence_count == 5
    assert [(l.left_group, l.right_group) for l in result.alias_suggestions] == [(0, 1), (1, 2)]
    assert all(l.reason == "literal_alias_marker" for l in result.alias_suggestions)


def test_capacity_keeps_all_occurrences_and_marks_truncated_suggestions():
    # Eighteen spellings have the same normalized key (153 possible pairs).
    names = ["".join(c.upper() if mask & (1 << j) else c for j, c in enumerate("abcdefgh"))
             for mask in range(18)]
    source = "# 一\n" + " ".join(names[:16]) + "\n# 二\n" + " ".join(names[16:])
    manifest = build_compilation_source_input(source)
    bound = bind_extraction(manifest, proposal([
        report(manifest, 0, [mention(manifest, 0, n) for n in names[:16]]),
        report(manifest, 1, [mention(manifest, 1, n) for n in names[16:]])]))
    result = group_bound_extraction(manifest, bound, preview())
    assert result.occurrence_count == len(result.groups) == 18
    assert len(result.alias_suggestions) == MAX_ALIAS_SUGGESTIONS
    assert result.omitted_alias_suggestions == 153 - MAX_ALIAS_SUGGESTIONS
    assert result == group_bound_extraction(manifest, bound, preview())


def test_full_occurrence_cap_and_bounded_ambiguous_preview_refs():
    source = "".join(f"# 第{i}章\n" + "青禾 " * 16 + "\n" for i in range(8))
    manifest = build_compilation_source_input(source)
    reports = []
    for i, unit in enumerate(manifest.units):
        offsets = [unit.char_start + j for j in range(len(unit.content)) if unit.content.startswith("青禾", j)]
        reports.append(report(manifest, i, [{"kind": "character", "char_start": start,
                                             "char_end": start+2, "mention": "青禾"} for start in offsets]))
    bound = bind_extraction(manifest, proposal(reports))
    world = preview()
    world.world_bible.characters.extend(CharacterProfile(id=f"extra-{i}", name="青禾") for i in range(10))
    result = group_bound_extraction(manifest, bound, world)
    group, = result.groups
    assert result.occurrence_count == 128
    assert group.draft_match == "ambiguous_name" and group.draft_match_count == 12
    assert len(group.draft_refs) == MAX_DRAFT_REFS_PER_GROUP
    world.world_bible.characters.extend(CharacterProfile(id=f"extra-large-{i}", name="青禾") for i in range(2001))
    group, = group_bound_extraction(manifest, bound, world).groups
    assert group.draft_match == "capacity_exceeded" and not group.draft_refs
    assert len(group.occurrences) == 128


@pytest.mark.parametrize("case", ["stale_source", "stale_status", "oversize_unit"])
def test_reject_inconsistent_internal_bound_input(case):
    manifest = build_compilation_source_input("青禾")
    bound = bind_extraction(manifest, proposal([report(manifest, 0, [mention(manifest, 0, "青禾")])]))
    if case == "stale_source":
        manifest = build_compilation_source_input("白露")
    elif case == "stale_status":
        bound = replace(bound, completeness="not_reported")
    else:
        bound = replace(bound, reports=(replace(bound.reports[0], candidates=bound.reports[0].candidates*17),))
    with pytest.raises(ValueError):
        group_bound_extraction(manifest, bound, preview())


@pytest.mark.parametrize("case", ["valid", "homonyms", "partial", "sampled", "legacy", "malformed", "disabled", "timeout", "empty"])
def test_real_compiler_consumes_bound_extraction_without_changing_preview(monkeypatch, case):
    source = "# 一\n青禾（又名小禾） Alice\n# 二\n青禾 Ａｌｉｃｅ"
    if case == "sampled":
        source += "甲"*30000
    if case == "empty":
        source = ""
    manifest = build_compilation_source_input(source)
    reports = []
    for i, unit in enumerate(manifest.units):
        candidates = [mention(manifest, i, name) for name in ("青禾", "小禾", "Alice", "Ａｌｉｃｅ") if name in unit.content]
        if case != "partial" or i == 0:
            reports.append(report(manifest, i, candidates))
    world = preview()
    if case != "homonyms":
        world.world_bible.characters.pop(1)
    original = world.model_dump(mode="json")
    raw = {"world": original, "extraction": proposal(reports)}
    if case == "legacy":
        raw = original
    if case == "malformed":
        reports[0]["candidates"][0]["mention"] = "伪造"
    reply = TimeoutError("fixture") if case == "timeout" else envelope(json.dumps(raw, ensure_ascii=False))
    mock = MockDeepSeekClient([reply], configured=case != "disabled")
    monkeypatch.setattr(world_compiler, "OpenAICompatibleClient", lambda: mock)
    actual = world_compiler.compile_world_candidate
    observed = []
    async def observe(request):
        candidate = await actual(request)
        observed.append(candidate)
        return candidate
    monkeypatch.setattr(world_compiler, "compile_world_candidate", observe)
    request = WorldCompileRequest(prompt="fixture", source_text=source)
    response = TestClient(main_module.app).post("/api/worlds/compile", json=request.model_dump(mode="json"))
    assert response.status_code == 200, response.text
    candidate, = observed
    result = response.json()
    assert set(result) == {"world", "model", "cache"}
    assert result["world"] == candidate.world.model_dump(mode="json")
    assert "entity_groups" not in result["world"] and "entity_groups" not in result["world"]["world_bible"]
    fallback = case in {"malformed", "timeout", "disabled"}
    assert result["model"] == ("local-fallback" if fallback else "mock-deepseek")
    assert len(mock.calls) == int(case != "disabled")
    if not fallback:
        expected_world = world_compiler.normalize_world(WorldDefinition.model_validate(copy.deepcopy(original)), source)
        assert result["world"] == expected_world.model_dump(mode="json")
    groups = candidate.entity_groups
    assert groups.input_coverage == manifest.coverage
    assert groups.completeness == candidate.extraction.completeness
    assert groups.occurrence_count == candidate.extraction.candidate_count
    if fallback or case in {"legacy", "empty"}:
        assert not groups.groups and not groups.alias_suggestions
    else:
        qing = next(g for g in groups.groups if g.literal_name == "青禾")
        assert qing.draft_match == ("ambiguous_name" if case == "homonyms" else "unique_name_candidate")
        assert qing.identity_status == "unresolved"
        assert len(qing.occurrences) == (1 if case == "partial" else 2)
        assert any(link.reason == "literal_alias_marker" for link in groups.alias_suggestions)
        assert groups.reported_unit_count == len(candidate.extraction.reports)
        assert all(source[o.char_start:o.char_end] == o.mention for g in groups.groups for o in g.occurrences)
