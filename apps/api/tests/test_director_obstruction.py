"""E04/E08 obstruction must change the actual F2/F3 selected opportunity.

Actual saved and ephemeral paths; synthetic worlds, fake primary, temp DB.
"""
from dataclasses import replace

import pytest

from app import main as main_module
from app.domain.entities import ComponentInstance, EntityDefinition, EntityRef
from app.repositories.sessions import get_session
from app.services import director_opportunities, story_director, turn_coordinator
from app.services.decision_router import ActionRoute
from app.services.director_opportunities import ranked_opportunity_candidates, select_opportunity
from app.services.narrative_consistency import newly_accepted_event_ids
from app.services.opportunity_rules import CONFIG, STATE, open_legal
from app.services.state_transition import StateTransitionService
from app.services.story_patterns import detect_story_patterns
from app.services.story_graph import build_story_graph
from test_director_opportunities import both, configure, LABEL
from test_goal_obstruction import FakePrimary, prepare as prepare_obstruction, settle
from test_f6_exit_matrix import seed
from test_local_npc_behavior import offline

MATCH = "z-support"
MATCH_LABEL = "领取协助名额"
BASE = "slot"


def prepare():
    world, state, payload = prepare_obstruction()
    state.current_location_id = "port"
    state.explored_location_ids = ["port"]
    configure(world, goal="g2", not_before=6)
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind="opportunity", id=MATCH), name="协助名额",
        components={CONFIG: ComponentInstance(type_id=CONFIG, data={
            "mode": "optional", "location_id": "port", "goal_character_id": "mira",
            "goal_id": "g1", "not_before_turn": 6, "duration_minutes": 120,
        })},
    ))
    world.world_bible.mechanics["actions"]["opportunity_" + MATCH] = {
        "label": MATCH_LABEL, "success_percent": 100, "minutes": 0,
        "success_effects": [{"role": "actor", "attribute": "credit", "op": "add", "value": 2}],
    }
    return world, state, payload


def opened_ids(snapshot):
    return [e["ref"]["id"] for e in snapshot["entity_states"]
            if e["ref"]["kind"] == "opportunity" and STATE in e["components"]]


def opening_events(snapshot):
    return [e for e in snapshot["events"]
            if e["actor_ref"] == {"kind": "system", "id": "runtime"}
            and e["source_action_id"] == e["id"]
            and e["target_refs"] and e["target_refs"][0]["kind"] == "opportunity"]


def fake_api(monkeypatch, payload):
    fake = FakePrimary(payload)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")
    monkeypatch.setattr(main_module, "route_player_action", route)
    calls = []
    actual = main_module.run_jev_social_simulation
    async def social(*args, **kwargs):
        calls.append(args[3])
        return await actual(*args, **kwargs)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    return fake, calls


