"""N15-02: a cross-turn fictional court investigation using real NPL2 consumers.

The story starts with a persisted N08/N09 wait, then resumes through N10 on
accepted game time. N08 atomically composes N03 private information with an N04
task group; a previously F3-accepted N05 schedule is fired by a second Delay.
Later accepted NPC choices reveal and transmit the rumor to scoped audiences;
the restriction fires and expires on game time. Every turn compares real
Saved and Ephemeral HTTP consumers.
"""
from app.repositories.sessions import get_session
from app.schemas import WorldState
from app.services import npl_constraints_scheduling as n05
from app.services import npl_dsl_compiler as n06
from app.services import npl_environment_task as n04
from app.services import npl_social_information as n03
from app.services.action_executor import ActionExecutor
from app.services.actor_evidence import actor_known_events
from app.services.story_graph import build_story_graph
from app.services.story_threads import summarize_goal_threads
from test_director_opportunities import both, configure_api
from test_local_npc_behavior import offline  # noqa: F401
from test_npl2_n03_social_information import contract as social_contract
from test_npl2_n04_environment_task import rule_check, accepted_actor_event
from app.services.state_transition import StateTransitionService
from test_npl2_n06_typed_dsl import effect, ref
from test_npl2_n08_composition import (
    _review_and_seed,
    fixture as n08_fixture,
)
from test_npl2_n09_lifecycle import _add_f7_goal_thread


RUMOR_SOURCE = "turn-6-npc-interaction-court-rumor"
REVEAL_SOURCE = "turn-7-npc-interaction-court-reveal"
TRANSMIT_SOURCE = "turn-8-npc-interaction-court-transmit"
RUMOR_KEY = "meeting-social"
TASK_KEY = "closure"
SCHEDULE_KEY = "meeting"
RUMOR_RECEIPT = n03._receipt(
    f"npl_social_info:{RUMOR_KEY}", RUMOR_SOURCE,
)


def _clock(state):
    return (state.day_index - 1) * 1440 + state.minute_of_day


def _interaction_payload(interaction_id, target, *, minutes=0):
    return {
        "time_advance_minutes": minutes,
        "npc_interactions": [{
            "id": interaction_id,
            "actor_character_id": "mira",
            "target_character_id": target,
            "interaction_type": "conversation",
            "location_id": "port",
            "summary": "米拉自主选择与对方交谈",
        }],
    }


