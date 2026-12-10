"""R02: bounded, independently consented rights transactions on canonical accounts."""
from __future__ import annotations

import json
from typing import Literal
from pydantic import Field
from app.domain.entities import DomainModel, EntityRef, ComponentInstance, EntityState
from app.schemas import WorldEventRecord, Choice
from app.services import urs_rights as u, urs_investment as investment

MAX_SIGNATURES = 64
CONSENT_TTL_MINUTES = 1440


class Signature(DomainModel):
    term: str
    principal: EntityRef
    actor: str
    turn: int = Field(ge=1)
    minute: int = Field(ge=0)
    settled: bool
    reset: Literal["stale", "expired", "withdrawn"] | None = None
    quote: investment.Quote | None = None


def _signature_data(r):
    # Preserve IDs and stored JSON of pre-reset receipts.
    return r.model_dump(mode="json", exclude_none=True)


def _account(world, key):
    from app.services.world_profile import resolve_world_profile
    from app.services.npl_resource_capabilities import _protected
    package = resolve_world_profile(world.world_bible).rule_package
    spec = package.attributes.get(key) if package and key else None
    if spec is None or spec.kind != "integer" or spec.minimum != 0 or spec.maximum is None or key in _protected(package):
        raise ValueError("rights transaction needs reviewed unprotected integer account")
    return spec


def validate_terms(world, entries, people, organizations):
    from app.services.oae_organization import policies
    orgs = policies(world) if any(s.terms or s.representatives or s.governs_offices or s.managed_offices or s.board_offices
                                 for _, s in entries.values()) else {}
    from app.services.urs_capital import validate_policies
    validate_policies(world,entries)
    investment.validate_policies(world,entries,people,organizations)
    bound = set()
    for _, s in entries.values():
        for fid, office in s.representatives.items():
            if fid not in orgs or office not in orgs[fid].offices:
                raise ValueError("unknown rights representative office")
        if s.cash_attribute is not None:
            _account(world, s.cash_attribute)
        if s.distribution_budget_attribute is not None:
            _account(world, s.distribution_budget_attribute)
            if s.distribution_budget_attribute == s.cash_attribute:
                raise ValueError("distribution budget and cash must differ")
        if s.governs_offices or s.board_offices or s.managed_offices:
            p = orgs.get(s.target.id) if s.target.kind == "faction" else None
            offices = set(s.governs_offices) | set(s.managed_offices)
            if (not p or not p.governance or p.governance.mode != "vote"
                or not ({"vote", "root_authority"} & set(s.rights))
                or not s.governs_offices or not offices <= set(p.offices)
                or len(offices) != len(s.governs_offices) + len(s.managed_offices)
                or len(set(s.board_offices)) != len(s.board_offices)
                or not set(s.board_offices) <= set(s.governs_offices)
                or bool(s.managed_offices) != bool(s.board_offices)
                or s.target.id in bound
                or p.governance.operating_decisions
                or p.governance.offices and offices != set(p.governance.offices)
                or not p.governance.offices and offices != set(p.offices)):
                raise ValueError("invalid or incomplete rights governance binding")
            bound.add(s.target.id)
        if s.financial_approval=="charter":
            p=orgs.get(s.target.id) if s.target.kind=="faction" else None
            if (not p or not p.governance or p.governance.mode!="vote"
                or s.mode!="share" or "vote" not in s.rights
                or not s.governs_offices):
                raise ValueError("financial charter needs actual URS voting pool and reviewed D04 governance")
        for key, t in s.terms.items():
            if not key or len(key) > 48 or any(c.isspace() for c in key):
                raise ValueError("invalid term identity")
            if any(r.storage_key not in people | organizations or r == s.target
                   for r in (t.source, t.recipient) if r is not None):
                raise ValueError("unknown or self rights party")
            if any("character:" + a not in people or not -1000 <= v <= 1000 for a, v in t.npc_values.items()):
                raise ValueError("invalid reviewed NPC opportunity value")
            if t.operation in {"transfer", "grant"}:
                if (s.transfer_rule == "none" or s.mode == "eligibility" or t.source is None
                    or t.recipient is None or t.source == t.recipient or t.units < 1
                    or (t.operation == "transfer") != bool(t.cash)):
                    raise ValueError("invalid reviewed transfer")
            elif t.operation == "inherit":
                if (s.succession_rule != "approved" or t.source is None or t.source.kind != "character"
                    or t.recipient is None or t.source == t.recipient or t.units < 1 or t.cash):
                    raise ValueError("invalid reviewed succession")
            elif t.operation == "issue":
                if (s.mode != "share" or s.target.kind != "faction" or "ownership" not in s.rights
                    or t.source is not None or t.recipient is None or t.units < 1 or not t.cash):
                    raise ValueError("invalid reviewed issue")
            elif (t.source is not None or t.recipient is not None or t.units or not t.cash
                  or s.target.kind != "faction" or "revenue" not in s.rights or s.mode == "eligibility"
                  or not s.distribution_budget_attribute):
                raise ValueError("distribution requires explicit approved surplus budget account")
            if t.cash and not s.cash_attribute:
                raise ValueError("missing rights cash account")
            # A reviewed issuer cannot stand in for the owners' independent consent.
            parties = [r for r in (t.source, t.recipient) if r is not None]
            if t.operation in {"issue", "distribute"} or s.transfer_rule == "approved" and t.operation in {"transfer", "grant"}:
                if s.target.kind != "faction":
                    raise ValueError("approved operation needs organizational issuer")
                parties.append(s.target)
            if t.operation in {"issue", "distribute"}:
                parties.extend(h.holder for h in s.holders)
            if any(r.kind == "faction" and r.id not in s.representatives for r in parties):
                raise ValueError("missing organization representative binding")