@pytest.mark.parametrize("case,selected", [
    ("valid", MATCH), ("wrong_goal", BASE), ("missing", BASE),
    ("unrelated", BASE), ("stale", BASE), ("duplicate_proposal", BASE),
    ("duplicate_observation", BASE), ("forged_observation", BASE),
    ("missing_receipt", BASE), ("duplicate_receipt", BASE),
    ("pruned_graph", BASE), ("not_due", BASE), ("opt_out", BASE),
    ("all_opt_out", None),
])
def test_obstruction_changes_only_legal_selection_on_both_apis(offline, monkeypatch, case, selected):
    world, initial, payload = prepare()
    delta, genuine = settle(world, initial, payload)
    ids = newly_accepted_event_ids(initial, genuine.state)
    pattern, = detect_story_patterns(world, initial, genuine.state, delta, genuine.receipts, ids)
    assert open_legal(world, genuine.state, BASE) and open_legal(world, genuine.state, MATCH)
    if case == "wrong_goal":
        initial.tasks[0].goal_id = payload["task_updates"][0]["goal_id"] = "g2"
    elif case == "missing":
        payload["task_updates"] = []
    elif case in {"unrelated", "forged_observation"}:
        payload["events"][0]["caused_by_event_ids"] = []
    elif case == "stale":
        initial = genuine.state
    elif case == "duplicate_proposal":
        payload["npc_plan_status_updates"].append(payload["npc_plan_status_updates"][0].copy())
    elif case == "pruned_graph":
        # The source and anchor remain valid F3 evidence, but no longer fit
        # the bounded graph. Populate the actual primary delta with newer
        # unrelated, accepted occurrences, not fabricated graph nodes.
        for i in range(7):
            payload["events"].insert(0, {
                "id": f"filler-{i}", "summary": "独立记录",
                "participant_character_ids": ["hero"], "importance": 1,
            })
        trimmed_delta, trimmed = settle(world, initial, payload)
        trimmed_ids = newly_accepted_event_ids(initial, trimmed.state)
        retained, = detect_story_patterns(world, initial, trimmed.state, trimmed_delta,
                                          trimmed.receipts, trimmed_ids)
        assert retained == pattern
        nodes = {n.key for n in build_story_graph(world, trimmed.state).nodes}
        assert ("event", pattern.event_id) in nodes
        assert ("event", pattern.anchor_event_id) not in nodes
    elif case == "not_due":
        world.world_bible.entities[-1].components[CONFIG].data["not_before_turn"] = 7
    elif case in {"opt_out", "all_opt_out"}:
        world.world_bible.entities[-1].components[CONFIG].data["mode"] = "no_intervention"
        if case == "all_opt_out":
            world.world_bible.entities[-2].components[CONFIG].data["mode"] = "no_intervention"
    if case in {"duplicate_observation", "forged_observation"}:
        actual = turn_coordinator.detect_story_patterns
        def altered(*args):
            result = actual(*args)
            return result * 2 if case == "duplicate_observation" else (pattern,)
        monkeypatch.setattr(turn_coordinator, "detect_story_patterns", altered)
    if case in {"missing_receipt", "duplicate_receipt"}:
        actual_select = turn_coordinator.select_opportunity
        def altered_receipts(*args, **kwargs):
            receipts = kwargs["receipts"]
            task = tuple(r for r in receipts if r.kind == "task_update")
            kwargs["receipts"] = (tuple(r for r in receipts if r.kind != "task_update")
                                  if case == "missing_receipt" else receipts + task)
            return actual_select(*args, **kwargs)
        monkeypatch.setattr(turn_coordinator, "select_opportunity", altered_receipts)
    fake, calls = fake_api(monkeypatch, payload)
    sid = seed(world, initial)
    snapshot = initial.model_dump(mode="json")
    result = both(offline, world, snapshot, sid, "观察", "obstruction-select")
    state = result["world_state"]
    rev = initial.turn_index + 1
    assert state["turn_index"] == rev
    assert (state["day_index"], state["minute_of_day"]) == (initial.day_index, initial.minute_of_day)
    assert opened_ids(state) == ([selected] if selected else [])
    openings = opening_events(state)
    assert len(openings) == int(selected is not None)
    choices = [c for c in result["turn"]["choices"] if c["id"].startswith("director-opportunity-")]
    assert [c["id"] for c in choices] == (["director-opportunity-" + selected] if selected else [])
    assert state["npc_goals"][0]["status"] == "active"
    if case == "valid":
        assert state["npc_plans"][0]["status"] == "paused"
        assert state["tasks"][0]["status"] == "blocked" and state["tasks"][0]["progress"] == 40
    if selected:
        occurrence, = openings
        assert occurrence["id"] == f"turn-{rev}-opportunity-{selected}"
        assert occurrence["known_by_character_ids"] == ["hero"]
        assert occurrence["participant_character_ids"] == []
        assert occurrence["caused_by_event_ids"] == []
        assert occurrence["target_refs"] == [{"kind": "opportunity", "id": selected}]
        assert occurrence["summary"] == f"现在可以选择：{MATCH_LABEL if selected == MATCH else LABEL}。"
        assert choices[0]["label"] == (MATCH_LABEL if selected == MATCH else LABEL)
    assert state["entity_attributes"]["character:hero"]["credit"] == 0
    assert fake.calls == [initial.turn_index, initial.turn_index] and calls == [rev, rev]
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "观察", "request_id": "obstruction-select",
    }).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == state
    assert fake.calls == [initial.turn_index, initial.turn_index] and calls == [rev, rev]
    # The selected real slot, rather than merely the director reason, controls
    # the actual available player action and reward. A different candidate
    # cannot claim while the selected active slot exists.
    if case in {"valid", "wrong_goal"}:
        label = MATCH_LABEL if selected == MATCH else LABEL
        claimed = both(offline, world, state, sid, label, "claim-selected")
        after = claimed["world_state"]
        assert after["entity_attributes"]["character:hero"]["credit"] == (2 if selected == MATCH else 1)
        assert opened_ids(after) == [selected]
        assert len(opening_events(after)) == 1
        assert not any(c["id"].startswith("director-opportunity-") for c in claimed["turn"]["choices"])
        assert (after["day_index"], after["minute_of_day"]) == (initial.day_index, initial.minute_of_day)
        assert fake.calls == [initial.turn_index, initial.turn_index]
        assert calls == [rev, rev, rev + 1, rev + 1]


