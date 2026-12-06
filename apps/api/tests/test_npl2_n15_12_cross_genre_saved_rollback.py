"""N15-12: cross-genre Saved Turn rollback, exact retry and replay refusal.

Five mechanically distinct reviewed worlds execute the real N03/N04/N05
consumers through the N13 -> N08 path and the Saved Turn HTTP endpoint.
A SQLite commit failure must leave the saved snapshot untouched; retrying the
same request must commit the three owner receipts exactly once, and replay
must be rejected. All providers are fakes and SQLite is disposable.
"""

import json
from functools import partial

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.repositories.sessions import get_session
from app.schemas import WorldState
from app.services.completion_port import ModelResult
from app.services import external_resource_grant as grant
from app.services.director_policy import DIRECTOR_COOLDOWN_MINUTES
from app.services.mock_jev_client import MockJevClient
from app.services.turn_coordinator import coordinate_turn as coordinate_turn_impl
from app.services.story_director import direct_story_turn as direct_story_turn_impl
from app.services.social_transition import run_jev_social_simulation as social_simulation_impl
from app.services import npl_constraints_scheduling as n05
from app.services import npl_dynamic_recipe as n13
from app.services import npl_environment_task as n04
from app.services import npl_social_information as n03
from test_director_opportunities import configure_api
from test_f6_exit_matrix import NEUTRAL
from test_local_npc_behavior import offline  # noqa: F401 - pytest fixture
from test_npl2_n08_composition import _review_and_seed
from test_npl2_n14_director_recipe_http import RecipePort
from test_npl2_n15_09_ancient_world_integration import _ancient_recipe_world
from test_npl2_n15_10_remaining_genres_integration import (
    GENRE_CASES,
    _remaining_genre_recipe_world,
)
from test_ure2_u12_multi_production import options, post
from test_ure_production_saved_turn import _wire as wire_ure_turn


GENRES = ("ancient", *(case[0] for case in GENRE_CASES))


def _genre_world(genre):
    if genre == "ancient":
        world, state, _production, _meeting = _ancient_recipe_world()
    else:
        case = next(case for case in GENRE_CASES if case[0] == genre)
        world, state, _production, _meeting = _remaining_genre_recipe_world(case)

    # Bind each actual owner to the event emitted by this one real HTTP turn,
    # not to a fabricated event or a future turn ordinal from the long-chain test.
    meeting_event = (
        f"turn-{state.turn_index + 2}-npc-interaction-n15-12-meeting"
    )
    social = next(
        row for row in world.world_bible.entities
        if row.ref.kind == "npl_social_info" and row.ref.id == "n14-social"
    )
    social.components[n03.CONFIG].data["source_event_id"] = meeting_event
    environment = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n04.KIND and row.ref.id == "n14-gate"
    )
    environment.components[n04.CONFIG].data["source_event_id"] = meeting_event
    schedule = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n05.KIND and row.ref.id == "n14-schedule"
    )
    schedule.components[n05.CONFIG].data["source_event_id"] = meeting_event
    return world, state, meeting_event


def _receipt_ids(source_event):
    return {
        n03._receipt("npl_social_info:n14-social", source_event),
        n04.receipt_id("n14-gate"),
        n05.occurrence("n14-schedule"),
    }


def _session_projection(session):
    return {
        key: session[key]
        for key in ("world_state", "history", "turn_count", "runtime_metadata")
    }


