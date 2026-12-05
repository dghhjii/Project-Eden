"""N10: real multi-turn game-time Delay scheduling through both API entries."""
import json

from app.schemas import WorldState
from app.services import npl_dsl_compiler as compiler
from app.services import opportunity_rules as op
from app.services.completion_port import ModelResult
from test_director_opportunities import configure_api
from test_f6_exit_matrix import NEUTRAL, ok
from test_local_npc_behavior import offline
from test_npl2_n08_composition import _actor_payload, _review_and_seed, n05
from test_npl2_n09_lifecycle import _seeded_waiting_case


def _install_root_delay(world):
    entry = next(row for row in world.world_bible.entities
                 if row.ref.id == "mixed" and compiler.CONFIG in row.components)
    raw = entry.components[compiler.CONFIG].data
    temporal = next(node for node in raw["nodes"] if node["kind"] == "delay")
    child = next(node for node in raw["nodes"] if node["id"] == temporal["child"])
    raw["root"] = temporal["id"]
    raw["nodes"] = [temporal, child]
    raw["budget"]["effects"] = 1
    compiled, = [row for row in compiler.compile_world_programs(world)
                 if row.program_id == "mixed"]
    return compiled


def _configure_turn_clock(monkeypatch, first_turn_index):
    fake, _ = configure_api(monkeypatch, _actor_payload())

    async def complete(messages, **kwargs):
        turn_index = json.loads(messages[2]["content"].split("\\n", 1)[1])["turn_index"]
        if turn_index == first_turn_index:
            delta = _actor_payload()
        elif turn_index == first_turn_index + 1:
            delta = {"time_advance_minutes": 4}
        elif turn_index == first_turn_index + 2:
            delta = {"time_advance_minutes": 1}
        else:
            delta = {"time_advance_minutes": 0}
        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": delta,
            }),
            model=fake.model,
            usage={"prompt_tokens": 24, "completion_tokens": 12},
        )

    monkeypatch.setattr(fake, "complete", complete)


def _both_turn(offline, world, snapshot, sid, action, request_id):
    ephemeral = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": snapshot,
        "player_action": action,
    }))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": action, "request_id": request_id,
    }))
    assert ephemeral["world_state"] == saved["world_state"]
    assert ephemeral["turn"] == saved["turn"]
    return saved


def test_n10_delay_waits_for_accepted_game_time_then_resumes_once_saved_and_ephemeral(
    offline, monkeypatch,
):
    world, initial, _, _, thread_id, _ = _seeded_waiting_case()
    compiled = _install_root_delay(world)
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(monkeypatch, initial.turn_index + 1)

    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "观察", "n10-delay-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    process, = first_state.npl_program_instances
    assert process.thread_id == thread_id
    assert process.wait_boundary is not None
    due = process.wait_boundary.due_minute
    assert due == op.clock(first_state) + 5
    assert process.completed_stage_keys == []
    assert process.remaining_effect_budget == compiled.max_effects
    assert n05.rule_available(world, first_state, "work", "port")

    # Four game minutes are insufficient: no execution, no cursor consumption.
    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, "继续等待",
        "n10-delay-not-due",
    )
    second_state = WorldState.model_validate(second["world_state"])
    second_process, = second_state.npl_program_instances
    assert op.clock(second_state) == due - 1
    assert second_process.wait_boundary == process.wait_boundary
    assert second_process.completed_stage_keys == []
    assert n05.rule_available(world, second_state, "work", "port")

    # The next accepted minute crosses the persisted game-time boundary.
    third = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, "继续等待",
        "n10-delay-due",
    )
    third_state = WorldState.model_validate(third["world_state"])
    third_process, = third_state.npl_program_instances
    assert op.clock(third_state) == due
    assert third_process.wait_boundary is None
    assert third_process.status == "active"
    assert third_process.completed_stage_keys == ["n10-delay:mixed:temporal"]
    assert third_process.remaining_effect_budget == compiled.max_effects - 1
    assert not n05.rule_available(world, third_state, "work", "port")
    receipt_id = n05.occurrence("meeting", "accept")
    assert receipt_id in {event.id for event in third_state.events}
    thread = next(row for row in third_state.story_threads if row.id == thread_id)
    assert receipt_id in thread.evidence_event_ids
    assert WorldState.model_validate(third_state.model_dump(mode="python")) == third_state

    # A later accepted turn cannot replay a consumed cursor or duplicate the receipt.
    fourth = _both_turn(
        offline, world, third_state.model_dump(mode="json"), sid, "继续等待",
        "n10-delay-replay-guard",
    )
    fourth_state = WorldState.model_validate(fourth["world_state"])
    assert fourth_state.npl_program_instances[0].completed_stage_keys == third_process.completed_stage_keys
    assert sum(event.id == receipt_id for event in fourth_state.events) == 1
    assert fourth_state == WorldState.model_validate(fourth_state.model_dump(mode="python"))