def test_obstruction_requires_exact_pattern_and_receipt_bound_graph():
    world, initial, payload = prepare()
    delta, outcome = settle(world, initial, payload)
    final = outcome.state
    ids = newly_accepted_event_ids(initial, final)
    pattern, = detect_story_patterns(world, initial, final, delta, outcome.receipts, ids)
    def choose(patterns, **kwargs):
        return select_opportunity(world, initial, final, patterns, ids,
                                  delta=kwargs.get("delta", delta),
                                  receipts=kwargs.get("receipts", outcome.receipts))
    assert choose((pattern,)).payload.opportunity_id == MATCH
    assert choose(()).payload.opportunity_id == BASE
    for wrong in (replace(pattern, goal_key=("mira", "g2")),
                  replace(pattern, plan_id="unrelated"), replace(pattern, task_id="unrelated"),
                  replace(pattern, step_id="other"), replace(pattern, actor_id="hero"),
                  replace(pattern, turn_index=5), replace(pattern, unchanged_progress=41),
                  replace(pattern, anchor_event_id="market-dispute")):
        assert choose((wrong,)).payload.opportunity_id == BASE
    assert choose((pattern, pattern)).payload.opportunity_id == BASE
    assert choose((pattern,), receipts=()).payload.opportunity_id == BASE
    assert choose((pattern,), delta=None).payload.opportunity_id == BASE
    proposal = choose((pattern,))
    invalid = proposal.model_copy(update={"target_refs": [EntityRef(kind="opportunity", id=BASE)]})
    assert StateTransitionService.apply_director_opportunity(world, final, invalid) == (final, None)
    accepted, event = StateTransitionService.apply_director_opportunity(world, final, proposal)
    assert event is not None and opened_ids(accepted.model_dump(mode="json")) == [MATCH]
    assert StateTransitionService.apply_director_opportunity(world, accepted, proposal) == (accepted, None)


@pytest.mark.parametrize("case,expected", [
    ("valid", (MATCH, BASE)), ("no_pattern", (BASE, MATCH)),
    ("not_due", (BASE,)), ("opt_out", (BASE,)),
    ("all_opt_out", ()), ("stale", ()),
    ("duplicate_definition", ()), ("over_cap", ()),
])
def test_ranked_pool_is_bounded_legal_and_snapshot_bound(case, expected):
    world, initial, payload = prepare()
    delta, outcome = settle(world, initial, payload)
    final = outcome.state
    ids = newly_accepted_event_ids(initial, final)
    patterns = detect_story_patterns(world, initial, final, delta, outcome.receipts, ids)
    if case == "no_pattern":
        patterns = ()
    elif case == "not_due":
        world.world_bible.entities[-1].components[CONFIG].data["not_before_turn"] = 7
    elif case in {"opt_out", "all_opt_out"}:
        world.world_bible.entities[-1].components[CONFIG].data["mode"] = "no_intervention"
        if case == "all_opt_out":
            world.world_bible.entities[-2].components[CONFIG].data["mode"] = "no_intervention"
    elif case == "stale":
        initial = final
    elif case == "duplicate_definition":
        world.world_bible.entities.append(world.world_bible.entities[-1].model_copy(deep=True))
    elif case == "over_cap":
        world.world_bible.entities.extend(world.world_bible.entities[-1].model_copy(deep=True) for _ in range(7))
    before = final.model_dump_json()
    kwargs = {"delta": delta, "receipts": outcome.receipts}
    pool = ranked_opportunity_candidates(world, initial, final, patterns, ids, **kwargs)
    assert tuple(p.payload.opportunity_id for p in pool) == expected
    assert select_opportunity(world, initial, final, patterns, ids, **kwargs) == (pool[0] if pool else None)
    assert final.model_dump_json() == before
    for proposal in pool:
        assert open_legal(world, final, proposal.payload.opportunity_id)
        accepted, event = StateTransitionService.apply_director_opportunity(world, final, proposal)
        assert event is not None
        assert opened_ids(accepted.model_dump(mode="json")) == [proposal.payload.opportunity_id]
        stale = final.model_copy(update={"minute_of_day": final.minute_of_day + 1}, deep=True)
        assert StateTransitionService.apply_director_opportunity(world, stale, proposal) == (stale, None)
    assert final.model_dump_json() == before


