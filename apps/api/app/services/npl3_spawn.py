"""Reviewed runtime native entity activation with one durable source of truth.

WorldBible remains immutable. A small extension record authorizes detached
native profile projection into existing F2/F3/F6/OAE consumers. Every
template has bounded, deterministically derived reviewed instance identities.
"""
import re
from pydantic import Field,StrictInt,StrictStr
from app.domain.entities import DomainModel,EntityRef,EntityState,ComponentInstance
from app.schemas import CharacterProfile,WorldFaction,WorldLocation,NPCGoalRecord,FactionStateRecord,WorldEventRecord,WorldTaskRecord
from app.services.oae_organization import CONFIG as OAE,OrganizationPolicy

KIND="spawn_template"
CONFIG="eden_npl3_spawn_template"
STATE="eden_npl3_spawn_state"
PENDING="eden_npl3_spawn_pending"
CANCELLED="eden_npl3_spawn_cancelled"
PREFIX="npl3spawn-"
SLOT_PREFIX="npl3slot-"


class Parent(DomainModel):
    parent_id: StrictStr=Field(min_length=1,max_length=64)
    child_id: StrictStr=Field(min_length=1,max_length=64)
    read_attributes: list[StrictStr]=Field(default_factory=list,max_length=8)


class InitialTask(DomainModel):
    actor_id: StrictStr=Field(min_length=1,max_length=64)
    goal_id: StrictStr=Field(min_length=1,max_length=64)
    title: StrictStr=Field(min_length=1,max_length=100)
    location_id: StrictStr=Field(min_length=1,max_length=64)


class Template(DomainModel):
    owner_id: StrictStr=Field(min_length=1,max_length=64)
    repeat_limit: StrictInt=Field(default=1,ge=1,le=8)
    gestation_minutes: StrictInt=Field(default=0,ge=0,le=5256000)
    characters: list[CharacterProfile]=Field(default_factory=list,max_length=8)
    faction: WorldFaction|None=None
    organization: OrganizationPolicy|None=None
    location: WorldLocation|None=None
    parents: list[Parent]=Field(default_factory=list,max_length=16)
    tasks: list[InitialTask]=Field(default_factory=list,max_length=8)


class Activation(DomainModel):
    fingerprint: StrictStr=Field(pattern=r"^[0-9a-f]{64}$")
    turn: StrictInt=Field(ge=1)
    activated_minute: StrictInt|None=Field(default=None,ge=0)
    receipt: StrictStr=Field(pattern=r"^npl3-[0-9a-f]{48}$")
    event_id: StrictStr=Field(pattern=r"^npl3-spawn-[0-9a-f]{40}$")
    source_event_id: StrictStr|None=Field(default=None,min_length=1,max_length=96)
    source_rule_id: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    source_action_id: StrictStr|None=Field(default=None,min_length=1,max_length=96)
    source_mechanism_id: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    source_parent_ids: list[StrictStr]=Field(default_factory=list,max_length=2)
    conceived_turn: StrictInt|None=Field(default=None,ge=1)
    conceived_minute: StrictInt|None=Field(default=None,ge=0)


def _native(world):
    b=world.world_bible
    return {"characters":b.characters,"factions":b.factions,"locations":b.locations}


def _profiles(spec):
    return {"characters":spec.characters,"factions":[spec.faction] if spec.faction else [],
            "locations":[spec.location] if spec.location else []}


def _slot_id(root,index):
    from app.services.npl3_mechanism import digest
    return SLOT_PREFIX+digest([root,index])[:40]


def _clone_template(entity,spec,index):
    """Instantiate a reviewed batch; rebind only explicit native references."""
    from app.services.npl3_mechanism import digest
    def new_id(kind,old):
        return PREFIX+digest([entity.ref.id,index,kind,old])[:40]
    actors={c.id:new_id("character",c.id) for c in spec.characters}
    factions={spec.faction.id:new_id("faction",spec.faction.id)} if spec.faction else {}
    locations={spec.location.id:new_id("location",spec.location.id)} if spec.location else {}
    names={c.name:f"{c.name}（{index}）" for c in spec.characters}
    children=[c.model_copy(deep=True,update={
        "id":actors[c.id],"name":names[c.name],
        "faction_ids":[factions.get(v,v) for v in c.faction_ids],
        "daily_schedule":[item.model_copy(update={"location_id":locations.get(item.location_id,item.location_id)})
                          for item in c.daily_schedule]}) for c in spec.characters]
    faction=spec.faction.model_copy(deep=True,update={
        "id":factions[spec.faction.id],"name":f"{spec.faction.name}（{index}）",
        "leader":actors.get(spec.faction.leader,names.get(spec.faction.leader,spec.faction.leader))}) if spec.faction else None
    location=spec.location.model_copy(deep=True,update={
        "id":locations[spec.location.id],"name":f"{spec.location.name}（{index}）"}) if spec.location else None
    organization=None
    if spec.organization:
        policy=spec.organization
        shift=policy.operating_shift
        organization=policy.model_copy(deep=True,update={
            "assignments":{actors.get(key,key):value for key,value in policy.assignments.items()},
            "parent_id":factions.get(policy.parent_id,policy.parent_id),
            "operating_shift":shift.model_copy(update={"location_id":locations.get(shift.location_id,shift.location_id)}) if shift else None})
    clone=spec.model_copy(deep=True,update={
        "repeat_limit":1,"characters":children,"faction":faction,"location":location,
        "organization":organization,
        "parents":[p.model_copy(update={"child_id":actors[p.child_id]}) for p in spec.parents],
        "tasks":[t.model_copy(update={"actor_id":actors[t.actor_id],
                    "location_id":locations.get(t.location_id,t.location_id)}) for t in spec.tasks]})
    payload=clone.model_dump(mode="json")
    # Preserve previously derived fingerprints for non-gestating templates.
    if not spec.gestation_minutes:
        payload.pop("gestation_minutes")
    return entity.model_copy(deep=True,update={
        "ref":EntityRef(kind=KIND,id=_slot_id(entity.ref.id,index)),
        "components":{CONFIG:ComponentInstance(type_id=CONFIG,data=payload)}})


