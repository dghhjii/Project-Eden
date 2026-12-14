"""D04: repeatable governance using accepted events and the canonical roster."""
from typing import Literal
from pydantic import Field, StrictInt, StrictStr, StrictBool
from app.domain.entities import DomainModel, EntityRef, EntityState, EntityDefinition, EntityProvenance, ComponentInstance
from app.schemas import WorldEventRecord, Choice

KIND="oae_governance"
STATE="eden_oae2_governance_receipt"
PREFIX="oae2-gov-"
MAX_RECEIPTS=256
MAX_PENDING=4
MAX_VOTERS=32
Mode=Literal["vote","appointment","strength"]
Operation=Literal["appoint","revoke","transfer","pause","resume"]
OPERATING={"pause","resume"}
Ballot=Literal["yes","no","abstain"]


class GovernancePolicy(DomainModel):
    mode: Mode="vote"
    autonomous: StrictBool=True
    interval_minutes: StrictInt=Field(default=60,ge=15,le=1440)
    voting_minutes: StrictInt=Field(default=240,ge=15,le=1440)
    default_weight: StrictInt=Field(default=1,ge=0,le=100)
    weights: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=100)
    approval_bp: StrictInt=Field(default=5001,ge=1,le=10000)
    quorum_bp: StrictInt=Field(default=5000,ge=1,le=10000)
    secret_ballot: StrictBool=True
    operating_decisions: StrictBool=False
    strength_attribute: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    strength_exponent: StrictInt=Field(default=1,ge=1,le=4)
    offices: list[StrictStr]=Field(default_factory=list,max_length=16)


class Motion(DomainModel):
    operation: Operation
    office: StrictStr=Field(min_length=1,max_length=64)
    incumbent: StrictStr|None=None
    candidate: StrictStr|None=None
    prior_office: StrictStr|None=None
    sponsor: StrictStr|None=None
    electorate: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=MAX_VOTERS)
    mode: Mode
    approval_bp: StrictInt=Field(ge=1,le=10000)
    quorum_bp: StrictInt=Field(ge=1,le=10000)
    deadline: StrictInt=Field(ge=0)
    commitment: StrictStr=Field(min_length=64,max_length=64)
    secret: StrictBool=True
    exponent: StrictInt=Field(ge=1,le=4)


class Receipt(DomainModel):
    turn: StrictInt=Field(ge=1)
    minute: StrictInt=Field(ge=0)
    faction: StrictStr=Field(min_length=1,max_length=64)
    actor: StrictStr|None=None
    kind: Literal["motion","ballot","resolution"]
    motion: Motion|None=None
    proposal: StrictStr|None=None
    vote: Ballot|None=None
    status: Literal["passed","rejected","stale"]|None=None
    powers: list[StrictInt]=Field(default_factory=list,max_length=2)
    scope: list[StrictStr]=Field(default_factory=list,max_length=2)
    proof: StrictStr|None=None
    location: StrictStr|None=None


def identity(r):
    from app.services.oae_operations import digest
    data=r.model_dump(mode="json")
    if r.motion and r.motion.sponsor is None:
        data["motion"].pop("sponsor",None)
    return PREFIX+digest(data)[:40]


def records(state):
    if state is None:
        return []
    from app.services.oae_operations import clock
    result=[]
    for row in state.entity_states:
        if row.ref.kind!=KIND and STATE not in row.components:
            continue
        if (row.ref.kind!=KIND or set(row.components)!={STATE} or row.attributes
                or row.location_ref is not None or row.components[STATE].schema_version!=1):
            raise ValueError("invalid governance record")
        r=Receipt.model_validate(row.components[STATE].data)
        if row.ref.id!=identity(r) or r.turn>state.turn_index or r.minute>clock(state):
            raise ValueError("invalid governance record identity")
        result.append(r)
    if len(result)>MAX_RECEIPTS or len({r.turn for r in result})!=len(result):
        raise ValueError("governance capacity or repeated turn")
    return sorted(result,key=lambda r:r.turn)


def runtime_definitions(world,state):
    return [EntityDefinition(ref=EntityRef(kind=KIND,id=identity(r)),name="组织治理回执",
        provenance=EntityProvenance(note="F3 accepted organization governance")) for r in records(state)]


def responders(m):
    return set(m.electorate)|({m.candidate} if m.candidate else set())


def audience(r,m):
    return sorted(set(m.electorate)|{x for x in (r.actor,m.candidate,m.incumbent) if x})


def weighted_approval(electorate,votes,*,approval_bp,quorum_bp):
    total=sum(electorate.values())
    cast=sum(w for x,w in electorate.items() if x in votes)
    yes=sum(w for x,w in electorate.items() if votes.get(x)=="yes")
    return bool(total and yes and cast*10000>=total*quorum_bp
                and yes*10000>=total*approval_bp)


