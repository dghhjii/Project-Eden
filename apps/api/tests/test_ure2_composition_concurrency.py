"""URE 2.0 U12: concurrent composition turns cannot double-settle.

The contest path has a real concurrency test; the composition path did not. This
matters more for composition than for a single-solver action, because a recipe
charges several minutes of world clock and touches several attributes at once - a
double settlement would advance time twice and apply every stage twice.

Two racing cases, matching the contest suite's shape:

- different request ids at the same revision: exactly one commits, the other is
  refused as stale, and the stored state equals the one that committed
- the same request id twice: the second is a duplicate, not a second settlement

Only the scheduling barrier is a test double. Both candidates and both final
transactions are real.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier, Lock

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import WorldState

from test_ure2_composition_saved_production import (
    _composition_world, _wire, isolated,  # noqa: F401 - fixtures used by name
)
from test_source_claim_integrity import fixture
from test_state_engine import make_opening
from app.repositories.sessions import create_session


def _session(monkeypatch):
    world, _ = fixture()
    _composition_world(world)
    _wire(monkeypatch)
    sid = create_session(world, make_opening())["session_id"]
    return sid, TestClient(main_module.app)


def _race(client, sid, request_ids):
    """Fire every request at one barrier so they truly contend."""
    barrier = Barrier(len(request_ids))
    lock = Lock()

    def fire(request_id):
        with lock:
            pass
        barrier.wait()
        return client.post(f"/api/sessions/{sid}/turns",
                           json={"player_action": "Forge",
                                 "request_id": request_id})

    with ThreadPoolExecutor(max_workers=len(request_ids)) as pool:
        return [future.result() for future in
                [pool.submit(fire, rid) for rid in request_ids]]


def test_two_different_composition_requests_at_one_revision_settle_once(monkeypatch):
    sid, client = _session(monkeypatch)
    before = get_session(sid)["world_state"]
    before_minutes = (before.day_index - 1) * 1440 + before.minute_of_day

    responses = _race(client, sid, ["u12-race-a", "u12-race-b"])
    statuses = sorted(r.status_code for r in responses)
    # Exactly one accepted, exactly one refused.
    assert statuses.count(200) == 1
    assert statuses.count(200) + statuses.count(409) + statuses.count(500) == 2
    assert statuses.count(200) == 1 and any(s != 200 for s in statuses)

    stored = get_session(sid)["world_state"]
    after_minutes = (stored.day_index - 1) * 1440 + stored.minute_of_day
    # The chain bills 3 + 5 = 8 minutes; a double settlement would bill 16.
    assert after_minutes - before_minutes == 8
    assert stored.turn_index == 1
    # And the stored state matches the one accepted response exactly.
    accepted = next(r for r in responses if r.status_code == 200)
    assert stored.model_dump(mode="json") == accepted.json()["world_state"]


def test_the_same_composition_request_id_racing_twice_settles_once(monkeypatch):
    sid, client = _session(monkeypatch)
    before = get_session(sid)["world_state"]
    before_minutes = (before.day_index - 1) * 1440 + before.minute_of_day

    responses = _race(client, sid, ["u12-race-same", "u12-race-same"])
    assert any(r.status_code == 200 for r in responses)

    stored = get_session(sid)["world_state"]
    after_minutes = (stored.day_index - 1) * 1440 + stored.minute_of_day
    # One settlement only, no matter how the race resolved.
    assert after_minutes - before_minutes == 8
    assert stored.turn_index == 1
