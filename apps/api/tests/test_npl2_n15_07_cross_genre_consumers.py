"""N15-07: five distinct genres through real N03/N04/N05 consumers and N08-N13 HTTP wiring.

Each case varies the actual relationship target, location-effect duration,
scheduled restriction duration/due minute, and the underlying action time.
The same N11 evidence direction is selected from accepted F7 history; N12
cooldown gates the next intervention. N13 proposes a real recipe, N06 binds it,
N08 executes it atomically, and the owning N03/N04/N05 F3 handlers commit the
receipts through both Saved and Ephemeral HTTP consumers.

All providers are deterministic fakes and all persistence uses disposable
SQLite. N09/N10 process persistence and resume remain covered by the already
accepted N15-02/N15-03 evidence; this slice does not duplicate those suites.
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


# These are deliberately different executable contracts, not genre labels:
# target relationship, location lock duration, scheduled-rule duration,
# scheduled due boundary, and the underlying rule's game-time cost all vary.
GENRE_CASES = (
    ("ancient", "hero", 18, 31, 11, 5),
    ("wuxia", "worker", 24, 37, 13, 7),
    ("cultivation", "hero", 32, 43, 17, 9),
    ("modern", "worker", 40, 53, 19, 11),
    ("scifi", "hero", 48, 61, 23, 13),
)


def _absolute(state: WorldState) -> int:
    return (state.day_index - 1) * 1440 + state.minute_of_day


def _genre_case(case):
    genre, target, location_minutes, schedule_minutes, delay_minutes, action_minutes = case
    world, state, source = _case()
    world.title = f"Synthetic N15-07 {genre}"

    social = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n03.KIND and row.ref.id == "n14-social"
    )
    social.components[n03.CONFIG].data["target_id"] = target

    environment = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n04.KIND and row.ref.id == "n14-gate"
    )
    environment.components[n04.CONFIG].data.update(
        location_id="port",
        duration_minutes=location_minutes,
    )

    schedule = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n05.KIND and row.ref.id == "n14-schedule"
    )
    schedule.components[n05.CONFIG].data.update(
        rule_id="work",
        location_id="port",
        duration_minutes=schedule_minutes,
        delay_minutes=delay_minutes,
    )
    world.world_bible.mechanics["actions"]["work"]["minutes"] = action_minutes
    return world, state, source


@pytest.mark.parametrize("case", GENRE_CASES, ids=[case[0] for case in GENRE_CASES])
def test_five_genres_execute_real_n03_n04_n05_recipe_consumers_over_both_apis(
    offline, monkeypatch, case,
):
    genre, target, location_minutes, schedule_minutes, delay_minutes, action_minutes = case
    world, initial, source = _genre_case(case)
    initial_snapshot = initial.model_dump_json()

    port = RecipePort()
    monkeypatch.setattr(main_module, "JevClient", lambda: port)
    monkeypatch.setattr(n13, "RECIPE_CACHE", n13.NplRecipeCache())
    monkeypatch.setattr(n13, "RECIPE_TELEMETRY", n13.RecipeTelemetry())
    session_id = seed(world, initial)

    interaction_id = f"n15-07-{genre}"
    payload = {
        "time_advance_minutes": 0,
        "npc_interactions": [{
            "id": interaction_id,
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

    # The helper drives the actual Ephemeral and Saved HTTP turn endpoints.
    # N11 derives the same evidence-backed direction in both; N13 asks Fake JEV
    # for a recipe; N06/N08 and the three primitive owners produce real effects.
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

    # Assert the owners' actual downstream state, not only recipe/receipt shape.
    assert any(
        row.source_character_id == "mira"
        and row.target_character_id == target
        and row.familiarity == 1
        for row in final.npc_relationships
    )
    assert not n04.location_available(world, final, "port")
    scheduled = n05.row_for(world, final, "n14-schedule")
    assert scheduled is not None and scheduled.status == "pending"
    assert scheduled.due == _absolute(initial) + delay_minutes

    # The distinct contract values must survive the real consumer path.
    assert location_minutes in {
        environment.components[n04.CONFIG].data["duration_minutes"]
        for environment in world.world_bible.entities
        if environment.ref.kind == n04.KIND and environment.ref.id == "n14-gate"
    }
    assert schedule_minutes == scheduled.duration
    assert world.world_bible.mechanics["actions"]["work"]["minutes"] == action_minutes

    # N11 evidence direction, N12 intervention cooldown and N13 recipe planning
    # all participate in the same actual HTTP turn.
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

    # Cooldown blocks another intervention on the next accepted turn; the
    # previously committed N03/N04/N05 state remains intact and no JEV call is made.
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
