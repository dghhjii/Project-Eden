"""N06 static compiler: normalize and bind to real N01–N05 authority owners.

A CompiledProgram is inert data, not an authorization token. The runtime must
rebind current snapshot, evaluate conditions and call F2/F3, never execute AST
as code. N06 intentionally does not activate or suppress existing capabilities.
"""
from dataclasses import dataclass
import json
from hashlib import sha256

from app.compat.legacy_entities import build_legacy_entity_catalog
from app.domain.entities import EntityRef
from app.domain import narrative_dsl as dsl
from app.services.npl_capability_registry import require_enabled
from app.services.world_profile import resolve_world_profile

CONFIG = "eden_npl_program"
KIND = "npl_program"
MAX_PROGRAMS = 8


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class BoundReference:
    node_id: str
    family: str
    operation: str
    version: int
    source_key: str
    source_digest: str
    authority: str
    scope_keys: tuple[str, ...]
    pair_key: str | None = None


@dataclass(frozen=True)
class CompiledProgram:
    program_id: str
    normalized_json: str
    fingerprint: str
    dependencies: tuple[BoundReference, ...]
    nested_dependencies: tuple[tuple[str, str], ...]
    max_effects: int
    max_wait_minutes: int
    depth: int

    def normalized(self):
        return json.loads(self.normalized_json)


def _unique(values, label):
    if len(values) != len(set(values)):
        raise ValueError("N06 duplicate " + label)


def _key(ref):
    return ref.storage_key


def _scope_ref(catalog, scope, ref, kind=None):
    if ((kind is not None and ref.kind != kind) or catalog.get(ref) is None
            or _key(ref) not in scope or ref.kind == KIND):
        raise ValueError("N06 unknown or out-of-scope reference")
    return _key(ref)


def _entity_contract(entity):
    # Display names/descriptions are not authority or mechanical dependencies.
    raw = entity.model_dump(mode="json")
    return {key: value for key,value in raw.items() if key not in {"name","description"}}


def _derived_scope(spec):
    fields = {"actor_id":"character","target_id":"character","beneficiary_character_id":"character",
              "goal_character_id":"character","location_id":"location","faction_id":"faction"}
    out = []
    for name, kind in fields.items():
        # N05 target_id names a schedule definition, not a character.
        if name == "target_id" and getattr(spec, "operation", None) in {"remove","cancel","reschedule"}:
            continue
        value = getattr(spec, name, None)
        if value:
            out.append(EntityRef(kind=kind,id=value))
    return out


