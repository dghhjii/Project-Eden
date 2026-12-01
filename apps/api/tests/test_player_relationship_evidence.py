"""F3-C: player relation effects must be grounded in this invocation's accepted evidence."""

import pytest

from app.schemas import (
    CharacterProfile, GameTurnRequest, NPCScheduleEntry, StateDelta, StoryTurn,
    WorldDefinition, WorldEventRecord, WorldLocation, WorldState,
)
from app.services.state_engine import (
    apply_state_delta, build_fallback_state_delta, create_initial_world_state,
)
from app.services.state_transition import StateTransitionService


def make_world():
    def at(location):
        return [NPCScheduleEntry(id="day", start_minute=0, end_minute=1440,
                                 location_id=location, activity="在场")]
    return WorldDefinition(
        id="player-relation-evidence", title="关系证据测试", tagline="测试",
        premise="一次合作。", setting="港口", protagonist_name="主角",
        protagonist_role="玩家", opening_narration="开始", opening_line="你好",
        world_bible={
            "locations": [
                WorldLocation(id="harbor", name="港口", description="港口"),
                WorldLocation(id="archive", name="档案馆", description="档案馆"),
            ],
            "characters": [
                CharacterProfile(id="hero", name="主角"),
                CharacterProfile(id="mira", name="米拉", daily_schedule=at("harbor")),
                CharacterProfile(id="worker", name="雇员", daily_schedule=at("harbor")),
                CharacterProfile(id="remote", name="远方人物", daily_schedule=at("archive")),
            ],
        },
    )


def opening():
    return StoryTurn(chapter="开场", narration="开始", speaker_name="主角",
                     speaker_role="玩家", dialogue="你好")


def relation(source=None, target="mira", score=5, *, explicit=True):
    value = {"character_id": target, "score_delta": score,
             "label": "合作", "note": "共同完成任务"}
    if explicit:
        value["source_event_id"] = source
    return value


def story(id="help", participants=("hero", "mira"), location="harbor"):
    return {"id": id, "summary": "双方协作", "location_id": location,
            "participant_character_ids": list(participants),
            "caused_by_event_ids": ["opening-scene"]}


def interaction(id="talk", actor="hero", target="mira"):
    return {"id": id, "actor_character_id": actor, "target_character_id": target,
            "location_id": "harbor", "summary": "双方协商",
            "caused_by_event_ids": ["opening-scene"]}


@pytest.mark.parametrize("source_kind", ["explicit", "legacy", "canonical", "interaction"])
def test_player_relationship_accepted_evidence_preserves_history(source_kind):
    world = make_world()
    initial = create_initial_world_state(world, opening())
    before = initial.model_dump(mode="json")
    payload = {"time_advance_minutes": 0}
    if source_kind == "interaction":
        payload["npc_interactions"] = [interaction()]
        payload["relationship_changes"] = [relation("talk")]
        accepted_id = "turn-1-npc-interaction-talk"
    else:
        payload["events"] = [story()]
        accepted_id = "turn-1-help"
        payload["relationship_changes"] = [
            relation(accepted_id if source_kind == "canonical" else "help",
                     explicit=source_kind != "legacy")
        ]
    delta = StateDelta.model_validate(payload)
    result = StateTransitionService.apply_with_outcome(world, initial, delta, 1)
    assert result.status == "accepted"
    assert result.warnings == ()
    assert initial.model_dump(mode="json") == before
    assert result.state.relationships[0].character_id == "mira"
    assert result.state.relationships[0].score == 5
    assert result.state.relationships[0].evidence_event_ids == [accepted_id]
    event = next(e for e in result.state.events if e.id == accepted_id)
    assert event.caused_by_event_ids == ["opening-scene"]
    assert {"hero", "mira"} <= set(event.participant_character_ids)
    assert any(r.kind == "player_relationship" and r.proposal_index == 0
               and r.event_id == accepted_id for r in result.receipts)
    from app.compat.legacy_relationships import build_legacy_relationship_catalog
    projected = build_legacy_relationship_catalog(world, result.state)
    assert projected.relationships[0].evidence_event_ids == [accepted_id]


