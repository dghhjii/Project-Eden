"""F4 JEV port validation for the versioned recipe question type."""
import pytest

from app.services.jev_port import parse_jev_batch_response, prepare_jev_batch
from app.services.ure_recipe_consumer import question_payload
from app.services.ure_recipe_bridge import RECIPE_QUESTION


def test_recipe_question_passes_existing_port_with_strict_schema():
    batch = prepare_jev_batch({"recipe_capabilities": [{"capability_id": "make"}]},
                              question_payload())
    question = batch.questions[RECIPE_QUESTION]
    assert question["type"] == "recipe"
    assert question["schema"]["additionalProperties"] is False


def test_recipe_question_without_schema_is_rejected():
    with pytest.raises(ValueError, match="strict object schema"):
        prepare_jev_batch({}, {RECIPE_QUESTION: {
            "type": "recipe", "instructions": "Return a recipe.",
        }})


@pytest.mark.parametrize("schema", [
    None, [], {}, {"type": "object", "additionalProperties": True,
                   "required": [], "properties": {}},
])
def test_recipe_question_with_invalid_schema_is_rejected(schema):
    question = dict(question_payload()[RECIPE_QUESTION], schema=schema)
    with pytest.raises(ValueError, match="strict object schema"):
        prepare_jev_batch({}, {RECIPE_QUESTION: question})


def test_recipe_question_with_extra_fields_is_rejected():
    question = dict(question_payload()[RECIPE_QUESTION], criteria={"yes": "yes"})
    with pytest.raises(ValueError, match="unsupported fields"):
        prepare_jev_batch({}, {RECIPE_QUESTION: question})


def test_recipe_question_schema_is_bounded():
    question = question_payload()[RECIPE_QUESTION]
    question["schema"]["properties"]["padding"] = {"description": "x" * 9000}
    with pytest.raises(ValueError, match="too large"):
        prepare_jev_batch({}, {RECIPE_QUESTION: question})


def test_recipe_answer_is_returned_as_structured_mapping():
    batch = prepare_jev_batch({}, question_payload())
    answer = {"version": 2, "recipe_id": "r", "nodes": [], "edges": []}
    parsed = parse_jev_batch_response(
        batch, {"answers": {RECIPE_QUESTION: answer}, "model": "fake", "usage": {}}, "fake",
    )
    assert parsed.answers[RECIPE_QUESTION] == answer
