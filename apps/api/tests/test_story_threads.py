"""F7-E03-B: snapshot-only goal-thread grouping consumed by the real prompt."""
from dataclasses import replace
import asyncio
import json

import pytest

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import (
    CharacterProfile, GameTurnRequest, NPCGoalDefinition, NPCGoalRecord, StateDelta, WorldState,
)
from app.services import story_director
from app.services.completion_port import ModelResult
from app.services.decision_router import ActionRoute
from app.services.narrative_consistency import newly_accepted_event_ids
from app.services.actor_evidence import actor_known_events
from app.services.prompt_builder import build_story_messages
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION, StateTransitionService
from app.services.state_engine import create_initial_world_state
from app.services.story_graph import GRAPH_VERSION, GraphEdge, GraphNode, StoryGraphView, build_story_graph
from app.services.story_patterns import detect_story_patterns
from app.services.npl_multi_event import director_event_relation_context
from app.services.story_threads import (
    director_thread_context,
    director_thread_relation_context,
    director_persistent_thread_context,
    summarize_goal_threads,
    summarize_thread_relations,
)
from test_f6_exit_matrix import NEUTRAL, seed, ok
from test_local_npc_behavior import fixture, offline
from test_story_patterns import prepare as progress_fixture
from test_goal_obstruction import prepare as obstruction_fixture
from test_event_semantics import dynamic, event
from test_state_engine import (
    _add_plan_schedules, _add_test_goals, make_opening, make_world as travel_test_world,
)


def accepted(world, current, payload):
    delta = StateDelta.model_validate(payload)
    outcome = StateTransitionService.apply_with_outcome(world, current, delta, current.turn_index + 1)
    assert outcome.status == "accepted" and not outcome.warnings
    return outcome.state, detect_story_patterns(world, current, outcome.state, delta,
        outcome.receipts, newly_accepted_event_ids(current, outcome.state))


def thread(rows, goal="g1"):
    return next(t for t in rows if t.goal_key == ("mira", goal))


@pytest.mark.parametrize("prepare,task_id", [(progress_fixture, "shared"), (obstruction_fixture, "verify")])
def test_actual_accepted_records_grouped_without_recreating_e02(prepare, task_id):
    world, current, payload = prepare()
    final, patterns = accepted(world, current, payload)
    assert len(patterns) == 1  # E02 existed during this invocation, not part of B's output.
    before = final.model_dump_json()
    graph = build_story_graph(world, final)
    rows = summarize_goal_threads(graph)
    summary = thread(rows)
    assert summary.plan_ids == ("inspect",) and summary.task_ids == (task_id,)
    assert summary.observed_turn == final.turn_index
    assert summary.condition == "evidence_unavailable"  # Task/plan evidence is not goal evidence.
    assert all(task_id not in t.task_ids for t in rows if t.goal_key != summary.goal_key)
    restored = WorldState.model_validate_json(before)
    assert summarize_goal_threads(build_story_graph(world, restored)) == rows
    assert final.model_dump_json() == before
    request = GameTurnRequest(world=world, world_state=restored, player_action="观察")
    ctx = dynamic(build_story_messages(request))
    expected = json.loads(json.dumps(director_thread_context(graph)))
    assert ctx["director_goal_threads"] == expected
    assert "current_patterns" not in json.dumps(expected)
    assert patterns[0].kind not in json.dumps(expected)
    assert ctx["director_story_graph"]["turn_index"] == final.turn_index


@pytest.mark.parametrize("defect", ["no_member_edge", "wrong_goal", "ambiguous_membership", "duplicate_node",
    "future_node", "pruned_source", "private_source", "window_cap", "legacy", "future_schema"])
def test_group_membership_and_evidence_fail_closed(defect):
    world, current, payload = progress_fixture()
    final, _ = accepted(world, current, payload)
    graph = build_story_graph(world, final)
    key = ("task", "shared")
    if defect == "no_member_edge":
        graph = replace(graph, edges=tuple(e for e in graph.edges if not (
            e.kind == "belongs_to_goal" and e.source == key)))
    elif defect == "wrong_goal":
        final.tasks[0].goal_id = "g2"
        graph = build_story_graph(world, final)
    elif defect == "ambiguous_membership":
        graph = replace(graph, edges=graph.edges + (GraphEdge("belongs_to_goal", key, ("goal", "mira", "g2")),))
    elif defect == "duplicate_node":
        graph = replace(graph, nodes=graph.nodes + tuple(n for n in graph.nodes if n.key == key))
    elif defect == "future_node":
        graph = replace(graph, nodes=tuple(replace(n, revision=graph.turn_index + 1) if n.key == key else n
                                           for n in graph.nodes))
    else:
        source = final.tasks[0].related_event_ids[-1]
        if defect == "pruned_source":
            final.events = [e for e in final.events if e.id != source]
            _prune_n11_relations(final)
        elif defect == "private_source":
            next(e for e in final.events if e.id == source).known_by_character_ids = ["mira"]
        elif defect == "window_cap":
            final.minute_of_day += 1
            final.events.extend(event(f"later-{i}", turn=final.turn_index, minute=final.minute_of_day,
                                      participants=("hero",), known=("hero",)) for i in range(8))
        else:
            final.schema_version = 12 if defect == "legacy" else CURRENT_WORLD_STATE_SCHEMA_VERSION + 1
        graph = build_story_graph(world, final)
    rows = summarize_goal_threads(graph)
    assert not any("shared" in t.task_ids for t in rows if t.goal_key == ("mira", "g1"))
    if defect == "wrong_goal":
        assert thread(rows, "g2").task_ids == ("shared",)
    else:
        assert not any("shared" in t.task_ids for t in rows)
    if defect in {"legacy", "future_schema"}:
        assert not rows


@pytest.mark.parametrize("status,progress,condition", [
    ("active", 60, "goal_active"), ("suspended", 60, "goal_suspended"),
    ("completed", 100, "goal_completed"), ("failed", 60, "goal_failed")])
def test_actual_goal_record_condition_not_inferred_ending(status, progress, condition):
    world, current = fixture()
    final, _ = accepted(world, current, {"time_advance_minutes": 0,
        "npc_goal_updates": [{"character_id": "mira", "goal_id": "g1", "status": status,
            "progress": progress, "source_event_id": "market-dispute"}]})
    row = thread(summarize_goal_threads(build_story_graph(world, final)))
    assert row.condition == condition
    assert row.goal_evidence_ids == ("market-dispute",)
    final.npc_goals[0].last_event_id = "missing"
    row = thread(summarize_goal_threads(build_story_graph(world, final)))
    assert row.condition == "evidence_unavailable" and not row.goal_evidence_ids


def test_goal_thread_lifecycle_milestones_and_branch_predicates_are_evidence_bound():
    world, current, payload = obstruction_fixture()
    payload["npc_goal_updates"] = [{
        "character_id": "mira", "goal_id": "g1", "status": "active",
        "progress": 80, "source_event_id": "market-dispute",
    }]
    payload["task_updates"][0]["status"] = "completed"
    payload["task_updates"][0]["progress"] = 100
    final, _ = accepted(world, current, payload)

    row = thread(summarize_goal_threads(build_story_graph(world, final)))
    assert row.thread_id.startswith("goal-thread-")
    assert row.condition == "goal_active"
    assert row.lifecycle_state == "stalled"  # The accepted plan is paused.
    assert "work_blocked" in row.branch_predicates
    task_milestone = next(item for item in row.milestones if item.kind == "task_completed")
    assert task_milestone.record_id == "verify"
    assert "turn-6-new-evidence" in task_milestone.evidence_ids
    prompt_context = dynamic(build_story_messages(GameTurnRequest(
        world=world, world_state=final, player_action="观察",
    )))
    prompt_thread = next(t for t in prompt_context["director_goal_threads"]
                         if t["goal_key"] == ["mira", "g1"])
    assert "work_blocked" in prompt_thread["branch_predicates"]
    assert any(m["kind"] == "task_completed" and m["record_id"] == "verify"
               for m in prompt_thread["milestones"])
    prompt_goal = next(n for n in prompt_context["director_story_graph"]["nodes"]
                       if n["key"] == ["goal", "mira", "g1"])
    assert prompt_goal["progress"] == 80

    terminal, _ = accepted(world, final, {
        "time_advance_minutes": 0,
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": "completed",
            "progress": 100, "source_event_id": "turn-6-new-evidence",
        }],
    })
    terminal_row = thread(summarize_goal_threads(build_story_graph(world, terminal)))
    assert terminal_row.lifecycle_state == "resolving"  # Paused work is still open.
    assert "goal_completed" in terminal_row.branch_predicates
    assert "terminal_goal_work_pending" in terminal_row.branch_predicates
    assert not any("closed" in item.kind or "ending" in item.kind
                   for item in terminal_row.milestones)

    restored = WorldState.model_validate_json(terminal.model_dump_json())
    restored_row = thread(summarize_goal_threads(build_story_graph(world, restored)))
    assert restored_row.thread_id == terminal_row.thread_id
    assert restored_row.milestones == terminal_row.milestones

    terminal.npc_goals[0].last_event_id = "missing"
    missing_row = thread(summarize_goal_threads(build_story_graph(world, terminal)))
    assert missing_row.condition == "evidence_unavailable"
    assert missing_row.lifecycle_state == "evidence_unavailable"
    assert "goal_completed" not in missing_row.branch_predicates


class FakePrimary:
    configured = True
    model = "fake-f7-threads"

    def __init__(self, first, payload, task_id):
        self.first, self.payload, self.task_id = first, payload, task_id
        self.contexts = []

    async def complete(self, messages, **kwargs):
        ctx = dynamic(messages)
        self.contexts.append(ctx)
        delta = {"time_advance_minutes": 0}
        if ctx["turn_index"] == self.first:
            delta = self.payload
        else:
            # This fake model actually branches on the new prompt field.
            # It cannot select g1 from a task under g2 or a missing membership.
            required_predicate = "work_blocked" if self.task_id == "verify" else "work_in_progress"
            matching = [t for t in ctx.get("director_goal_threads", [])
                        if t["goal_key"] == ["mira", "g1"] and t["condition"] == "goal_active"
                        and t["thread_id"].startswith("goal-thread-")
                        and t["lifecycle_state"] in {"developing", "stalled"}
                        and required_predicate in t["branch_predicates"]
                        and isinstance(t["milestones"], list)
                        and "inspect" in t["plan_ids"] and self.task_id in t["task_ids"]]
            if len(matching) == 1:
                refs = [e["source"][1] for e in ctx["director_story_graph"]["edges"]
                        if e["kind"] == "record_reference" and e["target"] == ["task", self.task_id]
                        and any(n["key"] == e["source"] and n["revision"] == ctx["turn_index"]
                                for n in ctx["director_story_graph"]["nodes"])]
                if len(refs) == 1:
                    # A separate NEW proposal and occurrence, not replay of
                    # prior E02 or automatic mutation by the graph.
                    delta["events"] = [{"id": "thread-followup", "summary": "核验后续记录",
                        "participant_character_ids": ["mira"], "caused_by_event_ids": refs,
                        "importance": 2}]
                    delta["npc_goal_updates"] = [{"character_id": "mira", "goal_id": "g1",
                        "status": "active", "progress": 30, "source_event_id": "thread-followup"}]
        return ModelResult(content=json.dumps({"turn": NEUTRAL.model_dump(mode="json"), "state_delta": delta}),
                           model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10})


