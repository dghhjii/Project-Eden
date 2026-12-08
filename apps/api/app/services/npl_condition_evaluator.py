"""N07: read-only three-valued conditions and actual branch selection.

The observer is an explicit trusted actor, not a free-form model role. UNKNOWN
never authorizes either branch. All decisions pin N06's exact reviewed binding;
N08 must rebind after every accepted effect, not reuse a stale decision.
"""
from dataclasses import dataclass
from enum import Enum
from operator import eq, ne, lt, le, gt, ge

from app.domain import narrative_dsl as dsl
from app.domain.entities import EntityRef
from app.services import npl_dsl_compiler as compiler
from app.services import opportunity_rules as op
from app.services import npl_entity_capabilities as item
from app.services import npl_social_information as social
from app.services import npl_environment_task as env
from app.services import npl_constraints_scheduling as schedule
from app.services.action_preconditions import (
    build_action_validation_context, _current_location_for_ref,
)
from app.services.world_profile import resolve_world_profile


class Truth(str, Enum):
    TRUE = "true"
    FALSE = "false"
    UNKNOWN = "unknown"


T, F, U = Truth.TRUE, Truth.FALSE, Truth.UNKNOWN
COMPARE = {"eq":eq,"ne":ne,"lt":lt,"le":le,"gt":gt,"ge":ge}


def truth(value):
    return T if value else F


def negate(value):
    return {T:F,F:T,U:U}[value]


def all_of(values):
    values = tuple(values)
    return F if F in values else U if U in values else T


def any_of(values):
    values = tuple(values)
    return T if T in values else U if U in values else F


@dataclass(frozen=True)
class BranchDecision:
    program_id: str
    fingerprint: str
    snapshot_digest: str
    observation_world_digest: str
    turn_index: int
    observer_id: str
    node_id: str
    status: str
    selected_node_id: str | None
    condition: Truth | None


