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


def test_parallel_evolution_resumes_at_real_solver_wave_barrier():
    from test_ure2_composition_interval import _request, _state
    from test_source_claim_integrity import fixture
    from app.services.ure_evolution_checkpoint import read_carry

    world, _ = fixture()
    graph = RecipeGraph(
        COMPOSITION_VERSION, "parallel-evolution-resume",
        (
            RecipeNode("craft", "evolution", 1, StageWrites(("craft",)), repeat=3),
            RecipeNode("focus", "evolution", 1, StageWrites(("focus",)), repeat=2),
        ), (), 3)
    requests = {"craft": _request(attribute="craft"),
                "focus": _request(current=10, attribute="focus")}
    scope = ("saved", "s")
    initial = _state()
    full = compose_states(graph, initial, requests, world=world,
                          checkpoint_scope=scope, interval_start_minute=100)
    first = compose_states(
        graph, initial, requests, world=world, checkpoint_scope=scope,
        interval_start_minute=100, budget_minutes=1, allow_chunking=True)
    assert first.status == "paused"
    assert first.cursor == ("craft#0", "focus#0")
    assert first.result.elapsed_minutes == 1
    resume = ResumeState(
        completed=frozenset(first.cursor), continuation=_continuation(first.cursor),
        executed_minutes=first.result.elapsed_minutes, windows=first.node_windows)
    second = compose_states(
        graph, first.candidate_state, requests, world=world, checkpoint_scope=scope,
        interval_start_minute=101, resume=resume,
        budget_minutes=2, allow_chunking=True)
    assert second.status == "completed"
    assert second.cursor == full.cursor
    assert first.result.elapsed_minutes + second.result.elapsed_minutes == 3
    assert second.candidate_state.entity_attributes == full.candidate_state.entity_attributes
    for key in ("craft", "focus"):
        assert read_carry(second.candidate_state, "character:hero", key) == \
            read_carry(full.candidate_state, "character:hero", key)
    assert second.node_windows == full.node_windows
    assert len(first.receipts) + len(second.receipts) == 5
    assert not ({(r.node_id, r.instance) for r in first.receipts}
                & {(r.node_id, r.instance) for r in second.receipts})


def test_resume_rejects_unsynchronized_parallel_evolution_cursor():
    from test_ure2_composition_interval import _request, _state
    graph = RecipeGraph(
        COMPOSITION_VERSION, "parallel-invalid-cursor",
        (RecipeNode("craft", "evolution", 1, StageWrites(("craft",)), repeat=2),
         RecipeNode("focus", "evolution", 1, StageWrites(("focus",)), repeat=2)),
        (), 2)
    resume = ResumeState(completed=frozenset(("craft#0",)),
                         continuation=(("craft", 1),), executed_minutes=1,
                         windows=(("craft", 100, 101),))
    with pytest.raises(CompositionContractError, match="wave barrier"):
        compose_states(
            graph, _state(),
            {"craft": _request(attribute="craft"),
             "focus": _request(current=10, attribute="focus")},
            resume=resume, interval_start_minute=101,
            budget_minutes=1, allow_chunking=True)


def test_long_nested_child_event_ids_retain_instance_identity():
    from app.services.ure_composition_receipts import (
        composition_child_event_id, composition_parent_event_id,
        split_composition_event,
    )
    parent = composition_parent_event_id("world", "recipe", 1, "character:lyra")
    node = "child." + "x" * 83
    identities = {
        composition_child_event_id(parent, node, 0),
        composition_child_event_id(parent, node, 1),
        composition_child_event_id(parent, node + "z", 0),
    }
    assert len(identities) == 3
    for identity in identities:
        assert len(identity) <= 96
        assert split_composition_event(identity)[0] == parent


def test_production_repeat_identity_binds_instance_and_actual_inventory():
    from app.services.ure_composition_states import _instance_request
    from app.services.ure_composition_trusted import prepare_reviewed_composition
    from app.services.world_profile import resolve_world_profile
    from test_ure2_u10_repair_closures import _small_v2_world

    world = _small_v2_world()
    state = WorldState(schema_version=17,
        entity_attributes={"character:lyra": {"ore": 1000, "iron": 0}})
    package = resolve_world_profile(world.world_bible).rule_package
    plan = prepare_reviewed_composition(
        world, package, state, package.actions["practice"],
        actor_key="character:lyra", replay_scope=("saved", "s1"),
        attempt_id="turn-1-rule-practice")
    node = plan.graph().nodes[0]
    request = plan.requests[node.node_id]
    first = _instance_request(node, request, state, 0, "act:test")[1]
    second = _instance_request(node, request, state, 1, "act:test")[1]
    assert first.attempt_id != second.attempt_id
    assert first.snapshot_digest == second.snapshot_digest
    changed = state.model_copy(deep=True)
    changed.entity_attributes["character:lyra"]["ore"] -= 2
    third = _instance_request(node, request, changed, 1, "act:test")[1]
    assert third.attempt_id == second.attempt_id
    assert third.snapshot_digest != second.snapshot_digest
    assert _instance_request(node, request, changed, 1, "act:test")[1] == third
