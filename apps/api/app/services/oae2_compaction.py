"""D10: compact settled organization work within the existing saved-turn CAS.

Current assets and stock remain in their original authority. A compacted
merit base retains the exact signed total and each observer's known total.
No model calls, new database, clock, or archive service.
"""
from collections import Counter
from pydantic import Field, StrictInt, StrictStr
from app.domain.entities import DomainModel, EntityRef, EntityState, EntityDefinition, EntityProvenance, ComponentInstance

MERIT_KIND = "oae_merit_base"
MERIT_STATE = "eden_oae21_merit_base"
KINDS = {MERIT_KIND}
COMPONENTS = {MERIT_STATE}


class MeritBase(DomainModel):
    faction: StrictStr
    actor: StrictStr
    through_turn: StrictInt = Field(ge=1)
    points: StrictInt = 0
    known: dict[StrictStr, StrictInt] = Field(default_factory=dict, max_length=100)


def _id(kind, value):
    from app.services.oae_operations import digest
    return "oae21-" + digest([kind, value])[:40]


def _is_base(row):
    return row.ref.kind in KINDS or bool(COMPONENTS & set(row.components))


def has_base(state):
    return any(_is_base(row) for row in state.entity_states)


def merit_bases(state):
    rows = {}
    if state is None:
        return rows
    for row in state.entity_states:
        if row.ref.kind != MERIT_KIND and MERIT_STATE not in row.components:
            continue
        if (row.ref.kind != MERIT_KIND or set(row.components) != {MERIT_STATE}
                or row.attributes or row.location_ref is not None
                or row.components[MERIT_STATE].schema_version != 1):
            raise ValueError("invalid compacted merit entity")
        value = MeritBase.model_validate(row.components[MERIT_STATE].data)
        key = (value.faction, value.actor)
        if (key in rows or row.ref.id != _id(MERIT_KIND, list(key))
                or value.through_turn > state.turn_index
                or value.known.get(value.actor, 0) != value.points):
            raise ValueError("invalid compacted merit identity or owner knowledge")
        rows[key] = value
    return rows


def points(state, faction, actor, viewer):
    base = merit_bases(state).get((faction, actor))
    return (base.points if viewer is None else base.known.get(viewer, 0)) if base else 0


def runtime_definitions(world, state):
    merit_bases(state)
    return [EntityDefinition(ref=row.ref, name="组织已结算状态基线",
            provenance=EntityProvenance(note="trusted saved-turn OAE compaction"))
            for row in state.entity_states if _is_base(row)]


def validate_snapshot(world, state):
    if any(e.ref.kind in KINDS or COMPONENTS & set(e.components)
           for e in world.world_bible.entities):
        raise ValueError("compacted OAE identity is runtime-only")
    merits = merit_bases(state)
    if not merits:
        return
    people = {c.id for c in world.world_bible.characters}
    factions = {f.id for f in world.world_bible.factions}
    for r in merits.values():
        if r.faction not in factions or not {r.actor, *r.known} <= people:
            raise ValueError("unbound merit base")


def validate_continuation(before, after):
    def rows(state):
        return {r.ref.storage_key: r for r in state.entity_states if _is_base(r)}
    if rows(before) != rows(after):
        raise ValueError("compacted OAE base cannot be supplied by a turn candidate")


def _row(kind, component, key, value):
    return EntityState(ref=EntityRef(kind=kind, id=_id(kind, key)),
        components={component: ComponentInstance(type_id=component,
                    data=value.model_dump(mode="json"))})


def _replace_bases(state, kind, component, values):
    state.entity_states = [r for r in state.entity_states if r.ref.kind != kind]
    for key, value in sorted(values.items()):
        state.entity_states.append(_row(kind, component,
            list(key) if isinstance(key, tuple) else key, value))


def _drop(state, kind, ids):
    state.entity_states = [r for r in state.entity_states
                          if not (r.ref.kind == kind and r.ref.id in ids)]


def _roll(merits, r):
    if not r.merit:
        return
    key = (r.faction, r.actor)
    base = merits.get(key) or MeritBase(faction=r.faction, actor=r.actor,
                                       through_turn=r.turn)
    base.through_turn = max(base.through_turn, r.turn)
    base.points += r.merit
    for viewer in r.audience:
        base.known[viewer] = base.known.get(viewer, 0) + r.merit
    merits[key] = base