def test_actual_saved_and_ephemeral_consume_ranked_pool_once(offline, monkeypatch):
    world, initial, payload = prepare()
    observed = []
    actual = director_opportunities.ranked_opportunity_candidates

    def observe(*args, **kwargs):
        pool = actual(*args, **kwargs)
        observed.append(tuple(p.payload.opportunity_id for p in pool))
        return pool

    monkeypatch.setattr(director_opportunities, "ranked_opportunity_candidates", observe)
    fake, calls = fake_api(monkeypatch, payload)
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "观察", "ranked-pool")
    assert observed == [(MATCH, BASE), (MATCH, BASE)]
    assert opened_ids(result["world_state"]) == [MATCH]
    assert len(opening_events(result["world_state"])) == 1
    assert [c["id"] for c in result["turn"]["choices"] if c["id"].startswith("director-opportunity-")] == ["director-opportunity-" + MATCH]
    assert fake.calls == [initial.turn_index, initial.turn_index]
    assert calls == [initial.turn_index + 1, initial.turn_index + 1]
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "观察", "request_id": "ranked-pool",
    }).status_code == 409
    assert observed == [(MATCH, BASE), (MATCH, BASE)]
    assert get_session(sid)["world_state"].model_dump(mode="json") == result["world_state"]


@pytest.mark.parametrize("case,selected,attempted", [
    ("choose_base", BASE, True), ("choose_match", MATCH, True),
    ("no_intervention", None, True), ("unknown", None, True),
    ("low_confidence", None, True), ("overconfidence", None, True),
    ("bad_confidence", None, True), ("timeout", None, True),
    ("malformed", None, True), ("disabled", MATCH, False),
    ("no_candidate", None, False), ("budget_denied", None, False),
    ("social_attempt", MATCH, False),
])
def test_actual_fake_director_choice_and_shared_attempt(offline, monkeypatch, case, selected, attempted):
    from functools import partial
    from app.services import jev_simulation
    from app.services.mock_jev_client import MockJevClient
    from route_trace_assertions import capture_traces, count

    world, initial, payload = prepare()
    for prefix in ("EDEN_PRIMARY", "EDEN_JEV"):
        for suffix in ("INPUT", "OUTPUT", "CACHED_INPUT"):
            monkeypatch.setenv(prefix + "_" + suffix + "_USD_PER_MILLION", "1")
    choice = {"choose_base": "open:" + BASE, "choose_match": "open:" + MATCH,
              "unknown": "open:unknown", "low_confidence": "open:" + BASE,
              "overconfidence": "open:" + BASE, "bad_confidence": "open:" + BASE}.get(case, "no_intervention")
    response = {"answers": {"director_opportunity": {"type": "choice", "choice": choice,
                 "confidence": {"low_confidence": .2, "overconfidence": 2.0,
                                "bad_confidence": "0.99"}.get(case, .95),
                 "probabilities": {choice: .99}}},

                "usage": {"input_tokens": 24, "output_tokens": 2}}
    script = {"timeout": TimeoutError("synthetic"), "malformed": {"answers": {}}}.get(case, response)
    director = MockJevClient([script, script], configured=case != "disabled")
    if case == "no_candidate":
        for entity in world.world_bible.entities[-2:]:
            entity.components[CONFIG].data["mode"] = "no_intervention"
    if case == "budget_denied":
        monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
        monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "10")
        monkeypatch.setenv("EDEN_JEV_INPUT_USD_PER_MILLION", "")
        monkeypatch.setenv("EDEN_JEV_OUTPUT_USD_PER_MILLION", "")
    social = None
    if case == "social_attempt":
        initial.last_jev_evaluation_turn = 0
        social = MockJevClient([TimeoutError("synthetic social")] * 2)
        monkeypatch.setattr(jev_simulation, "JevClient", lambda: social)
    fake, calls = fake_api(monkeypatch, payload)
    monkeypatch.setattr(main_module, "coordinate_turn", partial(main_module.coordinate_turn, director_port=director))
    traces = capture_traces(monkeypatch)
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "观察", "fake-director")
    snapshot = result["world_state"]
    assert opened_ids(snapshot) == ([selected] if selected else [])
    assert len(opening_events(snapshot)) == int(selected is not None)
    assert [c["id"] for c in result["turn"]["choices"] if c["id"].startswith("director-opportunity-")] == (
        ["director-opportunity-" + selected] if selected else [])
    assert "无法核验新机会" not in result["turn"]["narration"]
    if selected:
        assert opening_events(snapshot)[0]["summary"] in result["turn"]["narration"]
    assert (snapshot["day_index"], snapshot["minute_of_day"]) == (initial.day_index, initial.minute_of_day)
    assert len(director.calls) == 2 * int(attempted)
    assert fake.calls == [initial.turn_index, initial.turn_index]
    assert calls == [initial.turn_index + 1, initial.turn_index + 1]
    runtime = get_session(sid)["runtime_metadata"]
    assert [entry.task_type for entry in runtime.usage_ledger] == (
        ["story_turn", "director_selection"] if attempted else
        ["story_turn", "social_simulation"] if social is not None else ["story_turn"])
    assert runtime.total_calls == len(runtime.usage_ledger) == snapshot["model_usage_total_calls"]
    if attempted:
        entry = runtime.usage_ledger[-1]
        assert entry.id == "usage-6-director_selection" and entry.provider == "jev"
        assert entry.usage_reported == (case not in {"timeout", "malformed"})
        if entry.usage_reported:
            assert entry.estimated_cost_usd == .000026
        for call in director.calls:
            assert list(call.questions) == ["director_opportunity"]
            assert set(call.questions["director_opportunity"]["criteria"]) == {
                "no_intervention", "open:" + BASE, "open:" + MATCH}
            assert "entities" not in call.state and "market-dispute" not in call.state
        assert all(count(trace, "director_port", "attempted") == 1 for trace in traces)
    if social is not None:
        assert len(social.calls) == 2
        assert all(count(trace, "social_port", "attempted") == 1 for trace in traces)
        assert all(count(trace, "director_port", "attempted") == 0 for trace in traces)
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "观察", "request_id": "fake-director",
    }).status_code == 409
    assert get_session(sid)["runtime_metadata"] == runtime
    assert len(director.calls) == 2 * int(attempted)


