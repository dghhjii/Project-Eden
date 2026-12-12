"""F7-E03-A derived graph over authoritative snapshots; synthetic/fake only."""
from dataclasses import asdict
import json

import pytest

from app import main as main_module
from app.database import get_connection
from app.repositories.sessions import get_session
from app.schemas import GameTurnRequest, NPCGoalDefinition, NPCGoalRecord, WorldTaskRecord, WorldState
from app.services import story_director
from app.services.completion_port import ModelResult
from app.services.decision_router import ActionRoute
from app.services.prompt_builder import build_story_messages
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION, migrate_world_state
from app.services.story_graph import (
    MAX_GOALS, MAX_PLANS_PER_GOAL, MAX_TASKS_PER_GOAL, MAX_RECENT_EVENTS,
    build_story_graph, character_event_graph, director_graph_context,
)
from test_accepted_effects import prepare, settled
from test_event_semantics import event, dynamic
from test_f6_exit_matrix import NEUTRAL, seed, ok
from test_local_npc_behavior import offline


def graph_fixture():
    world, initial, delta, outcome = settled()
    return world, outcome.state


def edges(graph, kind):
    return {(e.source, e.target) for e in graph.edges if e.kind == kind}


def test_actual_accepted_goal_plan_task_links_not_historical_receipts():
    world, state = graph_fixture()
    before = state.model_dump_json()
    graph = build_story_graph(world, state)
    assert graph.version == 4
    goal = ("goal", "mira", "g1")
    plan = ("plan", "inspect")
    task = ("task", "verify")
    occurrence = ("event", state.npc_plans[0].last_event_id)
    records = {n.key: n for n in graph.nodes}
    assert records[goal].progress == 60 and records[goal].revision == 5
    assert records[plan].status == "active" and records[plan].revision == 5
    assert records[task].progress == 40 and records[task].revision == 5
    assert {(plan, goal), (task, goal)} <= edges(graph, "belongs_to_goal")
    assert {(occurrence, goal), (occurrence, plan), (occurrence, task)} <= edges(graph, "record_reference")
    assert (("event", "market-dispute"), occurrence) in edges(graph, "recorded_cause")
    assert not any(e.kind == "recorded_cause" and (e.source[0] != "event" or e.target[0] != "event")
                   for e in graph.edges)
    assert all(n.known_by is None for n in graph.nodes if n.key[0] != "event")
    assert all(e.known_by is None for e in graph.edges if e.kind != "recorded_cause")
    assert graph == build_story_graph(world, WorldState.model_validate_json(before))
    assert state.model_dump_json() == before
    assert "receipt" not in json.dumps(asdict(graph))
    assert "story_patterns" not in state.model_dump(mode="json")


@pytest.mark.parametrize("case", ["missing", "duplicate", "private", "future_event", "future_record",
                                  "wrong_owner", "duplicate_goal", "duplicate_definition",
                                  "duplicate_plan", "duplicate_task", "unknown_goal",
                                  "future_step", "unknown_location", "pruned", "out_of_window"])
def test_invalid_or_missing_record_evidence_never_creates_graph_link(case):
    world, state = graph_fixture()
    task = state.tasks[0]
    plan = state.npc_plans[0]
    source = next(e for e in state.events if e.id == task.related_event_ids[-1])
    blocked_key = ("task", task.id)
    if case == "missing":
        task.related_event_ids = ["missing"]
    elif case == "duplicate":
        state.events.append(source.model_copy(deep=True))
    elif case == "private":
        source.known_by_character_ids = ["hero"]
    elif case == "future_event":
        source.minute_of_day = state.minute_of_day + 1
    elif case == "future_record":
        task.updated_turn = state.turn_index + 1
    elif case == "wrong_owner":
        task.owner_character_ids = ["hero"]
    elif case == "duplicate_goal":
        state.npc_goals.append(state.npc_goals[0].model_copy(deep=True))
    elif case == "duplicate_definition":
        actor = world.world_bible.characters[1]
        actor.goals.append(actor.goals[0].model_copy(deep=True))
    elif case == "duplicate_plan":
        state.npc_plans.append(plan.model_copy(deep=True))
        blocked_key = ("plan", plan.id)
    elif case == "duplicate_task":
        state.tasks.append(task.model_copy(deep=True))
    elif case == "unknown_goal":
        task.goal_id = "unknown"
    elif case == "future_step":
        plan.steps[0].updated_turn = state.turn_index + 1
        blocked_key = ("plan", plan.id)
    elif case == "unknown_location":
        task.location_id = "unknown"
    elif case == "pruned":
        state.events = [e for e in state.events if e.id != source.id]
    elif case == "out_of_window":
        state.events.extend(event(f"latest-{i}", turn=5, minute=state.minute_of_day,
                                  participants=("hero",), known=("hero",)) for i in range(8))
        # Older ties preserve existing prompt order, so use a later clock.
        state.minute_of_day += 1
        for e in state.events[-8:]:
            e.minute_of_day = state.minute_of_day
    graph = build_story_graph(world, state)
    assert blocked_key not in {n.key for n in graph.nodes}
    assert all(blocked_key not in (e.source, e.target) for e in graph.edges)
    keys = {n.key for n in graph.nodes}
    assert all(e.source in keys and e.target in keys for e in graph.edges)


