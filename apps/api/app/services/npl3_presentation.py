"""G10 presentation and narrowly scoped disclosure of accepted mechanism facts.

The existing private receipt stays intact, including its effect details.
Opt-in disclosure is a distinct actual event with a generic, non-secret
summary. It gives only living, co-present characters knowledge of execution.
"""
from typing import Literal
import re
from pydantic import Field,StrictStr
from app.domain.entities import DomainModel,EntityRef
from app.schemas import WorldEventRecord

PUBLIC_PREFIX="npl3-public-"


class Presentation(DomainModel):
    name: StrictStr|None=Field(default=None,min_length=1,max_length=40)
    style: Literal["system","narrative","persona"]="system"
    tone: Literal["neutral","warm","formal"]="neutral"
    visibility: Literal["private","co_present","selected"]="private"
    recipients: list[StrictStr]=Field(default_factory=list,max_length=8)


def validate_spec(world,spec):
    p=spec.presentation
    if p is None:
        return
    from app.services.npl3_mechanism import player
    if (p.name is not None and (p.name!=p.name.strip() or any(ord(c)<32 or ord(c)==127 for c in p.name))
            or len(set(p.recipients))!=len(p.recipients)
            or (p.visibility=="selected")!=bool(p.recipients)
            or any(ident==spec.owner_id or not 1<=len(ident)<=64 or
                sum(c.id==ident for c in world.world_bible.characters)!=1 for ident in p.recipients)
            or p.visibility!="private" and (spec.owner_id!=player(world) or spec.transferable)):
        raise ValueError("invalid reviewed mechanism presentation or disclosure scope")


def name(entity,spec):
    return spec.presentation.name if spec.presentation and spec.presentation.name else entity.name


def render(entity,spec,summary):
    p=spec.presentation
    label=name(entity,spec)
    if p is None:
        return f"{label}：{summary}"[:500]
    if p.style=="narrative":
        return f"{label}的机制效果已结算：{summary}"[:500]
    if p.style=="persona":
        prefix={"neutral":"已结算。","warm":"本次已经结算。","formal":"结算记录如下。"}[p.tone]
        return f"{label}：「{prefix}{summary}」"[:500]
    return f"【{label}】{summary}"[:500]


def disclosed_ids(world,state,spec,owner):
    p=spec.presentation
    if p is None or p.visibility=="private" or not state.current_location_id:
        return []
    from app.services.npl3_life import dead
    # No global omniscience: even public announcements are limited to actual
    # living witnesses in the player's current scene.
    visible={row.character_id for row in state.npc_presence
             if row.location_id==state.current_location_id and row.character_id!=owner
             and not dead(world,state,row.character_id)}
    if p.visibility=="selected":
        visible.intersection_update(p.recipients)
    return sorted(visible)


def append_disclosure(world,state,entity,spec,owner,source):
    recipients=disclosed_ids(world,state,spec,owner)
    if not recipients:
        return None
    from app.services.oae_operations import append_receipt
    ident=PUBLIC_PREFIX+source.id.removeprefix("npl3-")
    if any(event.id==ident for event in state.events):
        raise ValueError("duplicate mechanism disclosure")
    # Never repeat the private summary: it may describe private insight,
    # account values, forecasts, personal assets or family information.
    event=WorldEventRecord(id=ident,turn_index=state.turn_index,event_type="story_event",
        summary=f"{world.protagonist_name}公开告知在场指定知情者：其自定义机制「{name(entity,spec)}」已完成一次结算。",
        actor_ref=entity.ref,target_refs=[EntityRef(kind="character",id=owner)],
        participant_character_ids=[owner,*recipients],known_by_character_ids=[owner,*recipients],
        location_id=state.current_location_id,source_action_id=ident,
        caused_by_event_ids=[source.id],day_index=state.day_index,
        minute_of_day=state.minute_of_day,world_time=state.world_time,importance=2)
    append_receipt(state,event)
    return event


def validate_snapshot(world,state,configs):
    """Verify durable disclosure shape and retained causal source.

    Earlier decisions are historical facts; changing today's presentation
    cannot erase a prior witness or retroactively disclose a private receipt.
    """
    actors={c.id for c in world.world_bible.characters}
    from app.services.npl3_mechanism import player
    owner=player(world)
    by_id={e.id:e for e in state.events}
    for event in state.events:
        if not event.id.startswith(PUBLIC_PREFIX):
            continue
        source_id="npl3-"+event.id.removeprefix(PUBLIC_PREFIX)
        source=by_id.get(source_id)
        known=event.known_by_character_ids
        if (not re.fullmatch(r"npl3-[0-9a-f]{48}",source_id)
                or event.source_action_id!=event.id or event.event_type!="story_event"
                or event.actor_ref is None or event.actor_ref.kind!="custom_mechanism"
                or event.actor_ref.id not in configs or event.location_id is None
                or not 2<=len(known)<=len(actors) or known[0]!=owner
                or known[1:]!=sorted(set(known[1:])) or owner in known[1:]
                or not set(known)<=actors or event.participant_character_ids!=known
                or event.target_refs!=[EntityRef(kind="character",id=owner)]
                or event.inventory_effects or event.flag_effects
                or not event.summary.startswith(f"{world.protagonist_name}公开告知在场指定知情者：其自定义机制「")
                or not event.summary.endswith("」已完成一次结算。")):
            raise ValueError("invalid mechanism disclosure")
        if source is None:
            if len(state.events)<200 or event.turn_index>=state.turn_index or event.caused_by_event_ids:
                raise ValueError("missing accepted mechanism disclosure source")
        elif (source.actor_ref!=event.actor_ref or source.source_action_id!=source.id
              or source.known_by_character_ids!=[owner] or source.turn_index!=event.turn_index
              or (source.day_index,source.minute_of_day)!=(event.day_index,event.minute_of_day)
              or event.caused_by_event_ids!=[source.id]):
            raise ValueError("invalid mechanism disclosure source")
