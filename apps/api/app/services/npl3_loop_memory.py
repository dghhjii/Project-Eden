"""Private previous-timeline recollections, separate from current causal facts.

Only the saved rewind transaction may mint the archive. Normal turns preserve
it exactly. The existing entity-state component avoids a new schema or engine.
"""
from pydantic import Field,StrictInt,StrictStr
from app.domain.entities import ComponentInstance,DomainModel,EntityRef,EntityState

ARCHIVE="eden_npl3_loop_memory"
MAX_PER_NPC=32


class Recollection(DomainModel):
    loop: StrictInt=Field(ge=1,le=8)
    source_event_id: StrictStr=Field(min_length=1,max_length=96)
    previous_turn: StrictInt=Field(ge=1)
    previous_time: StrictStr=Field(max_length=120)
    content: StrictStr=Field(min_length=1,max_length=500)
    importance: StrictInt=Field(ge=1,le=5)


class Archive(DomainModel):
    policy_id: StrictStr=Field(min_length=1,max_length=64)
    completed_loops: StrictInt=Field(ge=1,le=8)
    by_owner: dict[StrictStr,list[Recollection]]=Field(max_length=8)


def _rows(state):
    return [r for r in state.entity_states if ARCHIVE in r.components]


def _read(row):
    if (row.ref.kind!="rewind_policy" or row.attributes or row.location_ref is not None
            or set(row.components)!={ARCHIVE} or row.components[ARCHIVE].schema_version!=1):
        raise ValueError("invalid private loop memory component")
    return Archive.model_validate(row.components[ARCHIVE].data)


def validate_snapshot(world,state):
    rows=_rows(state)
    if not rows:
        return
    from app.repositories.npl3_checkpoints import policies
    configured=policies(world)
    if len(rows)!=1:
        raise ValueError("multiple private loop memory archives")
    row=rows[0]
    archive=_read(row)
    policy=configured.get(row.ref.id)
    if (policy is None or policy.reset_trigger is None or archive.policy_id!=row.ref.id
            or archive.completed_loops>policy.max_restores
            or set(archive.by_owner)!=set(policy.memory_keepers)):
        raise ValueError("unreviewed loop memory ownership")
    for entries in archive.by_owner.values():
        keys=[(r.loop,r.source_event_id) for r in entries]
        if (len(entries)>MAX_PER_NPC or len(keys)!=len(set(keys))
                or any(r.loop>archive.completed_loops for r in entries)):
            raise ValueError("invalid retained previous timeline memory")


def validate_continuation(before,after):
    if _rows(before)!=_rows(after):
        raise ValueError("normal turn cannot write previous-timeline memory")


def private_recollections(state,actor_id,limit=6):
    """Only owner-specific subjective context, never event ids for action evidence."""
    if not actor_id:
        return []
    rows=_rows(state)
    if len(rows)!=1:
        return []
    archive=_read(rows[0])
    return [{"timeline":r.loop,"previous_time":r.previous_time,
             "content":r.content[:240],"importance":r.importance,
             "content_kind":"previous_timeline_recollection","current_fact":False}
            for r in archive.by_owner.get(actor_id,[])[:limit]]


def inherit(world,abandoned,opening,key,policy,loop):
    from app.services.actor_evidence import actor_known_events,eligible_recollections
    validate_snapshot(world,abandoned)
    rows=_rows(abandoned)
    old=_read(rows[0]) if rows else None
    if (old is None and loop!=1 or old is not None and
            (old.policy_id!=key or old.completed_loops!=loop-1)):
        raise ValueError("loop archive sequence mismatch")
    by_owner={}
    for actor in policy.memory_keepers:
        # Only actually accepted known events and eligible owner recollections.
        # Old source IDs remain provenance, not current causal event references.
        subjective={}
        for item in eligible_recollections(abandoned,{actor}):
            subjective.setdefault(item.source_event_id,item.content)
        new=[]
        for event in actor_known_events(abandoned,actor):
            if event.turn_index<=opening.turn_index:
                continue
            content=subjective.get(event.id) or event.summary
            if content.strip():
                new.append(Recollection(loop=loop,source_event_id=event.id,
                    previous_turn=event.turn_index,previous_time=event.world_time,
                    content=content[:500],importance=event.importance))
        entries=[*(old.by_owner.get(actor,[]) if old else []),*new]
        # Prefer meaningful memories, then recent loops/time, with stable ties.
        entries.sort(key=lambda r:(-r.importance,-r.loop,-r.previous_turn,r.source_event_id))
        by_owner[actor]=entries[:MAX_PER_NPC]
    archive=Archive(policy_id=key,completed_loops=loop,by_owner=by_owner)
    restored=opening.model_copy(deep=True)
    restored.entity_states.append(EntityState(ref=EntityRef(kind="rewind_policy",id=key),
        components={ARCHIVE:ComponentInstance(type_id=ARCHIVE,data=archive.model_dump(mode="json"))}))
    validate_snapshot(world,restored)
    return restored
