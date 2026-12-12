"""N08 actual owner F2/F3 settlement, not fake callback graph tests."""
from copy import deepcopy

import pytest

from test_local_npc_behavior import offline

from app.services import npl_dsl_compiler as compiler
from app.services import npl_composition_executor as n08
from app.services import npl_environment_task as n04
from app.services import npl_constraints_scheduling as n05
from app.services import opportunity_rules as op
from app.services.state_transition import migrate_world_state
from test_npl2_n06_typed_dsl import ref, effect, install
from test_npl2_n04_environment_task import rule_fixture, initial_stage, accepted_actor_event, contract as environment
from test_npl2_n05_constraints_scheduling import start
from test_npl2_n03_social_information import contract as social, interaction


def fixture(kind="sequence", *, missing=None, optional=False, live=False, activate=False):
    world, initial = rule_fixture()
    sources = (["turn-5-npc-interaction-n08-social",
                "turn-5-npc-interaction-n08-closure",
                "turn-5-npc-interaction-n08-constraint"]
               if live else ["social-source", "closure-source", "start-source"])
    social(world, "meeting-social", "relationship_change", sources[0])
    environment(world, "closure", "location_state_change", sources[1],
                location_id="port", duration_minutes=20)
    start(world, "meeting", "apply", source=sources[2])
    raw = {
        "schema_version": 2, "program_id": "mixed", "root": "root",
        "nodes": [
            ({"kind": kind, "id": "root", "children": ["a", "b", "c"]}
             if kind == "sequence" else
             {"kind": kind, "id": "root", "required": ["a", "b"] if optional else ["a", "b", "c"],
              "optional": ["c"] if optional else []}),
            effect("a", "social", "relationship_change", "npl_social_info", "meeting-social"),
            effect("b", "environment", "location_state_change", n04.KIND, "closure"),
            effect("c", "constraint", "apply", n05.KIND, "meeting"),
        ],
        "scope": [ref("character", "hero"), ref("character", "mira"), ref("character", "worker"),
                  ref("location", "port"), ref("npl_social_info", "meeting-social"),
                  ref(n04.KIND, "closure"), ref(n05.KIND, "meeting")],
        "audience": [ref("character", "hero")],
        "budget": {"effects": 3, "horizon_minutes": 60},
        "provenance": "Explicitly reviewed synthetic composition",
    }
    if activate:
        raw["execution_mode"] = "atomic_stage"
    entry = install(world, raw)
    if live:
        return world, initial, entry
    state = initial_stage(world, initial)
    for name, event in (
        ("a", interaction(state, "social-source")),
        ("b", accepted_actor_event(state, "closure-source")),
        ("c", accepted_actor_event(state, "start-source")),
    ):
        if name != missing:
            state.events.append(event)
    return world, state, entry


def execute(world, state, program_id="mixed"):
    binding = compiler.bind_reviewed_program(world, state, program_id)
    return n08.execute_reviewed_stage(world, state, binding, "hero")


@pytest.mark.parametrize("kind", ["sequence", "parallel"])
def test_three_real_owner_families_same_stage(kind):
    world, state, _ = fixture(kind)
    original = state.model_dump_json()
    result = execute(world, state)
    assert result.status == "accepted", result
    assert len(result.receipt_ids) == 3
    assert tuple(e.id for e in result.state.events[len(state.events):]) == result.receipt_ids
    assert any(r.source_character_id == "mira" and r.target_character_id == "worker"
               and r.familiarity == 1 for r in result.state.npc_relationships)
    assert not n04.location_available(world, result.state, "port")
    assert n05.row_for(world, result.state, "meeting").status == "active"
    assert not n05.rule_available(world, result.state, "work", "port")
    assert state.model_dump_json() == original
    assert result.state.turn_index == state.turn_index
    assert op.clock(result.state) == op.clock(state)
    assert migrate_world_state(world, result.state)[0] == result.state


@pytest.mark.parametrize("kind", ["sequence", "parallel"])
def test_required_late_failure_rolls_back_all_actual_effects(kind):
    world, state, _ = fixture(kind, missing="c")
    original = state.model_dump_json()
    result = execute(world, state)
    assert result.status == "blocked"
    assert result.receipt_ids == ()
    assert result.state.model_dump_json() == original
    assert state.model_dump_json() == original
    assert n04.location_available(world, state, "port")


def test_optional_missing_evidence_does_not_skip_required_effects():
    world, state, _ = fixture("parallel", missing="c", optional=True)
    result = execute(world, state)
    assert result.status == "accepted"
    assert len(result.receipt_ids) == 2
    assert not n04.location_available(world, result.state, "port")
    assert n05.rule_available(world, result.state, "work", "port")


def test_sequence_rebinds_branch_after_real_constraint():
    world, state, entry = fixture()
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"][0]["children"] = ["c", "branch"]
    raw["nodes"].append({"kind": "branch", "id": "branch", "condition": "available",
                         "then": "a", "otherwise": "b"})
    raw["conditions"] = [{"kind": "environment", "id": "available",
                          "location": ref("location", "port"), "predicate": "rule_available",
                          "rule_id": "work"}]
    assert n05.rule_available(world, state, "work", "port")
    result = execute(world, state)
    assert result.status == "accepted"
    assert len(result.receipt_ids) == 2
    assert not n04.location_available(world, result.state, "port")
    assert result.state.npc_relationships == state.npc_relationships


def test_stale_binding_and_replay_cannot_append_again():
    world, state, _ = fixture()
    binding = compiler.bind_reviewed_program(world, state, "mixed")
    result = n08.execute_reviewed_stage(world, state, binding, "hero")
    assert result.status == "accepted"
    stale = n08.execute_reviewed_stage(world, result.state, binding, "hero")
    assert stale.status == "blocked" and stale.state == result.state
    replay = execute(world, result.state)
    assert replay.status == "blocked" and replay.state == result.state