def test_graph_caps_and_deterministic_record_ties():
    world, state = graph_fixture()
    actor = world.world_bible.characters[1]
    for i in range(8):
        key = f"extra-{i}"
        actor.goals.append(NPCGoalDefinition(id=key, title=key, description="测试"))
        state.npc_goals.append(NPCGoalRecord(character_id="mira", goal_id=key,
                               last_event_id="market-dispute", last_updated_turn=5))
        for j in range(4):
            state.tasks.append(WorldTaskRecord(id=f"task-{i}-{j}", title="测试",
                owner_character_ids=["mira"], goal_character_id="mira", goal_id=key,
                related_event_ids=["market-dispute"], created_turn=4, updated_turn=5))
            state.npc_plans.append(state.npc_plans[0].model_copy(update={
                "id": f"plan-{i}-{j}", "goal_id": key}))
    graph = build_story_graph(world, state)
    kinds = [n.key[0] for n in graph.nodes]
    assert kinds.count("goal") == MAX_GOALS
    assert kinds.count("plan") == MAX_GOALS * MAX_PLANS_PER_GOAL
    assert kinds.count("task") == MAX_GOALS * MAX_TASKS_PER_GOAL
    assert kinds.count("event") <= MAX_RECENT_EVENTS
    state.npc_goals.reverse()
    state.npc_plans.reverse()
    state.tasks.reverse()
    assert graph == build_story_graph(world, state)


def test_character_view_only_known_events_and_joint_audience():
    world, state = graph_fixture()
    state.events.extend([
        event("private", turn=5, minute=state.minute_of_day, participants=("mira",), known=("mira",)),
        event("public-child", turn=5, minute=state.minute_of_day,
              participants=("mira", "hero"), known=("mira", "hero"), causes=("private",)),
    ])
    graph = build_story_graph(world, state)
    hero = character_event_graph(graph, "hero")
    mira = character_event_graph(graph, "mira")
    assert ("event", "public-child") in {n.key for n in hero.nodes}
    assert ("event", "private") not in {n.key for n in hero.nodes}
    assert (("event", "private"), ("event", "public-child")) not in edges(hero, "recorded_cause")
    assert (("event", "private"), ("event", "public-child")) in edges(mira, "recorded_cause")
    assert all(n.key[0] == "event" for n in mira.nodes + hero.nodes)
    assert all(n.known_by == ("hero",) for n in hero.nodes)
    assert all(e.known_by == ("mira",) for e in mira.edges)
    assert not character_event_graph(graph, "unknown").nodes


def test_old_schema_is_event_only_until_existing_migration_and_future_is_empty():
    world, state = graph_fixture()
    raw = state.model_dump(mode="json")
    raw["schema_version"] = 12
    legacy = WorldState.model_validate(raw)
    graph = build_story_graph(world, legacy)
    assert graph.nodes and all(n.key[0] == "event" for n in graph.nodes)
    assert all(e.kind == "recorded_cause" for e in graph.edges)
    migrated, changed = migrate_world_state(world, raw)
    assert changed and migrated.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert all(e.actor_ref is None and not e.target_refs and e.source_action_id is None for e in migrated.events)
    assert build_story_graph(world, migrated) == build_story_graph(world, state)
    future = state.model_copy(update={"schema_version": CURRENT_WORLD_STATE_SCHEMA_VERSION + 1})
    assert not build_story_graph(world, future).nodes
    assert not build_story_graph(world, future).edges