@pytest.mark.parametrize("mode", ["progress", "obstruction", "different_goal"])
def test_real_prompt_consumer_changes_only_matching_goal_and_no_pattern_replay(offline, monkeypatch, mode):
    world, initial, payload = obstruction_fixture() if mode == "obstruction" else progress_fixture()
    task_id = "verify" if mode == "obstruction" else "shared"
    if mode == "different_goal":
        initial.tasks[0].goal_id = payload["task_updates"][0]["goal_id"] = "g2"
    payload["npc_goal_updates"] = [{"character_id": "mira", "goal_id": "g1", "status": "active",
        "progress": 20, "source_event_id": "market-dispute"}]
    fake = FakePrimary(initial.turn_index, payload, task_id)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")
    monkeypatch.setattr(main_module, "route_player_action", route)
    observed_patterns = []
    real = main_module.coordinate_turn
    async def capture(*args, **kwargs):
        candidate = await real(*args, **kwargs)
        observed_patterns.append(candidate.story_patterns)
        assert not hasattr(candidate, "goal_threads")
        return candidate
    monkeypatch.setattr(main_module, "coordinate_turn", capture)
    sid = seed(world, initial)
    snapshot = initial.model_dump(mode="json")
    expected = []
    first = initial.turn_index
    for revision in (first + 1, first + 2):
        expected.append(json.loads(json.dumps(director_thread_context(
            build_story_graph(world, WorldState.model_validate(snapshot))))))
        ep = ok(offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                    "world_state": snapshot, "player_action": "我想与在场同伴谈谈近况"}))
        body = {"player_action": "我想与在场同伴谈谈近况", "request_id": f"thread-{revision}"}
        saved = ok(offline.post(f"/api/sessions/{sid}/turns", json=body))
        assert saved["model"] == ep["model"] == fake.model
        snapshot = saved["world_state"]
        assert snapshot == ep["world_state"] and saved["turn"] == ep["turn"]
        assert snapshot["turn_index"] == revision
        assert snapshot["model_usage_total_calls"] == revision - first
        assert (snapshot["day_index"], snapshot["minute_of_day"]) == (initial.day_index, initial.minute_of_day)
        changed = revision == first + 2 and mode != "different_goal"
        assert snapshot["npc_goals"][0]["progress"] == (30 if changed else 20)
        assert snapshot["npc_goals"][1]["progress"] == initial.npc_goals[1].progress
        assert sum(e["id"] == f"turn-{revision}-thread-followup" for e in snapshot["events"]) == int(changed)
        assert "goal_threads" not in saved and "goal_threads" not in snapshot
        before = len(fake.contexts)
        replay = offline.post(f"/api/sessions/{sid}/turns", json=body)
        assert replay.status_code == 409 and replay.json()["detail"]["code"] == "request_already_committed"
        assert len(fake.contexts) == before
        restored = get_session(sid)
        assert restored["world_state"].model_dump(mode="json") == snapshot
        assert restored["runtime_metadata"].total_calls == revision - first
        assert restored["turn_count"] == revision
    assert len(observed_patterns) == 4
    assert observed_patterns[0] == observed_patterns[1]
    assert len(observed_patterns[0]) == int(mode != "different_goal")
    assert observed_patterns[2:] == [(), ()]
    assert [ctx["turn_index"] for ctx in fake.contexts] == [first, first, first+1, first+1]
    for ctx, rows in zip(fake.contexts, [expected[0], expected[0], expected[1], expected[1]]):
        assert ctx.get("director_goal_threads", []) == rows
        assert "current_patterns" not in json.dumps(rows)
        assert "joint_task_progress" not in json.dumps(rows)
        assert "goal_execution_obstruction" not in json.dumps(rows)
    row = next(t for t in expected[1] if t["goal_key"] == ["mira", "g1"])
    assert row["plan_ids"] == ["inspect"] and row["condition"] == "goal_active"
    assert row["task_ids"] == ([] if mode == "different_goal" else [task_id])
    if mode == "different_goal":
        assert next(t for t in expected[1] if t["goal_key"] == ["mira", "g2"])["task_ids"] == [task_id]


def test_branch_predicates_survive_bounded_milestone_display_cap():
    root = ("goal", "mira", "g1")
    nodes = [GraphNode(root, 10, "completed", 100)]
    edges = []

    def add_event(event_id, revision):
        key = ("event", event_id)
        nodes.append(GraphNode(key, revision, known_by=("mira",)))
        return key

    goal_event = add_event("goal-completed", 10)
    edges.append(GraphEdge("record_reference", goal_event, root))

    for index, revision in enumerate((6, 7)):
        plan = ("plan", f"plan-{index}")
        evidence = add_event(f"plan-evidence-{index}", revision)
        nodes.append(GraphNode(plan, revision, "completed"))
        edges.extend((
            GraphEdge("belongs_to_goal", plan, root),
            GraphEdge("record_reference", evidence, plan),
        ))

    for index, revision in enumerate((8, 9)):
        task = ("task", f"task-{index}")
        evidence = add_event(f"task-evidence-{index}", revision)
        nodes.append(GraphNode(task, revision, "completed", 100))
        edges.extend((
            GraphEdge("belongs_to_goal", task, root),
            GraphEdge("record_reference", evidence, task),
        ))

    first = ("opportunity", "slot")
    second = ("opportunity", "slot-2")
    nodes.extend((
        GraphNode(first, 4, "claimed_by_npc"),
        GraphNode(second, 5, "claimed_by_npc"),
    ))
    edges.extend((
        GraphEdge("belongs_to_goal", first, root),
        GraphEdge("belongs_to_goal", second, root),
        GraphEdge("opportunity_declined_by_player", add_event("old-waiver", 1), first),
        GraphEdge("opportunity_claimed_by_npc", add_event("npc-claim", 2), first),
        GraphEdge("opportunity_opened", add_event("opened", 3), second),
        GraphEdge("opportunity_claimed_by_npc", add_event("npc-claim-2", 5), second),
    ))

    graph = StoryGraphView(
        version=GRAPH_VERSION,
        state_schema_version=13,
        turn_index=10,
        game_clock=(3, 0),
        nodes=tuple(nodes),
        edges=tuple(edges),
    )
    row = thread(summarize_goal_threads(graph))
    assert len(row.milestones) == 8
    assert not any(item.kind == "opportunity_declined_by_player" for item in row.milestones)
    assert "opportunity_declined_by_player" in row.branch_predicates
    assert "opportunity_claimed_by_npc" in row.branch_predicates


class TerminalGoalChoiceFakePrimary:
    configured = True
    model = "fake-f7-terminal-goal-choice"

    def __init__(self):
        self.choices = []
        self.contexts = []

    async def complete(self, messages, **kwargs):
        ctx = dynamic(messages)
        self.contexts.append(ctx)
        rows = ctx.get("director_goal_threads", [])
        g1 = next(row for row in rows if row["goal_key"] == ["mira", "g1"])
        g2 = next(row for row in rows if row["goal_key"] == ["mira", "g2"])
        predicates = set(g1["branch_predicates"])
        assert g1["condition"] in {"goal_completed", "goal_failed"}
        assert g2["condition"] == "goal_active"
        assert g2["lifecycle_state"] == "developing"
        assert "goal_active" in g2["branch_predicates"]
        policy = ctx["director_goal_thread_policy"]
        assert "terminal_goal_work_pending" in policy
        assert "goal_terminal_work_clear" in policy
        assert "不等于剧情线程闭合或全局结局" in policy
        assert "global_ending" not in ctx
        assert "world_ending" not in ctx
        assert not ({"closed", "ending", "global_ending"} & set(g1))

        if "terminal_goal_work_pending" in predicates:
            assert g1["lifecycle_state"] == "resolving"
            assert "goal_terminal_work_clear" not in predicates
            assert g1["plan_ids"] == ["inspect"] and g1["task_ids"] == ["verify"]
            choice = ("resolve_existing_work", "g1")
            delta = {
                "time_advance_minutes": 0,
                "events": [{
                    "id": "pending-work-progress",
                    "summary": "继续处理既有任务",
                    "participant_character_ids": ["mira"],
                    "importance": 2,
                }],
                "task_updates": [{
                    "id": "verify", "title": "核查",
                    "owner_character_ids": ["mira"],
                    "goal_character_id": "mira", "goal_id": "g1",
                    "location_id": "port", "status": "in_progress",
                    "progress": 60, "source_event_id": "pending-work-progress",
                }],
            }
        elif "goal_terminal_work_clear" in predicates:
            assert g1["lifecycle_state"] in {"resolved", "failed"}
            assert "terminal_goal_work_pending" not in predicates
            choice = ("advance_independent_goal", "g2")
            delta = {
                "time_advance_minutes": 0,
                "events": [{
                    "id": "independent-goal-progress",
                    "summary": "推进另一项独立目标",
                    "participant_character_ids": ["mira"],
                    "importance": 2,
                }],
                "npc_goal_updates": [{
                    "character_id": "mira", "goal_id": "g2",
                    "status": "active", "progress": 20,
                    "source_event_id": "independent-goal-progress",
                }],
            }
        else:
            raise AssertionError(f"terminal branch missing: {predicates}")

        assert "current_patterns" not in json.dumps(ctx)
        assert not any(node["key"][0] in {"story_thread", "ending"}
                       for node in ctx["director_story_graph"]["nodes"])
        self.choices.append(choice)
        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": delta,
            }),
            model=self.model,
            usage={"prompt_tokens": 20, "completion_tokens": 10},
        )


@pytest.mark.parametrize("goal_status", ["completed", "failed"])
def test_terminal_goal_work_state_changes_fake_primary_next_choice_without_global_ending(goal_status):
    world, initial = fixture()

    # Create an existing task through F3 before the goal becomes terminal.
    work_started, _ = accepted(world, initial, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "work-started", "summary": "既有任务开始",
            "participant_character_ids": ["mira"], "importance": 2,
        }, {
            "id": "independent-goal-evidence", "summary": "独立目标的当前进展已核验",
            "participant_character_ids": ["mira"], "importance": 2,
        }],
        "task_updates": [{
            "id": "verify", "title": "核查", "owner_character_ids": ["mira"],
            "goal_character_id": "mira", "goal_id": "g1", "location_id": "port",
            "status": "in_progress", "progress": 40, "source_event_id": "work-started",
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g2", "status": "active",
            "progress": 10, "source_event_id": "independent-goal-evidence",
        }],
    })
    g1_plan = next(plan for plan in work_started.npc_plans if plan.goal_id == "g1")
    g2_goal = next(goal for goal in work_started.npc_goals if goal.goal_id == "g2")
    assert g2_goal.last_event_id != g1_plan.last_event_id
    assert "independent-goal-evidence" in g2_goal.last_event_id

    def terminal_state(*, abandon_existing_plan):
        terminal_payload = {
            "time_advance_minutes": 0,
            "events": [{
                "id": "terminal-outcome",
                "summary": "目标终止结果已由规则确认",
                "participant_character_ids": ["mira"],
                "caused_by_event_ids": [g1_plan.last_event_id],
                "importance": 2,
            }],
            "npc_goal_updates": [
                {
                    "character_id": "mira", "goal_id": "g1", "status": goal_status,
                    "progress": 100 if goal_status == "completed" else 60,
                    "source_event_id": "terminal-outcome",
                },
            ],
        }
        if abandon_existing_plan:
            terminal_payload["npc_plan_status_updates"] = [{
                "plan_id": "inspect", "status": "abandoned",
                "reason": "目标终止后明确收束既有计划",
                "source_event_id": "terminal-outcome",
            }]
            terminal_payload["task_updates"] = [{
                "id": "verify", "title": "核查", "owner_character_ids": ["mira"],
                "goal_character_id": "mira", "goal_id": "g1", "location_id": "port",
                "status": "completed", "progress": 100, "source_event_id": "terminal-outcome",
            }]
        state, _ = accepted(world, work_started, terminal_payload)
        assert state.turn_index == work_started.turn_index + 1
        assert (state.day_index, state.minute_of_day) == (
            work_started.day_index, work_started.minute_of_day,
        )
        return state

    pending = terminal_state(abandon_existing_plan=False)
    clear = terminal_state(abandon_existing_plan=True)
    pending_row = thread(summarize_goal_threads(build_story_graph(world, pending)))
    clear_row = thread(summarize_goal_threads(build_story_graph(world, clear)))
    assert pending_row.condition == ("goal_completed" if goal_status == "completed" else "goal_failed")
    assert pending_row.lifecycle_state == "resolving"
    assert "terminal_goal_work_pending" in pending_row.branch_predicates
    assert "goal_terminal_work_clear" not in pending_row.branch_predicates
    assert clear_row.condition == pending_row.condition
    assert clear_row.lifecycle_state == ("resolved" if goal_status == "completed" else "failed")
    assert "goal_terminal_work_clear" in clear_row.branch_predicates
    assert "terminal_goal_work_pending" not in clear_row.branch_predicates
    assert thread(summarize_goal_threads(build_story_graph(world, pending)), "g2").condition == "goal_active"
    assert thread(summarize_goal_threads(build_story_graph(world, clear)), "g2").condition == "goal_active"

    fake = TerminalGoalChoiceFakePrimary()
    for state, expected_choice in (
        (pending, ("resolve_existing_work", "g1")),
        (clear, ("advance_independent_goal", "g2")),
    ):
        request = GameTurnRequest(world=world, world_state=state, player_action="观察")
        result = asyncio.run(fake.complete(build_story_messages(request)))
        model_output = json.loads(result.content)
        delta = StateDelta.model_validate(model_output["state_delta"])
        outcome = StateTransitionService.apply_with_outcome(
            world, state, delta, state.turn_index + 1,
        )
        assert outcome.status == "accepted" and not outcome.warnings
        assert outcome.state.turn_index == state.turn_index + 1
        assert (outcome.state.day_index, outcome.state.minute_of_day) == (
            state.day_index, state.minute_of_day,
        )
        goals = {(item.character_id, item.goal_id): item for item in outcome.state.npc_goals}
        assert goals[("mira", "g1")].status == goal_status
        assert goals[("mira", "g2")].status == "active"
        if expected_choice[0] == "resolve_existing_work":
            task = next(item for item in outcome.state.tasks if item.id == "verify")
            assert task.status == "in_progress" and task.progress == 60
            assert next(plan for plan in outcome.state.npc_plans if plan.goal_id == "g1").status == "active"
            assert goals[("mira", "g2")].progress == 10
            assert any(receipt.kind == "task_update" for receipt in outcome.receipts)
        else:
            task = next(item for item in outcome.state.tasks if item.id == "verify")
            assert task.status == "completed" and task.progress == 100
            assert next(plan for plan in outcome.state.npc_plans if plan.goal_id == "g1").status == "abandoned"
            assert goals[("mira", "g2")].progress == 20
            assert any(receipt.kind == "npc_goal_update" for receipt in outcome.receipts)
        assert expected_choice == fake.choices[-1]

    assert fake.choices == [
        ("resolve_existing_work", "g1"),
        ("advance_independent_goal", "g2"),
    ]
    for ctx in fake.contexts:
        rows = {tuple(row["goal_key"]): row for row in ctx["director_goal_threads"]}
        assert rows[("mira", "g2")]["condition"] == "goal_active"
        assert "goal_active" in rows[("mira", "g2")]["branch_predicates"]
        assert "global_ending" not in ctx and "world_ending" not in ctx