def vote_passed(m,votes):
    if m.candidate and votes.get(m.candidate)!="yes":
        return False
    if m.mode!="vote":
        return True
    return weighted_approval(m.electorate,votes,approval_bp=m.approval_bp,quorum_bp=m.quorum_bp)


def history(state):
    motions={}
    ballots={}
    closed={}
    for r in records(state):
        if r.kind=="motion":
            m=r.motion
            if (m is None or r.actor is None or r.proposal is not None or r.vote is not None
                    or r.status is not None or r.powers or r.scope or r.proof is not None
                    or not r.minute<m.deadline<=r.minute+1440
                    or (m.operation not in OPERATING and (
                        (m.operation=="appoint")!=(m.incumbent is None)
                        or (m.operation=="revoke")!=(m.candidate is None)))
                    or (m.operation in OPERATING and (m.office!="operating_shift"
                        or m.incumbent is not None or m.candidate is not None or m.prior_office is not None))
                    or m.candidate is not None and m.candidate==m.incumbent
                    or any(not 1<=w<=10**9 for w in m.electorate.values())
                    or (m.mode=="vote")!=bool(m.electorate)
                    or m.mode=="strength" and (m.operation!="transfer" or r.actor!=m.candidate)):
                raise ValueError("invalid governance motion")
            if any(k not in closed and o.faction==r.faction for k,o in motions.items()):
                raise ValueError("pending motion already exists")
            if len(motions)-len(closed)>=MAX_PENDING:
                raise ValueError("pending governance capacity")
            key=identity(r)
            motions[key]=r
            ballots[key]={}
            continue
        original=motions.get(r.proposal)
        if (original is None or r.proposal in closed or r.faction!=original.faction
                or r.turn<=original.turn or r.motion is not None):
            raise ValueError("invalid governance response identity")
        m=original.motion
        votes=ballots[r.proposal]
        if r.kind=="ballot":
            if (r.actor not in responders(m) or r.actor in votes or r.vote is None
                    or r.status is not None or r.minute>=m.deadline or r.powers or r.scope or r.proof is not None):
                raise ValueError("invalid or repeated governance ballot")
            votes[r.actor]=r.vote
        else:
            if r.actor is not None or r.vote is not None or r.status is None:
                raise ValueError("invalid governance resolution")
            if r.status!="stale":
                if r.minute<m.deadline and not responders(m)<=set(votes):
                    raise ValueError("premature governance resolution")
                eligible=vote_passed(m,votes)
                if m.mode=="strength" and eligible:
                    if (len(r.powers)!=2 or any(not 0<=p<=10**24 for p in r.powers)
                            or len(r.scope)!=2 or r.proof is None):
                        raise ValueError("missing strength replay evidence")
                elif (r.status=="passed")!=eligible or r.powers or r.scope or r.proof is not None:
                    raise ValueError("invalid governance vote outcome")
            elif r.powers or r.scope or r.proof is not None:
                raise ValueError("stale motion cannot settle a contest")
            closed[r.proposal]=r
    return motions,ballots,closed


def office_changes(state):
    motions,_,closed=history(state)
    return [(r.turn,motions[key].faction,motions[key].motion)
            for key,r in closed.items() if r.status=="passed" and motions[key].motion.operation not in OPERATING]


def validate_continuation(before,after,*,scope=None):
    old,new=records(before),records(after)
    if new[:len(old)]!=old or len(new)-len(old)>1 or any(r.turn!=after.turn_index for r in new[len(old):]):
        raise ValueError("governance history cannot be rewritten")
    if scope is not None and any(r.proof and r.scope!=list(scope) for r in new[len(old):]):
        raise ValueError("governance contest replay scope mismatch")


def _config(world,fid,office=None,state=None):
    from app.services.oae_organization import policies
    p=policies(world).get(fid)
    rule=p.governance if p else None
    if office is not None:
        from app.services.urs_governance import rule_for
        return rule_for(world,fid,office,rule,state)
    return rule


def _electorate_for(world,state,fid,office,members,offices,rule):
    from app.services.urs_governance import electorate
    derived=electorate(world,state,fid,office,members,offices,rule)
    return _electorate(world,state,members,rule) if derived is None else derived


def _electorate(world,state,members,rule):
    from app.services.npl3_life import dead
    return {actor:rule.weights.get(actor,rule.default_weight) for actor in sorted(members)
            if not dead(world,state,actor) and rule.weights.get(actor,rule.default_weight)>0}


