"""OAE-01: opt-in organization policy over canonical FactionState.

No parallel roster, inferred authority, resource ledger or mutable cache.
Unconfigured factions retain legacy behavior. Configured factions require
explicit reviewed roles and actual membership for each group action.
"""
from collections import Counter
from typing import Literal

from pydantic import Field, StrictInt, StrictStr, StrictBool

from app.domain.entities import DomainModel
from app.services.oae2_governance import GovernancePolicy
from app.services.oae2_campaign import CampaignPolicy
from app.services.oae2_opportunity import OpportunityPolicy, MeritPolicy
from app.services.oae2_order_opportunity import OrderOpportunityPolicy
from app.services.oae2_authority import Institution, Jurisdiction

CONFIG = "eden_oae_organizations"
Action = Literal["diplomacy", "trade", "intelligence", "sabotage",
                 "mobilization", "conflict", "internal_reform", "other"]


class Office(DomainModel):
    title: StrictStr = Field(min_length=1, max_length=80)
    actions: list[Action] = Field(default_factory=list, max_length=8)
    rank: StrictInt = Field(default=0, ge=0, le=100)
    reports_to: StrictStr | None = Field(default=None,min_length=1,max_length=64)
    jurisdictions: dict[Action,Jurisdiction] = Field(default_factory=dict,max_length=8)


class LocalDecisionPolicy(DomainModel):
    personal_weight: StrictInt = Field(default=1, ge=0, le=10)
    organization_weight: StrictInt = Field(default=2, ge=0, le=10)
    allied_weight: StrictInt = Field(default=1, ge=0, le=10)
    action_cost: StrictInt = Field(default=15, ge=1, le=1000)
    risk_weight: StrictInt = Field(default=1, ge=0, le=10)
    cohesion_target: StrictInt = Field(default=80, ge=0, le=100)
    influence_target: StrictInt = Field(default=70, ge=0, le=100)


class GovernanceIntent(DomainModel):
    # Reviewed subjective opportunity, NOT advance consent or a state change.
    evidence_event_id: StrictStr = Field(min_length=1, max_length=96)
    target_benefit: StrictInt = Field(ge=-100, le=100)
    target_cost: StrictInt = Field(default=10, ge=1, le=100)
    leader_benefit: StrictInt = Field(default=30, ge=-100, le=100)


class ReviewedRecipeTemplate(DomainModel):
    # A bounded graph over existing U11 capability IDs, never executable code.
    capabilities: list[StrictStr] = Field(min_length=2, max_length=6)
    edges: list[list[StrictInt]] = Field(default_factory=list, max_length=15)


class OperatingShift(DomainModel):
    """Reviewed recurring conversion using canonical organization stocks."""
    location_id: StrictStr = Field(min_length=1, max_length=64)
    start_minute: StrictInt = Field(ge=0, le=1439)
    minutes: StrictInt = Field(ge=1, le=120)
    inputs: dict[StrictStr, StrictInt] = Field(min_length=1, max_length=4)
    outputs: dict[StrictStr, StrictInt] = Field(min_length=1, max_length=4)
    standard_weight: StrictInt = Field(default=100, ge=1, le=100)
    failure_weight: StrictInt = Field(default=0, ge=0, le=100)
    # Reviewed economic benefit determines whether to start; actual output
    # and cost are independently computed by URE, never by this coefficient.
    benefit: StrictInt = Field(default=30, ge=-100, le=100)
    minimum_members: StrictInt = Field(default=1, ge=1, le=100)