def _expanded_rows(world):
    roots=[e for e in world.world_bible.entities if e.ref.kind==KIND or CONFIG in e.components]
    if len(roots)>16 or any(e.ref.id.startswith(SLOT_PREFIX) for e in roots):
        raise ValueError("runtime template capacity or reserved identity")
    rows=[]
    for entity in roots:
        rows.append(entity)
        if CONFIG not in entity.components:
            continue
        spec=Template.model_validate(entity.components[CONFIG].data)
        for index in range(2,spec.repeat_limit+1):
            rows.append(_clone_template(entity,spec,index))
    if len(rows)>64:
        raise ValueError("runtime template instance capacity")
    return rows


def runtime_template_definitions(world):
    # The legacy catalog recognizes deterministic extension identities without
    # materializing or mutating the original authored WorldBible.
    return tuple(entry[0] for entry in templates(world).values()
                 if entry[0].ref.id.startswith(SLOT_PREFIX))


def _next_slot(world,state,root):
    if not root or root.startswith(SLOT_PREFIX):
        raise ValueError("only reviewed root template is selectable")
    available=templates(world)
    first=available[root]
    for ident in (root,*(_slot_id(root,i) for i in range(2,first[1].repeat_limit+1))):
        entry=available[ident]
        if _record(state,entry) is None and _stage_record(state,entry,CANCELLED) is None:
            if _stage_record(state,entry,PENDING) is not None:
                raise ValueError("family instance is already awaiting delivery")
            return entry
    raise ValueError("runtime template instance capacity exhausted")


def templates(world):
    from app.services.npl3_mechanism import digest
    from app.services.world_profile import resolve_world_profile
    rows=_expanded_rows(world)
    if not rows:
        return {}
    native=_native(world)
    base={key:[p for p in values if not p.id.startswith(PREFIX)] for key,values in native.items()}
    ids={key:{p.id for p in values} for key,values in base.items()}
    names={c.name for c in base["characters"]}
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        raise ValueError("runtime entity activation requires rule package")
    result={}
    for entity in rows:
        if (entity.ref.kind!=KIND or set(entity.components)!={CONFIG} or entity.attribute_schema
                or entity.components[CONFIG].schema_version!=1 or not entity.provenance.note.strip()
                or entity.provenance.source_kind!="creative_addition" or entity.ref.id in result
                or len(entity.ref.id)>64):
            raise ValueError("runtime template must be reviewed")
        spec=Template.model_validate(entity.components[CONFIG].data)
        # Authored templates may grant a bounded native activation to an
        # existing NPC. Player-created runtime mechanisms cannot impersonate
        # that owner (the existing NPL3 admission path enforces player-only).
        if spec.owner_id not in {c.id for c in base["characters"]} or not (spec.characters or spec.faction or spec.location):
            raise ValueError("invalid runtime template owner or empty batch")
        if spec.gestation_minutes and (not spec.parents or spec.faction or spec.location or spec.tasks):
            raise ValueError("gestation requires a reviewed family-only template")
        if (spec.organization is not None)!=(spec.faction is not None):
            raise ValueError("new faction requires reviewed organization policy")
        profiles=_profiles(spec)
        for key,values in profiles.items():
            for p in values:
                if (not re.fullmatch(r"npl3spawn-[A-Za-z0-9_-]{1,50}",p.id)
                        or p.id in ids[key] or not p.name.strip() or not p.provenance.note.strip()
                        or p.provenance.source_kind!="creative_addition"):
                    raise ValueError("invalid or duplicate runtime native profile")
                ids[key].add(p.id)
        local_factions={f.id for f in base["factions"]}|({spec.faction.id} if spec.faction else set())
        local_locations={p.id for p in base["locations"]}|({spec.location.id} if spec.location else set())
        child_ids={c.id for c in spec.characters}
        for actor in spec.characters:
            if (actor.name in names or actor.name==world.protagonist_name
                    or not set(actor.faction_ids)<=local_factions or len(set(actor.faction_ids))!=len(actor.faction_ids)
                    or len({g.id for g in actor.goals})!=len(actor.goals)
                    or any(s.location_id not in local_locations for s in actor.daily_schedule)):
                raise ValueError("invalid runtime actor affiliations, schedule or identity")
            names.add(actor.name)
        goals={(c.id,g.id) for c in spec.characters for g in c.goals}
        task_goals={(task.actor_id,task.goal_id) for task in spec.tasks}
        if len(task_goals)!=len(spec.tasks) or not task_goals<=goals or any(t.location_id not in local_locations for t in spec.tasks):
            raise ValueError('invalid runtime initial task binding')
        pairs=set()
        for parent in spec.parents:
            pair=(parent.parent_id,parent.child_id)
            if (pair in pairs or parent.parent_id not in {c.id for c in base["characters"]}
                    or parent.child_id not in child_ids
                    or len(set(parent.read_attributes))!=len(parent.read_attributes)
                    or any(a not in package.attributes or package.attributes[a].kind!="integer" for a in parent.read_attributes)):
                raise ValueError("invalid reviewed new-child parentage")
            pairs.add(pair)
        result[entity.ref.id]=(entity,spec,digest(entity.model_dump(mode="json")))
    if len(ids["characters"])>100 or len(ids["factions"])>50 or len(ids["locations"])>200:
        raise ValueError("runtime native directory capacity")
    if sum(len(c.goals) for c in base["characters"])+sum(len(c.goals) for _,s,_ in result.values() for c in s.characters)>100:
        raise ValueError("runtime goal capacity")
    return result