def test_prompt_uses_compact_graph_without_changing_prefix_or_event_window():
    world, state = graph_fixture()
    request = GameTurnRequest(world=world, world_state=state, player_action="观察")
    before = request.model_dump_json()
    messages = build_story_messages(request)
    context = dynamic(messages)
    assert context["director_story_graph"] == json.loads(json.dumps(director_graph_context(
        build_story_graph(world, state))))
    assert {tuple(n["key"]) for n in context["director_story_graph"]["nodes"] if n["key"][0] == "event"} == {
        ("event", e["id"]) for e in context["recent_events"]}
    assert "导演专用" in context["director_story_graph_policy"]
    assert messages[:2] == build_story_messages(request.model_copy(update={"player_action": "继续"}))[:2]
    assert request.model_dump_json() == before


class FakePrimary:
    configured = True
    model = "fake-f7-graph"

    def __init__(self, payload):
        self.payload = payload
        self.contexts = []

    async def complete(self, messages, **kwargs):
        context = dynamic(messages)
        self.contexts.append(context)
        delta = self.payload if context["turn_index"] == 4 else {"time_advance_minutes": 0}
        return ModelResult(content=json.dumps({"turn": NEUTRAL.model_dump(mode="json"), "state_delta": delta}),
                           model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10})


@pytest.mark.parametrize("legacy", [None, 12, 13])
def test_saved_ephemeral_restore_and_idempotent_replay_graph(offline, monkeypatch, legacy):
    world, state, payload = prepare()
    sid = seed(world, state)
    if legacy is not None:
        raw = state.model_dump(mode="json")
        raw["schema_version"] = legacy
        # This is a disposable synthetic SQLite fixture, never an actual save.
        with get_connection() as conn:
            conn.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?", (json.dumps(raw), sid))
        state = get_session(sid)["world_state"]
        assert state.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
        assert all(e.actor_ref is None and e.source_action_id is None for e in state.events)
    fake = FakePrimary(payload)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")
    monkeypatch.setattr(main_module, "route_player_action", route)
    snapshot = state.model_dump(mode="json")
    if legacy is not None:
        snapshot["schema_version"] = legacy
    expected = []
    for revision in (5, 6):
        expected.append(json.loads(json.dumps(director_graph_context(
            build_story_graph(world, migrate_world_state(world, snapshot)[0])))))
        ep = ok(offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                    "world_state": snapshot, "player_action": "我想与在场同伴谈谈近况"}))
        body = {"player_action": "我想与在场同伴谈谈近况", "request_id": f"graph-{revision}"}
        saved = ok(offline.post(f"/api/sessions/{sid}/turns", json=body))
        assert saved["model"] == ep["model"] == fake.model
        snapshot = saved["world_state"]
        assert snapshot == ep["world_state"]
        assert snapshot["turn_index"] == revision
        assert snapshot["model_usage_total_calls"] == revision - 4
        assert snapshot["npc_goals"][0]["progress"] == 60
        assert snapshot["tasks"][0]["progress"] == 40
        loaded = get_session(sid)
        assert loaded["world_state"].model_dump(mode="json") == snapshot
        assert build_story_graph(world, loaded["world_state"]) == build_story_graph(
            world, WorldState.model_validate(snapshot))
        assert "story_graph" not in snapshot and "director_story_graph" not in saved
        before = len(fake.contexts)
        replay = offline.post(f"/api/sessions/{sid}/turns", json=body)
        assert replay.status_code == 409
        detail = replay.json()["detail"]
        assert detail["code"] == "request_already_committed"
        assert detail["turn_index"] == revision and detail["reload_required"] is True
        assert len(fake.contexts) == before
        restored = get_session(sid)
        assert restored["turn_count"] == revision
        assert restored["world_state"].model_dump(mode="json") == snapshot
        assert build_story_graph(world, restored["world_state"]) == build_story_graph(
            world, WorldState.model_validate(snapshot))
        assert restored["runtime_metadata"].total_calls == revision - 4
    assert [c["turn_index"] for c in fake.contexts] == [4, 4, 5, 5]
    for context, graph in zip(fake.contexts, [expected[0], expected[0], expected[1], expected[1]]):
        assert context["director_story_graph"] == graph
    assert any(n["key"] == ["task", "verify"] for n in expected[1]["nodes"])


