"""P0-2: the SAME reviewed v2 recipe settles ALL SIX families on the stateless
``POST /api/game/turn`` handler -> coordinator -> F2 -> F3 -> pure settlement.

The supplied world is the actual F5-validated review snapshot (real manual F5
compile + edit + confirm of a genuine contest plan and a composition plan), so the
contest and composition records are genuine reviews even though nothing is
persisted to a session. No private SQLite audit, no fabricated saved tuple, and no
server anti-replay claim are introduced for the stateless path.
"""
from copy import deepcopy
import json

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.schemas import WorldDefinition, WorldState
from app.services.decision_router import ActionRoute
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.story_director import direct_story_turn
from app.services.social_transition import run_jev_social_simulation
from app.services.state_engine import create_initial_world_state
from test_completion_port import envelope
from test_state_engine import make_opening
from test_world_review_lifecycle import api, confirm, ok  # noqa: F401
from test_ure2_u10_composition_complete import (
    CONTEST_SOURCE, _composition_plan, _layer, pending_world,
)


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")


def _wire(monkeypatch):
    payload = {
        "turn": {"chapter": "x", "narration": "UNTRUSTED_ALL_DONE",
                 "speaker_name": "Lyra", "speaker_role": "Player",
                 "dialogue": "ok", "choices": []},
        "state_delta": {"time_advance_minutes": 0},
    }
    primary = MockDeepSeekClient([envelope(json.dumps(payload, ensure_ascii=False))])
    jev = MockJevClient(configured=False)

    async def route(request, *, runtime_metadata=None):
        from app.services.decision_router import route_player_action
        return await route_player_action(request, runtime_metadata=runtime_metadata,
                                         jev_client=jev)

    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "direct_story_turn",
                        lambda request, **kw: direct_story_turn(
                            request, completion_client=primary, **kw))
    monkeypatch.setattr(main_module, "run_jev_social_simulation",
                        lambda *a, **k: run_jev_social_simulation(*a, jev_client=jev, **k))


def _reviewed_all_six_world(api, monkeypatch):
    """The actual F5-validated reviewed snapshot, exactly as a stateless client holds it."""
    from app.services.ure_contest_review_binding import (
        install_contest_review_record, prepare_contest_review_record,
        remove_contest_review_record,
    )
    draft, contest_world, raw, _action, _proposal = pending_world(api, monkeypatch)
    mechanics = contest_world.world_bible.mechanics
    _layer(mechanics)
    proposed = deepcopy(draft["world"])
    proposed["world_bible"]["mechanics"] = deepcopy(mechanics)
    world = WorldDefinition.model_validate(proposed)
    install_contest_review_record(
        world, prepare_contest_review_record(world, raw, CONTEST_SOURCE))
    composition = _composition_plan(world)
    remove_contest_review_record(world)
    pending = ok(api.post(
        f"/api/worlds/review/{draft['draft_id']}/edit",
        json={"expected_revision_id": draft["revision"]["revision_id"],
              "world": proposed, "contest_plan": raw,
              "composition_plan": composition}))
    return WorldDefinition.model_validate(pending["world"])


def test_ephemeral_all_six_family_recipe_runs_via_real_http(api, monkeypatch):
    world = _reviewed_all_six_world(api, monkeypatch)
    state = create_initial_world_state(world, make_opening())
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    options = client.post("/api/game/action-options", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json")})
    assert options.status_code == 200, options.text
    selection = next(o["selection"] for o in options.json()["options"]
                     if o["label"] == "Run workshop")
    before_lyra = dict(state.entity_attributes["character:lyra"])
    before_rival = dict(state.entity_attributes["character:rival"])
    payload = {
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "structured_action": selection,
    }
    response = client.post("/api/game/turn", json=payload)
    assert response.status_code == 200, response.text
    after = WorldState.model_validate(response.json()["world_state"])
    lyra = after.entity_attributes["character:lyra"]
    rival = after.entity_attributes["character:rival"]
    # Check, Contest, Progress, Production, Allocation, Evolution all settled.
    assert lyra["ore"] == before_lyra["ore"] - 2
    assert lyra["iron"] >= 10
    assert lyra["ration"] == before_lyra["ration"] - 20
    assert rival["ration"] == before_rival["ration"] + 20
    assert lyra["skill"] == before_lyra["skill"] + 100
    assert lyra["project_progress"] > 0
    assert (lyra["contest_credits"], rival["contest_credits"]) != (
        before_lyra["contest_credits"], before_rival["contest_credits"])
    # The client snapshot carries the composition cursor and the progress
    # checkpoint locally; no server anti-replay claim and no private audit.
    assert after.ure_composition_checkpoints_json is not None
    assert after.ure_progress_checkpoints_json is not None
    from app.database import get_connection
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT COUNT(*) FROM session_turns WHERE composition_audit_json IS NOT NULL "
            "OR contest_audit_json IS NOT NULL").fetchone()[0]
    assert rows == 0

    # Same input + scope + attempt replays the identical lawful candidate.
    replay = client.post("/api/game/turn", json=payload)
    assert replay.status_code == 200, replay.text
    assert (WorldState.model_validate(replay.json()["world_state"]).model_dump(mode="json")
            == after.model_dump(mode="json"))

    # A forged selector is refused and changes nothing.
    forged = {**selection, "option_id": "0" * 64}
    refused = client.post("/api/game/turn", json={**payload, "structured_action": forged})
    assert refused.status_code == 409