def _required(s, t):
    if t.operation == "inherit":
        return {t.recipient.storage_key: t.recipient}
    if t.operation in {"issue", "distribute"}:
        refs = [s.target, *(h.holder for h in s.holders)]
        if t.recipient:
            refs.append(t.recipient)
    else:
        refs = [t.source, t.recipient]
        if s.transfer_rule == "approved":
            refs.append(s.target)
    return {r.storage_key: r for r in refs}


def _ready(world,s,t,principals):
    eligible=set(_required(s,t))
    signed=set(principals)
    if not signed<=eligible:
        return False
    if s.financial_approval!="charter" or t.operation not in {"issue","distribute"}:
        return signed==eligible
    from app.services.oae_organization import policies
    from app.services.oae2_governance import weighted_approval
    # The issuer and a subscriber must each give independent consent even
    # when a controlling shareholder already approves the financial decision.
    mandatory={s.target.storage_key}
    if t.operation=="issue":
        mandatory.add(t.recipient.storage_key)
    if not mandatory<=signed:
        return False
    rule=policies(world)[s.target.id].governance
    weights={h.holder.storage_key:h.units for h in s.holders}
    votes={k:"yes" for k in signed if k in weights}
    return weighted_approval(weights,votes,approval_bp=rule.approval_bp,quorum_bp=rule.quorum_bp)


def _units(s, t):
    if t.operation == "distribute":
        return s
    units = {h.holder.storage_key: h for h in s.holders}
    counts = {key: h.units for key, h in units.items()}
    refs = {key: h.holder for key, h in units.items()}
    if t.source:
        key = t.source.storage_key
        if counts.get(key, 0) < t.units or t.operation == "inherit" and counts[key] != t.units:
            raise ValueError("insufficient units or incomplete succession")
        counts[key] -= t.units
    key = t.recipient.storage_key
    refs[key] = t.recipient
    counts[key] = counts.get(key, 0) + t.units
    data = s.model_dump(mode="python")
    data["holders"] = [dict(holder=refs[k].model_dump(mode="python"), units=n) for k, n in sorted(counts.items()) if n]
    data["issued_units"] = s.issued_units + (t.units if t.operation == "issue" else 0)
    return u.RightsPool.model_validate(data)