def _configured_anchors(world):
    from app.schemas import StoryHook, WorldConflict, StoryAnchorLink
    world.world_bible.story_hooks = [
        StoryHook(id="hook", title="线索", description="可探索的背景"),
        StoryHook(id="unbound", title="其他线索", description="尚未关联"),
    ]
    world.world_bible.conflicts = [
        WorldConflict(id="conflict", title="利益冲突", description="背景"),
    ]
    world.world_bible.story_anchor_links = [
        StoryAnchorLink(kind="story_hook", anchor_id="hook", character_id="mira", goal_id="g1"),
        StoryAnchorLink(kind="conflict", anchor_id="conflict", character_id="mira", goal_id="g1"),
    ]
    return type(world).model_validate_json(world.model_dump_json())


def test_configured_story_anchors_link_to_accepted_goal_task_event_without_disclosure():
    world, state = graph_fixture()
    world = _configured_anchors(world)
    before = state.model_dump_json()
    graph = build_story_graph(world, state)
    root = ("goal", "mira", "g1")
    anchor_edges = {(("story_hook", "hook"), root), (("conflict", "conflict"), root)}
    assert edges(graph, "configured_anchor_goal") == anchor_edges
    assert (("task", "verify"), root) in edges(graph, "belongs_to_goal")
    assert any(target == root and source[0] == "event" for source, target in edges(graph, "record_reference"))
    assert not any(n.key == ("story_hook", "unbound") for n in graph.nodes)
    assert all(n.status == "configured" and n.revision == 0 and n.known_by is None
               for n in graph.nodes if n.key[0] in {"story_hook", "conflict"})
    assert all(e.known_by is None for e in graph.edges if e.kind == "configured_anchor_goal")
    assert all(n.key[0] == "event" for n in character_event_graph(graph, "mira").nodes)
    assert not edges(character_event_graph(graph, "mira"), "configured_anchor_goal")
    assert graph == build_story_graph(world, WorldState.model_validate_json(before))
    assert state.model_dump_json() == before
    # No accepted evidence => no goal node and no inferred thematic occurrence.
    pruned = state.model_copy(update={"events": []})
    assert not edges(build_story_graph(world, pruned), "configured_anchor_goal")
    bad = world.model_copy(deep=True)
    bad.world_bible.story_hooks.append(bad.world_bible.story_hooks[0].model_copy())
    assert (("story_hook", "hook"), root) not in edges(build_story_graph(bad, state), "configured_anchor_goal")
    with pytest.raises(ValueError):
        type(world).model_validate_json(bad.model_dump_json())
    legacy = world.model_dump(mode="json")
    legacy["world_bible"].pop("story_anchor_links")
    assert not edges(build_story_graph(type(world).model_validate(legacy), state), "configured_anchor_goal")


def test_actual_director_consumes_configured_anchors_only_as_associations(offline, monkeypatch):
    world, state = graph_fixture()
    world = _configured_anchors(world)

    class AnchorPrimary:
        configured = True
        model = "fake-anchor-consumer"
        contexts = []

        async def complete(self, messages, **kwargs):
            ctx = dynamic(messages)
            self.contexts.append(ctx)
            graph = ctx["director_story_graph"]
            has_anchor = any(edge["kind"] == "configured_anchor_goal"
                             and edge["source"] == ["story_hook", "hook"]
                             and edge["target"] == ["goal", "mira", "g1"] for edge in graph["edges"])
            assert has_anchor
            # A real director consumer may foreground the existing theme, not
            # pretend the hook has occurred or completed the goal.
            draft = NEUTRAL.model_copy(update={"chapter": "继续核验线索"})
            return ModelResult(content=json.dumps({"turn": draft.model_dump(mode="json"),
                               "state_delta": {"time_advance_minutes": 0}}),
                               model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10})

    fake = AnchorPrimary()
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake-anchor")
    monkeypatch.setattr(main_module, "route_player_action", route)
    sid = seed(world, state)
    ep = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": state.model_dump(mode="json"),
        "player_action": "继续观察",
    }))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "继续观察", "request_id": "f7-anchor-consumer",
    }))
    assert ep["turn"]["chapter"] == saved["turn"]["chapter"] == "继续核验线索"
    assert ep["world_state"] == saved["world_state"]
    assert get_session(sid)["current_turn"].chapter == "继续核验线索"
    assert len(fake.contexts) == 2
    assert fake.contexts[0]["director_story_graph"] == fake.contexts[1]["director_story_graph"]
    assert "story_anchor_links" not in saved["world_state"]