def test_nested_reviewed_child_and_digest_guard():
    world, state, entry = fixture()
    raw = entry.components[compiler.CONFIG].data
    child = compiler.bind_reviewed_program(world, state, "mixed").compiled
    parent = {"schema_version": 2, "program_id": "parent", "root": "nested",
              "nodes": [{"kind": "nested", "id": "nested", "program_id": "mixed",
                         "version": 2, "dependency_digest": child.fingerprint}],
              "scope": deepcopy(raw["scope"]), "audience": deepcopy(raw["audience"]),
              "budget": deepcopy(raw["budget"]), "provenance": "Reviewed nested invocation"}
    parent_entity = install(world, parent)
    result = execute(world, state, "parent")
    assert result.status == "accepted" and len(result.receipt_ids) == 3
    parent_entity.components[compiler.CONFIG].data["nodes"][0]["dependency_digest"] = "0" * 64
    with pytest.raises(ValueError, match="stale nested dependency"):
        compiler.bind_reviewed_program(world, state, "parent")


@pytest.mark.parametrize("kind", ["delay", "repeat"])
def test_temporal_boundary_does_not_fake_completion_or_leak_prefix(kind):
    world, state, entry = fixture()
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"][0]["children"] = ["a", "b", "temporal"]
    if kind == "delay":
        node = {"kind": "delay", "id": "temporal", "minutes": 5, "child": "c"}
    else:
        node = {"kind": "repeat", "id": "temporal", "maximum": 2,
                "interval_minutes": 5, "stop_when": "future", "child": "c"}
        raw["conditions"] = [{"kind": "game_time", "id": "future",
                              "comparison": "ge", "minute": 52560000}]
        raw["budget"]["effects"] = 4
    raw["nodes"].append(node)
    result = execute(world, state)
    assert result.status == "waiting" and result.state == state
    assert result.receipt_ids == ()
    assert result.boundary.kind == kind
    assert result.boundary.due_minute == op.clock(state) + 5
    assert result.boundary.remaining_iterations == (2 if kind == "repeat" else 0)
    assert result.boundary.trial_iterations == (1 if kind == "repeat" else 0)
    assert result.boundary.committed_iterations == 0


def test_parallel_duplicate_real_effect_rejected_instead_of_double_receipt():
    world, state, entry = fixture("parallel")
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"].append(effect("duplicate", "social", "relationship_change",
                                "npl_social_info", "meeting-social"))
    raw["nodes"][0]["required"].append("duplicate")
    raw["budget"]["effects"] = 4
    result = execute(world, state)
    assert result.status == "blocked" and result.state == state


@pytest.mark.parametrize("stop_now,expected_count", [(True, 2), (False, 3)])
def test_bounded_single_repeat_executes_at_most_once(stop_now, expected_count):
    world, state, entry = fixture()
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"][0]["children"] = ["a", "b", "repeat"]
    raw["nodes"].append({"kind": "repeat", "id": "repeat", "maximum": 1,
                         "interval_minutes": 5, "stop_when": "stop", "child": "c"})
    raw["conditions"] = [{"kind": "game_time", "id": "stop",
                          "comparison": "ge", "minute": 0 if stop_now else 52560000}]
    result = execute(world, state)
    assert result.status == "accepted"
    assert len(result.receipt_ids) == expected_count
    assert n05.rule_available(world, result.state, "work", "port") == stop_now


def test_activation_conflicts_and_legacy_preview_semantics():
    world, state, entry = fixture()
    before = compiler.bind_reviewed_program(world, state, "mixed").compiled
    assert compiler.activation_plans(world) == ()
    assert "execution_mode" not in before.normalized()
    raw = entry.components[compiler.CONFIG].data
    raw["execution_mode"] = "atomic_stage"
    plan, = compiler.activation_plans(world)
    assert plan.program.fingerprint != before.fingerprint
    assert len(plan.reserved) == 3
    other = deepcopy(raw)
    other["program_id"] = "overlapping"
    install(world, other)
    with pytest.raises(ValueError, match="share an effect owner"):
        compiler.activation_plans(world)


def _review_and_seed(offline, monkeypatch, world, initial):
    """Use the real manual review and immutable reviewed session, not an
    injected review receipt or a bypass of create_session's N06 guard."""
    from app import main as main_module
    from app.services.world_review import ReviewWorkspace
    from app.repositories.sessions import get_session, append_turn
    from test_world_review_lifecycle import install_mock, compile_draft, edit, confirm, ok
    from test_f6_exit_matrix import NEUTRAL
    monkeypatch.setattr(main_module, "review_workspace", ReviewWorkspace())
    raw = world.model_dump(mode="json")
    install_mock(monkeypatch, deepcopy(raw))
    draft = ok(compile_draft(offline))
    assert not any(compiler.CONFIG in e["components"]
                   for e in draft["world"]["world_bible"]["entities"])
    reviewed = ok(edit(offline, draft, raw))
    created = ok(confirm(offline, reviewed))
    sid = created["session_id"]
    for index in range(1, initial.turn_index + 1):
        snapshot = (initial if index == initial.turn_index else
                    get_session(sid)["world_state"].model_copy(update={"turn_index": index}))
        assert append_turn(sid, "fixture", NEUTRAL, ["fixture"] * index,
                           snapshot, index - 1) == index
    saved = get_session(sid)
    return sid, saved["world"], saved["world_state"]


def _actor_payload(missing=False, only_social=False):
    rows = [("n08-social", "worker")]
    if not only_social:
        rows.append(("n08-closure", "hero"))
        if not missing:
            rows.append(("n08-constraint", "hero"))
    return {"time_advance_minutes": 0, "npc_interactions": [
        {"id": key, "actor_character_id": "mira", "target_character_id": target,
         "interaction_type": "conversation", "location_id": "port", "summary": "自主交流"}
        for key, target in rows]}


