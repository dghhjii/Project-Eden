"""R05A: standing, cash-conserved distributions from accepted AME contribution.

No second cash ledger, simulated shareholder votes or accounting-profit claims.
The reviewed policy covers one named seller market; missed periods are not
retroactively reconstructed from the latest-only AME cursor.
"""
from __future__ import annotations

from pydantic import Field
from app.domain.entities import DomainModel, EntityRef
from app.schemas import WorldEventRecord
from app.services import urs_rights as u


class Payment(DomainModel):
    market_period: int = Field(ge=1)
    market_turn: int = Field(ge=1)
    turn: int = Field(ge=1)
    minute: int = Field(ge=0)
    actor: str
    contribution: int = Field(gt=0, le=10**12)
    amount: int = Field(gt=0, le=u.MAX_UNITS)
    paid: dict[str, int] = Field(min_length=1, max_length=u.MAX_HOLDERS)
    cumulative: int = Field(gt=0, le=10**18)


def validate_policies(world, entries):
    from app.services import ame_market as ame
    from app.services.oae_organization import policies
    active=[s for _,s in entries.values() if s.standing_distribution]
    if not active:
        return
    markets=ame.configurations(world)
    orgs=policies(world)
    for s in active:
        policy=s.standing_distribution
        fid=s.target.id
        p=orgs.get(fid)
        if (s.target.kind!="faction" or "revenue" not in s.rights or s.mode=="eligibility"
            or not s.cash_attribute
            or any(t.operation=="distribute" for t in s.terms.values())
            or not p or fid not in s.representatives):
            raise ValueError("invalid standing distribution mandate")
        if policy.market is None:
            if not s.distribution_budget_attribute:
                raise ValueError("resource allocation requires separate reviewed available budget")
            continue
        if s.distribution_budget_attribute is not None or policy.market not in markets:
            raise ValueError("invalid market source")
        _,market,_,_=markets[policy.market]
        sellers=[t for t in market.traders if t.faction==fid]
        if (market.cash_attribute!=s.cash_attribute or len(sellers)!=1
            or sellers[0].side!="sell" or sellers[0].unit_value is None):
            raise ValueError("standing dividend needs reviewed seller unit cost")
        # Avoid treating subsidies as earnings or ignoring another AME cost market.
        for key,(_,other,_,_) in markets.items():
            related=any(t.faction==fid for t in other.traders) or any(f.faction==fid for f in other.cash_flows)
            if related and (key!=policy.market or any(f.faction==fid and f.direction=="market_to_faction" for f in other.cash_flows)):
                raise ValueError("standing dividend requires isolated operating market without subsidy")


def _payment(state,key):
    from app.services.urs_transactions import _capital
    data=_capital(state,key)
    return Payment.model_validate(data) if data is not None else None


def _source(world,state,s):
    from app.services import ame_market as ame
    e,m,_,fp=ame.configurations(world,state)[s.standing_distribution.market]
    p=ame._pool(state,e,m,fp)
    return p


def _contribution(p,fid):
    if not p.last:
        return 0
    t=p.last.trades.get(fid)
    delta=p.last.changes.get(fid)
    if not t or t.side!="sell" or not delta or t.net<=0:
        return 0
    # Deduct actual outward transfers in this market in addition to reviewed
    # unit cost. Never treat cash balance, subsidies or unsold stock as profit.
    outward=max(0,t.quantity*p.price-delta.cash)
    return max(0,min(delta.cash,t.net-outward))


def _event_id(key,r):
    from app.services.oae_operations import digest
    return "urs-capital-"+digest([key,r.model_dump(mode="json")])[:40]


def _audience(r):
    return sorted({r.actor,*(k.split(":",1)[1] for k in r.paid if k.startswith("character:"))})


def _market_source_id(world,s,r):
    if not s.standing_distribution.market:
        return None
    from app.services import ame_market as ame
    e,_,_,_=ame.configurations(world)[s.standing_distribution.market]
    return ame._event_id(world,e,r.market_period)


def _market_cause(world,state,s,r):
    source_id=_market_source_id(world,s,r)
    if source_id is None:
        return []
    source=next((ev for ev in state.events if ev.id==source_id),None)
    if (source is None or source.turn_index!=r.market_turn
            or source.source_action_id!=source_id
            or source.actor_ref!=EntityRef(kind="abstract_market",id=s.standing_distribution.market)
            or not set(_audience(r))&set(source.known_by_character_ids)):
        return []
    return [source_id]


def _event(state,e,s,r,*,world=None):
    eid=_event_id(e.ref.id,r)
    audience=_audience(r)
    return WorldEventRecord(id=eid,turn_index=r.turn,event_type="story_event",
        actor_ref=EntityRef(kind="character",id=r.actor),target_refs=[e.ref,s.target],
        source_action_id=eid,summary=f"{e.name}：按已审核常设分配规则结算收益 {r.amount}。",
        participant_character_ids=audience,known_by_character_ids=audience,
        caused_by_event_ids=_market_cause(world,state,s,r) if world is not None else [],
        day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time)