class Evaluation:
    """Invocation-local read view. Never returns raw hidden values or evidence IDs."""
    def __init__(self, world, state, binding, observer_id):
        compiler.revalidate_binding(world,state,binding)
        self.binding = binding
        # N06's mechanical fingerprint need not include every read dependency
        # (e.g. daily schedules). Pin the full world for N07 proof freshness.
        self.observation_world_digest=compiler.digest(world.model_dump(mode="json"))
        self.program = dsl.ProgramDefinition.model_validate(binding.compiled.normalized())
        observer = EntityRef(kind="character",id=observer_id)
        if observer not in self.program.audience:
            raise ValueError("N07 observer outside reviewed audience")
        self.ctx = build_action_validation_context(world,state)
        self.world = self.ctx.world
        self.state = self.ctx.state
        self.observer = observer
        if observer_id not in self.ctx.characters_by_id:
            raise ValueError("N07 unknown observer")
        self.player = op.protagonist(self.world)
        self.is_player = self.player is not None and self.player.id==observer_id
        self.conditions = {c.id:c for c in self.program.conditions}
        self.nodes = {n.id:n for n in self.program.nodes}
        self.package = resolve_world_profile(self.world.world_bible).rule_package
        self.memo = {}

    def _event(self,key):
        event = self.ctx.events_by_id.get(key)
        if (event is None or event.turn_index>self.state.turn_index
                or (event.day_index-1)*1440+event.minute_of_day>op.clock(self.state)
                or self.observer.id not in event.known_by_character_ids):
            return None
        return event

    def _known(self,key,*,disclosure=False):
        if self._event(key) is not None:
            return T
        if not disclosure:
            return U
        # Only an explicit accepted N03 reveal/transmit can disclose the
        # subject. A generic causal successor or shared location cannot.
        subject=self.ctx.events_by_id.get(key)
        if (subject is None or subject.turn_index>self.state.turn_index
                or (subject.day_index-1)*1440+subject.minute_of_day>op.clock(self.state)):
            return U
        social.validate_snapshot(self.world,self.state)
        for entity in social.definitions(self.world):
            _,spec,digest=social.config_for(self.world,entity.ref.storage_key)
            if (spec.operation not in {"reveal","transmit"} or spec.subject_event_id!=key
                    or spec.target_id!=self.observer.id or spec.actor_id not in subject.known_by_character_ids):
                continue
            row=social._row(self.world,self.state,entity,digest)
            if row is None:
                continue
            receipt=self._event(row.components[social.STATE].data["receipt_id"])
            if (receipt is not None and receipt.event_type=="story_event"
                    and receipt.actor_ref==EntityRef(kind="character",id=spec.actor_id)
                    and set(receipt.known_by_character_ids)=={spec.actor_id,spec.target_id}
                    and len(receipt.known_by_character_ids)==2
                    and key in receipt.caused_by_event_ids
                    and subject.turn_index<=receipt.turn_index
                    and (subject.day_index,subject.minute_of_day)<=(receipt.day_index,receipt.minute_of_day)):
                retained_source=self.ctx.events_by_id.get(spec.source_event_id)
                if retained_source is not None and (
                    retained_source.event_type!="npc_interaction"
                    or retained_source.actor_ref!=EntityRef(kind="character",id=spec.actor_id)
                    or EntityRef(kind="character",id=spec.target_id) not in retained_source.target_refs
                    or not {spec.actor_id,spec.target_id}.issubset(
                        set(retained_source.participant_character_ids)&set(retained_source.known_by_character_ids))
                    or retained_source.turn_index!=receipt.turn_index
                    or spec.source_event_id not in receipt.caused_by_event_ids
                ):
                    continue
                return T
        return U

    def _own(self,ref):
        return ref==self.observer

    def _visible_position(self,ref):
        # Own position is authoritative; other characters are observable only
        # when co-present. Missing/remote/travelling positions are unknown.
        pos = _current_location_for_ref(self.ctx,ref)
        own = _current_location_for_ref(self.ctx,self.observer)
        return pos if self._own(ref) or (pos is not None and own==pos) else None

    def _entity(self,c):
        ref=c.entity
        definition=self.ctx.entities_by_key.get(ref.storage_key)
        if definition is None:
            return U
        if ref.kind=="character":
            pos=self._visible_position(ref)
            if pos is None and not self._own(ref):
                return U
            if c.predicate=="exists":
                return T
            if c.predicate=="available":
                return T if pos is not None else U
            return truth(pos==c.location.id) if pos is not None else U
        if ref.kind=="faction":
            char=self.ctx.characters_by_id[self.observer.id]
            # Existing membership is the only supported private-faction
            # visibility evidence; a catalog row alone grants no knowledge.
            if c.predicate=="exists" and ref.id in char.faction_ids:
                return T
            return U
        if ref.kind=="location":
            # Authored geography is static; entry availability has its own
            # environmental predicate, and a location is not a moving actor.
            return T if c.predicate=="exists" else U
        if ref.kind=="item" and item.CONFIG in definition.components:
            # The actual N02 visibility contract is player-local. Absent
            # items are FALSE only at their reviewed location for that player.
            _,spec,_=item.config_for(self.world,ref.id)
            if not self.is_player or self.state.current_location_id!=spec.location_id:
                return U
            item.validate_lifecycle_snapshot(self.world,self.state)
            active=item.available(self.world,self.state,ref.id)
            if c.predicate in {"exists","available"}:
                return truth(active)
            return truth(active and c.location.id==spec.location_id)
        # Catalog definitions alone are not proof that an extension entity
        # currently exists in the observable world.
        return U

    def _social(self,c):
        if not self._own(c.actor):
            return U
        if c.predicate=="familiarity_at_least":
            matches=[r for r in self.state.npc_relationships
                     if (r.source_character_id,r.target_character_id)==(c.actor.id,c.target.id)]
            if len(matches)!=1:
                return U
            row=matches[0]
            if row.last_updated_turn>self.state.turn_index:
                return U
            evidence=self._event(row.last_event_id) if row.last_event_id else None
            if ((row.last_updated_turn>0 and evidence is None)
                    or (row.last_event_id and (evidence is None or evidence.turn_index>row.last_updated_turn))):
                return U
            return truth(row.familiarity>=c.threshold)
        char=self.ctx.characters_by_id[c.actor.id]
        rows=[r for r in self.state.faction_states if r.faction_id==c.target.id]
        if len(rows)!=1:
            return U
        row=rows[0]
        if row.last_updated_turn>self.state.turn_index:
            return U
        static=c.target.id in char.faction_ids
        if static:
            return T if char.id in row.member_character_ids else U
        social.validate_snapshot(self.world,self.state)
        member=social.reviewed_member(self.world,self.state,c.target.id,char.id)
        if c.predicate=="member":
            if char.id in row.member_character_ids and not member:
                return U
            return truth(member)
        # A missing retained delegation proof is not a negative fact that
        # can be inverted by NOT. Keep it UNKNOWN for representative checks.
        if not social.dynamic_member(self.world,self.state,c.target.id,char.id):
            return U
        known_roles=set()
        for entity in social.definitions(self.world):
            _,spec,digest=social.config_for(self.world,entity.ref.storage_key)
            if (spec.operation not in {"membership_change","authority_change"}
                    or spec.faction_id!=c.target.id or spec.target_id!=char.id):
                continue
            accepted=social._row(self.world,self.state,entity,digest)
            if accepted is not None and self._event(accepted.components[social.STATE].data["receipt_id"]) is not None:
                known_roles.add(spec.operation)
        return T if known_roles=={"membership_change","authority_change"} else U

    def _environment(self,c):
        # N04/N05 restriction evidence is expressly player-known, not
        # globally disclosed to every NPC. Only the player at that location
        # may use absence/presence of an environmental restriction.
        if not self.is_player or self.state.current_location_id!=c.location.id:
            return U
        env.validate_snapshot(self.world,self.state)
        schedule.validate_snapshot(self.world,self.state)
        if c.predicate=="entry_available":
            return truth(env.location_available(self.world,self.state,c.location.id))
        if self.package is None or c.rule_id not in self.package.actions:
            return U
        return truth(env.rule_available(self.world,self.state,c.rule_id,c.location.id)
                     and schedule.rule_available(self.world,self.state,c.rule_id,c.location.id))

    def _objective(self,c):
        if not self._own(c.owner):
            return U
        if c.goal_id is not None:
            rows=[g for g in self.state.npc_goals if (g.character_id,g.goal_id)==(c.owner.id,c.goal_id)]
            if len(rows)!=1 or rows[0].last_updated_turn>self.state.turn_index:
                return U
            row=rows[0]
            evidence=self._event(row.last_event_id) if row.last_event_id else None
            if ((row.last_updated_turn>0 and evidence is None)
                    or (row.last_event_id and (evidence is None or evidence.turn_index>row.last_updated_turn))):
                return U
        else:
            rows=[t for t in self.state.tasks if t.id==c.task_id]
            if (len(rows)!=1 or c.owner.id not in rows[0].owner_character_ids
                    or rows[0].updated_turn>self.state.turn_index):
                return U
            row=rows[0]
            evidence=[self._event(e) for e in row.related_event_ids]
            if (row.updated_turn>0 or row.related_event_ids) and not any(
                e is not None and e.turn_index==row.updated_turn for e in evidence
            ):
                return U
        return truth(row.status==c.status)

    def _leaf(self,c):
        if isinstance(c,dsl.Numeric):
            if not self._own(c.owner) or self.package is None:
                return U
            attr=self.package.attributes.get(c.attribute)
            if attr is None or attr.kind!="integer" or attr.unit!=c.unit:
                return U
            value=self.state.entity_attributes.get(c.owner.storage_key,{}).get(c.attribute)
            if type(value) is not int:
                return U
            attr.check(value)
            return truth(COMPARE[c.comparison](value,c.value))
        if isinstance(c,dsl.GameTime):
            return truth(COMPARE[c.comparison](op.clock(self.state),c.minute))
        if isinstance(c,dsl.EntityCondition):
            return self._entity(c)
        if isinstance(c,dsl.Social):
            return self._social(c)
        if isinstance(c,dsl.Knowledge):
            return self._known(c.event_id,disclosure=True) if self._own(c.actor) else U
        if isinstance(c,dsl.Environment):
            return self._environment(c)
        if isinstance(c,dsl.Objective):
            return self._objective(c)
        if isinstance(c,dsl.Causal):
            # Existence of an accepted retained occurrence, not the truth of
            # its narrative claim and not a guessed transitive cause.
            return self._known(c.event_id)
        return U

    def evaluate(self,key):
        if key not in self.conditions:
            raise ValueError("N07 unknown condition")
        if key not in self.memo:
            c=self.conditions[key]
            if isinstance(c,dsl.All):
                result=all_of(self.evaluate(k) for k in c.children)
            elif isinstance(c,dsl.AnyOf):
                result=any_of(self.evaluate(k) for k in c.children)
            elif isinstance(c,dsl.Not):
                result=negate(self.evaluate(c.child))
            else:
                try:
                    result=self._leaf(c)
                except (ValueError,TypeError,KeyError):
                    result=U
            self.memo[key]=result
        return self.memo[key]

    def decide(self,node_id=None, *, check_trigger=True):
        """Select actual next branch; never simulate sequence or effect execution."""
        key=node_id or self.program.root
        if key not in self.nodes:
            raise ValueError("N07 unknown node")
        def result(status,selected=None,value=None):
            return BranchDecision(self.program.program_id,self.binding.compiled.fingerprint,
                                  self.binding.snapshot_digest,self.observation_world_digest,self.binding.turn_index,
                                  self.observer.id,key,status,selected,value)
        if self.program.stop_when:
            stop=self.evaluate(self.program.stop_when)
            if stop!=F:
                return result("stopped" if stop==T else "unknown",value=stop)
        if check_trigger and self.program.trigger:
            trigger=self.evaluate(self.program.trigger)
            if trigger!=T:
                return result("waiting" if trigger==F else "unknown",value=trigger)
        node=self.nodes[key]
        if not isinstance(node,dsl.Branch):
            return result("ready",key)
        value=self.evaluate(node.condition)
        if value==U:
            return result("unknown",value=U)
        selected=node.then if value==T else node.otherwise
        return result("selected" if selected is not None else "no_op",selected,value)


def select_branch(world,state,binding,observer_id,node_id=None):
    """N08-facing exact snapshot branch selection, with no execution authority."""
    return Evaluation(world,state,binding,observer_id).decide(node_id)


def verify_decision(world,state,binding,decision,*,observer_id,node_id=None):
    if not isinstance(decision,BranchDecision):
        raise ValueError("N07 typed branch decision required")
    expected=select_branch(world,state,binding,observer_id,node_id)
    if expected!=decision:
        raise ValueError("N07 stale or forged branch decision")
    return expected


def player_preview(world,state,program_id):
    """Actual read-only player consumer. NPC-only programs are not exposed."""
    player=op.protagonist(world)
    if player is None:
        raise ValueError("N07 player unavailable")
    binding=compiler.bind_reviewed_program(world,state,program_id)
    decision=select_branch(world,state,binding,player.id)
    # Do not publish a raw condition graph, private branch values, actor
    # evidence, or proof hash through a player-facing endpoint.
    return {"program_id":decision.program_id,"revision":decision.turn_index,
            "status":decision.status,"selected_node_id":decision.selected_node_id}
