"""OAE-02 local organization candidates; existing F4/F2/F3 owns acceptance."""
from hashlib import sha256

from app.schemas import FactionActionProposal, NPCInteractionProposal
from app.services.actor_evidence import actor_known_events
from app.services.oae_organization import policies, organization_roster, permitted
from app.services.runtime_scheduler import schedule_candidates, SOCIAL_LIMITS


def _personal(actor, state, action):
    active = {g.goal_id for g in state.npc_goals
              if g.character_id == actor.id and g.status == "active"}
    priority = max((g.priority for g in actor.goals if g.id in active), default=0)
    if actor.psychology is None:
        return priority
    facet, value = (("organization", "achievement") if action != "trade"
                    else ("compassion", "benevolence"))
    return priority + (actor.psychology.facet(facet) + actor.psychology.value(value) - 100) // 10


def _utility(actor, state, policy, action, benefit, allied=0, risk=0):
    return (policy.organization_weight * benefit
            + policy.personal_weight * _personal(actor, state, action)
            + policy.allied_weight * allied - policy.action_cost
            - policy.risk_weight * risk)


def trade_utility(actor, state, policy, balances, changes, relation):
    """Exact marginal scarcity benefit for a conserved exchange.
    With a one-unit swap this is surplus - scarcity - 1. Larger swaps
    account for diminishing benefit rather than assuming linear profit.
    """
    gain = -sum(2 * balances[key] * delta + delta * delta
                for key, delta in changes.items()) // 2
    if gain <= 0:
        return 0
    return _utility(actor, state, policy, "trade", gain,
                    max(0, relation) // 10, max(0, -relation))


def _reviewed_governance(world):
    from app.services import npl_social_information as n03
    configured = policies(world)
    if not any(p.governance_intents for p in configured.values()):
        return
    for definition in n03.definitions(world):
        _, spec, digest = n03.config_for(world, definition.ref.storage_key)
        policy = configured.get(spec.faction_id)
        if policy is not None and definition.ref.id in policy.governance_intents:
            yield definition, spec, digest, policy.governance_intents[definition.ref.id]


def local_governance_due(world, state):
    """Bounded exact reviewed turn, not a second clock or persistent queue."""
    from app.services import npl_social_information as n03
    for definition, spec, digest, _ in _reviewed_governance(world):
        if n03._row(world, state, definition, digest) is not None:
            continue
        if (spec.consent_event_id.startswith(f"turn-{state.turn_index}-npc-interaction-")
                or spec.source_event_id.startswith(f"turn-{state.turn_index}-faction-action-")):
            return True
    return False


def reserved_local_consent(world, event_id):
    return any(spec.consent_event_id == event_id for _, spec, _, _ in _reviewed_governance(world))


def select_local_governance_consents(world, state, *, local_actions=(), accepted_state=None):
    """The target decides independently. Only shared known evidence, its own
    goal/personality/relationship and reviewed subjective payoff enter consent.
    No permission, event or membership is granted here.
    """
    from app.services import npl_social_information as n03
    from app.services.state_transition import resolve_npc_presence, _safe_id
    configured = policies(world)
    if not configured:
        return ()
    actors = {c.id: c for c in world.world_bible.characters}
    presence = {p.character_id: p.location_id for p in resolve_npc_presence(
        world, state.day_index, state.minute_of_day, state.npc_travel)}
    for player in (c for c in actors.values() if c.name == world.protagonist_name):
        presence[player.id] = state.current_location_id
    candidates = []
    prefix = f"turn-{state.turn_index}-npc-interaction-"
    for definition, spec, digest, intent in _reviewed_governance(world):
        if (spec.operation not in {"membership_change", "authority_change"}
                or not spec.consent_event_id.startswith(prefix)
                or n03._row(world, state, definition, digest) is not None
                or any(e.id == spec.consent_event_id for e in state.events)):
            continue
        proposal_id = spec.consent_event_id[len(prefix):]
        # Independent accepted interaction must precede the reviewed reform.
        if not proposal_id or _safe_id(proposal_id) != proposal_id or len(proposal_id) > 64:
            continue
        if not any(spec.source_event_id.startswith(f"turn-{t}-faction-action-")
                   for t in range(state.turn_index + 1, state.turn_index + 9)):
            continue
        target, leader = actors.get(spec.target_id), actors.get(spec.actor_id)
        if (target is None or leader is None or target.name == world.protagonist_name
                or not permitted(world, state, spec.faction_id, leader.id, "internal_reform")
                or not presence.get(target.id) or presence.get(target.id) != presence.get(leader.id)):
            continue
        members, offices = organization_roster(world, state, spec.faction_id)
        if spec.operation == "membership_change":
            if (target.id in members) != (spec.membership_mode == "leave"):
                continue
        elif target.id not in members or (spec.revoke_office and target.id not in offices):
            continue
        evidence = [e for e in actor_known_events(state, target.id)
                    if e.id == intent.evidence_event_id and leader.id in e.known_by_character_ids
                    and e.turn_index < state.turn_index]
        if len(evidence) != 1:
            continue
        relation = next((r for r in state.npc_relationships
                         if r.source_character_id == target.id and r.target_character_id == leader.id), None)
        trust = (relation.trust - max(0, relation.tension)) // 10 if relation else 0
        score = intent.target_benefit - intent.target_cost + _personal(target, state, "trade") + trust
        if score <= 0:
            continue
        candidates.append((-score, definition.ref.id, NPCInteractionProposal(
            id=proposal_id, actor_character_id=target.id, target_character_id=leader.id,
            location_id=presence[target.id], interaction_type="cooperation",
            summary=f"{target.name}权衡自身利益后，同意已审核的组织变更。",
            caused_by_event_ids=[evidence[0].id])))
    ordered = [item[2] for item in sorted(candidates, key=lambda item: item[:2])]
    return schedule_candidates(local_actions, (), ordered, (),
        accepted_state=accepted_state if accepted_state is not None else state).interactions


def select_local_organization_actions(world, state, *, local_actions=(),
                                      local_consents=(), trigger_event_ids=None, accepted_state=None):
    """Deterministic positive utility or wait. No state mutation or provider.
    Trade needs two authorized representatives, common known evidence and
    positive marginal utility for both sides. Inventory is checked locally;
    hidden facts are not inserted into a character's knowledge or model input.
    """
    configured = policies(world)
    if not configured:
        return ()
    characters = {c.id: c for c in world.world_bible.characters}
    rows = {row.faction_id: row for row in state.faction_states}
    names = {f.id: f.name for f in world.world_bible.factions}
    reserved = {a.character_id for a in local_actions}
    reserved.update(key for p in local_consents for key in (p.actor_character_id, p.target_character_id))
    reps = {}
    for faction_id, policy in sorted(configured.items()):
        row = rows.get(faction_id)
        if row is None:
            continue
        members, assignments = organization_roster(world, state, faction_id)
        if sorted(row.member_character_ids) != sorted(members):
            continue
        eligible = []
        for actor_id in sorted(members):
            actor = characters.get(actor_id)
            office = policy.offices.get(assignments.get(actor_id, ""))
            if (actor is None or office is None or actor.name == world.protagonist_name
                    or actor_id in reserved or actor.simulation_tier == "background"):
                continue
            sources = sorted(
                (e for e in actor_known_events(state, actor_id)
                 if e.turn_index > row.last_updated_turn
                 and (trigger_event_ids is None or e.id in trigger_event_ids)
                 and e.event_type != "faction_action"),
                key=lambda e: (-e.turn_index, -e.importance, e.id),
            )
            if sources:
                eligible.append((actor, office, sources))
        reps[faction_id] = sorted(eligible, key=lambda item: (-item[1].rank, item[0].id))[:4]
    ranked = []

    from app.services.oae2_authority import operation_allowed,debit_map
    def add(score, faction_id, actor, source, action, summary, *, proposal_id=None, **kwargs):
        if score <= 0 or not operation_allowed(world,state,faction_id,actor.id,action,
                target=kwargs.get("target_faction_id"),debits=debit_map(kwargs.get("resource_deltas",{}))):
            return
        key = sha256(repr((state.turn_index, faction_id, actor.id, source.id,
                           action, kwargs)).encode()).hexdigest()[:32]
        proposal = FactionActionProposal(
            id=proposal_id or "oae-" + key, faction_id=faction_id, action_type=action,
            actor_character_ids=[actor.id], source_event_id=source.id,
            summary=summary[:500], **kwargs,
        )
        ranked.append((-score, faction_id, actor.id, proposal.id, proposal))

    for faction_id, eligible in reps.items():
        row = rows[faction_id]
        policy = configured[faction_id].decision
        for actor, office, sources in eligible:
            from app.services.ame_market import social_observations
            for action, benefit, influence, cohesion in (
                ("internal_reform", policy.cohesion_target - row.cohesion, 0, 2),
                ("mobilization", policy.influence_target - row.influence, 1, 1),
            ):
                concerns=[o for o in social_observations(world,state,actor.id,faction_id,action)
                          if o["benefit"] and any(s.id==o["event_id"] for s in sources)]
                social=min(100,sum(o["benefit"] for o in concerns))
                benefit+=social
                if benefit <= 0 or action not in office.actions:
                    continue
                source=next((s for s in sources if any(o["event_id"]==s.id for o in concerns)),sources[0])
                label = "调整内部分工" if action == "internal_reform" else "动员并加强准备"
                from app.services.urs_foundation import delegated_utility
                add(_utility(actor, state, policy, action, benefit)+delegated_utility(world,state,faction_id,actor.id,benefit), faction_id,
                    actor, source, action, f"{names[faction_id]}由{actor.name}发起{label}。",
                    influence_delta=influence, cohesion_delta=cohesion)
            if "trade" not in office.actions:
                continue
            # At most eight counterpart organizations per representative per evaluation.
            # Rotate by day to avoid starving larger worlds; F3 still validates.
            targets = [key for key in reps if key > faction_id and reps[key]]
            offset = (state.day_index - 1) % max(1, len(targets))
            for target_id in (targets[offset:] + targets[:offset])[:8]:
                target_reps = reps[target_id]
                if target_id <= faction_id:
                    continue
                target = rows[target_id]
                target_policy = configured[target_id].decision
                common = sorted(set(row.resource_levels) & set(target.resource_levels))[:8]
                relation = next((rel.score for rel in state.faction_relations
                                 if {rel.faction_a_id, rel.faction_b_id} == {faction_id, target_id}), 0)
                for other, other_office, other_sources in target_reps:
                    if other.id == actor.id or "trade" not in other_office.actions:
                        continue
                    ids = {e.id for e in other_sources}
                    shared = next((e for e in sources if e.id in ids), None)
                    if shared is None:
                        continue
                    for give in common:
                        for receive in common:
                            if give == receive:
                                continue
                            a, b = row.resource_levels[give], row.resource_levels[receive]
                            c, d = target.resource_levels[give], target.resource_levels[receive]
                            if not (a > 0 and b < 100 and c < 100 and d > 0):
                                continue
                            scores = [
                                trade_utility(actor, state, policy, row.resource_levels,
                                              {give: -1, receive: 1}, relation),
                                trade_utility(other, state, target_policy, target.resource_levels,
                                              {give: 1, receive: -1}, relation),
                            ]
                            from app.services.urs_foundation import delegated_utility
                            gain=lambda balances,changes:-sum(2*balances[k]*v+v*v for k,v in changes.items())//2
                            own_gain=gain(row.resource_levels,{give:-1,receive:1})
                            other_gain=gain(target.resource_levels,{give:1,receive:-1})
                            scores[0]+=delegated_utility(world,state,faction_id,actor.id,own_gain,counterparty=target_id,counterparty_benefit=other_gain)
                            scores[1]+=delegated_utility(world,state,target_id,other.id,other_gain,counterparty=faction_id,counterparty_benefit=own_gain)
                            if not operation_allowed(world,state,target_id,other.id,"trade",
                                    target=faction_id,debits={receive:1}):
                                continue
                            add(min(scores), faction_id, actor, shared, "trade",
                                f"{names[faction_id]}与{names[target_id]}交换一单位{give}与一单位{receive}。",
                                target_faction_id=target_id, target_character_ids=[other.id],
                                resource_deltas={give: -1, receive: 1},
                                target_resource_deltas={give: 1, receive: -1})
    # N03 governance: accept only an already independently consented,
    # exact reviewed reform. Never generate consent from a leader's utility.
    from app.services import npl_social_information as n03
    from app.domain.entities import EntityRef
    from app.services.state_transition import _safe_id
    for definition in n03.definitions(world):
        _, spec, digest = n03.config_for(world, definition.ref.storage_key)
        if (spec.faction_id not in reps or spec.operation not in {"membership_change", "authority_change"}
                or state.turn_index < spec.not_before_turn
                or n03._row(world, state, definition, digest) is not None):
            continue
        prefix = f"turn-{state.turn_index}-faction-action-"
        if not spec.source_event_id.startswith(prefix):
            continue
        proposal_id = spec.source_event_id[len(prefix):]
        if not 1 <= len(proposal_id) <= 64 or _safe_id(proposal_id) != proposal_id:
            continue
        actor, target = characters.get(spec.actor_id), characters.get(spec.target_id)
        if (actor is None or target is None or actor.id in reserved
                or actor.name == world.protagonist_name or target.name == world.protagonist_name
                or not permitted(world, state, spec.faction_id, actor.id, "internal_reform")):
            continue
        consent = [e for e in actor_known_events(state, actor.id) if e.id == spec.consent_event_id
                   and e.actor_ref == EntityRef(kind="character", id=target.id)
                   and e.source_action_id == e.id and target.id in e.known_by_character_ids
                   and ((e.event_type == "npc_interaction"
                         and e.target_refs == [EntityRef(kind="character", id=actor.id)]
                         and {actor.id, target.id}.issubset(e.participant_character_ids))
                        or (e.event_type in {"npc_action", "rule_action"}
                            and EntityRef(kind="faction", id=spec.faction_id) in e.target_refs))]
        if len(consent) != 1 or (trigger_event_ids is not None and consent[0].id not in trigger_event_ids):
            continue
        members, offices = organization_roster(world, state, spec.faction_id)
        if spec.operation == "membership_change":
            if (target.id in members) != (spec.membership_mode == "leave"):
                continue
        elif target.id not in members or (spec.revoke_office and target.id not in offices):
            continue
        policy = configured[spec.faction_id].decision
        # Reviewed, mutually accepted reform has bounded benefit; cost can
        # still make waiting rational. Actual membership is changed only by N03.
        intent = configured[spec.faction_id].governance_intents.get(definition.ref.id)
        score = _utility(actor, state, policy, "internal_reform",
                         intent.leader_benefit if intent is not None else 30)
        add(score, spec.faction_id, actor, consent[0], "internal_reform",
            f"{names[spec.faction_id]}正式审核{target.name}已经同意的成员或职位变更。",
            proposal_id=proposal_id, target_character_ids=[target.id])
    selected, groups, people = [], set(), set(reserved)
    for *_, proposal in sorted(ranked, key=lambda item: item[:-1]):
        participants = set(proposal.actor_character_ids + proposal.target_character_ids)
        factions = {proposal.faction_id}
        if proposal.target_faction_id:
            factions.add(proposal.target_faction_id)
        if groups & factions or people & participants:
            continue
        selected.append(proposal)
        groups.update(factions)
        people.update(participants)
        if len(selected) >= SOCIAL_LIMITS.faction_actions:
            break
    return schedule_candidates(local_actions, selected, (), (),
                               accepted_state=accepted_state if accepted_state is not None else state).faction_actions