def test_director_attempt_consumes_shared_slot_and_rejects_stale_selection():
    import asyncio
    from app.domain.runtime import SessionRuntimeMetadata
    from app.services.mock_jev_client import MockJevClient
    from app.services.runtime_scheduler import background_jev_attempted
    from app.services.director_opportunities import select_jev_opportunity

    world, initial, payload = prepare()
    delta, outcome = settle(world, initial, payload)
    final = outcome.state
    ids = newly_accepted_event_ids(initial, final)
    pool = ranked_opportunity_candidates(world, initial, final, (), ids)
    runtime = SessionRuntimeMetadata()
    response = {"answers": {"director_opportunity": {"choice": "open:" + BASE, "confidence": .99}}}
    mock = MockJevClient([response, response])

    async def invoke():
        assert await select_jev_opportunity(world, final, pool, runtime, mock) == pool[0]
        assert background_jev_attempted(runtime, final.turn_index)
        assert await select_jev_opportunity(world, final, pool, runtime, mock) is None
        changed = final.model_copy(update={"minute_of_day": final.minute_of_day + 1}, deep=True)
        assert await select_jev_opportunity(world, changed, pool, SessionRuntimeMetadata(), mock) is None

    asyncio.run(invoke())
    assert len(mock.calls) == runtime.total_calls == 1
    assert not background_jev_attempted(runtime, final.turn_index + 1)

    # A director usage entry also blocks a fresh social dispatcher at the
    # same revision, not just another invocation of the director helper.
    from app.services.event_dispatcher import EventDispatcher
    from app.services.runtime_scheduler import RuntimeScheduler
    prior = initial.model_copy(update={"last_jev_evaluation_turn": 0}, deep=True)
    accepted = final.model_copy(update={"last_jev_evaluation_turn": 0}, deep=True)
    dispatcher = EventDispatcher(world, prior, accepted, final.turn_index,
                                 accepted_event_ids=outcome.dispatch_event_ids)
    scheduler = RuntimeScheduler(dispatcher, accepted, final.turn_index, runtime)
    assert scheduler.task is None and scheduler.reason == "duplicate_attempt"