def _court_case(*, missing_task_source=False):
    world, initial, entry = n08_fixture("parallel", live=True, activate=True)
    initial, thread_id, _ = _add_f7_goal_thread(world, initial, goal_id="g1")

    # N03: a rumor is introduced privately, then revealed and transmitted
    # only after distinct later accepted actor choices.
    rumor = next(
        row for row in world.world_bible.entities
        if row.ref.kind == "npl_social_info" and row.ref.id == RUMOR_KEY
    )
    rumor.components[n03.CONFIG].data.update(
        family="information",
        operation="introduce",
        actor_id="mira",
        target_id="worker",
        source_event_id=RUMOR_SOURCE,
    )
    social_contract(
        world, "court-reveal", "reveal", REVEAL_SOURCE,
        actor="mira", target="hero", subject=RUMOR_RECEIPT,
    )
    social_contract(
        world, "court-transmit", "transmit", TRANSMIT_SOURCE,
        actor="mira", target="worker", subject=RUMOR_RECEIPT,
    )

    # N04: the same accepted source choice creates a voluntary, goal-owned
    # investigation task. It does not complete or force the NPC's goal.
    task = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n04.KIND and row.ref.id == TASK_KEY
    )
    task_data = task.components[n04.CONFIG].data
    task_data.clear()
    task_data.update(
        operation="task_introduce",
        actor_id="mira",
        source_event_id=(
            "not-an-accepted-source" if missing_task_source else RUMOR_SOURCE
        ),
        location_id="port",
        goal_id="g1",
        task_title="核查仓储账册",
    )

    # N10 owns FIRE, not ACCEPT. Establish a reviewed N05 registration
    # through the real F3 owner before starting the persisted program.
    schedule = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n05.KIND and row.ref.id == SCHEDULE_KEY
    )
    schedule_data = schedule.components[n05.CONFIG].data
    schedule_data.update(
        operation="schedule",
        actor_id="mira",
        source_event_id="court-schedule-source",
        rule_id="work",
        location_id="port",
        duration_minutes=30,
        delay_minutes=30,
    )
    initial.events.append(accepted_actor_event(initial, "court-schedule-source"))
    proposal, = [p for p in n05.proposals_for(world, initial)
                 if p.payload.definition_id == SCHEDULE_KEY and p.payload.stage == "accept"]
    initial, receipt = StateTransitionService.apply_reviewed_constraint_schedule(world, initial, proposal)
    assert receipt is not None
    assert n05.row_for(world, initial, SCHEDULE_KEY).due == _clock(initial) + 30
    # The persisted process waits, then runs the atomic N03/N04 group.
    # A second Delay resumes the previously registered exact N05 FIRE
    # stage through N10; ordinary N05 expiry remains the natural F4 consumer.
    raw = entry.components[n06.CONFIG].data
    raw["root"] = "root"
    raw["nodes"] = [
        {"kind": "sequence", "id": "root",
         "children": ["wait-rumor", "wait-fire"]},
        {"kind": "delay", "id": "wait-rumor", "minutes": 20, "child": "after-rumor"},
        effect("rumor", "information", "introduce", "npl_social_info", RUMOR_KEY),
        {"kind": "parallel", "id": "after-rumor", "required": ["rumor", "task"]},
        effect("task", "opportunity_task", "task_introduce", n04.KIND, TASK_KEY),
        {"kind": "delay", "id": "wait-fire", "minutes": 10, "child": "fire"},
        effect("fire", "scheduling", "schedule", n05.KIND, SCHEDULE_KEY),
    ]
    raw["thread_goal"] = {"character_id": "mira", "goal_id": "g1"}
    raw["budget"]["effects"] = 3
    raw["budget"]["horizon_minutes"] = 60

    # The graph is still authored and manually reviewed; no model can add
    # capability authority by proposing the recipe or the actor choices.
    return world, initial, thread_id


def _run_turn(offline, monkeypatch, world, state, sid, payload, request_id, action):
    # The shared FakePrimary only emits its payload at revision 4.
    # Bind this synthetic response to the exact current revision instead,
    # and prove that both HTTP consumers actually received it.
    import json
    from app.services.completion_port import ModelResult
    from test_f6_exit_matrix import NEUTRAL

    fake, _ = configure_api(monkeypatch, payload)

    async def complete(messages, **kwargs):
        revision = json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"]
        fake.calls.append(revision)
        return ModelResult(
            content=json.dumps({"turn": NEUTRAL.model_dump(mode="json"),
                                "state_delta": payload if revision == state.turn_index
                                else {"time_advance_minutes": 0}}),
            model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10},
        )

    monkeypatch.setattr(fake, "complete", complete)
    result = both(
        offline, world, state.model_dump(mode="json"), sid, action, request_id,
    )
    next_state = WorldState.model_validate(result["world_state"])
    assert fake.calls == [state.turn_index, state.turn_index]
    assert result["model"] == fake.model
    assert _clock(next_state) == _clock(state) + payload["time_advance_minutes"]
    for interaction in payload.get("npc_interactions", []):
        assert any(event.id == f"turn-{next_state.turn_index}-npc-interaction-{interaction['id']}"
                   for event in next_state.events)
    assert get_session(sid)["world_state"] == next_state
    return result, next_state


def _assert_private_rumor(state):
    rumor = next(event for event in state.events if event.id == RUMOR_RECEIPT)
    assert rumor.known_by_character_ids == ["mira"]
    assert RUMOR_RECEIPT in {
        event.id for event in actor_known_events(state, "mira")
    }
    assert RUMOR_RECEIPT not in {
        event.id for event in actor_known_events(state, "hero")
    }
    assert RUMOR_RECEIPT not in {
        event.id for event in actor_known_events(state, "worker")
    }