def _actual_effects(world, state):
    return (
        any(r.source_character_id == "mira" and r.target_character_id == "worker"
            and r.familiarity == 1 for r in state.npc_relationships),
        not n04.location_available(world, state, "port"),
        not n05.rule_available(world, state, "work", "port"),
    )


@pytest.mark.parametrize("kind,active,missing,expected", [
    ("sequence", True, False, (True, True, True)),
    ("parallel", True, False, (True, True, True)),
    ("sequence", True, True, (False, False, False)),
    ("parallel", True, True, (False, False, False)),
    ("sequence", False, True, (True, True, False)),
])
def test_actual_reviewed_saved_ephemeral_composition_no_split(offline, monkeypatch,
                                                               kind, active, missing, expected):
    from app.schemas import WorldState
    from test_director_opportunities import both, configure_api
    world, initial, _ = fixture(kind, live=True, activate=active)
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    configure_api(monkeypatch, _actor_payload(missing))
    response = both(offline, world, initial.model_dump(mode="json"), sid,
                    "我想与在场同伴谈谈近况", "n08-composed")
    final = WorldState.model_validate(response["world_state"])
    evidence = {e.id for e in final.events}
    assert "turn-5-npc-interaction-n08-social" in evidence
    assert "turn-5-npc-interaction-n08-closure" in evidence
    assert ("turn-5-npc-interaction-n08-constraint" in evidence) == (not missing)
    assert _actual_effects(world, final) == expected
    assert op.clock(final) == op.clock(initial)
    assert final.turn_index == initial.turn_index + 1
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "n08-composed"}).status_code == 409


def test_actual_saved_whole_composition_sqlite_rollback_retry(offline, monkeypatch):
    from app import main as main_module
    from app.database import get_connection
    from app.repositories.sessions import get_session
    from fastapi.testclient import TestClient
    from test_director_opportunities import configure_api
    world, initial, _ = fixture("parallel", live=True, activate=True)
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    configure_api(monkeypatch, _actor_payload())
    before = get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER n08_abort BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'n08 rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    body = {"player_action": "我想与在场同伴谈谈近况", "request_id": "n08-retry"}
    try:
        assert client.post(url, json=body).status_code == 500
        after = get_session(sid)
        for key in ("world_state", "history", "turn_count", "runtime_metadata"):
            assert after[key] == before[key]
        assert _actual_effects(world, after["world_state"]) == (False, False, False)
    finally:
        with get_connection() as db:
            db.execute("DROP TRIGGER IF EXISTS n08_abort")
    reply = client.post(url, json=body)
    assert reply.status_code == 200, reply.text
    final = get_session(sid)["world_state"]
    assert _actual_effects(world, final) == (True, True, True)
    assert client.post(url, json=body).status_code == 409


@pytest.mark.parametrize("missing,temporal", [(False, False), (True, False), (False, True)])
def test_actual_v5_pair_and_actor_consequence_one_director_slot(offline, monkeypatch, missing, temporal):
    from app.schemas import WorldState
    from test_npl_narrative_program import prepare, KEY
    from test_director_opportunities import both, configure_api
    from app.services import external_resource_grant as grant
    world, initial, _ = prepare()
    social(world, "meeting-social", "relationship_change", "turn-5-npc-interaction-n08-social")
    slot, _, _ = op.config_for(world, "slot")
    raw = {"schema_version": 2, "program_id": "mixed-pair", "root": "seq",
           "nodes": [
               {"kind": "sequence", "id": "seq", "children": ["pair", "social"]},
               {"kind": "parallel", "id": "pair", "required": ["debit", "open"]},
               effect("debit", "resource", "debit", "external_effect", KEY, 5,
                      paired_opening_id="slot"),
               effect("open", "opportunity_task", "opportunity_open", "opportunity", "slot",
                      slot.components[op.CONFIG].schema_version),
               effect("social", "social", "relationship_change", "npl_social_info", "meeting-social"),
           ],
           "scope": [ref("external_effect", KEY), ref("opportunity", "slot"),
                     ref("character", "hero"), ref("character", "mira"),
                     ref("character", "worker"), ref("location", "port"),
                     ref("npl_social_info", "meeting-social")],
           "audience": [ref("character", "hero")],
           "budget": {"effects": 3, "horizon_minutes": 1},
           "provenance": "Reviewed atomic V5 pair and accepted actor consequence",
           "execution_mode": "atomic_stage"}
    if temporal:
        # The director pair really executes on a detached candidate BEFORE
        # the wait is encountered. It must not debit or open on either API.
        raw["nodes"][0]["children"] = ["pair", "wait"]
        raw["nodes"].append({"kind": "delay", "id": "wait", "minutes": 5, "child": "social"})
        raw["budget"]["horizon_minutes"] = 10
    install(world, raw)
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    configure_api(monkeypatch, {"time_advance_minutes": 0} if missing else
                  _actor_payload(only_social=True))
    reply = _both_with_observations(offline, world, initial, sid, "n08-pair")
    state = WorldState.model_validate(reply["world_state"])
    expected = not missing and not temporal
    assert op.claim_available(world, state, "slot") == expected
    assert state.entity_attributes["character:hero"]["supply"] == (1 if expected else 2)
    ids = {e.id for e in state.events}
    assert (grant.event_id(KEY, state.turn_index) in ids) == expected
    assert (op.event_id("slot", state.turn_index) in ids) == expected
    assert any(r.source_character_id == "mira" and r.target_character_id == "worker"
               and r.familiarity == 1 for r in state.npc_relationships) == expected
    assert any(c["id"] == "director-opportunity-slot" for c in reply["turn"]["choices"]) == expected
    observation, = reply["npl_composition_observations"]
    assert observation["program_id"] == "mixed-pair"
    assert observation["status"] == ("waiting" if temporal else "blocked" if missing else "accepted")
    if temporal:
        _assert_wait_observation(
            observation, world, initial, "mixed-pair", "wait", "social", "delay",
            continuation=[{
                "program_id": "mixed-pair", "fingerprint": next(
                    row.fingerprint for row in compiler.compile_world_programs(world)
                    if row.program_id == "mixed-pair"
                ),
                "node_id": "seq", "kind": "sequence", "child_id": "wait", "child_index": 1,
            }],
        )
        assert op.clock(state) == op.clock(initial)
    else:
        assert observation["boundary"] is None


