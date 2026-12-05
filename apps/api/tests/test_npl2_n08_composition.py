"""N08 actual owner F2/F3 settlement, not fake callback graph tests."""
from copy import deepcopy

import pytest

from app.services import npl_dsl_compiler as compiler
from app.services import npl_composition_executor as n08
from app.services import npl_environment_task as n04
from app.services import npl_constraints_scheduling as n05
from app.services import opportunity_rules as op
from app.services.state_transition import migrate_world_state
from test_npl2_n06_typed_dsl import ref, effect, install
from test_npl2_n04_environment_task import rule_fixture, initial_stage, accepted_actor_event, contract as environment
from test_npl2_n05_constraints_scheduling import start
from test_npl2_n03_social_information import contract as social, interaction


def fixture(kind="sequence", *, missing=None, optional=False):
    world, initial = rule_fixture()
    social(world, "meeting-social", "relationship_change", "social-source")
    environment(world, "closure", "location_state_change", "closure-source",
                location_id="port", duration_minutes=20)
    start(world, "meeting", "apply")
    raw = {
        "schema_version": 2, "program_id": "mixed", "root": "root",
        "nodes": [
            ({"kind": kind, "id": "root", "children": ["a", "b", "c"]}
             if kind == "sequence" else
             {"kind": kind, "id": "root", "required": ["a", "b"] if optional else ["a", "b", "c"],
              "optional": ["c"] if optional else []}),
            effect("a", "social", "relationship_change", "npl_social_info", "meeting-social"),
            effect("b", "environment", "location_state_change", n04.KIND, "closure"),
            effect("c", "constraint", "apply", n05.KIND, "meeting"),
        ],
        "scope": [ref("character", "hero"), ref("character", "mira"), ref("character", "worker"),
                  ref("location", "port"), ref("npl_social_info", "meeting-social"),
                  ref(n04.KIND, "closure"), ref(n05.KIND, "meeting")],
        "audience": [ref("character", "hero")],
        "budget": {"effects": 3, "horizon_minutes": 60},
        "provenance": "Explicitly reviewed synthetic composition",
    }
    entry = install(world, raw)
    state = initial_stage(world, initial)
    for name, event in (
        ("a", interaction(state, "social-source")),
        ("b", accepted_actor_event(state, "closure-source")),
        ("c", accepted_actor_event(state, "start-source")),
    ):
        if name != missing:
            state.events.append(event)
    return world, state, entry


def execute(world, state, program_id="mixed"):
    binding = compiler.bind_reviewed_program(world, state, program_id)
    return n08.execute_reviewed_stage(world, state, binding, "hero")


@pytest.mark.parametrize("kind", ["sequence", "parallel"])
def test_three_real_owner_families_same_stage(kind):
    world, state, _ = fixture(kind)
    original = state.model_dump_json()
    result = execute(world, state)
    assert result.status == "accepted", result
    assert len(result.receipt_ids) == 3
    assert tuple(e.id for e in result.state.events[len(state.events):]) == result.receipt_ids
    assert any(r.source_character_id == "mira" and r.target_character_id == "worker"
               and r.familiarity == 1 for r in result.state.npc_relationships)
    assert not n04.location_available(world, result.state, "port")
    assert n05.row_for(world, result.state, "meeting").status == "active"
    assert not n05.rule_available(world, result.state, "work", "port")
    assert state.model_dump_json() == original
    assert result.state.turn_index == state.turn_index
    assert op.clock(result.state) == op.clock(state)
    assert migrate_world_state(world, result.state)[0] == result.state


@pytest.mark.parametrize("kind", ["sequence", "parallel"])
def test_required_late_failure_rolls_back_all_actual_effects(kind):
    world, state, _ = fixture(kind, missing="c")
    original = state.model_dump_json()
    result = execute(world, state)
    assert result.status == "blocked"
    assert result.receipt_ids == ()
    assert result.state.model_dump_json() == original
    assert state.model_dump_json() == original
    assert n04.location_available(world, state, "port")


