"""F5-E: actual compiler API, literal evidence and provenance classification."""
import json

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.schemas import WorldCompileRequest, WorldDefinition
from app.services import llm_client, world_compiler
from app.services.compilation_source import build_compilation_source_input
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.prompt_builder import build_world_messages, WORLD_COMPILER_PROMPT_VERSION
from test_completion_port import envelope
from test_world_bible import make_legacy_world


@pytest.fixture(autouse=True)
def forbid_http(monkeypatch):
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)


def coordinates(manifest, index, excerpt):
    unit = manifest.units[index]
    start = unit.char_start + unit.content.index(excerpt)
    return dict(unit_index=index, section_index=unit.section_index,
                char_start=start, char_end=start + len(excerpt))


def compile_api(monkeypatch, source, world, *, flat=False, disabled=False, timeout=False):
    raw = world if flat else {"world": world, "extraction": {"schema_version": 1, "reports": []}}
    reply = TimeoutError("fixture") if timeout else envelope(json.dumps(raw, ensure_ascii=False))
    mock = MockDeepSeekClient([reply], configured=not disabled)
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
    data = response.json()
    assert set(data) == {"world", "model", "cache"}
    assert data["world"] == candidate.world.model_dump(mode="json")
    assert "evidence" not in json.dumps(data["world"], ensure_ascii=False)
    assert "provenance_bindings" not in data["world"]
    assert len(mock.calls) == int(not disabled)
    if mock.calls:
        assert mock.calls[0].messages == build_world_messages(request)
        supplied = json.loads(mock.calls[0].messages[1]["content"])["source_input"]
        assert supplied == build_compilation_source_input(source).model_dump(mode="json")
    return candidate


def draft(provenance):
    world = make_legacy_world()
    world["world_bible"] = {"characters": [{"id": "lyra", "name": "莉雅", "provenance": provenance}]}
    return world