def _bind(world, catalog, scope, node):
    from app.services import external_resource_grant as grant, opportunity_rules as op
    from app.services import npl_entity_capabilities as item
    from app.services import npl_social_information as social
    from app.services import npl_environment_task as env
    from app.services import npl_constraints_scheduling as schedule
    from app.services.npl_resource_capabilities import is_registered_transfer
    ref = node.capability
    cap = require_enabled(ref.family, ref.operation, ref.version)
    family, operation = ref.family, ref.operation
    package = resolve_world_profile(world.world_bible).rule_package
    if (family,operation) == ("resource","transfer"):
        if (ref.definition is not None or ref.rule_id is None or ref.target is None
                or ref.paired_opening_id is not None or package is None or ref.version != 1):
            raise ValueError("N06 transfer requires exact ordinary rule and target")
        rule = package.actions.get(ref.rule_id)
        player = op.protagonist(world)
        if (player is None or not is_registered_transfer(world,package,ref.rule_id,rule)
                or ref.target.kind not in {"character","faction"}
                or ref.target == EntityRef(kind="character",id=player.id)):
            raise ValueError("N06 unsupported reviewed transfer")
        keys = [_scope_ref(catalog,scope,EntityRef(kind="character",id=player.id)),
                _scope_ref(catalog,scope,ref.target)]
        return BoundReference(node.id,family,operation,ref.version,"rule:"+ref.rule_id,
                              digest([package.model_dump(mode="json"),ref.target.model_dump(mode="json")]),
                              cap.authority,tuple(sorted(keys)))
    if ref.definition is None or ref.rule_id is not None or ref.target is not None:
        raise ValueError("N06 capability requires exact reviewed definition")
    source = ref.definition
    key = _scope_ref(catalog,scope,source)
    pair_key = None
    extra = []
    if family == "resource":
        if source.kind != "external_effect":
            raise ValueError("N06 resource definition kind mismatch")
        entity,spec,player,_,_,_,_ = grant.config_for(world,source.id,ref.paired_opening_id)
        actual = "debit" if isinstance(spec,grant.ResourceDebitConfig) else "grant"
        if actual != operation or grant.pair_only(world,source.id) != (ref.paired_opening_id is not None):
            raise ValueError("N06 resource operation or pair mismatch")
        if ref.paired_opening_id is not None:
            if ref.paired_opening_id not in grant.authorized_keys(spec):
                raise ValueError("N06 unreviewed pair")
            pair_key = ref.paired_opening_id
            extra.append(EntityRef(kind="opportunity",id=pair_key))
            extra.extend(_derived_scope(op.config_for(world,pair_key)[1]))
        component = grant.CONFIG
    elif (family,operation) == ("opportunity_task","opportunity_open"):
        entity,spec,_ = op.config_for(world,source.id)
        component = op.CONFIG
        if source.id in grant.paired_keys(world):
            pair_key = source.id
        if ref.paired_opening_id is not None:
            raise ValueError("N06 opening cannot select another slot")
    elif family == "entity":
        entity,spec,_ = item.config_for(world,source.id)
        component = item.CONFIG
    elif family in {"social","information"}:
        entity,spec,_ = social.config_for(world,key)
        if (spec.family,spec.operation) != (family,operation):
            raise ValueError("N06 social operation mismatch")
        component = social.CONFIG
    elif family in {"environment","opportunity_task"}:
        entity,spec,_ = env.config_for(world,source.id)
        actual_family = "environment" if spec.operation in env.OPERATIONS[:3] else "opportunity_task"
        if (actual_family,spec.operation) != (family,operation):
            raise ValueError("N06 environment operation mismatch")
        component = env.CONFIG
        if spec.modifier_id:
            extra.append(EntityRef(kind=env.KIND,id=spec.modifier_id))
            extra.extend(_derived_scope(env.config_for(world,spec.modifier_id)[1]))
        if spec.opportunity_id:
            extra.append(EntityRef(kind="opportunity",id=spec.opportunity_id))
            extra.extend(_derived_scope(op.config_for(world,spec.opportunity_id)[1]))
            player=op.protagonist(world)
            if player is None:
                raise ValueError("N06 missing player scope")
            extra.append(EntityRef(kind="character",id=player.id))
    elif family in {"constraint","scheduling"}:
        entity,spec,_ = schedule.config_for(world,source.id)
        actual_family = "constraint" if spec.operation in {"apply","remove"} else "scheduling"
        if (actual_family,spec.operation) != (family,operation):
            raise ValueError("N06 schedule operation mismatch")
        component = schedule.CONFIG
        if spec.operation in schedule.CONTROL:
            extra.append(EntityRef(kind=schedule.KIND,id=spec.target_id))
            extra.extend(_derived_scope(schedule.config_for(world,spec.target_id)[1]))
        player=op.protagonist(world)
        if player is None:
            raise ValueError("N06 missing player scope")
        extra.append(EntityRef(kind="character",id=player.id))
    else:
        raise ValueError("N06 unsupported capability")
    if (entity.ref != source or entity.components[component].schema_version != ref.version
            or (family != "resource" and ref.paired_opening_id is not None)):
        raise ValueError("N06 reference identity/version mismatch")
    keys = {key}
    keys.update(_scope_ref(catalog,scope,r) for r in _derived_scope(spec)+extra)
    if family in {"resource","entity"} or (family,operation)==("opportunity_task","opportunity_open"):
        player = op.protagonist(world)
        if player is None:
            raise ValueError("N06 missing player authority scope")
        keys.add(_scope_ref(catalog,scope,EntityRef(kind="character",id=player.id)))
    return BoundReference(node.id,family,operation,ref.version,key,
                          digest([_entity_contract(entity),spec.model_dump(mode="json")]),
                          cap.authority,tuple(sorted(keys)),pair_key)



