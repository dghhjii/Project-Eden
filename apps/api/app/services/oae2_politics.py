"""D03: bounded local contests for actual organization influence.

Only reviewed policies opt in. An actor's decision uses own authority,
known relationships and known pledges; URE samples actual opposing power.
The F3 consumer transfers existing influence, not office or inventory.
"""
from dataclasses import dataclass
from app.domain.entities import EntityRef
from app.schemas import WorldEventRecord
from app.services.oae_organization import policies, organization_roster, permitted, power_profile
from app.services.oae2_membership import active_support, active_alliances, _trust, _relation, _known_faction
from app.services.oae2_lifecycle import _location, _player, retired
from app.services.oae_local_decision import _personal, _utility
from app.services.oae_operations import clock, digest, append_receipt
from app.services.ure_math import Quantity, Probability, ReplayIdentity, sample_replay

PREFIX = "oae2-politics-"
MAX_POWER = 10**24


@dataclass(frozen=True)
class Contest:
    source: str
    target: str
    actor: str
    opponent: str
    location: str
    stake: int
    event_id: str
    score: int


def _intelligence(state,actor,against,*,world=None):
    """Only retained, personally known accepted evidence about the rival.
    Unrelated events, hidden opponent records and inferred secrets add nothing.
    """
    from app.services.actor_evidence import actor_known_events
    if not against:
        return 0
    ref=EntityRef(kind="faction",id=against)
    known={e.id for e in actor_known_events(state,actor)
        if e.actor_ref==ref or ref in e.target_refs}
    if world is not None:
        from app.services.ame_market import known_trade_reports
        known.update(row["event_id"] for row in known_trade_reports(world,state,actor)
                     if row["faction_id"]==against)
    return min(8,len(known))*5


def _policy_power(world, state, fid, actor, *, against=None, viewer=None, excluded=()):
    policy = policies(world)[fid]
    rule = policy.politics
    profile = power_profile(world, state, fid, actor, rule.action)
    pledges = set(active_support(world, state, fid, viewer=viewer)) - {actor} - set(excluded)
    # Count unique actual supporters once. Support carries no institutional vote.
    strength_key = policy.strength_attributes.get(rule.action)
    support_strength = sum(max(0, min(MAX_POWER, v)) for supporter in pledges
        if type(v := state.entity_attributes.get("character:"+supporter, {}).get(strength_key)) is int) if viewer is None else 0
    row = next(r for r in state.faction_states if r.faction_id == fid)
    # Personal reputation is distinct from committed backing: it is not
    # a second count of pledged supporter strength. Incoming private attitudes
    # are not available to the actor when estimating the odds.
    reputation = profile["support"] if viewer is None else 0
    if policy.merit:
        from app.services.oae2_opportunity import merit
        reputation+=max(0,merit(state,fid,actor,viewer=viewer))*policy.merit.reputation_weight
    dims = {
        "reputation": reputation,
        "intelligence": _intelligence(state,actor,against,world=world),
        "authority": (profile["office_rank"] or 0) if not policy.institution else
            ((profile["office_rank"] or 0)+(profile["subordinate_count"]*10 if viewer is None else 0)
             if profile["effective_authority"] else 0),
        "strength": max(0, min(MAX_POWER, profile["strength"] or 0)),
        "support": len(pledges)*10,
        "support_strength": min(MAX_POWER, support_strength),
        "resources": max(0, profile["controlled_resource"] or 0),
        "influence": row.influence,
    }
    return 1 + sum(rule.weights.get(k, 0)*v for k,v in dims.items())


def actual_power(world, state, contest):
    """Disjoint sides: dual pledges are neutral, opponents cannot back themselves
    or count themselves as another side's pledged force. Each stock is counted
    at most once, regardless of how many offices can administer it.
    """
    common = set(active_support(world,state,contest.source)) & set(active_support(world,state,contest.target))
    excluded = common | {contest.actor, contest.opponent}
    return (_policy_power(world,state,contest.source,contest.actor,against=contest.target,excluded=excluded),
            _policy_power(world,state,contest.target,contest.opponent,against=contest.source,excluded=excluded))


def _chance(a,b,exponent):
    return Probability.capability_ratio(Quantity(a,1,"political"),Quantity(b,1,"political"),exponent=exponent)


