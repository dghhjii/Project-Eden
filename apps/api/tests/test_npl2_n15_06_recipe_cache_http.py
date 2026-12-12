"""N15-06: N13 verified-recipe reuse and dependency/scope invalidation over real HTTP.

The test drives the actual ephemeral and saved turn endpoints. A recipe is
cached only after N08/F3 accepts it; the next identical ephemeral request must
reuse the structure without JEV, a reviewed dependency change must invalidate
it, and a saved session must not inherit the ephemeral-scope authorization.
All worlds, primary completions, JEV results and SQLite rows are synthetic.
"""
import json

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import WorldState
from app.services import npl_constraints_scheduling as n05
from app.services import npl_dynamic_recipe as n13
from app.services import npl_environment_task as n04
from app.services import npl_social_information as n03
from app.services.completion_port import ModelResult
from test_director_opportunities import configure_api
from test_f6_exit_matrix import NEUTRAL, seed
from test_local_npc_behavior import offline  # noqa: F401 - pytest fixture
from test_npl2_n14_director_recipe_http import RecipePort, _case


def _ephemeral_turn(client, world, state):
    response = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "player_action": "我想与在场同伴谈谈近况",
        "director_style": "balanced",
    })
    assert response.status_code == 200, response.text
    return WorldState.model_validate(response.json()["world_state"])


def _assert_real_recipe_effects(world, state, source):
    ids = {event.id for event in state.events}
    expected = {
        n03._receipt("npl_social_info:n14-social", source),
        n04.receipt_id("n14-gate"),
        n05.occurrence("n14-schedule"),
    }
    assert expected <= ids
    assert state.npl_event_relations
    schedule = n05.row_for(world, state, "n14-schedule")
    assert schedule is not None and schedule.status == "pending"
    return schedule.due


def test_n13_verified_recipe_reuses_only_same_scope_and_invalidates_live_dependencies(
    offline, monkeypatch,
):
    world, initial, source = _case()
    original_snapshot = initial.model_dump_json()

    # The real primary and social adapters still run; only their provider ports
    # are deterministic fakes. The N13 recipe port is separately counted.
    payload = {
        "time_advance_minutes": 0,
        "npc_interactions": [{
            "id": "n14-meeting",
            "actor_character_id": "mira",
            "target_character_id": "hero",
            "interaction_type": "conversation",
            "location_id": "port",
            "summary": "自主交流",
        }],
    }
    primary, social_calls = configure_api(monkeypatch, payload)

    async def complete(messages, **kwargs):
        revision = json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"]
        primary.calls.append(revision)
        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": payload,
            }),
            model=primary.model,
            usage={"prompt_tokens": 20, "completion_tokens": 10},
        )

    monkeypatch.setattr(primary, "complete", complete)
    recipe_port = RecipePort()
    monkeypatch.setattr(main_module, "JevClient", lambda: recipe_port)
    monkeypatch.setattr(n13, "RECIPE_CACHE", n13.NplRecipeCache())
    monkeypatch.setattr(n13, "RECIPE_TELEMETRY", n13.RecipeTelemetry())

    # 1. First actual Ephemeral HTTP turn admits, executes and F3-accepts the
    # three-owner N13 recipe. Only now may the structure enter the cache.
    first = _ephemeral_turn(offline, world, initial)
    first_due = _assert_real_recipe_effects(world, first, source)
    assert len(recipe_port.calls) == 1
    assert len(n13.RECIPE_CACHE) == 1
    assert n13.RECIPE_TELEMETRY.counts()["provider_calls"] == 1
    assert n13.RECIPE_TELEMETRY.counts()["cache_hits"] == 0

    # 2. Identical scope, world, state and intent: actual HTTP must rebind the
    # verified structure locally. No second JEV request, but all three owning
    # consumers still execute and produce their exact accepted receipts.
    second = _ephemeral_turn(offline, world, initial)
    second_due = _assert_real_recipe_effects(world, second, source)
    assert second_due == first_due
    assert len(recipe_port.calls) == 1
    assert n13.RECIPE_TELEMETRY.counts()["provider_calls"] == 1
    assert n13.RECIPE_TELEMETRY.counts()["cache_hits"] == 1
    assert first.events == second.events
    assert first.entity_states == second.entity_states
    assert first.npc_relationships == second.npc_relationships

    # 3. Change one manually reviewed N05 parameter. The world/dependency
    # commitment changes, so the cached topology must be discarded and the
    # new capability IDs must be requested/rebound before N08 execution.
    changed_world = world.model_copy(deep=True)
    schedule_definition = next(
        entity for entity in changed_world.world_bible.entities
        if entity.ref.kind == n05.KIND and entity.ref.id == "n14-schedule"
    )
    schedule_definition.components[n05.CONFIG].data["delay_minutes"] = 25
    third = _ephemeral_turn(offline, changed_world, initial)
    third_due = _assert_real_recipe_effects(changed_world, third, source)
    assert third_due == first_due + 5
    assert len(recipe_port.calls) == 2
    assert n13.RECIPE_TELEMETRY.counts()["provider_calls"] == 2
    assert n13.RECIPE_TELEMETRY.counts()["cache_hits"] == 1

    # 4. Saved scope is a different authority binding. It must not reuse the
    # ephemeral cache entry, even with the same world, state and intent.
    session_id = seed(changed_world, initial)
    saved_response = offline.post(
        f"/api/sessions/{session_id}/turns",
        json={"player_action": "我想与在场同伴谈谈近况", "request_id": "n15-06-saved"},
    )
    assert saved_response.status_code == 200, saved_response.text
    saved = WorldState.model_validate(saved_response.json()["world_state"])
    saved_due = _assert_real_recipe_effects(changed_world, saved, source)
    assert saved_due == third_due
    assert len(recipe_port.calls) == 3
    assert n13.RECIPE_TELEMETRY.counts()["provider_calls"] == 3
    assert n13.RECIPE_TELEMETRY.counts()["cache_hits"] == 1
    assert get_session(session_id)["world_state"] == saved
    assert sum(row.task_type == "recipe_planning" for row in saved.model_usage) == 1

    # No input snapshot is mutated by the real HTTP executions.
    assert initial.model_dump_json() == original_snapshot
    assert primary.calls == [initial.turn_index] * 4
    assert len(social_calls) == 4
