"""URE2-U11 recipe proposal consumer with live binding, cache and bounded telemetry."""
from __future__ import annotations
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from app.services.ure_recipe_admission import MAX_PROPOSAL_NODES
from app.services.ure_recipe_bridge import (
    RECIPE_QUESTION, admit_answer_for_context, no_provider_outcome,
)
from app.services.ure_recipe_capabilities import RegisteredRecipeCapability
from app.services.ure_recipe_dependencies import DependencyCheckedCache, RecipeDependencies

TELEMETRY_VERSION = 1
MAX_TELEMETRY_ENTRIES = 256

RECIPE_QUESTION_SPEC = {
    "type": "recipe",
    "instructions": (
        "Return only a version-2 recipe object. Build a genuinely new directed acyclic graph "
        "using only capability_id values in state.recipe_capabilities. Each node may choose "
        "only node_id, capability_id and repeat. Do not invent operation names, durations, "
        "write keys, parameters, targets, permissions, outcomes or state changes. Use 2-12 "
        "nodes, unique node IDs, and edges [source_node_id, target_node_id]."
    ),
    "schema": {
        "type": "object", "additionalProperties": False,
        "required": ["version", "recipe_id", "nodes", "edges"],
        "properties": {
            "version": {"type": "integer", "const": 2},
            "recipe_id": {"type": "string", "minLength": 1, "maxLength": 64,
                          "pattern": "^[A-Za-z0-9_-]+$"},
            "nodes": {
                "type": "array", "minItems": 2, "maxItems": 12,
                "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["node_id", "capability_id"],
                    "properties": {
                        "node_id": {"type": "string", "minLength": 1, "maxLength": 64,
                                    "pattern": "^[A-Za-z0-9_-]+$"},
                        "capability_id": {"type": "string", "minLength": 1, "maxLength": 64,
                                          "pattern": "^[A-Za-z0-9_-]+$"},
                        "repeat": {"type": "integer", "minimum": 1, "maximum": 16},
                    },
                },
            },
            "edges": {
                "type": "array", "maxItems": 24,
                "items": {"type": "array", "minItems": 2, "maxItems": 2,
                          "items": {"type": "string", "minLength": 1, "maxLength": 64}},
            },
        },
    },
}


@dataclass(frozen=True)
class RecipeAttempt:
    version: int
    outcome: str
    reason: str
    used_cache: bool
    structure_digest: str | None


@dataclass
class RecipeTelemetry:
    entries: list[RecipeAttempt] = field(default_factory=list)

    def record(self, attempt):
        if type(attempt) is not RecipeAttempt:
            raise ValueError("typed recipe attempt required")
        if len(self.entries) >= MAX_TELEMETRY_ENTRIES:
            self.entries.pop(0)
        self.entries.append(attempt)

    @property
    def total(self):
        return len(self.entries)

    def counts(self):
        return {
            "total": self.total,
            "admitted": sum(e.outcome == "admitted" for e in self.entries),
            "refused": sum(e.outcome == "refused" for e in self.entries),
            "no_provider": sum(e.outcome == "no_provider" for e in self.entries),
            "cache_hits": sum(e.used_cache for e in self.entries),
        }


def question_payload(question_key=RECIPE_QUESTION, *, max_nodes=MAX_PROPOSAL_NODES,
                    instructions_suffix=""):
    if (type(question_key) is not str or not question_key or len(question_key) > 64
            or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
                   for ch in question_key)):
        raise ValueError("invalid recipe question key")
    if type(max_nodes) is not int or not 2 <= max_nodes <= MAX_PROPOSAL_NODES:
        raise ValueError("invalid recipe question node limit")
    spec = deepcopy(RECIPE_QUESTION_SPEC)
    spec["schema"]["properties"]["nodes"]["maxItems"] = max_nodes
    if instructions_suffix:
        spec["instructions"] += " " + str(instructions_suffix)[:500]
    return {question_key: spec}
def request_recipe(
    answer, *, dependencies, registered_capabilities, telemetry, cache=None, source="jev",
):
    if type(dependencies) is not RecipeDependencies:
        raise ValueError("typed recipe dependencies required")
    if type(telemetry) is not RecipeTelemetry:
        raise ValueError("typed recipe telemetry required")
    if (type(registered_capabilities) is not dict
            or any(type(value) is not RegisteredRecipeCapability
                   for value in registered_capabilities.values())):
        raise ValueError("typed registered recipe capabilities required")
    if cache is not None and type(cache) is not DependencyCheckedCache:
        raise ValueError("typed dependency cache required")
    outcome = (
        no_provider_outcome() if answer is None else
        admit_answer_for_context(
            answer, dependencies=dependencies,
            registered_capabilities=registered_capabilities,
            cache=cache, source=source,
        )
    )
    telemetry.record(RecipeAttempt(
        TELEMETRY_VERSION,
        "no_provider" if answer is None else ("admitted" if outcome.ok else "refused"),
        outcome.reason,
        outcome.used_cache,
        outcome.admitted.structure_digest if outcome.ok else None,
    ))
    return outcome


def request_recipe_from_result(
    result, *, dependencies, registered_capabilities, telemetry, cache=None, source="jev",
    question_key=RECIPE_QUESTION,
):
    """Consume one structured answer from an existing budgeted JEV batch; no second call."""
    answers = getattr(result, "answers", None)
    if type(answers) is not dict:
        return request_recipe(
            None, dependencies=dependencies, registered_capabilities=registered_capabilities,
            telemetry=telemetry, cache=cache, source=source,
        )
    payload = answers.get(question_key)
    answer = {RECIPE_QUESTION: payload} if payload is not None else {}
    return request_recipe(
        answer, dependencies=dependencies, registered_capabilities=registered_capabilities,
        telemetry=telemetry, cache=cache, source=source,
    )
async def request_recipe_from_port(
    port, state, *, dependencies, registered_capabilities, telemetry, cache=None, source="jev",
):
    """Ask the existing F4 JEV port, then admit and bind the structured answer."""
    if port is None or not getattr(port, "configured", False):
        return request_recipe(
            None, dependencies=dependencies, registered_capabilities=registered_capabilities,
            telemetry=telemetry, cache=cache, source=source,
        )
    result = await port.evaluate(state, question_payload())
    return request_recipe_from_result(
        result, dependencies=dependencies, registered_capabilities=registered_capabilities,
        telemetry=telemetry, cache=cache, source=source,
    )


def serialize_admitted_recipe(admitted):
    """Public read-only proposal view; contains no authority, receipt or outcome."""
    labels = {item.node_id: item.capability for item in admitted.bindings}
    return {
        "version": 2,
        "recipe_id": admitted.graph.recipe_id,
        "structure_digest": admitted.structure_digest,
        "nodes": [{
            "node_id": node.node_id,
            "capability_id": labels[node.node_id].capability_id,
            "operation": node.operation,
            "label": labels[node.node_id].label,
            "minutes": node.minutes,
            "repeat": node.repeat,
            "time_mode": node.time_mode,
        } for node in admitted.graph.nodes],
        "edges": [list(edge) for edge in admitted.graph.edges],
        "max_total_minutes": admitted.graph.max_total_minutes,
    }


# Process-local bounded structure cache and telemetry; neither stores authority.
RECIPE_CACHE = DependencyCheckedCache()
RECIPE_TELEMETRY = RecipeTelemetry()
