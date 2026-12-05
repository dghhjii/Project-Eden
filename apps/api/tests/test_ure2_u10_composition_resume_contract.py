"""U10 runtime contract tests for persisted windows, parallel repeats and budgets.

These tests exercise the detached authoritative composition runtime and its
protected WorldState checkpoint codec. The HTTP/SQLite continuation path is
covered separately by the saved-turn matrix.
"""
import json

import pytest

from app.schemas import WorldState
from app.services.ure_composition import (
    COMPOSITION_VERSION, CompositionContractError, RecipeGraph, RecipeNode,
    StageWrites,
)
from app.services.ure_composition_checkpoint import (
    ActivityCheckpoint, CompositionCheckpointError, decode_activities, put_activity,
)
from app.services.ure_composition_states import ResumeState, compose_states


def _fake_stage_apply(state, node, request, **_kwargs):
    candidate = state.model_copy(deep=True)
    key = request.get("key")
    if key is not None:
        owner = "character:lyra"
        bucket = candidate.entity_attributes.setdefault(owner, {})
        bucket[key] = bucket.get(key, 0) + request["delta"]
    return candidate, f"stub:{node.node_id}", request["minutes"], {
        "family": node.operation,
    }


def _continuation(cursor):
    counts = {}
    for key in cursor:
        node_id = key.split("#", 1)[0]
        counts[node_id] = counts.get(node_id, 0) + 1
    return tuple(sorted(counts.items()))


def test_parallel_repeats_merge_each_peer_delta_once_and_charge_shared_time(monkeypatch):
    monkeypatch.setattr(
        "app.services.ure_composition_states._stage_apply", _fake_stage_apply)
    graph = RecipeGraph(
        COMPOSITION_VERSION, "parallel-repeats",
        (
            RecipeNode("left", "production", 5, StageWrites(("ore",)), repeat=2),
            RecipeNode("right", "production", 5, StageWrites(("grain",)), repeat=2),
        ),
        (), 10)
    initial = WorldState(entity_attributes={"character:lyra": {"ore": 0, "grain": 0}})
    result = compose_states(
        graph, initial,
        {
            "left": {"key": "ore", "delta": 2, "minutes": 5},
            "right": {"key": "grain", "delta": 3, "minutes": 5},
        },
        interval_start_minute=100, budget_minutes=10, allow_chunking=True)

    attributes = result.candidate_state.entity_attributes["character:lyra"]
    assert attributes["ore"] == 4
    assert attributes["grain"] == 6
    assert result.result.elapsed_minutes == 10
    assert len(result.receipts) == 4
    assert [receipt.instance for receipt in result.receipts] == [0, 0, 1, 1]
    assert {receipt.start_minute for receipt in result.receipts[:2]} == {100}
    assert {receipt.start_minute for receipt in result.receipts[2:]} == {105}
    assert result.status == "completed"


def test_parallel_repeat_group_is_not_partially_committed_when_it_cannot_fit(monkeypatch):
    monkeypatch.setattr(
        "app.services.ure_composition_states._stage_apply", _fake_stage_apply)
    graph = RecipeGraph(
        COMPOSITION_VERSION, "parallel-repeats-over-budget",
        (
            RecipeNode("left", "production", 5, StageWrites(("ore",)), repeat=2),
            RecipeNode("right", "production", 5, StageWrites(("grain",)), repeat=2),
        ),
        (), 10)
    initial = WorldState(entity_attributes={"character:lyra": {"ore": 0, "grain": 0}})
    before = initial.model_dump(mode="json")
    with pytest.raises(CompositionContractError, match="indivisible group"):
        compose_states(
            graph, initial,
            {
                "left": {"key": "ore", "delta": 2, "minutes": 5},
                "right": {"key": "grain", "delta": 3, "minutes": 5},
            },
            interval_start_minute=100, budget_minutes=5, allow_chunking=True)
    assert initial.model_dump(mode="json") == before


