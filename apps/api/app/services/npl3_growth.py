"""Same-turn positive growth feedback from independently accepted local effects.

No total-balance polling, synthetic progression, persistent second ledger, or
feedback recursion. All sources are internal typed acceptance receipts.
"""
from dataclasses import dataclass
from app.domain.entities import EntityRef


@dataclass(frozen=True)
class GrowthReceipt:
    event_id: str
    actor_key: str
    event_json: str
    attribute_deltas: tuple[tuple[str,int],...]


@dataclass(frozen=True)
class FeedbackReceipt:
    owner: str
    sources: tuple[str,...]
    deltas: tuple[tuple[tuple[str,str],int],...]


def capture_growth(before,after,event,actor_key):
    if (not actor_key.startswith("character:") or event.turn_index!=after.turn_index
            or event.id in {e.id for e in before.events}
            or sum(e==event for e in after.events)!=1):
        return ()
    actor=actor_key.split(":",1)[1]
    if actor not in event.known_by_character_ids:
        return ()
    ref=EntityRef(kind="character",id=actor)
    if not (event.event_type=="rule_action" and event.actor_ref==ref or
            event.event_type=="story_event" and event.actor_ref is not None
            and event.actor_ref.kind=="custom_mechanism" and event.target_refs[:1]==[ref]):
        return ()
    old=before.entity_attributes.get(actor_key,{})
    new=after.entity_attributes.get(actor_key,{})
    changes=tuple((key,value-old[key]) for key,value in sorted(new.items())
                  if type(value) is int and type(old.get(key)) is int and value>old[key])
    return (GrowthReceipt(event.id,actor_key,event.model_dump_json(),changes),) if changes else ()


def feedback_receipt(world,previous,state,owner,spec,receipts):
    from app.services.state_transition import RuleActionAcceptance
    from app.services.npl3_lineage import descendant_permissions
    def requested(expr):
        if expr.op=="descendant_delta":
            yield (expr.selector.kind,expr.key)
        for arg in expr.args:
            yield from requested(arg)
    reads=set(requested(spec.amount))
    if not reads:
        return None
    # A newly recognized edge cannot retroactively reward earlier growth in the turn.
    grants={scope:descendant_permissions(world,owner,depth=1 if scope=="children" else 4,state=previous)
            for scope,_ in reads}
    old={ev.id for ev in previous.events}
    events={ev.id:ev for ev in state.events if ev.id not in old and ev.turn_index==state.turn_index}
    accepted={}
    for receipt in receipts:
        if not isinstance(receipt,(GrowthReceipt,RuleActionAcceptance)) or not receipt.actor_key.startswith("character:"):
            continue
        ev=events.get(receipt.event_id)
        actor=receipt.actor_key.split(":",1)[1]
        if (ev is None or ev.model_dump_json()!=receipt.event_json
                or actor==owner or actor not in ev.known_by_character_ids):
            continue
        ref=EntityRef(kind="character",id=actor)
        if not (ev.event_type=="rule_action" and ev.actor_ref==ref or
                isinstance(receipt,GrowthReceipt) and ev.event_type=="story_event"
                and ev.actor_ref is not None and ev.actor_ref.kind=="custom_mechanism"
                and ev.target_refs[:1]==[ref]):
            continue
        prior=accepted.get(ev.id)
        if prior is not None and prior!=receipt:
            raise ValueError("conflicting accepted growth receipt")
        accepted[ev.id]=receipt
    totals={key:0 for key in reads}
    used=set()
    for eid,receipt in sorted(accepted.items()):
        actor=receipt.actor_key.split(":",1)[1]
        actual=dict(receipt.attribute_deltas)
        for scope,key in reads:
            delta=actual.get(key,0)
            if key in grants[scope].get(actor,set()) and type(delta) is int and delta>0:
                totals[(scope,key)]+=delta
                used.add(eid)
    if not used:
        return None
    if len(used)>8:
        raise ValueError("feedback source capacity")
    return FeedbackReceipt(owner,tuple(sorted(used)),tuple(sorted(totals.items())))