def test_parallel_conflicting_optional_leg_cannot_cancel_required_group():
    world, state, entry = fixture("parallel", optional=True)
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"].append(effect("duplicate", "social", "relationship_change",
                                "npl_social_info", "meeting-social"))
    raw["nodes"][0]["optional"].append("duplicate")
    raw["budget"]["effects"] = 4
    result = execute(world, state)
    assert result.status == "accepted" and len(result.receipt_ids) == 3
    assert _actual_effects(world, result.state) == (True, True, True)


def test_fresh_rebinding_cannot_choose_other_branch_after_same_turn_receipt():
    world, state, entry = fixture()
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"] = [{"kind": "branch", "id": "root", "condition": "available",
                     "then": "c", "otherwise": "b"}] + [
        n for n in raw["nodes"] if n["id"] in {"b", "c"}]
    raw["conditions"] = [{"kind": "environment", "id": "available",
                          "location": ref("location", "port"),
                          "predicate": "rule_available", "rule_id": "work"}]
    raw["budget"]["effects"] = 1
    first = execute(world, state)
    assert first.status == "accepted" and len(first.receipt_ids) == 1
    assert n04.location_available(world, first.state, "port")
    assert not n05.rule_available(world, first.state, "work", "port")
    replay = execute(world, first.state)
    assert replay.status == "blocked" and replay.state == first.state


@pytest.mark.parametrize("kind", ["delay", "repeat"])
def test_temporal_wait_can_enter_n08_active_system_program_without_committing_prefix(kind):
    world, state, entry = fixture(activate=True)
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"][0]["children"] = ["a", "b", "temporal"]
    if kind == "delay":
        node = {"kind": "delay", "id": "temporal", "minutes": 5, "child": "c"}
    else:
        node = {"kind": "repeat", "id": "temporal", "maximum": 2,
                "interval_minutes": 5, "stop_when": "future", "child": "c"}
        raw["conditions"] = [{"kind": "game_time", "id": "future",
                              "comparison": "ge", "minute": 52560000}]
    raw["nodes"].append(node)
    raw["budget"]["effects"] = 4

    plans = compiler.activation_plans(world)
    assert len(plans) == 1
    result = n08.execute_activated(world, state, plans[0])
    assert result.status == "waiting"
    assert result.state == state
    assert result.receipt_ids == ()
    assert result.boundary.kind == kind
    assert result.boundary.due_minute == op.clock(state) + 5
    assert result.boundary.remaining_iterations == (2 if kind == "repeat" else 0)
    assert result.boundary.trial_iterations == (1 if kind == "repeat" else 0)
    assert result.boundary.committed_iterations == 0



def _install_nested_wait(world, parent_entry, *, kind="delay"):
    # World review canonicalizes RulePackage mechanics before the final N06
    # fingerprint pass. Pin nested dependencies against that same canonical
    # world, not the pre-review raw mechanics representation.
    from app.services import world_compiler
    world_compiler._normalize_world(world)
    parent_raw = parent_entry.components[compiler.CONFIG].data
    effect_budget = 2 if kind == "repeat" else 1
    child = {
        "schema_version": 2, "program_id": "nested-wait", "root": "wait",
        "nodes": [
            {"kind": kind, "id": "wait", "minutes": 5, "child": "after"}
            if kind == "delay" else
            {"kind": "repeat", "id": "wait", "maximum": 2, "interval_minutes": 5,
             "stop_when": "future", "child": "after"},
            effect("after", "social", "relationship_change", "npl_social_info", "meeting-social"),
        ],
        "conditions": ([{"kind": "game_time", "id": "future", "comparison": "ge",
                         "minute": 52560000}] if kind == "repeat" else []),
        "scope": deepcopy(parent_raw["scope"]),
        "audience": deepcopy(parent_raw["audience"]),
        "budget": {"effects": effect_budget, "horizon_minutes": 60},
        "provenance": "Explicitly reviewed nested temporal fixture",
    }
    install(world, child)
    child_compiled = next(p for p in compiler.compile_world_programs(world)
                          if p.program_id == "nested-wait")
    parent_raw["root"] = "root"
    parent_raw["nodes"] = [
        {"kind": "sequence", "id": "root", "children": ["nested"]},
        {"kind": "nested", "id": "nested", "program_id": "nested-wait",
         "version": 2, "dependency_digest": child_compiled.fingerprint},
    ]
    parent_raw["budget"]["effects"] = effect_budget
    # The review editor normalizes the world again before rebinding all N06
    # definitions. Prove that this second normalization preserves the pinned
    # child digest and the parent's exact nested dependency.
    world_compiler._normalize_world(world)
    rebound = {p.program_id: p for p in compiler.compile_world_programs(world)}
    assert rebound["nested-wait"].fingerprint == child_compiled.fingerprint
    assert rebound["mixed"].nested_dependencies == (("nested-wait", child_compiled.fingerprint),)
    return child_compiled


@pytest.mark.parametrize("kind", ["delay", "repeat"])
def test_nested_wait_boundary_identifies_active_root_and_boundary_owner(kind):
    world, state, entry = fixture(activate=True)
    child = _install_nested_wait(world, entry, kind=kind)
    plan, = compiler.activation_plans(world)
    result = n08.execute_activated(world, state, plan)
    assert result.status == "waiting" and result.state == state
    assert result.boundary.root_program_id == "mixed"
    assert result.boundary.program_id == "nested-wait"
    assert result.boundary.fingerprint == child.fingerprint
    assert result.boundary.node_id == "wait"
    assert result.boundary.remaining_iterations == (2 if kind == "repeat" else 0)


