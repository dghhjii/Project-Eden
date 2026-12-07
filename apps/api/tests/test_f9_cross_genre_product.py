"""F9: twenty consecutive real Saved Turns in each distinct reviewed genre.

Reuse the sealed N15 world contracts; exercise the F5/F8/F3 product path
rather than repeating N15's year-long detached simulation or solver tests.
All sessions are synthetic and isolated by the existing offline fixture.
"""
from fastapi.testclient import TestClient
import pytest

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import WorldDefinition, WorldState
from app.services import world_review
from app.services import npl_environment_task as n04
from app.services.actor_evidence import actor_known_events
from app.services.mock_jev_client import MockJevClient
from test_director_opportunities import configure_api
from test_local_npc_behavior import offline  # noqa: F401
from test_npl2_n15_cross_genre import CASES, _genre_world, _absolute
from test_ure2_u12_multi_production import options, post
from test_world_review_lifecycle import compile_draft, confirm, edit, install_mock, ok

ACTOR = "character:hero"
INSPECT = "f9_inspect"
ATTEMPT = "f9_attempt"
COUNTER = "f9_attempt_count"


def _reviewed_scenario(client, monkeypatch, case):
    world, spec = _genre_world(case)
    world.title = "F9 " + spec["genre"]
    world.world_bible.genre = spec["genre"]
    mechanics = world.world_bible.mechanics
    # N15 proved the one-shot resource grant. F9 starts with finite stock and
    # deliberately omits that optional mechanism to test exhaustion instead.
    world.world_bible.entities = [
        entity for entity in world.world_bible.entities
        if not (entity.ref.kind == "external_effect" and entity.ref.id == "ore")
    ]
    mechanics["attributes"][spec["raw"]]["default"] = 2 * spec["raw_amount"]
    mechanics["attributes"][COUNTER] = {
        "label": "Attempts", "kind": "integer", "default": 0,
        "minimum": 0, "maximum": 100,
    }
    mechanics["actions"][INSPECT] = {
        "label": "Inspect inventory", "success_percent": 100, "minutes": 1,
    }
    mechanics["actions"][ATTEMPT] = {
        "label": "Attempt difficult inspection", "success_percent": 0,
        "minutes": 2,
        "success_effects": [
            {"role": "actor", "attribute": COUNTER, "op": "add", "value": 10}
        ],
        "failure_effects": [
            {"role": "actor", "attribute": COUNTER, "op": "add", "value": 1}
        ],
    }
    world = WorldDefinition.model_validate(world.model_dump(mode="json"))
    compiler = install_mock(monkeypatch, world.model_dump(mode="json"))
    monkeypatch.setattr(main_module, "review_workspace", world_review.ReviewWorkspace())
    draft = ok(compile_draft(client, source=""))
    reviewed = ok(edit(client, draft, world.model_dump(mode="json")))
    sid = ok(confirm(client, reviewed))["session_id"]
    assert len(compiler.calls) == 1
    session = get_session(sid)
    assert session["turn_count"] == 0
    return sid, WorldDefinition.model_validate(session["world"]), session["world_state"], spec


def _selection(client, sid, world, state, rule):
    rows = options(client, sid, world, state, True)
    return next(row["selection"] for row in rows if row["selection"]["action_id"] == rule)


def _assert_snapshot(client, sid, state, response, revision):
    assert response["turn_index"] == revision
    assert state.turn_index == revision
    detail = ok(client.get(f"/api/sessions/{sid}"))
    assert detail["turn_count"] == revision
    assert detail["world_state"] == state.model_dump(mode="json")
    assert detail["current_turn"] == response["turn"]
    assert get_session(sid)["world_state"] == state