def _binding(world,state,fid,m,proposer):
    from app.services.oae_organization import policies, organization_roster, permitted
    from app.services.oae2_lifecycle import retired, PREFIX as LIFE_PREFIX
    from app.services.oae2_membership import contract_safe_office_change
    from app.services.npl3_life import dead
    from app.services.oae_operations import digest
    p=policies(world).get(fid)
    from app.services.urs_governance import binding as rights_binding, commitment
    rule=_config(world,fid,m.office,state)
    rights=rights_binding(world,fid,state)
    if rule is None or retired(state,fid) or commitment(world,fid,m.office,rule,state)!=m.commitment:
        return False
    members,offices=organization_roster(world,state,fid)
    row=next((r for r in state.faction_states if r.faction_id==fid),None)
    if row is None or set(row.member_character_ids)!=members or (rights is None and proposer not in members) or dead(world,state,proposer):
        return False
    if m.operation in OPERATING:
        from app.services.oae_operations import pause_key
        key=pause_key(fid)
        paused=state.flags.get(key)=="paused"
        if (not rule.operating_decisions or p.operating_shift is None or rule.mode=="strength"
                or paused!=(m.operation=="resume")
                or m.operation=="pause" and key not in state.flags and len(state.flags)>=200):
            return False
        if rule.mode=="vote":
            return proposer in m.electorate and m.electorate==_electorate_for(world,state,fid,m.office,members,offices,rule)
        return permitted(world,state,fid,proposer,"internal_reform")
    if m.office not in p.offices or rule.offices and m.office not in rule.offices:
        return False
    if rights is not None and (sum(o==m.office for o in offices.values()) != (0 if m.operation=="appoint" else 1)):
        return False
    if m.incumbent is not None and (m.incumbent not in members or offices.get(m.incumbent)!=m.office):
        return False
    from app.services.urs_foundation import nomination_source,mandate_for
    mandate=mandate_for(world,state,fid)
    extended=mandate and (mandate[1].offices or mandate[1].delegation)
    if m.sponsor is not None and nomination_source(world,state,fid,m.office,proposer,m.candidate)!=m.sponsor:
        return False
    if m.candidate is not None and ((m.candidate not in members and (not m.sponsor or len(members)>=100)) or dead(world,state,m.candidate)
            or offices.get(m.candidate)!=m.prior_office or m.prior_office==m.office
            or extended and m.prior_office=="leader"):
        return False
    if (m.incumbent and not contract_safe_office_change(world,state,fid,m.incumbent,None)
            or m.candidate and not contract_safe_office_change(world,state,fid,m.candidate,m.office)):
        return False
    if fid.startswith(LIFE_PREFIX) and (not extended or m.office=="leader") and (m.operation!="transfer" or m.office!="leader"):
        return False
    if rule.mode=="vote":
        return proposer in m.electorate and m.electorate==_electorate_for(world,state,fid,m.office,members,offices,rule)
    if rule.mode=="appointment":
        own=p.offices.get(offices.get(proposer,""))
        return bool(own and own.rank>=p.offices[m.office].rank
                    and permitted(world,state,fid,proposer,"internal_reform"))
    return (m.operation=="transfer" and proposer==m.candidate and m.incumbent is not None
            and not dead(world,state,m.incumbent) and rule.strength_attribute is not None)


def _strength(state,actor,rule):
    value=state.entity_attributes.get("character:"+actor,{}).get(rule.strength_attribute)
    if type(value) is not int or not 0<=value<=10**24:
        raise ValueError("missing reviewed nonnegative strength")
    return value


def _sample(world,motion_id,r,m):
    from app.services.ure_math import Quantity,Probability,ReplayIdentity,sample_replay
    from app.services.oae_operations import digest
    a,b=r.powers
    chance=Probability.capability_ratio(Quantity(a,1,"governance"),Quantity(b,1,"governance"),exponent=m.exponent)
    ident=ReplayIdentity(world.id,r.scope[0],r.scope[1],motion_id,
        "character:"+m.candidate,"governance-strength",2,
        digest([r.turn,r.minute,r.faction,m.incumbent,m.candidate,a,b]),m.commitment)
    return sample_replay(chance,ident)


def parse_command(text):
    parts=text.strip().split()
    if not parts or parts[0]!="组织治理":
        return None
    args=parts[1:]
    if len(args)==2 and args[0] in {"暂停经营","恢复经营"}:
        return ("pause" if args[0]=="暂停经营" else "resume"),(args[1],)
    if len(args)==4 and args[0]=="任命":
        return "appoint",tuple(args[1:])
    if len(args)==3 and args[0]=="罢免":
        return "revoke",tuple(args[1:])
    if len(args)==4 and args[0]=="交接":
        return "transfer",tuple(args[1:])
    if len(args)==3 and args[0]=="表决" and args[2] in {"赞成","反对","弃权"}:
        return "ballot",(args[1],{"赞成":"yes","反对":"no","弃权":"abstain"}[args[2]])
    return None