def test_wait_consumer_rejects_mutated_candidate_before_saved_or_ephemeral_commit(offline, monkeypatch):
    from app.repositories.sessions import get_session
    from test_director_opportunities import configure_api
    world, initial, entry = fixture(live=True, activate=True)
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"][0]["children"] = ["a", "b", "temporal"]
    raw["nodes"].append({"kind": "delay", "id": "temporal", "minutes": 5, "child": "c"})
    raw["budget"]["effects"] = 4
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    configure_api(monkeypatch, _actor_payload())
    original = n08.execute_activated

    def corrupt_wait(world_arg, state_arg, plan, *, director=None):
        result = original(world_arg, state_arg, plan, director=director)
        if result.status != "waiting":
            return result
        leaked = result.state.model_copy(deep=True)
        leaked.entity_attributes.setdefault("character:hero", {})["n08_wait_probe"] = 1
        return n08.CompositionResult(
            status="waiting", state=leaked, receipt_ids=result.receipt_ids,
            director_steps=result.director_steps, boundary=result.boundary,
        )

    monkeypatch.setattr(n08, "execute_activated", corrupt_wait)
    before = get_session(sid)
    ephemeral = offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": initial.model_dump(mode="json"), "player_action": "我想与在场同伴谈谈近况",
    })
    assert ephemeral.status_code == 409
    saved = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "n08-mutated-wait",
    })
    assert saved.status_code == 409
    after = get_session(sid)
    for key in ("world_state", "history", "turn_count", "runtime_metadata"):
        assert after[key] == before[key]
    assert "n08_wait_probe" not in after["world_state"].entity_attributes.get("character:hero", {})


def test_actual_nested_wait_observation_saved_ephemeral_names_root_and_owner(offline, monkeypatch):
    from test_director_opportunities import configure_api
    world, initial, entry = fixture(live=True, activate=True)
    child = _install_nested_wait(world, entry)
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    configure_api(monkeypatch, _actor_payload())
    reply = _both_with_observations(offline, world, initial, sid, "n08-nested-wait")
    observation, = reply["npl_composition_observations"]
    _assert_wait_observation(
        observation, world, initial, "mixed", "wait", "after", "delay",
        boundary_program_id="nested-wait",
        continuation=[
            {
                "program_id": "mixed",
                "fingerprint": next(
                    row.fingerprint for row in compiler.compile_world_programs(world)
                    if row.program_id == "mixed"
                ),
                "node_id": "root", "kind": "sequence", "child_id": "nested",
                "child_index": 0,
            },
            {
                "program_id": "mixed",
                "fingerprint": next(
                    row.fingerprint for row in compiler.compile_world_programs(world)
                    if row.program_id == "mixed"
                ),
                "node_id": "nested", "kind": "nested", "child_id": "nested-wait",
                "child_index": -1,
            },
        ],
    )
    assert observation["boundary"]["root_program_id"] == "mixed"
    assert observation["boundary"]["program_id"] == "nested-wait"
    assert observation["boundary"]["fingerprint"] == child.fingerprint
    from app.schemas import NplCompositionObservation
    invalid = deepcopy(observation)
    invalid["boundary"]["root_program_id"] = "different-root"
    with pytest.raises(ValueError, match="root identity"):
        NplCompositionObservation.model_validate(invalid)



def transfer_world(*, missing=False, target_kind="character"):
    """Synthetic player-owned transfer followed by two actual F3 consequences."""
    from test_npl2_n05_constraints_scheduling import contract as constraint
    world, initial = rule_fixture()
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["stock"]["unit"] = "crate"
    mechanics["actions"]["transfer"] = {
        "label": "转交物资", "requires_target": True, "distinct_target": True,
        "same_location": target_kind == "character", "minutes": 15,
        "success_effects": [{"role": "actor", "attribute": "stock",
                             "op": "transfer", "value": 3}],
    }
    mechanics["actions"]["inspect"] = {"label": "检查物资", "minutes": 5}
    initial.entity_attributes["character:hero"]["stock"] = 10
    target = "mira" if target_kind == "character" else "guild"
    initial.entity_attributes[f"{target_kind}:{target}"]["stock"] = 2
    source = f"turn-{initial.turn_index + 1}-rule-transfer"
    environment(world, "closure", "modifier_apply", source, actor="hero",
                location_id="port", rule_id="work", duration_minutes=20)
    constraint(world, "meeting", "apply", "missing-accepted-source" if missing else source,
               actor="hero", location_id="port", rule_id="inspect", duration_minutes=30)
    raw = {
        "schema_version": 2, "program_id": "transfer-composite", "root": "root",
        "nodes": [
            {"kind": "sequence", "id": "root", "children": ["transfer", "branch"]},
            {"kind": "effect", "id": "transfer", "capability": {
                "family": "resource", "operation": "transfer", "version": 1,
                "rule_id": "transfer", "target": ref(target_kind, target)}},
            {"kind": "branch", "id": "branch", "condition": "low", "then": "consequences"},
            {"kind": "parallel", "id": "consequences", "required": ["close", "limit"]},
            effect("close", "environment", "modifier_apply", n04.KIND, "closure"),
            effect("limit", "constraint", "apply", n05.KIND, "meeting"),
        ],
        "conditions": [
            {"kind": "numeric", "id": "admit", "owner": ref("character", "hero"),
             "attribute": "stock", "unit": "crate", "comparison": "ge", "value": 10},
            {"kind": "numeric", "id": "low", "owner": ref("character", "hero"),
             "attribute": "stock", "unit": "crate", "comparison": "lt", "value": 10},
        ],
        "trigger": "admit",
        "scope": [ref("character", "hero"), ref(target_kind, target), ref("location", "port"),
                  ref(n04.KIND, "closure"), ref(n05.KIND, "meeting")],
        "audience": [ref("character", "hero")],
        "budget": {"effects": 3, "horizon_minutes": 60},
        "provenance": "Reviewed transfer and finite actor-owned consequences",
        "execution_mode": "atomic_stage",
    }
    entry = install(world, raw)
    return world, initial, entry, f"{target_kind}:{target}"