@pytest.mark.parametrize("case", CASES, ids=[case[0] for case in CASES])
def test_f9_twenty_saved_turns_with_exhaustion_and_restore(offline, monkeypatch, case):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    monkeypatch.setattr(main_module, "JevClient", lambda: MockJevClient(configured=False))
    sid, world, state, spec = _reviewed_scenario(offline, monkeypatch, case)
    genre = spec["genre"]
    url = f"/api/sessions/{sid}/turns"
    fake, _ = configure_api(monkeypatch, {
        "time_advance_minutes": 0,
        "npc_interactions": [{
            "id": "f9-meeting", "actor_character_id": "mira",
            "target_character_id": "hero", "interaction_type": "conversation",
            "location_id": "port", "summary": f"{genre} meeting",
        }],
    })
    # The shared FakePrimary fixture delivers its configured delta at
    # revision 4. Structured actions must use the real local rule engine.
    initial = dict(state.entity_attributes[ACTOR])
    expected = dict(initial)
    assert expected[spec["raw"]] == 2 * spec["raw_amount"]
    task_id = n04.receipt_id("production-followup")
    production_selection = None
    for revision in range(1, 21):
        before = state
        request_id = f"f9-{genre}-{revision}"
        if revision in (2, 3):
            rule = spec["production_rule"]
        elif revision in (4, 11, 16):
            rule = ATTEMPT
        elif revision in (5, 9, 15, 19):
            rule = None
        else:
            rule = INSPECT

        if rule is None:
            body = {"player_action": f"Observe the {genre} situation {revision}"}
        else:
            selection = _selection(offline, sid, world, state, rule)
            body = {"structured_action": selection}
            if revision == 3:
                production_selection = selection
        result = post(offline, sid, world, before, True, body, request_id)
        assert result.status_code == 200, result.text
        response = result.json()
        state = WorldState.model_validate(response["world_state"])
        _assert_snapshot(offline, sid, state, response, revision)

        if revision in (2, 3):
            expected[spec["raw"]] -= spec["raw_amount"]
            expected[spec["catalyst"]] -= spec["catalyst_amount"]
            expected[spec["product"]] += spec["product_amount"]
            expected[spec["byproduct"]] += spec["byproduct_amount"]
            assert _absolute(state) - _absolute(before) == spec["minutes"]
            assert any(e.id == f"turn-{revision}-rule-{rule}" for e in state.events)
        elif rule == ATTEMPT:
            expected[COUNTER] += 1
        assert state.entity_attributes[ACTOR] == expected
        assert _absolute(state) >= _absolute(before)
        assert len({e.id for e in state.events}) == len(state.events)
        assert all(e.turn_index <= revision for e in state.events)
        assert len({t.id for t in state.tasks}) == len(state.tasks)
        if revision == 2:
            task = next(t for t in state.tasks if t.id == task_id)
            assert task.status == "open"
            assert f"turn-2-rule-{rule}" in task.related_event_ids
        if revision == 3:
            assert expected[spec["raw"]] == 0
            assert not any(row["selection"]["action_id"] == spec["production_rule"]
                           for row in options(offline, sid, world, state, True))
            # A previously valid option is stale, and replay is not a new turn.
            for replay_id in (request_id, f"f9-{genre}-blocked"):
                rejected = offline.post(url, json={
                    "structured_action": production_selection, "request_id": replay_id,
                })
                assert rejected.status_code == 409
                assert get_session(sid)["world_state"] == state
        if revision == 5:
            meeting = next(e for e in state.events if e.id == "turn-5-npc-interaction-f9-meeting")
            assert {"hero", "mira"} <= set(meeting.participant_character_ids)
            assert meeting.id in {e.id for e in actor_known_events(state, "mira")}
        if revision == 10:
            # Restore the real SQLite backup in a disposable database, then
            # continue the same history instead of starting a second scenario.
            old_selection = _selection(offline, sid, world, state, INSPECT)
            backup = offline.get("/api/system/backup")
            assert backup.status_code == 200
            with TestClient(main_module.app) as restored:
                assert ok(restored.delete(f"/api/sessions/{sid}"))["deleted"]
                assert ok(restored.post("/api/system/restore", content=backup.content))["session_count"] == 1
                _assert_snapshot(restored, sid, state, response, revision)
                stale = restored.post(url, json={
                    "structured_action": old_selection, "request_id": f"f9-{genre}-old-epoch",
                })
                assert stale.status_code == 409
                assert get_session(sid)["world_state"] == state
    assert state.turn_index == 20
    assert expected[COUNTER] == 3
    assert fake.calls == [4, 8, 14, 18]
    assert expected[spec["raw"]] == 0
    assert expected[spec["product"]] == 2 * spec["product_amount"]
    assert expected[spec["byproduct"]] == 2 * spec["byproduct_amount"]
