"""F7-E01-B exact invocation effect links, final record binding and actual API consumer."""
from dataclasses import replace
import json

import pytest

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import StateDelta
from app.services import story_director
from app.services.accepted_effects import accepted_effect_links
from app.services.completion_port import ModelResult
from app.services.decision_router import ActionRoute
from app.services.local_npc_behavior import select_local_plan_starts
from app.services.narrative_consistency import (
    AcceptedNarrativeContext, newly_accepted_event_ids, reconcile_story_turn,
)
from app.services.state_transition import StateTransitionService
from test_f6_exit_matrix import seed, ok
from test_local_npc_behavior import fixture, offline
from test_post_event_outcomes import DRAFT


def prepare():
    world, initial = fixture()
    action, = select_local_plan_starts(world, initial)
    payload = {
        "time_advance_minutes": 0,
        "npc_actions": [action.model_dump(mode="json")],
        "npc_goal_updates": [
            {"character_id": "mira", "goal_id": "g1", "status": "active",
             "progress": 20, "source_event_id": "market-dispute"},
            {"character_id": "mira", "goal_id": "g1", "status": "active",
             "progress": 60, "source_event_id": action.id},
        ],
        "task_updates": [{"id": "verify", "title": "核验任务", "owner_character_ids": ["mira"],
                          "goal_character_id": "mira", "goal_id": "g1", "location_id": "port",
                          "status": "in_progress", "progress": 40, "source_event_id": action.id}],
    }
    return world, initial, payload


def settled():
    world, initial, payload = prepare()
    delta = StateDelta.model_validate(payload)
    result = StateTransitionService.apply_with_outcome(world, initial, delta, initial.turn_index + 1)
    assert result.status == "accepted" and not result.warnings
    return world, initial, delta, result


def test_actual_plan_goal_task_links_and_superseded_effect():
    world, initial, delta, result = settled()
    final = result.state
    before = (initial.model_dump_json(), final.model_dump_json(), delta.model_dump_json())
    links = accepted_effect_links(initial, final, delta, result.receipts,
                                  newly_accepted_event_ids(initial, final))
    assert len(links) == 4
    action, = [x for x in links if x.kind == "npc_plan_action"]
    assert action.plan_id == "inspect" and action.goal_key == ("mira", "g1")
    assert action.evidence_event_id == "market-dispute" and action.event_id != action.evidence_event_id
    assert action.owner_character_ids == ("mira",) and "mira" in action.evidence_known_by_character_ids
    assert action.is_final_record and action.final_status == "active" and action.final_progress is None
    early, later = sorted((x for x in links if x.kind == "npc_goal_update"), key=lambda x: x.proposal_index)
    assert not early.is_final_record and early.final_status is None and early.final_progress is None
    assert early.event_id == "market-dispute"
    assert later.is_final_record and later.final_progress == 60 and later.event_id == action.event_id
    task, = [x for x in links if x.kind == "task_update"]
    assert task.task_id == "verify" and task.goal_key == action.goal_key
    assert task.final_progress == 40 and task.event_id == action.event_id
    assert all(x.accepted_turn == final.turn_index for x in links)
    assert before == (initial.model_dump_json(), final.model_dump_json(), delta.model_dump_json())
    assert reconcile_story_turn(DRAFT, AcceptedNarrativeContext(
        world, initial, delta, final, proposal_receipts=result.receipts)) == DRAFT


@pytest.mark.parametrize("defect", ["missing_receipt", "duplicate_receipt", "altered_proposal",
                                    "replaced_source", "duplicate_source", "pruned_source",
                                    "future_source", "changed_task", "duplicate_task",
                                    "missing_primary_id", "replay"])