class PoliticalPolicy(DomainModel):
    """Reviewed scene-specific influence competition, not voting authority."""
    autonomous: StrictBool = True
    action: Action = "diplomacy"
    weights: dict[Literal["authority", "strength", "support", "support_strength",
                          "resources", "influence", "reputation", "intelligence"], StrictInt] = Field(
        default_factory=lambda: {"authority": 1, "strength": 1, "support": 2,
                                 "support_strength": 1, "resources": 1, "influence": 1,
                                 "reputation": 1, "intelligence": 1},
        min_length=1, max_length=8)
    exponent: StrictInt = Field(default=1, ge=1, le=4)
    stake: StrictInt = Field(default=2, ge=1, le=10)
    interval_minutes: StrictInt = Field(default=60, ge=15, le=1440)
    rivalry_threshold: StrictInt = Field(default=20, ge=1, le=100)
    opponent_prior: StrictInt = Field(default=60, ge=1, le=1000)
    personal_reward: StrictInt = Field(default=40, ge=0, le=100)
    organization_reward: StrictInt = Field(default=20, ge=0, le=100)
    failure_loss: StrictInt = Field(default=30, ge=0, le=100)
    ambition_weight: StrictInt = Field(default=2, ge=0, le=10)


class OrganizationPolicy(DomainModel):
    owner_briefings: StrictBool = False
    kind: Literal["organization", "department", "faction", "alliance"] = "organization"
    parent_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    decision: LocalDecisionPolicy = Field(default_factory=LocalDecisionPolicy)
    politics: PoliticalPolicy | None = None
    governance: GovernancePolicy | None = None
    campaign: CampaignPolicy | None = None
    opportunities: dict[StrictStr, OpportunityPolicy] = Field(default_factory=dict,max_length=8)
    order_opportunities: dict[StrictStr, OrderOpportunityPolicy] = Field(default_factory=dict,max_length=8)
    merit: MeritPolicy | None = None
    institution: Institution | None = None
    # Reviewed goal -> ordered URE capability IDs. Rebound at creation/execution.
    recipe_templates: dict[StrictStr, list[StrictStr] | ReviewedRecipeTemplate] = Field(default_factory=dict, max_length=8)
    governance_intents: dict[StrictStr, GovernanceIntent] = Field(default_factory=dict, max_length=8)
    creative_recipe_goals: list[StrictStr] = Field(default_factory=list, max_length=8)
    operating_shift: OperatingShift | None = None
    offices: dict[StrictStr, Office] = Field(default_factory=dict, max_length=16)
    assignments: dict[StrictStr, StrictStr] = Field(default_factory=dict, max_length=100)
    strength_attributes: dict[Action, StrictStr] = Field(default_factory=dict, max_length=8)
    controlled_resources: dict[Action, StrictStr] = Field(default_factory=dict, max_length=8)


class OrganizationPolicies(DomainModel):
    version: Literal[1] = 1
    economic_batch_size: StrictInt | None = Field(default=None, ge=1, le=4)
    organizations: dict[StrictStr, OrganizationPolicy] = Field(max_length=50)


def opportunity_errors(world, faction, key, rule):
    """Shared validation of organization work, independent of model output."""
    names = set(rule.inputs) | set(rule.outputs)
    errors = []
    if not 1 <= len(key) <= 64:
        errors.append("ID长度须为1至64")
    if sum(loc.id == rule.location_id for loc in world.world_bible.locations) != 1:
        errors.append("location_id须对应唯一地点")
    if not names <= set(faction.resources):
        errors.append("inputs和outputs均须使用本组织faction.resources中的原始名称")
    if set(rule.inputs) & set(rule.outputs):
        errors.append("inputs与outputs不可重叠")
    if set(rule.values) != names or any(not 1 <= v <= 100 for v in rule.values.values()):
        errors.append("values键须恰为全部投入和产出的并集，每项1至100")
    if (set(rule.demand) != set(rule.outputs)
            or any(not rule.outputs[k] <= v <= 100 for k, v in rule.demand.items())):
        errors.append("demand键须恰为outputs的键，数值不低于对应产量且不超过100")
    if any(not 1 <= v <= 20 for v in (*rule.inputs.values(), *rule.outputs.values())):
        errors.append("inputs与outputs数量须为1至20")
    if rule.ability_attribute is None and rule.minimum_ability != 0:
        errors.append("未指定ability_attribute时minimum_ability须为0")
    return errors