def test_optional_missing_evidence_does_not_skip_required_effects():
    world, state, _ = fixture("parallel", missing="c", optional=True)
    result = execute(world, state)
    assert result.status == "accepted"
    assert len(result.receipt_ids) == 2
    assert not n04.location_available(world, result.state, "port")
    assert n05.rule_available(world, result.state, "work", "port")


def test_sequence_rebinds_branch_after_real_constraint():
    world, state, entry = fixture()
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"][0]["children"] = ["c", "branch"]
    raw["nodes"].append({"kind": "branch", "id": "branch", "condition": "available",
                         "then": "a", "otherwise": "b"})
    raw["conditions"] = [{"kind": "environment", "id": "available",
                          "location": ref("location", "port"), "predicate": "rule_available",
                          "rule_id": "work"}]
    assert n05.rule_available(world, state, "work", "port")
    result = execute(world, state)
    assert result.status == "accepted"
    assert len(result.receipt_ids) == 2
    assert not n04.location_available(world, result.state, "port")
    assert result.state.npc_relationships == state.npc_relationships


def test_stale_binding_and_replay_cannot_append_again():
    world, state, _ = fixture()
    binding = compiler.bind_reviewed_program(world, state, "mixed")
    result = n08.execute_reviewed_stage(world, state, binding, "hero")
    assert result.status == "accepted"
    stale = n08.execute_reviewed_stage(world, result.state, binding, "hero")
    assert stale.status == "blocked" and stale.state == result.state
    replay = execute(world, result.state)
    assert replay.status == "blocked" and replay.state == result.state


def test_nested_reviewed_child_and_digest_guard():
    world, state, entry = fixture()
    raw = entry.components[compiler.CONFIG].data
    child = compiler.bind_reviewed_program(world, state, "mixed").compiled
    parent = {"schema_version": 2, "program_id": "parent", "root": "nested",
              "nodes": [{"kind": "nested", "id": "nested", "program_id": "mixed",
                         "version": 2, "dependency_digest": child.fingerprint}],
              "scope": deepcopy(raw["scope"]), "audience": deepcopy(raw["audience"]),
              "budget": deepcopy(raw["budget"]), "provenance": "Reviewed nested invocation"}
    parent_entity = install(world, parent)
    result = execute(world, state, "parent")
    assert result.status == "accepted" and len(result.receipt_ids) == 3
    parent_entity.components[compiler.CONFIG].data["nodes"][0]["dependency_digest"] = "0" * 64
    with pytest.raises(ValueError, match="stale nested dependency"):
        compiler.bind_reviewed_program(world, state, "parent")


@pytest.mark.parametrize("kind", ["delay", "repeat"])
def test_temporal_boundary_does_not_fake_completion_or_leak_prefix(kind):
    world, state, entry = fixture()
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"][0]["children"] = ["a", "b", "temporal"]
    if kind == "delay":
        node = {"kind": "delay", "id": "temporal", "minutes": 5, "child": "c"}
    else:
        node = {"kind": "repeat", "id": "temporal", "maximum": 2,
                "interval_minutes": 5, "stop_when": "future", "child": "c"}
        raw["conditions"] = [{"kind": "game_time", "id": "future",
                              "comparison": "ge", "minute": 52560000}]
        raw["budget"]["effects"] = 4
    raw["nodes"].append(node)
    result = execute(world, state)
    assert result.status == "blocked" and result.state == state
    assert result.receipt_ids == ()


def test_parallel_duplicate_real_effect_rejected_instead_of_double_receipt():
    world, state, entry = fixture("parallel")
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"].append(effect("duplicate", "social", "relationship_change",
                                "npl_social_info", "meeting-social"))
    raw["nodes"][0]["required"].append("duplicate")
    raw["budget"]["effects"] = 4
    result = execute(world, state)
    assert result.status == "blocked" and result.state == state