def test_shared_interval_window_survives_a_paused_chunk_and_checkpoint_roundtrip(monkeypatch):
    monkeypatch.setattr(
        "app.services.ure_composition_states._stage_apply", _fake_stage_apply)
    graph = RecipeGraph(
        COMPOSITION_VERSION, "shared-window-resume",
        (
            RecipeNode("parent", "production", 5, StageWrites(("parent",))),
            RecipeNode("gate_one", "allocation", 1, StageWrites(()), repeat=16),
            RecipeNode("gate_two", "allocation", 1, StageWrites(()), repeat=16),
            RecipeNode("child", "production", 3, StageWrites(("child",)),
                       time_mode="shared_interval",
                       interval_source_node_id="parent"),
        ),
        (("parent", "gate_one"), ("gate_one", "gate_two"),
         ("gate_two", "child"), ("parent", "child")),
        10)
    requests = {
        "parent": {"key": "parent", "delta": 1, "minutes": 5},
        "gate_one": {"key": None, "delta": 0, "minutes": 0},
        "gate_two": {"key": None, "delta": 0, "minutes": 0},
        "child": {"key": "child", "delta": 1, "minutes": 3},
    }
    initial = WorldState(entity_attributes={"character:lyra": {}})
    first = compose_states(
        graph, initial, requests, interval_start_minute=100,
        budget_minutes=5, allow_chunking=True)
    assert first.status == "paused"
    assert len(first.cursor) == 32
    assert first.node_windows == (("parent", 100, 105),)
    assert first.candidate_state.entity_attributes["character:lyra"]["parent"] == 1

    activity = ActivityCheckpoint(
        activity_id="act:shared-window:test", world_id="world",
        scope=("saved", "session"), actor_key="character:lyra",
        source_rule_id="plan", review_revision="a" * 64,
        recipe_id="shared-window-resume", recipe_digest="b" * 64,
        dependency_digest="c" * 64, status="paused",
        cursor=first.cursor, continuation=_continuation(first.cursor),
        windows=first.node_windows, baseline_minute=100,
        elapsed_minutes=first.result.elapsed_minutes, turn_index=1)
    checkpoint_state = first.candidate_state.model_copy(deep=True)
    checkpoint_state.turn_index = 1
    put_activity(checkpoint_state, activity)
    restored = decode_activities(checkpoint_state)[activity.activity_id]
    assert restored.windows == (("parent", 100, 105),)
    duplicate_body = activity.body()
    duplicate_body["cursor"] = ["parent#0", "parent#0"]
    with pytest.raises(CompositionCheckpointError, match="duplicate"):
        ActivityCheckpoint.from_body(duplicate_body)
    noncanonical_body = activity.body()
    noncanonical_body["cursor"] = ["parent#00"]
    with pytest.raises(CompositionCheckpointError, match="cursor"):
        ActivityCheckpoint.from_body(noncanonical_body)
    mismatched_body = activity.body()
    mismatched_body["continuation"] = [["parent", 2]]
    with pytest.raises(CompositionCheckpointError, match="does not match continuation"):
        ActivityCheckpoint.from_body(mismatched_body)

    # A version-1 document remains readable; it simply has no saved windows.
    legacy_body = activity.body()
    legacy_body.pop("windows")
    checkpoint_state.ure_composition_checkpoints_json = json.dumps(
        {"version": 1, "activities": [legacy_body]},
        sort_keys=True, separators=(",", ":"))
    legacy = decode_activities(checkpoint_state)[activity.activity_id]
    assert legacy.windows == ()

    # Restore the v2 document and resume with the exact accepted cursor/window.
    put_activity(checkpoint_state, activity)
    restored = decode_activities(checkpoint_state)[activity.activity_id]
    resume = ResumeState(
        completed=frozenset(restored.cursor),
        continuation=restored.continuation,
        executed_minutes=restored.elapsed_minutes,
        windows=restored.windows,
        turn_index=restored.turn_index)
    stale_state = checkpoint_state.model_copy(deep=True)
    stale_state.turn_index = 2
    with pytest.raises(CompositionContractError, match="immediately following turn"):
        compose_states(
            graph, stale_state, requests, interval_start_minute=105,
            resume=resume, budget_minutes=5, allow_chunking=True)
    expired_state = checkpoint_state.model_copy(deep=True)
    with pytest.raises(CompositionContractError, match="source-window boundary"):
        compose_states(
            graph, expired_state, requests, interval_start_minute=106,
            resume=resume, budget_minutes=5, allow_chunking=True)
    second = compose_states(
        graph, checkpoint_state, requests, interval_start_minute=105,
        resume=resume, budget_minutes=5, allow_chunking=True)

    attributes = second.candidate_state.entity_attributes["character:lyra"]
    assert second.status == "completed"
    assert attributes["parent"] == 1
    assert attributes["child"] == 1
    child_receipt = next(r for r in second.receipts if r.node_id == "child")
    assert child_receipt.start_minute == 100
    assert second.node_windows == (("child", 100, 103), ("parent", 100, 105))