def test_director_response_stale_during_await_is_accounted_but_not_selected():
    import asyncio
    from app.domain.runtime import SessionRuntimeMetadata
    from app.services.mock_jev_client import MockJevClient
    from app.services.director_opportunities import select_jev_opportunity

    world, initial, payload = prepare()
    delta, outcome = settle(world, initial, payload)
    final = outcome.state.model_copy(deep=True)
    pool = ranked_opportunity_candidates(world, initial, final, (), newly_accepted_event_ids(initial, final))
    runtime = SessionRuntimeMetadata()
    response = {"answers": {"director_opportunity": {"choice": "open:" + BASE, "confidence": .99}}}

    class StalePort(MockJevClient):
        async def evaluate(self, *args, **kwargs):
            result = await super().evaluate(*args, **kwargs)
            # Detached synthetic fault, not an allowed provider mutation.
            final.minute_of_day += 1
            return result

    port = StalePort([response])
    assert asyncio.run(select_jev_opportunity(world, final, pool, runtime, port)) is None
    assert len(port.calls) == runtime.total_calls == 1
    assert runtime.usage_ledger[0].task_type == "director_selection"


def test_fake_director_ledger_and_opening_rollback_restore(offline, monkeypatch):
    from functools import partial
    from fastapi.testclient import TestClient
    from app.database import create_database_backup, get_connection, restore_database_backup
    from app.services.mock_jev_client import MockJevClient

    world, initial, payload = prepare()
    fake, calls = fake_api(monkeypatch, payload)
    response = {"answers": {"director_opportunity": {"choice": "open:" + BASE, "confidence": .95}},
                "usage": {"input_tokens": 24, "output_tokens": 2}}
    port = MockJevClient([response, response])
    monkeypatch.setattr(main_module, "coordinate_turn", partial(main_module.coordinate_turn, director_port=port))
    sid = seed(world, initial)
    before = get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_director_append BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'fixture rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    request = {"player_action": "观察", "request_id": "director-rollback"}
    assert client.post(url, json=request).status_code == 500
    after = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[field] == before[field]
    assert len(port.calls) == 1
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_director_append")
    result = client.post(url, json=request)
    assert result.status_code == 200, result.text
    committed = get_session(sid)
    assert opened_ids(result.json()["world_state"]) == [BASE]
    assert [e.task_type for e in committed["runtime_metadata"].usage_ledger] == ["story_turn", "director_selection"]
    assert len(port.calls) == len(fake.calls) == len(calls) == 2
    assert client.post(url, json=request).status_code == 409
    assert len(port.calls) == 2
    backup = create_database_backup()
    with get_connection() as db:
        db.execute("DELETE FROM game_sessions")
    assert restore_database_backup(backup) == 1
    restored = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert restored[field] == committed[field]