def bind_dynamic_capability_reference(world, catalog, scope, reference, node_id):
    """Bind one transient N13 capability through the exact N06 authority binder.

    The returned BoundReference is invocation-local evidence only. It is not a
    ProgramDefinition, review receipt, execution token, or persisted authority.
    """
    if not isinstance(reference, dsl.CapabilityRef):
        raise ValueError("N13 typed capability reference required")
    node = dsl.Effect(kind="effect", id=node_id, capability=reference)
    return _bind(world, catalog, scope, node)


def _condition(world,catalog,scope,c):
    package = resolve_world_profile(world.world_bible).rule_package
    def check(ref,kind=None):
        return _scope_ref(catalog,scope,ref,kind)
    if isinstance(c,dsl.Numeric):
        check(c.owner)
        attr = package.attributes.get(c.attribute) if package else None
        if (c.owner.kind not in {"character","faction"} or attr is None
                or attr.kind != "integer" or attr.unit != c.unit
                or (attr.minimum is not None and c.value < attr.minimum)
                or (attr.maximum is not None and c.value > attr.maximum)):
            raise ValueError("N06 numeric condition unit/range mismatch")
    elif isinstance(c,dsl.EntityCondition):
        check(c.entity)
        if (c.predicate == "at_location") != (c.location is not None):
            raise ValueError("N06 entity condition parameter mismatch")
        if c.location is not None:
            check(c.location,"location")
    elif isinstance(c,dsl.Social):
        check(c.actor,"character")
        familiarity = c.predicate == "familiarity_at_least"
        check(c.target,"character" if familiarity else "faction")
        if familiarity != (c.threshold is not None) or c.actor == c.target:
            raise ValueError("N06 social condition parameter mismatch")
    elif isinstance(c,dsl.Knowledge):
        check(c.actor,"character")
    elif isinstance(c,dsl.Environment):
        check(c.location,"location")
        if ((c.predicate=="rule_available") != (c.rule_id is not None)
                or (c.rule_id is not None and (package is None or c.rule_id not in package.actions))):
            raise ValueError("N06 unknown environmental rule")
    elif isinstance(c,dsl.Objective):
        check(c.owner,"character")
        if (c.goal_id is None)==(c.task_id is None):
            raise ValueError("N06 exactly one goal or task reference required")
        if c.goal_id is not None:
            actor = next(a for a in world.world_bible.characters if a.id==c.owner.id)
            if (sum(g.id==c.goal_id for g in actor.goals)!=1
                    or c.status not in {"active","suspended","completed","failed","abandoned"}):
                raise ValueError("N06 unknown owner-qualified objective or goal status")
        elif c.status not in {"open","in_progress","blocked","completed","cancelled"}:
            raise ValueError("N06 invalid task status")
        # A task may be created by a later accepted stage. N07 must check
        # actual task identity, owner and visibility; absence is UNKNOWN.
    # Event references are typed, but future/hidden/pruned events cannot be
    # resolved as known here. N07 must evaluate them with audience and UNKNOWN.


def _normalize(program):
    raw = program.model_dump(mode="json",exclude_none=True)
    raw["nodes"].sort(key=lambda n:n["id"])
    raw["conditions"].sort(key=lambda n:n["id"])
    for node in raw["nodes"]:
        if node["kind"] == "parallel":
            node["required"].sort()
            node["optional"].sort()
    for condition in raw["conditions"]:
        if condition["kind"] in {"and","or"}:
            condition["children"].sort()
    for field in ("scope","audience"):
        raw[field].sort(key=lambda r:(r["kind"],r["id"]))
    return raw


