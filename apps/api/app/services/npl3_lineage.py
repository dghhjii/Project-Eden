"""Reviewed factual parent/child edges in the existing entity catalog.

No parsing relationship prose, invented children, or implicit private reads.
Every edge is authored and audited; ancestry queries have bounded depth and
deduplicate identities. Dynamic births/parentage consumers are separate.
"""
from pydantic import Field, StrictBool, StrictStr, StrictInt
from app.domain.entities import DomainModel, EntityState, ComponentInstance
from app.services.world_profile import resolve_world_profile

KIND = "kinship"
CONFIG = "eden_npl3_parent_child"
MAX_EDGES = 64
STATE = "eden_npl3_parent_child_state"


class ParentChild(DomainModel):
    parent_id: StrictStr = Field(min_length=1, max_length=64)
    child_id: StrictStr = Field(min_length=1, max_length=64)
    visible_to_ancestors: StrictBool = False
    recognition_event_id: StrictStr | None = Field(default=None,min_length=1,max_length=96)
    ancestor_read_attributes: list[StrictStr] = Field(default_factory=list, max_length=8)


def reviewed_edges(world):
    entities = [e for e in world.world_bible.entities
                if e.ref.kind == KIND or CONFIG in e.components]
    if not entities:
        return ()
    if len(entities) > MAX_EDGES:
        raise ValueError("kinship edge capacity")
    actors = [c.id for c in world.world_bible.characters]
    package = resolve_world_profile(world.world_bible).rule_package
    edges = {}
    children = {}
    for entity in entities:
        if (entity.ref.kind != KIND or set(entity.components) != {CONFIG}
                or entity.components[CONFIG].schema_version != 1 or entity.attribute_schema
                or entity.provenance.source_kind != "creative_addition"
                or not entity.provenance.note.strip()):
            raise ValueError("kinship requires reviewed factual edge")
        edge = ParentChild.model_validate(entity.components[CONFIG].data)
        pair = (edge.parent_id, edge.child_id)
        if (pair in edges or pair[0] == pair[1] or any(actors.count(i) != 1 for i in pair)
                or len(set(edge.ancestor_read_attributes)) != len(edge.ancestor_read_attributes)
                or any(package is None or key not in package.attributes or package.attributes[key].kind != "integer"
                       for key in edge.ancestor_read_attributes)):
            raise ValueError("invalid kinship identity or read grant")
        edges[pair] = edge
        children.setdefault(edge.parent_id, []).append(edge.child_id)

    # Detect cycles over the complete reviewed graph, including edges that
    # are not visible to a specific mechanism holder.
    pending = set(actors)
    while pending:
        leaves = {node for node in pending if not (set(children.get(node, ())) & pending)}
        if not leaves:
            raise ValueError("cyclic reviewed kinship")
        pending -= leaves
    return tuple(edges[key] for key in sorted(edges))


def descendant_permissions(world, owner, *, depth, state=None):
    if depth not in (1, 4):
        raise ValueError("unsupported ancestry depth")
    edges = active_edges(world,state)
    by_parent = {}
    for edge in edges:
        by_parent.setdefault(edge.parent_id, []).append(edge)
    frontier = [(owner, None)]
    result = {}
    # A grant for a distant descendant requires an unbroken reviewed path.
    # Multiple valid paths may confer different explicit permissions; count
    # each descendant only once and union their independently valid grants.
    # Merge equivalent frontier states to avoid exponential path enumeration.
    for level in range(depth):
        next_frontier = {}
        for parent, inherited in frontier:
            for edge in by_parent.get(parent, ()):
                if level and not edge.visible_to_ancestors:
                    continue
                grant = set(edge.ancestor_read_attributes)
                if inherited is not None:
                    grant &= inherited
                result.setdefault(edge.child_id, set()).update(grant)
                next_frontier.setdefault(edge.child_id, set()).update(grant)
        frontier = list(next_frontier.items())
        if not frontier:
            break
    return result


class Recognition(DomainModel):
    fingerprint: StrictStr=Field(pattern=r"^[0-9a-f]{64}$")
    accepted_turn: StrictInt=Field(ge=1)
    source_event_id: StrictStr=Field(min_length=1,max_length=96)
    receipt_id: StrictStr=Field(pattern=r"^npl3-[0-9a-f]{48}$")