def _motion(world,state,actor,op,args):
    from app.services.oae_organization import policies,organization_roster
    from app.services.oae2_lifecycle import _location
    from app.services.oae_operations import clock,digest
    fid=args[0]
    p=policies(world).get(fid)
    rule=p.governance if p else None
    if rule is None:
        raise ValueError("governance is not reviewed")
    members,offices=organization_roster(world,state,fid)
    if op in OPERATING:
        incumbent=candidate=None
        office="operating_shift"
    elif op=="appoint":
        incumbent=None
        office,candidate=args[1:]
    else:
        incumbent=args[1]
        office=offices.get(incumbent)
        candidate=args[2] if op=="transfer" else None
    from app.services.urs_governance import binding as rights_binding, commitment
    rule=_config(world,fid,office,state)
    if not office or rule is None or (rights_binding(world,fid,state) is None and actor not in members) or not _location(world,state,actor):
        raise ValueError("invalid governance participants")
    electorate=_electorate_for(world,state,fid,office,members,offices,rule) if rule.mode=="vote" else {}
    if rule.mode=="vote" and (not electorate or len(electorate)>MAX_VOTERS):
        raise ValueError("reviewed electorate unavailable or exceeds capacity")
    from app.services.urs_foundation import nomination_source
    sponsor=nomination_source(world,state,fid,office,actor,candidate)
    m=Motion(operation=op,office=office,incumbent=incumbent,candidate=candidate,sponsor=sponsor,
        prior_office=offices.get(candidate),electorate=electorate,mode=rule.mode,
        approval_bp=rule.approval_bp,quorum_bp=rule.quorum_bp,deadline=clock(state)+rule.voting_minutes,
        commitment=commitment(world,fid,office,rule,state),secret=rule.secret_ballot,exponent=rule.strength_exponent)
    if not _binding(world,state,fid,m,actor):
        raise ValueError("motion lacks current institutional authority")
    if rule.mode=="strength":
        if _location(world,state,actor)!=_location(world,state,incumbent):
            raise ValueError("strength challenge requires co-presence")
        _strength(state,actor,rule)
        _strength(state,incumbent,rule)
    return m


def admissible_motion(world,state,actor,op,args,*,journal=None,history_view=None):
    """Shared pending/capacity/authority gate for proposals and actual settlement.

    A read-only catalogue is at the current revision, while settlement is at the
    next accepted revision. Do not reject a menu merely for a receipt already
    settled in the current turn; the actual settlement still checks its slot.
    """
    from app.services.npl3_life import dead
    if actor is None or dead(world,state,actor):
        raise ValueError("governance motion requires living actor")
    journal=records(state) if journal is None else journal
    motions,ballots,closed=history(state) if history_view is None else history_view
    fid=args[0]
    if any(k not in closed and o.faction==fid for k,o in motions.items()) or len(motions)-len(closed)>=MAX_PENDING:
        raise ValueError("governance already pending")
    m=_motion(world,state,actor,op,args)
    needed=sum(len(responders(o.motion)-set(ballots[k]))+1 for k,o in motions.items() if k not in closed)
    if len(journal)+needed+len(responders(m))+2>MAX_RECEIPTS:
        raise ValueError("governance receipt capacity")
    return m


def _refs(original):
    m=original.motion
    return [EntityRef(kind="faction",id=original.faction),
        *[EntityRef(kind="character",id=x) for x in dict.fromkeys([m.incumbent,m.candidate]) if x]]


def _event(world,state,r,original):
    m=original.motion
    names={c.id:c.name for c in world.world_bible.characters}
    name=next(f.name for f in world.world_bible.factions if f.id==r.faction)
    people=audience(original,m)
    if r.kind=="motion":
        label={"appoint":"任命","revoke":"罢免","transfer":"职位交接","pause":"暂停经营","resume":"恢复经营"}[m.operation]
        if m.operation in OPERATING:
            summary=f"{name}提出{label}议案。"
        else:
            summary=f"{name}提出{label}议案：{m.office}，"
            summary+="、".join(names[x] for x in (m.incumbent,m.candidate) if x)+"。"
    elif r.kind=="ballot":
        people=[r.actor] if m.secret else people
        summary="已提交独立表决："+{"yes":"赞成","no":"反对","abstain":"弃权"}[r.vote]+"。"
    else:
        if m.operation in OPERATING:
            summary=f"{name}经营议案"+{"passed":"通过，经营班次已实际"+("暂停" if m.operation=="pause" else "恢复")+"。",
                "rejected":"未通过，原经营状态不变。","stale":"因资格或经营状态变化而失效。"}[r.status]
        else:
            summary=f"{name}治理议案"+{"passed":"通过，职位权限已实际变更。","rejected":"未通过，原职位不变。","stale":"因资格或职位发生变化而失效。"}[r.status]
    return WorldEventRecord(id=identity(r),turn_index=r.turn,summary=summary,
        event_type="faction_action",actor_ref=EntityRef(kind="character",id=r.actor) if r.actor else EntityRef(kind="faction",id=r.faction),
        target_refs=_refs(original),source_action_id=identity(r),location_id=r.location,
        participant_character_ids=people,known_by_character_ids=people,
        day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time,importance=3)