def test_historical_court_investigation_runs_across_saved_ephemeral_turns(
    offline, monkeypatch,
):
    world, initial, thread_id = _court_case()
    sid, reviewed_world, initial = _review_and_seed(
        offline, monkeypatch, world, initial,
    )

    # Turn 5: the reviewed program starts and persists its exact N10 wait
    # boundary. No prefix effect is allowed before the due game minute.
    _, waiting = _run_turn(
        offline, monkeypatch, reviewed_world, initial, sid,
        _interaction_payload("court-watch-start", "hero"),
        "n15-court-start",
        "观察朝堂局势",
    )
    process, = waiting.npl_program_instances
    assert process.thread_id == thread_id
    assert process.wait_boundary is not None
    assert process.wait_boundary.due_minute == _clock(initial) + 20
    assert not any(event.id == RUMOR_RECEIPT for event in waiting.events)
    assert not any(task.id == n04.receipt_id(TASK_KEY) for task in waiting.tasks)
    registered = n05.row_for(reviewed_world, waiting, SCHEDULE_KEY)
    assert registered.status == "pending"
    assert registered.due == _clock(waiting) + 30

    # Turn 6: the accepted game clock reaches the delay boundary at the same
    # time Mira independently speaks with the worker. N10 resumes the root;
    # The atomic N03/N04 parallel group settles through N08. The next
    # Delay keeps the process active until N10 resumes the exact N05 FIRE stage.
    _, investigated = _run_turn(
        offline, monkeypatch, reviewed_world, waiting, sid,
        _interaction_payload("court-rumor", "worker", minutes=20),
        "n15-court-rumor",
        "继续调查",
    )
    rumor = next(event for event in investigated.events if event.id == RUMOR_RECEIPT)
    assert rumor.caused_by_event_ids == [RUMOR_SOURCE]
    _assert_private_rumor(investigated)

    task_id = n04.receipt_id(TASK_KEY)
    task = next(row for row in investigated.tasks if row.id == task_id)
    assert task.status == "open" and task.progress == 0
    assert task.owner_character_ids == ["mira"]
    assert (task.goal_character_id, task.goal_id, task.location_id) == (
        "mira", "g1", "port",
    )
    assert task.related_event_ids == [RUMOR_SOURCE, task_id]
    scheduled = n05.row_for(reviewed_world, investigated, SCHEDULE_KEY)
    assert scheduled == registered
    assert scheduled.status == "pending"
    assert scheduled.due == _clock(investigated) + 10
    process, = investigated.npl_program_instances
    assert process.thread_id == thread_id
    assert process.wait_boundary is not None
    assert process.wait_boundary.due_minute == _clock(investigated) + 10
    assert process.execution_status == "active"

    graph = build_story_graph(reviewed_world, investigated)
    nodes = {node.key for node in graph.nodes}
    assert ("event", RUMOR_RECEIPT) in nodes
    assert ("event", task_id) in nodes
    assert ("task", task_id) in nodes
    thread = next(
        row for row in summarize_goal_threads(graph)
        if row.goal_key == ("mira", "g1")
    )
    assert task_id in thread.task_ids
    assert get_session(sid)["world_state"] == investigated

    # Turn 7: a new accepted Mira -> protagonist choice reveals the rumor to
    # the protagonist, without rewriting the original private source event.
    reveal_id = n03._receipt("npl_social_info:court-reveal", REVEAL_SOURCE)
    _, revealed = _run_turn(
        offline, monkeypatch, reviewed_world, investigated, sid,
        _interaction_payload("court-reveal", "hero", minutes=10),
        "n15-court-reveal",
        "核实传闻",
    )
    reveal = next(event for event in revealed.events if event.id == reveal_id)
    assert reveal.known_by_character_ids == ["mira", "hero"]
    assert reveal.caused_by_event_ids == [REVEAL_SOURCE, RUMOR_RECEIPT]
    _assert_private_rumor(revealed)

    # N10 has resumed the second Delay and consumed the exact N05 FIRE stage.
    # The scheduled restriction now blocks the ordinary F2 rule and F8 option.
    active_schedule = n05.row_for(reviewed_world, revealed, SCHEDULE_KEY)
    assert active_schedule.status == "active"
    assert active_schedule.fired_minute == _clock(revealed)
    process, = revealed.npl_program_instances
    assert process.wait_boundary is None
    assert process.execution_status == "completed"
    assert not n05.rule_available(reviewed_world, revealed, "work", "port")
    context, request, proposal, checked = rule_check(reviewed_world, revealed)
    assert not checked.is_valid
    blocked = ActionExecutor().execute(context, request, proposal, checked)
    assert blocked.status == "blocked" and blocked.candidate_state == revealed

    # Turn 8: Mira independently transmits the same claim to the worker.
    transmit_id = n03._receipt("npl_social_info:court-transmit", TRANSMIT_SOURCE)
    _, transmitted = _run_turn(
        offline, monkeypatch, reviewed_world, revealed, sid,
        _interaction_payload("court-transmit", "worker"),
        "n15-court-transmit",
        "继续核查",
    )
    transmitted_event = next(
        event for event in transmitted.events if event.id == transmit_id
    )
    assert transmitted_event.known_by_character_ids == ["mira", "worker"]
    assert transmit_id in {
        event.id for event in actor_known_events(transmitted, "worker")
    }
    assert transmit_id not in {
        event.id for event in actor_known_events(transmitted, "hero")
    }
    _assert_private_rumor(transmitted)

    # Turn 9: after exactly 30 more accepted game minutes the N05 restriction
    # expires. The same real F2 action becomes eligible and settles normally.
    _, expired = _run_turn(
        offline, monkeypatch, reviewed_world, transmitted, sid,
        {"time_advance_minutes": 30},
        "n15-court-expire",
        "整理仓储物资",
    )
    expired_schedule = n05.row_for(reviewed_world, expired, SCHEDULE_KEY)
    assert expired_schedule.status == "expired"
    assert n05.rule_available(reviewed_world, expired, "work", "port")
    context, request, proposal, checked = rule_check(reviewed_world, expired)
    assert checked.is_valid, checked.issues
    accepted = ActionExecutor().execute(context, request, proposal, checked)
    assert accepted.status == "accepted"
    assert accepted.candidate_state.entity_attributes["character:hero"]["stock"] == (
        expired.entity_attributes["character:hero"]["stock"] + 1
    )

    # The saved result is durable and the last request is anti-replay protected.
    assert get_session(sid)["world_state"] == expired
    assert offline.post(
        f"/api/sessions/{sid}/turns",
        json={"player_action": "整理仓储物资", "request_id": "n15-court-expire"},
    ).status_code == 409


