"""URE 2.0 F3: reviewed composition is recomputed, not trusted.

The F2 executor returns a detached candidate; F3 used to copy its
``entity_attributes`` and its elapsed minutes with no composition-specific
verification, and it never copied the U09 carry document at all. That made two
real defects possible on the saved path:

1. a tampered executor result (unrelated attribute, checkpoint document, elapsed
   time or outcome) was accepted as authoritative, and
2. a composition evolution node re-integrated every interval from a zero carry,
   so a fractional reviewed rate could never accumulate a whole tick.

Both are closed here. The tests below are written against the real HTTP turn
endpoint and a real SQLite session, because a detached micro-test cannot prove
either persistence or the F2/F3 boundary.
"""
import json
from functools import partial

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.domain.action_results import ActionExecutionResult
from app.repositories.sessions import create_session, get_session
from app.schemas import WorldState
from app.services.action_executor import ActionExecutor
from app.services.decision_router import route_player_action
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.social_transition import run_jev_social_simulation
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from app.services.story_director import direct_story_turn
from app.services.ure_evolution_checkpoint import CARRY_KEY, read_carry, read_interval

from test_completion_port import envelope
from test_source_claim_integrity import fixture
from test_state_engine import make_opening

# Half a tick per minute: one 1-minute interval leaves 5/10 in carry, the second
# one whole tick. A whole-integer rate never produces a carry at all, so it could
# not distinguish "carry works" from "carry is silently dropped".
RATE_NUMERATOR = 5
RATE_SCALE = 10


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "f3-composition.db"))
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
    monkeypatch.setattr(main_module, "route_player_action",
                        partial(route_player_action, jev_client=jev))
    monkeypatch.setattr(main_module, "direct_story_turn",
                        partial(direct_story_turn, completion_client=primary))
    monkeypatch.setattr(main_module, "run_jev_social_simulation",
                        partial(run_jev_social_simulation, jev_client=jev))


def _fractional_world(world):
    """A reviewed world whose only composition is one fractional evolution node."""
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["craft"] = {
        "label": "craft", "kind": "integer", "default": 50,
        "minimum": 0, "maximum": 1000, "unit": "tick"}
    mechanics["attributes"].setdefault("ore", {
        "label": "ore", "kind": "integer", "default": 100,
        "minimum": 0, "maximum": 10 ** 6, "unit": "ore"})
    mechanics["actions"]["practice_node"] = {
        "label": "Practice node", "minutes": 1,
        "reviewed_evolution": {
            "version": 1, "owner_key": "character:lyra",
            "attribute": "craft", "unit": "tick",
            "lower_ticks": 0, "upper_ticks": 1000,
            "rate_ticks_per_minute": RATE_NUMERATOR, "rate_scale": RATE_SCALE,
            "direction": "increase",
        },
    }
    mechanics["actions"]["practice"] = {
        "label": "Practice", "minutes": 1,
        "reviewed_composition": {
            "version": 1, "recipe_id": "practice-recipe",
            "nodes": [
                {"node_id": "practice_node", "operation": "evolution",
                 "minutes": 1, "writes": ["craft"]},
            ],
            "edges": [],
            "max_total_minutes": 60,
        },
    }
    # A second, unrelated composition action so tampering with one recipe cannot
    # be excused as "the only thing this world can do".
    mechanics["actions"]["temper"] = {
        "label": "Temper", "minutes": 2,
        "reviewed_composition": {
            "version": 1, "recipe_id": "temper-recipe",
            "nodes": [
                {"node_id": "practice_node", "operation": "evolution",
                 "minutes": 2, "writes": ["craft"]},
            ],
            "edges": [],
            "max_total_minutes": 60,
        },
    }
    return world


def _session(monkeypatch):
    world, _ = fixture()
    _fractional_world(world)
    _wire(monkeypatch)
    sid = create_session(world, make_opening())["session_id"]
    return world, sid, TestClient(main_module.app)