def settle(world,state,actor,command,*,scope,autonomous=False):
    from app.services.npl3_spawn import project_world
    from app.services.oae2_lifecycle import _player,_location,records as life_records
    from app.services.oae2_membership import records as social_records
    from app.services.npl3_life import dead
    from app.services.oae_operations import clock,append_receipt
    world=project_world(world,state)
    journal=records(state)
    if (any(e.turn_index==state.turn_index and e.id.startswith("oae2-authority-") for e in state.events)
            or len(journal)>=MAX_RECEIPTS or any(r.turn==state.turn_index for r in [*journal,*life_records(state),*social_records(state)])
            or actor is not None and (dead(world,state,actor) or autonomous!=(actor!=_player(world)))):
        raise ValueError("governance turn unavailable")
    op,args=command
    now=clock(state)
    motions,ballots,closed=history(state)
    if op in {"appoint","revoke","transfer",*OPERATING}:
        if actor is None:
            raise ValueError("governance motion requires actor")
        fid=args[0]
        m=admissible_motion(world,state,actor,op,args,journal=journal,history_view=(motions,ballots,closed))
        if autonomous and not _config(world,fid).autonomous:
            raise ValueError("autonomous motions disabled")
        r=Receipt(turn=state.turn_index,minute=now,faction=fid,actor=actor,kind="motion",motion=m,
            location=_location(world,state,actor))
        original=r
    else:
        key=args[0]
        original=motions.get(key)
        if original is None or key in closed or original.turn>=state.turn_index:
            raise ValueError("no active governance motion")
        m=original.motion
        votes=ballots[key]
        fid=original.faction
        valid=_binding(world,state,fid,m,original.actor)
        if op=="ballot":
            if (not valid or actor not in responders(m) or actor in votes or now>=m.deadline
                    or not _location(world,state,actor)):
                raise ValueError("ballot unavailable")
            r=Receipt(turn=state.turn_index,minute=now,faction=fid,actor=actor,kind="ballot",
                proposal=key,vote=args[1],location=_location(world,state,actor))
        elif op=="resolve" and autonomous and actor is None:
            if valid and now<m.deadline and not responders(m)<=set(votes):
                raise ValueError("governance not ready")
            status="stale" if not valid else ("passed" if vote_passed(m,votes) else "rejected")
            r=Receipt(turn=state.turn_index,minute=now,faction=fid,kind="resolution",proposal=key,status=status,
                location=original.location)
            if status=="passed" and m.mode=="strength":
                rule=_config(world,fid,m.office,state)
                if not _location(world,state,m.candidate) or _location(world,state,m.candidate)!=_location(world,state,m.incumbent):
                    r.status="stale"
                else:
                    try:
                        powers=[_strength(state,m.candidate,rule),_strength(state,m.incumbent,rule)]
                    except ValueError:
                        r.status="stale"
                    else:
                        r.powers=powers
                        r.scope=list(scope)
                        sample=_sample(world,key,r,m)
                        r.proof=sample.commitment()
                        r.status="passed" if sample.accepted else "rejected"
        else:
            raise ValueError("unsupported governance command")
    result=state.model_copy(deep=True)
    result.entity_states.append(EntityState(ref=EntityRef(kind=KIND,id=identity(r)),
        components={STATE:ComponentInstance(type_id=STATE,data=r.model_dump(mode="json"))}))
    event=_event(world,state,r,original)
    append_receipt(result,event)
    if r.kind=="resolution" and r.status=="passed":
        if m.operation in OPERATING:
            from app.services.oae_operations import pause_key
            key=pause_key(r.faction)
            if m.operation=="pause":
                result.flags[key]="paused"
            else:
                result.flags.pop(key,None)
        row=next(x for x in result.faction_states if x.faction_id==r.faction)
        if m.sponsor and m.candidate and m.candidate not in row.member_character_ids:
            row.member_character_ids=sorted([*row.member_character_ids,m.candidate])
        row.last_event_id=event.id
        row.last_updated_turn=state.turn_index
    history(result)
    return result,event