@pytest.mark.parametrize("case", [
    "no_source", "blank", "missing", "historical", "future",
    "rejected", "unrelated", "witness", "remote", "self", "unknown",
    "duplicate_alias", "alias_collision", "ambiguous_legacy", "npc_only",
    "cross_kind_alias", "legacy_rule_ambiguity", "duplicate_target_record",
    "future_target_revision", "ambiguous_protagonist",
])
def test_player_relationship_rejects_unaccepted_or_ambiguous_evidence(case):
    world = make_world()
    initial = create_initial_world_state(world, opening())
    payload = {"time_advance_minutes": 0, "events": [story()],
               "relationship_changes": [relation("help")]}
    if case == "no_source":
        payload.update(events=[], relationship_changes=[relation(explicit=False)])
    elif case in {"blank", "missing", "historical", "future"}:
        key = {"blank": " ", "missing": "missing", "historical": "opening-scene",
               "future": "future-event"}[case]
        payload["relationship_changes"] = [relation(key)]
        if case == "future":
            initial.events.append(WorldEventRecord(
                id="future-event", turn_index=1, summary="外部未来事件",
                participant_character_ids=["hero", "mira"],
                known_by_character_ids=["hero", "mira"],
            ))
    elif case == "rejected":
        payload["events"] = [story(location="missing")]
    elif case in {"unrelated", "witness"}:
        payload["events"] = [story(participants=("hero", "worker"))]
        if case == "witness":
            payload["events"][0]["known_by_character_ids"] = ["hero", "mira"]
    elif case == "remote":
        payload["events"] = [story(participants=("hero", "remote"))]
        payload["relationship_changes"] = [relation("help", target="remote")]
    elif case in {"self", "unknown"}:
        payload["relationship_changes"] = [relation("help", target="hero" if case == "self" else "ghost")]
    elif case == "duplicate_alias":
        payload["events"] = [story(), story(location="missing")]
    elif case == "alias_collision":
        payload["events"] = [story(), story(id="turn-1-help", location="missing")]
        payload["relationship_changes"] = [relation("turn-1-help")]
    elif case == "ambiguous_legacy":
        payload["events"] = [story(), story(id="other", location="missing")]
        payload["relationship_changes"] = [relation(explicit=False)]
    elif case == "npc_only":
        payload.update(events=[], npc_interactions=[interaction(actor="mira", target="worker")],
                       relationship_changes=[relation("talk")])
    elif case == "cross_kind_alias":
        payload["npc_interactions"] = [interaction(id="help", actor="mira", target="worker")]
    elif case == "legacy_rule_ambiguity":
        payload["rule_actions"] = [{"action_id": "not-configured", "summary": "尝试独立行动"}]
        payload["relationship_changes"] = [relation(explicit=False)]
    elif case == "duplicate_target_record":
        from app.schemas import RelationshipRecord
        initial.relationships = [
            RelationshipRecord(character_id="mira", score=2),
            RelationshipRecord(character_id="mira", score=3),
        ]
    elif case == "future_target_revision":
        from app.schemas import RelationshipRecord
        initial.relationships = [
            RelationshipRecord(character_id="mira", score=2, last_updated_turn=1),
        ]
    else:
        world.world_bible.characters.append(CharacterProfile(id="other-hero", name="主角"))
    before = initial.model_dump(mode="json")
    result = StateTransitionService.apply_with_outcome(world, initial, StateDelta.model_validate(payload), 1)
    assert result.status == "accepted"
    assert result.state.relationships == initial.relationships
    assert result.warnings
    assert not any(r.kind == "player_relationship" for r in result.receipts)
    assert initial.model_dump(mode="json") == before


def test_player_relationship_same_source_once_per_target_and_historical_replay():
    world = make_world()
    initial = create_initial_world_state(world, opening())
    delta = StateDelta(time_advance_minutes=0,
        events=[story(participants=("hero", "mira", "worker")), story(id="second")],
        relationship_changes=[relation("help"), relation("turn-1-help", score=10),
                              relation("help", target="worker"), relation("second", score=2)])
    result = StateTransitionService.apply_with_outcome(world, initial, delta, 1)
    values = {r.character_id: r for r in result.state.relationships}
    assert values["mira"].score == 7
    assert values["worker"].score == 5
    assert values["mira"].evidence_event_ids == ["turn-1-help", "turn-1-second"]
    assert values["worker"].evidence_event_ids == ["turn-1-help"]
    assert len([r for r in result.receipts if r.kind == "player_relationship"]) == 3
    before = result.state.model_dump(mode="json")
    stale = StateDelta(time_advance_minutes=0, relationship_changes=[relation("turn-1-help")])
    later = StateTransitionService.apply_with_outcome(world, result.state, stale, 2)
    assert later.state.relationships == result.state.relationships
    assert later.warnings
    same_turn, warnings = apply_state_delta(world, result.state, StateDelta(
        time_advance_minutes=0, events=[story(id="same-turn")],
        relationship_changes=[relation("same-turn")],
    ), 1)
    assert same_turn.relationships == result.state.relationships
    assert warnings
    assert result.state.model_dump(mode="json") == before