def validate_snapshot(world,state,entries):
    from app.services.oae_operations import clock
    from app.services.state_transition import MAX_WORLD_EVENTS
    from app.services.urs_transactions import _capital
    people={c.id for c in world.world_bible.characters}
    holders=({"character:"+c.id for c in world.world_bible.characters}
        | {"faction:"+f.id for f in world.world_bible.factions})
    for key,(e,s) in entries.items():
        raw=_capital(state,key)
        if raw is None:
            continue
        r=Payment.model_validate(raw)
        policy=s.standing_distribution
        if (not policy or r.market_turn>=r.turn or r.turn>state.turn_index or r.minute>clock(state)
            or r.actor not in people or r.amount>policy.max_payment
            or r.amount>r.contribution*policy.rate_bp//10000 or r.cumulative<r.amount
            or any(k not in holders or k==s.target.storage_key or n<=0 for k,n in r.paid.items())
            or sum(r.paid.values())!=r.amount):
            raise ValueError("invalid capital payment cursor")
        if policy.market:
            p=_source(world,state,s)
            if not p.last or r.market_period>p.last.period or r.market_turn>p.last.turn:
                raise ValueError("capital payment without prior market period")
            if p.last.period==r.market_period and (p.last.turn!=r.market_turn or _contribution(p,s.target.id)!=r.contribution):
                raise ValueError("capital payment source mismatch")
        elif r.market_period!=r.minute//policy.interval_minutes:
            raise ValueError("invalid resource distribution period")
        event=next((x for x in state.events if x.id==_event_id(key,r)),None)
        if event is None:
            if len(state.events)<MAX_WORLD_EVENTS or r.turn==state.turn_index:
                raise ValueError("missing capital payment evidence")
        else:
            expected=_event(state,e,s,r,world=world)
            # Historical pre-WSI receipts legitimately lacked causal links.
            # A present link must be the exact authenticated market source.
            if event.caused_by_event_ids:
                source_id=_market_source_id(world,s,r)
                if (event.caused_by_event_ids!=[source_id] or
                        (any(x.id==source_id for x in state.events)
                         and event.caused_by_event_ids!=expected.caused_by_event_ids) or
                        (not any(x.id==source_id for x in state.events)
                         and (len(state.events)<MAX_WORLD_EVENTS or r.turn==state.turn_index))):
                    raise ValueError("invalid capital market causal source")
            if (event.turn_index!=r.turn or (event.day_index-1)*1440+event.minute_of_day!=r.minute
                or event.actor_ref!=expected.actor_ref or event.target_refs!=expected.target_refs
                or event.event_type!="story_event" or event.source_action_id!=event.id
                or event.summary!=expected.summary or event.known_by_character_ids!=expected.known_by_character_ids
                or event.participant_character_ids!=expected.participant_character_ids):
                raise ValueError("invalid capital payment evidence")


