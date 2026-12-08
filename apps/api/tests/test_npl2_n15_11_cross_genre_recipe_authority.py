"""N15-11: cross-genre N13 recipe refusal and authority-boundary matrix.

Each case uses a mechanically distinct, reviewed N15-01 world. Fake JEV
proposals must fail closed in both Saved and Ephemeral scopes; admitted
bindings must become unusable after their snapshot or reviewed dependencies
change. No live provider, persistent save, or production database is used.
"""

import asyncio

import pytest

from app.services import npl_dynamic_recipe as n13
from app.services import npl_environment_task as n04
from test_npl2_n13_dynamic_recipe import FakeJevPort, recipe_payload
from test_npl2_n15_09_ancient_world_integration import _ancient_recipe_world
from test_npl2_n15_10_remaining_genres_integration import (
    GENRE_CASES,
    _remaining_genre_recipe_world,
)


GENRES = ("ancient", *(case[0] for case in GENRE_CASES))
SCOPES = ("ephemeral", "saved")
FORGED_FAULTS = ("unknown_capability", "extra_key", "duplicate_edge")


def _genre_world(genre):
    if genre == "ancient":
        return _ancient_recipe_world()
    case = next(case for case in GENRE_CASES if case[0] == genre)
    return _remaining_genre_recipe_world(case)


def _scope(genre, scope_kind, world):
    if scope_kind == "saved":
        return ("saved", f"n15-11-{genre}-session")
    return ("ephemeral", str(world.id))


def _fault_payload(payload, fault):
    if fault == "unknown_capability":
        payload["nodes"][0]["capability_id"] = "nplc-" + "0" * 32
    elif fault == "extra_key":
        payload["nodes"][0]["write_set"] = ["character:hero.gold"]
    elif fault == "duplicate_edge":
        payload["edges"].append(list(payload["edges"][0]))
    else:
        raise AssertionError(f"unhandled fault fixture: {fault}")
    return payload


@pytest.mark.parametrize("genre", GENRES, ids=GENRES)
@pytest.mark.parametrize("scope_kind", SCOPES, ids=SCOPES)
@pytest.mark.parametrize("fault", FORGED_FAULTS, ids=FORGED_FAULTS)
def test_n15_11_each_genre_refuses_forged_recipe_without_cache_or_world_writes(
    genre, scope_kind, fault,
):
    world, state, _production, _meeting_event = _genre_world(genre)
    scope = _scope(genre, scope_kind, world)
    capabilities = n13.build_npl_recipe_capabilities(world, state)
    payload = _fault_payload(
        recipe_payload(world, state, capabilities, scope=scope), fault,
    )
    port = FakeJevPort(payload)
    cache = n13.NplRecipeCache()
    telemetry = n13.RecipeTelemetry()
    world_before = world.model_dump_json()
    state_before = state.model_dump_json()

    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, f"n15-11 {genre} forged recipe", port,
        scope=scope, cache=cache, telemetry=telemetry,
    ))

    assert not result.ok
    assert result.status == "refused"
    assert result.provider_called
    assert len(port.calls) == 1
    assert len(cache) == 0
    assert telemetry.counts()["refused"] == 1
    assert world.model_dump_json() == world_before
    assert state.model_dump_json() == state_before


@pytest.mark.parametrize("genre", GENRES, ids=GENRES)
@pytest.mark.parametrize("scope_kind", SCOPES, ids=SCOPES)
def test_n15_11_each_genre_pins_recipe_to_snapshot_and_reviewed_dependencies(
    genre, scope_kind,
):
    world, state, _production, _meeting_event = _genre_world(genre)
    scope = _scope(genre, scope_kind, world)
    capabilities = n13.build_npl_recipe_capabilities(world, state)
    port = FakeJevPort(recipe_payload(world, state, capabilities, scope=scope))
    cache = n13.NplRecipeCache()
    telemetry = n13.RecipeTelemetry()
    world_before = world.model_dump_json()
    state_before = state.model_dump_json()

    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, f"n15-11 {genre} valid recipe", port,
        scope=scope, cache=cache, telemetry=telemetry,
    ))

    assert result.ok and result.status == "admitted"
    assert result.binding is not None
    assert result.provider_called
    assert len(port.calls) == 1
    assert len(cache) == 0  # Admission alone is not N08/F3 acceptance.

    stale_snapshot = state.model_copy(deep=True)
    stale_snapshot.turn_index += 1
    with pytest.raises(ValueError, match="stale recipe snapshot"):
        n13.revalidate_npl_recipe(world, stale_snapshot, result.binding)

    changed_world = world.model_copy(deep=True)
    gate = next(
        row for row in changed_world.world_bible.entities
        if row.ref.kind == n04.KIND and row.ref.id == "n14-gate"
    )
    gate.components[n04.CONFIG].data["duration_minutes"] += 1
    with pytest.raises(ValueError, match="stale recipe dependencies"):
        n13.revalidate_npl_recipe(changed_world, state, result.binding)

    assert world.model_dump_json() == world_before
    assert state.model_dump_json() == state_before
    assert len(cache) == 0