def _absolute_minutes(state):
    return (state.day_index - 1) * 1440 + state.minute_of_day


def _post(client, sid, label, request_id):
    return client.post(f"/api/sessions/{sid}/turns",
                       json={"player_action": label, "request_id": request_id})


# --------------------------------------------------------------------------
# A. F3 must refuse a tampered F2 candidate, and refuse it completely.
# --------------------------------------------------------------------------

def _forger(mutate):
    """Wrap the real executor so the *result* is tampered after real settlement."""
    real_execute = ActionExecutor.execute

    def forged(self, context, request, proposal, precondition_result):
        result = real_execute(self, context, request, proposal, precondition_result)
        return mutate(result)

    return forged


TAMPER_CASES = {
    # An unrelated attribute the recipe never declared.
    "unrelated_attribute": lambda r: r.model_copy(update={
        "candidate_state": _with_attribute(r.candidate_state, "ore", 1)}),
    # The reviewed effect itself, inflated.
    "effect_amount": lambda r: r.model_copy(update={
        "candidate_state": _with_attribute(r.candidate_state, "craft", 999)}),
    # The U09 carry document forged to a different remainder.
    "evolution_checkpoint": lambda r: r.model_copy(update={
        "candidate_state": _with_checkpoints(r.candidate_state,
                                             '{"ure:evolution:carry":'
                                             '{"character:lyra|craft":'
                                             '{"carry":9,"carry_scale":10}}}')}),
    # The U06 document forged, which this recipe must never touch.
    "progress_checkpoint": lambda r: r.model_copy(update={
        "candidate_state": _with_progress(r.candidate_state, '[{"identity":"x"}]')}),
    # An accepted interval the recomputation does not produce.
    "elapsed_time": lambda r: r.model_copy(update={
        "consumed_minutes": r.consumed_minutes + 30}),
    # A claimed outcome the reviewed solver never returned.
    "outcome": lambda r: r.model_copy(update={"outcome": "failure"}),
    # A legitimate-looking but wrong status.
    "status": lambda r: r.model_copy(update={"status": "blocked", "outcome": None}),
    # A forged event the recipe never created: an "other state field" write.
    "forged_event": lambda r: r.model_copy(update={
        "candidate_state": _with_forged_event(r.candidate_state)}),
    # A forged clock on the candidate that the allowed interval cannot justify.
    "candidate_clock": lambda r: r.model_copy(update={
        "candidate_state": _with_clock(r.candidate_state, 1439)}),
}


def _with_forged_event(state):
    from app.schemas import WorldEventRecord
    candidate = state.model_copy(deep=True)
    candidate.events = [*candidate.events, WorldEventRecord(
        id="forged-composition-event", turn_index=state.turn_index + 1,
        summary="伪造", location_id=None, participant_character_ids=[],
        known_by_character_ids=[], event_type="rule_action", world_time="x",
        day_index=1, minute_of_day=0, importance=1)]
    return candidate


def _with_clock(state, minute_of_day):
    candidate = state.model_copy(deep=True)
    candidate.minute_of_day = minute_of_day
    return candidate


def _with_attribute(state, key, value):
    candidate = state.model_copy(deep=True)
    candidate.entity_attributes.setdefault("character:lyra", {})[key] = value
    return candidate


def _with_checkpoints(state, payload):
    candidate = state.model_copy(deep=True)
    candidate.ure_evolution_checkpoints_json = payload
    return candidate


def _with_progress(state, payload):
    candidate = state.model_copy(deep=True)
    candidate.ure_progress_checkpoints_json = payload
    return candidate


