"""R03: entitlement-backed electorate adapter for existing D04 governance.

No second office table, proposal engine or authority store.
"""
from __future__ import annotations

from fractions import Fraction
from app.domain.entities import EntityRef
from app.services import urs_rights as u


def binding(world,fid,state=None):
    from app.services.urs_foundation import entries as formations
    entries={**u.configurations(world),**formations(world,state)}
    return next(((key,s) for key,(_,s) in entries.items()
                 if s.target==EntityRef(kind="faction",id=fid) and s.governs_offices),None)


def rule_for(world,fid,office,rule,state=None):
    b=binding(world,fid,state)
    if b is None or rule is None:
        return rule
    _,s=b
    if office in s.governs_offices:
        return rule
    if office in s.managed_offices:
        return rule.model_copy(update={"approval_bp":s.board_approval_bp,"quorum_bp":s.board_quorum_bp})
    return None


def commitment(world,fid,office,rule,state=None):
    from app.services.oae_operations import digest
    b=binding(world,fid,state)
    if b is None:
        return digest(rule.model_dump(mode="json"))
    key,s=b
    spec=s.model_dump(mode="json")
    # R05 additions are opt-in; preserve existing R01-R04 commitments when
    # both new policies are absent/default, including pending saved motions.
    if s.standing_distribution is None:
        spec.pop("standing_distribution",None)
    elif s.standing_distribution.market and s.standing_distribution.interval_minutes==60 and s.standing_distribution.action=="trade":
        spec["standing_distribution"].pop("interval_minutes",None)
        spec["standing_distribution"].pop("action",None)
    if s.investment_policy is None:
        spec.pop("investment_policy",None)
    if s.financial_approval=="unanimous":
        spec.pop("financial_approval",None)
    return digest([rule.model_dump(mode="json"),key,office,spec])


def electorate(world,state,fid,office,members,offices,rule):
    """Return None for legacy organizations; empty means unavailable.

    Unrepresented/deceased holders must not silently disappear from the
    denominator. This V1 blocks the vote until succession/representation.
    """
    b=binding(world,fid,state)
    if b is None:
        return None
    key,s=b
    from app.services.npl3_life import dead
    if office in s.managed_offices:
        result={}
        for seat in s.board_offices:
            actors=[a for a,o in offices.items() if o==seat and a in members and not dead(world,state,a)]
            if len(actors)!=1:
                return {}
            result[actors[0]]=1
        return result
    if office not in s.governs_offices:
        return {}
    from app.services.urs_transactions import actor_for
    _,current=u.current_entries(world,state)[key]
    result={}
    for h in current.holders:
        actor=actor_for(world,state,current,h.holder,target=fid)
        if actor is None:
            return {}
        result[actor]=result.get(actor,0)+h.units
    return result


def historical_weights_valid(world,state,fid,office,rule,motion,turn):
    b=binding(world,fid,state)
    if b is None:
        return all(w==rule.weights.get(x,rule.default_weight) for x,w in motion.electorate.items())
    key,s=b
    if office in s.managed_offices:
        return len(motion.electorate)==len(s.board_offices) and all(w==1 for w in motion.electorate.values())
    if office not in s.governs_offices:
        return False
    _,current=u.current_entries(world,state,through_turn=turn)[key]
    if sum(motion.electorate.values())!=current.issued_units:
        return False
    people={h.holder.id:h.units for h in current.holders if h.holder.kind=="character"}
    if any(motion.electorate.get(a,0)<w for a,w in people.items()):
        return False
    if all(h.holder.kind=="character" for h in current.holders):
        return motion.electorate==people
    # Organization representation is checked live at acceptance/ballot/
    # resolution and again in the saved CAS path. A later office change must
    # not rewrite a historic ballot.
    return all(w>0 for w in motion.electorate.values())


def majority_control(world,state,holder,target):
    """Conservative potential control through majority of each voting pool.

    Separate from indirect ownership; does not grant operational authority.
    """
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    entries=u.current_entries(world,state)
    controlled={holder.storage_key}
    changed=True
    while changed:
        changed=False
        for _,s in entries.values():
            if s.target.kind!="faction" or "vote" not in s.rights or s.target.storage_key in controlled:
                continue
            votes=sum(h.units for h in s.holders if h.holder.storage_key in controlled)
            from app.services.oae_organization import policies
            policy=policies(world).get(s.target.id)
            threshold=policy.governance.approval_bp if policy and policy.governance else 5001
            if votes*2>s.issued_units and votes*10000>=s.issued_units*threshold:
                controlled.add(s.target.storage_key)
                changed=True
    return target!=holder and target.storage_key in controlled