def _stage_record(state,entry,stage):
    if state is None:
        return None
    entity,spec,fp=entry
    rows=[r for r in state.entity_states if r.ref==entity.ref]
    if not rows:
        return None
    if (len(rows)!=1 or rows[0].attributes or rows[0].location_ref is not None
            or set(rows[0].components) not in ({STATE},{PENDING},{CANCELLED})):
        raise ValueError("invalid runtime activation row")
    if stage not in rows[0].components:
        return None
    if rows[0].components[stage].schema_version!=1:
        raise ValueError("invalid runtime activation schema")
    record=Activation.model_validate(rows[0].components[stage].data)
    from app.services.opportunity_rules import clock
    if (record.fingerprint!=fp or record.turn>state.turn_index
            or record.activated_minute is not None and record.activated_minute>clock(state)):
        raise ValueError("runtime template fingerprint or revision changed")
    if spec.gestation_minutes:
        if (record.conceived_turn is None or record.conceived_minute is None
                or record.activated_minute is None or record.conceived_turn>record.turn
                or record.conceived_minute>record.activated_minute
                or stage==PENDING and (record.conceived_turn!=record.turn or record.conceived_minute!=record.activated_minute)
                or stage==STATE and record.activated_minute<record.conceived_minute+spec.gestation_minutes):
            raise ValueError("invalid family lifecycle clock")
    elif stage!=STATE or record.conceived_turn is not None or record.conceived_minute is not None:
        raise ValueError("unexpected family lifecycle record")
    return record


def _record(state,entry):
    return _stage_record(state,entry,STATE)


def _write_stage(state,entity,record,stage):
    state.entity_states=[r for r in state.entity_states if r.ref!=entity.ref]+[
        EntityState(ref=entity.ref,components={stage:ComponentInstance(
            type_id=stage,data=record.model_dump(mode="json"))})]


def _event_id(world,entity,receipt):
    from app.services.npl3_mechanism import digest
    return "npl3-spawn-"+digest([world.id,entity.ref.storage_key,receipt])[:40]


def project_world(world,state):
    from app.services.oae2_lifecycle import strip_projection,project as project_organizations
    world=strip_projection(world,state)
    available=templates(world)
    if not available:
        if state is not None and any(r.ref.kind==KIND or bool({STATE,PENDING,CANCELLED}&set(r.components)) for r in state.entity_states):
            raise ValueError("unbound runtime activation")
        return project_organizations(world,state)
    active=[entry for entry in available.values() if _record(state,entry) is not None]
    expected={key:{} for key in _native(world)}
    orgs={}
    for _,spec,_ in active:
        for key,values in _profiles(spec).items():
            expected[key].update({p.id:p for p in values})
        if spec.faction:
            orgs[spec.faction.id]=spec.organization.model_dump(mode="json")
    updates={}
    for key,values in _native(world).items():
        current=[p for p in values if p.id.startswith(PREFIX)]
        if len({p.id for p in current})!=len(current) or any(expected[key].get(p.id)!=p for p in current):
            raise ValueError("unaccepted or altered runtime native profile")
        base=[p for p in values if not p.id.startswith(PREFIX)]
        updates[key]=base+list(expected[key].values())
    mechanics=dict(world.world_bible.mechanics)
    existing=mechanics.get(OAE,{"version":1,"organizations":{}})
    original=existing.get("organizations",{})
    if any(key.startswith(PREFIX) and orgs.get(key)!=value for key,value in original.items()):
        raise ValueError("unaccepted runtime organization policy")
    if orgs:
        mechanics[OAE]={"version":1,"organizations":{**original,**orgs}}
    updates["mechanics"]=mechanics
    projected=world.model_copy(update={"world_bible":world.world_bible.model_copy(update=updates)})
    from app.services.oae_organization import policies
    policies(projected)
    return project_organizations(projected,state)


