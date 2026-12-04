"""URE 2.0 U11: the recipe consumer, telemetry, and the no-provider path.

Architecture requires a real consumer with cache revalidation, telemetry and a
no-provider fallback. These tests exercise the consumer against a port that
matches the existing JevClient contract (``available`` + ``evaluate``), so the
wiring is proven rather than the module merely existing.
"""
import asyncio

import pytest

from app.services.ure_recipe_bridge import RECIPE_QUESTION
from app.services.ure_recipe_consumer import (
    MAX_TELEMETRY_ENTRIES, RecipeAttempt, RecipeTelemetry, question_payload,
    request_recipe, request_recipe_from_port,
)
from app.services.ure_recipe_dependencies import (
    DependencyCheckedCache, RecipeDependencies,
)

DIGESTS = {
    "schema_digest": "a" * 64, "formula_digest": "b" * 64,
    "world_digest": "c" * 64, "permission_digest": "d" * 64,
}


def deps(**overrides):
    values = dict(DIGESTS)
    values.update(overrides)
    return RecipeDependencies(**values)


def proposal(**overrides):
    base = {
        "version": 1, "recipe_id": "ai-craft",
        "nodes": [{"node_id": "gather", "operation": "production",
                   "minutes": 30, "writes": ["ore"]}],
        "edges": [], "max_total_minutes": 240,
    }
    base.update(overrides)
    return base


def answer(payload):
    return {RECIPE_QUESTION: payload}


class FakePort:
    """Matches the JevClient contract: available + async evaluate."""

    def __init__(self, payload, available=True):
        self.payload = payload
        self.available = available
        self.calls = []

    async def evaluate(self, state, questions):
        self.calls.append((state, questions))

        class _Result:
            answer = self.payload

        return _Result()


def test_the_question_payload_uses_one_reserved_key():
    payload = question_payload()
    assert list(payload) == [RECIPE_QUESTION]


def test_a_real_port_answer_is_admitted_and_telemetried():
    port = FakePort(answer(proposal()))
    telemetry = RecipeTelemetry()
    outcome = asyncio.run(request_recipe_from_port(
        port, {"turn": 1}, dependencies=deps(), telemetry=telemetry))
    assert outcome.ok is True
    assert port.calls and port.calls[0][0] == {"turn": 1}
    counts = telemetry.counts()
    assert counts["total"] == 1
    assert counts["admitted"] == 1


def test_an_absent_port_is_the_no_provider_path_not_an_error():
    telemetry = RecipeTelemetry()
    outcome = asyncio.run(request_recipe_from_port(
        None, {}, dependencies=deps(), telemetry=telemetry))
    assert outcome.ok is False
    assert outcome.admitted is None
    assert "no provider" in outcome.reason
    assert telemetry.counts()["no_provider"] == 1


def test_an_unavailable_port_is_also_the_no_provider_path():
    telemetry = RecipeTelemetry()
    outcome = asyncio.run(request_recipe_from_port(
        FakePort(answer(proposal()), available=False), {}, dependencies=deps(),
        telemetry=telemetry))
    assert outcome.ok is False
    assert "no provider" in outcome.reason


def test_a_forged_capability_from_a_real_port_is_refused_and_recorded():
    bad = proposal()
    bad["nodes"][0]["operation"] = "summon_dragon"
    telemetry = RecipeTelemetry()
    outcome = asyncio.run(request_recipe_from_port(
        FakePort(answer(bad)), {}, dependencies=deps(), telemetry=telemetry))
    assert outcome.ok is False
    assert "unregistered composition operation" in outcome.reason
    counts = telemetry.counts()
    assert counts["refused"] == 1
    assert counts["admitted"] == 0


def test_narration_is_refused_before_anything_is_recorded_as_admitted():
    telemetry = RecipeTelemetry()
    outcome = request_recipe(answer("just gather ore"), dependencies=deps(),
                             telemetry=telemetry)
    assert outcome.ok is False
    assert telemetry.counts()["refused"] == 1


def test_a_cache_hit_is_visible_in_telemetry():
    cache = DependencyCheckedCache()
    telemetry = RecipeTelemetry()
    first = request_recipe(answer(proposal()), dependencies=deps(),
                           telemetry=telemetry, cache=cache)
    second = request_recipe(answer(proposal()), dependencies=deps(),
                            telemetry=telemetry, cache=cache)
    assert first.ok and second.ok
    counts = telemetry.counts()
    assert counts["admitted"] == 2
    assert counts["cache_hits"] == 1


def test_a_changed_dependency_is_not_reported_as_a_cache_hit():
    cache = DependencyCheckedCache()
    telemetry = RecipeTelemetry()
    request_recipe(answer(proposal()), dependencies=deps(),
                   telemetry=telemetry, cache=cache)
    request_recipe(answer(proposal()), dependencies=deps(world_digest="f" * 64),
                   telemetry=telemetry, cache=cache)
    assert telemetry.counts()["cache_hits"] == 0


def test_telemetry_is_bounded_and_counts_stay_consistent():
    telemetry = RecipeTelemetry()
    for _ in range(MAX_TELEMETRY_ENTRIES + 10):
        request_recipe(None, dependencies=deps(), telemetry=telemetry)
    counts = telemetry.counts()
    assert counts["total"] == MAX_TELEMETRY_ENTRIES
    assert counts["no_provider"] == MAX_TELEMETRY_ENTRIES


def test_an_attempt_carries_no_authority_or_state():
    telemetry = RecipeTelemetry()
    request_recipe(None, dependencies=deps(), telemetry=telemetry)
    entry = telemetry.entries[0]
    for name in ("authorized", "granted", "approved", "state"):
        assert not hasattr(entry, name)


def test_untyped_inputs_are_refused():
    telemetry = RecipeTelemetry()
    with pytest.raises(ValueError, match="typed recipe dependencies"):
        request_recipe(None, dependencies={"world": "x"}, telemetry=telemetry)
    with pytest.raises(ValueError, match="typed recipe telemetry"):
        request_recipe(None, dependencies=deps(), telemetry={})
    with pytest.raises(ValueError, match="typed dependency cache"):
        request_recipe(None, dependencies=deps(), telemetry=telemetry,
                       cache={})