def _compile(world,program,nested,depth):
    if depth > dsl.MAX_DEPTH:
        raise ValueError("N06 nested depth exceeded")
    if not program.provenance.strip():
        raise ValueError("N06 explicit program provenance required")
    catalog = build_legacy_entity_catalog(world)
    scope = {_key(ref) for ref in program.scope}
    audience = {_key(ref) for ref in program.audience}
    _unique([_key(r) for r in program.scope],"scope")
    _unique([_key(r) for r in program.audience],"audience")
    for ref in program.scope:
        _scope_ref(catalog,scope,ref)
    for ref in program.audience:
        _scope_ref(catalog,scope,ref,"character")
    if program.thread_goal is not None:
        goal_owner = program.thread_goal.character_id
        goal_id = program.thread_goal.goal_id
        if _key(EntityRef(kind="character", id=goal_owner)) not in scope:
            raise ValueError("N09 thread-goal owner must be included in program scope")
        owner_rows = [character for character in world.world_bible.characters
                      if character.id == goal_owner]
        if (len(owner_rows) != 1
                or sum(goal.id == goal_id for goal in owner_rows[0].goals) != 1):
            raise ValueError("N09 thread-goal binding must reference one reviewed F7 goal")
    nodes = {n.id:n for n in program.nodes}
    conditions = {c.id:c for c in program.conditions}
    _unique([n.id for n in program.nodes],"node id")
    _unique([c.id for c in program.conditions],"condition id")
    for c in conditions.values():
        _condition(world,catalog,scope,c)
    seen_conditions=set()
    condition_depths={}
    def condition(key,stack):
        if key is None:
            return
        if key not in conditions or key in stack or len(stack)>=dsl.MAX_DEPTH:
            raise ValueError("N06 invalid/cyclic condition reference")
        if key in condition_depths:
            if len(stack)+condition_depths[key]>dsl.MAX_DEPTH:
                raise ValueError("N06 condition depth exceeded")
            return condition_depths[key]
        c=conditions[key]
        seen_conditions.add(key)
        children = c.children if isinstance(c,(dsl.All,dsl.AnyOf)) else [c.child] if isinstance(c,dsl.Not) else []
        _unique(children,"condition edge")
        height=1+max((condition(child,stack+(key,)) for child in children),default=0)
        condition_depths[key]=height
        return height
    condition(program.trigger,())
    condition(program.stop_when,())
    refs={}
    pairs={}
    nested_refs={}
    seen=set()
    def visit(key,stack,parent=None):
        if key not in nodes or key in seen or len(stack)+depth>dsl.MAX_DEPTH:
            raise ValueError("N06 missing, aliased or cyclic node")
        seen.add(key)
        n=nodes[key]
        stack=stack+(key,)
        if isinstance(n,dsl.Effect):
            bound=_bind(world,catalog,scope,n)
            refs[key]=bound
            if bound.pair_key is not None:
                pairs[key]=parent
            return 1,0,len(stack)
        if isinstance(n,dsl.Nested):
            child=nested(n.program_id,depth+len(stack))
            if child.fingerprint!=n.dependency_digest:
                raise ValueError("N06 stale nested dependency")
            child_raw=child.normalized()
            if (not {r["kind"]+":"+r["id"] for r in child_raw["scope"]}.issubset(scope)
                    or not {r["kind"]+":"+r["id"] for r in child_raw["audience"]}.issubset(audience)):
                raise ValueError("N06 nested scope/audience escalation")
            nested_refs[n.program_id]=child.fingerprint
            return child.max_effects,child.max_wait_minutes,len(stack)+child.depth
        if isinstance(n,dsl.Branch):
            condition(n.condition,())
            children=[n.then]+([n.otherwise] if n.otherwise else [])
        elif isinstance(n,dsl.Parallel):
            children=n.required+n.optional
            if len(children)>8:
                raise ValueError("N06 parallel width exceeded")
        elif isinstance(n,dsl.Sequence):
            children=n.children
        else:
            children=[n.child]
            if isinstance(n,dsl.Repeat):
                condition(n.stop_when,())
        _unique(children,"node edge")
        results=[visit(child,stack,n) for child in children]
        effects=sum(r[0] for r in results)
        wait=sum(r[1] for r in results)
        if isinstance(n,dsl.Branch):
            effects=max(r[0] for r in results)
            wait=max(r[1] for r in results)
        elif isinstance(n,dsl.Delay):
            wait+=n.minutes
        elif isinstance(n,dsl.Repeat):
            effects*=n.maximum
            wait=wait*n.maximum+n.interval_minutes*(n.maximum-1)
        if effects>dsl.MAX_EXPANSION or wait>10080:
            raise ValueError("N06 expanded budget exceeded")
        return effects,wait,max(r[2] for r in results)
    effects,wait,tree_depth=visit(program.root,())
    if seen!=set(nodes) or seen_conditions!=set(conditions):
        raise ValueError("N06 unreachable node or condition")
    if effects>program.budget.effects or wait>program.budget.horizon_minutes or tree_depth+depth-1>dsl.MAX_DEPTH:
        raise ValueError("N06 program budget exceeded")
    # Existing V2/V3/V5 mandatory pair is never weakened into two independent
    # effects, optional legs or a newly invented resource/opening pairing.
    for key,parent in pairs.items():
        bound=refs[key]
        if not isinstance(parent,dsl.Parallel) or len(parent.required)!=2 or parent.optional:
            raise ValueError("N06 paired operation requires exact atomic two-leg group")
        if key not in parent.required:
            raise ValueError("N06 pair cannot be optional")
        other=refs.get(next(k for k in parent.required if k!=key))
        if (other is None or bound.pair_key!=other.pair_key
                or {bound.family,other.family}!={"resource","opportunity_task"}):
            raise ValueError("N06 mismatched mandatory pair")
    raw=_normalize(program)
    dependencies=tuple(refs[key] for key in sorted(refs))
    nested_dependencies=tuple(sorted(nested_refs.items()))
    # Pin all non-program authored mechanics and references: changing a rule,
    # provenance, goal or identity invalidates the compiled artifact.
    bible=world.world_bible
    # Use the actual mechanics and canonical authority-relevant identities,
    # not changing prose or generated review report metadata. Bound component
    # parameters and authored provenance are included separately in bindings.
    world_contract={
        # Match the reviewed rule-package normalization, including default
        # fields. Raw JSON spelling is not an authority change.
        "mechanics": (resolve_world_profile(bible).rule_package.model_dump(mode="json")
                      if resolve_world_profile(bible).rule_package is not None else {}),
        "characters":sorted((c.id,sorted(c.faction_ids),sorted(g.id for g in c.goals))
                            for c in bible.characters),
        "factions":sorted(f.id for f in bible.factions),
        "locations":sorted(l.id for l in bible.locations),
        "protagonist":world.protagonist_name,
        "scoped_entities":[_entity_contract(e) for e in
                           sorted(bible.entities,key=lambda e:e.ref.storage_key)
                           if e.ref.storage_key in scope and e.ref.kind!=KIND],
    }
    fingerprint=digest({"compiler_version":1,"program":raw,"world":world_contract,
                        "bindings":[r.__dict__ for r in dependencies],
                        "nested":nested_dependencies})
    return CompiledProgram(program.program_id,json.dumps(raw,ensure_ascii=False,sort_keys=True,
                           separators=(",",":")),fingerprint,dependencies,nested_dependencies,
                           effects,wait,tree_depth)