@pytest.mark.parametrize("goal_status", ["completed", "failed"])
def test_terminal_goal_branch_choice_flows_through_saved_and_ephemeral_api_paths(
    offline, monkeypatch, goal_status,
):
    world, initial = fixture()
    work_started, _ = accepted(world, initial, {
        "time_advance_minutes": 0,
        "events": [
            {
                "id": "work-started", "summary": "既有任务开始",
                "participant_character_ids": ["mira"], "importance": 2,
            },
            {
                "id": "independent-goal-evidence", "summary": "另一项目标获得独立证据",
                "participant_character_ids": ["mira"], "importance": 2,
            },
        ],
        "task_updates": [{
            "id": "verify", "title": "核查", "owner_character_ids": ["mira"],
            "goal_character_id": "mira", "goal_id": "g1", "location_id": "port",
            "status": "in_progress", "progress": 40, "source_event_id": "work-started",
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g2", "status": "active",
            "progress": 10, "source_event_id": "independent-goal-evidence",
        }],
    })
    g1_plan = next(plan for plan in work_started.npc_plans if plan.goal_id == "g1")
    g2_goal = next(goal for goal in work_started.npc_goals if goal.goal_id == "g2")
    assert g2_goal.last_event_id.endswith("independent-goal-evidence")
    assert g2_goal.last_event_id != g1_plan.last_event_id

    def terminal_state(*, clear_existing_work):
        payload = {
            "time_advance_minutes": 0,
            "events": [{
                "id": "terminal-outcome",
                "summary": "目标终止结果已由规则确认",
                "participant_character_ids": ["mira"],
                "caused_by_event_ids": [g1_plan.last_event_id],
                "importance": 2,
            }],
            "npc_goal_updates": [{
                "character_id": "mira", "goal_id": "g1", "status": goal_status,
                "progress": 100 if goal_status == "completed" else 60,
                "source_event_id": "terminal-outcome",
            }],
        }
        if clear_existing_work:
            payload["npc_plan_status_updates"] = [{
                "plan_id": "inspect", "status": "abandoned",
                "reason": "目标终止后明确收束既有计划",
                "source_event_id": "terminal-outcome",
            }]
            payload["task_updates"] = [{
                "id": "verify", "title": "核查", "owner_character_ids": ["mira"],
                "goal_character_id": "mira", "goal_id": "g1", "location_id": "port",
                "status": "completed", "progress": 100, "source_event_id": "terminal-outcome",
            }]
        state, _ = accepted(world, work_started, payload)
        assert state.turn_index == work_started.turn_index + 1
        assert (state.day_index, state.minute_of_day) == (
            work_started.day_index, work_started.minute_of_day,
        )
        independent = next(goal for goal in state.npc_goals if goal.goal_id == "g2")
        assert independent.last_event_id == g2_goal.last_event_id
        return state

    class TerminalGoalApiFakePrimary:
        configured = True
        model = "fake-f7-terminal-goal-api"

        def __init__(self):
            self.contexts = []
            self.choices = []

        async def complete(self, messages, **kwargs):
            ctx = dynamic(messages)
            self.contexts.append(ctx)
            rows = {tuple(row["goal_key"]): row for row in ctx["director_goal_threads"]}
            terminal = rows[("mira", "g1")]
            independent = rows[("mira", "g2")]
            predicates = set(terminal["branch_predicates"])
            assert terminal["condition"] in {"goal_completed", "goal_failed"}
            assert independent["condition"] == "goal_active"
            assert "goal_active" in independent["branch_predicates"]
            assert "不等于剧情线程闭合或全局结局" in ctx["director_goal_thread_policy"]
            assert "global_ending" not in ctx and "world_ending" not in ctx
            assert not ({"closed", "ending", "global_ending"} & set(terminal))
            graph = ctx["director_story_graph"]
            assert any(
                edge["kind"] == "record_reference"
                and edge["source"] == ["event", g2_goal.last_event_id]
                and edge["target"] == ["goal", "mira", "g2"]
                for edge in graph["edges"]
            )
            assert not any(node["key"][0] in {"story_thread", "ending"} for node in graph["nodes"])
            assert "current_patterns" not in json.dumps(ctx)

            if "terminal_goal_work_pending" in predicates:
                assert terminal["lifecycle_state"] == "resolving"
                assert "goal_terminal_work_clear" not in predicates
                assert terminal["plan_ids"] == ["inspect"]
                assert terminal["task_ids"] == ["verify"]
                self.choices.append(("continue_terminal_goal_work", "g1"))
                delta = {
                    "time_advance_minutes": 0,
                    "events": [{
                        "id": "pending-work-progress", "summary": "继续处理既有任务",
                        "participant_character_ids": ["mira"], "importance": 2,
                    }],
                    "task_updates": [{
                        "id": "verify", "title": "核查",
                        "owner_character_ids": ["mira"],
                        "goal_character_id": "mira", "goal_id": "g1",
                        "location_id": "port", "status": "in_progress",
                        "progress": 60, "source_event_id": "pending-work-progress",
                    }],
                }
            elif "goal_terminal_work_clear" in predicates:
                assert terminal["lifecycle_state"] in {"resolved", "failed"}
                assert "terminal_goal_work_pending" not in predicates
                self.choices.append(("advance_independent_active_goal", "g2"))
                delta = {
                    "time_advance_minutes": 0,
                    "events": [{
                        "id": "independent-goal-progress", "summary": "推进另一项独立目标",
                        "participant_character_ids": ["mira"], "importance": 2,
                    }],
                    "npc_goal_updates": [{
                        "character_id": "mira", "goal_id": "g2", "status": "active",
                        "progress": 20, "source_event_id": "independent-goal-progress",
                    }],
                }
            else:
                pytest.fail(f"terminal-goal branch predicate missing: {predicates}")

            return ModelResult(
                content=json.dumps({
                    "turn": NEUTRAL.model_dump(mode="json"),
                    "state_delta": delta,
                }),
                model=self.model,
                usage={"prompt_tokens": 20, "completion_tokens": 10},
            )

    fake = TerminalGoalApiFakePrimary()
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)

    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake-terminal-goal-api")

    monkeypatch.setattr(main_module, "route_player_action", route)

    for work_state, expected_choice in (
        ("pending", ("continue_terminal_goal_work", "g1")),
        ("clear", ("advance_independent_active_goal", "g2")),
    ):
        state = terminal_state(clear_existing_work=(work_state == "clear"))
        session_id = seed(world, state)
        request_id = f"f7-b1-terminal-{goal_status}-{work_state}"
        ephemeral = ok(offline.post("/api/game/turn", json={
            "world": world.model_dump(mode="json"),
            "world_state": state.model_dump(mode="json"),
            "player_action": "我想与在场同伴谈谈近况",
        }))
        request_body = {"player_action": "我想与在场同伴谈谈近况", "request_id": request_id}
        saved = ok(offline.post(f"/api/sessions/{session_id}/turns", json=request_body))
        assert saved["model"] == ephemeral["model"] == fake.model
        assert saved["turn"] == ephemeral["turn"]
        assert saved["world_state"] == ephemeral["world_state"]
        assert not saved.get("warnings") and not ephemeral.get("warnings")
        assert not saved.get("state_warnings") and not ephemeral.get("state_warnings")

        final = saved["world_state"]
        goals = {
            (item["character_id"], item["goal_id"]): item
            for item in final["npc_goals"]
        }
        assert goals[("mira", "g1")]["status"] == goal_status
        assert goals[("mira", "g2")]["status"] == "active"
        expected_g2_event = (
            g2_goal.last_event_id
            if work_state == "pending"
            else f"turn-{final['turn_index']}-independent-goal-progress"
        )
        assert goals[("mira", "g2")]["last_event_id"] == expected_g2_event
        assert goals[("mira", "g2")]["last_event_id"] != (
            f"turn-{final['turn_index']}-terminal-outcome"
        )
        assert final["turn_index"] == state.turn_index + 1
        assert (final["day_index"], final["minute_of_day"]) == (
            state.day_index, state.minute_of_day,
        )

        task = next(item for item in final["tasks"] if item["id"] == "verify")
        plan = next(item for item in final["npc_plans"] if item["goal_id"] == "g1")
        if work_state == "pending":
            assert task["status"] == "in_progress" and task["progress"] == 60
            assert plan["status"] == "active"
            assert goals[("mira", "g2")]["progress"] == 10
            event_suffix = "pending-work-progress"
        else:
            assert task["status"] == "completed" and task["progress"] == 100
            assert plan["status"] == "abandoned"
            assert goals[("mira", "g2")]["progress"] == 20
            event_suffix = "independent-goal-progress"

        expected_event = f"turn-{final['turn_index']}-{event_suffix}"
        assert sum(event["id"] == expected_event for event in final["events"]) == 1
        assert "story_threads" in final
        assert all(item["lineage_kind"] in {"goal", "merge", "split"} for item in final["story_threads"])
        assert not any(key in final for key in ("global_ending", "world_ending", "ending"))

        duplicate = offline.post(f"/api/sessions/{session_id}/turns", json=request_body)
        assert duplicate.status_code == 409
        restored = get_session(session_id)
        assert restored["world_state"].model_dump(mode="json") == final
        assert restored["turn_count"] == final["turn_index"]
        assert restored["runtime_metadata"].total_calls == 1
        assert len(fake.contexts) == (2 if work_state == "pending" else 4)
        assert fake.choices[-2:] == [expected_choice, expected_choice]

    assert len(fake.contexts) == 4
    assert fake.choices == [
        ("continue_terminal_goal_work", "g1"),
        ("continue_terminal_goal_work", "g1"),
        ("advance_independent_active_goal", "g2"),
        ("advance_independent_active_goal", "g2"),
    ]



def _thread_relation_fixture(kind):
    assert kind in {"shared", "fork", "private_fork"}
    world, state = fixture()
    mira = next(character for character in world.world_bible.characters if character.id == "mira")
    mira.psychology = None
    mira.daily_schedule = []
    state.npc_goals = [
        goal for goal in state.npc_goals
        if (goal.character_id, goal.goal_id) == ("mira", "g1")
    ]
    state.npc_plans = []
    state.tasks = []
    ivy = CharacterProfile(
        id="ivy",
        name="艾薇",
        role="supporting NPC",
        goals=[NPCGoalDefinition(
            id="g3", title="独立目标", description="由独立证据推进的目标",
        )],
    )
    world.world_bible.characters.append(ivy)
    state.npc_goals.append(NPCGoalRecord(character_id="ivy", goal_id="g3"))

    if kind == "shared":
        state, _ = accepted(world, state, {
            "time_advance_minutes": 0,
            "events": [{
                "id": "shared-occurrence",
                "summary": "双方共同见证的公开事件",
                "participant_character_ids": ["mira", "ivy"],
                "known_by_character_ids": ["mira", "ivy"],
                "importance": 2,
            }],
            "npc_goal_updates": [
                {"character_id": "mira", "goal_id": "g1", "status": "active",
                 "progress": 20, "source_event_id": "shared-occurrence"},
                {"character_id": "ivy", "goal_id": "g3", "status": "active",
                 "progress": 20, "source_event_id": "shared-occurrence"},
            ],
        })
    else:
        state, _ = accepted(world, state, {
            "time_advance_minutes": 0,
            "events": [{
                "id": "fork-root",
                "summary": "双方共同知晓的来源事件",
                "participant_character_ids": ["mira", "ivy"],
                "known_by_character_ids": ["mira", "ivy"],
                "importance": 2,
            }],
        })
        root_event_id = _event_id_with_suffix(state, "fork-root")
        mira_audience = ["mira"] if kind == "private_fork" else ["mira", "ivy"]
        ivy_audience = ["ivy"] if kind == "private_fork" else ["mira", "ivy"]
        state, _ = accepted(world, state, {
            "time_advance_minutes": 0,
            "events": [
                {"id": "fork-mira", "summary": "Mira 的后续分支",
                 "participant_character_ids": mira_audience,
                 "known_by_character_ids": mira_audience,
                 "caused_by_event_ids": [root_event_id], "importance": 2},
                {"id": "fork-ivy", "summary": "Ivy 的后续分支",
                 "participant_character_ids": ivy_audience,
                 "known_by_character_ids": ivy_audience,
                 "caused_by_event_ids": [root_event_id], "importance": 2},
            ],
            "npc_goal_updates": [
                {"character_id": "mira", "goal_id": "g1", "status": "active",
                 "progress": 20, "source_event_id": "fork-mira"},
                {"character_id": "ivy", "goal_id": "g3", "status": "active",
                 "progress": 20, "source_event_id": "fork-ivy"},
            ],
        })
    return world, state