def _candidate(world,before,state,key,e,s):
    from app.services.oae_operations import clock
    from app.services.urs_transactions import _account, actor_for, _cash_deltas, _read
    from app.services.oae2_lifecycle import _player
    from app.services.oae2_governance import records
    from app.services.oae2_authority import records as authority_records
    from app.services.oae2_lifecycle import records as lifecycle_records
    if (not s.standing_distribution or state.turn_index!=before.turn_index+1 or clock(state)<=clock(before)
        or any(r.turn==state.turn_index for r in records(state))
        or any(r.turn==state.turn_index for r in authority_records(state))
        or any(r.turn==state.turn_index for r in lifecycle_records(state))):
        return None
    _,_,journals=_read(world,state)
    if any(r.turn==state.turn_index for rs in journals.values() for r in rs):
        return None
    policy=s.standing_distribution
    old=_payment(before,key)
    if _payment(state,key)!=old:
        raise ValueError("capital cursor changed before settlement")
    if policy.market:
        p=_source(world,before,s)
        current=_source(world,state,s)
        if not p.last or p!=current:
            return None
        period,source_turn=p.last.period,p.last.turn
        contribution=_contribution(p,s.target.id)
    else:
        period,source_turn=clock(state)//policy.interval_minutes,before.turn_index
        if source_turn<1 or period<=clock(before)//policy.interval_minutes:
            return None
        key_budget=s.distribution_budget_attribute
        contribution=before.entity_attributes[s.target.storage_key][key_budget]
        if state.entity_attributes[s.target.storage_key][key_budget]!=contribution:
            return None
    if old and old.market_period>=period:
        return None
    account=_account(world,s.cash_attribute)
    cash=state.entity_attributes[s.target.storage_key][s.cash_attribute]
    amount=min(contribution*policy.rate_bp//10000,policy.max_payment,max(0,cash-policy.cash_reserve))
    if amount<=0:
        return None
    debits={s.cash_attribute:amount}
    if not policy.market:
        debits[s.distribution_budget_attribute]=amount
    actor=actor_for(world,state,s,s.target,action=policy.action,target=s.target.id,debits=debits)
    if not actor or actor==_player(world):
        return None
    # Reuse exact URS largest-remainder split; no extra budget account is
    # debited because this accepted market period is the source and cursor.
    ordered=sorted(s.holders,key=lambda h:h.holder.storage_key)
    paid={h.holder.storage_key:amount*h.units//s.issued_units for h in ordered}
    remaining=amount-sum(paid.values())
    for h in sorted(ordered,key=lambda h:(-(amount*h.units%s.issued_units),h.holder.storage_key))[:remaining]:
        paid[h.holder.storage_key]+=1
    paid={k:n for k,n in paid.items() if n}
    deltas={s.target.storage_key:-amount,**paid}
    from app.services.rule_engine import checked_integer_add
    for party,n in deltas.items():
        value=state.entity_attributes[party][s.cash_attribute]
        if value!=before.entity_attributes[party][s.cash_attribute]:
            return None
        checked_integer_add(account,value,n)
    return Payment(market_period=period,market_turn=source_turn,turn=state.turn_index,
        minute=clock(state),actor=actor,contribution=contribution,amount=amount,paid=paid,
        cumulative=(old.cumulative if old else 0)+amount),deltas


def apply_due(world,before,state):
    from app.services.oae_operations import append_receipt
    from app.services.rule_engine import checked_integer_add, RuleError
    from app.services.urs_transactions import _account
    entries=u.current_entries(world,state)
    if not any(s.standing_distribution for _,s in entries.values()):
        return state,None
    # Bounded one payment per turn, rotate across configured policies.
    keys=sorted(k for k,(_,s) in entries.items() if s.standing_distribution)
    offset=state.turn_index%len(keys)
    for key in keys[offset:]+keys[:offset]:
        e,s=entries[key]
        try:
            result=_candidate(world,before,state,key,e,s)
            if result is None:
                continue
            r,deltas=result
            out=state.model_copy(deep=True)
            account=_account(world,s.cash_attribute)
            for party,n in deltas.items():
                out.entity_attributes[party][s.cash_attribute]=checked_integer_add(
                    account,out.entity_attributes[party][s.cash_attribute],n)
            if not s.standing_distribution.market:
                k=s.distribution_budget_attribute
                values=out.entity_attributes[s.target.storage_key]
                values[k]=checked_integer_add(_account(world,k),values[k],-r.amount)
            row=next(x for x in out.entity_states if x.ref==e.ref)
            row.components[u.STATE].data["capital"]=r.model_dump(mode="json")
            event=_event(state,e,s,r,world=world)
            append_receipt(out,event)
            validate_snapshot(world,out,entries)
            return out,event
        except (ValueError,KeyError,TypeError,AttributeError,StopIteration,RuleError):
            continue
    return state,None


def validate_continuation(world,before,after):
    entries=u.configurations(world)
    if not entries:
        return
    changed=[k for k in entries if _payment(before,k)!=_payment(after,k)]
    if not changed:
        return
    if len(changed)!=1:
        raise ValueError("one standing payment per accepted turn")
    key=changed[0]
    r=_payment(after,key)
    if not r or r.turn!=after.turn_index:
        raise ValueError("capital cursor cannot be deleted or rewritten")
    e,s=u.current_entries(world,before)[key]
    if not s.standing_distribution:
        raise ValueError("unbound capital mandate")
    candidate=after.model_copy(deep=True)
    row=next(x for x in candidate.entity_states if x.ref==e.ref)
    old=_payment(before,key)
    if old:
        row.components[u.STATE].data["capital"]=old.model_dump(mode="json")
    else:
        row.components[u.STATE].data.pop("capital",None)
    deltas={s.target.storage_key:-r.amount,**r.paid}
    for party,n in deltas.items():
        if after.entity_attributes[party][s.cash_attribute]!=before.entity_attributes[party][s.cash_attribute]+n:
            raise ValueError("capital payment cash not conserved")
        candidate.entity_attributes[party][s.cash_attribute]-=n
    if not s.standing_distribution.market:
        k=s.distribution_budget_attribute
        if after.entity_attributes[s.target.storage_key][k]!=before.entity_attributes[s.target.storage_key][k]-r.amount:
            raise ValueError("resource distribution budget not conserved")
        candidate.entity_attributes[s.target.storage_key][k]+=r.amount
    candidate.events=[x for x in candidate.events if x.id!=_event_id(key,r)]
    from app.services.urs_transactions import restore_replay_event_pressure
    restore_replay_event_pressure(before,after,candidate)
    expected,event=apply_due(world,before,candidate)
    actual=next((ev for ev in after.events if ev.id==_event_id(key,r)),None)
    if (event is None or actual is None or event!=actual or _payment(expected,key)!=r
            or expected.entity_attributes!=after.entity_attributes):
        raise ValueError("capital continuation fails exact settlement replay")