def definitions(world):
    return tuple(e for e in world.world_bible.entities if CONFIG in e.components or e.ref.kind==KIND)


def compile_world_programs(world):
    """Production review/restore compiler. All definitions, including nested, checked."""
    entries=definitions(world)
    if not entries:
        return ()
    if len(entries)>MAX_PROGRAMS:
        raise ValueError("N06 program capacity exceeded")
    # Review the owning module's cross-definition contracts as well as
    # each bound ref (e.g. duplicate causal IDs or foreign cancellation).
    from app.services import npl_entity_capabilities as item
    from app.services import npl_social_information as social
    from app.services import npl_environment_task as env
    from app.services import npl_constraints_scheduling as schedule
    from app.services import external_resource_grant as grant
    item.validate_lifecycle_definitions(world)
    social.validate_definitions(world)
    env.validate_definitions(world)
    schedule.validate_definitions(world)
    grant.validate_debit_definitions(world)
    programs={}
    for entity in entries:
        if (entity.ref.kind!=KIND or entity.attribute_schema or set(entity.components)!={CONFIG}
                or entity.components[CONFIG].type_id!=CONFIG
                or entity.components[CONFIG].schema_version!=2
                or entity.provenance.source_kind!="creative_addition"
                or not entity.provenance.note.strip()):
            raise ValueError("N06 unreviewed program definition")
        program=dsl.parse_program(entity.components[CONFIG].data)
        if (not isinstance(program,dsl.ProgramDefinition) or program.program_id!=entity.ref.id
                or program.program_id in programs):
            raise ValueError("N06 duplicate or mismatched program identity")
        programs[program.program_id]=program
    cache={}
    def compile_one(key,depth,stack=()):
        if key not in programs or key in stack or depth>dsl.MAX_DEPTH:
            raise ValueError("N06 unknown or cyclic nested program")
        if (key,depth) not in cache:
            cache[key,depth]=_compile(world,programs[key],
                        lambda child,d:compile_one(child,d,stack+(key,)),depth)
        return cache[key,depth]
    compiled = tuple(compile_one(key,1) for key in sorted(programs))
    _activation_plans(world, compiled)
    return compiled