def policies(world):
    mechanics = world.world_bible.mechanics
    if CONFIG not in mechanics:
        return {}
    configured = OrganizationPolicies.model_validate(mechanics[CONFIG]).organizations
    factions = Counter(f.id for f in world.world_bible.factions)
    characters = Counter(c.id for c in world.world_bible.characters)
    static = {c.id: c.faction_ids for c in world.world_bible.characters}
    for org_index, (faction_id, policy) in enumerate(configured.items()):
        if factions[faction_id] != 1 or not 1 <= len(faction_id) <= 64:
            raise ValueError("OAE organization must reference a unique faction")
        if policy.parent_id is not None and policy.parent_id not in configured:
            raise ValueError("OAE parent must be a configured organization")
        faction = next(f for f in world.world_bible.factions if f.id == faction_id)
        if any(not 1 <= len(key) <= 64 for key in policy.strength_attributes.values()):
            raise ValueError("OAE invalid strength attribute")
        if any(key not in faction.resources for key in policy.controlled_resources.values()):
            raise ValueError("OAE resource must belong to the organization")
        if policy.politics is not None and (not any(policy.politics.weights.values())
                or any(not 0 <= weight <= 10 for weight in policy.politics.weights.values())):
            raise ValueError("OAE invalid reviewed political weights")
        gov=policy.governance
        if gov is not None and (
                any(not 0<=weight<=100 or characters[actor]!=1 for actor,weight in gov.weights.items())
                or len(set(gov.offices))!=len(gov.offices)
                or not set(gov.offices)<=set(policy.offices)
                or gov.mode=="strength" and gov.strength_attribute is None
                or gov.operating_decisions and (gov.mode=="strength" or policy.operating_shift is None)):
            raise ValueError("invalid reviewed governance policy")
        campaign=policy.campaign
        if campaign is not None and (gov is None or not gov.autonomous or gov.mode=="appointment"
                or campaign.deadline_minutes<=campaign.prepare_minutes
                or campaign.resource is not None and campaign.resource not in faction.resources
                or campaign.resource is None and campaign.minimum_resource!=0):
            raise ValueError("invalid reviewed political campaign policy")
        for index, (key, opportunity) in enumerate(policy.opportunities.items()):
            errors = opportunity_errors(world, faction, key, opportunity)
            if errors:
                # Keep the public 409 code stable. Only positional references
                # and fixed validation hints are exposed to the draft reviewer.
                error = ValueError("invalid reviewed organization opportunity")
                error.add_note(f"organizations[{org_index}].opportunities[{index}]: " + "；".join(errors))
                raise error
            if opportunity.technology is not None:
                from app.services.oae2_opportunity import validate_technology_binding
                validate_technology_binding(world,opportunity)
        if any(rule.strategic_goal or rule.prepares for rule in policy.opportunities.values()):
            from app.services.oae2_opportunity import validate_strategy
            validate_strategy(world,faction_id,policy.opportunities)
        for key,rule in policy.order_opportunities.items():
            if (not 1<=len(key)<=64 or sum(l.id==rule.location_id for l in world.world_bible.locations)!=1
                    or sum(e.ref.kind=="purchase_contract" and e.ref.id==key for e in world.world_bible.entities)!=1):
                raise ValueError("invalid reviewed standing purchase opportunity")
        shift = policy.operating_shift
        if shift is not None and (
                shift.start_minute + shift.minutes > 1440
                or sum(l.id == shift.location_id for l in world.world_bible.locations) != 1
                or not (set(shift.inputs) | set(shift.outputs)).issubset(faction.resources)
                or set(shift.inputs) & set(shift.outputs)
                or any(not 1 <= amount <= 20 for amount in (*shift.inputs.values(), *shift.outputs.values()))):
            raise ValueError("OAE invalid reviewed operating shift")
        if (len(set(policy.creative_recipe_goals)) != len(policy.creative_recipe_goals)
                or any(not 1 <= len(goal_id) <= 64 for goal_id in policy.creative_recipe_goals)
                or set(policy.creative_recipe_goals) & set(policy.recipe_templates)):
            raise ValueError("OAE creative goals must be distinct from reviewed local templates")
        for goal_id, template in policy.recipe_templates.items():
            rules = template if isinstance(template, list) else template.capabilities
            if isinstance(template, ReviewedRecipeTemplate):
                # Canonical forward edges guarantee the s0..s5 order is a
                # valid topological order. U11 checks overlapping writes/time.
                if any(len(edge) != 2 or not 0 <= edge[0] < edge[1] < len(rules)
                       for edge in template.edges) or len({tuple(edge) for edge in template.edges}) != len(template.edges):
                    raise ValueError("OAE invalid reviewed recipe edges")
            if (not 1 <= len(goal_id) <= 64 or not 2 <= len(rules) <= 6
                    or any(not 1 <= len(rule) <= 64 or not rule.isascii()
                           or not all(ch.isalnum() or ch in "_-" for ch in rule) for rule in rules)):
                raise ValueError("OAE invalid reviewed recipe template")
        for office_id, office in policy.offices.items():
            if not 1 <= len(office_id) <= 64 or len(set(office.actions)) != len(office.actions):
                raise ValueError("OAE invalid office identity or duplicate permission")
        roster = [c.id for c in world.world_bible.characters if faction_id in c.faction_ids]
        if len(roster) > 100 or len(roster) != len(set(roster)) or any(
                not 1 <= len(actor_id) <= 64 or characters[actor_id] != 1 for actor_id in roster):
            raise ValueError("OAE invalid initial organization roster")
        for actor_id, office_id in policy.assignments.items():
            if (characters[actor_id] != 1 or not 1 <= len(actor_id) <= 64
                    or faction_id not in static[actor_id]
                    or office_id not in policy.offices):
                raise ValueError("OAE initial office requires unique authored membership")
        seen = {faction_id}
        parent = policy.parent_id
        while parent is not None:
            if parent not in configured or parent in seen or len(seen) >= 8:
                raise ValueError("OAE invalid hierarchy, cycle or depth limit")
            seen.add(parent)
            parent = configured[parent].parent_id
    from app.services.oae2_authority import validate_policies
    validate_policies(world,configured)
    return configured