def _validate_delayed_evidence(world,state,entry,record,*,terminal,born=False):
    entity,spec,fp=entry
    parents={p.parent_id for p in spec.parents}
    if (not spec.gestation_minutes or len(parents)!=2 or set(record.source_parent_ids)!=parents
            or spec.owner_id not in parents or not record.source_event_id or not record.source_action_id
            or not record.source_rule_id or not record.source_mechanism_id
            or record.event_id!=_event_id(world,entity,record.receipt)):
        raise ValueError("invalid delayed family identity")
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    rule=package.actions.get(record.source_rule_id) if package else None
    if (rule is None or not rule.requires_target or not rule.same_location
            or sum(c.role=="target" and c.attribute=="family_consent" and c.op=="eq"
                   and c.value is True for c in rule.conditions)!=1):
        raise ValueError("delayed family source rule not reviewed")
    def retained(event_id,turn):
        hits=[e for e in state.events if e.id==event_id]
        if not hits and len(state.events)==200 and turn<state.turn_index:
            return None
        if len(hits)!=1 or hits[0].turn_index!=turn:
            raise ValueError("delayed family receipt missing or wrong turn")
        return hits[0]
    source=retained(record.source_event_id,record.conceived_turn)
    partner=next(iter(parents-{spec.owner_id}))
    if source is not None and (source.event_type!="rule_action"
            or source.actor_ref!=EntityRef(kind="character",id=spec.owner_id)
            or source.source_action_id!=record.source_action_id
            or EntityRef(kind="character",id=partner) not in source.target_refs
            or source.location_id is None
            or (source.day_index-1)*1440+source.minute_of_day>record.conceived_minute):
        raise ValueError("delayed family source receipt mismatch")
    mechanism=retained(record.receipt,record.conceived_turn)
    if mechanism is not None and (mechanism.actor_ref!=EntityRef(kind="custom_mechanism",id=record.source_mechanism_id)
            or mechanism.source_action_id!=record.receipt
            or mechanism.known_by_character_ids!=[spec.owner_id]
            or EntityRef(kind="character",id=spec.owner_id) not in mechanism.target_refs
            or (mechanism.day_index-1)*1440+mechanism.minute_of_day!=record.conceived_minute
            or source is not None and source.id not in mechanism.caused_by_event_ids):
        raise ValueError("delayed family mechanism receipt mismatch")
    if terminal:
        event=retained(record.event_id,record.turn)
        expected_known=[spec.owner_id,partner,*([c.id for c in spec.characters] if born else [])]
        targets=[EntityRef(kind="character",id=p) for p in record.source_parent_ids]
        if born:
            targets.extend(EntityRef(kind="character",id=c.id) for c in spec.characters)
        if event is not None and (event.actor_ref!=entity.ref or event.event_type!="story_event"
                or event.source_action_id!=record.event_id or event.known_by_character_ids!=expected_known
                or event.target_refs!=targets
                or (event.day_index-1)*1440+event.minute_of_day!=record.activated_minute
                or source is not None and source.id not in event.caused_by_event_ids):
            raise ValueError("delayed family terminal receipt mismatch")
    elif any(e.id==record.event_id for e in state.events):
        raise ValueError("pending family cannot claim delivery receipt")


