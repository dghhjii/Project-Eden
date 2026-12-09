"""D10: compact settled organization work within the existing saved-turn CAS.

Current assets and stock remain in their original authority. A compacted
merit base retains the exact signed total and each observer's known total.
No model calls, new database, clock, or archive service.
"""
from collections import Counter
from typing import Literal
from pydantic import Field, StrictInt, StrictStr, StrictBool
from app.domain.entities import DomainModel, EntityRef, EntityState, EntityDefinition, EntityProvenance, ComponentInstance

MERIT_KIND = "oae_merit_base"
MERIT_STATE = "eden_oae21_merit_base"
ROSTER_KIND = "oae_roster_base"
ROSTER_STATE = "eden_oae21_roster_base"
KINDS = {MERIT_KIND, ROSTER_KIND}
COMPONENTS = {MERIT_STATE, ROSTER_STATE}


class MeritBase(DomainModel):
    faction: StrictStr
    actor: StrictStr
    through_turn: StrictInt = Field(ge=1)
    points: StrictInt = 0
    known: dict[StrictStr, StrictInt] = Field(default_factory=dict, max_length=100)


class GroupBase(DomainModel):
    root: StrictStr
    parent: StrictStr
    name: StrictStr
    kind: Literal["organization", "department", "faction", "alliance"]
    leader: StrictStr | None = None
    members: list[StrictStr] = Field(default_factory=list, max_length=100)
    created: StrictInt = Field(ge=1)
    additional_offices: dict[StrictStr,StrictStr] = Field(default_factory=dict,max_length=16)
    delegates: dict[StrictStr,StrictStr] = Field(default_factory=dict,max_length=16)


class RosterBase(DomainModel):
    faction: StrictStr
    through_turn: StrictInt = Field(ge=1)
    group: GroupBase | None = None
    closed: StrictBool = False
    added: list[StrictStr] = Field(default_factory=list, max_length=100)
    removed: list[StrictStr] = Field(default_factory=list, max_length=100)
    revoked: list[StrictStr] = Field(default_factory=list, max_length=100)
    offices: dict[StrictStr, StrictStr | None] = Field(default_factory=dict, max_length=100)


def roster_bases(state):
    rows = {}
    if state is None:
        return rows
    for row in state.entity_states:
        if row.ref.kind != ROSTER_KIND and ROSTER_STATE not in row.components:
            continue
        if (row.ref.kind != ROSTER_KIND or set(row.components) != {ROSTER_STATE}
                or row.attributes or row.location_ref is not None
                or row.components[ROSTER_STATE].schema_version != 1):
            raise ValueError("invalid compacted roster entity")
        value = RosterBase.model_validate(row.components[ROSTER_STATE].data)
        if (value.faction in rows or row.ref.id != _id(ROSTER_KIND, value.faction)
                or value.through_turn > state.turn_index):
            raise ValueError("invalid compacted roster identity")
        rows[value.faction] = value
    if len({r.through_turn for r in rows.values()}) > 1:
        raise ValueError("mixed organization base revision")
    return rows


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
    roster_bases(state)
    return [EntityDefinition(ref=row.ref, name="组织已结算状态基线",
            provenance=EntityProvenance(note="trusted saved-turn OAE compaction"))
            for row in state.entity_states if _is_base(row)]


