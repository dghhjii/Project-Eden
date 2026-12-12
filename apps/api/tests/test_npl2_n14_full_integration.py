"""NPL2-N14 first real-consumer slice: reviewed world -> saved play -> local NPC -> F7 -> SQLite.

Synthetic world and temporary SQLite only. All model/provider paths are disabled
after the fake F5 review compiler has supplied the candidate world.
"""
from app import main as main_module
from app.repositories.sessions import append_turn, get_session
from app.schemas import StoryTurn, WorldDefinition, WorldState
from app.services import world_review
from app.services.story_graph import build_story_graph
from app.services.story_threads import summarize_goal_threads
from test_local_npc_behavior import at_boundary, fixture, offline
from test_world_review_lifecycle import (
    compile_draft, confirm, edit, install_mock, ok, receipt,
)


def test_n14_reviewed_world_runs_local_saved_turn_and_persists_f7_evidence(
    offline, monkeypatch,
):
    # F5: a fake compiler proposes the synthetic world; the user-review edit,
    # not provider output, supplies the authority-bearing psychology profile.
    world, state = fixture()
    compiler = install_mock(monkeypatch, world.model_dump(mode="json"))
    monkeypatch.setattr(
        main_module, "review_workspace", world_review.ReviewWorkspace(),
    )
    pending = ok(compile_draft(offline, source=""))
    mira = next(
        row for row in pending["world"]["world_bible"]["characters"]
        if row["id"] == "mira"
    )
    assert mira["psychology"] is None
    mira["psychology"] = world.world_bible.characters[1].psychology.model_dump(
        mode="json",
    )
    reviewed = ok(edit(offline, pending, pending["world"]))
    created = ok(confirm(offline, reviewed))
    session_id = created["session_id"]
    assert receipt(offline, session_id)["status"] == "user_confirmed"
    assert len(compiler.calls) == 1

    loaded = ok(offline.get(f"/api/sessions/{session_id}"))
    reviewed_world = WorldDefinition.model_validate(loaded["world"])
    assert next(
        c for c in reviewed_world.world_bible.characters if c.id == "mira"
    ).psychology is not None

    # Seed a disposable accepted snapshot at the daily boundary. The session
    # itself was created by the real F5 confirm endpoint above.
    state = at_boundary(reviewed_world, state)
    opening = StoryTurn(
        chapter="序章", narration="开始", speaker_name="主角",
        speaker_role="玩家", dialogue="继续",
    )
    for index in range(1, 5):
        base_state = (
            get_session(session_id)["world_state"].model_copy(
                update={"turn_index": index},
            )
            if index < 4 else state
        )
        assert append_turn(
            session_id, "fixture", opening, ["fixture"] * index,
            base_state, index - 1,
        ) == index

    # F8 -> F4 -> F6: this is the actual Saved Turn HTTP consumer. The offline
    # fixture makes any JEV/DeepSeek/HTTP provider call fail the test.
    response = offline.post(
        f"/api/sessions/{session_id}/turns",
        json={"player_action": f"界面行动 {state.turn_index} 等待 15"},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    accepted = result["world_state"]
    assert accepted["turn_index"] == 5
    assert accepted["day_index"] == 3 and accepted["minute_of_day"] == 5
    assert accepted["model_usage_total_calls"] == 0
    assert accepted["simulation_decisions"] == []

    actions = [
        event for event in accepted["events"]
        if event["event_type"] == "npc_action" and event["turn_index"] == 5
    ]
    assert len(actions) == 1
    action = actions[0]
    assert action["actor_ref"]["id"] == "mira"
    assert action["caused_by_event_ids"] == ["market-dispute"]
    plans = {plan["id"]: plan for plan in accepted["npc_plans"]}
    assert plans["inspect"]["steps"][0]["status"] == "in_progress"
    assert plans["prepare"]["steps"][0]["status"] == "pending"

    # F7: the accepted F6 action is visible as an exact event node and its
    # owner-qualified plan remains grouped under Mira's goal thread.
    accepted_state = WorldState.model_validate(accepted)
    graph = build_story_graph(reviewed_world, accepted_state)
    graph_nodes = {node.key for node in graph.nodes}
    assert ("event", action["id"]) in graph_nodes
    thread = next(
        row for row in summarize_goal_threads(graph)
        if row.goal_key == ("mira", "g1")
    )
    assert "inspect" in thread.plan_ids

    # F3: the same accepted state and F5 review receipt survive SQLite reload.
    reloaded = ok(offline.get(f"/api/sessions/{session_id}"))
    assert reloaded["turn_count"] == 5
    assert reloaded["world_state"] == accepted
    assert receipt(offline, session_id)["status"] == "user_confirmed"