def validate_snapshot(world,state):
    available=templates(world)
    if not available:
        if any(r.ref.kind==KIND or bool({STATE,PENDING,CANCELLED}&set(r.components)) for r in state.entity_states):
            raise ValueError("unbound runtime activation")
        return
    projected=project_world(world,state)
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(projected.world_bible).rule_package
    refs={entry[0].ref.storage_key:entry for entry in available.values()}
    active_profiles={key:set() for key in _native(world)}
    # Repeated slots are consumed in reviewed order, even after reload.
    for root,entry in available.items():
        if root.startswith(SLOT_PREFIX):
            continue
        gap=False
        for ident in (root,*(_slot_id(root,i) for i in range(2,entry[1].repeat_limit+1))):
            entry=available[ident]
            record=(_record(state,entry) or _stage_record(state,entry,CANCELLED))
            pending=_stage_record(state,entry,PENDING)
            if pending is not None and gap:
                raise ValueError("runtime pending instance slot sequence has a gap")
            if record is None:
                gap=True
            elif gap:
                raise ValueError("runtime instance slot sequence has a gap")
    pending_parents=set()
    for row in state.entity_states:
        if row.ref.kind!=KIND and not ({STATE,PENDING,CANCELLED}&set(row.components)):
            continue
        if row.ref.storage_key not in refs:
            raise ValueError("unknown runtime activation")
        entry=refs[row.ref.storage_key]
        entity,spec,fp=entry
        record=_record(state,entry)
        if record is None:
            pending=_stage_record(state,entry,PENDING)
            cancelled=_stage_record(state,entry,CANCELLED)
            staged=pending or cancelled
            if staged is None:
                raise ValueError("missing runtime lifecycle stage")
            _validate_delayed_evidence(world,state,entry,staged,terminal=cancelled is not None)
            if pending:
                parents=set(pending.source_parent_ids)
                if parents&pending_parents:
                    raise ValueError("overlapping pending family lifecycle")
                pending_parents.update(parents)
            continue
        if spec.gestation_minutes:
            _validate_delayed_evidence(world,state,entry,record,terminal=True,born=True)
        if record.event_id!=_event_id(world,entity,record.receipt):
            raise ValueError("runtime event identity mismatch")
        for key,values in _profiles(spec).items():
            active_profiles[key].update(p.id for p in values)
        for event_id,kind in ((record.receipt,"custom_mechanism"),(record.event_id,KIND)):
            hits=[e for e in state.events if e.id==event_id]
            if not hits and len(state.events)==200 and (record.conceived_turn if kind=="custom_mechanism" and record.conceived_turn is not None else record.turn)<state.turn_index:
                continue
            expected_turn=record.conceived_turn if kind=="custom_mechanism" and record.conceived_turn is not None else record.turn
            if (len(hits)!=1 or hits[0].turn_index!=expected_turn
                    or hits[0].actor_ref is None or hits[0].actor_ref.kind!=kind
                    or hits[0].source_action_id!=event_id):
                raise ValueError("runtime activation receipt mismatch")
            if kind=="custom_mechanism":
                if (hits[0].known_by_character_ids!=[spec.owner_id]
                        or EntityRef(kind="character",id=spec.owner_id) not in hits[0].target_refs):
                    raise ValueError("runtime activation owner receipt mismatch")
            if kind==KIND:
                expected_known=[spec.owner_id,*[p for p in record.source_parent_ids if p!=spec.owner_id],*[c.id for c in spec.characters]]
                if (hits[0].actor_ref!=entity.ref or hits[0].known_by_character_ids!=expected_known
                        or any(EntityRef(kind="character",id=p) not in hits[0].target_refs for p in record.source_parent_ids)):
                    raise ValueError("runtime native evidence mismatch")
                if (record.source_event_id is not None and any(e.id==record.source_event_id for e in state.events)
                        and record.source_event_id not in hits[0].caused_by_event_ids):
                    raise ValueError("runtime birth cause mismatch")
        if record.source_event_id is None:
            if record.source_parent_ids or record.source_rule_id is not None or record.source_action_id is not None or record.source_mechanism_id is not None:
                raise ValueError("manual activation cannot claim event parents")
        elif not spec.gestation_minutes:
            if record.source_rule_id is None or record.source_action_id is None or record.source_mechanism_id is None:
                raise ValueError("incomplete event-driven activation identity")
            expected_parents={p.parent_id for p in spec.parents}
            if (expected_parents!=set(record.source_parent_ids) or spec.owner_id not in expected_parents
                    or len(expected_parents)!=2):
                raise ValueError("runtime birth parent evidence mismatch")
            sources=[e for e in state.events if e.id==record.source_event_id]
            if not sources:
                if len(state.events)==200:
                    continue
                raise ValueError("missing runtime birth source event")
            source,=sources
            partner_refs=[EntityRef(kind="character",id=p) for p in expected_parents if p!=spec.owner_id]
            activation=next((e for e in state.events if e.id==record.event_id),None)
            mechanism_receipts=[e for e in state.events if e.id==record.receipt]
            if mechanism_receipts and (mechanism_receipts[0].actor_ref is None
                    or mechanism_receipts[0].actor_ref.kind!="custom_mechanism"
                    or mechanism_receipts[0].actor_ref.id!=record.source_mechanism_id):
                raise ValueError("runtime birth mechanism receipt mismatch")
            if (source.turn_index!=record.turn or source.event_type!="rule_action"
                    or source.actor_ref!=EntityRef(kind="character",id=spec.owner_id)
                    or source.source_action_id!=record.source_action_id or any(ref not in source.target_refs for ref in partner_refs)
                    or activation is None or source.id not in activation.caused_by_event_ids
                    or source.location_id!=activation.location_id):
                raise ValueError("runtime birth source receipt mismatch")
        for kind,profiles in (("character",spec.characters),("faction",[spec.faction] if spec.faction else [])):
            for profile in profiles:
                values=state.entity_attributes.get(kind+":"+profile.id,{})
                if set(values)!=set(package.attributes):
                    raise ValueError("missing runtime native accounts")
                for key,attr in package.attributes.items():
                    attr.check(values[key])
        for actor in spec.characters:
            if any(sum(g.character_id==actor.id and g.goal_id==goal.id for g in state.npc_goals)!=1 for goal in actor.goals):
                raise ValueError("missing runtime NPC goal")
        if spec.faction and sum(r.faction_id==spec.faction.id for r in state.faction_states)!=1:
            raise ValueError("missing runtime faction state")
    for key in state.entity_attributes:
        kind,_,ident=key.partition(":")
        if ident.startswith(PREFIX) and ident not in active_profiles.get({"character":"characters","faction":"factions"}.get(kind),set()):
            raise ValueError("unaccepted runtime native account")
    if any(g.character_id.startswith(PREFIX) and g.character_id not in active_profiles["characters"] for g in state.npc_goals):
        raise ValueError("unaccepted runtime NPC goal")
    if any(r.faction_id.startswith(PREFIX) and r.faction_id not in active_profiles["factions"] for r in state.faction_states):
        raise ValueError("unaccepted runtime faction")
    if any(p.character_id.startswith(PREFIX) and p.character_id not in active_profiles["characters"] for p in state.npc_presence):
        raise ValueError("unaccepted runtime presence")
    if any(loc and loc.startswith(PREFIX) and loc not in active_profiles['locations'] for loc in [state.current_location_id,*state.explored_location_ids,*[p.location_id for p in state.npc_presence]]):
        raise ValueError('unaccepted runtime location')
    if any(p.character_id.startswith(PREFIX) and p.character_id not in active_profiles['characters'] for p in state.npc_plans):
        raise ValueError('unaccepted runtime plan owner')