def validate_snapshot(world, state):
    if any(e.ref.kind in KINDS or COMPONENTS & set(e.components)
           for e in world.world_bible.entities):
        raise ValueError("compacted OAE identity is runtime-only")
    merits, rosters = merit_bases(state), roster_bases(state)
    if not merits and not rosters:
        return
    people = {c.id for c in world.world_bible.characters}
    factions = {f.id for f in world.world_bible.factions}
    factions.update(k for k, r in rosters.items() if r.group is not None)
    for r in merits.values():
        if r.faction not in factions or not {r.actor, *r.known} <= people:
            raise ValueError("unbound merit base")
    from app.services.oae_organization import policies
    configs = policies(world)
    for key, r in rosters.items():
        if (key not in factions or not {*r.added, *r.removed, *r.revoked, *r.offices} <= people
                or set(r.added) & set(r.removed)
                or any(v != sorted(set(v)) for v in (r.added, r.removed, r.revoked))):
            raise ValueError("invalid compacted roster")
        if r.group:
            g = r.group
            if (not key.startswith("oae2-org-") or g.root not in factions or g.parent not in factions
                    or g.created > r.through_turn or g.members != sorted(set(g.members))
                    or not set(g.members) <= people or not set(g.additional_offices)<=set(g.members)
                    or g.leader in g.additional_offices or len(set(g.additional_offices.values()))!=len(g.additional_offices)
                    or not set(g.delegates)<=({g.leader}|set(g.additional_offices)) or not set(g.delegates.values())<=factions
                    or (r.closed and (g.members or g.leader or g.additional_offices or g.delegates))
                    or (not r.closed and g.leader not in g.members)):
                raise ValueError("invalid compacted dynamic organization")
        elif (r.closed or key.startswith("oae2-org-") or key not in configs
              or any(v is not None and v not in configs[key].offices for v in r.offices.values())):
            raise ValueError("invalid static roster base")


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
    from app.services import oae2_lifecycle as life, oae2_membership as social
    from app.services import oae2_governance as gov, oae2_campaign as campaign
    from app.services import oae2_authority as authority
    counts = Counter(r.ref.kind for r in state.entity_states)
    return any(counts[k] >= max(1, threshold) for k, threshold in (
        (work.KIND, work.MAX_RECEIPTS // 2), (orders.KIND, orders.MAX_RECEIPTS // 2),
        (life.KIND, life.MAX_RECEIPTS // 2), (social.KIND, social.MAX_RECEIPTS // 2),
        (gov.KIND, gov.MAX_RECEIPTS // 2), (campaign.KIND, campaign.MAX_CAMPAIGNS // 2),
        (authority.KIND, authority.MAX_RECORDS // 2)))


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
    from app.services.actor_evidence import actor_known_events
    starts, ends = work.history(state)
    pinned = set()
    for run in campaign.histories(state).values():
        first = run[0]
        policy = configs.get(first.faction)
        rule = policy.campaign if policy else None
        if (not rule or not rule.resource
                or run[-1].stage in {"won", "lost", "abandon", "submit"}):
            continue
        known = {e.id for e in actor_known_events(state, first.actor)
                 if e.turn_index >= first.turn}
        pinned.update(key for key, end in ends.items()
                      if end.faction == first.faction and end.stage == "success"
                      and end.net > 0 and end.changes.get(rule.resource, 0) > 0
                      and work.identity(end) in known)
    if len(starts) + len(ends) >= work.MAX_RECEIPTS // 2:
        drop = set()
        for key, end in ends.items():
            start = starts[key]
            policy = configs.get(start.faction)
            rule = policy.opportunities.get(start.opportunity) if policy else None
            if (not rule or key in pinned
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


def _compact_politics(world, state):
    from app.services import oae2_lifecycle as life, oae2_membership as social
    from app.services import oae2_governance as gov, oae2_campaign as campaign
    from app.services import oae2_authority as auth
    from app.services.oae_organization import policies
    from app.services.oae_operations import clock
    now = clock(state)
    configs = policies(world)
    # A terminal campaign's projected F6 plan is removed only after the
    # configured retry window and when no remaining durable state pins it.
    runs = campaign.histories(state)
    if len(runs) >= max(1, campaign.MAX_CAMPAIGNS // 2) or len(campaign.records(state)) >= campaign.MAX_RECEIPTS // 2:
        # The plan ID equals its start event ID. F7/NPL/event-memory
        # references to that retained event must not pin a terminal plan.
        # F6 travel is the typed durable consumer of the actual plan ID.
        referenced_plans = {t.plan_id for t in state.npc_travel}
        discard = set()
        for key, run in runs.items():
            p = configs.get(run[0].faction)
            rule = p.campaign if p else None
            if (rule and run[-1].stage in {"won", "lost", "abandon"}
                    and run[-1].turn < state.turn_index
                    and now - run[-1].minute >= rule.retry_minutes
                    and key not in referenced_plans):
                _drop(state, campaign.KIND, {campaign.identity(r) for r in run})
                discard.add(key)
        if discard:
            state.npc_plans = [p for p in state.npc_plans if p.id not in discard]
    runs = campaign.histories(state)
    life_rows, social_rows, gov_rows = life.records(state), social.records(state), gov.records(state)
    motions, _, closed = gov.history(state)
    offers, answers, support, alliances = social.history(state)
    journal = auth.records(state)
    active_grants = auth.active_grants(world, state, configs)
    current_grant = any(r.turn == state.turn_index for r in journal)
    pressure = (len(life_rows) >= life.MAX_RECEIPTS // 2
        or len(social_rows) >= social.MAX_RECEIPTS // 2
        or len(gov_rows) >= gov.MAX_RECEIPTS // 2)
    # Drop permanently invalidated grants before removing their structural
    # evidence; effective grants and pending agreements remain exactly intact.
    rebase = pressure
    if rebase or (not current_grant and len(journal) >= auth.MAX_RECORDS // 2):
        _drop(state, auth.KIND, {auth.identity(r) for r in journal
                               if auth.identity(r) not in active_grants})
    if rebase:
        overlay = {}
        groups, removed, retired = life._replay(world, state, overlay=overlay)
        keys = set(groups) | set(removed) | set(overlay["added"]) | set(overlay["revoked"]) | set(overlay["office_overrides"])
        bases = {}
        for key in sorted(keys):
            g = groups.get(key)
            bases[key] = RosterBase(faction=key, through_turn=state.turn_index,
                group=GroupBase(**{**g, "members":sorted(g["members"])}) if g else None,
                closed=key in retired, added=sorted(overlay["added"].get(key, ())),
                removed=sorted(removed.get(key, ())), revoked=sorted(overlay["revoked"].get(key, ())),
                offices=overlay["office_overrides"].get(key, {}))
        if bases:
            _replace_bases(state, ROSTER_KIND, ROSTER_STATE, bases)
            _drop(state, life.KIND, {life._event_id(r) for r in life_rows})
        else:
            rebase = not life_rows
    # Independent social chains are safe to remove when settled and expired.
    # Real membership changes require a roster base first.
    if len(social_rows) >= social.MAX_RECEIPTS // 2 or rebase:
        drop = set()
        for key, o in offers.items():
            a = answers.get(key)
            p = social.policy_for(world, state, o.faction)
            if a is None:
                if o.expires <= now:
                    drop.add(key)
            elif a.operation == "reject":
                if now >= max(o.expires, a.minute + (p.interval_minutes if p else 1440)):
                    drop.update((key, social.identity(a)))
            elif o.operation == "invite":
                if rebase:
                    drop.update((key, social.identity(a)))
            else:
                pair = tuple(sorted((o.faction, o.other)))
                if alliances.get(pair) != a or a.expires <= now:
                    aid = social.identity(a)
                    drop.update((key, aid))
                    drop.update(social.identity(r) for r in social_rows
                                if r.operation == "end_alliance" and r.offer == aid)
        open_support = {}
        for r in social_rows:
            pair = (r.actor, r.faction)
            if r.operation == "support":
                open_support[pair] = social.identity(r)
            elif r.operation == "withdraw":
                drop.update((open_support.pop(pair), social.identity(r)))
            elif r.operation == "leave" and rebase:
                drop.add(social.identity(r))
        _drop(state, social.KIND, drop)
    if len(gov_rows) >= gov.MAX_RECEIPTS // 2 or rebase:
        pinned = {r.evidence for run in runs.values() for r in run if r.stage == "submit"}
        keys = {key for key, r in closed.items() if key not in pinned
                and (r.status != "passed" or rebase) and r.turn < state.turn_index}
        _drop(state, gov.KIND, {gov.identity(r) for r in gov_rows
                      if (gov.identity(r) if r.kind == "motion" else r.proposal) in keys})


def _political_facts(world, state):
    from app.services.oae2_lifecycle import _replay
    from app.services.oae2_authority import active_grants
    from app.services.oae2_membership import history
    from app.services.oae_operations import clock
    overlay = {}
    groups, removed, closed = _replay(world, state, overlay=overlay)
    from app.services.oae2_governance import history as governance_history
    from app.services.oae2_campaign import histories
    offers, answers, support, alliances = history(state)
    motions, ballots, closed_motions = governance_history(state)
    pending_motions = {k:(v, ballots[k]) for k,v in motions.items() if k not in closed_motions}
    pending_offers = {k:v for k,v in offers.items() if k not in answers and v.expires > clock(state)}
    running_campaigns = {k:v for k,v in histories(state).items()
                         if v[-1].stage not in {"won", "lost", "abandon"}}
    def nonempty(m):
        return {k:v for k,v in m.items() if v}
    return (groups, nonempty(removed), closed,
            {k:nonempty(v) for k,v in overlay.items()},
            active_grants(world,state), support,
            {k:v for k,v in alliances.items() if v.expires > clock(state)},
            pending_motions, pending_offers, running_campaigns)


def _merit_totals(state):
    """Linear aggregation: no repeated journal validation per actor/viewer."""
    from app.services import oae2_opportunity as work, oae2_order_opportunity as orders
    totals = Counter()
    for (faction,actor),base in merit_bases(state).items():
        totals[faction,actor,None] += base.points
        for viewer,value in base.known.items():
            totals[faction,actor,viewer] += value
    for r in [*work.records(state),*orders.records(state)]:
        if r.stage in {"success","failure","delivered"} and r.merit:
            totals[r.faction,r.actor,None] += r.merit
            for viewer in r.audience:
                totals[r.faction,r.actor,viewer] += r.merit
    return {key:value for key,value in totals.items() if value}


def compact_saved_state(world, original):
    """Use the existing transaction and validated prior state, not caller totals."""
    if not needs_compaction(original):
        return original
    from app.services.npl3_spawn import project_world
    from app.services.state_transition import migrate_world_state
    from app.services.npl3_orders import validate_snapshot as validate_orders
    projected = project_world(world, original)
    state = original.model_copy(deep=True)
    try:
        facts = _political_facts(projected, original)
        _compact_economy(projected, state)
        _compact_politics(projected, state)
        if state == original:
            return original
        new_world = project_world(world, state)
        if _political_facts(new_world, state) != facts:
            raise ValueError("compaction changed live organization facts")
        if _merit_totals(original) != _merit_totals(state):
            raise ValueError("compaction changed earned or known merit")
        if (state.faction_states != original.faction_states
                or state.entity_attributes != original.entity_attributes):
            raise ValueError("compaction changed actual economic facts")
        validate_orders(new_world, state)
        normalized, _ = migrate_world_state(world, state.model_dump(mode="json"))
        if normalized != state:
            raise ValueError("compaction not canonical")
        return normalized
    except (ValueError, TypeError, KeyError, AttributeError, StopIteration):
        import logging
        logging.getLogger(__name__).warning("OAE compaction deferred: retained dependency", exc_info=True)
        return original