def _event_id_with_suffix(state, suffix):
    return next(item.id for item in state.events if item.id.endswith(suffix))


def _goal_event_id(state, character_id, goal_id):
    return next(
        goal.last_event_id for goal in state.npc_goals
        if (goal.character_id, goal.goal_id) == (character_id, goal_id)
    )


def _two_goal_base():
    world, state = fixture()
    state.npc_goals = [
        goal.model_copy(deep=True) for goal in state.npc_goals
        if (goal.character_id, goal.goal_id) == ("mira", "g1")
    ]
    state.npc_plans = []
    state.tasks = []
    ivy = CharacterProfile(
        id="ivy", name="艾薇", role="supporting NPC",
        goals=[NPCGoalDefinition(id="g3", title="独立目标", description="由独立证据推进的目标")],
    )
    world.world_bible.characters.append(ivy)
    state.npc_goals.append(NPCGoalRecord(character_id="ivy", goal_id="g3"))
    return world, WorldState.model_validate(state.model_dump(mode="python"))


def _prune_n11_relations(state):
    retained = {event.id for event in state.events}
    state.npl_event_relations = [
        row for row in state.npl_event_relations
        if row.source_event_id in retained and row.target_event_id in retained
    ]


def _apply_and_reconcile_threads(world, current, payload):
    delta = StateDelta.model_validate(payload)
    outcome = StateTransitionService.apply_with_outcome(
        world, current, delta, current.turn_index + 1,
    )
    assert outcome.status == "accepted" and not outcome.warnings
    accepted_ids = newly_accepted_event_ids(current, outcome.state)
    final, warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, current, outcome.state, delta, outcome.receipts, accepted_ids, accepted_ids,
    )
    assert not warnings
    return final, delta, outcome


def _persistent_split_state():
    world, current = _two_goal_base()
    shared, _, _ = _apply_and_reconcile_threads(world, current, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "shared-occurrence", "summary": "双方共同见证的公开事件",
            "participant_character_ids": ["mira", "ivy"],
            "known_by_character_ids": ["mira", "ivy"], "importance": 2,
        }],
        "npc_goal_updates": [
            {"character_id": "mira", "goal_id": "g1", "status": "active",
             "progress": 20, "source_event_id": "shared-occurrence"},
            {"character_id": "ivy", "goal_id": "g3", "status": "active",
             "progress": 20, "source_event_id": "shared-occurrence"},
        ],
    })
    merge = next(item for item in shared.story_threads if item.lineage_kind == "merge")
    assert merge.state == "developing"
    shared_event_id = _event_id_with_suffix(shared, "shared-occurrence")
    split, split_delta, split_outcome = _apply_and_reconcile_threads(world, shared, {
        "time_advance_minutes": 0,
        "events": [
            {"id": "split-mira", "summary": "Mira 的独立后续分支",
             "participant_character_ids": ["mira", "ivy"],
             "known_by_character_ids": ["mira", "ivy"],
             "caused_by_event_ids": [shared_event_id], "importance": 2},
            {"id": "split-ivy", "summary": "Ivy 的独立后续分支",
             "participant_character_ids": ["mira", "ivy"],
             "known_by_character_ids": ["mira", "ivy"],
             "caused_by_event_ids": [shared_event_id], "importance": 2},
        ],
        "npc_goal_updates": [
            {"character_id": "mira", "goal_id": "g1", "status": "active",
             "progress": 40, "source_event_id": "split-mira"},
            {"character_id": "ivy", "goal_id": "g3", "status": "active",
             "progress": 40, "source_event_id": "split-ivy"},
        ],
    })
    return world, shared, split, split_delta, split_outcome


def test_f3_persists_merge_then_split_lineage_and_survives_event_pruning():
    world, merged_state, split_state, split_delta, split_outcome = _persistent_split_state()
    merge = next(item for item in split_state.story_threads if item.lineage_kind == "merge")
    assert merge.state == "split"
    assert len(merge.child_thread_ids) == 2
    children = [item for item in split_state.story_threads if item.id in merge.child_thread_ids]
    assert len(children) == 2
    assert all(item.lineage_kind == "split" and item.parent_thread_ids == [merge.id] for item in children)
    assert {tuple((g.character_id, g.goal_id) for g in item.goal_keys) for item in children} == {
        (("mira", "g1"),), (("ivy", "g3"),),
    }

    accepted_ids = newly_accepted_event_ids(merged_state, split_outcome.state)
    repeated, warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, merged_state, split_outcome.state, split_delta, split_outcome.receipts,
        accepted_ids, accepted_ids,
    )
    assert not warnings
    assert repeated.story_threads == split_state.story_threads
    assert repeated.npl_event_relations == split_state.npl_event_relations

    evidence_ids = {
        event_id for item in split_state.story_threads for event_id in item.evidence_event_ids
    }
    pruned = split_state.model_copy(deep=True)
    pruned.events = [event for event in pruned.events if event.id not in evidence_ids]
    _prune_n11_relations(pruned)
    restored = WorldState.model_validate_json(pruned.model_dump_json())
    assert restored.story_threads == split_state.story_threads
    context = director_persistent_thread_context(restored)
    assert any(item["state"] == "split" for item in context)
    assert all(item["thread_id"] for item in context)
    relation_context = director_event_relation_context(build_story_graph(world, split_state), split_state)
    assert any(row["kind"] == "merge" for row in relation_context)
    assert any(row["kind"] == "split" for row in relation_context)
    assert any(row["kind"] == "reinforce" for row in relation_context)


def test_terminal_goal_waits_for_in_flight_travel_after_plan_abandonment():
    world = travel_test_world()
    _add_test_goals(world)
    _add_plan_schedules(world)
    initial = create_initial_world_state(world, make_opening())

    active, _, _ = _apply_and_reconcile_threads(world, initial, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "travel-goal-start", "summary": "莉雅开始寻找星图",
            "participant_character_ids": ["lyra"], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "lyra", "goal_id": "recover-map", "status": "active",
            "progress": 20, "source_event_id": "travel-goal-start",
        }],
    })
    root = next(item for item in active.story_threads if item.lineage_kind == "goal")
    assert root.state == "developing"

    departed, _, _ = _apply_and_reconcile_threads(world, active, {
        "time_advance_minutes": 0,
        "npc_plan_creations": [{
            "id": "abandoned-travel-plan", "character_id": "lyra", "goal_id": "recover-map",
            "title": "前往档案馆", "source_event_id": "opening-scene",
            "steps": [
                {"id": "travel-to-archive", "title": "前往档案馆", "action_type": "travel",
                 "location_id": "archive", "depends_on_step_ids": []},
                {"id": "inspect-archive", "title": "检查档案馆记录", "action_type": "investigate",
                 "location_id": "archive", "depends_on_step_ids": ["travel-to-archive"]},
            ],
        }],
        "npc_actions": [{
            "id": "start-archive-trip", "character_id": "lyra",
            "plan_id": "abandoned-travel-plan", "step_id": "travel-to-archive",
            "action_type": "travel", "status": "in_progress", "progress": 0,
            "summary": "莉雅从港口出发前往档案馆。",
            "source_event_id": "opening-scene", "travel_minutes": 60,
        }],
    })
    assert departed.npc_travel[0].status == "traveling"

    completed, _, _ = _apply_and_reconcile_threads(world, departed, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "travel-goal-completed", "summary": "星图已核验",
            "participant_character_ids": ["lyra"], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "lyra", "goal_id": "recover-map", "status": "completed",
            "progress": 100, "source_event_id": "travel-goal-completed",
        }],
    })
    root = next(item for item in completed.story_threads if item.id == root.id)
    assert root.state == "resolving"

    abandoned, _, _ = _apply_and_reconcile_threads(world, completed, {
        "time_advance_minutes": 0,
        "npc_plan_status_updates": [{
            "plan_id": "abandoned-travel-plan", "status": "abandoned",
            "reason": "目标完成后停止后续调查，但不取消已经开始的旅程",
            "source_event_id": departed.npc_travel[0].departure_event_id,
        }],
    })
    assert abandoned.npc_plans[0].status == "abandoned"
    assert abandoned.npc_travel[0].status == "traveling"
    root = next(item for item in abandoned.story_threads if item.id == root.id)
    assert root.state == "resolving" and root.terminal_outcome is None

    arrived, _, _ = _apply_and_reconcile_threads(world, abandoned, {
        "time_advance_minutes": 60,
    })
    assert arrived.npc_plans[0].status == "abandoned"
    assert arrived.npc_travel[0].status == "arrived"
    root = next(item for item in arrived.story_threads if item.id == root.id)
    assert root.state == "resolved" and root.terminal_outcome == "completed"


def test_persistent_thread_closure_waits_for_accepted_work_to_finish():
    world, current, payload = obstruction_fixture()
    payload["npc_goal_updates"] = [{
        "character_id": "mira", "goal_id": "g1", "status": "active",
        "progress": 60, "source_event_id": "market-dispute",
    }]
    payload["task_updates"][0]["status"] = "in_progress"
    payload["task_updates"][0]["progress"] = 60
    active, _, _ = _apply_and_reconcile_threads(world, current, payload)
    root = next(item for item in active.story_threads if item.lineage_kind == "goal")
    assert root.state in {"developing", "stalled"}

    plan = next(item for item in active.npc_plans if item.goal_id == "g1")
    # Prune the original goal evidence, but retain the accepted plan anchor:
    # F3 must still require a newer direct causal event to abandon that plan.
    active.events = [e for e in active.events if e.id == plan.last_event_id]
    _prune_n11_relations(active)
    assert len(active.events) == 1
    assert thread(summarize_goal_threads(build_story_graph(world, active))).condition == "evidence_unavailable"
    terminal, _, _ = _apply_and_reconcile_threads(world, active, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "thread-terminal", "summary": "目标已完成，但既有工作仍未收束",
            "participant_character_ids": ["mira"], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": "completed",
            "progress": 100, "source_event_id": "thread-terminal",
        }],
    })
    root = next(item for item in terminal.story_threads if item.id == root.id)
    assert root.state == "resolving" and root.terminal_outcome is None

    # Keep the real plan anchor outside the recent-eight display window.
    # The goal terminal event is no longer retained; unrelated accepted events
    # fill the window without inventing any goal or plan progress.
    terminal.events = [e for e in terminal.events if e.id == plan.last_event_id]
    _prune_n11_relations(terminal)
    terminal, _, _ = _apply_and_reconcile_threads(world, terminal, {
        "time_advance_minutes": 0,
        "events": [{"id": f"unrelated-{i}", "summary": "无关观察",
                    "participant_character_ids": ["hero"], "importance": 1}
                   for i in range(8)],
    })
    assert not summarize_goal_threads(build_story_graph(world, terminal))
    close_payload = {
        "time_advance_minutes": 0,
        "events": [{
            "id": "thread-work-closed", "summary": "计划与任务均已明确收束",
            "participant_character_ids": ["mira"], "importance": 2,
            "caused_by_event_ids": [plan.last_event_id],
        }],
        "npc_plan_status_updates": [{
            "plan_id": plan.id, "status": "abandoned",
            "reason": "目标完成后不再需要原计划",
            "source_event_id": "thread-work-closed",
        }],
        "task_updates": [{
            "id": "verify", "title": "核查", "owner_character_ids": ["mira"],
            "goal_character_id": "mira", "goal_id": "g1", "location_id": "port",
            "status": "completed", "progress": 100, "source_event_id": "thread-work-closed",
        }],
    }
    # The same proposed closure without the retained plan anchor must not
    # circumvent F3. The durable thread remains resolving even if the task ends.
    missing = terminal.model_copy(deep=True)
    missing.events = [e for e in missing.events if e.id != plan.last_event_id]
    _prune_n11_relations(missing)
    rejected_delta = StateDelta.model_validate(close_payload)
    rejected = StateTransitionService.apply_with_outcome(world, missing, rejected_delta, missing.turn_index + 1)
    assert rejected.status == "accepted" and rejected.warnings
    assert next(p for p in rejected.state.npc_plans if p.id == plan.id).status == "paused"
    ids = newly_accepted_event_ids(missing, rejected.state)
    still_open, warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, missing, rejected.state, rejected_delta, rejected.receipts, ids, ids)
    assert not warnings
    assert next(item for item in still_open.story_threads if item.id == root.id).state == "resolving"

    closed, _, _ = _apply_and_reconcile_threads(world, terminal, close_payload)
    assert next(p for p in closed.npc_plans if p.id == plan.id).status == "abandoned"
    assert next(t for t in closed.tasks if t.id == "verify").status == "completed"
    root = next(item for item in closed.story_threads if item.id == root.id)
    assert root.state == "resolved"
    assert root.terminal_outcome == "completed"
    assert root.updated_turn == closed.turn_index