def test_atomic_refusal_discards_new_cursor_and_interval_windows(monkeypatch):
    def refusing_stage(state, node, request, **kwargs):
        if node.node_id == "fail":
            raise ValueError("lawful stage refusal")
        return _fake_stage_apply(state, node, request, **kwargs)

    monkeypatch.setattr(
        "app.services.ure_composition_states._stage_apply", refusing_stage)
    graph = RecipeGraph(
        COMPOSITION_VERSION, "atomic-rollback",
        (
            RecipeNode("parent", "production", 5, StageWrites(("parent",))),
            RecipeNode("fail", "production", 1, StageWrites(("failure",))),
        ),
        (("parent", "fail"),), 10)
    initial = WorldState(entity_attributes={"character:lyra": {}})
    result = compose_states(
        graph, initial,
        {
            "parent": {"key": "parent", "delta": 1, "minutes": 5},
            "fail": {"key": "failure", "delta": 1, "minutes": 1},
        },
        interval_start_minute=100, failure_policy="atomic")

    assert result.status == "stopped"
    assert result.cursor == ()
    assert result.node_windows == ()
    assert result.result.elapsed_minutes == 0
    assert result.candidate_state.model_dump(mode="json") == initial.model_dump(mode="json")


def test_accepted_branch_decision_and_skip_set_survive_a_chunk_boundary(monkeypatch):
    monkeypatch.setattr(
        "app.services.ure_composition_states._stage_apply", _fake_stage_apply)
    from app.services.ure_composition_branch import BranchOn, BranchPlan

    graph = RecipeGraph(
        COMPOSITION_VERSION, "branch-resume",
        (
            RecipeNode("source", "production", 5, StageWrites(("source",))),
            RecipeNode("true_path", "production", 5, StageWrites(("result",))),
            RecipeNode("false_path", "production", 5, StageWrites(("result",))),
        ),
        (), 15)
    branch = BranchPlan(
        "choose", BranchOn("source", "minutes", "ge", 5),
        ("true_path",), ("false_path",))
    requests = {
        "source": {"key": "source", "delta": 1, "minutes": 5},
        "true_path": {"key": "result", "delta": 1, "minutes": 5},
        "false_path": {"key": "result", "delta": 1, "minutes": 5},
    }
    initial = WorldState(entity_attributes={"character:lyra": {}})
    first = compose_states(
        graph, initial, requests, branches=(branch,),
        interval_start_minute=100, budget_minutes=5, allow_chunking=True)
    assert first.status == "paused"
    assert first.cursor == ("source#0",)
    assert first.branch_decisions == (("choose", True),)
    assert first.skipped == ("false_path",)

    resume = ResumeState(
        completed=frozenset(first.cursor),
        decisions=first.branch_decisions,
        skipped=first.skipped,
        continuation=_continuation(first.cursor),
        executed_minutes=first.result.elapsed_minutes)
    second = compose_states(
        graph, first.candidate_state, requests, branches=(branch,),
        interval_start_minute=105, resume=resume,
        budget_minutes=5, allow_chunking=True)
    attributes = second.candidate_state.entity_attributes["character:lyra"]
    assert second.status == "completed"
    assert second.cursor == ("source#0", "true_path#0")
    assert second.branch_decisions == (("choose", True),)
    assert second.skipped == ("false_path",)
    assert attributes == {"source": 1, "result": 1}
    assert "false_path" not in attributes