def _operating_benefit(world,state,faction,actor,base):
    from app.services.ame_market import social_benefit
    return base+social_benefit(world,state,actor,faction,"resume")-social_benefit(world,state,actor,faction,"pause")


def _npc_vote(world,state,original,actor):
    from app.services.oae2_membership import _trust
    from app.services.oae_local_decision import _personal
    from app.services.oae_organization import policies
    m=original.motion
    person=next(c for c in world.world_bible.characters if c.id==actor)
    if m.operation in OPERATING:
        from app.services.oae_local_decision import _utility
        p=policies(world)[original.faction]
        score=_utility(person,state,p.decision,"other",_operating_benefit(world,state,original.faction,actor,p.operating_shift.benefit))
        return "abstain" if not score else "yes" if (score<0)==(m.operation=="pause") else "no"
    if actor==m.incumbent:
        return "no"
    if actor==m.candidate:
        p=policies(world)[original.faction]
        old=p.offices.get(m.prior_office)
        gain=p.offices[m.office].rank-(old.rank if old else 0)
        return "yes" if gain+_personal(person,state,"internal_reform")>=0 else "no"
    support=_trust(state,actor,m.candidate) if m.candidate else 0
    loyalty=_trust(state,actor,m.incumbent) if m.incumbent else 0
    score=support-loyalty
    from app.services.urs_foundation import delegated_interest
    score+=delegated_interest(world,state,original.faction,actor,m.candidate,m.incumbent)
    p=policies(world)[original.faction]
    if p.merit:
        from app.services.oae2_opportunity import merit_bonus
        score+=merit_bonus(state,original.faction,m.candidate,actor,p.merit.vote_weight)
        score-=merit_bonus(state,original.faction,m.incumbent,actor,p.merit.vote_weight)
    return "yes" if score>10 else "no" if score< -10 else "abstain"