@dataclass(frozen=True)
class ActivationPlan:
    program: CompiledProgram
    reserved: frozenset[tuple[str, str]]
    needs_director: bool
    player_rule: str | None = None
    player_target: str | None = None
    player_node: str | None = None


def _activation_plans(world, compiled):
    """Explicitly reviewed, exclusive ownership of enabled system stages.

    Existing preview-only V2 definitions remain inert. Player-owned entry
    actions require the existing explicit F8 selection; no N09 cursor.
    """
    from app.services.opportunity_rules import protagonist
    by_id = {p.program_id: p for p in compiled}
    enabled = {p.program_id for p in compiled
               if p.normalized().get("execution_mode") == "atomic_stage"}
    player = protagonist(world) if enabled else None
    if enabled and player is None:
        raise ValueError("N08 active program needs a reviewed player observer")
    plans, claimed = [], set()
    for key in sorted(enabled):
        root = by_id[key]
        refs = []
        visited = set()

        def collect(program):
            if program.program_id in visited:
                return
            visited.add(program.program_id)
            if {"kind": "character", "id": player.id} not in program.normalized()["audience"]:
                raise ValueError("N08 active program outside player audience")
            refs.extend(program.dependencies)
            for child_id, fingerprint in program.nested_dependencies:
                child = by_id[child_id]
                if child.fingerprint != fingerprint or child_id in enabled:
                    raise ValueError("N08 nested active program has conflicting ownership")
                collect(child)

        collect(root)
        player_refs = [ref for ref in refs if ref.authority == "reviewed_player"]
        if player_refs and root.max_wait_minutes:
            # The current F3 player action and the complete same-stage graph are
            # one atomic turn. Do not expose a player transfer whose later
            # temporal continuation would require a durable N09/N10 handoff.
            raise ValueError("N08 player entry cannot cross a pending temporal boundary before N09/N10")
        if any(ref.authority not in {"reviewed_system", "reviewed_player"} for ref in refs):
            raise ValueError("N08 unknown execution authority")
        player_rule = player_target = player_node = None
        if player_refs:
            # The existing F3 turn owns exactly one time-bearing player
            # action. A reviewed graph cannot invent a second player action
            # or execute it after a discretionary effect. It may compose
            # arbitrary legal same-stage descendants AFTER that action.
            ast = dsl.ProgramDefinition.model_validate(root.normalized())
            nodes = {n.id: n for n in ast.nodes}
            first = nodes[ast.root]
            if isinstance(first, dsl.Sequence):
                first = nodes[first.children[0]]
            if (len(player_refs) != 1 or not isinstance(first, dsl.Effect)
                    or (first.capability.family, first.capability.operation) != ("resource", "transfer")
                    or not any(r.node_id == first.id and r == player_refs[0] for r in root.dependencies)):
                raise ValueError("N08 player transfer must be the single explicit entry action")
            player_rule, player_target = first.capability.rule_id, first.capability.target.storage_key
            player_node = first.id
            package = resolve_world_profile(world.world_bible).rule_package
            rule = package.actions[player_rule]
            if (rule.label != rule.label.strip() or len(rule.label + "（剧情组合）") > 180
                    or not 0 <= rule.minutes <= 720):
                raise ValueError("N08 unsupported explicit transfer label or time interval")
        sources = {ref.source_key for ref in refs}
        if sources & claimed:
            raise ValueError("N08 active programs share an effect owner")
        claimed.update(sources)
        reserved = frozenset((ref.source_key, ref.operation) for ref in refs)
        needs_director = any((ref.family == "resource" and ref.operation != "transfer")
                             or ref.family == "entity"
                             or (ref.family, ref.operation) == ("opportunity_task", "opportunity_open")
                             for ref in refs)
        plans.append(ActivationPlan(root, reserved, needs_director,
                                    player_rule, player_target, player_node))
    return tuple(plans)


