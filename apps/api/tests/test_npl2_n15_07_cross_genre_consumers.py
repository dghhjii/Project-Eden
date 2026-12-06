"""N15-07: five mechanically distinct N03/N04/N05 consumer workflows via N11-N13 HTTP turns.

The cases use distinct actor targets and independently varied reviewed duration,
schedule horizon and rule timing. Every case drives both real Ephemeral and Saved
HTTP turn paths with fake providers and disposable SQLite; accepted F3 receipts
and owner projections are checked, followed by a cooldown turn.
"""
import json

import pytest

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import WorldState
from app.services import npl_constraints_scheduling as n05
from app.services import npl_dynamic_recipe as n13
from app.services import npl_environment_task as n04
from app.services import npl_social_information as n03
from app.services.completion_port import ModelResult
from app.services.director_policy import DIRECTOR_COOLDOWN_MINUTES
from test_director_opportunities import both, configure_api
from test_f6_exit_matrix import NEUTRAL, seed
from test_local_npc_behavior import offline  # noqa: F401 - register disposable SQLite fixture
from test_npl2_n14_director_recipe_http import RecipePort, _case


GENRE_CASES = (
    ("ancient", "hero", 18, 31, 11),
    ("wuxia", "worker", 24, 37, 13),
    ("cultivation", "hero", 32, 43, 17),
    ("modern", "worker", 40, 53, 19),
    ("scifi", "hero", 48, 61, 23),
)


def _absolute(state: WorldState) -> int:
    return (state.day_index - 1) * 1440 + state.minute_of_day


def _genre_case(case):
    genre, target, location_minutes, schedule_minutes, delay_minutes = case
    world, state, source = _case()
    world.title = f"Synthetic N15-07 {genre}"

    social = next(
        row for row in world.world_bible.entities
        if row.ref.kind == "npl_social_info" and row.ref.id == "n14-social"
    )
    social.components[n03.CONFIG].data["target_id"] = target

    environment = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n04.KIND and row.ref.id == "n14-gate"
    )
    environment.components[n04.CONFIG].data["duration_minutes"] = location_minutes

    schedule = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n05.KIND and row.ref.id == "n14-schedule"
    )
    schedule.components[n05.CONFIG].data.update(
        duration_minutes=schedule_minutes,
        delay_minutes=delay_minutes,
    )
    return world, state, source


@pytest.mark.parametrize("case", GENRE_CASES, ids=[case[0] for case in GENRE_CASES])
def test_five_genres_execute_real_n03_n04_n05_consumers_over_saved_and_ephemeral_http(
    offline, monkeypatch, case,
):
    genre, target, location_minutes, schedule_minutes, delay_minutes = case
    world, initial, source = _genre_case(case)
    initial_snapshot = initial.model_dump_json()
    previous_relationship = next((
        row for row in initial.npc_relationships
        if row.source_character_id == "mira" and row.target_character_id == target
    ), None)
    expected_familiarity = min(100, (previous_relationship.familiarity if previous_relationship else 0) + 1)

    port = RecipePort()
    monkeypatch.setattr(main_module, "JevClient", lambda: port)
    monkeypatch.setattr(n13, "RECIPE_CACHE", n13.NplRecipeCache())
    monkeypatch.setattr(n13, "RECIPE_TELEMETRY", n13.RecipeTelemetry())
    session_id = seed(world, initial)

    # Keep the reviewed source-event identity created by _case(); N03 requires
    # the exact accepted actor occurrence, not a synthetic substitute.
    payload = {
        "time_advance_minutes": 0,
        "npc_interactions": [{
            "id": "n14-meeting",
            "actor_character_id": "mira",
            "target_character_id": target,
            "interaction_type": "conversation",
            "location_id": "port",
            "summary": f"{genre} setting: independently chosen meeting",
        }],
    }
    primary, _ = configure_api(monkeypatch, payload)

    async def complete(messages, **kwargs):
        revision = json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"]
        primary.calls.append(revision)
        delta = payload if revision == initial.turn_index else {"time_advance_minutes": 1}
        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": delta,
            }),
            model=primary.model,
            usage={"prompt_tokens": 20, "completion_tokens": 10},
        )

    monkeypatch.setattr(primary, "complete", complete)

    result = both(
        offline, world, initial.model_dump(mode="json"), session_id,
        "观察并回应", f"n15-07-{genre}-turn",
    )
    final = WorldState.model_validate(result["world_state"])
    assert primary.calls == [initial.turn_index, initial.turn_index]

    social_receipt = n03._receipt("npl_social_info:n14-social", source)
    environment_receipt = n04.receipt_id("n14-gate")
    schedule_receipt = n05.occurrence("n14-schedule")
    event_ids = {event.id for event in final.events}
    assert {social_receipt, environment_receipt, schedule_receipt} <= event_ids

    # Verify each actual primitive owner changed its canonical downstream state.
    relationship = next(
        row for row in final.npc_relationships
        if row.source_character_id == "mira" and row.target_character_id == target
    )
    assert relationship.familiarity == expected_familiarity
    assert relationship.last_event_id == source
    assert not n04.location_available(world, final, "port")

    scheduled = n05.row_for(world, final, "n14-schedule")
    _, schedule_spec, _ = n05.config_for(world, "n14-schedule")
    _, environment_spec, _ = n04.config_for(world, "n14-gate")
    assert scheduled is not None and scheduled.status == "pending"
    assert scheduled.due == _absolute(initial) + delay_minutes
    assert schedule_spec.duration_minutes == schedule_minutes
    assert environment_spec.duration_minutes == location_minutes

    # N11's evidence-backed direction, N12 cooldown and N13 recipe planning
    # all participate in the real HTTP execution path.
    assert len(port.calls) == 2
    assert all("foreshadow:discovery:revelation" in call["intent"] for call in port.calls)
    assert final.director_last_intervention_turn == final.turn_index
    assert final.director_cooldown_until_minute == (
        _absolute(final) + DIRECTOR_COOLDOWN_MINUTES
    )
    assert len(n13.RECIPE_CACHE) == 1
    assert sum(row.task_type == "recipe_planning" for row in final.model_usage) == 1
    assert final.npl_event_relations == initial.npl_event_relations
    assert get_session(session_id)["world_state"] == final

    # The next real turn remains inside the cooldown and does not ask JEV again.
    next_result = both(
        offline, world, final.model_dump(mode="json"), session_id,
        "继续观察", f"n15-07-{genre}-cooldown",
    )
    later = WorldState.model_validate(next_result["world_state"])
    assert len(port.calls) == 2
    assert later.director_cooldown_until_minute == final.director_cooldown_until_minute
    assert n05.row_for(world, later, "n14-schedule").status == "pending"
    assert not n04.location_available(world, later, "port")
    assert get_session(session_id)["world_state"] == later
    assert initial.model_dump_json() == initial_snapshot