def autonomous_candidate(world,previous,state):
    from app.services.npl3_spawn import project_world
    from app.services.oae2_lifecycle import _player,_location,retired
    from app.services.oae2_membership import _trust
    from app.services.oae_organization import policies,organization_roster
    from app.services.oae_local_decision import _personal, _utility
    from app.services.npl3_life import dead
    from app.services.oae_operations import clock
    if clock(state)<=clock(previous):
        return None
    raw=world.world_bible.mechanics.get("eden_oae_organizations",{}).get("organizations",{})
    if not any(isinstance(p,dict) and p.get("governance") for p in raw.values()) and not records(state):
        return None
    world=project_world(world,state)
    player=_player(world)
    motions,ballots,closed=history(state)
    for key,original in motions.items():
        if key in closed:
            continue
        m=original.motion
        if not _binding(world,state,original.faction,m,original.actor) or clock(state)>=m.deadline or responders(m)<=set(ballots[key]):
            return None,("resolve",(key,))
        for actor in sorted(responders(m)-set(ballots[key])):
            if actor!=player and not dead(world,state,actor) and _location(world,state,actor):
                return actor,("ballot",(key,_npc_vote(world,state,original,actor)))
    if len(motions)-len(closed)>=MAX_PENDING:
        return None
    people={c.id:c for c in world.world_bible.characters}
    configs=policies(world)
    fids=sorted(fid for fid,p in configs.items() if p.governance and not retired(state,fid))
    off=state.turn_index%max(1,len(fids))
    for fid in (fids[off:]+fids[:off])[:4]:
        p=configs[fid]
        rule=p.governance
        if (not rule.autonomous or clock(state)//rule.interval_minutes==clock(previous)//rule.interval_minutes
                or any(k not in closed and o.faction==fid for k,o in motions.items())
                or any(o.faction==fid and clock(state)-r.minute<rule.interval_minutes
                    for k,r in closed.items() for o in [motions[k]])):
            continue
        members,offices=organization_roster(world,state,fid)
        candidates=[]
        if rule.operating_decisions and p.operating_shift is not None and rule.mode!="strength":
            from app.services.oae_operations import pause_key
            paused=state.flags.get(pause_key(fid))=="paused"
            op="resume" if paused else "pause"
            for actor in sorted(members)[:16]:
                if actor==player or dead(world,state,actor) or people[actor].simulation_tier=="background":
                    continue
                score=_utility(people[actor],state,p.decision,"other",_operating_benefit(world,state,fid,actor,p.operating_shift.benefit))
                if not score or (score>0)!=paused:
                    continue
                try:
                    _motion(world,state,actor,op,(fid,))
                    candidates.append((-abs(score),actor,(op,(fid,))))
                except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                    continue
        from app.services.oae2_opportunity import merit,merit_bonus,active_actors
        working=active_actors(state) if p.opportunities or p.order_opportunities else set()
        from app.services.urs_governance import binding as rights_binding, autonomous_candidates as rights_candidates
        if rights_binding(world,fid,state) is not None:
            candidates.extend(rights_candidates(world,state,fid,members,offices,player=player,people=people,working=working))
            if candidates:
                _,actor,cmd=min(candidates)
                return actor,cmd
            continue
        if p.merit and rule.mode=="vote":
            # A productive member can seek a higher vacant office through
            # the real electorate without inventing hostility to an incumbent.
            for actor in sorted(members)[:16]:
                if (actor==player or actor in working or dead(world,state,actor)
                        or people[actor].simulation_tier=="background"):
                    continue
                points=merit(state,fid,actor,viewer=actor)
                if points<p.merit.nomination_minimum:
                    continue
                own=p.offices.get(offices.get(actor,""))
                for office in sorted(p.offices):
                    gain=p.offices[office].rank-(own.rank if own else 0)
                    if gain<=0 or office in offices.values():
                        continue
                    try:
                        _motion(world,state,actor,"appoint",(fid,office,actor))
                        candidates.append((-gain-points,actor,("appoint",(fid,office,actor))))
                    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                        continue
        if rule.mode=="appointment":
            # The actual authorized officer chooses their own allies or
            # removal of a rival. Do not impersonate the incumbent.
            for proposer in sorted(offices)[:8]:
                if proposer==player or dead(world,state,proposer) or people[proposer].simulation_tier=="background":
                    continue
                for target in sorted(members)[:16]:
                    if target==proposer or dead(world,state,target):
                        continue
                    trust=_trust(state,proposer,target)
                    points=merit(state,fid,target,viewer=proposer) if p.merit else 0
                    evaluation=trust+(merit_bonus(state,fid,target,proposer,p.merit.appointment_weight) if p.merit else 0)
                    options=[]
                    if target in offices and evaluation<-40:
                        options=[("revoke",(fid,target))]
                    elif target not in offices and evaluation>=60:
                        options=[("appoint",(fid,office,target)) for office in sorted(p.offices)
                                 if office not in offices.values()]
                    elif p.merit and points>=p.merit.nomination_minimum and evaluation>=60:
                        own=p.offices.get(offices.get(target,""))
                        options=[("appoint",(fid,office,target)) for office in sorted(p.offices)
                                 if office not in offices.values() and p.offices[office].rank>(own.rank if own else 0)]
                    for op,args in options[:4]:
                        try:
                            _motion(world,state,proposer,op,args)
                            candidates.append((-abs(evaluation),proposer,(op,args)))
                        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                            continue
        # Campaign goals remain the normal path to office. A displaced
        # incumbent may seek one return vote per handover, after regrouping.
        if p.campaign and rule.mode=="vote":
            for key,resolution in closed.items():
                original=motions[key]
                motion=original.motion
                actor=motion.incumbent
                incumbent=motion.candidate
                if (original.faction!=fid or motion.operation!="transfer" or resolution.status!="passed"
                        or actor==player or actor not in members or actor in working or actor in offices
                        or offices.get(incumbent)!=motion.office or dead(world,state,actor)
                        or people[actor].simulation_tier=="background"
                        or clock(state)-resolution.minute<max(240,p.campaign.retry_minutes)):
                    continue
                if any(o.faction==fid and o.turn>resolution.turn and o.motion.operation=="transfer"
                       and (o.actor==actor or o.motion.incumbent==incumbent and k in closed and closed[k].status=="passed")
                       for k,o in motions.items()):
                    continue
                # Use the former holder's own relationships, never secret ballots.
                support=max((_trust(state,actor,a) for a in members if a not in {actor,incumbent,player}
                             and not dead(world,state,a)),default=0)
                score=support+_personal(people[actor],state,"internal_reform")-_trust(state,actor,incumbent)
                if support<30 or score<0:
                    continue
                args=(fid,incumbent,actor)
                try:
                    _motion(world,state,actor,"transfer",args)
                except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                    continue
                candidates.append((-score,actor,("transfer",args)))
        for incumbent,office in ([] if p.campaign else sorted(offices.items())[:8]):
            for actor in sorted(members)[:16]:
                if (actor==player or actor==incumbent or actor in working or offices.get(actor)==office
                        or dead(world,state,actor) or people[actor].simulation_tier=="background"):
                    continue
                ambition=_personal(people[actor],state,"internal_reform")
                earned=merit(state,fid,actor,viewer=actor) if p.merit else 0
                eligible_merit=bool(p.merit and earned>=p.merit.nomination_minimum
                    and p.offices[office].rank>(p.offices[offices[actor]].rank if actor in offices else 0))
                if not dead(world,state,incumbent) and _trust(state,actor,incumbent)>=-20 and not eligible_merit:
                    continue
                score=ambition+max(0,-_trust(state,actor,incumbent))+p.offices[office].rank+max(0,earned)
                if score<=0:
                    continue
                # An appointer must evaluate their own interest. Never turn
                # another actor's rivalry into the incumbent's consent.
                if rule.mode=="appointment":
                    continue
                proposer=actor
                if proposer==player or dead(world,state,proposer):
                    continue
                cmd=("transfer",(fid,incumbent,actor))
                try:
                    _motion(world,state,proposer,cmd[0],cmd[1])
                    candidates.append((-score,proposer,cmd))
                except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                    continue
        if candidates:
            _,actor,cmd=min(candidates)
            return actor,cmd
    return None