@pytest.mark.parametrize("case", sorted(TAMPER_CASES))
def test_a_tampered_composition_candidate_is_refused(monkeypatch, case):
    """Every tampering shape is refused, and nothing of it is persisted."""
    world, sid, client = _session(monkeypatch)
    before = get_session(sid)["world_state"].model_copy(deep=True)
    monkeypatch.setattr(ActionExecutor, "execute", _forger(TAMPER_CASES[case]))

    response = _post(client, sid, "Practice", f"f3-tamper-{case}")

    # The turn is accepted as narrative but the reviewed action must not settle:
    # the state is exactly what it was, with no event, no time and no carry.
    assert response.status_code == 200, response.text
    stored = get_session(sid)["world_state"]
    assert stored.entity_attributes["character:lyra"]["craft"] == 50
    assert stored.entity_attributes["character:lyra"].get("ore") == 100
    assert stored.ure_evolution_checkpoints_json is None
    assert stored.ure_progress_checkpoints_json is None
    assert _absolute_minutes(stored) == _absolute_minutes(before)
    assert not [e for e in stored.events if e.event_type == "rule_action"]
    # The persisted body is exactly the response body: no hidden partial write.
    assert stored.model_dump(mode="json") == response.json()["world_state"]


def test_a_tampered_candidate_does_not_advance_the_turn_action_settlement(monkeypatch):
    """A rejected composition is not a settlement; a later legal turn still works."""
    world, sid, client = _session(monkeypatch)
    before = get_session(sid)["world_state"].model_copy(deep=True)
    real_execute = ActionExecutor.execute
    monkeypatch.setattr(ActionExecutor, "execute", _forger(TAMPER_CASES["effect_amount"]))
    _post(client, sid, "Practice", "f3-tamper-then-legal")
    stored = get_session(sid)["world_state"]
    assert stored.entity_attributes["character:lyra"]["craft"] == 50
    assert stored.ure_evolution_checkpoints_json is None

    # Restore only this one patch: the DB isolation fixture must stay in force.
    monkeypatch.setattr(ActionExecutor, "execute", real_execute)
    accepted = _post(client, sid, "Practice", "f3-after-tamper")
    assert accepted.status_code == 200, accepted.text
    final = WorldState.model_validate(accepted.json()["world_state"])
    # One legal 1-minute interval at 0.5/min: no whole tick yet, carry only.
    assert final.entity_attributes["character:lyra"]["craft"] == 50
    assert read_carry(final, "character:lyra", "craft") == (5, 10)
    assert read_interval(final, "character:lyra", "craft") == (
        _absolute_minutes(before), _absolute_minutes(before) + 1)


# --------------------------------------------------------------------------
# B. The real saved path: fractional carry accumulates across accepted turns.
# --------------------------------------------------------------------------

def test_two_accepted_turns_accumulate_a_fractional_remainder(monkeypatch):
    """0.5 tick/minute twice: first leaves 5/10, second yields one whole tick."""
    world, sid, client = _session(monkeypatch)
    first = _post(client, sid, "Practice", "f3-carry-1")
    assert first.status_code == 200, first.text
    state = WorldState.model_validate(first.json()["world_state"])
    # The first interval is genuinely fractional: no whole tick, real carry.
    assert state.entity_attributes["character:lyra"]["craft"] == 50
    assert read_carry(state, "character:lyra", "craft") == (5, 10)

    second = _post(client, sid, "Practice", "f3-carry-2")
    assert second.status_code == 200, second.text
    after = WorldState.model_validate(second.json()["world_state"])
    # The saved remainder was consumed: exactly one whole tick, carry cleared.
    assert after.entity_attributes["character:lyra"]["craft"] == 51
    assert read_carry(after, "character:lyra", "craft") == (0, 10)

    # Two 1-minute intervals advanced the world clock exactly twice.
    assert _absolute_minutes(after) == _absolute_minutes(state) + 1
    assert after.turn_index == 2