def test_player_relationship_legacy_save_and_fallback_do_not_invent_evidence():
    world = make_world()
    old = {"schema_version": 13, "turn_index": 4,
           "relationships": [{"character_id": "mira", "score": 42,
                              "label": "旧记录", "last_updated_turn": 4}]}
    state = WorldState.model_validate(old)
    assert state.relationships[0].score == 42
    assert state.relationships[0].evidence_event_ids == []
    result = StateTransitionService.apply_with_outcome(world, state, StateDelta(time_advance_minutes=0), 5)
    assert result.state.relationships == state.relationships
    fallback = build_fallback_state_delta(GameTurnRequest(
        world=world, world_state=create_initial_world_state(world, opening()),
        history=[], player_action="帮助她",
    ))
    assert fallback.events
    assert fallback.relationship_changes == []  # No explicit distinct NPC target.


@pytest.mark.parametrize("case", [
    "accepted", "legacy", "missing", "rejected", "duplicate", "replaced", "removed",
])
def test_player_relationship_real_api_fake_model_and_saved_replay(tmp_path, monkeypatch, case):
    from fastapi.testclient import TestClient
    from app import main as main_module
    from app.repositories.sessions import create_session
    from app.schemas import StoryDirectorOutput
    from app.services import story_director, jev_simulation
    from app.services.decision_router import ActionRoute
    from app.services.llm_client import ModelResult

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "relationship.db"))
    world = make_world()
    created = create_session(world, opening())
    sid = created["session_id"]
    initial = created["world_state"]
    draft = StoryTurn(chapter="关系已经改善", narration="米拉对你的信任有所改善。",
                      speaker_name="米拉", speaker_role="伙伴", dialogue="我们成功了。")
    payload = {"events": [story()], "time_advance_minutes": 0,
               "relationship_changes": [relation("help")]}
    if case == "legacy":
        payload["relationship_changes"] = [relation(explicit=False)]
    elif case == "missing":
        payload["relationship_changes"] = [relation("missing")]
    elif case == "rejected":
        payload["events"] = [story(location="missing")]
    elif case == "duplicate":
        payload["relationship_changes"].append(relation("turn-1-help", score=10))
    output = StoryDirectorOutput.model_validate({"turn": draft.model_dump(), "state_delta": payload})
    calls = []

    class FakeClient:
        configured = True
        async def complete(self, messages, **kwargs):
            calls.append(messages)
            return ModelResult(content=output.model_dump_json(), model="mock-story",
                               usage={"prompt_tokens": 20, "completion_tokens": 10})

    class DisabledJev:
        configured = False
        async def evaluate(self, *args, **kwargs):
            raise AssertionError("No real JEV allowed")

    async def route(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="test")

    monkeypatch.setattr(story_director, "OpenAICompatibleClient", FakeClient)
    monkeypatch.setattr(jev_simulation, "JevClient", DisabledJev)
    monkeypatch.setattr(main_module, "route_player_action", route)
    if case in {"replaced", "removed"}:
        async def altered_social(_world, _prior, state, _turn, *, runtime_metadata=None, dispatcher=None):
            state = state.model_copy(deep=True)
            if case == "replaced":
                next(e for e in state.events if e.id == "turn-1-help").summary = "另一件事"
            else:
                state.events = [e for e in state.events if e.id != "turn-1-help"]
                # Mirror normal bounded event-history pruning, without undoing
                # a score already settled by the authoritative primary transition.
                state.relationships[0].evidence_event_ids = []
            return state, []
        monkeypatch.setattr(main_module, "run_jev_social_simulation", altered_social)

    client = TestClient(main_module.app)
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": initial.model_dump(mode="json"),
        "history": [], "player_action": "帮助米拉",
    })
    saved = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "帮助米拉", "request_id": "player-relationship",
    })
    assert len(calls) == 2
    for response in (ephemeral, saved):
        assert response.status_code == 200, response.text
        data = response.json()
        records = data["world_state"]["relationships"]
        if case in {"missing", "rejected"}:
            assert records == []
        else:
            assert records[0]["score"] == 5
            assert records[0]["evidence_event_ids"] == (
                [] if case == "removed" else ["turn-1-help"]
            )
        if case in {"accepted", "legacy"}:
            assert data["turn"]["chapter"] == draft.chapter
        else:
            assert data["turn"]["speaker_name"] == "旁白"
            assert "信任有所改善" not in data["turn"]["narration"]
            assert data["turn"]["choices"][0]["id"] == "observe-after-unconfirmed"
    replay = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "帮助米拉", "request_id": "player-relationship",
    })
    assert replay.status_code == 409, replay.text
    assert replay.json()["detail"]["code"] == "request_already_committed"
    assert replay.json()["detail"]["turn_index"] == 1
    assert replay.json()["detail"]["reload_required"] is True
    assert len(calls) == 2
    loaded = client.get(f"/api/sessions/{sid}").json()
    assert loaded["turn_count"] == 1
    assert loaded["world_state"] == saved.json()["world_state"]
    assert loaded["current_turn"] == saved.json()["turn"]