@pytest.mark.parametrize("case,status,retained", [
    ("valid", "explicit", True), ("legacy", "unique_supplied", True),
    ("sampled_valid", "explicit", True), ("sampled_legacy", "unique_supplied", True),
    ("unsupplied", "missing", False), ("unsupplied_coordinate", "invalid", False),
    ("bad_unit", "invalid", False), ("bad_section", "invalid", False),
    ("bad_end", "invalid", False), ("wrong_text", "invalid", False),
    ("wrong_offset", "invalid", False), ("bool", "invalid", False),
    ("string", "invalid", False), ("null", "invalid", False),
    ("extra_key", "invalid", False), ("repeated", "ambiguous", False),
    ("repeated_explicit", "explicit", True), ("overlap", "ambiguous", False),
    ("cross_unit", "missing", False), ("empty", "missing", False),
    ("whitespace", "missing", False), ("partial", "unique_supplied", True),
])
def test_compiler_binds_literal_only_with_actual_manifest(monkeypatch, case, status, retained):
    excerpt = "莉雅😀"
    source = "# 第一章\r\n" + excerpt + "是馆员。"
    if case in {"sampled_valid", "sampled_legacy", "unsupplied", "unsupplied_coordinate", "partial"}:
        # First sampled window ends at 4000, next starts well after 5000.
        source = source + "甲" * (5000 - len(source)) + "隐藏事实" + "乙" * 45000
    if case.startswith("unsupplied"):
        excerpt = "隐藏事实"
    elif case.startswith("repeated"):
        source += "\n# 第二章\n" + excerpt
    elif case == "overlap":
        source, excerpt = "哈哈哈", "哈哈"
    elif case == "cross_unit":
        source, excerpt = "甲" * 3999 + "莉雅😀", "莉雅😀"
    elif case == "empty":
        source = ""
    elif case == "whitespace":
        source, excerpt = "  ", " "
    manifest = build_compilation_source_input(source)
    provenance = dict(source_kind="source_fact", source_excerpt=excerpt, note="注" * 500)
    if case in {"valid", "sampled_valid", "bad_unit", "bad_section", "bad_end",
                "wrong_text", "wrong_offset", "bool", "string", "null", "extra_key",
                "repeated_explicit"}:
        evidence = coordinates(manifest, 0, excerpt)
        if case == "bad_unit":
            evidence["unit_index"] = len(manifest.units)
        elif case == "bad_section":
            evidence["section_index"] += 1
        elif case == "bad_end":
            evidence["char_end"] = manifest.units[0].char_end + 1
        elif case == "wrong_text":
            provenance["source_excerpt"] = "伪造"
        elif case == "wrong_offset":
            evidence["char_start"] += 1
            evidence["char_end"] += 1
        elif case == "bool":
            evidence["unit_index"] = False
        elif case == "string":
            evidence["unit_index"] = "0"
        elif case == "null":
            evidence = None
        elif case == "extra_key":
            evidence["claimed_valid"] = True
        provenance["evidence"] = evidence
    elif case == "unsupplied_coordinate":
        offset = source.index(excerpt)
        provenance["evidence"] = dict(unit_index=0, section_index=0,
                                      char_start=offset, char_end=offset+len(excerpt))
    if case.startswith("unsupplied"):
        assert excerpt in source and all(excerpt not in u.content for u in manifest.units)
    candidate = compile_api(monkeypatch, source, draft(provenance),
                            flat=case in {"legacy", "sampled_legacy"})
    assert candidate.model == "mock-deepseek"
    binding, = candidate.provenance_bindings
    assert binding.proposal_path == ("world_bible", "characters", 0)
    assert binding.declared_kind == "source_fact" and binding.status == status
    assert binding.semantic_support == "not_verified"
    result = candidate.world.world_bible.characters[0].provenance
    assert result.source_kind == binding.classified_kind == ("source_fact" if retained else "inference")
    assert len(result.note) <= 500
    assert result.source_excerpt == (excerpt if retained else "")
    assert candidate.extraction.input_coverage == manifest.coverage
    if retained:
        occurrence = binding.occurrence
        assert occurrence is not None
        unit = manifest.units[occurrence.unit_index]
        assert unit.section_index == occurrence.section_index
        assert unit.char_start <= occurrence.char_start < occurrence.char_end <= unit.char_end
        assert source[occurrence.char_start:occurrence.char_end] == occurrence.excerpt == excerpt
        assert result.source_span.model_dump() == {"char_start": occurrence.char_start, "char_end": occurrence.char_end}
        assert "尚未验证其语义支持" in result.note
    else:
        assert binding.occurrence is None
        assert result.source_span is None
        assert "未验证的推断候选" in result.note


def test_all_provenance_collections_and_nonpromotion(monkeypatch):
    source = "唯一证据"
    manifest = build_compilation_source_input(source)
    valid = dict(source_kind="source_fact", source_excerpt=source,
                 evidence=coordinates(manifest, 0, source))
    invalid = dict(source_kind="source_fact", source_excerpt="伪造")
    inference = {**valid, "source_kind": "inference"}
    creative = {**valid, "source_kind": "creative_addition"}
    world = draft(valid)
    bible = world["world_bible"]
    bible.update({
        "rules": [{"title": "规则", "description": "描述", "provenance": invalid}],
        "history": [{"title": "历史", "description": "描述", "provenance": valid}],
        "locations": [{"name": "地点", "description": "描述", "provenance": inference}],
        "factions": [{"name": "组织", "goal": "目标", "provenance": creative}],
        "conflicts": [{"title": "冲突", "description": "描述", "provenance": invalid}],
        "story_hooks": [{"title": "钩子", "description": "描述", "provenance": valid}],
        "entities": [{"ref": {"kind": "artifact", "id": "one"}, "name": "物品", "provenance": invalid}],
    })
    bible["characters"][0]["goals"] = [
        {"id": "g1", "title": "目标", "description": "描述", "provenance": invalid}]
    candidate = compile_api(monkeypatch, source, world)
    results = {b.proposal_path[1:]: b for b in candidate.provenance_bindings}
    assert len(results) == 9
    for key in [("rules", 0), ("conflicts", 0), ("characters", 0, "goals", 0), ("entities", 0)]:
        assert results[key].classified_kind == "inference"
        assert results[key].occurrence is None
    for key in [("history", 0), ("characters", 0), ("story_hooks", 0)]:
        assert results[key].classified_kind == "source_fact"
        assert results[key].occurrence is not None
    assert results["locations", 0].classified_kind == "inference"
    assert results["factions", 0].classified_kind == "creative_addition"
    assert all(b.semantic_support == "not_verified" for b in results.values())
    assert candidate.world.world_bible.characters[0].goals[0].provenance.source_kind == "inference"
    assert candidate.world.world_bible.entities[0].provenance.source_kind == "inference"
    assert WorldDefinition.model_validate_json(candidate.world.model_dump_json()) == candidate.world