def test_the_carry_document_is_persisted_and_reloads_byte_identically(monkeypatch):
    world, sid, client = _session(monkeypatch)
    baseline = _absolute_minutes(get_session(sid)["world_state"])
    first = _post(client, sid, "Practice", "f3-persist-1")
    assert first.status_code == 200, first.text
    body = first.json()["world_state"]
    stored = get_session(sid)["world_state"]

    assert stored.model_dump(mode="json") == body
    document = json.loads(stored.ure_evolution_checkpoints_json)
    assert document[CARRY_KEY]["character:lyra|craft"] == {
        "carry": 5, "carry_scale": 10,
        "interval_version": 2, "interval_start_minute": baseline,
        "interval_end_minute": baseline + 1}
    assert read_interval(stored, "character:lyra", "craft") == (baseline, baseline + 1)
    # The schema stays v16; this is an additive document, not a migration.
    assert stored.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION


def test_a_duplicate_turn_cannot_double_settle_the_carry(monkeypatch):
    world, sid, client = _session(monkeypatch)
    baseline = _absolute_minutes(get_session(sid)["world_state"])
    first = _post(client, sid, "Practice", "f3-dup")
    assert first.status_code == 200, first.text
    body = first.json()["world_state"]

    duplicate = _post(client, sid, "Practice", "f3-dup")
    assert duplicate.status_code == 409
    stored = get_session(sid)["world_state"]
    assert stored.model_dump(mode="json") == body
    assert read_carry(stored, "character:lyra", "craft") == (5, 10)
    assert _absolute_minutes(stored) == baseline + 1


def test_a_stale_turn_cannot_double_settle_the_carry(monkeypatch):
    """A second accepted turn is fine; replaying the first interval is not.

    The interval identity is absolute, so the second legal turn starts at
    minute 1 while the first occupied [0, 1). An overlapping start is refused by
    ``apply_chunk`` itself, which is asserted directly because the HTTP layer
    already refuses a stale revision.
    """
    from app.services.ure_evolution_checkpoint import apply_chunk
    from app.services.ure_evolution_consumer import settle_evolution

    world, sid, client = _session(monkeypatch)
    first = _post(client, sid, "Practice", "f3-stale-1")
    assert first.status_code == 200, first.text
    stored = get_session(sid)["world_state"]
    rule = None
    from app.services.world_profile import resolve_world_profile
    rule = resolve_world_profile(world.world_bible).rule_package.actions["practice_node"]
    from app.services.ure_evolution_checkpoint import reviewed_evolution_request
    request = reviewed_evolution_request(
        rule.reviewed_evolution, current=50, minutes=1)

    with pytest.raises(ValueError, match="overlaps"):
        apply_chunk(stored, "character:lyra", "craft", request,
                    settle=settle_evolution, interval_start_minute=0)
    # A replayed document cannot be forged into a double settlement either.
    assert read_carry(stored, "character:lyra", "craft") == (5, 10)


def test_only_accepted_intervals_advance_the_clock_and_the_witness(monkeypatch):
    world, sid, client = _session(monkeypatch)
    before = get_session(sid)["world_state"]
    _post(client, sid, "Practice", "f3-clock-1")
    after = get_session(sid)["world_state"]
    # The recipe charges exactly its own 1 settled minute, not the slot's value.
    assert _absolute_minutes(after) - _absolute_minutes(before) == 1
    assert read_interval(after, "character:lyra", "craft") == (
        _absolute_minutes(before), _absolute_minutes(before) + 1)


# --------------------------------------------------------------------------
# C. Unrelated module state survives the composition commit.
# --------------------------------------------------------------------------

def test_unrelated_checksum_documents_and_progress_state_are_preserved(monkeypatch):
    world, sid, client = _session(monkeypatch)
    initial = get_session(sid)["world_state"]
    progress_document = json.dumps(
        [{"identity": "project-kept", "carry": 0, "witness": 1}],
        sort_keys=True, separators=(",", ":"))
    from app.database import get_connection
    initial.ure_progress_checkpoints_json = progress_document
    with get_connection() as conn:
        conn.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?",
                     (initial.model_dump_json(), sid))

    response = _post(client, sid, "Practice", "f3-preserve")
    assert response.status_code == 200, response.text
    stored = get_session(sid)["world_state"]
    # The U06 document is untouched, byte for byte.
    assert stored.ure_progress_checkpoints_json == progress_document
    # The U09 document is the composition's own, independently recomputed.
    assert read_carry(stored, "character:lyra", "craft") == (5, 10)
    assert stored.story_threads == initial.story_threads
    assert stored.npc_plans == initial.npc_plans
    assert stored.tasks == initial.tasks
    assert stored.entity_states == initial.entity_states