def _assert_transfer_effects(world, initial, state, target):
    assert state.turn_index == initial.turn_index + 1
    assert op.clock(state) == op.clock(initial) + 15
    assert state.entity_attributes["character:hero"]["stock"] == 7
    assert state.entity_attributes[target]["stock"] == 5
    assert state.entity_attributes["character:hero"]["stock"] + state.entity_attributes[target]["stock"] == 12
    rid = f"turn-{state.turn_index}-rule-transfer"
    receipt, = [e for e in state.events if e.id == rid]
    assert receipt.event_type == "rule_action"
    assert receipt.actor_ref.storage_key == "character:hero"
    assert [r.storage_key for r in receipt.target_refs] == [target]
    for source_key, eid in ((n04.KIND, n04.receipt_id("closure")),
                            (n05.KIND, n05.occurrence("meeting", "accept"))):
        occurrence, = [e for e in state.events if e.id == eid]
        assert occurrence.caused_by_event_ids == [rid]
        assert occurrence.target_refs[0].kind == source_key
    assert not n04.rule_available(world, state, "work", "port")
    assert not n05.rule_available(world, state, "inspect", "port")


@pytest.mark.parametrize("target_kind", ["character", "faction"])
def test_actual_player_structured_transfer_composition_both_api(offline, monkeypatch, target_kind):
    from app.schemas import WorldState
    from app.repositories.sessions import get_session
    from test_structured_actions import (
        saved_options, ephemeral_options, saved_turn, ephemeral_turn, choose,
    )
    from test_f6_exit_matrix import ok
    world, initial, _, target = transfer_world(target_kind=target_kind)
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    snapshot = initial.model_dump(mode="json")
    sp = saved_options(offline, sid)
    ep = ephemeral_options(offline, world, snapshot)
    chosen = next(o for o in sp["options"] if o["selection"]["action_id"] == "transfer")
    assert "剧情组合" in chosen["label"]
    assert chosen["target"].get("character_id", chosen["target"].get("faction_id")) == target.split(":")[1]
    a = ok(saved_turn(offline, sid, choose(sp, "transfer"), "n08-player-transfer"))
    b = ok(ephemeral_turn(offline, world, snapshot, choose(ep, "transfer")))
    assert a["model"] == b["model"] == "local-rule-engine"
    assert a["world_state"] == b["world_state"]
    assert a["npl_composition_observations"] == b["npl_composition_observations"]
    observation, = a["npl_composition_observations"]
    assert observation == {"program_id": "transfer-composite", "status": "accepted", "boundary": None}
    state = WorldState.model_validate(a["world_state"])
    _assert_transfer_effects(world, initial, state, target)
    for eid in (n04.receipt_id("closure"), n05.occurrence("meeting", "accept")):
        event = next(e for e in state.events if e.id == eid)
        assert event.summary in a["turn"]["narration"]
        assert event.summary in b["turn"]["narration"]
    assert get_session(sid)["world_state"] == state
    assert state.model_usage_total_calls == 0
    assert saved_turn(offline, sid, choose(sp, "transfer"), "n08-player-transfer").status_code == 409
    assert saved_turn(offline, sid, choose(sp, "transfer"), "n08-player-stale").status_code == 409
    assert not any(o["selection"]["action_id"] == "transfer" for o in saved_options(offline, sid)["options"])


def test_player_transfer_late_required_failure_no_partial_turn(offline, monkeypatch):
    from app.repositories.sessions import get_session
    from test_structured_actions import saved_options, ephemeral_options, saved_turn, ephemeral_turn, choose
    world, initial, _, target = transfer_world(missing=True)
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    before = get_session(sid)
    snapshot = initial.model_dump(mode="json")
    sp = choose(saved_options(offline, sid), "transfer")
    ep = choose(ephemeral_options(offline, world, snapshot), "transfer")
    assert saved_turn(offline, sid, sp, "n08-required-failure").status_code == 409
    assert ephemeral_turn(offline, world, snapshot, ep).status_code == 409
    after = get_session(sid)
    for key in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[key] == before[key]
    assert after["world_state"].entity_attributes[target]["stock"] == 2
    assert n04.rule_available(world, after["world_state"], "work", "port")


def test_player_transfer_not_authorized_by_model_or_forged_selection(offline, monkeypatch):
    from app.repositories.sessions import get_session
    from test_director_opportunities import configure_api
    from test_structured_actions import saved_options, saved_turn, choose
    world, initial, _, target = transfer_world()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    before = get_session(sid)
    selection = choose(saved_options(offline, sid), "transfer")
    forged = {**selection, "option_id": "0" * 64}
    assert saved_turn(offline, sid, forged, "n08-forged").status_code == 409
    configure_api(monkeypatch, {"time_advance_minutes": 0, "rule_actions": [
        {"action_id": "transfer", "summary": "转交物资", "target_entity_id": target}]})
    result = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "n08-model-transfer"})
    assert result.status_code == 409
    after = get_session(sid)
    for key in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[key] == before[key]