@pytest.mark.parametrize("pruned", [False, True])
def test_primary_director_consumes_persistent_merge_split_lineage_in_saved_and_ephemeral_paths(
    offline, monkeypatch, pruned,
):
    world, _, state, _, _ = _persistent_split_state()
    assert len(state.npl_event_relations) == 2
    if pruned:
        state.events = []
        state.npl_event_relations = []
        assert not summarize_goal_threads(build_story_graph(world, state))
        state = WorldState.model_validate_json(state.model_dump_json())
        assert not actor_known_events(state, "mira")
        assert not actor_known_events(state, "ivy")

    class PersistentLineagePrimary:
        configured = True
        model = "fake-f7-persistent-lineage"

        def __init__(self):
            self.contexts = []

        async def complete(self, messages, **kwargs):
            ctx = dynamic(messages)
            self.contexts.append(ctx)
            rows = ctx["director_story_threads"]
            by_id = {row["thread_id"]: row for row in rows}
            parent = next(row for row in rows if row["lineage_kind"] == "merge")
            assert parent["state"] == "split"
            assert len(parent["child_thread_ids"]) == 2
            children = [by_id[key] for key in parent["child_thread_ids"]]
            assert all(row["lineage_kind"] == "split" for row in children)
            assert all(row["parent_thread_ids"] == [parent["thread_id"]] for row in children)
            assert {tuple(tuple(goal) for goal in row["goal_keys"]) for row in children} == {
                (("mira", "g1"),), (("ivy", "g3"),),
            }
            assert "仅供导演" in ctx["director_story_thread_policy"]
            assert "不得重新开启" in ctx["director_story_thread_policy"]
            relation_kinds = {row["kind"] for row in ctx["director_thread_relations"]}
            assert "split" in relation_kinds
            if not pruned:
                assert "reinforce" in relation_kinds
                assert "cause" in relation_kinds
                assert "通过真实 NPC Goal progress/status 变化" in ctx["director_thread_relation_policy"]
                assert "当前 last_event" in ctx["director_thread_relation_policy"]
            if pruned:
                assert "director_goal_threads" not in ctx
                assert "director_story_graph" not in ctx
                assert not ctx.get("recent_event_semantics")
            return ModelResult(
                content=json.dumps({
                    "turn": NEUTRAL.model_dump(mode="json"),
                    "state_delta": {"time_advance_minutes": 0},
                }),
                model=self.model,
                usage={"prompt_tokens": 20, "completion_tokens": 10},
            )

    fake = PersistentLineagePrimary()
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)

    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake-persistent-lineage")

    monkeypatch.setattr(main_module, "route_player_action", route)
    session_id = seed(world, state)
    request_body = {"player_action": "我想与在场同伴谈谈近况", "request_id": "f7-e03-persistent-lineage"}
    ephemeral = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "player_action": "我想与在场同伴谈谈近况",
    }))
    saved = ok(offline.post(f"/api/sessions/{session_id}/turns", json=request_body))

    assert len(fake.contexts) == 2
    assert fake.contexts[0]["director_story_threads"] == fake.contexts[1]["director_story_threads"]
    assert fake.contexts[0]["director_thread_relations"] == fake.contexts[1]["director_thread_relations"]
    assert saved["world_state"] == ephemeral["world_state"]
    assert saved["world_state"]["story_threads"] == state.model_dump(mode="json")["story_threads"]
    duplicate = offline.post(f"/api/sessions/{session_id}/turns", json=request_body)
    assert duplicate.status_code == 409
    restored = get_session(session_id)
    assert restored["world_state"].story_threads == state.story_threads
    assert restored["turn_count"] == state.turn_index + 1



@pytest.mark.parametrize(
    ("kind", "expected_relation"),
    [
        ("shared", "shared_occurrence"),
        ("fork", "recorded_causal_fork"),
        ("private_fork", None),
    ],
)
def test_thread_relations_use_only_shared_occurrence_or_jointly_known_direct_cause(kind, expected_relation):
    world, state = _thread_relation_fixture(kind)
    graph = build_story_graph(world, state)
    relations = summarize_thread_relations(graph)

    assert len(relations) <= 12
    assert relations == summarize_thread_relations(graph)
    context = director_thread_relation_context(graph)
    assert len(context) == len(relations)

    if expected_relation is None:
        assert relations == ()
        mira_events = {item.id for item in actor_known_events(state, "mira")}
        ivy_events = {item.id for item in actor_known_events(state, "ivy")}
        assert _event_id_with_suffix(state, "fork-mira") in mira_events
        assert _event_id_with_suffix(state, "fork-ivy") not in mira_events
        assert _event_id_with_suffix(state, "fork-ivy") in ivy_events
        assert _event_id_with_suffix(state, "fork-mira") not in ivy_events
        return

    assert len(relations) == 1
    relation = relations[0]
    assert relation.kind == expected_relation
    assert relation.goal_keys == (("ivy", "g3"), ("mira", "g1"))
    thread_ids = {thread.goal_key: thread.thread_id for thread in summarize_goal_threads(graph)}
    assert relation.thread_ids == (
        thread_ids[("ivy", "g3")], thread_ids[("mira", "g1")],
    )
    assert context[0]["kind"] == expected_relation
    assert context[0]["goal_keys"] == [["ivy", "g3"], ["mira", "g1"]]

    if kind == "shared":
        assert relation.evidence_event_ids == (_goal_event_id(state, "mira", "g1"),)
        without_references = replace(
            graph, edges=tuple(edge for edge in graph.edges if edge.kind != "record_reference"),
        )
        assert summarize_thread_relations(without_references) == ()
    else:
        assert set(relation.evidence_event_ids) == {
            _event_id_with_suffix(state, "fork-root"),
            _event_id_with_suffix(state, "fork-mira"),
            _event_id_with_suffix(state, "fork-ivy"),
        }
        without_causes = replace(
            graph, edges=tuple(edge for edge in graph.edges if edge.kind != "recorded_cause"),
        )
        assert summarize_thread_relations(without_causes) == ()


@pytest.mark.parametrize("kind", ["shared", "fork", "private_fork"])
def test_director_thread_relations_reach_api_prompt_without_actor_knowledge_leakage(
    offline, monkeypatch, kind,
):
    world, state = _thread_relation_fixture(kind)
    shared_event_id = _goal_event_id(state, "mira", "g1")
    mira_evidence_event_id = _goal_event_id(state, "mira", "g1")

    class FakeThreadRelationPrimary:
        configured = True
        model = "fake-f7-thread-relations"

        def __init__(self):
            self.contexts = []

        async def complete(self, messages, **kwargs):
            ctx = dynamic(messages)
            self.contexts.append(ctx)
            relations = ctx["director_thread_relations"]
            thread_relations = [
                row for row in relations
                if row["kind"] in {"shared_occurrence", "recorded_causal_fork"}
            ]
            cause_relations = [row for row in relations if row["kind"] == "cause"]
            policy = ctx["director_thread_relation_policy"]
            assert "仅供导演" in policy
            assert "空列表只表示当前有界证据" in policy
            rows = {tuple(row["goal_key"]): row for row in ctx["director_goal_threads"]}
            assert set(rows) == {("mira", "g1"), ("ivy", "g3")}

            if kind == "shared":
                assert len(relations) == 1
                assert relations[0]["kind"] == "shared_occurrence"
                assert relations[0]["goal_keys"] == [["ivy", "g3"], ["mira", "g1"]]
                delta = {
                    "time_advance_minutes": 0,
                    "events": [{
                        "id": "joint-followup", "summary": "共同目标的后续行动",
                        "participant_character_ids": ["mira", "ivy"],
                        "known_by_character_ids": ["mira", "ivy"],
                        "caused_by_event_ids": [shared_event_id], "importance": 2,
                    }],
                    "npc_goal_updates": [
                        {"character_id": "mira", "goal_id": "g1", "status": "active",
                         "progress": 40, "source_event_id": "joint-followup"},
                        {"character_id": "ivy", "goal_id": "g3", "status": "active",
                         "progress": 40, "source_event_id": "joint-followup"},
                    ],
                }
            elif kind == "fork":
                assert len(thread_relations) == 1
                assert thread_relations[0]["kind"] == "recorded_causal_fork"
                assert len(cause_relations) == 2
                assert all(set(row["known_by_character_ids"]) == {"mira", "ivy"}
                           for row in cause_relations)
                delta = {
                    "time_advance_minutes": 0,
                    "events": [{
                        "id": "mira-followup", "summary": "仅向 Mira 开放的后续线索",
                        "participant_character_ids": ["mira"],
                        "known_by_character_ids": ["mira"],
                        "caused_by_event_ids": [mira_evidence_event_id], "importance": 2,
                    }],
                    "npc_goal_updates": [{
                        "character_id": "mira", "goal_id": "g1", "status": "active",
                        "progress": 40, "source_event_id": "mira-followup",
                    }],
                }
            else:
                assert thread_relations == []
                assert len(cause_relations) == 2
                assert all(len(row["known_by_character_ids"]) == 1
                           for row in cause_relations)
                delta = {"time_advance_minutes": 0}

            return ModelResult(
                content=json.dumps({
                    "turn": NEUTRAL.model_dump(mode="json"),
                    "state_delta": delta,
                }),
                model=self.model,
                usage={"prompt_tokens": 20, "completion_tokens": 10},
            )

    fake = FakeThreadRelationPrimary()
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)

    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake-thread-relation")

    monkeypatch.setattr(main_module, "route_player_action", route)
    social_calls = []
    run_social = main_module.run_jev_social_simulation

    async def capture_social(*args, **kwargs):
        social_calls.append(args[3])
        return await run_social(*args, **kwargs)

    monkeypatch.setattr(main_module, "run_jev_social_simulation", capture_social)

    session_id = seed(world, state)
    request_body = {
        "player_action": "我想与在场同伴谈谈近况",
        "request_id": f"f7-e03-thread-relations-{kind}",
    }
    ephemeral = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "player_action": "我想与在场同伴谈谈近况",
    }))
    saved = ok(offline.post(f"/api/sessions/{session_id}/turns", json=request_body))

    assert ephemeral["world_state"] == saved["world_state"]
    assert ephemeral["turn"] == saved["turn"]
    final = saved["world_state"]
    assert final["turn_index"] == state.turn_index + 1
    assert (final["day_index"], final["minute_of_day"]) == (
        state.day_index, state.minute_of_day,
    )
    assert "director_thread_relations" not in saved
    assert "director_thread_relations" not in final
    assert len(fake.contexts) == 2
    assert (
        fake.contexts[0]["director_thread_relations"]
        == fake.contexts[1]["director_thread_relations"]
    )
    assert len(social_calls) == 2

    duplicate = offline.post(f"/api/sessions/{session_id}/turns", json=request_body)
    assert duplicate.status_code == 409
    assert len(fake.contexts) == 2 and len(social_calls) == 2

    restored = get_session(session_id)
    assert restored["world_state"].model_dump(mode="json") == final
    assert restored["turn_count"] == final["turn_index"]
    assert restored["runtime_metadata"].total_calls == 1

    goals = {(item["character_id"], item["goal_id"]): item for item in final["npc_goals"]}
    mira_events = {item.id for item in actor_known_events(restored["world_state"], "mira")}
    ivy_events = {item.id for item in actor_known_events(restored["world_state"], "ivy")}
    if kind == "shared":
        assert goals[("mira", "g1")]["progress"] == 40
        assert goals[("ivy", "g3")]["progress"] == 40
        assert sum(item["id"].endswith("joint-followup") for item in final["events"]) == 1
        assert any(item.endswith("joint-followup") for item in mira_events)
        assert any(item.endswith("joint-followup") for item in ivy_events)
    elif kind == "fork":
        assert goals[("mira", "g1")]["progress"] == 40
        assert goals[("ivy", "g3")]["progress"] == 20
        assert any(item.endswith("mira-followup") for item in mira_events)
        assert not any(item.endswith("mira-followup") for item in ivy_events)
    else:
        assert goals[("mira", "g1")]["progress"] == 20
        assert goals[("ivy", "g3")]["progress"] == 20
        assert not any(item.endswith("fork-ivy") for item in mira_events)
        assert not any(item.endswith("fork-mira") for item in ivy_events)