def lineage_edges(world,state):
    from app.services.npl3_lineage import ParentChild
    return tuple(ParentChild(parent_id=p.parent_id,child_id=p.child_id,ancestor_read_attributes=p.read_attributes)
                 for entry in templates(world).values() if _record(state,entry) is not None
                 for p in entry[1].parents)


def validate_step(world,mechanism,step):
    entry=templates(world).get(step.template_id)
    if (entry is None or step.template_id.startswith(SLOT_PREFIX) or mechanism.owner_id!=entry[1].owner_id
            or set(step.model_dump(exclude_none=True))!={"kind","template_id","minimum_level"}
            or mechanism.bundle is None or len(mechanism.bundle.effects)!=1
            or mechanism.bundle.effects[0].kind!="spawn_group"
            or mechanism.bundle.rewards is not None or mechanism.bundle.growth is not None):
        raise ValueError("runtime activation requires isolated reviewed owner template")
    spec=entry[1]
    trigger=mechanism.trigger
    from app.services.npl3_mechanism import player
    if spec.gestation_minutes and trigger.kind!="event":
        raise ValueError("gestating template requires accepted family action")
    if trigger.kind=="manual":
        if mechanism.owner_id!=player(world):
            raise ValueError("manual runtime activation is player scoped")
        return
    if trigger.kind in {"delay","condition","period"}:
        # Reuse the existing scheduler; bounded non-family template slots
        # cannot bypass the separate accepted two-parent birth path.
        if (spec.parents or trigger.catch_up or mechanism.max_executions>spec.repeat_limit
                or trigger.kind=="delay" and mechanism.max_executions!=1):
            raise ValueError("scheduled activation exceeds reviewed instance capacity")
        return
    if mechanism.owner_id!=player(world):
        raise ValueError("event-driven birth currently requires player owner")
    if (trigger.kind!="event" or trigger.event_type!="rule_action" or trigger.event_outcome!="success"
            or not trigger.event_rule_id or spec.faction is not None or spec.organization is not None
            or spec.location is not None or spec.tasks):
        raise ValueError("event birth requires one accepted, successful family action")
    parents={p.parent_id for p in spec.parents}
    if len(parents)!=2 or mechanism.owner_id not in parents or any(
            {p.parent_id for p in spec.parents if p.child_id==child.id}!=parents for child in spec.characters):
        raise ValueError("event birth requires the same two reviewed parents for every child")
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    rule=package.actions.get(trigger.event_rule_id) if package else None
    consent=package.attributes.get("family_consent") if package else None
    if (rule is None or not rule.requires_target or not rule.same_location or consent is None
            or consent.kind!="boolean" or sum(c.role=="target" and c.attribute=="family_consent"
                and c.op=="eq" and c.value is True for c in rule.conditions)!=1):
        raise ValueError("birth action must require explicit target family consent")


