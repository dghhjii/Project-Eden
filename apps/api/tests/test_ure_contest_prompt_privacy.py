"""Actual saved U05 -> ordinary provider consumers, entirely offline.

The synthetic marker is a prior fake model identifier in the real usage
ledger and archived original snapshot. It is not an injected audit row or
a real credential. Archive-specific digests and structures are checked
separately; live game attributes and accepted public events remain usable.
"""
from copy import deepcopy
import json
import logging

from app.database import get_connection
from app.repositories.contest_audits import read_contest_audit
from app.services import decision_router, jev_simulation, story_director, routing_telemetry
from app.services.completion_port import ModelResult
from app.services.jev_port import JevResult, prepare_jev_batch
from app.services.ure_contest_channels import RATE_SCALE
from test_local_npc_behavior import offline
from test_f6_exit_matrix import NEUTRAL
from test_ure_contest_api_integration import (
    client, review_draft, edit_plan, options, accepted_stage, db_snapshot, clock,
    private_absent, RULE, LABEL,
)
from test_world_review_lifecycle import confirm, ok


SECRET = "SYNTHETIC_U05_ARCHIVED_TELEMETRY_SECRET_82C1"
PUBLIC_EVENT = "双方在港口确认下一次会面安排。"
CONTINUE = "我想讨论观察记录"
PRIVATE_KEYS = (
    "contest_audit_json", "contest_audit_action_id", "contest_audit_commitment",
    "contest_audits", "replay_inputs", "original_state", "before_attributes",
    "after_attributes", "identity_digest", "snapshot_digest", "configuration_digest",
)


class CapturingPrimary:
    configured = True

    def __init__(self, model, delta):
        self.model = model
        self.delta = delta
        self.calls = []

    async def complete(self, messages, **kwargs):
        self.calls.append((deepcopy(messages), deepcopy(kwargs)))
        return ModelResult(
            content=json.dumps({"turn": NEUTRAL.model_dump(mode="json"),
                                "state_delta": self.delta}),
            model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10},
        )


class CapturingJev:
    configured = True
    model = "fake-privacy-jev"

    def __init__(self, *, route):
        self.route = route
        self.calls = []

    async def evaluate(self, state, questions):
        # Same validation/normalization as the real provider transport.
        batch = prepare_jev_batch(state, questions)
        self.calls.append((deepcopy(state), deepcopy(questions), batch))
        if self.route:
            assert set(questions) == {"route"}
            assert "story" in questions["route"]["criteria"]
            answers = {"route": {"type": "choice", "choice": "story", "confidence": 1.0}}
        else:
            assert "npc_rival" in questions
            answers = {"npc_rival": {"type": "choice", "choice": "continue_routine",
                                     "confidence": 1.0}}
        return JevResult(answers=answers, model=self.model,
                         usage={"prompt_tokens": 15, "completion_tokens": 5})


def history_rows(sid):
    with get_connection() as conn:
        return [dict(row) for row in conn.execute(
            "SELECT * FROM session_turns WHERE session_id=? ORDER BY turn_index", (sid,))]


def assert_private_absent(text, audit):
    for value in (SECRET, audit.digest, audit.commitment,
                  audit.candidate.identity.snapshot_digest,
                  audit.candidate.identity.configuration_digest):
        assert value not in text, "private U05 evidence reached provider or diagnostic output"
    for key in PRIVATE_KEYS:
        assert key not in text, f"private U05 evidence field reached consumer: {key}"


