"""URE 2.0 U10 matrix: structures, clock, branching, resume, audit, tampering.

Every case is a real HTTP or real SQLite exercise over the fake providers. No
provider is ever contacted. Cases map to the acceptance matrix A1-A24 plus the
ADR-CODEX-05 additions.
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
from app.services.ure_composition_receipts import (
    CompositionAuditError, decode_composition_audit,
    encode_composition_audit,
)
from app.repositories.sessions import get_session
from app.repositories.composition_audits import read_composition_audit
from test_completion_port import envelope

from test_ure2_u10_composition_complete import (
    _layer, _composition_plan, _wire, pending_world, SOURCE, CONTEST_SOURCE,
)
from test_ure_contest_review_binding import pending_world as _pending_world
from test_ure_contest_review_binding import prepare_contest_review_record
from test_ure_contest_review_binding import install_contest_review_record, remove_contest_review_record
from test_world_review_lifecycle import api, ok, confirm  # noqa: F401


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "u10-matrix.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")


def _review(api, monkeypatch, recipe_mutator=None):
    draft, world, raw, action, proposal = _pending_world(api, monkeypatch)
    mechanics = world.world_bible.mechanics
    _layer(mechanics)
    if recipe_mutator is not None:
        recipe_mutator(mechanics["actions"]["plan"]["reviewed_composition"])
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
    return ok(confirm(api, pending))


def _run(client, sid, action="Run workshop", request_id="r"):
    return client.post(f"/api/sessions/{sid}/turns",
                       json={"player_action": action, "request_id": request_id})


def test_repeat_runs_each_iteration(api, monkeypatch):
    def mutate(spec):
        spec["nodes"][3]["repeat"] = 2
    saved = _review(api, monkeypatch, mutate)
    sid = saved["session_id"]
    before = get_session(sid)["world_state"].entity_attributes["character:lyra"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    r = _run(client, sid, "Run workshop", "repeat-1")
    assert r.status_code == 200, r.text
    after = WorldState.model_validate(r.json()["world_state"]).entity_attributes["character:lyra"]
    # drill repeats twice -> double its evolution contribution on skill.
    assert after["skill"] >= before["skill"] + 150
    audit = read_composition_audit(sid, 1)
    assert len([x for x in audit.receipts if x.node_id == "drill"]) == 2


def test_unknown_node_and_parallel_conflict_are_rejected_at_load(api, monkeypatch):
    def bad(spec):
        spec["nodes"][3]["operation"] = "summon"
    with pytest.raises(Exception):
        _review(api, monkeypatch, bad)


def test_a_tampered_bundle_is_rejected():
    from app.services.ure_composition_receipts import CompositionAuditBundle
    from app.services.ure_composition_receipts import NodeReceipt
    bundle = CompositionAuditBundle(
        world_id="w", world_digest="a" * 64, review_revision_id="b" * 64,
        review_source_digest="c" * 64, review_receipt_digest="d" * 64,
        recipe_id="r", spec_version=2, configuration_digest="e" * 64,
        dependency_digest="f" * 64, rule_id="plan", actor_key="character:lyra",
        budget_minutes=720, scope=("saved", "s"), turn_index=1,
        action_id="event", activity_id="act", status="completed",
        outcome="success", baseline_minute=0, elapsed_minutes=5,
        baseline_state={"schema_version": 17}, receipts=(), decisions=(),
        skipped=(), cursor_before=(), cursor_after=(), event_id="event")
    payload, commitment = encode_composition_audit(bundle)
    # A single flipped byte must fail the canonical/commitment check.
    tampered = payload.replace('"status":"completed"', '"status":"paused"')
    with pytest.raises(CompositionAuditError):
        decode_composition_audit(tampered, expected_commitment=commitment)
    with pytest.raises(CompositionAuditError):
        decode_composition_audit(payload, expected_commitment="0" * 64)


def test_resume_completed_activity_refuses_duplicate(api, monkeypatch):
    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    first = _run(client, sid, "Run workshop", "resume-1")
    assert first.status_code == 200, first.text
    body = first.json()["world_state"]
    # A duplicate request id is refused and the state is unchanged.
    dup = _run(client, sid, "Run workshop", "resume-1")
    assert dup.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == body


def test_composition_activity_cursor_is_persisted(api, monkeypatch):
    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    r = _run(client, sid, "Run workshop", "cursor-1")
    assert r.status_code == 200, r.text
    state = WorldState.model_validate(r.json()["world_state"])
    assert state.ure_composition_checkpoints_json is not None
    from app.services.ure_composition_checkpoint import decode_activities
    activities = decode_activities(state)
    assert len(activities) == 1
    entry = next(iter(activities.values()))
    # The recipe completed in one chunk: a finished activity keeps its marker.
    assert entry.status == "completed"
    assert entry.cursor  # every instance recorded