@pytest.mark.parametrize("disabled,timeout", [(True, False), (False, True)])
def test_fallback_has_no_model_provenance_bindings(monkeypatch, disabled, timeout):
    candidate = compile_api(monkeypatch, "原文", draft({"source_kind": "source_fact"}),
                            disabled=disabled, timeout=timeout)
    assert candidate.model == "local-fallback" and candidate.provenance_bindings == ()
    assert candidate.world.world_bible.characters[0].provenance.source_kind == "creative_addition"
    assert candidate.world.world_bible.locations[0].provenance.source_kind == "inference"


def test_prompt_version_and_legacy_save_schema():
    request = WorldCompileRequest(source_text="原文", prompt="fixture")
    messages = build_world_messages(request)
    assert messages == build_world_messages(request)
    assert WORLD_COMPILER_PROMPT_VERSION == "eden-world-compiler-v13"
    assert "provenance.evidence" in messages[0]["content"]
    legacy = draft(dict(source_kind="source_fact", source_excerpt="旧原文"))
    assert WorldDefinition.model_validate(legacy).world_bible.characters[0].provenance.source_kind == "source_fact"


@pytest.mark.parametrize("shape", ["single_component", "mixed_components", "malformed_version"])
def test_n02_compiler_strips_model_authored_item_lifecycle_whole_entity(
    monkeypatch, shape,
):
    """Real fake-provider compile API cannot mint reviewed runtime item authority."""
    from app.services.npl_entity_capabilities import CONFIG

    world = make_legacy_world()
    world["world_bible"] = {"entities": [
        {
            "ref": {"kind": "item", "id": "ordinary-background-object"},
            "name": "普通背景物",
            "provenance": {
                "source_kind": "creative_addition",
                "note": "Unprivileged model content remains a harmless definition",
            },
        },
        {
            "ref": {"kind": "item", "id": "untrusted-lifecycle"},
            "name": "未经审核的可变物品",
            "provenance": {
                "source_kind": "creative_addition",
                "note": "Untrusted model must not grant lifecycle execution",
            },
            "components": {
                CONFIG: {
                    "type_id": CONFIG,
                    "schema_version": 99 if shape == "malformed_version" else 1,
                    "data": {
                        "mode": "optional", "location_id": "starting-location",
                        "source_event_id": "untrusted-introduction",
                        "changed_event_id": "untrusted-change",
                        "departure_event_id": "untrusted-depart",
                        "not_before_turn": 1,
                    },
                },
                **({
                    "other_metadata": {
                        "type_id": "other_metadata", "schema_version": 1,
                        "data": {"label": "not a grant"},
                    },
                } if shape == "mixed_components" else {}),
            },
        },
    ]}
    result = compile_api(monkeypatch, "测试世界的背景物。", world)
    entity_ids = [definition.ref.id for definition in result.world.world_bible.entities]
    assert "ordinary-background-object" in entity_ids
    assert "untrusted-lifecycle" not in entity_ids
    assert not any(
        CONFIG in definition.components
        for definition in result.world.world_bible.entities
    )
    # Stripping the privileged component alone would leave a misleading ghost
    # identity; the entire unauthorized entity must disappear.
    assert len(entity_ids) == 1