def organization_roster(world, state, faction_id):
    """Derive membership and offices from reviewed initial facts and durable N03 receipts.

    FactionState remains the roster authority at action time. Replaying the
    bounded accepted N03 records also prevents legacy normalization resurrecting
    a departed member or an old office. No second writable roster is created.
    """
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    policy = policies(world)[faction_id]
    members = {c.id for c in world.world_bible.characters if faction_id in c.faction_ids}
    offices = dict(policy.assignments)
    from app.services import npl_social_information as n03
    changes = []
    for entity in n03.definitions(world):
        _, spec, digest = n03.config_for(world, entity.ref.storage_key)
        if spec.faction_id != faction_id or spec.operation not in {
            "membership_change", "authority_change"
        }:
            continue
        row = n03._row(world, state, entity, digest)
        if row is None:
            continue
        facts = row.components[n03.STATE].data
        if (facts["source_id"] != spec.source_event_id
                or facts["receipt_id"] != n03._receipt(entity.ref.storage_key, spec.source_event_id)):
            raise ValueError("OAE invalid durable change identity")
        changes.append((facts["accepted_turn"], facts["receipt_id"], spec))
    seen = set()
    for turn, _, spec in sorted(changes, key=lambda item: item[:2]):
        key = (turn, spec.target_id)
        if key in seen:
            raise ValueError("OAE ambiguous same-turn organization change")
        seen.add(key)
        target = spec.target_id
        if spec.operation == "membership_change":
            if spec.membership_mode == "leave":
                if target not in members:
                    raise ValueError("OAE departure requires membership")
                members.remove(target)
            else:
                if target in members or len(members) >= 100:
                    raise ValueError("OAE duplicate or excessive membership")
                members.add(target)
            offices.pop(target, None)
        elif target not in members:
            raise ValueError("OAE office requires membership")
        elif spec.office_id is not None:
            offices[target] = spec.office_id
        else:
            offices.pop(target, None)
    from app.services.oae2_lifecycle import roster_overlay
    return roster_overlay(world,state,faction_id,members,offices)