def test_v2_recipe_load_allows_shared_writes_only_across_exclusive_branch_sides():
    from app.services.rule_engine import CompositionSpecV2

    spec = CompositionSpecV2.model_validate({
        "version": 2, "recipe_id": "branch-write-alternatives",
        "nodes": [
            {"node_id": "source", "rule_id": "source_rule",
             "operation": "evolution", "minutes": 1, "writes": ["source"]},
            {"node_id": "success", "rule_id": "success_rule",
             "operation": "evolution", "minutes": 1, "writes": ["result"]},
            {"node_id": "failure", "rule_id": "failure_rule",
             "operation": "evolution", "minutes": 1, "writes": ["result"]},
        ],
        "edges": [["source", "success"], ["source", "failure"]],
        "branches": [{
            "branch_id": "choose", "source_node_id": "source",
            "fact": "minutes", "operator": "ge", "threshold": 1,
            "when_true": ["success"], "when_false": ["failure"],
        }],
        "max_total_minutes": 3,
    })
    assert spec.branches[0].when_true == ["success"]
    assert spec.branches[0].when_false == ["failure"]


def test_co_selected_branch_peers_still_reject_shared_write_conflicts():
    from app.services.rule_engine import CompositionSpecV2

    with pytest.raises(ValueError, match="parallel composition write conflict"):
        CompositionSpecV2.model_validate({
            "version": 2, "recipe_id": "branch-peer-conflict",
            "nodes": [
                {"node_id": "source", "rule_id": "source_rule",
                 "operation": "evolution", "minutes": 1, "writes": ["source"]},
                {"node_id": "success_a", "rule_id": "a_rule",
                 "operation": "evolution", "minutes": 1, "writes": ["result"]},
                {"node_id": "success_b", "rule_id": "b_rule",
                 "operation": "evolution", "minutes": 1, "writes": ["result"]},
                {"node_id": "failure", "rule_id": "failure_rule",
                 "operation": "evolution", "minutes": 1, "writes": ["result"]},
            ],
            "edges": [["source", "success_a"], ["source", "success_b"],
                      ["source", "failure"]],
            "branches": [{
                "branch_id": "choose", "source_node_id": "source",
                "fact": "minutes", "operator": "ge", "threshold": 1,
                "when_true": ["success_a", "success_b"],
                "when_false": ["failure"],
            }],
            "max_total_minutes": 3,
        })


