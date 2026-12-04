"""F5-C: bound extraction reports through the actual compiler/preview path."""
import asyncio
import copy
import json

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.schemas import WorldCompileRequest, WorldDefinition
from app.services import llm_client, world_compiler
from app.services.compilation_source import build_compilation_source_input
from app.services.entity_extraction import bind_extraction, MAX_EXTRACTION_CANDIDATES
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.prompt_builder import build_world_messages
from test_completion_port import envelope
from test_world_bible import make_legacy_world


@pytest.fixture(autouse=True)
def forbid_http(monkeypatch):
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)


def report(manifest, index, candidates=()):
    unit = manifest.units[index]
    return {"unit_index": index, "section_index": unit.section_index,
            "unit_start": unit.char_start, "unit_end": unit.char_end,
            "candidates": list(candidates)}


def mention(manifest, index, text, kind="character"):
    unit = manifest.units[index]
    start = unit.char_start + unit.content.index(text)
    return {"kind": kind, "char_start": start, "char_end": start + len(text), "mention": text}


def proposal(reports):
    return {"schema_version": 1, "reports": reports}


def draft():
    return WorldDefinition.model_validate(make_legacy_world()).model_dump(mode="json")


@pytest.mark.parametrize("source,expected_coverage", [
    ("", "empty"), (" \r\n", "whole_source"),
    ("无标题😀\r\n# 同名\r\n青禾\n# 同名\n青禾", "whole_source"),
    ("青禾" + "甲" * 30000 + "青禾", "sampled"),
    ("".join("# 同名\n青禾\n" for _ in range(100)), "sampled"),
], ids=[
    "empty", "whitespace", "unicode-dup-headings", "oversize-sampled", "many-sections",
])
def test_coverage_and_reporting_are_independent(source, expected_coverage):
    manifest = build_compilation_source_input(source)
    missing = bind_extraction(manifest, None)
    assert missing.input_coverage == expected_coverage
    assert missing.completeness == ("no_source" if not source else "not_reported")
    empty = bind_extraction(manifest, proposal([]))
    assert empty.completeness == ("no_source" if not source else "partial_reports")
    all_reports = [report(manifest, i) for i in reversed(range(len(manifest.units)))]
    bound = bind_extraction(manifest, proposal(all_reports))
    assert bound.input_coverage == expected_coverage
    assert bound.completeness == ("no_source" if not source else "all_units_reported")
    assert bound.candidate_count == 0
    assert [item.unit_index for item in bound.reports] == list(range(len(manifest.units)))


def test_occurrences_are_not_merged_and_unicode_coordinates_are_exact():
    manifest = build_compilation_source_input("😀e\u0301\r\n# 同名\r\n青禾和青禾\n# 同名\n青禾")
    first = mention(manifest, 1, "青禾")
    second = {**first, "char_start": first["char_start"] + 3, "char_end": first["char_end"] + 3}
    raw = proposal([report(manifest, 2, [mention(manifest, 2, "青禾")]),
                    report(manifest, 1, [second, first])])
    bound = bind_extraction(manifest, raw)
    assert bound.completeness == "partial_reports" and bound.candidate_count == 3
    assert [r.section_index for r in bound.reports] == [1, 2]
    assert [c.char_start for c in bound.reports[0].candidates] == [first["char_start"], second["char_start"]]
    raw["reports"][1]["candidates"][0]["mention"] = "伪造"
    assert bound.reports[0].candidates[1].mention == "青禾"