def test_actual_post_contest_provider_prompts_and_logs_exclude_private_evidence(client, monkeypatch, caplog):
    # Use actual F5 compile, manual edit and confirmed save. An eligible
    # ordinary action is a control: it must not enter the bounded story
    # router's candidate set. A supporting rival triggers real social dispatch.
    draft, proposed, config, compiler = review_draft(client, monkeypatch)
    mechanics = proposed["world_bible"]["mechanics"]
    mechanics["actions"]["privacy_observe"] = {
        "label": "察看工坊", "minutes": 1, "success_percent": 100,
    }
    rival = next(c for c in proposed["world_bible"]["characters"] if c["id"] == "rival")
    rival["simulation_tier"] = "supporting"
    pending = ok(edit_plan(client, draft, proposed,
        contest_plan={"version": 1, "config": config, "deployment": None}))
    sid = ok(confirm(client, pending))["session_id"]
    url = f"/api/sessions/{sid}/turns"
    initial = ok(client.get(f"/api/sessions/{sid}"))
    assert initial["turn_count"] == 0 and len(compiler.calls) == 1

    # Offline fixture blocks network and disables social. Also disable the
    # independently imported route port until explicitly installing a fake.
    monkeypatch.setattr(decision_router, "JevClient", jev_simulation.JevClient)
    seed_provider = CapturingPrimary(SECRET, {"time_advance_minutes": 0})
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: seed_provider)
    caplog.set_level(logging.INFO)
    caplog.clear()
    from f10_fixture_routes import admit_fixture_story
    with monkeypatch.context() as seed_scope:
        admit_fixture_story(seed_scope,lambda text: text=="请谈谈工坊的情况")
        seed = ok(client.post(url, json={"player_action": "请谈谈工坊的情况",
                                       "request_id": "privacy-seed"}))
    assert seed["model"] == SECRET and len(seed_provider.calls) == 1
    prior = seed["world_state"]
    assert prior["turn_index"] == 1
    assert prior["model_usage_total_calls"] == 1
    assert prior["model_usage"][0]["model"] == SECRET
    assert read_contest_audit(sid, 1) is None

    # Actual server-issued U05 choice, no provider during its settlement.
    stage, audit = accepted_stage(client, sid, config, options(client, sid), "privacy-contest",
        prior, minutes=2, outcome="ongoing", progress=(111, 111),
        carry=(RATE_SCALE // 10, RATE_SCALE // 10))
    assert len(seed_provider.calls) == 1
    assert audit.original_turn_index == 1
    assert audit.replay_inputs.original_state.model_usage[0].model == SECRET
    first_rows = history_rows(sid)
    assert len(first_rows) == 2
    contest_row = first_rows[1]
    raw = contest_row["contest_audit_json"]
    assert SECRET in raw and audit.digest in raw
    assert contest_row["contest_audit_commitment"] == audit.commitment
    archived = json.loads(raw)
    assert archived["body"]["snapshot"]["model_usage"][0]["model"] == SECRET
    assert archived["body"]["result"]["commitment"] == audit.commitment
    event, = [e for e in stage["events"] if e["id"] == f"turn-2-rule-{RULE}"]
    assert {"lyra", "rival"} <= set(event["known_by_character_ids"])
    assert event["summary"].endswith("【URE Contest-v2；对抗仍在进行；minutes=2】")
    assert_private_absent(caplog.text, audit)

    # The real saved catalogue demonstrably has this ordinary action. Its
    # absence from the story lane cannot merely reflect a broken fixture.
    catalogue = client.get(f"/api/sessions/{sid}/action-options")
    private_absent(catalogue, audit)
    assert any(row["selection"]["action_id"] == "privacy_observe"
               for row in catalogue.json()["options"])

    # Continue with a genuinely routed ordinary conversation. JEV selects
    # the explicit bounded story lane; primary proposes a lawful public event
    # so the actual F6 social consumer builds a second JEV batch.
    router = CapturingJev(route=True)
    social = CapturingJev(route=False)
    primary = CapturingPrimary("fake-privacy-primary", {
        "time_advance_minutes": 5,
        "events": [{"id": "privacy-public", "summary": PUBLIC_EVENT,
                    "location_id": "harbor", "participant_character_ids": ["lyra", "rival"],
                    "known_by_character_ids": ["lyra", "rival"], "importance": 5}],
    })
    monkeypatch.setattr(decision_router, "JevClient", lambda: router)
    monkeypatch.setattr(jev_simulation, "JevClient", lambda: social)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: primary)
    before = db_snapshot()
    caplog.clear()
    response = client.post(url, json={"player_action": CONTINUE, "request_id": "privacy-next"})
    private_absent(response, audit)
    result = response.json()
    assert result["model"] == primary.model
    final = result["world_state"]
    assert final["turn_index"] == result["turn_index"] == 3
    assert clock(final) - clock(stage) == 5
    assert final["entity_attributes"] == stage["entity_attributes"]
    assert final["model_usage_total_calls"] == stage["model_usage_total_calls"] + 3
    assert len(router.calls) == len(primary.calls) == len(social.calls) == 1

    # Exact captured inputs, not a standalone prompt_builder test.
    route_state, route_questions, route_wire = router.calls[0]
    assert route_state["player_action"] == CONTINUE
    assert route_state["world_time"] == stage["world_time"]
    assert route_state["player_attributes"] == stage["entity_attributes"]["character:lyra"]
    assert route_state["candidate_actions"] == []
    assert json.loads(route_wire.state)["candidate_actions"] == []
    assert any(item["summary"] == event["summary"][:120] for item in route_state["player_known_events"])
    criteria = route_questions["route"]["criteria"]
    assert "story" in criteria and not any(key.startswith("local_") for key in criteria)
    assert_private_absent(route_wire.state, audit)
    assert_private_absent(json.dumps(route_wire.questions, ensure_ascii=False), audit)

    messages, kwargs = primary.calls[0]
    # The scoped story policy replaces the general director system message;
    # it is no longer a sixth message appended before the player input.
    assert [m["role"] for m in messages] == ["system", "system", "system", "system", "user"]
    assert "本轮只处理在场人物之间的对话" in messages[0]["content"]
    assert "禁止声称交易、任命、关系变化、移动或其他未结算结果已经发生" in messages[0]["content"]
    world = json.loads(messages[1]["content"].split("\n", 1)[1])
    dynamic = json.loads(messages[2]["content"].split("\n", 1)[1])
    user = json.loads(messages[-1]["content"])
    assert world["id"] == initial["world"]["id"]
    assert dynamic["turn_index"] == 2
    assert dynamic["world_time"] == stage["world_time"]
    assert dynamic["current_location_id"] == "harbor"
    assert dynamic["player_entity_attributes"] == stage["entity_attributes"]["character:lyra"]
    public, = [item for item in dynamic["recent_events"] if item["id"] == event["id"]]
    assert public["summary"] == event["summary"]
    assert public["known_by_character_ids"] == event["known_by_character_ids"]
    assert user["player_action"] == CONTINUE and LABEL in user["recent_player_actions"]
    for message in messages:
        assert_private_absent(message["content"], audit)
    assert_private_absent(json.dumps(kwargs), audit)

    social_state, social_questions, social_wire = social.calls[0]
    assert social_state["turn_index"] == 3
    assert social_state["world_time"] == final["world_time"]
    known = social_state["entities"]["npc:rival"]["known_events"]
    assert any(item["id"] == event["id"] and item["summary"] == event["summary"][:160]
               for item in known)
    assert any(item["summary"] == PUBLIC_EVENT for item in known)
    assert "npc_rival" in social_questions
    assert_private_absent(social_wire.state, audit)
    assert_private_absent(json.dumps(social_wire.questions, ensure_ascii=False), audit)

    # Observe actual logger emission, not a mocked trace publisher. Public
    # routing stages survive; all fields are bounded enum/count only.
    traces = [json.loads(record.getMessage().split(" ", 1)[1])
              for record in caplog.records
              if record.name == routing_telemetry.__name__
              and record.getMessage().startswith("runtime_route_trace ")]
    trace, = traces
    assert set(trace) == {"schema_version", "path", "events", "truncated"}
    assert trace["schema_version"] == 1 and trace["path"] == "saved"
    assert trace["truncated"] is False
    for item in trace["events"]:
        assert set(item) == {"stage", "code", "count"}
        assert type(item["count"]) is int
        assert item["stage"] in routing_telemetry._STAGES
        assert item["code"] in routing_telemetry._CODES
    observed = {(item["stage"], item["code"]) for item in trace["events"]}
    assert {("route_port", "attempted"), ("route_port", "received"),
            ("story_port", "attempted"), ("story_port", "parsed"),
            ("social_port", "attempted"), ("social_port", "received"),
            ("turn_end", "saved_committed")} <= observed
    assert_private_absent(caplog.text, audit)

    # The genuine private historical evidence is still independently replayable
    # and its entire durable row survives; ordinary continuation did not
    # manufacture another contest capture to satisfy the prompt assertions.
    after_rows = history_rows(sid)
    assert len(after_rows) == 3 and after_rows[:2] == first_rows
    assert after_rows[2]["request_id"] == "privacy-next"
    assert all(after_rows[2][key] is None for key in
               ("contest_audit_json", "contest_audit_action_id", "contest_audit_commitment"))
    assert read_contest_audit(sid, 2) == audit
    assert read_contest_audit(sid, 3) is None
    assert ok(client.get(f"/api/sessions/{sid}"))["world_state"] == final
    after = db_snapshot()
    for table in ("worlds", "world_reviews", "source_documents", "source_chunks"):
        assert after[table] == before[table]
    assert len(compiler.calls) == 1