def test_effect_link_fails_closed(defect):
    world, initial, delta, outcome = settled()
    final = outcome.state.model_copy(deep=True)
    receipts = outcome.receipts
    task_receipt, = [r for r in receipts if r.kind == "task_update"]
    event_id = task_receipt.event_id
    ids = newly_accepted_event_ids(initial, final)
    if defect == "missing_receipt":
        receipts = tuple(r for r in receipts if r is not task_receipt)
    elif defect == "duplicate_receipt":
        receipts += (replace(task_receipt, proposal_json="{}"),)
    elif defect == "altered_proposal":
        delta.task_updates[0].progress = 30
    elif defect == "replaced_source":
        next(e for e in final.events if e.id == event_id).summary = "替换"
    elif defect == "duplicate_source":
        final.events.append(next(e for e in final.events if e.id == event_id).model_copy(deep=True))
    elif defect == "pruned_source":
        final.events = [e for e in final.events if e.id != event_id]
    elif defect == "future_source":
        next(e for e in final.events if e.id == event_id).minute_of_day = final.minute_of_day + 1
    elif defect == "changed_task":
        final.tasks[0].progress = 65
    elif defect == "duplicate_task":
        final.tasks.append(final.tasks[0].model_copy(deep=True))
    elif defect == "missing_primary_id":
        ids = frozenset()
    elif defect == "replay":
        initial = final.model_copy(deep=True)
        final.turn_index += 1
        ids = frozenset()
    links = accepted_effect_links(initial, final, delta, receipts, ids)
    assert not any(x.kind == "task_update" for x in links)
    if defect == "replay":
        assert not links
    assert reconcile_story_turn(DRAFT, AcceptedNarrativeContext(
        world, initial, delta, final, accepted_proposal_event_ids=ids,
        proposal_receipts=receipts)).speaker_name == "旁白"


def test_old_source_cannot_prove_new_effect_on_unchanged_record():
    world, initial, delta, outcome = settled()
    current = outcome.state.model_copy(deep=True)
    final = current.model_copy(update={"turn_index": current.turn_index + 1})
    # Historical evidence exists and old receipt JSON matches. Revision fence
    # must prevent representing the previous goal update as this turn's effect.
    early, = [r for r in outcome.receipts if r.kind == "npc_goal_update" and r.proposal_index == 0]
    final.npc_goals[0].progress = 20
    from app.schemas import NPCGoalRecord
    old_record = NPCGoalRecord.model_validate_json(early.record_json)
    final.npc_goals[0] = old_record
    only = StateDelta(npc_goal_updates=delta.npc_goal_updates[:1], time_advance_minutes=0)
    assert accepted_effect_links(current, final, only, (early,), frozenset()) == ()


class FakePrimary:
    configured = True
    model = "fake-f7-receipts"

    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    async def complete(self, messages, **kwargs):
        self.calls.append(json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"])
        return ModelResult(content=json.dumps({"turn": DRAFT.model_dump(mode="json"),
                                               "state_delta": self.payload}),
                           model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10})


@pytest.mark.parametrize("mode", ["valid", "rejected_task", "changed_after_acceptance"])
def test_actual_api_consumer_with_fake_primary_and_reload(offline, monkeypatch, mode):
    world, initial, payload = prepare()
    if mode == "rejected_task":
        payload["task_updates"][0]["source_event_id"] = "missing"
    fake = FakePrimary(payload)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")
    monkeypatch.setattr(main_module, "route_player_action", route)
    if mode == "changed_after_acceptance":
        # Synthetic post-primary mismatch, not a supported social write.
        async def changed(world, previous, state, turn_index, **kwargs):
            state = state.model_copy(deep=True)
            state.tasks[0].progress = 65
            return state, []
        monkeypatch.setattr(main_module, "run_jev_social_simulation", changed)
    sid = seed(world, initial)
    ep = ok(offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                "world_state": initial.model_dump(mode="json"), "player_action": "核验"}))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={"player_action": "核验",
               "request_id": "f7-e01-b"}))
    assert ep["model"] == saved["model"] == fake.model and fake.calls == [4, 4]
    assert ep["world_state"] == saved["world_state"]
    assert ep["turn"] == saved["turn"]
    facts = saved["world_state"]
    assert facts["npc_goals"][0]["progress"] == 60
    assert facts["npc_plans"][0]["steps"][0]["status"] == "in_progress"
    assert (facts["day_index"], facts["minute_of_day"]) == (initial.day_index, initial.minute_of_day)
    if mode == "valid":
        assert saved["turn"]["chapter"] == DRAFT.chapter and facts["tasks"][0]["progress"] == 40
    else:
        assert saved["turn"]["speaker_name"] == "旁白"
        assert "她掌握了秘密" not in saved["turn"]["narration"]
        assert (facts["tasks"][0]["progress"] == 65 if mode == "changed_after_acceptance" else not facts["tasks"])
    loaded = get_session(sid)
    assert loaded["world_state"].model_dump(mode="json") == facts
    assert loaded["runtime_metadata"].total_calls == facts["model_usage_total_calls"] == 1
