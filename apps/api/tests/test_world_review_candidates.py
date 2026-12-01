"""F5-F actual fake-only compiler API; no model or user save access."""
import copy

import pytest

from app.schemas import WorldDefinition, WorldCompileRequest
from app.services.compilation_source import build_compilation_source_input
from app.services.prompt_builder import build_world_messages, WORLD_COMPILER_PROMPT_VERSION
from test_compiler_source_evidence import compile_api, coordinates, forbid_http
from test_world_bible import make_legacy_world


def provenance(kind="source_fact", excerpt="", evidence=None, *, explicit=False):
    raw = dict(source_kind=kind, source_excerpt=excerpt)
    if explicit:
        raw["evidence"] = evidence
    return raw


def report(first, second, unknowns=()):
    return {"schema_version": 1, "conflicts": [{
        "question": "港口是否开放？", "sides": [
            {"direction": "affirm", "proposition": "港口开放", "provenance": first},
            {"direction": "deny", "proposition": "港口关闭", "provenance": second},
        ]}], "unknowns": list(unknowns)}


def draft(review=None, *, reported=True):
    world = make_legacy_world()
    world["world_bible"] = {
        "conflicts": [{"id": "story", "title": "利益冲突", "description": "争夺资源",
                       "sides": ["商会", "守卫"]}],
        "unresolved_questions": ["谁在管理港口？", "谁在管理港口？"],
    }
    if reported:
        world["world_bible"]["review_candidates"] = review
    return world


def unknown(reason, p):
    return {"question": "港口何时重开？", "reason": reason, "provenance": p}


@pytest.mark.parametrize("case", ["explicit", "legacy", "same_quote", "sampled", "omitted",
                                  "bad_coordinates", "ambiguous", "inference_creative", "no_source"])
def test_opposed_candidates_keep_independent_unresolved_evidence(monkeypatch, case):
    first, second = "港口开放", "港口关闭"
    source = "# 一\n" + first + "😀\n# 二\n" + second
    if case == "sampled":
        source += "甲" * 30000
    elif case == "omitted":
        source = first + "甲" * (5000-len(first)) + second + "乙" * 45000
    elif case == "ambiguous":
        source += "\n# 三\n" + second
    elif case == "same_quote":
        second = first
    elif case == "no_source":
        source = ""
    manifest = build_compilation_source_input(source)
    def find_quote(text):
        return next((i for i, unit in enumerate(manifest.units) if text in unit.content), None)
    one, two = provenance(excerpt=first), provenance(excerpt=second)
    if case in {"explicit", "same_quote", "sampled", "bad_coordinates"}:
        one = provenance(excerpt=first, explicit=True, evidence=coordinates(manifest, find_quote(first), first))
        two = provenance(excerpt=second, explicit=True, evidence=coordinates(manifest, find_quote(second), second))
        if case == "bad_coordinates":
            two["evidence"]["char_end"] += 1
    elif case == "inference_creative":
        one = provenance("inference", first)
        two = provenance("creative_addition", second)
    if case == "omitted":
        assert second in source and find_quote(second) is None
    candidate = compile_api(monkeypatch, source, draft(report(one, two)), flat=case == "legacy")
    assert candidate.model == "mock-deepseek"
    review = candidate.review_candidates
    assert review.report_status == "reported"
    assert review.input_coverage == manifest.coverage
    assert review.input_gap == {"empty": "no_source", "sampled": "partial_source", "whole_source": "none"}[manifest.coverage]
    assert review.legacy_story_conflict_count == 1 and review.legacy_question_count == 2
    assert review.empty_draft_sections == ("rules", "history", "factions")
    conflict, = review.conflicts
    assert conflict.status == "unresolved" and conflict.opposition == "model_proposed_not_verified"
    assert [s.direction for s in conflict.sides] == ["affirm", "deny"]
    assert [s.proposition for s in conflict.sides] == ["港口开放", "港口关闭"]
    left, right = [s.provenance for s in conflict.sides]
    assert left.proposal_path[-1] == 0 and right.proposal_path[-1] == 1
    assert left.semantic_support == right.semantic_support == "not_verified"
    if case == "no_source":
        assert left.occurrence is None and left.classified_kind == "inference"
    else:
        assert left.occurrence is not None
    if case in {"omitted", "bad_coordinates", "ambiguous", "no_source"}:
        assert right.occurrence is None and right.classified_kind == "inference"
        assert right.status == {"omitted": "missing", "bad_coordinates": "invalid",
                                "ambiguous": "ambiguous", "no_source": "missing"}[case]
    else:
        assert right.occurrence is not None
    for binding in (left, right):
        if binding.occurrence:
            o = binding.occurrence
            assert source[o.char_start:o.char_end] == o.excerpt
            unit = manifest.units[o.unit_index]
            assert unit.char_start <= o.char_start < o.char_end <= unit.char_end
    if case == "inference_creative":
        assert (left.classified_kind, right.classified_kind) == ("inference", "creative_addition")
    if case == "same_quote":
        assert left.occurrence == right.occurrence  # same text is not semantic opposition
    bible = candidate.world.world_bible
    assert len(bible.conflicts) == 1 and bible.conflicts[0].sides == ["商会", "守卫"]
    assert "谁在管理港口？" in bible.unresolved_questions
    assert "review_candidates" not in bible.model_dump()
    assert WorldDefinition.model_validate_json(candidate.world.model_dump_json()) == candidate.world


