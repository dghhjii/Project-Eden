"""Actual saved U05 model boundary: retain authority, omit its private projection."""
from copy import deepcopy
import json

import pytest

from app.domain.world_review import world_digest
from app.repositories.contest_audits import read_contest_audit
from app.repositories.sessions import get_session
from app.services import decision_router, jev_simulation, story_director
from app.services.ure_contest_channels import RATE_SCALE
from app.services.ure_contest_review_binding import COMPONENT, RECORD_REF, read_contest_review_record
from test_local_npc_behavior import offline
from test_ure_contest_api_integration import (
    client, reviewed_session, options, accepted_stage, db_snapshot, clock, RULE, LABEL,
)
from test_ure_contest_prompt_privacy import CapturingPrimary, history_rows
from test_world_review_lifecycle import ok


def objects(value):
    """Traverse actual JSON objects, including lists, without banning generic keys."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)


def assert_no_private_fragments(value, fragments):
    # Each shape comes from a nonempty actual archived U05 object. A complete
    # step/effect/rate/write must not travel even if detached from its envelope
    # or placed inside a public object with extra fields.
    for obj in objects(value):
        for fragment in fragments:
            assert not fragment.keys() <= obj.keys(), "private U05 record shape in model input"


def test_reviewed_binding_and_private_audit_fragments_stay_out_of_actual_primary_input(client, monkeypatch):
    sid, initial, config, compiler = reviewed_session(client, monkeypatch, group=True)
    saved = get_session(sid)
    world = saved["world"]
    receipt = saved["world_review"]
    binding = read_contest_review_record(world)
    assert binding is not None and binding.plan.deployment is not None
    reserved_ref = RECORD_REF.model_dump(mode="json")
    original_world = world.model_dump(mode="json")
    entity, = [e for e in original_world["world_bible"]["entities"] if e["ref"] == reserved_ref]
    assert entity["components"][COMPONENT]["data"] == binding.model_dump(mode="json")
    assert receipt.history[-1].world_sha256 == world_digest(world)
    assert binding.source_revision == receipt.history[-1].source_sha256

    stage, audit = accepted_stage(
        client, sid, config, options(client, sid, group=True), "boundary-stage",
        initial["world_state"], minutes=2, outcome="ongoing",
        progress=(111, 111), carry=(RATE_SCALE // 10, RATE_SCALE // 10))
    before_rows = history_rows(sid)
    assert len(before_rows) == 1
    archived = json.loads(before_rows[0]["contest_audit_json"])
    body = archived["body"]
    assert body["review"]["source_digest"] == binding.source_revision
    assert body["world_digest"] == world_digest(world)
    assert archived["digest"] == audit.digest
    assert body["result"]["commitment"] == audit.commitment
    candidate = body["result"]["candidate"]
    assert candidate["result"]["steps"] and candidate["rates"] and candidate["writes"]
    first_step = candidate["result"]["steps"][0]
    assert first_step["actor_effects"] and first_step["target_effects"]
    # Real private objects, not a fabricated archive or a blacklist of numbers.
    fragments = [
        body["review"], body["binding"], body["snapshot"],
        candidate, candidate["identity"], candidate["result"], first_step,
        first_step["actor_effects"][0], first_step["target_effects"][0],
        candidate["rates"][0], candidate["writes"][0],
    ]
    assert all(isinstance(fragment, dict) and fragment for fragment in fragments)
    for fragment in fragments:
        # Negative control: detached authentic fragments would fail the exact
        # same checker even without any blocked digest or audit wrapper key.
        with pytest.raises(AssertionError, match="private U05 record shape"):
            assert_no_private_fragments({"nested": [fragment]}, fragments)

    before = db_snapshot()
    monkeypatch.setattr(decision_router, "JevClient", jev_simulation.JevClient)
    primary = CapturingPrimary("fake-privacy-boundary-primary", {"time_advance_minutes": 1})
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: primary)
    action = "我想记录刚才工坊的观察"
    from f10_fixture_routes import admit_fixture_story
    admit_fixture_story(monkeypatch,lambda text:text==action)
    result = ok(client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": action, "request_id": "boundary-narrative"}))
    assert result["model"] == primary.model and len(primary.calls) == 1
    final = result["world_state"]
    assert final["turn_index"] == result["turn_index"] == 2
    assert clock(final) - clock(stage) == 1
    assert final["entity_attributes"] == stage["entity_attributes"]

    messages, kwargs = primary.calls[0]
    assert len(messages) == 5
    projected = json.loads(messages[1]["content"].split("\n", 1)[1])
    dynamic = json.loads(messages[2]["content"].split("\n", 1)[1])
    retrieval = json.loads(messages[3]["content"].split("\n", 1)[1])
    user = json.loads(messages[4]["content"])
    # Exact positive projection comparison retains all unrelated entities,
    # ordinary reviewed mechanics, characters, factions, rules and provenance.
    expected = deepcopy(original_world)
    expected["world_bible"]["entities"].remove(entity)
    for rule in expected["world_bible"]["mechanics"]["actions"].values():
        rule.pop("objective_parameter_evidence", None)
    assert projected == expected
    assert projected["world_bible"]["mechanics"]["actions"][RULE]["directed_contest"]
    assert dynamic["turn_index"] == 1 and dynamic["world_time"] == stage["world_time"]
    assert dynamic["current_location_id"] == "harbor"
    assert dynamic["player_entity_attributes"] == stage["entity_attributes"]["character:lyra"]
    event, = [e for e in stage["events"] if e["id"] == audit.action_id]
    public, = [e for e in dynamic["recent_events"] if e["id"] == event["id"]]
    assert public["summary"] == event["summary"]
    assert public["known_by_character_ids"] == event["known_by_character_ids"]
    assert user["player_action"] == action and LABEL in user["recent_player_actions"]

    for message in messages:
        text = message["content"]
        for private in (COMPONENT, RECORD_REF.id, binding.source_revision,
                        audit.digest, audit.commitment,
                        audit.candidate.identity.snapshot_digest,
                        audit.candidate.identity.configuration_digest,
                        "source_revision", "source_digest"):
            assert private not in text
    for payload in (projected, dynamic, retrieval, user, kwargs):
        assert_no_private_fragments(payload, fragments)

    persisted = get_session(sid)
    assert persisted["world"].model_dump(mode="json") == original_world
    assert world_digest(persisted["world"]) == world_digest(world)
    assert persisted["world_review"] == receipt
    assert read_contest_review_record(persisted["world"]) == binding
    assert persisted["world_state"].model_dump(mode="json") == final
    after_rows = history_rows(sid)
    assert len(after_rows) == 2 and after_rows[0] == before_rows[0]
    assert all(after_rows[1][key] is None for key in
               ("contest_audit_json", "contest_audit_action_id", "contest_audit_commitment"))
    assert read_contest_audit(sid, 1) == audit
    assert read_contest_audit(sid, 2) is None
    after = db_snapshot()
    for table in ("worlds", "world_reviews", "source_documents", "source_chunks"):
        assert after[table] == before[table]
    assert len(compiler.calls) == 1
