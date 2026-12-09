"""R05C: market-backed, bounded discovery of independently consented issues."""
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
        if (s.mode!="share" or s.target.kind!="faction" or
            not {"ownership","vote"}<=set(s.rights) or not s.cash_attribute
            or s.financial_approval!="charter" or s.target.id not in s.representatives
            or p.market not in markets):
            raise ValueError("investment needs reviewed charter and operating market")
        _,m,_,_=markets[p.market]
        if m.cash_attribute!=s.cash_attribute or not any(
            t.faction==s.target.id and t.side=="sell" and t.unit_value is not None for t in m.traders):
            raise ValueError("investment needs reviewed operating seller cost")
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
    if projected*10000<price*p.min_yield_bp:
        raise ValueError("investment below reviewed expected yield")
    return u.Term(operation="issue",recipient=p.subscribers[q.subscriber],
                  units=p.issue_units,cash=price)


def source(world,state,s):
    from app.services import ame_market as ame
    e,m,_,fp=ame.configurations(world)[s.investment_policy.market]
    return ame._pool(state,e,m,fp)


def validate_quote(world,state,s,q,turn):
    from app.services.urs_capital import _contribution
    p=source(world,state,s)
    if q.market_turn>=turn or not p.last or q.period>p.last.period or q.market_turn>p.last.turn:
        raise ValueError("investment lacks accepted market evidence")
    if p.last.period==q.period and (q.market_turn!=p.last.turn or q.contribution!=_contribution(p,s.target.id)):
        raise ValueError("investment quote source mismatch")
    return terms(s,q)


def discover(world,state,s,journal):
    from app.services.urs_capital import _contribution
    p=s.investment_policy
    if not p:
        return {}
    market=source(world,state,s)
    if not market.last or market.last.turn>=state.turn_index:
        return {}
    margin=_contribution(market,s.target.id)
    if margin<=0 or any(r.settled and r.quote and r.quote.period==market.last.period for r in journal):
        return {}
    cash=state.entity_attributes[s.target.storage_key][s.cash_attribute]
    result={}
    for i,r in enumerate(p.subscribers):
        q=Quote(period=market.last.period,market_turn=market.last.turn,contribution=margin,subscriber=i)
        try:
            t=terms(s,q)
            if cash+t.cash>p.cash_target or state.entity_attributes[r.storage_key][s.cash_attribute]-t.cash<p.investor_reserve:
                continue
            result[identity(q)]=(t,q)
        except (ValueError,KeyError):
            continue
    return result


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
    if principal==t.recipient:
        if state.entity_attributes[principal.storage_key][s.cash_attribute]-t.cash<p.investor_reserve:
            return False
        benefit=q.contribution*t.units//(s.issued_units+t.units)
    else:
        # Issuer and existing owners value new actual working capital,
        # without pretending it is profit. Their preferences can reject it.
        if state.entity_attributes[s.target.storage_key][s.cash_attribute]+t.cash>p.cash_target:
            return False
        benefit=t.cash
    if principal.kind=="faction":
        policy=policies(world).get(principal.id)
        return bool(policy and _utility(person,state,policy.decision,"trade",benefit)>0)
    return benefit+_personal(person,state,"trade")>0