def needs_compaction(state):
    from app.services import oae2_opportunity as work, oae2_order_opportunity as orders
    counts = Counter(r.ref.kind for r in state.entity_states)
    return (counts[work.KIND] >= work.MAX_RECEIPTS // 2
            or counts[orders.KIND] >= orders.MAX_RECEIPTS // 2)


def _compact_economy(world, state):
    from app.services import oae2_opportunity as work, oae2_order_opportunity as orders
    from app.services import oae2_campaign as campaign, npl3_orders as book
    from app.services.oae_organization import policies
    from app.services.oae_operations import clock
    now = clock(state)
    configs = policies(world)
    merits = merit_bases(state)
    changed = False
    # A running political plan can consume productive receipts as evidence.
    active_factions = {run[0].faction for run in campaign.histories(state).values()
                       if run[-1].stage not in {"won", "lost", "abandon"}}
    starts, ends = work.history(state)
    if len(starts) + len(ends) >= work.MAX_RECEIPTS // 2:
        drop = set()
        for key, end in ends.items():
            start = starts[key]
            policy = configs.get(start.faction)
            rule = policy.opportunities.get(start.opportunity) if policy else None
            if (not rule or start.faction in active_factions
                    or now - end.minute < rule.cooldown or end.turn >= state.turn_index):
                continue
            _roll(merits, end)
            drop.update((key, work.identity(end)))
        if drop:
            _drop(state, work.KIND, drop)
            changed = True
    starts, ends = orders.history(state)
    if len(starts) + len(ends) >= orders.MAX_RECEIPTS // 2:
        configs_order = orders._configurations(world)
        retired_orders = {}
        drop = set()
        for key, end in ends.items():
            start = starts[key]
            entry = configs_order.get(start.contract)
            if not entry or now - end.minute < entry[3].cooldown or end.turn >= state.turn_index:
                continue
            _roll(merits, end)
            drop.update((key, orders.identity(end)))
            retired_orders.setdefault(start.contract, set()).add(start.order)
        for contract, ids in retired_orders.items():
            entity, spec, fp, *_ = configs_order[contract]
            current = book._book(state, entity, fp)
            if not ids <= {r.id for r in current.records if r.status != "open"}:
                raise ValueError("cannot compact unsettled purchase obligation")
            current.records = [r for r in current.records if r.id not in ids]
            row = EntityState(ref=entity.ref, components={book.STATE: ComponentInstance(
                type_id=book.STATE, data=current.model_dump(mode="json"))})
            state.entity_states = [r for r in state.entity_states if r.ref != entity.ref] + [row]
        if drop:
            _drop(state, orders.KIND, drop)
            changed = True
    if changed:
        _replace_bases(state, MERIT_KIND, MERIT_STATE, merits)


def compact_saved_state(world, original):
    """Use the existing transaction and validated prior state, not caller totals."""
    if not needs_compaction(original):
        return original
    from app.services.npl3_spawn import project_world
    from app.services.oae2_opportunity import merit
    from app.services.state_transition import migrate_world_state
    from app.services.npl3_orders import validate_snapshot as validate_orders
    projected = project_world(world, original)
    state = original.model_copy(deep=True)
    try:
        _compact_economy(projected, state)
        if state == original:
            return original
        before_bases, after_bases = merit_bases(original), merit_bases(state)
        for faction, actor in set(before_bases) | set(after_bases):
            viewers = {None}
            for base in (before_bases.get((faction, actor)), after_bases.get((faction, actor))):
                if base:
                    viewers.update(base.known)
            if any(merit(original,faction,actor,viewer=v) != merit(state,faction,actor,viewer=v)
                   for v in viewers):
                raise ValueError("compaction changed earned or known merit")
        if (state.faction_states != original.faction_states
                or state.entity_attributes != original.entity_attributes):
            raise ValueError("compaction changed actual economic facts")
        validate_orders(projected, state)
        normalized, _ = migrate_world_state(world, state.model_dump(mode="json"))
        if normalized != state:
            raise ValueError("compaction not canonical")
        return normalized
    except (ValueError, TypeError, KeyError, AttributeError, StopIteration):
        import logging
        logging.getLogger(__name__).warning("OAE compaction deferred: retained dependency", exc_info=True)
        return original