@pytest.mark.parametrize("case", [
    "unknown_unit", "wrong_section", "wrong_start", "wrong_end", "duplicate_report",
    "outside", "cross_unit", "wrong_text", "negative", "wrong_kind", "duplicate_mention",
    "empty_mention", "boolean_index", "invented_chapter", "claimed_complete",
    "extra_entity_id", "too_many_per_unit", "too_many_total", "too_many_reports",
    "unsupplied_text", "empty_source",
])
def test_invalid_candidates_fail_closed(case):
    source = "# 甲\n" + "青禾" * 20000 + "\n# 乙\n白露"
    manifest = build_compilation_source_input(source)
    item = mention(manifest, 0, "青禾")
    raw = proposal([report(manifest, 0, [item])])
    r = raw["reports"][0]
    if case == "unknown_unit":
        r["unit_index"] = len(manifest.units)
    elif case == "wrong_section":
        r["section_index"] += 1
    elif case == "wrong_start":
        r["unit_start"] += 1
    elif case == "wrong_end":
        r["unit_end"] -= 1
    elif case == "duplicate_report":
        raw["reports"].append(copy.deepcopy(r))
    elif case == "outside":
        item["char_start"], item["char_end"] = r["unit_end"], r["unit_end"] + 2
    elif case == "cross_unit":
        item["char_start"], item["char_end"] = r["unit_end"] - 1, r["unit_end"] + 1
    elif case == "wrong_text":
        item["mention"] = "白露"
    elif case == "negative":
        item["char_start"], item["char_end"] = -1, 1
    elif case == "wrong_kind":
        item["kind"] = "canonical_fact"
    elif case == "duplicate_mention":
        r["candidates"].append(copy.deepcopy(item))
    elif case == "empty_mention":
        item["mention"] = "  "
    elif case == "boolean_index":
        r["unit_index"] = False
    elif case == "invented_chapter":
        r["chapter_id"] = "chapter-999"
    elif case == "claimed_complete":
        raw["completeness"] = "exhaustive"
    elif case == "extra_entity_id":
        item["entity_id"] = "canon-1"
    elif case == "too_many_per_unit":
        r["candidates"] = [item] * 17
    elif case == "too_many_total":
        raw["reports"] = [report(manifest, 0, [item] * 16) for _ in range(9)]
        assert sum(len(x["candidates"]) for x in raw["reports"]) > MAX_EXTRACTION_CANDIDATES
    elif case == "too_many_reports":
        raw["reports"] = [r] * 65
    elif case == "unsupplied_text":
        # Literal text exists in full source but lies in the sampled gap.
        start = manifest.units[0].char_end + 2
        item["char_start"], item["char_end"] = start, start + 2
        item["mention"] = source[start:start + 2]
    elif case == "empty_source":
        manifest = build_compilation_source_input("")
    with pytest.raises(ValueError):
        bind_extraction(manifest, raw)


@pytest.mark.parametrize("case", [
    "valid", "partial", "sampled", "empty", "legacy", "invalid_span", "unknown_unit",
    "null_report", "missing_world", "extra_envelope", "malformed", "timeout", "disabled",
])
def test_real_compiler_api_retains_preview_wire_and_validates_candidates(monkeypatch, case):
    source = "序列😀\r\n# 第一章\r\n青禾来到港口。\n# 第二章\n白露"
    if case == "empty":
        source = ""
    if case == "sampled":
        source += "甲" * 30000
    manifest = build_compilation_source_input(source)
    reports = [report(manifest, i) for i in range(len(manifest.units))]
    if source:
        reports[1]["candidates"] = [mention(manifest, 1, "青禾"), mention(manifest, 1, "港口", "location")]
    raw = {"world": draft(), "extraction": proposal(reports)}
    if case == "partial":
        raw["extraction"]["reports"] = [reports[1]]
    elif case == "legacy":
        raw = draft()
    elif case == "invalid_span":
        reports[1]["candidates"][0]["mention"] = "伪造"
    elif case == "unknown_unit":
        reports[0]["unit_index"] = len(manifest.units)
    elif case == "null_report":
        raw["extraction"] = None
    elif case == "missing_world":
        raw.pop("world")
    elif case == "extra_envelope":
        raw["canon"] = True
    reply = TimeoutError("fixture") if case == "timeout" else envelope("{invalid}" if case == "malformed" else json.dumps(raw, ensure_ascii=False))
    mock = MockDeepSeekClient([reply], configured=case != "disabled")
    monkeypatch.setattr(world_compiler, "OpenAICompatibleClient", lambda: mock)
    observed = []
    actual = world_compiler.compile_world_candidate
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
    assert "extraction" not in result["world"] and "extraction" not in result["world"]["world_bible"]
    assert not any(character["name"] == "青禾" for character in result["world"]["world_bible"]["characters"])
    fallback = case in {"invalid_span", "unknown_unit", "null_report", "missing_world", "extra_envelope", "malformed", "timeout", "disabled"}
    assert result["model"] == ("local-fallback" if fallback else "mock-deepseek")
    assert len(mock.calls) == int(case != "disabled")
    if mock.calls:
        assert mock.calls[0].messages == build_world_messages(request)
        assert json.loads(mock.calls[0].messages[1]["content"])["source_input"] == manifest.model_dump(mode="json")
    bound = candidate.extraction
    assert bound.input_coverage == manifest.coverage
    assert bound.supplied_unit_count == len(manifest.units)
    if fallback or case == "legacy":
        assert bound.completeness == "not_reported" and bound.candidate_count == 0
    elif case == "empty":
        assert bound.completeness == "no_source" and bound.candidate_count == 0
    else:
        assert bound.completeness == ("partial_reports" if case == "partial" else "all_units_reported")
        assert bound.candidate_count == 2
    assert candidate.world.world_bible.characters