def player_choices(world,state,*,limit=3,faction_id=None):
    from app.services.npl3_spawn import project_world
    from app.services.oae2_lifecycle import _player
    from app.services.oae_operations import clock
    motions,ballots,closed=history(state)
    if not motions:
        return []
    world=project_world(world,state)
    actor=_player(world)
    return [Choice(id="oae-command-"+key[-32:]+"-"+vote,label=f"组织治理 表决 {key} {label}",intent="organization")
        for key,o in motions.items() if (faction_id is None or o.faction==faction_id) and key not in closed and actor in responders(o.motion)
        and actor not in ballots[key] and clock(state)<o.motion.deadline and _binding(world,state,o.faction,o.motion,o.actor)
        for vote,label in (("yes","赞成"),("no","反对"),("abstain","弃权"))][:limit]


def visible_notices(world,state):
    from app.services.oae2_lifecycle import _player
    player=_player(world)
    return [e.summary for e in state.events if e.id.startswith(PREFIX) and e.turn_index==state.turn_index
            and player in e.known_by_character_ids]


def validate_snapshot(world,state):
    journal=records(state)
    if not journal:
        return
    from app.services.npl3_spawn import project_world
    from app.services.oae2_lifecycle import records as life_records
    from app.services.oae2_membership import records as social_records
    from app.services.oae_operations import digest
    world=project_world(world,state)
    motions,ballots,closed=history(state)
    if {r.turn for r in journal}&{r.turn for r in [*life_records(state),*social_records(state)]}:
        raise ValueError("multiple organization governance operations")
    people={c.id for c in world.world_bible.characters}
    events={e.id:e for e in state.events}
    for key,o in motions.items():
        m=o.motion
        from app.services.urs_governance import commitment, historical_weights_valid
        rule=_config(world,o.faction,m.office,state)
        if (rule is None or commitment(world,o.faction,m.office,rule,state)!=m.commitment
                or rule.mode!=m.mode or rule.approval_bp!=m.approval_bp or rule.quorum_bp!=m.quorum_bp
                or rule.secret_ballot!=m.secret or rule.strength_exponent!=m.exponent
                or m.deadline!=o.minute+rule.voting_minutes
                or m.mode=="vote" and o.actor not in m.electorate
                or m.operation in OPERATING and not rule.operating_decisions
                or not set(audience(o,m))<=people
                or m.sponsor is not None and (m.candidate is None or m.sponsor not in {f.id for f in world.world_bible.factions})
                or not historical_weights_valid(world,state,o.faction,m.office,rule,m,o.turn)):
            raise ValueError("unreviewed governance motion")
        close=closed.get(key)
        if close and close.proof:
            sample=_sample(world,key,close,m)
            if sample.commitment()!=close.proof or sample.accepted!=(close.status=="passed"):
                raise ValueError("invalid governance strength proof")
    for r in journal:
        original=r if r.kind=="motion" else motions[r.proposal]
        e=events.get(identity(r))
        if e is None:
            if len(state.events)<200 or r.turn>=state.turn_index:
                raise ValueError("missing governance event")
            continue
        expected=_event(world,state,r,original)
        if (e.turn_index!=r.turn or (e.day_index-1)*1440+e.minute_of_day!=r.minute
                or e.actor_ref!=expected.actor_ref or e.target_refs!=expected.target_refs
                or e.event_type!="faction_action" or e.source_action_id!=e.id
                or e.location_id!=r.location or e.known_by_character_ids!=expected.known_by_character_ids
                or e.participant_character_ids!=expected.participant_character_ids or e.summary!=expected.summary):
            raise ValueError("invalid accepted governance evidence")
