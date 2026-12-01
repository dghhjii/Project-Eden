"""F7-E01-A: retained semantics and real prompt consumer, synthetic only."""
import json

import pytest

from app import main as main_module
from app.domain.entities import EntityRef
from app.repositories.sessions import get_session
from app.schemas import GameTurnRequest, WorldEventRecord
from app.services import story_director
from app.services.completion_port import ModelResult
from app.services.decision_router import ActionRoute
from app.services.event_semantics import retained_event_semantics
from app.services.prompt_builder import build_story_messages, MAX_RECENT_EVENTS
from test_f6_exit_matrix import seed, ok, NEUTRAL
from test_local_npc_behavior import fixture, offline


def event(key, *, turn=4, minute=530, participants=("mira",), known=("mira",), causes=(), **fields):
    return WorldEventRecord(id=key, turn_index=turn, day_index=2, minute_of_day=minute,
                            summary="相同文字不证明因果", participant_character_ids=list(participants),
                            known_by_character_ids=list(known), caused_by_event_ids=list(causes), **fields)


def rows(world, state):
    return {row.event_id: row for row in retained_event_semantics(world, state)}


def dynamic(messages):
    return json.loads(messages[2]["content"].split("\n", 1)[1])


@pytest.mark.parametrize("defect", ["none", "missing", "duplicate", "future_clock", "future_turn",
                                   "later_append", "unknown", "self", "private", "later_clock"])
def test_retained_causal_link_eligibility(defect):
    world, state = fixture()
    source = event("source", minute=520)
    child = event("child", participants=("mira", "hero"), known=("mira", "hero"), causes=("source",))
    state.events.extend([source, child])
    if defect == "missing":
        state.events.remove(source)
    elif defect == "duplicate":
        state.events.append(source.model_copy(deep=True))
    elif defect == "future_clock":
        source.minute_of_day = 541
    elif defect == "future_turn":
        source.turn_index = 5
    elif defect == "later_append":
        state.events.remove(source)
        state.events.append(source)
    elif defect == "unknown":
        source.known_by_character_ids = ["nonexistent"]
    elif defect == "self":
        child.caused_by_event_ids = ["child"]
    elif defect == "private":
        source.known_by_character_ids = ["worker"]
    elif defect == "later_clock":
        source.minute_of_day = 531
    before = state.model_dump_json()
    result = rows(world, state)["child"]
    if defect == "none":
        link, = result.causal_links
        assert link.source_event_id == "source"
        assert link.joint_known_by_character_ids == ("mira",)
    else:
        assert result.causal_links == ()
    assert result.known_by_character_ids == ("hero", "mira")
    assert state.model_dump_json() == before
    assert rows(world, state) == rows(world, state.model_copy(deep=True))


def test_recorded_identity_only_no_inferred_roles_or_success():
    world, state = fixture()
    state.events.extend([
        event("typed", event_type="npc_action", actor_ref=EntityRef(kind="character", id="mira"),
              target_refs=[EntityRef(kind="location", id="port"), EntityRef(kind="character", id="nonexistent")],
              source_action_id="action"),
        event("untyped", event_type="npc_action", source_action_id="unbound"),
        event("wrong_actor", event_type="npc_action", actor_ref=EntityRef(kind="character", id="hero")),
        event("story", actor_ref=EntityRef(kind="character", id="mira"), source_action_id="story-id"),
    ])
    result = rows(world, state)
    assert result["typed"].recorded_actor_key == "character:mira"
    assert result["typed"].recorded_target_keys == ("location:port",)
    assert result["typed"].recorded_source_action_id == "action"
    for key in ("untyped", "wrong_actor", "story"):
        assert result[key].recorded_actor_key is None
        assert result[key].recorded_source_action_id is None
        assert not result[key].recorded_target_keys
    assert all(not row.causal_links for row in result.values())
    state.schema_version = 12
    assert rows(world, state)["typed"].recorded_actor_key is None


def test_actual_prompt_cap_prefix_and_invalid_link_removed():
    world, state = fixture()
    state.events.extend(event(f"new-{i}", minute=521+i, causes=("missing",)) for i in range(12))
    request = GameTurnRequest(world=world, world_state=state, player_action="观察")
    before = request.model_dump_json()
    messages = build_story_messages(request)
    projected = dynamic(messages)
    assert len(projected["recent_event_semantics"]) == len(projected["recent_events"]) == MAX_RECENT_EVENTS
    assert [e["event_id"] for e in projected["recent_event_semantics"]] == [e["id"] for e in projected["recent_events"]]
    assert all(not e["caused_by_event_ids"] for e in projected["recent_events"])
    assert all(not e["causal_links"] for e in projected["recent_event_semantics"])
    assert messages[:2] == build_story_messages(request.model_copy(update={"player_action":"继续"}))[:2]
    assert request.model_dump_json() == before


class FakePrimary:
    configured = True
    model = "fake-f7-semantics"

    def __init__(self):
        self.calls = []

    async def complete(self, messages, **kwargs):
        context = dynamic(messages)
        self.calls.append(context)
        delta = {"time_advance_minutes": 0}
        if context["turn_index"] == 4:
            delta["events"] = [{"id": "confirmed", "summary": "人物核对记录",
                "participant_character_ids": ["mira", "hero"], "caused_by_event_ids": ["market-dispute"],
                "importance": 2}]
        return ModelResult(content=json.dumps({"turn": NEUTRAL.model_dump(mode="json"), "state_delta": delta}),
                           model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10})


def test_accepted_occurrence_consumed_on_next_turn_both_apis(offline, monkeypatch):
    world, state = fixture()
    fake = FakePrimary()
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")
    monkeypatch.setattr(main_module, "route_player_action", route)
    sid = seed(world, state)
    snapshot = state.model_dump(mode="json")
    for revision in (5, 6):
        ep = ok(offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                "world_state": snapshot, "player_action": "核验"}))
        saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={"player_action": "核验",
                   "request_id": f"f7-e01-a-{revision}"}))
        # A port exception can be caught by StoryDirector and fall back. Prove
        # actual fake completion, not merely a recorded attempted call.
        assert ep["model"] == saved["model"] == fake.model
        snapshot = saved["world_state"]
        assert snapshot == ep["world_state"]
        assert (snapshot["day_index"], snapshot["minute_of_day"]) == (state.day_index, state.minute_of_day)
        assert snapshot["turn_index"] == revision
        assert snapshot["model_usage_total_calls"] == revision - 4
        assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
        event_record, = [e for e in snapshot["events"] if e["id"] == "turn-5-confirmed"]
        assert event_record["caused_by_event_ids"] == ["market-dispute"]
    assert [c["turn_index"] for c in fake.calls] == [4, 4, 5, 5]
    for context in fake.calls[2:]:
        child = next(e for e in context["recent_event_semantics"] if e["event_id"] == "turn-5-confirmed")
        assert child["causal_links"] == [{"source_event_id": "market-dispute", "joint_known_by_character_ids": ["mira"]}]
        assert child["known_by_character_ids"] == ["hero", "mira"]
        assert child["recorded_actor_key"] is None
    assert get_session(sid)["runtime_metadata"].total_calls == 2