def test_player_transfer_cannot_be_automatic_or_parallel_time_leg():
    world, initial, entry, _ = transfer_world()
    plan, = compiler.activation_plans(world)
    assert plan.player_rule == "transfer" and plan.player_target == "character:mira"
    result = n08.execute_activated(world, initial, plan)
    assert result.status == "blocked" and result.state == initial
    assert n08.execute_reviewed_stage(world, initial,
        compiler.bind_reviewed_program(world, initial, plan.program.program_id), "hero").status == "blocked"
    root = entry.components[compiler.CONFIG].data["nodes"][0]
    root.clear()
    root.update(kind="parallel", id="root", required=["transfer", "branch"])
    with pytest.raises(ValueError, match="single explicit entry"):
        compiler.activation_plans(world)


def test_player_transfer_reserved_rule_cannot_bypass_f3_entry():
    from app.schemas import StateDelta
    from app.services.state_transition import StateTransitionService
    world, initial, _, target = transfer_world()
    before = initial.model_dump_json()
    delta = StateDelta(time_advance_minutes=0, rule_actions=[
        {"action_id": "transfer", "summary": "转交物资",
         "target_entity_id": target, "location_id": "port"}])
    rejected = StateTransitionService.apply_with_outcome(
        world, initial, delta, initial.turn_index + 1, player_action="转交物资")
    assert rejected.status == "rejected" and rejected.state == initial
    assert not rejected.receipts and initial.model_dump_json() == before
    state, warnings = StateTransitionService.apply_legacy_delta(
        world, initial, delta, initial.turn_index + 1)
    assert state == initial and warnings


def test_player_transfer_sqlite_rollback_and_exact_retry(offline, monkeypatch):
    from app import main as main_module
    from app.database import get_connection
    from app.repositories.sessions import get_session
    from fastapi.testclient import TestClient
    from test_structured_actions import saved_options, saved_turn, choose
    from test_f6_exit_matrix import ok
    world, initial, _, target = transfer_world()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    before = get_session(sid)
    choice = choose(saved_options(offline, sid), "transfer")
    with get_connection() as db:
        db.execute("CREATE TRIGGER n08_transfer_abort BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'n08 transfer rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    try:
        assert saved_turn(client, sid, choice, "n08-transfer-retry").status_code == 500
        after = get_session(sid)
        for key in ("world_state", "runtime_metadata", "history", "turn_count"):
            assert after[key] == before[key]
    finally:
        with get_connection() as db:
            db.execute("DROP TRIGGER IF EXISTS n08_transfer_abort")
    ok(saved_turn(client, sid, choice, "n08-transfer-retry"))
    final = get_session(sid)["world_state"]
    _assert_transfer_effects(world, initial, final, target)
    assert saved_turn(client, sid, choice, "n08-transfer-retry").status_code == 409


@pytest.mark.parametrize("preference", [None, "no_intervention"])
def test_player_transfer_with_actual_resource_grant_respects_director_slot(offline, monkeypatch, preference):
    from app.schemas import WorldState
    from app.repositories.sessions import get_session
    from app.services import external_resource_grant as grant
    from test_external_resource_grant import prepare as grant_world, KEY, RULE
    from test_structured_actions import saved_options, ephemeral_options, saved_turn, ephemeral_turn, choose
    from test_f6_exit_matrix import ok
    world, initial, entry, target = transfer_world()
    external, _ = grant_world()
    source, = grant.definitions(external)
    world.world_bible.entities.append(source.model_copy(deep=True))
    for field in ("attributes", "actions"):
        world.world_bible.mechanics[field].update(deepcopy(external.world_bible.mechanics[field]))
    for values in initial.entity_attributes.values():
        values["supply"] = 0
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"][0]["children"].append("grant")
    raw["nodes"].append(effect("grant", "resource", "grant", "external_effect", KEY))
    raw["scope"].append(ref("external_effect", KEY))
    raw["budget"]["effects"] = 4
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    before = get_session(sid)
    snapshot = initial.model_dump(mode="json")
    a = saved_turn(offline, sid, choose(saved_options(offline, sid), "transfer"),
                   "n08-transfer-grant", **({"director_preference": preference} if preference else {}))
    b = ephemeral_turn(offline, world, snapshot,
                       choose(ephemeral_options(offline, world, snapshot), "transfer"),
                       **({"director_preference": preference} if preference else {}))
    if preference:
        assert a.status_code == b.status_code == 409
        for key in ("world_state", "history", "turn_count", "runtime_metadata"):
            assert get_session(sid)[key] == before[key]
        return
    left, right = ok(a), ok(b)
    assert left["world_state"] == right["world_state"]
    final = WorldState.model_validate(left["world_state"])
    _assert_transfer_effects(world, initial, final, target)
    assert final.entity_attributes["character:hero"]["supply"] == 2
    event, = [e for e in final.events if e.id == grant.event_id(KEY, final.turn_index)]
    assert event.summary in left["turn"]["narration"]
    assert event.known_by_character_ids == ["hero"]
    assert any(o["selection"]["action_id"] == RULE for o in saved_options(offline, sid)["options"])


def test_required_unknown_branch_rolls_back_prior_owner_effect():
    world, state, entry = fixture()
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"][0]["children"] = ["a", "unknown"]
    raw["nodes"].append({"kind": "branch", "id": "unknown", "condition": "missing",
                         "then": "b", "otherwise": "c"})
    raw["conditions"] = [{"kind": "causal", "id": "missing", "event_id": "unseen-future"}]
    result = execute(world, state)
    assert result.status == "blocked" and result.state == state
    assert not result.receipt_ids

def test_player_transfer_composition_cannot_enter_temporal_wait_boundary():
    world, _, entry, _ = transfer_world()
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"][0]["children"] = ["transfer", "delay"]
    raw["nodes"].append({"kind": "delay", "id": "delay", "minutes": 5, "child": "branch"})
    with pytest.raises(ValueError, match="player entry cannot cross"):
        compiler.activation_plans(world)


def _both_with_observations(offline, world, initial, sid, request_id):
    from app.repositories.sessions import get_session
    from test_f6_exit_matrix import ok
    ep = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": initial.model_dump(mode="json"),
        "player_action": "我想与在场同伴谈谈近况"}))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": request_id}))
    assert ep["world_state"] == saved["world_state"]
    assert ep["turn"] == saved["turn"]
    assert ep["npl_composition_observations"] == saved["npl_composition_observations"]
    assert get_session(sid)["world_state"].model_dump(mode="json") == saved["world_state"]
    return saved