def permitted(world, state, faction_id, actor_id, action):
    """Explicit office authority; neither parent membership nor strength grants it."""
    try:
        from app.services.npl3_spawn import project_world,PREFIX
        world=project_world(world,state)
        from app.services.npl3_life import dead
        from app.services.oae2_lifecycle import retired,PREFIX as OAE2_PREFIX
        if retired(state,faction_id) or dead(world,state,actor_id):
            return False
        configured = policies(world)
        if faction_id not in configured:
            return not faction_id.startswith((PREFIX,OAE2_PREFIX))
        policy = configured[faction_id]
        rows = [r for r in state.faction_states if r.faction_id == faction_id]
        if len(rows) != 1 or rows[0].member_character_ids.count(actor_id) != 1:
            return False
        members, offices = organization_roster(world, state, faction_id)
        if actor_id not in members or sorted(rows[0].member_character_ids) != sorted(members):
            return False
        office = policy.offices.get(offices.get(actor_id, ""))
        if office is None or action not in office.actions:
            return False
        if policy.institution is None:
            return True
        from app.services.oae2_authority import authorized
        return authorized(world,state,configured,faction_id,actor_id,offices[actor_id],action)
    except (ValueError, TypeError, KeyError):
        return False


def internal_target_allowed(world, faction_id, action, action_id, actor_ids, target_ids):
    """Only an exact reviewed N03 reform can target a person without another faction."""
    try:
        if action != "internal_reform" or faction_id not in policies(world) or len(target_ids) != 1:
            return False
        from app.services import npl_social_information as n03
        return any(
            spec.operation in {"membership_change", "authority_change"}
            and spec.faction_id == faction_id and spec.source_event_id == action_id
            and spec.actor_id in actor_ids and spec.target_id == target_ids[0]
            for _, spec, _ in (n03.config_for(world, e.ref.storage_key)
                               for e in n03.definitions(world))
        )
    except (ValueError, TypeError, KeyError):
        return False


def reviewed_consent_interaction_allowed(world, event_id, actor_id, target_id,
                                         interaction_type, protagonist_id):
    """Reserve reviewed NPC consent identities for exact autonomous cooperation.

    A generic story event or unrelated interaction must not fulfill a reviewed
    organization contract merely by copying its event ID.
    """
    configured = policies(world)
    if not configured:
        return True
    from app.services import npl_social_information as n03
    specs = [spec for _, spec, _ in (
        n03.config_for(world, e.ref.storage_key) for e in n03.definitions(world)
    ) if spec.faction_id in configured and spec.consent_event_id == event_id]
    if not specs:
        return True
    return (len(specs) == 1 and interaction_type == "cooperation"
            and actor_id != protagonist_id and actor_id == specs[0].target_id
            and target_id == specs[0].actor_id)


