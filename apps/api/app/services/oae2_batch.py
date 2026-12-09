"""D12: bounded serial settlement of independent organizations on one F4 turn.

No parallel writes or simulated extra time. The existing F3 consumers each
recheck current stocks, escrow, authority and evidence before acceptance.
"""
from collections import Counter, defaultdict

MAX_BATCH = 4
MAX_WORK_ACTIVE = 16
MAX_ORDER_ACTIVE = 8


def batch_limit(world):
    raw = world.world_bible.mechanics.get("eden_oae_organizations", {})
    explicit = raw.get("economic_batch_size")
    if explicit is not None:
        if type(explicit) is not int or not 1 <= explicit <= MAX_BATCH:
            raise ValueError("invalid organization economic batch size")
        return explicit
    # Old small worlds retain their exact one-stage behavior. Larger reviewed
    # native economies receive the bounded local batch automatically.
    native = [p for k,p in raw.get("organizations", {}).items()
              if not k.startswith(("oae2-org-", "npl3spawn-"))
              and isinstance(p, dict) and (p.get("opportunities") or p.get("order_opportunities"))]
    return MAX_BATCH if len(native) >= 5 else 1


def active_limit(world, maximum, legacy):
    return min(maximum, legacy if batch_limit(world) == 1 else maximum)


def _parties(world, work_rows, order_rows):
    from app.services.npl3_orders import contracts
    if order_rows:
        configs = contracts(world)
    else:
        configs = {}
    for r in work_rows:
        yield r, {r.faction}, {r.actor}
    for r in order_rows:
        spec = configs[r.contract][1]
        yield r, {r.faction, spec.buyer_faction}, {r.actor, spec.buyer_actor}


def used_this_turn(world,state):
    from app.services import oae2_opportunity as work, oae2_order_opportunity as orders
    wr = [r for r in work.records(state) if r.turn == state.turn_index]
    od = [r for r in orders.records(state) if r.turn == state.turn_index]
    factions, actors = set(), set()
    for _, fs, people in _parties(world,wr,od):
        factions.update(fs)
        actors.update(people)
    return len(wr)+len(od), factions, actors


def validate_snapshot(world,state):
    from app.services import oae2_opportunity as work, oae2_order_opportunity as orders
    wr, od = work.records(state), orders.records(state)
    if not wr and not od:
        return
    limit = batch_limit(world)
    turns = Counter()
    factions, actors = defaultdict(set), defaultdict(set)
    for r,fs,people in _parties(world,wr,od):
        turns[r.turn] += 1
        if turns[r.turn] > limit or factions[r.turn] & fs or actors[r.turn] & people:
            raise ValueError("organization economic batch exceeds independent-party budget")
        factions[r.turn].update(fs)
        actors[r.turn].update(people)


def apply_due(world,previous,state,*,scope):
    from app.services.state_transition import StateTransitionService as F3
    limit = batch_limit(world)
    # Legacy worlds preserve the original order priority. In a scaled world,
    # rotate the first lane so recurring orders cannot starve production.
    def order(s):
        return F3.apply_oae2_order_opportunity(world,previous,s)
    def work(s):
        return F3.apply_oae2_opportunity(world,previous,s,scope=scope)
    lanes = (work,order) if limit > 1 and state.turn_index % 2 == 0 else (order,work)
    for _ in range(limit):
        for lane in lanes:
            updated, event = lane(state)
            if event is not None:
                state = updated
                break
        else:
            break
    return state
