"""F5-B: exact bounded source inputs through the real world compiler."""
import json

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.schemas import WorldCompileRequest, WorldDefinition
from app.services import llm_client, world_compiler
from app.services.compilation_source import (
    CompilationSourceInput, ExtractionUnit, MAX_EXTRACTION_UNITS,
    MAX_SOURCE_CHARACTERS, MAX_UNIT_CHARACTERS, build_compilation_source_input,
)
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.prompt_builder import (
    WORLD_COMPILER_SYSTEM_PROMPT, WORLD_COMPILER_PROMPT_VERSION,
    build_world_messages, sample_source_for_compilation,
)
from app.services.source_indexer import iter_source_sections, split_source_into_chunks
from test_completion_port import envelope
from test_world_bible import make_legacy_world


@pytest.fixture(autouse=True)
def forbid_http(monkeypatch):
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)


def assert_exact(source, manifest):
    assert manifest.source_characters == len(source)
    assert len(manifest.units) <= MAX_EXTRACTION_UNITS
    assert manifest.supplied_characters == sum(len(unit.content) for unit in manifest.units)
    assert manifest.supplied_characters <= MAX_SOURCE_CHARACTERS
    sections = list(iter_source_sections(source))
    end = 0
    for unit in manifest.units:
        assert end <= unit.char_start < unit.char_end <= len(source)
        assert unit.content == source[unit.char_start:unit.char_end]
        assert len(unit.content) <= MAX_UNIT_CHARACTERS
        section = sections[unit.section_index]
        assert (unit.section_start, unit.section_end, unit.heading_end) == (
            section.start, section.end, section.heading_end
        )
        if unit.heading_title is not None:
            assert unit.heading_title == section.title
            assert unit.char_start == section.start and unit.char_end >= section.heading_end
        end = unit.char_end
    if manifest.coverage == "whole_source":
        assert "".join(unit.content for unit in manifest.units) == source
    elif manifest.coverage == "sampled":
        assert manifest.supplied_characters < len(source)
    else:
        assert not source and not manifest.units


@pytest.mark.parametrize("source", [
    "", " \t\r\n", "无标题正文😀e\u0301\r\n末尾  ",
    "前言之前的文字\r\n# 第一章\r\n正文😀\r\n## 同名\n## 同名\n",
    "# 标题\n", "甲" * 4000, "甲" * 4001, "甲" * 24000,
    "甲" * 24001, "前缀" + "乙" * 200000 + "尾部",
    "# " + "甲" * 4200 + "\n正文",
    "".join(f"# 重复\n段{i}\n" for i in range(300)),
], ids=[
    "empty", "whitespace", "unicode", "front-matter",
    "heading-only", "4000", "4001", "24000",
    "24001", "sampled-oversize", "long-heading", "many-sections",
])
def test_exact_coordinates_coverage_and_determinism(source):
    manifest = build_compilation_source_input(source)
    assert_exact(source, manifest)
    assert manifest == build_compilation_source_input(source)
    assert manifest.model_dump_json() == build_compilation_source_input(source).model_dump_json()
    if not source:
        assert manifest.coverage == "empty"
    elif len(source) <= MAX_SOURCE_CHARACTERS and len(list(iter_source_sections(source))) <= 32:
        assert manifest.coverage == "whole_source"
    if len(source) > MAX_SOURCE_CHARACTERS:
        assert manifest.coverage == "sampled"
        assert manifest.units[0].char_start == 0
        assert manifest.units[-1].char_end == len(source)


def test_heading_boundaries_include_literal_text_and_distinct_duplicate_titles():
    source = "无标题😀\r\n# 同名\r\n甲\r\n# 同名\n# 空标题正文\n乙"
    units = build_compilation_source_input(source).units
    assert len(units) == 4
    assert units[0].heading_title is None and units[0].heading_end is None
    assert [u.heading_title for u in units[1:]] == ["同名", "同名", "空标题正文"]
    assert [u.section_index for u in units] == [0, 1, 2, 3]
    assert units[2].content == "# 同名\n"
    assert_exact(source, build_compilation_source_input(source))
    # Existing retrieval index deliberately omits headings from chunks.
    chunks, _ = split_source_into_chunks(source)
    assert all(source[c["char_start"]:c["char_end"]] == c["content"] for c in chunks)