def power_profile(world, state, faction_id, actor_id, action):
    """Internal scene/action-specific dimensions; never a grant of authority.

    Strength uses the configured live attribute without clipping supernatural
    differences. Controlled resources only count when this office can act.
    Influence is actual incoming positive trust/respect, not an invented rank.
    This is an internal projection, not a player/NPC knowledge payload.
    """
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    policy = policies(world)[faction_id]
    members, assignments = organization_roster(world, state, faction_id)
    rows = [r for r in state.faction_states if r.faction_id == faction_id]
    if len(rows) != 1:
        raise ValueError("OAE unique faction state required")
    row = rows[0]
    office = policy.offices.get(assignments.get(actor_id, ""))
    authority = permitted(world, state, faction_id, actor_id, action)
    attributes = state.entity_attributes.get("character:" + actor_id, {})
    raw = attributes.get(policy.strength_attributes.get(action, ""))
    strength = raw if type(raw) is int else None
    resource = policy.controlled_resources.get(action)
    support = sum(max(0, r.trust) + max(0, r.respect)
                  for r in state.npc_relationships
                  if r.target_character_id == actor_id and r.source_character_id in members
                  and r.source_character_id != actor_id)
    from app.services.oae2_membership import active_support,active_alliances
    pledged=active_support(world,state,faction_id)
    from app.services.oae2_opportunity import merit
    contribution=merit(state,faction_id,actor_id) if policy.merit else 0
    control={}
    available=row.resource_levels.get(resource) if authority and resource else None
    if policy.institution:
        from app.services.oae2_authority import control_profile
        control=control_profile(world,state,faction_id,actor_id,action)
        if available is not None and control["debit_limits"] is not None:
            available=min(available,control["debit_limits"].get(resource,0))
    return {**control,**({"merit":contribution,"earned_influence":max(0,contribution)*policy.merit.reputation_weight}
               if policy.merit else {}),
            "pledged_support_count":len(pledged),
            "active_alliance_count":sum(faction_id in pair for pair in active_alliances(world,state)),
            "member": actor_id in members and actor_id in row.member_character_ids,
            "authorized": authority, "office_rank": office.rank if office else None,
            "strength": strength,
            "controlled_resource": available,
            "support": support}


def perceived_power(world, state, faction_id, viewer_id, actor_id, action):
    """Only directly known relationship evidence; never expose hidden aggregate power."""
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    actual = power_profile(world, state, faction_id, actor_id, action) if viewer_id == actor_id else None
    relations = [r for r in state.npc_relationships
                 if r.source_character_id == viewer_id and r.target_character_id == actor_id]
    from app.services import npl_social_information as n03
    policy = policies(world)[faction_id]
    observed = []
    for entity in n03.definitions(world):
        _, spec, digest = n03.config_for(world, entity.ref.storage_key)
        if (spec.faction_id != faction_id or spec.target_id != actor_id
                or spec.operation not in {"authority_change", "membership_change"}):
            continue
        row = n03._row(world, state, entity, digest)
        if row is None:
            continue
        facts = row.components[n03.STATE].data
        events = [e for e in state.events if e.id == facts["receipt_id"]
                  and viewer_id in e.known_by_character_ids]
        if len(events) == 1:
            rank = policy.offices[spec.office_id].rank if spec.office_id else None
            observed.append((facts["accepted_turn"], rank))
    from app.services.oae2_governance import history,identity
    motions,_,closed=history(state)
    for key,r in closed.items():
        m=motions[key].motion
        if (r.faction==faction_id and r.status=="passed"
                and actor_id in (m.incumbent,m.candidate)
                and any(e.id==identity(r) and viewer_id in e.known_by_character_ids for e in state.events)):
            rank=policy.offices[m.office].rank if m.candidate==actor_id else None
            observed.append((r.turn,rank))
    latest = max(observed, key=lambda item: item[0]) if observed else None
    from app.services.oae2_opportunity import merit
    known_control={}
    if policy.institution:
        from app.services.oae2_authority import records as authority_records
        own=actual is not None
        known_control={"own_nominal_authority":actual["nominal_authority"] if own else None,
            "own_effective_authority":actual["effective_authority"] if own else None,
            "known_authority_events":[{"kind":r.kind,"issuer":r.issuer,"recipient":r.recipient,
                "expires":r.expires} for r in authority_records(state) if r.faction==faction_id and r.action==action
                and viewer_id in {r.issuer,r.recipient} and actor_id in {r.issuer,r.recipient}][-4:]}
    return {**known_control,**({"known_merit":merit(state,faction_id,actor_id,viewer=viewer_id)} if policy.merit else {}),
            "own_authority": actual["authorized"] if actual is not None else None,
            "own_rank": actual["office_rank"] if actual is not None else None,
            "last_known_rank": latest[1] if latest else None,
            "last_known_turn": latest[0] if latest else None,
            "direct_respect": relations[0].respect if len(relations) == 1 else None,
            "direct_trust": relations[0].trust if len(relations) == 1 else None}