def activate(world,state,owner,step,identity,*,receipt=None,mechanism_id=None):
    from app.services.state_transition import _ensure_entity_attributes,resolve_npc_presence
    from app.services.world_profile import resolve_world_profile
    from app.services.oae_operations import append_receipt
    from app.services.oae_organization import policies,organization_roster
    from app.services.npl3_mechanism import configs,player
    mechanism=configs(world,state).get(mechanism_id)
    if mechanism is None:
        raise ValueError("runtime activation mechanism missing")
    trigger=mechanism[1].trigger
    source_event_id=None
    source_rule_id=None
    source_action_id=None
    source_mechanism_id=None
    source_parent_ids=[]
    entity,spec,fp=_next_slot(world,state,step.template_id)
    if trigger.kind=="event":
        from app.services.state_transition import RuleActionAcceptance
        if (not isinstance(receipt,RuleActionAcceptance) or trigger.event_type!="rule_action"
                or trigger.event_outcome!="success" or receipt.outcome!="success"
                or receipt.rule_id!=trigger.event_rule_id or receipt.actor_key!="character:"+owner):
            raise ValueError("runtime birth requires exact accepted family-action receipt")
        parent_ids={p.parent_id for p in spec.parents}
        partners=parent_ids-{owner}
        if len(parent_ids)!=2 or len(partners)!=1 or receipt.target_keys!=("character:"+next(iter(partners)),):
            raise ValueError("runtime birth receipt must target the reviewed co-parent")
        source_event=next((e for e in state.events if e.id==receipt.event_id),None)
        partner=next(iter(partners))
        partner_values=state.entity_attributes.get("character:"+partner,{})
        if (source_event is None or source_event.model_dump_json()!=receipt.event_json
                or source_event.turn_index!=state.turn_index or source_event.event_type!="rule_action"
                or source_event.actor_ref!=EntityRef(kind="character",id=owner)
                or source_event.source_action_id!=receipt.action_id
                or EntityRef(kind="character",id=partner) not in source_event.target_refs
                or source_event.location_id is None or source_event.location_id!=receipt.location_id
                or partner_values.get("family_consent") is not True):
            raise ValueError("runtime birth source event or co-parent consent mismatch")
        from app.services.npl3_life import status,YEAR
        for parent_id in parent_ids:
            life=status(world,state,parent_id)
            if life is not None and (life["dead"] or life["age_minutes"]<18*YEAR):
                raise ValueError("runtime birth requires living adult parents")
        source_event_id=receipt.event_id
        source_rule_id=receipt.rule_id
        source_action_id=receipt.action_id
        source_mechanism_id=mechanism_id
        source_parent_ids=sorted(parent_ids)
    elif trigger.kind not in {"manual","delay","condition","period"}:
        raise ValueError("unsupported runtime activation trigger")
    if owner!=spec.owner_id or _record(state,(entity,spec,fp)) is not None:
        raise ValueError("runtime activation already used or wrong owner")
    if owner==player(world):
        owner_location=state.current_location_id
    else:
        # An NPC acts at its authoritative location, not wherever the player
        # happens to be. The scheduler has already checked the owner's life,
        # trigger, acquisition and execution budget.
        if trigger.kind not in {"delay","condition","period"}:
            raise ValueError("NPC activation requires an authorized scheduled trigger")
        locations=[p.location_id for p in state.npc_presence if p.character_id==owner]
        if len(locations)!=1 or locations[0] is None:
            raise ValueError("NPC activation requires actual owner presence")
        owner_location=locations[0]
    if (len(state.tasks)+len(spec.tasks)>100
            or any(t.location_id!=owner_location for t in spec.tasks)):
        raise ValueError('runtime initial tasks require actual owner location and capacity')
    event_id=_event_id(world,entity,identity)
    from app.services.opportunity_rules import clock
    record=Activation(fingerprint=fp,turn=state.turn_index,activated_minute=clock(state),receipt=identity,event_id=event_id,
        source_event_id=source_event_id,source_rule_id=source_rule_id,source_action_id=source_action_id,
        source_mechanism_id=source_mechanism_id,source_parent_ids=source_parent_ids)
    if spec.gestation_minutes:
        for other in templates(world).values():
            pending=_stage_record(state,other,PENDING)
            if pending is not None and set(pending.source_parent_ids)&set(source_parent_ids):
                raise ValueError("a reviewed parent is already awaiting delivery")
        record=record.model_copy(update={"conceived_turn":state.turn_index,"conceived_minute":clock(state)})
        _write_stage(state,entity,record,PENDING)
        return f"家庭生育计划已受理；预计在{spec.gestation_minutes}游戏分钟后结算。"
    return _materialize(world,state,(entity,spec,fp),record,
        receipt.location_id if source_event_id else owner_location)