@pytest.mark.parametrize("variant", ["normal", "mixed", "unknown_version"])
def test_n03_model_compilation_cannot_self_authorize_social_or_secret_access(
    monkeypatch, variant,
):
    """Actual mock-model compiler excludes the whole unreviewed N03 capability."""
    from app.services.npl_social_information import CONFIG as N03_CONFIG

    world = make_legacy_world()
    world["world_bible"] = {"entities": [
        {"ref": {"kind": "artifact", "id": "normal-prop"}, "name": "无害背景物"},
        {"ref": {"kind": "npl_social_info", "id": "unreviewed-secret"},
         "name": "未经审核的信息解密授权",
         "provenance": {"source_kind": "creative_addition",
                        "note": "Never allow a model-supplied N03 permission"},
         "components": {
             N03_CONFIG: {
                 "type_id": N03_CONFIG,
                 "schema_version": 99 if variant == "unknown_version" else 1,
                 "data": {
                     "family": "information", "operation": "transmit",
                     "actor_id": "mira", "target_id": "worker",
                     "source_event_id": "invented-choice", "not_before_turn": 1,
                     "subject_event_id": "private-event",
                 }},
             **({"metadata": {"type_id": "metadata", "schema_version": 1,
                              "data": {"note": "unprivileged"}}}
                if variant == "mixed" else {}),
         }},
    ]}
    candidate = compile_api(monkeypatch, "无害背景物。", world)
    entities = candidate.world.world_bible.entities
    assert [e.ref.storage_key for e in entities] == ["artifact:normal-prop"]
    assert not any(N03_CONFIG in e.components for e in entities)


@pytest.mark.parametrize("version", [1, 99])
def test_n04_model_compilation_cannot_grant_environment_authority(monkeypatch, version):
    from app.services.npl_environment_task import CONFIG, KIND
    world = make_legacy_world()
    world["world_bible"] = {"entities": [
        {"ref": {"kind": "artifact", "id": "harmless"}, "name": "普通背景物"},
        {"ref": {"kind": KIND, "id": "unreviewed-closure"}, "name": "未审核的禁入令",
         "components": {CONFIG: {"type_id": CONFIG, "schema_version": version,
             "data": {"operation": "location_state_change", "actor_id": "unknown",
                      "source_event_id": "invented", "location_id": "unknown",
                      "duration_minutes": 720}}}},
    ]}
    candidate = compile_api(monkeypatch, "普通背景物。", world)
    assert [e.ref.storage_key for e in candidate.world.world_bible.entities] == ["artifact:harmless"]


@pytest.mark.parametrize("version",[1,99])
def test_n05_model_compilation_cannot_self_grant_scheduled_authority(monkeypatch,version):
    from app.services.npl_constraints_scheduling import CONFIG,KIND
    world=make_legacy_world()
    world["world_bible"]={"entities":[
        {"ref":{"kind":"artifact","id":"harmless"},"name":"普通背景物"},
        {"ref":{"kind":KIND,"id":"unreviewed-schedule"},"name":"未经授权的计划",
         "components":{CONFIG:{"type_id":CONFIG,"schema_version":version,"data":{
             "operation":"schedule","actor_id":"unknown","source_event_id":"fabricated",
             "rule_id":"missing","location_id":"missing","duration_minutes":30,"delay_minutes":20}}}},
    ]}
    candidate=compile_api(monkeypatch,"普通背景物。",world)
    assert [e.ref.storage_key for e in candidate.world.world_bible.entities]==["artifact:harmless"]
