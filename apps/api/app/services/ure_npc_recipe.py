"""U11 NPC recipe proposals: bounded graph choices, F6 remains plan authority.

An existing evidence-bound local task candidate supplies actor, goal, source and
location. A model may propose alternative pending steps, never an NPC action,
completion, resource debit or world outcome.
"""
from __future__ import annotations

from dataclasses import dataclass
import json

from app.schemas import NPCPlanStepDefinition
from app.services.decision_router import _explicit_recipe_request
from app.services.ure_recipe_capabilities import build_recipe_capabilities
from app.services.ure_recipe_consumer import (
    RECIPE_CACHE, RECIPE_TELEMETRY, question_payload, request_recipe_from_result,
)
from app.services.ure_recipe_dependencies import build_recipe_dependencies
from app.services.world_profile import resolve_world_profile

NPC_RECIPE_QUESTION = "npc_recipe_proposal"
NPC_RECIPE_MAX_NODES = 6
NPC_RECIPE_OUTPUT_TOKENS = 1200


@dataclass(frozen=True)
class NpcRecipeCandidate:
    local_plan: object
    capabilities: dict
    dependencies: object
    scope: tuple[str, str]


def add_npc_recipe_question(world, state, local_plans, payload, questions, metadata,
                            *, max_questions, max_state_characters):
    """Add at most one question to the existing social batch; no extra call."""
    if len(questions) >= max_questions or NPC_RECIPE_QUESTION in questions:
        return None
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return None
    for plan in local_plans:
        # Do not replace a necessary travel/investigation route, or an ordinary
        # local task. Only a task explicitly asking for a workflow opts in.
        if (not _explicit_recipe_request(plan.title)
                or any(step.action_type == "travel" for step in plan.steps)
                or not plan.steps or not plan.steps[0].location_id):
            continue
        actor_key = "character:" + plan.character_id
        from app.services.ure_dynamic_recipe import _catalog
        caps = _catalog(world, state, package, actor_key)
        # Keep actor-local capabilities only. Shared allocation and third-party
        # effects need additional authority, not an F6 plan recommendation.
        caps = {key: cap for key, cap in caps.items()
                if all(write.startswith(actor_key + ".") for write in cap.writes)}
        if len(caps) < 2 or len(caps) > 18:
            continue
        scope = ("ephemeral", "npc-plan:" + plan.id)
        deps = build_recipe_dependencies(world, state, actor_key=actor_key,
                                         scope=scope, capabilities=caps)
        prompt = {
            "goal": plan.title,
            "capabilities": [cap.prompt_record() for cap in caps.values()],
        }
        proposed_payload = {**payload, "recipe_capabilities": prompt["capabilities"],
                            "npc_recipe_goal": prompt["goal"]}
        if len(json.dumps(proposed_payload, ensure_ascii=False,
                          separators=(",", ":"))) > max_state_characters:
            continue
        payload.update(proposed_payload)
        questions.update(question_payload(
            NPC_RECIPE_QUESTION, max_nodes=NPC_RECIPE_MAX_NODES,
            instructions_suffix="For the NPC recipe goal only. Return pending steps, not outcomes."))
        metadata[NPC_RECIPE_QUESTION] = {
            "entity_type": "npc", "entity_id": plan.character_id,
            "decision_type": "npc_recipe", "source_event_ids": [plan.source_event_id],
        }
        return NpcRecipeCandidate(plan, caps, deps, scope)
    return None


def resolve_npc_recipe_plan(world, state, candidate, result):
    """Rebind the graph and construct a pending F6 proposal, not a mutation."""
    if candidate is None:
        return None
    plan = candidate.local_plan
    actor_key = "character:" + plan.character_id
    package = resolve_world_profile(world.world_bible).rule_package
    from app.services.ure_dynamic_recipe import _catalog
    caps = _catalog(world, state, package, actor_key) if package is not None else {}
    caps = {key: cap for key, cap in caps.items()
            if all(write.startswith(actor_key + ".") for write in cap.writes)}
    deps = build_recipe_dependencies(world, state, actor_key=actor_key,
                                     scope=candidate.scope, capabilities=caps)
    if deps != candidate.dependencies:
        return None
    outcome = request_recipe_from_result(
        result, dependencies=deps, registered_capabilities=caps,
        telemetry=RECIPE_TELEMETRY, cache=RECIPE_CACHE, source="npc",
        question_key=NPC_RECIPE_QUESTION)
    if not outcome.ok:
        return None
    graph = outcome.admitted.graph
    if not 2 <= len(graph.nodes) <= NPC_RECIPE_MAX_NODES:
        return None
    # The existing F6 step schema supports up to five predecessors. Refuse
    # excess dependencies instead of dropping edges to fit.
    nodes = {node.node_id: node for node in graph.nodes}
    binding = {item.node_id: item.capability for item in outcome.admitted.bindings}
    steps = []
    for node_id in graph.order():
        predecessors = [source for source, target in graph.edges if target == node_id]
        if len(predecessors) > 5:
            return None
        cap = binding[node_id]
        node = nodes[node_id]
        # Deliberately pending/non-autonomous until a separate trusted action
        # consumer is available. A generic prepare/investigate step must not
        # masquerade as a completed mathematical solver operation.
        steps.append(NPCPlanStepDefinition(
            id=node_id, title=cap.label, action_type="other",
            description=f"待核验规则 {cap.capability_id}；次数 {node.repeat}；未执行。",
            location_id=plan.steps[0].location_id,
            depends_on_step_ids=predecessors))
    return plan.model_copy(update={
        "steps": steps,
        "rationale": "依据已知任务证据及当前已注册规则提出待核验工序；不代表已执行或成功。",
    })