def test_historical_court_parallel_source_failure_has_no_partial_effects(
    offline, monkeypatch,
):
    world, initial, thread_id = _court_case(missing_task_source=True)
    sid, reviewed_world, initial = _review_and_seed(
        offline, monkeypatch, world, initial,
    )
    _, waiting = _run_turn(
        offline, monkeypatch, reviewed_world, initial, sid,
        _interaction_payload("court-watch-start", "hero"),
        "n15-court-failure-start",
        "观察朝堂局势",
    )
    process, = waiting.npl_program_instances
    assert process.thread_id == thread_id and process.wait_boundary is not None

    _, blocked = _run_turn(
        offline, monkeypatch, reviewed_world, waiting, sid,
        _interaction_payload("court-rumor", "worker", minutes=20),
        "n15-court-owner-failure",
        "继续调查",
    )
    assert not any(event.id == RUMOR_RECEIPT for event in blocked.events)
    assert not any(task.id == n04.receipt_id(TASK_KEY) for task in blocked.tasks)
    registered = n05.row_for(reviewed_world, waiting, SCHEDULE_KEY)
    assert registered.status == "pending"
    assert n05.row_for(reviewed_world, blocked, SCHEDULE_KEY) == registered
    assert not any(e.id == n05.occurrence(SCHEDULE_KEY, "fire") for e in blocked.events)
    process, = blocked.npl_program_instances
    assert process.wait_boundary is not None
    assert process.wait_boundary.due_minute <= _clock(blocked)
    assert get_session(sid)["world_state"] == blocked