def test_ephemeral_contest_alone_settles_and_rejects_a_forged_review(api, monkeypatch):
    world = _reviewed_all_six_world(api, monkeypatch)
    state = create_initial_world_state(world, make_opening())
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    options = client.post("/api/game/action-options", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json")})
    contest = next(o["selection"] for o in options.json()["options"]
                   if o["selection"]["action_id"] == "contest")
    before = dict(state.entity_attributes["character:lyra"])
    response = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "structured_action": contest})
    assert response.status_code == 200, response.text
    after = WorldState.model_validate(response.json()["world_state"])
    assert after.entity_attributes["character:lyra"]["contest_credits"] != \
        before["contest_credits"]
    # A client-forged review (changed minutes) inside the supplied world is not
    # trusted: the option pool disappears and the turn is refused.
    from app.services.ure_contest_review_binding import COMPONENT
    broken = world.model_dump(mode="json")
    entity = next(e for e in broken["world_bible"]["entities"]
                  if COMPONENT in e["components"])
    entity["components"][COMPONENT]["data"]["plan"]["config"]["minutes"] = 1
    forged_world = WorldDefinition.model_validate(broken)
    pool = client.post("/api/game/action-options", json={
        "world": forged_world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json")})
    assert pool.status_code == 200, pool.text
    assert all(o["selection"]["action_id"] != "contest"
               for o in pool.json()["options"])
    refused = client.post("/api/game/turn", json={
        "world": forged_world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "structured_action": contest})
    assert refused.status_code == 409


def test_an_ephemeral_capture_cannot_become_saved_authority(api, monkeypatch):
    from app.repositories.sessions import append_turn, get_session
    from app.schemas import GameTurnRequest
    from app.services.turn_coordinator import coordinate_turn
    from app.services.decision_router import route_player_action
    import asyncio

    draft, contest_world, raw, _a, _p = pending_world(api, monkeypatch)
    mechanics = contest_world.world_bible.mechanics
    _layer(mechanics)
    proposed = deepcopy(draft["world"])
    proposed["world_bible"]["mechanics"] = deepcopy(mechanics)
    world = WorldDefinition.model_validate(proposed)
    from app.services.ure_contest_review_binding import (
        install_contest_review_record, prepare_contest_review_record,
        remove_contest_review_record,
    )
    install_contest_review_record(
        world, prepare_contest_review_record(world, raw, CONTEST_SOURCE))
    composition = _composition_plan(world)
    remove_contest_review_record(world)
    pending = ok(api.post(
        f"/api/worlds/review/{draft['draft_id']}/edit",
        json={"expected_revision_id": draft["revision"]["revision_id"],
              "world": proposed, "contest_plan": raw,
              "composition_plan": composition}))
    confirmed = ok(confirm(api, pending))
    sid = confirmed["session_id"]
    saved = get_session(sid)
    _wire(monkeypatch)
    payload = {"turn": {"chapter": "x", "narration": "n", "speaker_name": "Lyra",
                        "speaker_role": "Player", "dialogue": "ok", "choices": []},
               "state_delta": {"time_advance_minutes": 0}}
    primary = MockDeepSeekClient([envelope(json.dumps(payload, ensure_ascii=False))])
    jev = MockJevClient(configured=False)

    async def run():
        request = GameTurnRequest(world=saved["world"],
                                  world_state=saved["world_state"],
                                  history=saved["history"],
                                  player_action="Run workshop")
        return await coordinate_turn(
            request,
            direct_story=lambda r, **kw: direct_story_turn(
                r, completion_client=primary, **kw),
            run_social=lambda *a, **k: run_jev_social_simulation(
                *a, jev_client=jev, **k),
            route_player=route_player_action,
            runtime_metadata=saved["runtime_metadata"],
            replay_scope=("ephemeral", "ephemeral"),
            world_review=saved["world_review"])

    candidate = asyncio.run(run())
    # The stateless candidate settled real effects but carries no durable audit
    # capture (the ephemeral path never creates one). The saved repository must
    # refuse to persist that state as saved authority.
    assert not candidate.composition_audits
    with pytest.raises(ValueError):
        append_turn(
            sid, "Run workshop", candidate.turn,
            saved["history"] + ["Run workshop"], candidate.world_state,
            saved["turn_count"], "eph-as-saved",
            runtime_metadata=candidate.runtime_metadata,
            expected_runtime_metadata=saved["runtime_metadata"],
            expected_database_generation=saved["database_generation"],
            composition_audits=candidate.composition_audits)
    assert get_session(sid)["turn_count"] == saved["turn_count"]
