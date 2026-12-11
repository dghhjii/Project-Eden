"""Read-only UI2 institution workbench. Current contracts remain authoritative."""
from app.domain.entities import EntityRef
from app.services import urs_transactions as tx, urs_investment as investment, urs_rights as rights
from app.services import oae2_membership as social, oae2_authority as authority, oae2_governance as gov
from app.services.oae_organization import policies,organization_roster,permitted
from app.services.oae_operations import clock
from app.services.actor_evidence import actor_known_events,eligible_retained_events

RIGHT_LABELS={"ownership":"所有者权益","revenue":"收益权","vote":"表决权","root_authority":"最高制度权力","use":"使用资格"}
OPERATIONS={"transfer":"转让","grant":"授予","issue":"增发","inherit":"继承","distribute":"收益分配"}
ACTION_LABELS={"diplomacy":"外交","trade":"交易","intelligence":"情报","sabotage":"破坏",
"mobilization":"动员","conflict":"对抗","internal_reform":"内部治理","other":"其他事务"}


def _names(world):
    return {**{"character:"+c.id:c.name for c in world.world_bible.characters},
            **{"faction:"+f.id:f.name for f in world.world_bible.factions}}


def selector(world,state,actor,focus=None):
    """Only known institutions and potential own signing principals in menus.

    Selector visibility never grants authority; exact admission is rechecked.
    """
    if not actor:
        return {"organizations":[],"pools":[],"people":[]}
    names=_names(world)
    known={actor,*[r.character_id for r in state.relationships],
           *[p.character_id for p in state.npc_presence if state.current_location_id and p.location_id==state.current_location_id]}
    for e in actor_known_events(state,actor):
        known.update(e.participant_character_ids)
        known.update(ref.id for ref in [e.actor_ref,*e.target_refs] if ref and ref.kind=="character")
    cfg=policies(world)
    organizations=[{"id":fid,"name":names.get("faction:"+fid,fid)} for fid in sorted(cfg)
                   if social._known_faction(world,state,actor,fid)]
    pools=[]
    # Broad discovery uses only own involvement, not hidden future NPC consent.
    for key,(entity,s) in sorted(rights.current_entries(world,state).items()):
        refs=[h.holder for h in s.holders]+[s.target]
        for term in s.terms.values():
            refs.extend(ref for ref in (term.source,term.recipient) if ref is not None)
        if s.investment_policy:
            refs.extend(s.investment_policy.subscribers)
        if any(ref.kind=="character" and ref.id==actor or ref.kind=="faction"
               and s.representatives.get(ref.id) is not None and (tx.actor_for(world,state,s,ref)==actor or tx.actor_for(world,state,s,ref,action="trade",target=s.target.id)==actor)
               for ref in refs):
            pools.append({"id":key,"name":entity.name})
    people=[{"id":cid,"name":names["character:"+cid]} for cid in sorted(known) if "character:"+cid in names]
    return {"organizations":organizations,"pools":pools,"people":people}


def term_details(world,state,actor,commands):
    """Explain only commands already admitted by the actual rights consumer."""
    if not actor or not commands:
        return []
    current=rights.current_entries(world,state)
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    _,_,journals=tx._read(world,state)
    probe=state.model_copy(update={"turn_index":state.turn_index+1})
    names=_names(world)
    def name(ref):
        return names.get(ref.storage_key,ref.id) if ref else None
    known={e.id for e in actor_known_events(state,actor)}
    result=[]
    for command in commands:
        parsed=tx.parse_command(command)
        if not parsed:
            continue
        key,term,principal=parsed[:3]
        if key not in current:
            continue
        entity,s=current[key]
        journal=journals[key]
        try:
            t,quote=investment.resolve(world,probe,s,journal,term)
            old=tx._active(journal).get(term,[])
            if len(parsed)==3:
                tx._check(world,probe,key,term,principal,actor,autonomous=False)
            elif (not old or not tx._turn_available(probe,journals,journal)
                  or principal.storage_key not in tx._required(s,t)
                  or tx._signer(world,probe,s,t,principal)!=actor
                  or principal.storage_key not in {r.principal.storage_key for r in old}):
                continue
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            continue
        # Signatures of unrelated corporate representatives remain private
        # unless the event is known to this player. Never publish NPC utility.
        seen=[name(x.principal) for x in old if x.actor==actor or tx._event_id(key,x) in known]
        own=[{"attribute":attribute,"delta":delta} for (p,attribute),delta in tx._cash_deltas(s,t).items()
             if p==principal.storage_key]
        result.append({"id":command,"pool":key,"name":entity.name,"term":term,"operation":OPERATIONS[t.operation],
                       "source":name(t.source),"recipient":name(t.recipient),"target":name(s.target),
                       "principal":name(principal),"units":t.units,"cash":t.cash,"own_changes":own,
                       "cash_unit":((package.attributes[s.cash_attribute].unit or "资金单位")
                                    if package and s.cash_attribute in package.attributes else "资金单位"),
                       "known_signatures":seen,"required_count":len(tx._required(s,t)),
                       "deadline_minute":old[0].minute+tx.CONSENT_TTL_MINUTES if old else None,
                       "approval":"章程表决及必要独立同意" if s.financial_approval=="charter" and t.operation in {"issue","distribute"} else "所有必要权利人独立同意",
                       "quote_period":quote.period if quote else None,"withdraw":len(parsed)==4,
                       "command":command})
    return result


