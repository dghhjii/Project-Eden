"""Explicit world-reviewed fictional mind-reading grants.

No invented thoughts or neutral-default psychology ratings presented as
facts. Read only the authorized field of one actual co-present actor.
The existing NPL3 receipt remains private to the mechanism owner.
"""
from typing import Literal
from pydantic import Field,StrictStr
from app.domain.entities import DomainModel

KIND="insight_grant"
CONFIG="eden_npl3_insight_grant"


class Grant(DomainModel):
    owner_id: StrictStr=Field(min_length=1,max_length=64)
    target_id: StrictStr=Field(min_length=1,max_length=64)
    field: Literal["motivation","secret","psychology","active_goal","known_event","recollection"]
    fact_id: StrictStr|None=Field(default=None,min_length=1,max_length=96)


def grants(world):
    from app.services.npl3_mechanism import player
    entries=[e for e in world.world_bible.entities if e.ref.kind==KIND or CONFIG in e.components]
    if len(entries)>32:
        raise ValueError("insight grant capacity")
    result={}
    actors={c.id:c for c in world.world_bible.characters}
    for entity in entries:
        if (entity.ref.kind!=KIND or set(entity.components)!={CONFIG}
                or entity.components[CONFIG].schema_version!=1 or entity.attribute_schema
                or entity.provenance.source_kind!="creative_addition" or not entity.provenance.note.strip()
                or entity.ref.id in result or len(entity.ref.id)>64):
            raise ValueError("insight requires reviewed grant")
        spec=Grant.model_validate(entity.components[CONFIG].data)
        if (spec.owner_id!=player(world) or spec.target_id==spec.owner_id or spec.target_id not in actors
                or (spec.field in {"active_goal","known_event","recollection"})!=(spec.fact_id is not None)):
            raise ValueError("invalid insight binding")
        if spec.field=="active_goal" and sum(g.id==spec.fact_id for g in actors[spec.target_id].goals)!=1:
            raise ValueError("unknown reviewed goal")
        result[entity.ref.id]=spec
    return result


def validate_step(world,mechanism,step):
    spec=grants(world).get(step.template_id)
    if (spec is None or mechanism.owner_id!=spec.owner_id or mechanism.trigger.kind!="manual"
            or set(step.model_dump(exclude_none=True))!={"kind","template_id","minimum_level"}):
        raise ValueError("insight requires exact reviewed manual grant")


def inspect(world,state,owner,step):
    from app.services.npl3_mechanism import select_refs,ScopeSelector
    from app.services.actor_evidence import actor_known_events,eligible_recollections
    spec=grants(world)[step.template_id]
    if (owner!=spec.owner_id or not any(ref.kind=="character" and ref.id==spec.target_id
            for ref in select_refs(world,state,owner,ScopeSelector(kind="co_present")))):
        raise ValueError("insight requires actual co-presence")
    actor=next(c for c in world.world_bible.characters if c.id==spec.target_id)
    if spec.field=="motivation":
        detail=actor.motivation.strip()
        label="既定动机"
    elif spec.field=="secret":
        detail=actor.secret.strip()
        label="既定秘密"
    elif spec.field=="psychology":
        profile=actor.psychology
        if profile is None or not (profile.facets or profile.values):
            raise ValueError("no authored psychological data")
        # Only actual authored dimensions, never .facet()/.value() defaults.
        detail="、".join(f"{group}.{key}={value}" for group,values in
            (("特质",profile.facets),("价值",profile.values)) for key,value in sorted(values.items()))
        label="既定心理倾向（非实时思想）"
    elif spec.field=="active_goal":
        goal=next(g for g in actor.goals if g.id==spec.fact_id)
        row=next(r for r in state.npc_goals if r.character_id==actor.id
                 and r.goal_id==goal.id and r.status=="active")
        detail=f"{goal.title}，进度{row.progress}%"
        label="真实活跃目标"
    elif spec.field=="known_event":
        ev=next(e for e in actor_known_events(state,actor.id) if e.id==spec.fact_id)
        detail=ev.summary
        label="其已知事件"
    else:
        memory=next(m for m in eligible_recollections(state,{actor.id}) if m.id==spec.fact_id)
        detail=memory.content
        label="其主观回忆（非已证实事实）"
    if not detail:
        raise ValueError("no existing insight content")
    return f"洞察{actor.name}｜{label}：{detail}"[:400]