def test_atomic_refusal_on_resume_preserves_prior_branch_decision_and_cursor(monkeypatch):
    def refusing_stage(state, node, request, **kwargs):
        if node.node_id == "fail":
            raise ValueError("lawful stage refusal")
        return _fake_stage_apply(state, node, request, **kwargs)

    monkeypatch.setattr(
        "app.services.ure_composition_states._stage_apply", refusing_stage)
    from app.services.ure_composition_branch import BranchOn, BranchPlan

    graph = RecipeGraph(
        COMPOSITION_VERSION, "branch-atomic-resume",
        (
            RecipeNode("source", "production", 5, StageWrites(("source",))),
            RecipeNode("true_path", "production", 5, StageWrites(("result",))),
            RecipeNode("false_path", "production", 5, StageWrites(("result",))),
            RecipeNode("fail", "production", 1, StageWrites(("failure",))),
        ),
        (("source", "true_path"), ("source", "false_path"),
         ("true_path", "fail")),
        20)
    branch = BranchPlan(
        "choose", BranchOn("source", "minutes", "ge", 5),
        ("true_path",), ("false_path",))
    requests = {
        "source": {"key": "source", "delta": 1, "minutes": 5},
        "true_path": {"key": "result", "delta": 1, "minutes": 5},
        "false_path": {"key": "result", "delta": 1, "minutes": 5},
        "fail": {"key": "failure", "delta": 1, "minutes": 1},
    }
    initial = WorldState(entity_attributes={"character:lyra": {}})
    first = compose_states(
        graph, initial, requests, branches=(branch,),
        interval_start_minute=100, budget_minutes=5, allow_chunking=True)
    assert first.status == "paused"
    assert first.cursor == ("source#0",)
    assert first.branch_decisions == (("choose", True),)
    assert first.skipped == ("false_path",)

    resume = ResumeState(
        completed=frozenset(first.cursor),
        decisions=first.branch_decisions,
        skipped=first.skipped,
        continuation=_continuation(first.cursor),
        executed_minutes=first.result.elapsed_minutes,
        windows=first.node_windows)
    second = compose_states(
        graph, first.candidate_state, requests, branches=(branch,),
        interval_start_minute=105, resume=resume,
        budget_minutes=5, allow_chunking=True, failure_policy="atomic")

    assert second.status == "stopped"
    assert second.cursor == first.cursor
    assert second.branch_decisions == first.branch_decisions
    assert second.skipped == first.skipped
    assert second.node_windows == first.node_windows
    assert second.candidate_state.model_dump(mode="json") == \
        first.candidate_state.model_dump(mode="json")


def test_v2_recipe_rejects_a_branch_edge_that_would_create_a_cycle():
    from app.services.rule_engine import CompositionSpecV2

    with pytest.raises(Exception, match="cycle"):
        CompositionSpecV2.model_validate({
            "version": 2, "recipe_id": "branch-cycle",
            "nodes": [
                {"node_id": "upstream", "rule_id": "upstream_rule",
                 "operation": "evolution", "minutes": 1, "writes": ["a"]},
                {"node_id": "source", "rule_id": "source_rule",
                 "operation": "evolution", "minutes": 1, "writes": ["b"]},
            ],
            "edges": [["upstream", "source"]],
            "branches": [{
                "branch_id": "invalid", "source_node_id": "source",
                "fact": "minutes", "operator": "ge", "threshold": 1,
                "when_true": ["upstream"], "when_false": [],
            }],
            "max_total_minutes": 2,
        })


def test_resume_rejects_a_completed_node_whose_dependency_is_not_complete(monkeypatch):
    monkeypatch.setattr(
        "app.services.ure_composition_states._stage_apply", _fake_stage_apply)
    graph = RecipeGraph(
        COMPOSITION_VERSION, "cursor-before-dependency",
        (
            RecipeNode("source", "production", 1, StageWrites(("source",))),
            RecipeNode("child", "production", 1, StageWrites(("child",))),
        ),
        (("source", "child"),), 2)
    corrupt = ResumeState(
        completed=frozenset({"child#0"}),
        continuation=(("child", 1),))
    with pytest.raises(CompositionContractError, match="before its dependencies"):
        compose_states(
            graph, WorldState(entity_attributes={"character:lyra": {}}),
            {
                "source": {"key": "source", "delta": 1, "minutes": 1},
                "child": {"key": "child", "delta": 1, "minutes": 1},
            },
            resume=corrupt, budget_minutes=2, allow_chunking=True)


def test_unconditional_parallel_peers_still_reject_shared_writes():
    from app.services.rule_engine import CompositionSpecV2

    with pytest.raises(ValueError, match="parallel composition write conflict"):
        CompositionSpecV2.model_validate({
            "version": 2, "recipe_id": "unconditional-peer-conflict",
            "nodes": [
                {"node_id": "left", "rule_id": "left_rule",
                 "operation": "evolution", "minutes": 1, "writes": ["shared"]},
                {"node_id": "right", "rule_id": "right_rule",
                 "operation": "evolution", "minutes": 1, "writes": ["shared"]},
            ],
            "edges": [], "max_total_minutes": 2,
        })