def activation_plans(world):
    return _activation_plans(world, compile_world_programs(world))


def validate_definitions(world):
    compile_world_programs(world)


class ProgramReviewRequired(ValueError):
    """A saved world containing N06 templates needs the existing review receipt."""


def require_program_review(world, review_receipt):
    if definitions(world) and review_receipt is None:
        raise ProgramReviewRequired("N06 saved program requires world review")


def validate_creation(world, review_receipt):
    require_program_review(world, review_receipt)
    validate_definitions(world)


def validate_snapshot(world,state):
    validate_definitions(world)
    # N06 owns immutable definitions only; persisted execution instances
    # require N09's explicit state owner, not arbitrary component data.
    if any(row.ref.kind==KIND or CONFIG in row.components for row in state.entity_states):
        raise ValueError("N06 program definitions cannot own runtime instance state")


def normalize_reviewed_definitions(world):
    """Normalize only newly reviewed V2 definitions; never rewrite V5 history."""
    compiled={p.program_id:p for p in compile_world_programs(world)}
    for entity in definitions(world):
        entity.components[CONFIG].data=compiled[entity.ref.id].normalized()
    return tuple(compiled[key] for key in sorted(compiled))


@dataclass(frozen=True)
class ProgramBinding:
    """Invocation-local compiler result. Not an execution/permission receipt."""
    compiled: CompiledProgram
    snapshot_digest: str
    turn_index: int
    dynamic: bool = False


def bind_dynamic_program(world, state, program):
    """Compile a transient N13 program against live reviewed primitive owners.

    Dynamic programs are never added to WorldBible and never acquire an F5
    review receipt. Their individual references pass the same N06 binder.
    """
    from app.services.opportunity_rules import snapshot_digest
    if not isinstance(program, dsl.ProgramDefinition):
        raise ValueError("N13 typed dynamic program required")
    compiled = _compile(
        world, program,
        lambda *_: (_ for _ in ()).throw(ValueError("N13 nested dynamic programs are unsupported")),
        1,
    )
    return ProgramBinding(compiled, snapshot_digest(state), state.turn_index, True)


def bind_reviewed_program(world, state, program_id, expected_fingerprint=None):
    from app.services.opportunity_rules import snapshot_digest
    matches=[p for p in compile_world_programs(world) if p.program_id==program_id]
    if len(matches)!=1 or (expected_fingerprint is not None
                           and matches[0].fingerprint!=expected_fingerprint):
        raise ValueError("N06 unknown or stale program dependency")
    return ProgramBinding(matches[0],snapshot_digest(state),state.turn_index)


def revalidate_binding(world,state,binding):
    """Require a fresh exact match; never silently rebind a stale proposal."""
    if not isinstance(binding,ProgramBinding):
        raise ValueError("N06 typed invocation binding required")
    if binding.dynamic:
        program = dsl.ProgramDefinition.model_validate(binding.compiled.normalized())
        fresh = bind_dynamic_program(world, state, program)
        if fresh.compiled.fingerprint != binding.compiled.fingerprint:
            raise ValueError("N06 stale dynamic program dependency")
    else:
        fresh=bind_reviewed_program(world,state,binding.compiled.program_id,
                                    binding.compiled.fingerprint)
    if fresh!=binding:
        raise ValueError("N06 stale snapshot binding")
    return fresh