@pytest.mark.parametrize("projection_kind", ["task", "plan"])
def test_persistent_thread_closure_uses_all_work_not_story_graph_projection_cap(projection_kind):
    world, current, payload = obstruction_fixture()
    payload["npc_goal_updates"] = [{
        "character_id": "mira", "goal_id": "g1", "status": "active",
        "progress": 60, "source_event_id": "market-dispute",
    }]
    payload["task_updates"][0]["status"] = "in_progress"
    payload["task_updates"][0]["progress"] = 60
    active, _, _ = _apply_and_reconcile_threads(world, current, payload)
    root = next(item for item in active.story_threads if item.lineage_kind == "goal")
    source_id = active.tasks[0].related_event_ids[-1]
    if projection_kind == "task":
        active.npc_plans = [
            plan.model_copy(update={"status": "abandoned", "updated_turn": active.turn_index})
            for plan in active.npc_plans
        ]
        older_turn = max(0, active.turn_index - 1)
        active.tasks[0] = active.tasks[0].model_copy(update={
            "created_turn": older_turn, "updated_turn": older_turn,
        })
        for suffix in ("newer-a", "newer-b"):
            active.tasks.append(active.tasks[0].model_copy(update={
                "id": suffix, "status": "completed", "progress": 100,
                "created_turn": older_turn,
                "updated_turn": active.turn_index, "related_event_ids": [source_id],
            }))
    else:
        active.tasks = [
            task.model_copy(update={"status": "completed", "progress": 100,
                                     "updated_turn": active.turn_index})
            for task in active.tasks
        ]
        older_turn = max(0, active.turn_index - 1)
        active.npc_plans[0] = active.npc_plans[0].model_copy(update={
            "created_turn": older_turn, "updated_turn": older_turn,
        })
        for suffix in ("newer-a", "newer-b"):
            active.npc_plans.append(active.npc_plans[0].model_copy(update={
                "id": suffix, "status": "completed", "created_turn": older_turn,
                "updated_turn": active.turn_index, "last_event_id": source_id,
            }))
    active = WorldState.model_validate(active.model_dump(mode="python"))
    terminal, _, _ = _apply_and_reconcile_threads(world, active, {
        "time_advance_minutes": 0,
        "events": [{
            "id": f"thread-projection-cap-{projection_kind}",
            "summary": "目标完成，但旧活动工作仍存在",
            "participant_character_ids": ["mira"], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": "completed",
            "progress": 100, "source_event_id": f"thread-projection-cap-{projection_kind}",
        }],
    })
    projected = next(row for row in summarize_goal_threads(build_story_graph(world, terminal))
                     if row.goal_key == ("mira", "g1"))
    if projection_kind == "task":
        assert "verify" not in projected.task_ids
    else:
        assert "inspect" not in projected.plan_ids
    assert projected.lifecycle_state == "resolved"  # The bounded display omitted the older active record.
    root = next(item for item in terminal.story_threads if item.id == root.id)
    assert root.state == "resolving" and root.terminal_outcome is None
    ctx = dynamic(build_story_messages(GameTurnRequest(
        world=world, world_state=terminal, player_action="观察",
    )))
    assert next(row for row in ctx["director_story_threads"] if row["thread_id"] == root.id)["state"] == "resolving"
    assert "持久叶节点状态优先于临时图" in ctx["director_goal_thread_policy"]
    assert "不等于剧情线程闭合或全局结局" in ctx["director_goal_thread_policy"]


def test_shared_occurrence_relation_does_not_merge_without_both_current_goal_updates():
    world, current = _two_goal_base()
    prior, _, _ = _apply_and_reconcile_threads(world, current, {
        "time_advance_minutes": 0,
        "events": [
            {"id": "shared-old-anchor", "summary": "双方知晓但尚未共同绑定的旧事件",
             "participant_character_ids": ["mira", "ivy"],
             "known_by_character_ids": ["mira", "ivy"], "importance": 2},
            {"id": "ivy-private-goal", "summary": "Ivy 的独立目标证据",
             "participant_character_ids": ["ivy"], "known_by_character_ids": ["ivy"], "importance": 2},
        ],
        "npc_goal_updates": [
            {"character_id": "mira", "goal_id": "g1", "status": "active",
             "progress": 20, "source_event_id": "shared-old-anchor"},
            {"character_id": "ivy", "goal_id": "g3", "status": "active",
             "progress": 20, "source_event_id": "ivy-private-goal"},
        ],
    })
    before = len(prior.story_threads)
    final, _, _ = _apply_and_reconcile_threads(world, prior, {
        "time_advance_minutes": 0,
        "npc_goal_updates": [{
            "character_id": "ivy", "goal_id": "g3", "status": "active",
            "progress": 30, "source_event_id": _event_id_with_suffix(prior, "shared-old-anchor"),
        }],
    })
    assert len(final.story_threads) == before
    assert all(item.lineage_kind == "goal" for item in final.story_threads)


def test_world_state_rejects_parent_child_goal_identity_mismatch():
    world, _, split_state, _, _ = _persistent_split_state()
    merge = next(item for item in split_state.story_threads if item.lineage_kind == "merge")
    bad_merge = merge.model_copy(update={
        "goal_keys": [merge.goal_keys[0], merge.goal_keys[1].model_copy(update={"goal_id": "other-goal"})],
    })
    rows = [bad_merge if item.id == merge.id else item for item in split_state.story_threads]
    with pytest.raises(ValueError):
        WorldState.model_validate(split_state.model_copy(update={"story_threads": rows}).model_dump(mode="python"))


def test_f3_reconciliation_cannot_delete_thread_history_or_parent_child_edges():
    world, _, previous, _, _ = _persistent_split_state()
    delta = StateDelta(time_advance_minutes=0)
    for defect in ("record", "child_edge", "terminal_progress", "evidence_append"):
        candidate = previous.model_copy(deep=True)
        candidate.turn_index += 1
        if defect == "record":
            candidate.story_threads = candidate.story_threads[:-1]
        else:
            parent = next(item for item in candidate.story_threads if item.state == "split")
            if defect == "child_edge":
                parent.child_thread_ids = []
            elif defect == "terminal_progress":
                parent.last_progress_event_id = "forged-history"
            else:
                parent.evidence_event_ids.append("forged-anchor")
        updated, warnings = StateTransitionService.apply_story_thread_reconciliation(
            world, previous, candidate, delta, (), frozenset(), frozenset(),
        )
        assert warnings
        assert updated.story_threads == previous.story_threads


# F7-E03: actual F3-derived result selection, not a model-authored ending.
def _story_result_world(scope="global", second_status="completed"):
    from app.schemas import StoryResultRule, StoryResultCondition
    world, state = _two_goal_base()
    # The F3 initializer recreates any defined but missing goal. This fixture
    # intentionally declares exactly two goals, unlike the shared lineage fixture.
    mira = next(actor for actor in world.world_bible.characters if actor.id == "mira")
    mira.goals = [goal for goal in mira.goals if goal.id == "g1"]
    rule = StoryResultRule(
        id="two-goal-result", title="共同故事结果", scope=scope,
        conditions=[
            StoryResultCondition(character_id="mira", goal_id="g1", status="completed"),
            StoryResultCondition(character_id="ivy", goal_id="g3", status=second_status),
        ],
    )
    world.world_bible.story_result_rules = [rule]
    return world, state


def _ending_goal_payload(owner, goal_id, status, event_id):
    return {
        "time_advance_minutes": 0,
        "events": [{
            "id": event_id, "summary": "已接受目标结果",
            "participant_character_ids": [owner], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": owner, "goal_id": goal_id, "status": status,
            "progress": 100 if status == "completed" else 40, "source_event_id": event_id,
        }],
    }


@pytest.mark.parametrize("second_status,outcome", [("completed", "completed"), ("failed", "mixed")])
def test_story_result_uses_two_distinct_f3_terminal_leaves_and_survives_pruning(second_status, outcome):
    world, state = _story_result_world(second_status=second_status)
    world = type(world).model_validate_json(world.model_dump_json())
    partial, _, _ = _apply_and_reconcile_threads(
        world, state, _ending_goal_payload("mira", "g1", "completed", "first-ending"),
    )
    assert StateTransitionService.project_story_result(world, partial) is None
    final, _, _ = _apply_and_reconcile_threads(
        world, partial, _ending_goal_payload("ivy", "g3", second_status, "second-ending"),
    )
    assert {(g.character_id, g.goal_id): g.status for g in final.npc_goals} == {
        ("mira", "g1"): "completed", ("ivy", "g3"): second_status,
    }
    assert len(final.story_threads) == 2
    assert all(row.terminal_outcome in {"completed", "failed"} for row in final.story_threads)
    result = StateTransitionService.project_story_result(world, final)
    assert result is not None and result.scope == "global" and result.outcome == outcome
    assert result.resolved_turn == final.turn_index
    assert len(final.story_threads) == 2
    assert StateTransitionService.project_story_result(world, final) == result
    # A duplicate matching rule cannot silently choose an arbitrary result.
    ambiguous = world.model_copy(deep=True)
    ambiguous.world_bible.story_result_rules.append(
        ambiguous.world_bible.story_result_rules[0].model_copy(update={"id": "other-result"})
    )
    assert StateTransitionService.project_story_result(ambiguous, final) is None
    # Old/pruned events are opaque references in canonical F3 goal/leaf records.
    restored = WorldState.model_validate_json(final.model_dump_json())
    restored.events = []
    _prune_n11_relations(restored)
    assert StateTransitionService.project_story_result(world, restored) == result
    # Reproduce F3 retention clearing the goal event pointer. The persisted
    # terminal leaf still carries accepted progress/evidence references.
    for goal in restored.npc_goals:
        goal.last_event_id = ""
    assert StateTransitionService.project_story_result(world, restored) == result
    missing = restored.model_copy(deep=True)
    missing.story_threads = missing.story_threads[:-1]
    assert StateTransitionService.project_story_result(world, missing) is None
    legacy_world = world.model_dump(mode="json")
    legacy_world["world_bible"].pop("story_result_rules")
    assert StateTransitionService.project_story_result(type(world).model_validate(legacy_world), final) is None


def test_global_result_needs_work_clear_and_branch_does_not_claim_global():
    from app.schemas import WorldTaskRecord
    world, state = _story_result_world()
    partial, _, _ = _apply_and_reconcile_threads(
        world, state, _ending_goal_payload("mira", "g1", "completed", "first-ending"),
    )
    final, _, _ = _apply_and_reconcile_threads(
        world, partial, _ending_goal_payload("ivy", "g3", "completed", "second-ending"),
    )
    assert StateTransitionService.project_story_result(world, final) is not None
    final.tasks.append(WorldTaskRecord(id="unrelated", title="仍有其他工作", status="open"))
    assert StateTransitionService.project_story_result(world, final) is None
    branch = world.model_copy(deep=True)
    branch.world_bible.story_result_rules = [
        branch.world_bible.story_result_rules[0].model_copy(update={"scope": "branch"})
    ]
    result = StateTransitionService.project_story_result(branch, final)
    assert result is not None and result.scope == "branch"
    final.tasks[0].goal_character_id = "mira"
    final.tasks[0].goal_id = "g1"
    assert StateTransitionService.project_story_result(branch, final) is None


@pytest.mark.parametrize("malformed_claim", [False, True])
def test_actual_game_turn_result_replaces_model_claim_and_reloads(offline, monkeypatch, malformed_claim):
    world, state = _story_result_world()
    partial, _, _ = _apply_and_reconcile_threads(
        world, state, _ending_goal_payload("mira", "g1", "completed", "first-ending"),
    )

    class ResultPrimary:
        configured = True
        model = "fake-f7-story-result"

        def __init__(self):
            self.contexts = []

        async def complete(self, messages, **kwargs):
            ctx = dynamic(messages)
            self.contexts.append(ctx)
            turn = NEUTRAL.model_dump(mode="json")
            turn["story_result"] = {
                "rule_id": "forged", "title": "模型不得决定结局",
                "scope": "global", "outcome": "failed", "resolved_turn": 1,
            }
            if malformed_claim:
                turn["story_result"] = {"scope": "invalid", "outcome": ["invented"]}
            payload = (
                {"time_advance_minutes": 0}
                if ctx["director_story_result"] is not None
                else _ending_goal_payload("ivy", "g3", "completed", "second-ending")
            )
            return ModelResult(
                content=json.dumps({"turn": turn, "state_delta": payload}),
                model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10},
            )

    fake = ResultPrimary()
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)

    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake-story-result")

    monkeypatch.setattr(main_module, "route_player_action", route)
    session_id = seed(world, partial)
    body = {"player_action": "推进第二条故事线", "request_id": "f7-story-result"}
    ephemeral = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": partial.model_dump(mode="json"),
        "player_action": body["player_action"],
    }))
    from fastapi.testclient import TestClient
    from app.database import get_connection
    before = get_session(session_id)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_story_result_append BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic result rollback'); END")
    try:
        failure = TestClient(main_module.app, raise_server_exceptions=False).post(
            f"/api/sessions/{session_id}/turns", json=body,
        )
        assert failure.status_code == 500
    finally:
        with get_connection() as db:
            db.execute("DROP TRIGGER fail_story_result_append")
    after = get_session(session_id)
    for key in ("world_state", "runtime_metadata", "history", "turn_count", "current_turn"):
        assert after[key] == before[key]
    saved = ok(offline.post(f"/api/sessions/{session_id}/turns", json=body))
    assert all(ctx["director_story_result"] is None for ctx in fake.contexts[:3])
    result = saved["turn"]["story_result"]
    assert result == ephemeral["turn"]["story_result"]
    assert result["rule_id"] == "two-goal-result" and result["outcome"] == "completed"
    assert get_session(session_id)["current_turn"].story_result.model_dump(mode="json") == result
    assert offline.post(f"/api/sessions/{session_id}/turns", json=body).status_code == 409
    follow = ok(offline.post(f"/api/sessions/{session_id}/turns", json={
        "player_action": "观察后续", "request_id": "f7-story-result-next",
    }))
    assert fake.contexts[-1]["director_story_result"] == result
    assert follow["turn"]["story_result"] == result