def _materialize(world,state,entry,record,location):
    from app.services.state_transition import _ensure_entity_attributes,resolve_npc_presence
    from app.services.world_profile import resolve_world_profile
    from app.services.oae_operations import append_receipt
    from app.services.oae_organization import policies,organization_roster
    entity,spec,fp=entry
    owner=spec.owner_id
    event_id=record.event_id
    source_parent_ids=record.source_parent_ids
    source_event_id=record.source_event_id
    _write_stage(state,entity,record,STATE)
    projected=project_world(world,state)
    _ensure_entity_attributes(state,projected,resolve_world_profile(projected.world_bible).rule_package)
    if spec.faction:
        state.faction_states.append(FactionStateRecord(faction_id=spec.faction.id,
            member_character_ids=[],resource_levels={r:50 for r in spec.faction.resources}))
    for row in state.faction_states:
        if row.faction_id in policies(projected):
            members,_=organization_roster(projected,state,row.faction_id)
            row.member_character_ids=sorted(members)
        else:
            row.member_character_ids=sorted(set(row.member_character_ids)|{
                c.id for c in spec.characters if row.faction_id in c.faction_ids})
    for actor in spec.characters:
        state.npc_goals.extend(NPCGoalRecord(character_id=actor.id,goal_id=g.id,
            last_event_id=event_id,last_updated_turn=state.turn_index) for g in actor.goals)
    state.npc_presence=resolve_npc_presence(projected,state.day_index,state.minute_of_day,state.npc_travel,life_state=state)
    parents=[EntityRef(kind="character",id=p) for p in source_parent_ids]
    child_refs=[EntityRef(kind="character",id=c.id) for c in spec.characters]
    event=WorldEventRecord(id=event_id,turn_index=state.turn_index,event_type="story_event",
        summary=("新生命出生：" if source_event_id else "新实体已实际进入世界：")+
            "、".join(p.name for values in _profiles(spec).values() for p in values),
        actor_ref=entity.ref,target_refs=[*parents,*child_refs,*[EntityRef(kind=kind,id=p.id) for key,kind in
            (("factions","faction"),("locations","location")) for p in _profiles(spec)[key]]],
        participant_character_ids=[*source_parent_ids,*[c.id for c in spec.characters]],
        known_by_character_ids=[owner,*[p for p in source_parent_ids if p!=owner],*[c.id for c in spec.characters]],
        caused_by_event_ids=[source_event_id] if source_event_id and any(e.id==source_event_id for e in state.events) else [],
        source_action_id=event_id,location_id=location,
        day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time)
    append_receipt(state,event)
    from app.services.npl3_mechanism import digest
    for task in spec.tasks:
        task_id='npl3spawn-task-'+digest([event_id,task.actor_id,task.goal_id])[:40]
        if any(t.id==task_id for t in state.tasks):
            raise ValueError('duplicate runtime task')
        state.tasks.append(WorldTaskRecord(id=task_id,title=task.title,owner_character_ids=[task.actor_id],
            goal_character_id=task.actor_id,goal_id=task.goal_id,location_id=task.location_id,
            related_event_ids=[event_id],created_turn=state.turn_index,updated_turn=state.turn_index))
    return event.summary


def resolve_pending(world,previous,state):
    """F3-owned deterministic lifecycle, triggered only by accepted clock advance."""
    from app.services.opportunity_rules import clock
    from app.services.npl3_life import dead
    from app.services.oae_operations import append_receipt
    if state.turn_index!=previous.turn_index+1 or not 0<clock(state)-clock(previous)<=720:
        return state
    candidates=[]
    for entry in templates(world).values():
        record=_stage_record(state,entry,PENDING)
        if record is None or record.conceived_turn>=state.turn_index:
            continue
        cancelled=any(dead(world,state,parent) for parent in record.source_parent_ids)
        if cancelled or clock(state)>=record.conceived_minute+entry[1].gestation_minutes:
            candidates.append((entry,record,cancelled))
    if not candidates:
        return state
    result=state.model_copy(deep=True)
    for entry,record,cancelled in candidates:
        entity,spec,fp=entry
        terminal=record.model_copy(update={"turn":state.turn_index,"activated_minute":clock(state)})
        # Parent owner is the actual player for the reviewed family action.
        location=result.current_location_id
        if not cancelled:
            _materialize(world,result,entry,terminal,location)
            continue
        _write_stage(result,entity,terminal,CANCELLED)
        parents=record.source_parent_ids
        cause=[record.source_event_id] if any(e.id==record.source_event_id for e in result.events) else []
        append_receipt(result,WorldEventRecord(id=terminal.event_id,turn_index=result.turn_index,
            event_type="story_event",summary="家庭生育计划终止：已审核生命状态不再满足条件。",
            actor_ref=entity.ref,target_refs=[EntityRef(kind="character",id=p) for p in parents],
            known_by_character_ids=[spec.owner_id,*[p for p in parents if p!=spec.owner_id]],
            participant_character_ids=parents,caused_by_event_ids=cause,source_action_id=terminal.event_id,
            location_id=location,day_index=result.day_index,minute_of_day=result.minute_of_day,world_time=result.world_time))
    return result


def birth_minute(world,state,actor_id):
    from app.services.opportunity_rules import clock
    for entry in templates(world).values():
        if not any(c.id==actor_id for c in entry[1].characters):
            continue
        record=_record(state,entry)
        if record is None:
            return None
        if record.activated_minute is not None:
            if record.activated_minute>clock(state):
                raise ValueError("future runtime birth")
            return record.activated_minute
        event=next(e for e in state.events if e.id==record.event_id)
        return (event.day_index-1)*1440+event.minute_of_day
    return None