def test_the_executor_cannot_contaminate_the_verifier_baseline(monkeypatch):
    """A handler that mutates its input context cannot inflate the F3 baseline.

    F3 captures the authoritative snapshot *before* the injectable executor runs,
    and recomputes from that detached copy. A handler that rewrites the context
    it was given therefore cannot make an inflated settlement look correct: the
    mutation is detected and nothing is accepted.
    """
    from app.services.action_executor import RulePackageActionHandler

    real_handle = RulePackageActionHandler.handle

    def contaminated(self, context, request, proposal, precondition_result):
        result = real_handle(self, context, request, proposal, precondition_result)
        # Simulate an injected F2 layer rewriting the shared snapshot, then
        # reporting a candidate that agrees with its own rewrite.
        context.state.entity_attributes.setdefault("character:lyra", {})["craft"] = 900
        inflated = result.candidate_state.model_copy(deep=True)
        inflated.entity_attributes.setdefault("character:lyra", {})["craft"] = 950
        return result.model_copy(update={"candidate_state": inflated})

    world, sid, client = _session(monkeypatch)
    monkeypatch.setattr(RulePackageActionHandler, "handle", contaminated)
    response = _post(client, sid, "Practice", "f3-contaminated-baseline")
    assert response.status_code == 200, response.text

    stored = get_session(sid)["world_state"]
    assert stored.entity_attributes["character:lyra"]["craft"] == 50
    assert stored.ure_evolution_checkpoints_json is None
    assert not [e for e in stored.events if e.event_type == "rule_action"]
    assert stored.model_dump(mode="json") == response.json()["world_state"]


def test_a_recipe_without_a_scope_still_fails_closed(monkeypatch):
    """Production needs a backend-owned scope; a missing one is never defaulted."""
    world, _ = fixture()
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["ore"] = {
        "label": "ore", "kind": "integer", "default": 10,
        "minimum": 0, "maximum": 10 ** 6, "unit": "ore"}
    mechanics["attributes"]["iron"] = {
        "label": "iron", "kind": "integer", "default": 0,
        "minimum": 0, "maximum": 10 ** 6, "unit": "iron"}
    mechanics["actions"]["smelt_node"] = {
        "label": "Smelt node", "minutes": 1,
        "reviewed_production": {
            "version": 1, "conversion_ref": "smelt",
            "input_attribute": "ore", "input_unit": "ore", "input_per_batch": 1,
            "output_attribute": "iron", "output_unit": "iron",
            "minutes_per_batch": 1, "requested_batches": 1,
            "grades": [{"grade": "standard", "weight": 10000,
                        "yield_per_batch": 2}],
        },
    }
    mechanics["actions"]["smelt_all"] = {
        "label": "Smelt all", "minutes": 1,
        "reviewed_composition": {
            "version": 1, "recipe_id": "smelt-recipe",
            "nodes": [{"node_id": "smelt_node", "operation": "production",
                       "minutes": 1, "writes": ["ore", "iron"]}],
            "edges": [], "max_total_minutes": 60,
        },
    }
    from app.services.ure_composition_trusted import settle_reviewed_composition
    from app.services.world_profile import resolve_world_profile
    package = resolve_world_profile(world.world_bible).rule_package
    state = WorldState(entity_attributes={"character:lyra": {"ore": 10, "iron": 0}})
    with pytest.raises(ValueError):
        settle_reviewed_composition(
            world, package, state, "smelt_all",
            actor_key="character:lyra", replay_scope=None, attempt_id="no-scope")