@pytest.mark.parametrize("case,reason", [("literal", "explicit_unknown"),
    ("missing", "insufficient_evidence"), ("duplicate", "insufficient_evidence"),
    ("inference", "insufficient_evidence"), ("creative", "insufficient_evidence"),
    ("review", "needs_review"), ("partial", "insufficient_evidence")])
def test_unknown_questions_never_become_known_facts(monkeypatch, case, reason):
    excerpt = "何时重开尚不明确"
    source = excerpt
    p = provenance(excerpt=excerpt)
    declared = "explicit_unknown"
    if case == "missing":
        p = provenance(excerpt="不存在的摘录")
    elif case == "duplicate":
        source += "。" + excerpt
    elif case == "inference":
        p = provenance("inference", excerpt)
    elif case == "creative":
        p = provenance("creative_addition", excerpt)
    elif case == "review":
        declared = "needs_review"
    elif case == "partial":
        source = "甲"*5000 + excerpt + "乙"*45000
    raw = {"schema_version": 1, "conflicts": [], "unknowns": [unknown(declared, p)]}
    candidate = compile_api(monkeypatch, source, draft(raw))
    review = candidate.review_candidates
    item, = review.unknowns
    assert item.status == "unresolved" and item.declared_reason == declared
    assert item.reason == reason and item.question == "港口何时重开？"
    assert item.provenance.semantic_support == "not_verified"
    assert review.conflicts == ()
    if case == "partial":
        assert review.input_gap == "partial_source" and item.provenance.occurrence is None
    if case in {"literal", "review"}:
        assert item.provenance.occurrence is not None
    if case == "inference":
        assert item.provenance.classified_kind == "inference"
    if case == "creative":
        assert item.provenance.classified_kind == "creative_addition"
    assert candidate.world.world_bible.unresolved_questions.count("谁在管理港口？") == 1


@pytest.mark.parametrize("case", ["absent", "empty", "null", "extra", "version", "bool_version",
    "same_direction", "same_proposition", "blank_question", "bad_reason", "overflow", "unknown_overflow",
    "bad_side_kind", "bad_side_count"])
def test_optional_report_validation_isolated_from_legacy_preview(monkeypatch, case):
    raw = report(provenance("inference"), provenance("creative_addition"))
    if case == "empty":
        raw = {"schema_version": 1, "conflicts": [], "unknowns": []}
    elif case == "null":
        raw = None
    elif case == "extra":
        raw["resolved"] = True
    elif case in {"version", "bool_version"}:
        raw["schema_version"] = 2 if case == "version" else True
    elif case == "same_direction":
        raw["conflicts"][0]["sides"][1]["direction"] = "affirm"
    elif case == "same_proposition":
        raw["conflicts"][0]["sides"][1]["proposition"] = raw["conflicts"][0]["sides"][0]["proposition"]
    elif case == "blank_question":
        raw["conflicts"][0]["question"] = " "
    elif case == "bad_reason":
        raw["unknowns"] = [unknown("known_absent", provenance("inference"))]
    elif case == "overflow":
        raw["conflicts"] *= 17
    elif case == "unknown_overflow":
        raw["unknowns"] = [unknown("needs_review", provenance("inference"))] * 21
    elif case == "bad_side_kind":
        raw["conflicts"][0]["sides"][0]["provenance"]["source_kind"] = "canon"
    elif case == "bad_side_count":
        raw["conflicts"][0]["sides"].pop()
    source = "甲"
    world = draft(raw, reported=case != "absent")
    expected = copy.deepcopy(world)
    expected["world_bible"].pop("review_candidates", None)
    from app.services.world_compiler import normalize_world
    expected = normalize_world(WorldDefinition.model_validate(expected), source)
    candidate = compile_api(monkeypatch, source, world, flat=case == "absent")
    assert candidate.model == "mock-deepseek"
    assert candidate.review_candidates.report_status == (
        "not_reported" if case == "absent" else "reported" if case == "empty" else "invalid")
    assert not candidate.review_candidates.conflicts and not candidate.review_candidates.unknowns
    assert candidate.world == expected


@pytest.mark.parametrize("disabled,timeout", [(True, False), (False, True)])
def test_fallback_has_no_model_review_candidates(monkeypatch, disabled, timeout):
    candidate = compile_api(monkeypatch, "甲"*30000, draft(report(provenance(), provenance())),
                            disabled=disabled, timeout=timeout)
    review = candidate.review_candidates
    assert candidate.model == "local-fallback" and review.report_status == "not_reported"
    assert review.input_gap == "partial_source"
    assert not review.conflicts and not review.unknowns and not review.empty_draft_sections
    assert candidate.world.world_bible.unresolved_questions


def test_prompt_and_old_world_compatibility():
    req = WorldCompileRequest(prompt="fixture", source_text="原文")
    messages = build_world_messages(req)
    assert messages == build_world_messages(req)
    assert WORLD_COMPILER_PROMPT_VERSION == "eden-world-compiler-v12"
    assert "review_candidates" in messages[0]["content"]
    assert "Do not choose a winner" in messages[0]["content"]
    assert "Never treat unsupplied, unreported or truncated passages as absent facts" in messages[0]["content"]
    assert "literal quote establishes semantic support or genuine contradiction" in messages[0]["content"]
    world = WorldDefinition.model_validate(draft(reported=False))
    assert world.world_bible.conflicts[0].sides == ["商会", "守卫"]
    assert len(world.world_bible.unresolved_questions) == 2
    assert "review_candidates" not in world.world_bible.model_dump()