def _assert_wait_observation(observation, world, initial, program_id, node_id, child_id, kind,
                             boundary_program_id=None, continuation=None):
    boundary_program_id = boundary_program_id or program_id
    fingerprint = next(p.fingerprint for p in compiler.compile_world_programs(world)
                       if p.program_id == boundary_program_id)
    assert observation == {
        "program_id": program_id, "status": "waiting",
        "boundary": {"root_program_id": program_id, "program_id": boundary_program_id,
                     "fingerprint": fingerprint, "node_id": node_id,
                     "child_id": child_id, "kind": kind,
                     "due_minute": op.clock(initial) + 5,
                     "remaining_iterations": 2 if kind == "repeat" else 0,
                     "trial_iterations": 1 if kind == "repeat" else 0,
                     "committed_iterations": 0,
                     "continuation": continuation or [], "resumable": False},
    }


@pytest.mark.parametrize("mode", ["delay", "repeat", "blocked", "no_op", "repeat_no_op"])
def test_actual_temporal_observation_saved_ephemeral_no_partial_effect(offline, monkeypatch, mode):
    from app.schemas import WorldState
    from test_director_opportunities import configure_api
    world, initial, entry = fixture(live=True, activate=True)
    raw = entry.components[compiler.CONFIG].data
    if mode == "repeat_no_op":
        raw["nodes"] = [
            {"kind": "repeat", "id": "root", "maximum": 2,
             "interval_minutes": 5, "stop_when": "future", "child": "a"},
            effect("a", "social", "relationship_change", "npl_social_info", "meeting-social"),
        ]
        raw["conditions"] = [{"kind": "game_time", "id": "future",
                              "comparison": "ge", "minute": 0}]
    elif mode == "delay":
        raw["nodes"][0]["children"] = ["a", "b", "temporal"]
        raw["nodes"].append({"kind": "delay", "id": "temporal", "minutes": 5, "child": "c"})
    else:
        raw["nodes"][0]["children"] = ["a", "b", "temporal"]
        raw["nodes"].append({"kind": "repeat", "id": "temporal", "maximum": 2,
                             "interval_minutes": 5, "stop_when": "future", "child": "c"})
        raw["conditions"] = [{"kind": "game_time", "id": "future",
                              "comparison": "ge", "minute": 0 if mode == "no_op" else 52560000}]
        if mode == "no_op":
            # Stop at the root before a speculative prefix can execute.
            raw["stop_when"] = "future"
    raw["budget"]["effects"] = 4
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    configure_api(monkeypatch, _actor_payload(missing=mode == "blocked"))
    reply = _both_with_observations(offline, world, initial, sid, "n08-temporal")
    final = WorldState.model_validate(reply["world_state"])
    assert final.turn_index == initial.turn_index + 1
    assert op.clock(final) == op.clock(initial)
    assert final.entity_attributes == initial.entity_attributes
    evidence = {e.id for e in final.events}
    assert "turn-5-npc-interaction-n08-social" in evidence
    assert "turn-5-npc-interaction-n08-closure" in evidence
    assert ("turn-5-npc-interaction-n08-constraint" in evidence) == (mode != "blocked")
    if mode == "repeat_no_op":
        # N08's Repeat root stops before its child, so its social composition
        # effect is absent. The unrelated N04/N05 consumers must still settle
        # their own independently accepted actor events in this same turn.
        assert _actual_effects(world, final) == (False, True, True)
        environment_id = n04.receipt_id("closure")
        schedule_id = n05.occurrence("meeting", "accept")
        assert {environment_id, schedule_id}.issubset(evidence)
        environment_receipt = next(e for e in final.events if e.id == environment_id)
        schedule_receipt = next(e for e in final.events if e.id == schedule_id)
        assert environment_receipt.caused_by_event_ids == ["turn-5-npc-interaction-n08-closure"]
        assert environment_receipt.target_refs[0].storage_key == f"{n04.KIND}:closure"
        assert schedule_receipt.caused_by_event_ids == ["turn-5-npc-interaction-n08-constraint"]
        assert schedule_receipt.target_refs[0].storage_key == f"{n05.KIND}:meeting"
    else:
        # A waiting/blocked composition reserves its own source operations;
        # neither an N08 prefix nor the corresponding independent owner leg
        # may leak from the rejected atomic stage.
        assert _actual_effects(world, final) == (False, False, False)
        assert n04.receipt_id("closure") not in evidence
        assert n05.occurrence("meeting", "accept") not in evidence
    assert not any(e.event_type == "story_event" and e.source_action_id == e.id
                   and any(ref.storage_key == "npl_social_info:meeting-social" for ref in e.target_refs)
                   for e in final.events if e.turn_index == final.turn_index)
    observation, = reply["npl_composition_observations"]
    if mode in {"delay", "repeat"}:
        _assert_wait_observation(
            observation, world, initial, "mixed", "temporal", "c", mode,
            continuation=[{
                "program_id": "mixed",
                "fingerprint": next(
                    row.fingerprint for row in compiler.compile_world_programs(world)
                    if row.program_id == "mixed"
                ),
                "node_id": "root", "kind": "sequence", "child_id": "temporal",
                "child_index": 2,
            }],
        )
    else:
        expected_status = "no_op" if mode in {"no_op", "repeat_no_op"} else mode
        assert observation == {"program_id": "mixed", "status": expected_status, "boundary": None}
    # No response-only observation is accepted as a persistent state cursor.
    assert "npl_composition_observations" not in reply["world_state"]
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "n08-temporal"}).status_code == 409