@pytest.mark.parametrize("genre", GENRES, ids=GENRES)
def test_each_genre_saved_npl_chain_rolls_back_retries_once_and_rejects_replay(
    offline, monkeypatch, genre,
):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world, initial, meeting_event = _genre_world(genre)
    session_id, reviewed_world, seeded = _review_and_seed(
        offline, monkeypatch, world, initial,
    )
    assert seeded.turn_index == initial.turn_index
    assert meeting_event == (
        f"turn-{seeded.turn_index + 4}-npc-interaction-n15-12-meeting"
    )

    # Reproduce the real N15-09/N15-10 prerequisite chain. The reviewed
    # resource grant is a legal director candidate until N02 consumes it;
    # without this grant + URE production path, N13 is correctly not selected.
    client = TestClient(main_module.app, raise_server_exceptions=False)
    url = f"/api/sessions/{session_id}/turns"
    grant_payload = {
        "time_advance_minutes": 0,
        "rule_actions": [{
            "action_id": next(
                row.components["npl_resource_capability_config"].data["use_rule_id"]
                for row in world.world_bible.entities
                if row.ref.kind == "external_resource_grant" and row.ref.id == "ore"
            ),
            "summary": f"Use {genre} raw material",
        }],
    }
    grant_primary, _ = configure_api(monkeypatch, grant_payload)
    grant_reply = {
        "answers": {
            "director_opportunity": {
                "choice": "grant:ore",
                "confidence": 0.95,
            },
        },
        "usage": {"input_tokens": 20, "output_tokens": 2},
    }
    fake_jev = MockJevClient([grant_reply])
    monkeypatch.setattr(
        main_module, "coordinate_turn",
        partial(coordinate_turn_impl, director_port=fake_jev),
    )
    granted_response = client.post(url, json={
        "player_action": f"Request {genre} supply",
        "request_id": f"n15-12-{genre}-grant",
    })
    assert granted_response.status_code == 200, granted_response.text
    granted = WorldState.model_validate(granted_response.json()["world_state"])
    assert granted.turn_index == seeded.turn_index + 1
    assert grant.read_record(reviewed_world, granted, "ore") is not None
    assert len(fake_jev.calls) == 1

    production_selection = next(
        row["selection"]
        for row in options(client, session_id, reviewed_world, granted, True)
        if row["selection"]["action_id"] == next(
            row.components["npl_resource_capability_config"].data["production_rule_id"]
            for row in world.world_bible.entities
            if row.ref.kind == "external_resource_grant" and row.ref.id == "ore"
        )
    )
    wire_ure_turn(monkeypatch)
    production_response = post(
        client, session_id, reviewed_world, granted, True,
        {"structured_action": production_selection},
        f"n15-12-{genre}-production",
    )
    assert production_response.status_code == 200, production_response.text
    produced = WorldState.model_validate(production_response.json()["world_state"])
    assert produced.turn_index == seeded.turn_index + 2

    # The N02 grant may have consumed the director cooldown. Advance accepted
    # game time, as the cross-genre integration tests do, before N13 admission.
    monkeypatch.setattr(main_module, "coordinate_turn", coordinate_turn_impl)
    monkeypatch.setattr(main_module, "direct_story_turn", direct_story_turn_impl)
    monkeypatch.setattr(
        main_module, "run_jev_social_simulation", social_simulation_impl,
    )
    monkeypatch.setattr(
        main_module, "JevClient", lambda: MockJevClient(configured=False),
    )
    cooldown_minutes = DIRECTOR_COOLDOWN_MINUTES + 1
    cooldown_primary, _ = configure_api(
        monkeypatch, {"time_advance_minutes": cooldown_minutes},
    )

    async def advance_cooldown(messages, **kwargs):
        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": {"time_advance_minutes": cooldown_minutes},
            }),
            model=cooldown_primary.model,
            usage={"prompt_tokens": 10, "completion_tokens": 2},
        )

    monkeypatch.setattr(cooldown_primary, "complete", advance_cooldown)
    cooldown_response = client.post(url, json={
        "player_action": "Wait for director cooldown",
        "request_id": f"n15-12-{genre}-cooldown-clear",
    })
    assert cooldown_response.status_code == 200, cooldown_response.text
    ready = WorldState.model_validate(cooldown_response.json()["world_state"])
    ready_minute = (ready.day_index - 1) * 1440 + ready.minute_of_day
    assert ready_minute >= (
        produced.director_cooldown_until_minute
        if produced.director_cooldown_until_minute is not None else ready_minute
    )
    assert ready.turn_index == seeded.turn_index + 3

    # Now the grant is consumed, cooldown is clear, and the actual Saved Turn
    # route can admit the N13 recipe before N08 executes it.
    recipe_port = RecipePort()
    monkeypatch.setattr(main_module, "JevClient", lambda: recipe_port)
    monkeypatch.setattr(n13, "RECIPE_CACHE", n13.NplRecipeCache())
    monkeypatch.setattr(n13, "RECIPE_TELEMETRY", n13.RecipeTelemetry())

    meeting_payload = {
        "time_advance_minutes": 0,
        "npc_interactions": [{
            "id": "n15-12-meeting",
            "actor_character_id": "mira",
            "target_character_id": "hero",
            "interaction_type": "conversation",
            "location_id": "port",
            "summary": f"{genre} independently accepted meeting",
        }],
    }
    monkeypatch.setattr(
        main_module, "run_jev_social_simulation", social_simulation_impl,
    )
    primary, social_calls = configure_api(monkeypatch, meeting_payload)

    async def deliver_meeting(messages, **kwargs):
        revision = json.loads(
            messages[2]["content"].split("\n", 1)[1]
        )["turn_index"]
        delta = (
            meeting_payload
            if revision == ready.turn_index
            else {"time_advance_minutes": 0}
        )
        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": delta,
            }),
            model=primary.model,
            usage={"prompt_tokens": 20, "completion_tokens": 10},
        )

    monkeypatch.setattr(primary, "complete", deliver_meeting)

    body = {
        "player_action": f"继续推进{genre}故事",
        "request_id": f"n15-12-{genre}-exact-retry",
    }
    before = get_session(session_id)
    expected_receipts = _receipt_ids(meeting_event)
    trigger = f"n15_12_abort_{genre}"
    with get_connection() as db:
        db.execute(
            f"CREATE TRIGGER {trigger} BEFORE INSERT ON session_turns "
            "BEGIN SELECT RAISE(ABORT, 'n15-12 forced commit rollback'); END"
        )

    try:
        failed = client.post(url, json=body)
        assert failed.status_code == 500, failed.text
        after_failure = get_session(session_id)
        assert _session_projection(after_failure) == _session_projection(before)
        persisted_ids = {row.id for row in after_failure["world_state"].events}
        assert meeting_event not in persisted_ids
        assert not (expected_receipts & persisted_ids)
        assert len(recipe_port.calls) == 1
    finally:
        with get_connection() as db:
            db.execute(f"DROP TRIGGER IF EXISTS {trigger}")

    # The exact same request identity is retryable after the failed SQLite
    # transaction; the cached graph is rebound and all owner effects commit once.
    committed = client.post(url, json=body)
    assert committed.status_code == 200, committed.text
    final = WorldState.model_validate(committed.json()["world_state"])
    saved = get_session(session_id)
    assert saved["world_state"] == final
    event_ids = [row.id for row in final.events]
    assert meeting_event in event_ids
    for receipt_id in expected_receipts:
        assert event_ids.count(receipt_id) == 1
    assert len(recipe_port.calls) == 1
    assert len(n13.RECIPE_CACHE) == 1
    assert n13.RECIPE_TELEMETRY.counts()["provider_calls"] == 1
    assert n13.RECIPE_TELEMETRY.counts()["cache_hits"] == 1
    assert n04.location_available(reviewed_world, final, "port") is False
    assert n05.row_for(reviewed_world, final, "n14-schedule").status == "pending"
    assert len(social_calls) == 2  # failed candidate + exact retry

    # Replaying the committed request cannot append another turn or owner receipt.
    replay = client.post(url, json=body)
    assert replay.status_code == 409
    after_replay = get_session(session_id)
    assert _session_projection(after_replay) == _session_projection(saved)
    replayed_ids = [row.id for row in after_replay["world_state"].events]
    for receipt_id in expected_receipts:
        assert replayed_ids.count(receipt_id) == 1
