"""R05C: reviewed, bounded entitlement opportunities; AME is an optional signal adapter."""
from __future__ import annotations

from pydantic import Field
from app.domain.entities import DomainModel
from app.services import urs_rights as u


class Quote(DomainModel):
    period: int = Field(ge=1)
    market_turn: int = Field(ge=1)
    contribution: int = Field(gt=0, le=10**12)
    subscriber: int = Field(ge=0, le=7)


def validate_policies(world,entries,people,organizations):
    active=[s for _,s in entries.values() if s.investment_policy]
    if not active:
        return
    from app.services import ame_market as ame
    markets=ame.configurations(world)
    for s in active:
        p=s.investment_policy
        from app.services.urs_transactions import _account
        if (s.mode=="exclusive" or s.target.kind!="faction" or "root_authority" in s.rights
            or s.target.id not in s.representatives or p.max_payment and not s.cash_attribute
            or s.mode=="eligibility" and (p.issue_units!=1 or p.max_payment)):
            raise ValueError("opportunity needs reviewed organization and compatible rights")
        if p.market:
            if (p.market not in markets or s.mode!="share" or
                not {"ownership","vote"}<=set(s.rights) or s.financial_approval!="charter"
                or p.min_payment<1):
                raise ValueError("market investment needs reviewed charter and operating market")
            _,m,_,_=markets[p.market]
            if m.cash_attribute!=s.cash_attribute or not any(
                t.faction==s.target.id and t.side=="sell" and t.unit_value is not None for t in m.traders):
                raise ValueError("investment needs reviewed operating seller cost")
        else:
            _account(world,p.signal_attribute)
            if not p.candidate_attribute:
                raise ValueError("institutional opportunity needs reviewed eligibility metric")
            _account(world,p.candidate_attribute)
            if "ownership" in s.rights and p.min_payment==0:
                raise ValueError("ownership issuance requires resource consideration")
        for r in p.subscribers:
            if (r.storage_key not in people|organizations or r==s.target
                or r.kind=="faction" and r.id not in s.representatives):
                raise ValueError("invalid reviewed investor")
        if any(k.startswith("invest-") for k in s.terms):
            raise ValueError("reserved dynamic offer ID")


def identity(q):
    return f"invest-{q.period}-{q.subscriber}"


def terms(s,q):
    p=s.investment_policy
    if not p or q.subscriber>=len(p.subscribers) or s.issued_units+p.issue_units>u.MAX_UNITS:
        raise ValueError("invalid investment quote")
    # Bounded simplified price signal, not a full corporate valuation.
    price=max(p.min_payment,min(p.max_payment,q.contribution*p.issue_units//s.issued_units))
    projected=q.contribution*p.issue_units//(s.issued_units+p.issue_units)
    if p.market and projected*10000<price*p.min_yield_bp:
        raise ValueError("investment below reviewed expected yield")
    return u.Term(operation="issue",recipient=p.subscribers[q.subscriber],
                  units=p.issue_units,cash=price)


def source(world,state,s):
    from app.services import ame_market as ame
    e,m,_,fp=ame.configurations(world,state)[s.investment_policy.market]
    return ame._pool(state,e,m,fp)


def validate_quote(world,state,s,q,turn):
    from app.services.urs_capital import _contribution
    policy=s.investment_policy
    if not policy or q.market_turn>=turn:
        raise ValueError("opportunity lacks prior evidence")
    if policy.market:
        p=source(world,state,s)
        if not p.last or q.period>p.last.period or q.market_turn>p.last.turn:
            raise ValueError("investment lacks accepted market evidence")
        if p.last.period==q.period and (q.market_turn!=p.last.turn or q.contribution!=_contribution(p,s.target.id)):
            raise ValueError("investment quote source mismatch")
    else:
        from app.services.oae_operations import clock
        if q.period>clock(state)//policy.interval_minutes:
            raise ValueError("institutional quote in future")
    return terms(s,q)


def discover(world,state,s,journal):
    from app.services.urs_capital import _contribution
    p=s.investment_policy
    if not p:
        return {}
    if p.market:
        market=source(world,state,s)
        if not market.last or market.last.turn>=state.turn_index:
            return {}
        period,source_turn=market.last.period,market.last.turn
        margin=_contribution(market,s.target.id)
    else:
        from app.services.oae_operations import clock
        period,source_turn=clock(state)//p.interval_minutes,state.turn_index-1
        if period<1 or source_turn<1:
            return {}
        margin=state.entity_attributes[s.target.storage_key][p.signal_attribute]
    if margin<=0 or any(r.settled and r.quote and r.quote.period==period for r in journal):
        return {}
    cash=state.entity_attributes[s.target.storage_key][s.cash_attribute] if s.cash_attribute else 0
    result={}
    for i,r in enumerate(p.subscribers):
        q=Quote(period=period,market_turn=source_turn,contribution=margin,subscriber=i)
        try:
            t=terms(s,q)
            if not eligible(state,s,t):
                continue
            result[identity(q)]=(t,q)
        except (ValueError,KeyError):
            continue
    return result


def eligible(state,s,t):
    p=s.investment_policy
    if not p:
        return False
    if s.mode=="eligibility" and any(h.holder==t.recipient for h in s.holders):
        return False
    if p.candidate_attribute and state.entity_attributes[t.recipient.storage_key][p.candidate_attribute]<p.minimum_candidate_value:
        return False
    if t.cash and (state.entity_attributes[s.target.storage_key][s.cash_attribute]+t.cash>p.cash_target
        or state.entity_attributes[t.recipient.storage_key][s.cash_attribute]-t.cash<p.investor_reserve):
        return False
    return True


def choices(world,state,s,journal):
    from app.services.urs_transactions import _active
    active=_active(journal)
    if active:
        return {k:(terms(s,rows[0].quote),rows[0].quote) if rows[0].quote else (s.terms[k],None)
                for k,rows in active.items()}
    return {**{k:(t,None) for k,t in s.terms.items()},**discover(world,state,s,journal)}


def resolve(world,state,s,journal,term):
    if term in s.terms:
        return s.terms[term],None
    from app.services.urs_transactions import _active
    old=_active(journal).get(term,[])
    if old and old[0].quote:
        return terms(s,old[0].quote),old[0].quote
    return discover(world,state,s,journal)[term]


def interest(world,state,s,t,principal,actor,q):
    """Each NPC signs separately, using existing local interests and live cash."""
    if not q:
        return t.npc_values.get(actor,0)>0
    from app.services.oae_local_decision import _personal, _utility
    from app.services.oae_organization import policies
    p=s.investment_policy
    person=next(c for c in world.world_bible.characters if c.id==actor)
    if not eligible(state,s,t):
        return False
    if principal==t.recipient:
        benefit=max(1,q.contribution*t.units//(s.issued_units+t.units))
    else:
        benefit=t.cash if p.market else q.contribution
    if principal.kind=="faction":
        policy=policies(world).get(principal.id)
        return bool(policy and _utility(person,state,policy.decision,p.action,benefit)>0)
    return benefit+_personal(person,state,p.action)>0