def _cash_deltas(s, t):
    result = {}
    def add(ref, key, amount):
        if amount:
            pair = (ref.storage_key, key)
            result[pair] = result.get(pair, 0) + amount
    if t.operation == "transfer":
        add(t.recipient, s.cash_attribute, -t.cash)
        add(t.source, s.cash_attribute, t.cash)
    elif t.operation == "issue":
        add(t.recipient, s.cash_attribute, -t.cash)
        add(s.target, s.cash_attribute, t.cash)
    elif t.operation == "distribute":
        add(s.target, s.cash_attribute, -t.cash)
        add(s.target, s.distribution_budget_attribute, -t.cash)
        # Exact largest remainder, stable ordering; no invented fractional money.
        rows = sorted((h.holder.storage_key, h) for h in s.holders)
        base = {k: t.cash*h.units//s.issued_units for k,h in rows}
        remainder = t.cash-sum(base.values())
        order = sorted(rows, key=lambda x: (-(t.cash*x[1].units % s.issued_units), x[0]))
        for k,_ in order[:remainder]:
            base[k] += 1
        for k,h in rows:
            add(h.holder, s.cash_attribute, base[k])
    return {k:v for k,v in result.items() if v}


def _row(e, s, signatures, capital=None):
    row = u._initial(e, s)
    if signatures:
        row.components[u.STATE].data["signatures"] = [_signature_data(r) for r in signatures]
    if capital is not None:
        row.components[u.STATE].data["capital"]=capital
    return row


def _capital(state,key):
    row=next(r for r in state.entity_states if r.ref.kind==u.KIND and r.ref.id==key)
    return row.components[u.STATE].data.get("capital")


def _canonical(row):
    return json.dumps(row.model_dump(mode="json"), sort_keys=True)


def _read(world, state):
    entries = u.configurations(world)
    from app.services.urs_foundation import entries as formations
    dynamic=formations(world,state)
    if set(entries)&set(dynamic) or len(entries)+len(dynamic)>u.MAX_POOLS:
        raise ValueError("formation rights pool collision or capacity")
    entries.update(dynamic)
    rows = [r for r in state.entity_states if r.ref.kind == u.KIND or u.CONFIG in r.components or u.STATE in r.components]
    if len(rows) != len(entries) or len({r.ref.storage_key for r in rows}) != len(rows):
        raise ValueError("missing, duplicate or unbound rights pool")
    journals = {}
    for r in rows:
        if r.ref.kind != u.KIND or r.ref.id not in entries or set(r.components) != {u.STATE}:
            raise ValueError("unbound rights pool")
        raw = r.components[u.STATE].data.get("signatures", [])
        if not isinstance(raw, list) or len(raw) > MAX_SIGNATURES:
            raise ValueError("rights journal capacity")
        journals[r.ref.id] = [Signature.model_validate(x) for x in raw]
        if any(a.turn >= b.turn for a,b in zip(journals[r.ref.id],journals[r.ref.id][1:])):
            raise ValueError("rights journal order")
    return entries, {r.ref.id:r for r in rows}, journals


def _event_id(pool, r):
    from app.services.oae_operations import digest
    return "urs-" + digest([pool, _signature_data(r)])[:40]


def _event(state, e, s, r):
    term = investment.terms(s,r.quote) if r.quote else s.terms[r.term]
    audience = sorted({r.actor, *(x.id for x in _required(s,term).values() if x.kind=="character")})
    message = ("旧同意已失效，须重新独立确认。" if r.reset in {"stale","expired"} else
               "已撤回待签事项，未发生权益或资金转移。" if r.reset=="withdrawn" else
               "已真实结算。" if r.settled else "已独立同意，等待其他权利人。")
    return WorldEventRecord(id=_event_id(e.ref.id,r), turn_index=r.turn, event_type="story_event",
        summary=f"权益事项 {e.name} / {r.term}：" + message,
        actor_ref=EntityRef(kind="character",id=r.actor), target_refs=[e.ref,s.target],
        source_action_id=_event_id(e.ref.id,r), participant_character_ids=audience, known_by_character_ids=audience,
        day_index=state.day_index, minute_of_day=state.minute_of_day, world_time=state.world_time, importance=3)


def replay(world,state,*,through_turn=None):
    from app.services.state_transition import MAX_WORLD_EVENTS
    from app.services.oae_operations import clock
    entries,rows,journals = _read(world,state)
    if not entries:
        return {}
    current = dict(entries)
    snapshot = None
    seen, started, completed, used_turns = {}, {}, set(), set()
    quotes, completed_periods = {}, set()
    people = {c.id for c in world.world_bible.characters}
    timeline = sorted((r.turn,key,r) for key, rs in journals.items() for r in rs)
    events = {ev.id:ev for ev in state.events}
    for turn,key,r in timeline:
        if through_turn is not None and turn > through_turn and snapshot is None:
            snapshot = dict(current)
        if turn in used_turns or turn > state.turn_index or r.minute > clock(state) or r.actor not in people:
            raise ValueError("invalid rights signature chronology")
        used_turns.add(turn)
        e,s = current[key]
        pair = (key,r.term)
        if r.quote is not None:
            if r.term!=investment.identity(r.quote) or r.term in s.terms or (key,r.quote.period) in completed_periods:
                raise ValueError("invalid or repeated investment quote")
            t=investment.validate_quote(world,state,s,r.quote,turn)
        else:
            t=s.terms.get(r.term)
        if pair in quotes and quotes[pair]!=r.quote:
            raise ValueError("pending investment quote changed")
        quotes[pair]=r.quote
        if t is None or pair in completed:
            raise ValueError("invalid or repeated reviewed term")
        required = _required(s,t)
        if any(k[0]==key and k!=pair and k not in completed for k in seen):
            raise ValueError("overlapping pending rights terms")
        prior = seen.setdefault(pair,{})
        if r.reset:
            if (not prior or r.settled or r.principal.storage_key not in required
                or r.reset=="expired" and r.minute<started[pair]+CONSENT_TTL_MINUTES
                or r.reset in {"stale","expired"} and prior.get(r.principal.storage_key)!=r.actor):
                raise ValueError("invalid pending rights reset")
        elif r.principal.storage_key not in required or r.principal.storage_key in prior:
            raise ValueError("duplicate or unbound consent")
        if r.principal.kind=="character" and r.actor!=r.principal.id:
            raise ValueError("person cannot be impersonated")
        if r.principal.kind=="faction" and r.principal.id not in s.representatives:
            raise ValueError("unbound organizational consent")
        if not r.reset:
            if not prior:
                started[pair]=r.minute
            prior[r.principal.storage_key] = r.actor
            if (not set(prior)<=set(required) or r.settled != _ready(world,s,t,prior)
                or r.minute>=started[pair]+CONSENT_TTL_MINUTES):
                raise ValueError("invalid consent completion or expired consent")
        event=events.get(_event_id(key,r))
        if event is None and (len(state.events)<MAX_WORLD_EVENTS or turn==state.turn_index):
            raise ValueError("missing rights event")
        if event is not None:
            expected=_event(state,e,s,r)
            if (event.turn_index!=turn or (event.day_index-1)*1440+event.minute_of_day!=r.minute
                or event.event_type!=expected.event_type or event.source_action_id!=event.id
                or event.actor_ref!=expected.actor_ref or event.target_refs!=expected.target_refs
                or event.summary!=expected.summary or event.known_by_character_ids!=expected.known_by_character_ids):
                raise ValueError("invalid rights event")
        if r.reset:
            seen.pop(pair)
            started.pop(pair)
            quotes.pop(pair)
        elif r.settled:
            current[key]=(e,_units(s,t))
            u._reject_cycles(u._ownership_edges(current))
            completed.add(pair)
            if r.quote:
                completed_periods.add((key,r.quote.period))
    for key,(e,s) in current.items():
        if _canonical(rows[key]) != _canonical(_row(e,s,journals[key],_capital(state,key))):
            raise ValueError("rights changed without an accepted transition")
    return snapshot if snapshot is not None else current


def actor_for(world,state,s,principal,*,action="internal_reform",target=None,debits=None):
    from app.services.npl3_life import dead
    from app.services.oae2_lifecycle import retired
    from app.services.oae_organization import policies, organization_roster
    from app.services.oae2_authority import operation_allowed
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    if principal.kind=="character":
        return None if dead(world,state,principal.id) else principal.id
    fid=principal.id
    if retired(state,fid) or fid not in policies(world) or fid not in s.representatives:
        return None
    _,offices=organization_roster(world,state,fid)
    eligible=[a for a,o in offices.items() if o==s.representatives[fid]
              and not dead(world,state,a) and operation_allowed(world,state,fid,a,action,target=target,debits=debits or {})]
    return eligible[0] if len(eligible)==1 else None


def _signer(world,state,s,t,principal):
    debits={k:-v for (p,k),v in _cash_deltas(s,t).items() if p==principal.storage_key and v<0}
    return actor_for(world,state,s,principal,action="trade" if debits else "internal_reform",
                     target=s.target.id,debits=debits)


def _active(journal):
    """Only the current attempt; reset records never count as signatures."""
    active={}
    for r in journal:
        if r.reset or r.settled:
            active.pop(r.term,None)
        else:
            active.setdefault(r.term,[]).append(r)
    return active


def _reset_reason(world,state,s,t,old):
    from app.services.oae_operations import clock
    if clock(state)>=old[0].minute+CONSENT_TTL_MINUTES:
        return "expired"
    required=_required(s,t)
    if any(r.principal.storage_key not in required or _signer(world,state,s,t,r.principal)!=r.actor for r in old):
        return "stale"
    return None


def _turn_available(state,journals,journal):
    from app.services.oae2_governance import records as governance_records
    from app.services.oae2_lifecycle import records as lifecycle_records
    return (not any(r.turn==state.turn_index for r in lifecycle_records(state))
        and len(journal)<MAX_SIGNATURES
        and not any(r.turn==state.turn_index for rs in journals.values() for r in rs)
        and not any(r.turn==state.turn_index for r in governance_records(state)))


def _check_property_security(world,state,key,s,t,term):
    """Respect reviewed AME collateral on real URS units. No forced consent."""
    from app.services import ame_market as ame
    for definition in world.world_bible.entities:
        if definition.ref.kind!=ame.KIND or ame.CONFIG not in definition.components:
            continue
        raw=definition.components[ame.CONFIG].data.get("credit") or {}
        pledge=raw.get("property_pledge")
        if not pledge or pledge.get("pool")!=key:
            continue
        spec=ame.Market.model_validate(definition.components[ame.CONFIG].data)
        loan=spec.credit
        collateral=loan.property_pledge
        disposition=s.terms[collateral.enforcement_term]
        rows=[r for r in state.entity_states if r.ref==definition.ref and ame.STATE in r.components]
        if len(rows)!=1:
            raise ValueError("missing secured credit state")
        credit=ame.Pool.model_validate(rows[0].components[ame.STATE].data).credit
        if credit is None:
            raise ValueError("missing secured credit cursor")
        active=credit.draw_period is not None and credit.balance>0 and not credit.property_realized
        if term==collateral.enforcement_term:
            if (not active or credit.missed_periods<loan.enforce_after_misses
                    or credit.balance<collateral.value):
                raise ValueError("property disposition requires actual outstanding default")
        elif active and t.source==disposition.source:
            owned=sum(h.units for h in s.holders if h.holder==disposition.source)
            if owned-t.units<disposition.units:
                raise ValueError("reviewed property units are reserved for active secured obligation")


def _check(world,state,key,term,principal,actor,*,autonomous):
    from app.services.oae2_lifecycle import _player
    from app.services.npl3_life import dead
    from app.services.oae_operations import clock
    e,s=replay(world,state)[key]
    _,_,journals=_read(world,state)
    journal=journals[key]
    t,quote=investment.resolve(world,state,s,journal,term)
    _check_property_security(world,state,key,s,t,term)
    if not _turn_available(state,journals,journal):
        raise ValueError("rights turn or journal unavailable")
    active=_active(journal)
    old=active.get(term,[])
    if any(r.term==term and r.settled for r in journal):
        raise ValueError("reviewed term already completed")
    if set(active)-{term}:
        raise ValueError("another rights term is pending")
    if old and _reset_reason(world,state,s,t,old):
        raise ValueError("pending consent must reset")
    required=_required(s,t)
    if (principal.storage_key not in required or any(r.settled or r.principal==principal for r in old)
        or not actor or autonomous!=(actor!=_player(world))
        or _signer(world,state,s,t,principal)!=actor):
        raise ValueError("current independent rights consent required")
    if autonomous:
        from app.services.ame_market import institution_interest
        social= institution_interest(world,state,actor,key,term) if quote is None else None
        willing=(social>0 and t.npc_values.get(actor,0)+social>0) if social is not None else investment.interest(world,state,s,t,principal,actor,quote)
        if not willing or next(c for c in world.world_bible.characters if c.id==actor).simulation_tier=="background":
            raise ValueError("NPC has no positive reviewed interest")
    if t.operation=="inherit" and not dead(world,state,t.source.id):
        raise ValueError("succession requires actual death")
    if any(r.principal.storage_key not in required or _signer(world,state,s,t,r.principal)!=r.actor for r in old):
        raise ValueError("earlier consent no longer authorized")
    if quote and not investment.eligible(state,s,t):
        raise ValueError("investment budget no longer valid")
    complete=_ready(world,s,t,{r.principal.storage_key for r in old}|{principal.storage_key})
    if not complete and len(journal)>=MAX_SIGNATURES-1:
        raise ValueError("reserve final journal slot for completion or reset")
    updated=_units(s,t)
    entries=replay(world,state)
    entries[key]=(e,updated)
    u._reject_cycles(u._ownership_edges(entries))
    changes=_cash_deltas(s,t)
    # Preflight even on initial signature; never promise unavailable funds.
    from app.services.rule_engine import checked_integer_add
    for (p,k),v in changes.items():
        checked_integer_add(_account(world,k),state.entity_attributes[p][k],v)
    return e,s,t,journal,updated,changes,Signature(term=term,principal=principal,actor=actor,
        turn=state.turn_index,minute=clock(state),settled=complete,quote=quote)


def parse_command(text):
    parts=text.strip().split()
    if len(parts)!=5 or parts[0]!="权益" or parts[1] not in {"同意","撤回"}:
        return None
    kind,sep,ident=parts[4].partition(":")
    if not sep:
        return None
    command=(parts[2],parts[3],EntityRef(kind=kind,id=ident))
    return (*command,"withdrawn") if parts[1]=="撤回" else command


def settle(world,state,actor,command,*,autonomous=False):
    from app.services.oae_operations import append_receipt
    from app.services.rule_engine import checked_integer_add
    if len(command)==4:
        return _reset(world,state,actor,command,autonomous=autonomous)
    key,term,principal=command
    e,s,t,journal,updated,changes,r=_check(world,state,key,term,principal,actor,autonomous=autonomous)
    out=state.model_copy(deep=True)
    if r.settled:
        for (p,k),v in changes.items():
            out.entity_attributes[p][k]=checked_integer_add(_account(world,k),out.entity_attributes[p][k],v)
    out.entity_states=[x for x in out.entity_states if x.ref!=e.ref]+[_row(e,updated if r.settled else s,[*journal,r],_capital(state,key))]
    event=_event(state,e,s,r)
    append_receipt(out,event)
    replay(world,out)
    return out,event


def _reset(world,state,actor,command,*,autonomous):
    from app.services.oae2_lifecycle import _player
    from app.services.oae_operations import clock, append_receipt
    key,term,principal,reason=command
    e,s=replay(world,state)[key]
    _,_,journals=_read(world,state)
    journal=journals[key]
    t,quote=investment.resolve(world,state,s,journal,term)
    old=_active(journal).get(term,[])
    if not old or not _turn_available(state,journals,journal):
        raise ValueError("no resettable pending term")
    if reason=="withdrawn":
        if (autonomous or actor!=_player(world) or principal.storage_key not in _required(s,t)
            or _signer(world,state,s,t,principal)!=actor
            or principal.storage_key not in {r.principal.storage_key for r in old}):
            raise ValueError("withdrawal requires current signing principal")
    else:
        # System expiry/invalidation records the prior signer as evidence,
        # not a new consent or simulated voluntary action by that person.
        if (not autonomous or actor is not None or reason!=_reset_reason(world,state,s,t,old)
            or principal!=old[0].principal):
            raise ValueError("no objective stale or expired consent")
        actor=old[0].actor
    r=Signature(term=term,principal=principal,actor=actor,turn=state.turn_index,
        minute=clock(state),settled=False,reset=reason,quote=quote)
    out=state.model_copy(deep=True)
    out.entity_states=[x for x in out.entity_states if x.ref!=e.ref]+[_row(e,s,[*journal,r],_capital(state,key))]
    event=_event(state,e,s,r)
    append_receipt(out,event)
    replay(world,out)
    return out,event


def autonomous_candidate(world,previous,state):
    from app.services.oae2_lifecycle import _player
    from app.services.oae_operations import clock
    if clock(state)<=clock(previous):
        return None
    entries=replay(world,state)
    if not entries:
        return None
    _,_,journals=_read(world,state)
    for key,(_,s) in sorted(entries.items()):
        if not _turn_available(state,journals,journals[key]):
            continue
        for term,old in _active(journals[key]).items():
            t,_=investment.resolve(world,state,s,journals[key],term)
            reason=_reset_reason(world,state,s,t,old)
            if reason:
                return None,(key,term,old[0].principal,reason)
    keys=sorted(entries)
    offset=state.turn_index%len(keys)
    for key in (keys[offset:]+keys[:offset])[:4]:
        _,s=entries[key]
        for term,(t,quote) in sorted(investment.choices(world,state,s,journals[key]).items()):
            for principal in _required(s,t).values():
                try:
                    actor=_signer(world,state,s,t,principal)
                    if not actor or actor==_player(world):
                        continue
                    result=_check(world,state,key,term,principal,actor,autonomous=True)
                    if any(previous.entity_attributes.get(p,{}).get(k)!=state.entity_attributes.get(p,{}).get(k)
                           for p,k in result[5]):
                        continue
                    return actor,(key,term,principal)
                except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                    continue
    return None


def player_choices(world,state,*,limit=3,pool_id=None):
    from app.services.oae2_lifecycle import _player
    player=_player(world)
    from app.services.urs_governance import player_view
    out=[Choice(id="urs-view",label="权益 查看",intent="organization")] if player_view(world,state) else []
    _,_,journals=_read(world,state)
    for key,(_,s) in replay(world,state).items():
        if pool_id is not None and key!=pool_id:
            continue
        for term in _active(journals[key]):
            t,_=investment.resolve(world,state,s,journals[key],term)
            for principal in _required(s,t).values():
                if (player and _signer(world,state,s,t,principal)==player
                    and principal.storage_key in {r.principal.storage_key for r in _active(journals[key])[term]}):
                    from app.services.oae_operations import digest
                    label=f"权益 撤回 {key} {term} {principal.storage_key}"
                    out.append(Choice(id="urs-"+digest(label)[:32],label=label,intent="organization"))
                    if len(out)>=limit:
                        return out
        probe=state.model_copy(update={"turn_index":state.turn_index+1})
        for term,(t,quote) in investment.choices(world,probe,s,journals[key]).items():
            for principal in _required(s,t).values():
                try:
                    # Next explicit turn has a new accepted revision.
                    probe=state.model_copy(update={"turn_index":state.turn_index+1})
                    _check(world,probe,key,term,principal,player,autonomous=False)
                except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                    continue
                from app.services.oae_operations import digest
                label=f"权益 同意 {key} {term} {principal.storage_key}"
                out.append(Choice(id="urs-"+digest(label)[:32],label=label,intent="organization"))
                if len(out)>=limit:
                    return out
    return out


def restore_replay_event_pressure(before,after,candidate):
    """Removing the new receipt for replay must not mimic an unpruned history.

    Reinsert one genuine evicted prior event in the detached candidate only.
    This is not persisted, and cannot introduce fabricated historical evidence.
    """
    from app.services.state_transition import MAX_WORLD_EVENTS
    if len(after.events)==MAX_WORLD_EVENTS and len(candidate.events)==MAX_WORLD_EVENTS-1:
        retained={e.id for e in after.events}
        evicted=next((e for e in before.events if e.id not in retained),None)
        if evicted is not None:
            candidate.events.insert(0,evicted.model_copy(deep=True))


def validate_continuation(world,before,after):
    from app.services.urs_foundation import validate_continuation as validate_formation
    validate_formation(world,before,after)
    _,_,old=_read(world,before)
    _,_,new=_read(world,after)
    if not set(old)<=set(new):
        raise ValueError("rights pool disappeared")
    additions=[]
    for key,rs in new.items():
        prior=old.get(key,[])
        if key not in old and rs:
            raise ValueError("new formation has unauthorized signatures")
        if rs[:len(prior)]!=prior:
            raise ValueError("rights history cannot be rewritten")
        additions.extend((key,r) for r in rs[len(prior):])
    if not additions:
        replay(world,after)
        return
    if len(additions)!=1 or additions[0][1].turn!=after.turn_index:
        raise ValueError("one rights consent per accepted turn")
    key,r=additions[0]
    # Recompute exact economic effect against authoritative previous balances.
    _,s=replay(world,before)[key]
    t=investment.terms(s,r.quote) if r.quote else s.terms[r.term]
    if r.settled:
        for (p,k),v in _cash_deltas(s,t).items():
            if after.entity_attributes[p][k]!=before.entity_attributes[p][k]+v:
                raise ValueError("rights cash settlement is not conserved")
    candidate=after.model_copy(deep=True)
    candidate.entity_states=[x for x in candidate.entity_states if x.ref.kind!=u.KIND]+[x.model_copy(deep=True) for x in before.entity_states if x.ref.kind==u.KIND]
    candidate.events=[ev for ev in candidate.events if ev.id!=_event_id(key,r)]
    restore_replay_event_pressure(before,after,candidate)
    if r.settled:
        for (p,k),v in _cash_deltas(s,t).items():
            candidate.entity_attributes[p][k]-=v
    from app.services.oae2_lifecycle import _player
    if r.reset:
        system=r.reset!="withdrawn"
        check,event=settle(world,candidate,None if system else r.actor,
            (key,r.term,r.principal,r.reset),autonomous=system)
    else:
        check,event=settle(world,candidate,r.actor,(key,r.term,r.principal),autonomous=r.actor!=_player(world))
    if {x.ref.id:x for x in check.entity_states if x.ref.kind==u.KIND}!={x.ref.id:x for x in after.entity_states if x.ref.kind==u.KIND} or check.entity_attributes!=after.entity_attributes:
        raise ValueError("rights continuation fails replay")
