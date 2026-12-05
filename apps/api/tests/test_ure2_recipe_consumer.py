"""URE2-U11 F4 recipe consumer: typed result, cache, telemetry and safe fallback."""
import asyncio
import hashlib

from app.services.jev_port import JevResult
from app.services.ure_recipe_bridge import RECIPE_QUESTION
from app.services.ure_recipe_consumer import (
    MAX_TELEMETRY_ENTRIES, RecipeTelemetry, question_payload,
    request_recipe, request_recipe_from_port, request_recipe_from_result,
)
from app.services.ure_recipe_capabilities import RegisteredRecipeCapability
from app.services.ure_recipe_dependencies import DependencyCheckedCache, RecipeDependencies


def deps(**overrides):
    values = dict(schema_digest="a" * 64, formula_digest="b" * 64,
                  world_digest="c" * 64, permission_digest="d" * 64)
    values.update(overrides)
    return RecipeDependencies(**values)


def capabilities():
    return {
        "produce": RegisteredRecipeCapability(
            "produce", "production", "Produce", 30, 2,
            ("character:hero.ore", "character:hero.iron"), "elapsed",
            hashlib.sha256(b"produce").hexdigest(),
        ),
        "allocate": RegisteredRecipeCapability(
            "allocate", "allocation", "Allocate", 1, 1,
            ("character:hero.iron", "faction:smiths.iron"), "instant",
            hashlib.sha256(b"allocate").hexdigest(),
        ),
    }


def proposal(**overrides):
    base = {
        "version": 2, "recipe_id": "ai-craft",
        "nodes": [
            {"node_id": "make", "capability_id": "produce"},
            {"node_id": "share", "capability_id": "allocate"},
        ],
        "edges": [["make", "share"]],
    }
    base.update(overrides)
    return base


def result(payload):
    return JevResult(answers={RECIPE_QUESTION: payload}, model="fake-jev",
                     usage={"prompt_tokens": 120, "completion_tokens": 40})


class FakePort:
    model = "fake-jev"

    def __init__(self, payload, *, configured=True):
        self.payload = payload
        self.configured = configured
        self.calls = 0
        self.questions = None

    async def evaluate(self, state, questions):
        self.calls += 1
        self.questions = questions
        return result(self.payload)


def test_question_payload_uses_the_typed_recipe_schema():
    payload = question_payload()
    assert list(payload) == [RECIPE_QUESTION]
    assert payload[RECIPE_QUESTION]["type"] == "recipe"
    assert payload[RECIPE_QUESTION]["schema"]["additionalProperties"] is False


def test_real_port_answer_is_read_from_jev_result_answers_and_telemetried():
    port = FakePort(proposal())
    telemetry = RecipeTelemetry()
    outcome = asyncio.run(request_recipe_from_port(
        port, {"turn": 1, "recipe_capabilities": []},
        dependencies=deps(), registered_capabilities=capabilities(), telemetry=telemetry,
    ))
    assert outcome.ok
    assert port.calls == 1
    assert port.questions[RECIPE_QUESTION]["type"] == "recipe"
    assert telemetry.counts()["admitted"] == 1


def test_existing_jev_batch_result_is_consumed_without_a_second_call():
    telemetry = RecipeTelemetry()
    outcome = request_recipe_from_result(
        result(proposal()), dependencies=deps(),
        registered_capabilities=capabilities(), telemetry=telemetry,
    )
    assert outcome.ok and telemetry.total == 1


def test_absent_or_unconfigured_port_is_no_provider_not_an_error():
    telemetry = RecipeTelemetry()
    outcome = asyncio.run(request_recipe_from_port(
        None, {}, dependencies=deps(), registered_capabilities=capabilities(),
        telemetry=telemetry,
    ))
    assert not outcome.ok and telemetry.counts()["no_provider"] == 1
    port = FakePort(proposal(), configured=False)
    outcome = asyncio.run(request_recipe_from_port(
        port, {}, dependencies=deps(), registered_capabilities=capabilities(),
        telemetry=telemetry,
    ))
    assert not outcome.ok and port.calls == 0


def test_forged_capability_from_real_port_is_refused_and_recorded():
    bad = proposal()
    bad["nodes"][0]["capability_id"] = "forged"
    telemetry = RecipeTelemetry()
    outcome = request_recipe_from_result(result(bad), dependencies=deps(),
                             registered_capabilities=capabilities(), telemetry=telemetry)
    assert not outcome.ok and telemetry.counts()["refused"] == 1


def test_narration_is_refused():
    telemetry = RecipeTelemetry()
    outcome = request_recipe({"answer": "gather ore"},
        dependencies=deps(), registered_capabilities=capabilities(), telemetry=telemetry)
    assert not outcome.ok and telemetry.counts()["refused"] == 1


def test_cache_hit_is_visible_but_live_proposal_is_re_admitted():
    cache, telemetry = DependencyCheckedCache(), RecipeTelemetry()
    first = request_recipe_from_result(result(proposal()), dependencies=deps(),
        registered_capabilities=capabilities(), telemetry=telemetry, cache=cache)
    second = request_recipe_from_result(result(proposal()), dependencies=deps(),
        registered_capabilities=capabilities(), telemetry=telemetry, cache=cache)
    assert first.ok and second.ok and telemetry.counts()["cache_hits"] == 1


def test_changed_dependency_is_not_a_cache_hit():
    cache, telemetry = DependencyCheckedCache(), RecipeTelemetry()
    request_recipe_from_result(result(proposal()), dependencies=deps(),
        registered_capabilities=capabilities(), telemetry=telemetry, cache=cache)
    request_recipe_from_result(result(proposal()), dependencies=deps(world_digest="f" * 64),
        registered_capabilities=capabilities(), telemetry=telemetry, cache=cache)
    assert telemetry.counts()["cache_hits"] == 0


def test_telemetry_is_bounded():
    telemetry = RecipeTelemetry()
    for _ in range(MAX_TELEMETRY_ENTRIES + 10):
        request_recipe(None, dependencies=deps(), registered_capabilities=capabilities(),
                       telemetry=telemetry)
    assert telemetry.counts()["total"] == MAX_TELEMETRY_ENTRIES
    assert telemetry.counts()["no_provider"] == MAX_TELEMETRY_ENTRIES


def test_attempt_carries_no_authority_or_state():
    telemetry = RecipeTelemetry()
    request_recipe(None, dependencies=deps(), registered_capabilities=capabilities(),
                   telemetry=telemetry)
    entry = telemetry.entries[0]
    assert entry.outcome == "no_provider"
    assert not hasattr(entry, "world_state")
    assert not hasattr(entry, "authorization")


def test_untyped_inputs_are_refused():
    telemetry = RecipeTelemetry()
    try:
        request_recipe(None, dependencies={"world": "x"},
            registered_capabilities=capabilities(), telemetry=telemetry)
    except ValueError as error:
        assert "typed recipe dependencies" in str(error)
    else:
        raise AssertionError("untyped dependencies were accepted")