def test_branch_successor_cannot_appear_on_both_sides():
    from app.services.rule_engine import CompositionSpecV2

    with pytest.raises(ValueError, match="cannot be selected and skipped"):
        CompositionSpecV2.model_validate({
            "version": 2, "recipe_id": "overlapping-branch",
            "nodes": [
                {"node_id": "source", "rule_id": "source_rule",
                 "operation": "evolution", "minutes": 1, "writes": ["source"]},
                {"node_id": "target", "rule_id": "target_rule",
                 "operation": "evolution", "minutes": 1, "writes": ["result"]},
            ],
            "edges": [["source", "target"]],
            "branches": [{
                "branch_id": "choose", "source_node_id": "source",
                "fact": "minutes", "operator": "ge", "threshold": 1,
                "when_true": ["target"], "when_false": ["target"],
            }],
            "max_total_minutes": 2,
        })


def test_shared_interval_parent_is_an_implicit_dependency(monkeypatch):
    monkeypatch.setattr(
        "app.services.ure_composition_states._stage_apply", _fake_stage_apply)
    graph = RecipeGraph(
        COMPOSITION_VERSION, "implicit-interval-parent",
        (
            RecipeNode("parent", "production", 5, StageWrites(("parent",))),
            RecipeNode("child", "production", 3, StageWrites(("child",)),
                       time_mode="shared_interval",
                       interval_source_node_id="parent"),
        ),
        (), 5)
    assert graph.parallel_groups() == (("parent",), ("child",))
    composed = compose_states(
        graph, WorldState(entity_attributes={"character:lyra": {}}),
        {
            "parent": {"key": "parent", "delta": 1, "minutes": 5},
            "child": {"key": "child", "delta": 1, "minutes": 3},
        },
        interval_start_minute=100, budget_minutes=10)
    assert composed.result.elapsed_minutes == 5
    assert dict((name, (start, end)) for name, start, end in composed.node_windows) == {
        "parent": (100, 105), "child": (100, 103)}
    assert composed.candidate_state.entity_attributes["character:lyra"] == {
        "parent": 1, "child": 1}


def test_shared_interval_dependency_cycle_is_rejected():
    with pytest.raises(ValueError, match="cycle"):
        RecipeGraph(
            COMPOSITION_VERSION, "interval-cycle",
            (
                RecipeNode("parent", "production", 5, StageWrites(("parent",))),
                RecipeNode("child", "production", 3, StageWrites(("child",)),
                           time_mode="shared_interval",
                           interval_source_node_id="parent"),
            ),
            (("child", "parent"),), 5).validate_time_model()


def test_shared_interval_parent_and_child_cannot_be_opposite_branch_outcomes():
    from app.services.rule_engine import CompositionSpecV2

    with pytest.raises(ValueError, match="opposite branch outcomes"):
        CompositionSpecV2.model_validate({
            "version": 2, "recipe_id": "interval-branch-conflict",
            "nodes": [
                {"node_id": "source", "rule_id": "source_rule",
                 "operation": "evolution", "minutes": 1, "writes": ["source"]},
                {"node_id": "parent", "rule_id": "parent_rule",
                 "operation": "production", "minutes": 5, "writes": ["parent"]},
                {"node_id": "child", "rule_id": "child_rule",
                 "operation": "production", "minutes": 3, "writes": ["child"],
                 "time_mode": "shared_interval",
                 "interval_source_node_id": "parent"},
            ],
            "edges": [["source", "parent"], ["source", "child"]],
            "branches": [{
                "branch_id": "choose", "source_node_id": "source",
                "fact": "minutes", "operator": "ge", "threshold": 1,
                "when_true": ["parent"], "when_false": ["child"],
            }],
            "max_total_minutes": 6,
        })
