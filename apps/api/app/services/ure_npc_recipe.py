"""U11 NPC recipe proposals: bounded graph choices, F6 remains plan authority.

An existing evidence-bound local task candidate supplies actor, goal, source and
location. A model may propose alternative pending steps, never an NPC action,
completion, resource debit or world outcome.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from hashlib import sha256

from app.schemas import NPCPlanStepDefinition
from app.services.decision_router import _explicit_recipe_request
from app.services.ure_recipe_capabilities import build_recipe_capabilities
from app.services.ure_recipe_consumer import (
    RECIPE_CACHE, RECIPE_TELEMETRY, question_payload, request_recipe_from_result,
)
from app.services.ure_recipe_dependencies import build_recipe_dependencies
from app.services.world_profile import resolve_world_profile
from app.services.llm_client import OpenAICompatibleClient, parse_json_content

NPC_RECIPE_QUESTION = "npc_recipe_proposal"
NPC_RECIPE_MAX_NODES = 6
NPC_RECIPE_OUTPUT_TOKENS = 1200
PLAN_MARKER = "u11-recipe:"
STEP_MARKER = "u11-cap:"
WAIT_ACTIONS = frozenset({"等待", "等一等", "休息", "wait"})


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
        if _oae_reserved_goal(world, state, plan):
            continue  # OAE novel workflows use the primary creative port, not JEV.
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
    return _draft_from_admitted(world, plan, outcome.admitted)


def _draft_from_admitted(world, plan, admitted):
    graph = admitted.graph
    if not 2 <= len(graph.nodes) <= NPC_RECIPE_MAX_NODES:
        return None
    # The existing F6 step schema supports up to five predecessors. Refuse
    # excess dependencies instead of dropping edges to fit.
    nodes = {node.node_id: node for node in graph.nodes}
    binding = {item.node_id: item.capability for item in admitted.bindings}
    steps = []
    for node_id in graph.order():
        predecessors = [source for source, target in graph.edges if target == node_id]
        if len(predecessors) > 5:
            return None
        cap = binding[node_id]
        node = nodes[node_id]
        # Remain pending until the trusted local waiting scheduler settles
        # the graph. Ordinary narrative actions cannot complete these steps.
        steps.append(NPCPlanStepDefinition(
            id=node_id, title=cap.label, action_type="other",
            description=f"{STEP_MARKER}{cap.capability_id}:{node.repeat}",
            location_id=plan.steps[0].location_id,
            depends_on_step_ids=predecessors))
    draft = plan.model_copy(update={"steps": steps, "rationale": PLAN_MARKER + graph.recipe_id})
    payload = _read_steps(draft, graph.recipe_id)
    commitment = _plan_configuration(world, draft, payload, plan.source_event_id)
    return draft.model_copy(update={"rationale": PLAN_MARKER + graph.recipe_id + ":" + commitment})


def _oae_reserved_goal(world, state, plan):
    from app.services.oae_organization import policies, organization_roster
    for fid, policy in policies(world).items():
        if plan.goal_id in policy.recipe_templates or plan.goal_id in policy.creative_recipe_goals:
            members, _ = organization_roster(world, state, fid)
            if plan.character_id in members:
                return True
    return False


def _oae_creative_faction(world, state, plan):
    from app.services.oae_organization import policies, permitted, organization_roster
    configured = policies(world)
    for fid, policy in configured.items():
        if plan.goal_id in policy.recipe_templates:
            members, _ = organization_roster(world, state, fid)
            if plan.character_id in members:
                return None  # Never bypass a reviewed local template via model creativity.
    eligible = [fid for fid, policy in configured.items()
                if plan.goal_id in policy.creative_recipe_goals
                and permitted(world, state, fid, plan.character_id, "internal_reform")]
    return eligible[0] if len(eligible) == 1 else None


def _creative_id(fid, goal_id, payload):
    nodes = sorted([[n["node_id"], n["capability_id"], n.get("repeat", 1)]
                    for n in payload["nodes"]])
    edges = sorted(payload.get("edges", []))
    return "oae-ai-" + sha256(json.dumps([fid, goal_id, nodes, edges],
                ensure_ascii=True, separators=(",", ":")).encode("ascii")).hexdigest()[:32]


def _oae_creative_candidate(world, state, local_plans):
    """Only a reviewed actor-owned goal with no local template may escalate."""
    from app.services.ure_dynamic_recipe import _catalog
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return None
    for plan in local_plans:
        if (not _oae_creative_faction(world, state, plan)
                or any(s.action_type == "travel" for s in plan.steps)
                or not plan.steps or not plan.steps[0].location_id):
            continue
        actor_key = "character:" + plan.character_id
        caps = {key: cap for key, cap in _catalog(world, state, package, actor_key).items()
                if all(write.startswith(actor_key + ".") for write in cap.writes)}
        if not 2 <= len(caps) <= 18:
            continue
        scope = ("ephemeral", "npc-plan:" + plan.id)
        deps = build_recipe_dependencies(world, state, actor_key=actor_key,
                                         scope=scope, capabilities=caps)
        return NpcRecipeCandidate(plan, caps, deps, scope)
    return None


async def request_oae_creative_recipe(world, state, local_plans, *, scheduler,
                                      accepted_state, runtime_metadata, turn_index):
    """Reuse the claimed F4 social slot and primary budget/usage ledger.
    Returns (slot_consumed, admitted_pending_plan). No outcome or new authority.
    """
    from app.services.budget_manager import check_runtime_budget
    from app.services.usage_tracking import append_runtime_usage
    from app.services.routing_telemetry import record, record_port_error
    from app.services.ure_recipe_admission import admit_recipe_proposal
    candidate = _oae_creative_candidate(world, state, local_plans)
    if candidate is None:
        return False, None
    port = OpenAICompatibleClient()
    if not port.configured:
        return False, None
    plan = candidate.local_plan
    context = {"npc_recipe_goal": plan.title,
               "recipe_capabilities": [cap.prompt_record() for cap in candidate.capabilities.values()]}
    question = question_payload(NPC_RECIPE_QUESTION, max_nodes=NPC_RECIPE_MAX_NODES,
        instructions_suffix="Only propose a pending graph. Return JSON, not prose or outcomes.")
    messages = [
        {"role": "system", "content": "Return a JSON object satisfying the recipe schema. Only use the provided capability IDs; never add effects or authority."},
        {"role": "user", "content": json.dumps({"state": context, "question": question},
                                              ensure_ascii=False, separators=(",", ":"))},
    ]
    budget = check_runtime_budget(runtime_metadata.budget, "primary",
        json.dumps(messages, ensure_ascii=False), NPC_RECIPE_OUTPUT_TOKENS, reserve_story_budget=True, purpose="social_simulation")
    metadata = {NPC_RECIPE_QUESTION: {"entity_type": "npc", "entity_id": plan.character_id,
                 "decision_type": "npc_recipe", "source_event_ids": [plan.source_event_id]}}
    admission = scheduler.admit_batch(accepted_state, context, question, metadata,
                                      budget_allowed=budget.allowed)
    if not admission.allowed:
        return True, None
    record("social_port", "attempted", 1)
    result = None
    failed_usage = None
    try:
        result = await port.complete(messages, max_tokens=NPC_RECIPE_OUTPUT_TOKENS)
        record("social_port", "received")
    except Exception as error:
        from app.services.model_attempts import AttemptAdmissionError
        if isinstance(error, AttemptAdmissionError):
            record("social_port", "budget_denied")
            return True, None
        failed_usage = getattr(error, "eden_attempt_usage", None)
        record_port_error("social_port", error)
    append_runtime_usage(runtime_metadata, turn_index=turn_index, provider="primary",
        task_type="social_simulation", model=result.model if result is not None else port.model,
        usage=result.usage if result is not None else failed_usage, estimated_cost_usd=budget.estimated_cost_usd)
    try:
        if result is None or len(result.content) > 20000:
            return True, None
        payload = parse_json_content(result.content)
        # First admit the untrusted structure; then stamp its local identity.
        admitted = admit_recipe_proposal(payload, source="oae-primary",
                                         registered_capabilities=candidate.capabilities)
        if len(admitted.graph.nodes) > NPC_RECIPE_MAX_NODES:
            return True, None
        fresh = _oae_creative_candidate(world, state, (plan,))
        fid = _oae_creative_faction(world, state, plan)
        if fresh is None or fresh.dependencies != candidate.dependencies or fid is None:
            return True, None
        payload = {**payload, "recipe_id": _creative_id(fid, plan.goal_id, payload)}
        admitted = admit_recipe_proposal(payload, source="oae-primary",
                                         registered_capabilities=fresh.capabilities)
        draft = _draft_from_admitted(world, plan, admitted)
        if draft is not None and validate_recipe_creation(world, state, draft):
            record("recipe_port", "admitted")
            return True, draft
    except (ValueError, TypeError, KeyError, AttributeError):
        pass
    record("recipe_port", "rejected")
    return True, None


def _oae_template_payload(world, state, plan):
    """Select one unambiguous live reviewed sequence, with no stored authority."""
    from app.services.oae_organization import policies, permitted
    matches = [(fid, policy.recipe_templates[plan.goal_id])
               for fid, policy in policies(world).items()
               if plan.goal_id in policy.recipe_templates
               and permitted(world, state, fid, plan.character_id, "internal_reform")]
    if len(matches) != 1:
        return None
    fid, template = matches[0]
    rules = template if isinstance(template, list) else template.capabilities
    edges = ([[i-1, i] for i in range(1, len(rules))] if isinstance(template, list)
             else sorted(template.edges, key=lambda edge: (edge[1], edge[0])))
    recipe_id = "oae-" + sha256(repr((fid, plan.goal_id, rules, edges)).encode()).hexdigest()[:32]
    nodes = [{"node_id": f"s{i}", "capability_id": key, "repeat": 1}
             for i, key in enumerate(rules)]
    return {"version": 2, "recipe_id": recipe_id, "nodes": nodes,
            "edges": [[f"s{a}", f"s{b}"] for a, b in edges]}


def select_local_oae_recipe(world, state, local_plans):
    """Reuse U11 graph admission and F6 plan acceptance without JEV.
    Only actor-local reviewed capabilities; no shared ledger or role grant.
    Return a single existing pending task replacement, never an outcome.
    """
    from app.services.ure_dynamic_recipe import _catalog
    from app.services.ure_recipe_admission import admit_recipe_proposal
    for plan in local_plans:
        if (any(s.action_type == "travel" for s in plan.steps)
                or not plan.steps or not plan.steps[0].location_id):
            continue
        payload = _oae_template_payload(world, state, plan)
        if payload is None:
            continue
        package = resolve_world_profile(world.world_bible).rule_package
        if package is None:
            continue
        actor_key = "character:" + plan.character_id
        caps = {key: cap for key, cap in _catalog(world, state, package, actor_key).items()
                if all(write.startswith(actor_key + ".") for write in cap.writes)}
        try:
            admitted = admit_recipe_proposal(payload, source="oae-local", registered_capabilities=caps)
            draft = _draft_from_admitted(world, plan, admitted)
            if draft is not None and validate_recipe_creation(world, state, draft):
                return draft
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return None


def is_recipe_plan(plan):
    return plan.rationale.strip().startswith(PLAN_MARKER) or any(
        step.description.strip().startswith(STEP_MARKER) for step in plan.steps)


def _read_steps(plan, recipe_id):
    nodes = []
    edges = []
    for step in plan.steps:
        if (step.action_type != "other" or step.target_character_id is not None
                or not step.description.startswith(STEP_MARKER)):
            raise ValueError("invalid recipe plan step")
        fields = step.description[len(STEP_MARKER):].split(":")
        if len(fields) != 2 or not fields[1].isdigit():
            raise ValueError("invalid recipe plan capability")
        nodes.append({"node_id": step.id, "capability_id": fields[0], "repeat": int(fields[1])})
        edges.extend([[dep, step.id] for dep in step.depends_on_step_ids])
    return {"version": 2, "recipe_id": recipe_id, "nodes": nodes, "edges": edges}


def _plan_configuration(world, plan, payload, source_id):
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        raise ValueError("missing recipe package")
    rules = {node["capability_id"]: package.actions[node["capability_id"]].model_dump(mode="json")
             for node in payload["nodes"]}
    raw = [world.id, plan.id, plan.character_id, plan.goal_id, source_id,
           plan.title, [s.location_id for s in plan.steps], payload, rules]
    return sha256(json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                             allow_nan=False).encode("ascii")).hexdigest()


def _validated_payload(world, state, plan, source_id):
    from app.services.ure_dynamic_recipe import _catalog
    from app.services.ure_recipe_admission import admit_recipe_proposal
    if not plan.rationale.startswith(PLAN_MARKER):
        raise ValueError("missing trusted recipe plan marker")
    parts = plan.rationale[len(PLAN_MARKER):].split(":")
    if len(parts) != 2 or len(parts[1]) != 64:
        raise ValueError("invalid recipe plan commitment")
    payload = _read_steps(plan, parts[0])
    # Reserved OAE identity must still bind the identical live template and
    # office on every creation, reload and execution; revocation invalidates it.
    if parts[0].startswith("oae-ai-"):
        fid = _oae_creative_faction(world, state, plan)
        if fid is None or parts[0] != _creative_id(fid, plan.goal_id, payload):
            raise ValueError("OAE creative recipe authority or graph no longer available")
    elif parts[0].startswith("oae-") and payload != _oae_template_payload(world, state, plan):
        raise ValueError("OAE recipe template or authority no longer available")
    if _plan_configuration(world, plan, payload, source_id) != parts[1]:
        raise ValueError("recipe plan configuration changed")
    actor_key = "character:" + plan.character_id
    package = resolve_world_profile(world.world_bible).rule_package
    caps = {key: cap for key, cap in _catalog(world, state, package, actor_key).items()
            if all(write.startswith(actor_key + ".") for write in cap.writes)}
    admitted = admit_recipe_proposal(payload, source="f6", registered_capabilities=caps)
    if tuple(s.id for s in plan.steps) != tuple(admitted.graph.order()):
        raise ValueError("recipe plan is not in canonical dependency order")
    for step, binding in zip(plan.steps, admitted.bindings):
        if step.title != binding.capability.label:
            raise ValueError("recipe plan step label mismatch")
    return payload, admitted.graph


def validate_recipe_creation(world, state, proposal):
    """F3 independently proves the local evidence-bound origin and graph."""
    from app.services.local_npc_planner import propose_local_task_plans
    originals = [p for p in propose_local_task_plans(world, state) if p.id == proposal.id]
    if len(originals) != 1:
        return False
    original = originals[0]
    reviewed_oae = proposal.rationale.startswith(PLAN_MARKER + "oae-") and (
        _oae_template_payload(world, state, original) is not None
        or _oae_creative_faction(world, state, original) is not None)
    if ((not _explicit_recipe_request(original.title) and not reviewed_oae)
            or any(s.action_type == "travel" for s in original.steps)
            or not original.steps or not original.steps[0].location_id
            or (proposal.character_id, proposal.goal_id, proposal.title, proposal.source_event_id)
                != (original.character_id, original.goal_id, original.title, original.source_event_id)
            or any(s.location_id != original.steps[0].location_id for s in proposal.steps)):
        return False
    try:
        _validated_payload(world, state, proposal, proposal.source_event_id)
        return True
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def accepted_recipe_plan(world, state, plan_id):
    """A previously F6-accepted pending plan, revalidated at execution/replay."""
    from app.services.actor_evidence import actor_known_events
    from app.services.state_transition import resolve_npc_presence
    plans = [p for p in state.npc_plans if p.id == plan_id]
    if len(plans) != 1:
        raise ValueError("unique accepted recipe plan required")
    plan = plans[0]
    from app.services.npl3_life import dead
    if dead(world,state,plan.character_id):
        raise ValueError('deceased NPC cannot execute recipes')
    actors = [c for c in world.world_bible.characters if c.id == plan.character_id]
    goals = [g for g in state.npc_goals if (g.character_id, g.goal_id) == (plan.character_id, plan.goal_id)]
    if (len(actors) != 1 or actors[0].name == world.protagonist_name
            or actors[0].psychology is None or actors[0].simulation_tier != "supporting"
            or len([g for g in actors[0].goals if g.id == plan.goal_id]) != 1
            or len(goals) != 1 or goals[0].status != "active"
            or goals[0].last_updated_turn > state.turn_index
            or plan.status != "active" or plan.created_turn > state.turn_index
            or plan.updated_turn > state.turn_index or not plan.steps
            or plan.current_step_id != plan.steps[0].id
            or any(s.status != "pending" or s.progress != 0 or s.updated_turn > state.turn_index
                   for s in plan.steps)
            or any(p.id != plan.id and p.character_id == plan.character_id
                   and p.status in {"active", "paused"} for p in state.npc_plans)):
        raise ValueError("NPC recipe plan is no longer eligible")
    source = [e for e in actor_known_events(state, plan.character_id) if e.id == plan.last_event_id]
    if len(source) != 1:
        raise ValueError("NPC recipe evidence is no longer available")
    location = plan.steps[0].location_id
    tasks = [t for t in state.tasks if t.status in {"open", "in_progress"}
             and t.progress < 100 and t.goal_character_id == plan.character_id
             and t.goal_id == plan.goal_id and plan.character_id in t.owner_character_ids
             and t.location_id == location and plan.last_event_id in t.related_event_ids
             and t.created_turn <= state.turn_index and t.updated_turn <= state.turn_index
             and ("核查：" + t.title)[:100] == plan.title]
    if (not location or len(tasks) != 1 or source[0].location_id != location
            or any(s.location_id != location for s in plan.steps)):
        raise ValueError("NPC recipe task/location no longer eligible")
    expected_id = "local-plan-" + sha256(repr((plan.character_id, plan.goal_id,
        tasks[0].id, plan.last_event_id)).encode()).hexdigest()[:32]
    if plan.id != expected_id:
        raise ValueError("NPC recipe plan origin identity mismatch")
    payload, graph = _validated_payload(world, state, plan, plan.last_event_id)
    # Require an uninterrupted work location for the whole bounded interval.
    start = (state.day_index - 1) * 1440 + state.minute_of_day
    for instant in range(start, start + max(1, graph.declared_elapsed_minutes())):
        presence = [p for p in resolve_npc_presence(world, instant // 1440 + 1,
                     instant % 1440, state.npc_travel) if p.character_id == plan.character_id]
        if len(presence) != 1 or presence[0].location_id != location:
            raise ValueError("NPC is not present for the recipe interval")
    return plan, payload


def select_due_recipe_plan(world, state):
    """Local deterministic selection; no provider and no new goal/plan."""
    for plan in sorted(state.npc_plans, key=lambda p: (p.created_turn, p.character_id, p.id)):
        if not is_recipe_plan(plan):
            continue
        try:
            accepted_recipe_plan(world, state, plan.id)
            return plan.id
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return None