@pytest.mark.parametrize("second_status,expected", [("abandoned", "abandoned"), ("failed", "mixed")])
def test_story_result_abandonment_requires_accepted_owner_action_and_closed_work(second_status, expected):
    from app.schemas import StoryResultRule, StoryResultCondition
    from test_state_engine import _make_plan

    # Two distinct goals/threads, deliberately one NPC owner: neither a
    # duplicate goal nor a reused event may substitute for the second thread.
    world = travel_test_world()
    world.protagonist_name = "米拉"
    _add_test_goals(world)
    _add_plan_schedules(world)
    lyra, mira = world.world_bible.characters
    mira.goals = []
    lyra.goals.append(lyra.goals[0].model_copy(update={"id": "second-goal", "title": "独立目标"}))
    world.world_bible.story_result_rules = [StoryResultRule(
        id="abandon-result", title="主动放弃路线", scope="global",
        conditions=[
            StoryResultCondition(character_id="lyra", goal_id="recover-map", status="abandoned"),
            StoryResultCondition(character_id="lyra", goal_id="second-goal", status=second_status),
        ],
    )]
    world = type(world).model_validate_json(world.model_dump_json())
    state = create_initial_world_state(world, make_opening())
    invalid = StateDelta.model_validate(_ending_goal_payload(
        "lyra", "recover-map", "abandoned", "forged-abandon",
    ))
    rejected = StateTransitionService.apply_with_outcome(world, state, invalid, state.turn_index + 1)
    assert rejected.status == "accepted"
    assert any("本回合已接受的 NPC 行动" in warning for warning in rejected.warnings)
    ids = newly_accepted_event_ids(state, rejected.state)
    state, warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, state, rejected.state, invalid, rejected.receipts, ids, ids,
    )
    assert not warnings
    assert state.npc_goals[0].status == "active"
    assert StateTransitionService.project_story_result(world, state) is None

    for goal_id, status, plan_id in [
        ("recover-map", "abandoned", "lyra-map-plan"),
        ("second-goal", second_status, "second-plan"),
    ]:
        if status == "failed":
            state, _, _ = _apply_and_reconcile_threads(
                world, state, _ending_goal_payload("lyra", goal_id, status, "independent-failure"),
            )
            continue
        plan = _make_plan(plan_id)
        plan["goal_id"] = goal_id
        state, _, _ = _apply_and_reconcile_threads(world, state, {
            "time_advance_minutes": 0, "npc_plan_creations": [plan],
        })
        action_id = plan_id + "-abandon"
        pending, _, _ = _apply_and_reconcile_threads(world, state, {
            "time_advance_minutes": 0,
            "npc_actions": [{
                "id": action_id, "character_id": "lyra", "plan_id": plan_id,
                "step_id": "inspect-harbor-records", "action_type": "investigate",
                "status": "completed", "progress": 100,
                "summary": "明确停止追查该目标路线。", "source_event_id": "opening-scene",
            }],
            "npc_goal_updates": [{
                "character_id": "lyra", "goal_id": goal_id, "status": "abandoned",
                "progress": 20, "source_event_id": action_id,
            }],
        })
        goal = next(g for g in pending.npc_goals if g.goal_id == goal_id)
        leaf = next(row for row in pending.story_threads if any(
            key.goal_id == goal_id for key in row.goal_keys))
        assert goal.status == "abandoned" and goal.last_event_id.endswith(action_id)
        assert leaf.state == "resolving" and leaf.terminal_outcome is None
        assert StateTransitionService.project_story_result(world, pending) is None
        close_id = plan_id + "-closed"
        state, _, _ = _apply_and_reconcile_threads(world, pending, {
            "time_advance_minutes": 0,
            "events": [{"id": close_id, "summary": "收束剩余计划。",
                        "participant_character_ids": ["lyra"], "caused_by_event_ids": [goal.last_event_id]}],
            "npc_plan_status_updates": [{
                "plan_id": plan_id, "status": "abandoned", "reason": "剩余工作取消。",
                "source_event_id": close_id,
            }],
        })
        leaf = next(row for row in state.story_threads if row.id == leaf.id)
        assert leaf.state == leaf.terminal_outcome == "abandoned"

    assert len(state.story_threads) == 2
    result = StateTransitionService.project_story_result(world, state)
    assert result is not None and result.outcome == expected and result.scope == "global"
    ctx = dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))
    assert ctx["director_story_result"] == result.model_dump(mode="json")


def test_story_result_does_not_double_count_merged_parents_and_accepts_split_leaves():
    from app.schemas import StoryResultRule, StoryResultCondition
    world, merged, split, _, _ = _persistent_split_state()
    world.world_bible.story_result_rules = [StoryResultRule(
        id="split-result", title="独立分支收束", scope="branch",
        conditions=[
            StoryResultCondition(character_id="mira", goal_id="g1", status="completed"),
            StoryResultCondition(character_id="ivy", goal_id="g3", status="completed"),
        ],
    )]
    for state, expected in [(merged, False), (split, True)]:
        final, _, _ = _apply_and_reconcile_threads(
            world, state, _ending_goal_payload("mira", "g1", "completed", "left-terminal"),
        )
        final, _, _ = _apply_and_reconcile_threads(
            world, final, _ending_goal_payload("ivy", "g3", "completed", "right-terminal"),
        )
        result = StateTransitionService.project_story_result(world, final)
        assert (result is not None) == expected
        if expected:
            assert result.scope == "branch" and result.outcome == "completed"


@pytest.mark.parametrize("action,status,rule_id", [
    ("帮助第二条故事线", "completed", "two-goal-result"),
    ("阻止第二条故事线", "failed", "alternative-result"),
    ("保持观望", "active", None),
])
def test_same_world_player_action_changes_accepted_ending(offline, monkeypatch, action, status, rule_id):
    world, state = _story_result_world()
    rule = world.world_bible.story_result_rules[0]
    alternative = rule.model_copy(deep=True)
    alternative.id = "alternative-result"
    alternative.title = "另一条故事结果"
    alternative.conditions[1].status = "failed"
    world.world_bible.story_result_rules.append(alternative)
    world = type(world).model_validate_json(world.model_dump_json())
    partial, _, _ = _apply_and_reconcile_threads(
        world, state, _ending_goal_payload("mira", "g1", "completed", "first-ending"),
    )

    class PlayerPrimary:
        configured = True
        model = "fake-player-trajectory"
        contexts = []

        async def complete(self, messages, **kwargs):
            ctx = dynamic(messages)
            self.contexts.append(ctx)
            assert ctx["director_story_result"] is None
            assert messages[-1]["role"] == "user"
            choice = json.loads(messages[-1]["content"])["player_action"]
            ctx["observed_player_action"] = choice
            chosen = {"帮助第二条故事线": "completed", "阻止第二条故事线": "failed",
                      "保持观望": "active"}[choice]
            payload = ({"time_advance_minutes": 0} if chosen == "active" else
                       _ending_goal_payload("ivy", "g3", chosen, "second-ending"))
            draft = NEUTRAL.model_dump(mode="json")
            # A forged result cannot override the outcome selected by F3.
            draft["story_result"] = {"rule_id": "fake", "title": "伪造", "scope": "global",
                                     "outcome": "completed", "resolved_turn": 1}
            return ModelResult(content=json.dumps({"turn": draft, "state_delta": payload}),
                               model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10})

    fake = PlayerPrimary()
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake-player-trajectory")
    monkeypatch.setattr(main_module, "route_player_action", route)
    sid = seed(world, partial)
    ep = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": partial.model_dump(mode="json"),
        "player_action": action,
    }))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": action, "request_id": "f7-player-trajectory",
    }))
    assert ep["world_state"] == saved["world_state"]
    assert ep["turn"]["story_result"] == saved["turn"]["story_result"]
    assert next(g["status"] for g in saved["world_state"]["npc_goals"] if g["character_id"] == "ivy") == status
    result = saved["turn"]["story_result"]
    if rule_id is None:
        assert result is None and get_session(sid)["current_turn"].story_result is None
    else:
        assert result["rule_id"] == rule_id
        assert result["outcome"] == ("completed" if status == "completed" else "mixed")
        assert get_session(sid)["current_turn"].story_result.model_dump(mode="json") == result
    assert [ctx["observed_player_action"] for ctx in fake.contexts] == [action, action]
    assert saved["model"] == ep["model"] == fake.model


def _n11_seed_goal():
    world, current = _two_goal_base()
    seeded, _, _ = _apply_and_reconcile_threads(world, current, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "n11-seed", "summary": "目标的初始证据",
            "participant_character_ids": ["mira"],
            "known_by_character_ids": ["mira"], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": "active",
            "progress": 30, "source_event_id": "n11-seed",
        }],
    })
    goal = next(row for row in seeded.npc_goals
                if (row.character_id, row.goal_id) == ("mira", "g1"))
    return world, seeded, goal.last_event_id


@pytest.mark.parametrize(("kind", "progress", "status"), [
    ("reinforce", 45, "active"),
    ("inhibit", 30, "suspended"),
    ("reinforce", 100, "completed"),
    ("inhibit", 30, "failed"),
])
def test_n11_direct_cause_records_actual_goal_reinforcement_or_inhibition(kind, progress, status):
    world, seeded, source_id = _n11_seed_goal()
    final, _, _ = _apply_and_reconcile_threads(world, seeded, {
        "time_advance_minutes": 0,
        "events": [{
            "id": f"n11-{kind}-{status}", "summary": "有直接来源的后续证据",
            "participant_character_ids": ["mira"],
            "known_by_character_ids": ["mira"],
            "caused_by_event_ids": [source_id], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": status,
            "progress": progress, "source_event_id": f"n11-{kind}-{status}",
        }],
    })
    relations = [row for row in final.npl_event_relations if row.kind == kind]
    assert len(relations) == 1
    relation = relations[0]
    goal = next(row for row in final.npc_goals
                if (row.character_id, row.goal_id) == ("mira", "g1"))
    assert relation.source_event_id == source_id
    assert relation.target_event_id == goal.last_event_id
    assert relation.progress_before == 30 and relation.progress_after == progress
    assert relation.status_after == status
    assert relation.thread_id in {row.id for row in final.story_threads}
    restored = WorldState.model_validate_json(final.model_dump_json())
    assert restored.npl_event_relations == final.npl_event_relations
    graph = build_story_graph(world, restored)
    context = director_event_relation_context(graph, restored)
    assert any(row["kind"] == kind and row["source_event_id"] == source_id
               and row["target_event_id"] == goal.last_event_id for row in context)
    assert any(row["kind"] == "cause" and row["source_event_id"] == source_id
               and row["target_event_id"] == goal.last_event_id for row in context)


@pytest.mark.parametrize("defect", ["no_cause", "private_source", "no_joint_witness", "no_state_change"])
def test_n11_does_not_infer_reinforcement_from_correlation_or_text(defect):
    world, seeded, source_id = _n11_seed_goal()
    if defect == "private_source":
        # The deliberately altered prior snapshot is not a valid F3 replay
        # input. Exercise the pure N11 derivation directly so this negative
        # case tests audience validation rather than historical-state repair.
        previous = seeded.model_copy(deep=True)
        source = next(row for row in previous.events if row.id == source_id)
        source.participant_character_ids = ["hero"]
        source.known_by_character_ids = ["hero"]
        delta = StateDelta.model_validate({
            "time_advance_minutes": 0,
            "events": [{
                "id": "n11-negative-private-source", "summary": "来源对目标所有者保密",
                "participant_character_ids": ["mira"],
                "known_by_character_ids": ["mira"],
                "caused_by_event_ids": [source_id], "importance": 2,
            }],
            "npc_goal_updates": [{
                "character_id": "mira", "goal_id": "g1", "status": "active",
                "progress": 45, "source_event_id": "n11-negative-private-source",
            }],
        })
        outcome = StateTransitionService.apply_with_outcome(
            world, previous, delta, previous.turn_index + 1,
        )
        assert outcome.status == "accepted"
        target = next(row for row in outcome.state.events
                      if row.id.endswith("n11-negative-private-source"))
        assert source_id not in target.caused_by_event_ids
        accepted_ids = newly_accepted_event_ids(previous, outcome.state)
        from app.services.npl_multi_event import reconcile_event_relations
        rows = reconcile_event_relations(
            world, previous, outcome.state, delta, outcome.receipts,
            accepted_ids, accepted_ids,
        )
        assert rows == tuple(previous.npl_event_relations)
        return
    if defect == "no_joint_witness":
        # Mira is present at the event location and knows the accepted event,
        # but is not a participant. The recorded cause remains valid because
        # the source is known by both Mira and the actual participant, hero.
        previous = seeded.model_copy(deep=True)
        source = next(row for row in previous.events if row.id == source_id)
        source.known_by_character_ids = ["mira", "hero"]
        final, _, _ = _apply_and_reconcile_threads(world, previous, {
            "time_advance_minutes": 0,
            "current_location_id": "port",
            "events": [{
                "id": "n11-negative-no_joint_witness",
                "summary": "Mira 目击但未参与的后续事件",
                "location_id": "port",
                "participant_character_ids": ["hero"],
                "known_by_character_ids": ["mira"],
                "caused_by_event_ids": [source_id], "importance": 2,
            }],
            "npc_goal_updates": [{
                "character_id": "mira", "goal_id": "g1", "status": "active",
                "progress": 45, "source_event_id": "n11-negative-no_joint_witness",
            }],
        })
        target = next(row for row in final.events
                      if row.id.endswith("n11-negative-no_joint_witness"))
        assert target.participant_character_ids == ["hero"]
        assert "mira" in target.known_by_character_ids
        assert source_id in target.caused_by_event_ids
        assert final.npl_event_relations == previous.npl_event_relations
        return
    participants = ["mira"]
    known = ["mira"]
    causes = [] if defect == "no_cause" else [source_id]
    progress = 30 if defect == "no_state_change" else 45
    final, _, _ = _apply_and_reconcile_threads(world, seeded, {
        "time_advance_minutes": 0,
        "events": [{
            "id": f"n11-negative-{defect}", "summary": "相同地点和相似文字不构成因果",
            "participant_character_ids": participants,
            "known_by_character_ids": known,
            "caused_by_event_ids": causes, "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": "active",
            "progress": progress, "source_event_id": f"n11-negative-{defect}",
        }],
    })
    assert final.npl_event_relations == seeded.npl_event_relations