def test_unit_cap_is_partial_even_when_character_budget_fits():
    source = "".join("# 同名\n正文\n" for _ in range(MAX_EXTRACTION_UNITS + 10))
    manifest = build_compilation_source_input(source)
    assert manifest.coverage == "sampled"
    assert len(manifest.units) == MAX_EXTRACTION_UNITS
    assert manifest.supplied_characters < len(source) < MAX_SOURCE_CHARACTERS
    assert manifest.units[0].char_start == 0
    assert manifest.units[-1].char_end == len(source)
    assert_exact(source, manifest)


@pytest.mark.parametrize("mutation", ["length", "span", "heading", "outside", "overlap", "section"])
def test_schema_rejects_invalid_coordinates(mutation):
    unit = dict(section_index=0, section_start=0, section_end=5, heading_end=None,
                heading_title=None, char_start=0, char_end=2, content="甲乙")
    if mutation == "length":
        unit["content"] = "甲"
    elif mutation == "span":
        unit["char_end"] = 6
    elif mutation == "heading":
        unit["heading_title"] = "未供应"
    if mutation in {"length", "span", "heading"}:
        with pytest.raises(ValueError):
            ExtractionUnit.model_validate(unit)
        return
    first = ExtractionUnit.model_validate(unit)
    if mutation == "outside":
        units, source_length = (first,), 4
    elif mutation == "overlap":
        units, source_length = (first, first), 5
    else:
        second = ExtractionUnit.model_validate({**unit, "char_start": 2, "char_end": 4,
                                               "section_end": 6})
        units, source_length = (first, second), 6
    with pytest.raises(ValueError):
        CompilationSourceInput(source_characters=source_length, units=units)


@pytest.mark.parametrize("limit", [0, 1, 499, 500, 501, 1000, 24000])
def test_legacy_renderer_is_bounded_without_dangling_sample_coordinates(limit):
    import re
    source = "前" + "甲" * 50000 + "尾"
    rendered = sample_source_for_compilation(source, limit)
    assert len(rendered) <= limit
    if "[全文抽样" in rendered:
        for part in rendered.split("\n\n"):
            marker, content = part.split("\n", 1)
            start, end = map(int, re.search(r"原文字符 (\d+)-(\d+)", marker).groups())
            assert content == source[start:end]


@pytest.mark.parametrize("case", ["whole", "sampled", "unit_cap", "empty", "whitespace",
                                  "disabled", "malformed", "timeout"])
def test_actual_compiler_api_uses_exact_input_once_and_keeps_fallback(monkeypatch, case):
    source = {
        "whole": "开头😀\r\n# 甲\r\n正文\n# 乙\n尾",
        "sampled": "# 首\n" + "首段" * 4000 + "\n# 中\n" + "中段" * 8000 + "\n# 末\n" + "尾段" * 4000,
        "unit_cap": "".join("# 同名\n正文\n" for _ in range(100)),
        "empty": "", "whitespace": " \r\n\t",
    }.get(case, "# 甲\n正文")
    payload = WorldDefinition.model_validate(make_legacy_world()).model_dump_json()
    reply = {"malformed": envelope("{invalid}"), "timeout": TimeoutError("fixture")}.get(case, envelope(payload))
    mock = MockDeepSeekClient([reply], configured=case != "disabled")
    monkeypatch.setattr(world_compiler, "OpenAICompatibleClient", lambda: mock)
    request = WorldCompileRequest(prompt="fixture", source_name="fixture.txt", source_text=source)
    messages = build_world_messages(request)
    assert messages == build_world_messages(request)
    assert messages[0]["content"] == WORLD_COMPILER_SYSTEM_PROMPT
    assert WORLD_COMPILER_PROMPT_VERSION in messages[0]["content"]
    assert "not that extraction is exhaustive" in messages[0]["content"]
    response = TestClient(main_module.app).post("/api/worlds/compile", json=request.model_dump(mode="json"))
    assert response.status_code == 200, response.text
    result = response.json()
    assert set(result) == {"world", "model", "cache"}
    assert result["model"] == ("local-fallback" if case in {"disabled", "malformed", "timeout"} else "mock-deepseek")
    assert len(mock.calls) == int(case != "disabled")
    if mock.calls:
        assert mock.calls[0].messages == messages
        dynamic = json.loads(mock.calls[0].messages[1]["content"])
        assert "source_excerpt" not in dynamic  # no duplicate untyped source payload
        manifest = build_compilation_source_input(source)
        assert dynamic["source_input"] == manifest.model_dump(mode="json")
        assert_exact(source, manifest)
        assert manifest.coverage == ("sampled" if case in {"sampled", "unit_cap"} else
                                     "empty" if case == "empty" else "whole_source")
    assert "source_input" not in result["world"]["world_bible"]
    assert result["world"]["world_bible"]["characters"]