def _pending(world):
    from app.services.npl3_mechanism import digest
    reviewed_edges(world)
    result={}
    for entity in world.world_bible.entities:
        if entity.ref.kind!=KIND:
            continue
        spec=ParentChild.model_validate(entity.components[CONFIG].data)
        if spec.recognition_event_id is not None:
            if len(entity.ref.id)>64 or entity.ref.id in result:
                raise ValueError("invalid recognition identity")
            result[entity.ref.id]=(entity,spec,digest(entity.model_dump(mode="json")))
    return result


def _record(state,entry):
    if state is None:
        return None
    entity,spec,fp=entry
    rows=[r for r in state.entity_states if r.ref==entity.ref]
    if not rows:
        return None
    if (len(rows)!=1 or rows[0].attributes or rows[0].location_ref is not None
            or set(rows[0].components)!={STATE} or rows[0].components[STATE].schema_version!=1):
        raise ValueError("invalid recognition record")
    record=Recognition.model_validate(rows[0].components[STATE].data)
    if (record.fingerprint!=fp or record.accepted_turn>state.turn_index
            or record.source_event_id!=spec.recognition_event_id):
        raise ValueError("recognition binding changed")
    return record


def active_edges(world,state):
    pending=_pending(world)
    accepted={(spec.parent_id,spec.child_id) for entry in pending.values()
              for spec in [entry[1]] if _record(state,entry) is not None}
    from app.services.npl3_spawn import lineage_edges
    return tuple(edge for edge in reviewed_edges(world) if edge.recognition_event_id is None
                 or (edge.parent_id,edge.child_id) in accepted)+lineage_edges(world,state)


def validate_snapshot(world,state):
    pending=_pending(world)
    refs={entry[0].ref.storage_key:entry for entry in pending.values()}
    for row in state.entity_states:
        if row.ref.kind!=KIND and STATE not in row.components:
            continue
        entry=refs.get(row.ref.storage_key)
        if entry is None:
            raise ValueError("unbound recognition state")
        record=_record(state,entry)
        _,spec,_=entry
        source=[ev for ev in state.events if ev.id==record.source_event_id]
        if source:
            if (len(source)!=1 or source[0].turn_index>=record.accepted_turn
                    or spec.parent_id not in source[0].known_by_character_ids):
                raise ValueError("recognition source mismatch")
        elif len(state.events)<200:
            raise ValueError("recognition source missing")
        receipts=[ev for ev in state.events if ev.id==record.receipt_id]
        if not receipts and len(state.events)==200 and record.accepted_turn<state.turn_index:
            continue
        if (len(receipts)!=1 or receipts[0].turn_index!=record.accepted_turn
                or receipts[0].actor_ref is None or receipts[0].actor_ref.kind!="custom_mechanism"
                or receipts[0].source_action_id!=record.receipt_id
                or receipts[0].known_by_character_ids!=[spec.parent_id]):
            raise ValueError("recognition receipt mismatch")


def validate_step(world,mechanism,step):
    entry=_pending(world).get(step.template_id)
    if (entry is None or mechanism.owner_id!=entry[1].parent_id
            or mechanism.trigger.kind!="manual"
            or set(step.model_dump(exclude_none=True))!={"kind","template_id","minimum_level"}):
        raise ValueError("recognition requires reviewed parentage and manual owner binding")


def recognize(world,baseline,state,owner,step,identity):
    from app.services.actor_evidence import actor_known_events
    entry=_pending(world)[step.template_id]
    entity,spec,fp=entry
    if owner!=spec.parent_id or _record(state,entry) is not None:
        raise ValueError("recognition already active or wrong parent")
    event=next(ev for ev in actor_known_events(baseline,owner)
               if ev.id==spec.recognition_event_id and ev.turn_index<state.turn_index)
    if not any(ev.id==event.id for ev in state.events):
        raise ValueError("recognition source not retained")
    record=Recognition(fingerprint=fp,accepted_turn=state.turn_index,
                       source_event_id=event.id,receipt_id=identity)
    state.entity_states.append(EntityState(ref=entity.ref,components={
        STATE:ComponentInstance(type_id=STATE,data=record.model_dump(mode="json"))}))
    child=next(actor for actor in world.world_bible.characters if actor.id==spec.child_id)
    return "确认已审核亲属关系："+child.name