def test_n11_relation_history_is_bounded_and_pruned_with_its_events():
    world, state, _ = _n11_seed_goal()
    for index in range(17):
        previous = next(row for row in state.npc_goals
                        if (row.character_id, row.goal_id) == ("mira", "g1"))
        source_id = previous.last_event_id
        progress = 31 + index
        next_state, _, _ = _apply_and_reconcile_threads(world, state, {
            "time_advance_minutes": 0,
            "events": [{
                "id": f"n11-chain-{index}", "summary": f"连续证据 {index}",
                "participant_character_ids": ["mira"],
                "known_by_character_ids": ["mira"],
                "caused_by_event_ids": [source_id], "importance": 2,
            }],
            "npc_goal_updates": [{
                "character_id": "mira", "goal_id": "g1", "status": "active",
                "progress": progress, "source_event_id": f"n11-chain-{index}",
            }],
        })
        state = next_state
    assert len(state.npl_event_relations) == 16
    legacy = state.model_dump(mode="json")
    legacy.pop("npl_event_relations")
    assert WorldState.model_validate(legacy).npl_event_relations == []
    with pytest.raises(ValueError):
        WorldState.model_validate(state.model_copy(update={
            "npl_event_relations": state.npl_event_relations * 17,
        }).model_dump(mode="python"))
    assert state.npl_event_relations == sorted(
        state.npl_event_relations, key=lambda row: (row.created_turn, row.id),
    )
    from app.services.state_transition import _retain_transition_events
    pruned = state.model_copy(deep=True)
    removed = pruned.npl_event_relations[0].source_event_id
    pruned.events = [event for event in pruned.events if event.id != removed]
    _retain_transition_events(pruned, pruned.turn_index)
    assert all(row.source_event_id in {event.id for event in pruned.events}
               and row.target_event_id in {event.id for event in pruned.events}
               for row in pruned.npl_event_relations)
    assert len(pruned.npl_event_relations) < len(state.npl_event_relations)
    from app.services.npl_multi_event import reconcile_event_relations
    threadless = state.model_copy(update={
        "story_threads": [], "turn_index": state.turn_index + 1,
    }, deep=True)
    assert reconcile_event_relations(
        world, state, threadless, StateDelta(time_advance_minutes=0),
        (), frozenset(), frozenset(),
    ) == ()


def test_n11_f3_ignores_forged_relation_and_preserves_prior_ledger():
    world, seeded, source_id = _n11_seed_goal()
    final, delta, outcome = _apply_and_reconcile_threads(world, seeded, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "n11-valid-followup", "summary": "实际改变目标状态",
            "participant_character_ids": ["mira"],
            "known_by_character_ids": ["mira"],
            "caused_by_event_ids": [source_id], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": "active",
            "progress": 50, "source_event_id": "n11-valid-followup",
        }],
    })
    accepted_ids = newly_accepted_event_ids(seeded, outcome.state)
    from app.schemas import NplEventRelationRecord
    actual = final.npl_event_relations[0]
    forged_relation = NplEventRelationRecord(
        id="forged-n11-relation", thread_id=actual.thread_id, goal=actual.goal,
        kind="inhibit", source_event_id=actual.source_event_id,
        target_event_id=actual.target_event_id, progress_before=30, progress_after=30,
        status_before="active", status_after="suspended", created_turn=actual.created_turn,
    )
    forged = final.model_copy(update={"npl_event_relations": [forged_relation]}, deep=True)
    forged_context = director_event_relation_context(build_story_graph(world, forged), forged)
    assert not any(row["relation_id"] == forged_relation.id for row in forged_context)
    repaired, warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, seeded, forged, delta, outcome.receipts, accepted_ids, accepted_ids,
    )
    assert not warnings
    assert repaired.npl_event_relations == final.npl_event_relations
    assert len(repaired.npl_event_relations) == 1


def test_n11_old_relation_stops_projecting_when_goal_moves_to_unrelated_new_evidence():
    world, seeded, source_id = _n11_seed_goal()
    reinforced, _, _ = _apply_and_reconcile_threads(world, seeded, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "n11-first-reinforcement", "summary": "直接因果强化",
            "participant_character_ids": ["mira"],
            "known_by_character_ids": ["mira"],
            "caused_by_event_ids": [source_id], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": "active",
            "progress": 45, "source_event_id": "n11-first-reinforcement",
        }],
    })
    assert len(reinforced.npl_event_relations) == 1
    old_relation = reinforced.npl_event_relations[0]
    next_state, _, _ = _apply_and_reconcile_threads(world, reinforced, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "n11-unrelated-progress", "summary": "没有直接因果链接的新进展",
            "participant_character_ids": ["mira"],
            "known_by_character_ids": ["mira"], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": "active",
            "progress": 60, "source_event_id": "n11-unrelated-progress",
        }],
    })
    assert old_relation in next_state.npl_event_relations
    context = director_event_relation_context(build_story_graph(world, next_state), next_state)
    assert not any(row["relation_id"] == old_relation.id for row in context)


def _n11_condition_world(world):
    # This N07 assertion needs only the goal condition evaluator. Exclude
    # unrelated N05 fixture definitions whose own authority contract is
    # intentionally revalidated by the N06 compiler, and register a minimal
    # N02 item capability so branch_program binds cleanly without synthesizing
    # an unrelated N05 "meeting" schedule against a no-op "work" rule.
    condition_world = world.model_copy(deep=True)
    from app.services import npl_constraints_scheduling as n05
    from app.services import npl_entity_capabilities as n02
    entities = [
        entity.model_dump() for entity in condition_world.world_bible.entities
        if entity.ref.kind != n05.KIND
    ]
    entities.append({
        "ref": {"kind": "item", "id": "n11-token"},
        "name": "N11 Token",
        "components": {
            n02.CONFIG: {
                "type_id": n02.CONFIG,
                "schema_version": 1,
                "data": {
                    "mode": "optional",
                    "location_id": "port",
                    "source_event_id": "n11-token-src",
                    "changed_event_id": "n11-token-chg",
                    "departure_event_id": "n11-token-dep",
                    "not_before_turn": 1,
                },
            }
        },
        "provenance": {"source_kind": "creative_addition", "note": "N11 N07 test fixture"},
    })
    condition_world.world_bible = type(condition_world.world_bible).model_validate(
        condition_world.world_bible.model_dump() | {"entities": entities}
    )
    return condition_world


def test_n11_inhibition_changes_real_n07_objective_condition():
    world, seeded, source_id = _n11_seed_goal()
    condition_world = _n11_condition_world(world)
    from test_npl2_n07_conditions import branch_program, expect, F, T
    from test_npl2_n06_typed_dsl import effect, ref
    branch_program(condition_world, {
        "kind": "objective", "id": "n11-goal-active",
        "owner": ref("character", "mira"), "goal_id": "g1", "status": "active",
    }, observer="mira", effect_node=effect("e", "entity", "state_change", "item", "n11-token"))
    expect(condition_world, seeded, T, "mira")
    inhibited, _, _ = _apply_and_reconcile_threads(world, seeded, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "n11-goal-paused", "summary": "有直接来源的目标阻滞",
            "participant_character_ids": ["mira"],
            "known_by_character_ids": ["mira"],
            "caused_by_event_ids": [source_id], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": "suspended",
            "progress": 30, "source_event_id": "n11-goal-paused",
        }],
    })
    assert len(inhibited.npl_event_relations) == 1
    assert inhibited.npl_event_relations[0].kind == "inhibit"
    expect(condition_world, inhibited, F, "mira")


def test_n11_reinforcement_changes_real_n07_objective_condition():
    world, seeded, source_id = _n11_seed_goal()
    condition_world = _n11_condition_world(world)
    from test_npl2_n07_conditions import branch_program, expect, F, T
    from test_npl2_n06_typed_dsl import effect, ref
    branch_program(condition_world, {
        "kind": "objective", "id": "n11-goal-completed",
        "owner": ref("character", "mira"), "goal_id": "g1", "status": "completed",
    }, observer="mira", effect_node=effect("e", "entity", "state_change", "item", "n11-token"))
    expect(condition_world, seeded, F, "mira")
    completed, _, _ = _apply_and_reconcile_threads(world, seeded, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "n11-goal-completed", "summary": "有直接来源的目标完成证据",
            "participant_character_ids": ["mira"],
            "known_by_character_ids": ["mira"],
            "caused_by_event_ids": [source_id], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": "completed",
            "progress": 100, "source_event_id": "n11-goal-completed",
        }],
    })
    assert len(completed.npl_event_relations) == 1
    assert completed.npl_event_relations[0].kind == "reinforce"
    expect(condition_world, completed, T, "mira")


def test_n11_v18_snapshot_drops_unrecognized_relation_and_n12_director_extensions_and_migrates_to_v20():
    world, seeded, source_id = _n11_seed_goal()
    accepted, _, _ = _apply_and_reconcile_threads(world, seeded, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "n11-v18-followup", "summary": "旧版本不认识的关系扩展",
            "participant_character_ids": ["mira"],
            "known_by_character_ids": ["mira"],
            "caused_by_event_ids": [source_id], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": "active",
            "progress": 45, "source_event_id": "n11-v18-followup",
        }],
    })
    assert len(accepted.npl_event_relations) == 1
    legacy = accepted.model_dump(mode="json")
    legacy["schema_version"] = 18
    legacy["director_last_intervention_minute"] = 1200
    legacy["director_last_intervention_turn"] = 99
    legacy["director_cooldown_until_minute"] = 1260
    from app.services.state_transition import migrate_world_state
    migrated, changed = migrate_world_state(world, legacy)
    assert changed
    assert migrated.schema_version == 20
    assert migrated.npl_event_relations == []
    assert migrated.director_last_intervention_minute == 0
    assert migrated.director_last_intervention_turn == 0
    assert migrated.director_cooldown_until_minute == 0
    assert migrated.story_threads == accepted.story_threads



@pytest.mark.parametrize("defect", ["duplicate", "future", "pruned", "global_capacity"])
def test_n11_world_state_rejects_invalid_relation_ledger_boundaries(defect):
    world, seeded, source_id = _n11_seed_goal()
    accepted, _, _ = _apply_and_reconcile_threads(world, seeded, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "n11-boundary-followup", "summary": "边界验证的直接因果事件",
            "participant_character_ids": ["mira"],
            "known_by_character_ids": ["mira"],
            "caused_by_event_ids": [source_id], "importance": 2,
        }],
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": "active",
            "progress": 45, "source_event_id": "n11-boundary-followup",
        }],
    })
    assert len(accepted.npl_event_relations) == 1
    raw = accepted.model_dump(mode="python")
    relation = raw["npl_event_relations"][0]

    if defect == "duplicate":
        raw["npl_event_relations"] = [relation, dict(relation)]
    elif defect == "future":
        raw["npl_event_relations"] = [{
            **relation, "created_turn": accepted.turn_index + 1,
        }]
    elif defect == "pruned":
        raw["events"] = [
            event for event in raw["events"] if event["id"] != source_id
        ]
    else:
        # Exercise the schema-level global hard cap independently of the
        # stricter per-thread retention policy (which is tested above).
        raw["npl_event_relations"] = [dict(relation) for _ in range(257)]

    with pytest.raises(ValueError):
        WorldState.model_validate(raw)