def autonomous_candidates(world,state,fid,members,offices,*,player,people,working):
    """Only reviewed legal nomination opportunities; OAE still settles ballots."""
    from app.services.oae2_governance import _motion
    from app.services.oae2_membership import _trust
    from app.services.oae2_opportunity import merit,merit_bonus
    from app.services.oae_organization import policies
    from app.services.npl3_life import dead
    b=binding(world,fid,state)
    if b is None:
        return []
    _,s=b
    p=policies(world)[fid]
    options=[]
    for office in sorted(set(s.governs_offices)|set(s.managed_offices))[:16]:
        electorate_now=electorate(world,state,fid,office,members,offices,p.governance)
        incumbent=next((a for a,o in offices.items() if o==office),None)
        for proposer in sorted(electorate_now or {})[:16]:
            if proposer==player or proposer not in people or people[proposer].simulation_tier=="background":
                continue
            from app.services.urs_foundation import mandate_for,nomination_source,delegated_interest
            bound=mandate_for(world,state,fid)
            available=set(members)
            if bound and bound[1].delegation and office not in s.managed_offices:
                from app.services.oae_organization import organization_roster
                from app.services.urs_transactions import actor_for
                for h in s.holders:
                    if h.holder.kind=="faction" and actor_for(world,state,s,h.holder,target=fid)==proposer:
                        available.update(organization_roster(world,state,h.holder.id)[0])
            for target in sorted(available)[:16]:
                if target==incumbent or target in working or dead(world,state,target):
                    continue
                old=p.offices.get(offices.get(target,""))
                if old and old.rank>=p.offices[office].rank:
                    continue
                score=_trust(state,proposer,target)
                score+=delegated_interest(world,state,fid,proposer,target,incumbent)
                if p.merit:
                    score+=merit_bonus(state,fid,target,proposer,p.merit.appointment_weight)
                if incumbent:
                    score-=_trust(state,proposer,incumbent)
                if score<60:
                    continue
                cmd=("transfer",(fid,incumbent,target)) if incumbent else ("appoint",(fid,office,target))
                try:
                    _motion(world,state,proposer,cmd[0],cmd[1])
                    options.append((-score,proposer,cmd))
                except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                    continue
    return options


def validate_continuation(world,before,after):
    """Rebind new URS motions and ballots against actual prior office facts.

    The shared D04 journal already checks sequence and mathematical outcomes.
    This additionally prevents a fabricated representative/board electorate
    from being accepted by the saved-state CAS consumer.
    """
    from app.services import oae2_governance as gov
    from app.services.npl3_spawn import project_world
    old,new=gov.records(before),gov.records(after)
    if not new[len(old):]:
        return
    projected=project_world(world,after)
    motions,_,_=gov.history(after)
    for receipt in new[len(old):]:
        original=receipt if receipt.kind=="motion" else motions[receipt.proposal]
        if binding(projected,original.faction,after) is None:
            continue
        candidate=after.model_copy(deep=True)
        candidate.entity_states=[x for x in candidate.entity_states if not (
            x.ref.kind==gov.KIND and x.ref.id==gov.identity(receipt))]
        candidate.events=[e for e in candidate.events if e.id!=gov.identity(receipt)]
        if receipt.kind=="resolution" and receipt.status=="passed" and original.motion.sponsor:
            prior=next(r for r in before.faction_states if r.faction_id==original.faction)
            row=next(r for r in candidate.faction_states if r.faction_id==original.faction)
            expected=sorted(set(prior.member_character_ids)|{original.motion.candidate})
            if sorted(row.member_character_ids)!=expected:
                raise ValueError("delegated appointment membership not conserved")
            row.member_character_ids=list(prior.member_character_ids)
        from app.services.urs_transactions import restore_replay_event_pressure
        restore_replay_event_pressure(before,after,candidate)
        projected_before=project_world(world,candidate)
        valid=gov._binding(projected_before,candidate,original.faction,original.motion,original.actor)
        if receipt.kind=="resolution":
            if (receipt.status=="stale") != (not valid):
                raise ValueError("rights governance resolution no longer bound")
        elif not valid:
            raise ValueError("rights governance electorate no longer bound")


def player_view(world,state):
    """Player's own direct rights only; no other holders' private balances."""
    from app.services.oae2_lifecycle import _player
    player=_player(world)
    if not player:
        return []
    holder=EntityRef(kind="character",id=player)
    labels={"ownership":"所有者权益","revenue":"收益权","vote":"表决权",
            "root_authority":"最高制度权力","use":"使用资格"}
    out=[]
    for key,(entity,spec) in sorted(u.current_entries(world,state).items()):
        units=next((h.units for h in spec.holders if h.holder==holder),0)
        if not units:
            continue
        rights="、".join(labels[r] for r in spec.rights)
        fraction=f"{units}/{spec.issued_units}" if spec.mode=="share" else "具备"
        out.append(f"{entity.name}（{key}）：{rights}，{fraction}。")
    return out