def network(world,state,owner,all_information):
    """Actual current ties. Hidden mode includes only own/authorized/evidenced edges."""
    names=_names(world)
    cfg=policies(world)
    known_events={e.id:e for e in (eligible_retained_events(state) if all_information else actor_known_events(state,owner))}
    known_people={owner,*[r.character_id for r in state.relationships],
                  *[p.character_id for p in state.npc_presence if state.current_location_id and p.location_id==state.current_location_id]}
    for e in known_events.values():
        known_people.update(e.participant_character_ids)
        known_people.update(r.id for r in [e.actor_ref,*e.target_refs] if r and r.kind=="character")
    visible_fids={fid for fid in cfg if all_information or owner and owner in organization_roster(world,state,fid)[0]}
    nodes={}
    edges=[]
    seen=set()
    def add(a,b,kind,label):
        if a not in names or b not in names or (a,b,kind,label) in seen:
            return
        seen.add((a,b,kind,label))
        for key in (a,b):
            nodes[key]={"id":key,"name":names[key],"kind":key.split(":",1)[0]}
        edges.append({"source":a,"target":b,"kind":kind,"label":label})
    for fid,p in sorted(cfg.items()):
        members,offices=organization_roster(world,state,fid)
        managed=bool(owner and owner in members and permitted(world,state,fid,owner,"internal_reform"))
        key="faction:"+fid
        if fid in visible_fids:
            for cid in sorted(members):
                if not (all_information or cid==owner or managed and cid in known_people):
                    continue
                office=p.offices.get(offices.get(cid))
                add("character:"+cid,key,"office",office.title if office else "成员")
                if office and office.reports_to:
                    for other,oid in sorted(offices.items()):
                        if oid==office.reports_to and (all_information or other in known_people and (managed or cid==owner)):
                            add("character:"+cid,"character:"+other,"report","制度汇报")
            if p.parent_id and (all_information or p.parent_id in visible_fids):
                add(key,"faction:"+p.parent_id,"hierarchy","上级组织")
        for cid in social.active_support(world,state,fid,viewer=None if all_information else owner):
            add("character:"+cid,key,"support","有效支持")
    for a,b in social.active_alliances(world,state,viewer=None if all_information else owner):
        add("faction:"+a,"faction:"+b,"alliance","有效联盟")
    for key,g in authority.active_grants(world,state,cfg).items() if any(p.institution for p in cfg.values()) else ():
        if all_information or owner in {g.issuer,g.recipient} or key in known_events:
            add("character:"+g.issuer,"character:"+g.recipient,"grant",
                names.get("faction:"+g.faction,g.faction)+" · "+("委托" if g.kind=="delegate" else "审批")+" · "+ACTION_LABELS.get(g.action,g.action))
    for _,(entity,s) in sorted(rights.current_entries(world,state).items()):
        for h in s.holders:
            if all_information or h.holder.kind=="character" and h.holder.id==owner:
                label="、".join(RIGHT_LABELS[x] for x in s.rights)
                if s.mode=="share":
                    label+=f" {h.units}/{s.issued_units}"
                add(h.holder.storage_key,s.target.storage_key,"rights",entity.name+" · "+label)
    # No quadratic graph render: bounded edge page in UI over actual edges.
    return {"nodes":list(nodes.values()),"edges":edges}