def proposals_for(world, previous, state):
    from app.services.npl3_spawn import project_world
    from app.services.npl3_life import dead_ids
    if state.turn_index != previous.turn_index+1 or not 0 < clock(state)-clock(previous) <= 720:
        return ()
    if any(e.turn_index==state.turn_index and e.id.startswith(PREFIX)
           for e in state.events):
        return ()
    # Avoid projecting old/unconfigured worlds merely for an optional consumer.
    raw=world.world_bible.mechanics.get("eden_oae_organizations",{})
    orgs=raw.get("organizations",{}) if isinstance(raw,dict) else {}
    if not isinstance(orgs,dict) or not any(isinstance(p,dict) and p.get("politics")
            for p in orgs.values()):
        return ()
    world = project_world(world,state)
    configured = {fid:p for fid,p in policies(world).items() if p.politics and not retired(state,fid)}
    if len(configured)<2:
        return ()
    rows = {r.faction_id:r for r in state.faction_states}
    people = {c.id:c for c in world.world_bible.characters}
    player = _player(world)
    unavailable = dead_ids(world,previous)|dead_ids(world,state)|{player}
    busy = set()
    busy_factions = set()
    for event in state.events:
        if event.turn_index != state.turn_index:
            continue
        # A political event elsewhere does not reserve the whole world.
        if event.event_type in {"npc_action","npc_interaction","faction_action","rule_action"} or event.id.startswith("oae2-"):
            busy.update(event.participant_character_ids)
            refs = [event.actor_ref,*event.target_refs]
            busy_factions.update(ref.id for ref in refs if ref is not None and ref.kind=="faction")
    eligible = {}
    for fid,p in configured.items():
        if fid not in rows or fid in busy_factions:
            continue
        members,offices = organization_roster(world,state,fid)
        if set(rows[fid].member_character_ids)!=members:
            continue
        reps = [x for x in members if x in people and x not in unavailable and x not in busy
                and people[x].simulation_tier!="background" and offices.get(x) in p.offices
                and p.politics.action in p.offices[offices[x]].actions]
        eligible[fid]=[x for x in sorted(reps,key=lambda x:(-p.offices[offices[x]].rank,x))[:4]
            if permitted(world,state,fid,x,p.politics.action)]
    fids=sorted(eligible)
    offset=state.turn_index%max(1,len(fids))
    rotated=fids[offset:]+fids[:offset]
    result=[]
    for fid in rotated[:4]:
        p=configured[fid]
        rule=p.politics
        if not rule.autonomous or clock(previous)//rule.interval_minutes==clock(state)//rule.interval_minutes:
            continue
        for target in [x for x in rotated if x!=fid][:8]:
            q=configured[target].politics
            # The two sides must use the same reviewed scenario/channel and stake.
            # This is influence rivalry, never a replacement for a legal vote.
            if (q.action!=rule.action or q.weights!=rule.weights or q.exponent!=rule.exponent
                    or q.stake!=rule.stake):
                continue
            stake=rule.stake
            # A newly founded faction starts at zero influence. It may still
            # challenge a stronger group, risking cohesion for any shortfall
            # in its loss stake. The actual influence pool remains conserved.
            loss=min(stake,rows[fid].influence,100-rows[target].influence)
            if (rows[target].influence<stake or rows[fid].influence>100-stake
                    or rows[fid].cohesion<stake-loss):
                continue
            from app.services.oae2_authority import operation_allowed
            for actor in eligible[fid]:
                for opponent in eligible[target]:
                    if (not operation_allowed(world,state,fid,actor,rule.action,target=target,debits={})
                            or not operation_allowed(world,state,target,opponent,q.action,target=fid,debits={})):
                        continue
                    if actor==opponent or _relation(state,actor,opponent) is None:
                        continue
                    location=_location(world,state,actor)
                    if not location or location!=_location(world,state,opponent):
                        continue
                    if not _known_faction(world,state,actor,target):
                        continue
                    if tuple(sorted((fid,target))) in active_alliances(world,state,viewer=actor):
                        continue
                    attitude=_trust(state,actor,opponent)
                    if attitude> -rule.rivalry_threshold:
                        continue
                    # A subjective estimate uses the actor's own power and own
                    # relationship, not the opponent's secret backers or assets.
                    own=_policy_power(world,state,fid,actor,against=target,viewer=actor,excluded={opponent})
                    estimate=1+rule.opponent_prior+max(0,-attitude)
                    chance=_chance(own,estimate,rule.exponent)
                    expected_personal=(chance.numerator*rule.personal_reward
                        -(chance.denominator-chance.numerator)*rule.failure_loss)//chance.denominator
                    expected_organization=(2*chance.numerator-chance.denominator)*rule.organization_reward//chance.denominator
                    ambition=_personal(people[actor],state,rule.action)
                    score=_utility(people[actor],state,p.decision,rule.action,
                        expected_organization, allied=max(0,attitude)//10,
                        risk=max(0,-attitude)//10)+p.decision.personal_weight*expected_personal+rule.ambition_weight*ambition
                    from app.services.urs_foundation import delegated_utility
                    score+=delegated_utility(world,state,fid,actor,expected_organization,
                        counterparty=target,counterparty_benefit=-expected_organization)
                    if score<=0:
                        continue
                    key=PREFIX+digest([world.id,state.turn_index,fid,target,actor,opponent])[:40]
                    result.append(Contest(fid,target,actor,opponent,location,stake,key,score))
    return tuple(sorted(result,key=lambda c:(-c.score,c.source,c.target,c.actor,c.opponent))[:1])


def candidate_state(world,previous,state,proposal,*,scope):
    from app.services.npl3_spawn import project_world
    if proposal not in proposals_for(world,previous,state):
        raise ValueError("political contest is not the eligible local choice")
    world=project_world(world,state)
    rule=policies(world)[proposal.source].politics
    a,b=actual_power(world,state,proposal)
    chance=_chance(a,b,rule.exponent)
    identity=ReplayIdentity(world.id,scope[0],scope[1],proposal.event_id,
        "character:"+proposal.actor,"political-influence",2,
        digest([proposal.source,proposal.target,proposal.actor,proposal.opponent,a,b,proposal.stake,
                [(row.faction_id,row.influence,row.cohesion) for row in sorted(state.faction_states,key=lambda r:r.faction_id)
                    if row.faction_id in {proposal.source,proposal.target}]]),
        digest(rule.model_dump(mode="json")))
    sample=sample_replay(chance,identity)
    expected=state.model_copy(deep=True)
    rows={r.faction_id:r for r in expected.faction_states}
    source,target=rows[proposal.source],rows[proposal.target]
    loss=min(proposal.stake,source.influence,100-target.influence)
    signed=proposal.stake if sample.accepted else -loss
    cohesion_loss=0 if sample.accepted else proposal.stake-loss
    source.influence+=signed
    target.influence-=signed
    source.cohesion-=cohesion_loss
    for fid in (proposal.source,proposal.target):
        rows[fid].last_event_id=proposal.event_id
        rows[fid].last_updated_turn=state.turn_index
    names={f.id:f.name for f in world.world_bible.factions}
    # Actual result, never hidden dimensions, secret identities or RNG.
    event=WorldEventRecord(id=proposal.event_id,turn_index=state.turn_index,
        summary=f"{names[proposal.source]}与{names[proposal.target]}展开影响力竞争，发起方"+
            ("成功" if sample.accepted else "失利")+f"，影响力{signed:+d}"+
            (f"，凝聚力-{cohesion_loss}" if cohesion_loss else "")+"。",
        event_type="faction_action",actor_ref=EntityRef(kind="faction",id=proposal.source),
        target_refs=[EntityRef(kind="faction",id=proposal.target)],
        location_id=proposal.location,participant_character_ids=[proposal.actor,proposal.opponent],
        known_by_character_ids=[proposal.actor,proposal.opponent],source_action_id=proposal.event_id,
        day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time,importance=3)
    append_receipt(expected,event)
    return expected,event


def apply_due(world,previous,state,*,scope):
    from app.services.state_transition import StateTransitionService
    try:
        for proposal in proposals_for(world,previous,state):
            updated,event=StateTransitionService.apply_oae2_politics(world,previous,state,proposal,scope=scope)
            if event is not None:
                return updated
    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
        pass
    return state
