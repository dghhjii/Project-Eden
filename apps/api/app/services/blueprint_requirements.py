"""Read-only opening capability diagnostics over existing OAE/URS consumers.

The local starter is intentionally a bounded compiler. A narrative wish is
not a permission, membership or executable rule. Never generate authority
here, and never claim that a future NPC action has already been verified.
"""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Requirement:
    capability: str
    description: str
    provider: str
    entry: str
    dependencies: tuple[str, ...]
    pattern: str
    missing: str


# Domain-neutral capability names; text recognition only requests review.
# The same checks are used for a court, a sect, a club or a company.
REQUIREMENTS = (
    Requirement("autonomous_work", "组织自主分工和工作", "OAE2",
                "oae2_opportunity.candidate_state",
                ("成员", "职责", "工作机会", "投入产出", "排班"),
                r"自治(?:经营|工作|团队)|自主(?:经营|运作|行动|工作)|(?:经营|管理|建立|组织|带领|有|拥有).{0,24}(?:团队|班底|部属|门人|工作人员|社员)|(?:团队|部属|门人|成员).{0,12}(?:分工|独立工作|自主行动|自治)",
                "请审核至少两名实际成员、职责和可执行的工作机会，并配置必要的地点、排班和资源。"),
    Requirement("organization_competition", "组织之间的自主竞争", "OAE2/AME",
                "oae2_politics.proposals_for / ame_market.candidate_state",
                ("两个独立组织", "各自代表", "兼容竞争规则"),
                r"竞争对手|竞争方|对手组织|组织(?:竞争|争夺)|同业竞争",
                "请审核两个独立组织、实际代表和兼容的竞争规则；竞争仍由当前关系、资格和调度决定。"),
    Requirement("market_exchange", "自主销售与市场交易", "AME",
                "ame_market.candidate_state",
                ("合法交易代表", "库存", "有限需求", "结算账户"),
                r"(?:销售|经销|交易)(?:团队|部门|业务)|市场(?:交易|买卖|经营)",
                "请审核交易代表、商品库存、需求和可结算账户；工作交付不能代替实际成交。"),
    Requirement("political_competition", "派系权力竞争", "OAE2",
                "oae2_politics.proposals_for",
                ("独立派系", "合法代表", "竞争规则", "已知关系"),
                r"派系(?:竞争|斗争)|政治(?:竞争|斗争)|争权夺利|朝堂(?:竞争|争权|斗争)|敌对势力",
                "请审核真实派系、代表权限、影响力竞争规则及相关关系；市场交易不能代替政治竞争。"),
    Requirement("governance_election", "组织选举与职位交接", "OAE2/URS",
                "oae2_governance.admissible_motion",
                ("成员", "职位", "表决制度", "合法提案资格"),
                r"推选|改选|选举|竞选|(?:提议|投票|表决).{0,12}(?:任命|负责人|主事|社长|掌门)",
                "请审核成员、职位、表决制度和提案资格；没有合法提案时不能直接更换职位。"),
)
INVESTMENT_REQUIREMENT = Requirement(
    "equity_negotiation", "权益投资商谈", "URS/OAE",
    "urs_transactions.player_choices", ("出资主体", "目标权益", "双方账户", "合法代表"),
    "", "请恢复经过审核的出资主体、目标权益、双方账户和有权代表；未确认的交易不能结算。")
BY_CAPABILITY = {row.capability: row for row in (*REQUIREMENTS, INVESTMENT_REQUIREMENT)}
_REQUEST = re.compile(r"(?:我(?:想|要|希望|打算|准备|计划|愿意)|希望|请|需要|要求|想要|还要|并且要|必须|创建|建立|模拟|设定)")
_OPTIONAL_OR_NEGATED = re.compile(r"不(?:想|要|需要|用|必|考虑|打算|希望)|无需|不要|无须|仅(?:仅)?讨论|只是(?:讨论|询问|了解)|如果|假如|倘若|以后再|可选|也许|暂不|暂时不")


def requested(prompt):
    """Conservatively recognize explicit positive requests.

    Free text is not a comprehensive parser. Ambiguous/conditional mentions
    are not promoted to mandatory setup. Unrecognized wishes remain free
    narrative text; a later explicit edit can configure their native rules.
    """
    result = {}
    explicit = False
    for clause in re.split(r"[，,。！？!?；;\n]+", prompt):
        clause = clause.strip()
        if not clause:
            continue
        if _OPTIONAL_OR_NEGATED.search(clause):
            explicit = False
            continue
        positive = bool(_REQUEST.search(clause))
        inherited = explicit and clause.startswith(("还", "也", "并", "同时", "以及", "另外"))
        explicit = positive or inherited
        if not explicit:
            continue
        for spec in REQUIREMENTS:
            if re.search(spec.pattern, clause):
                result.setdefault(spec.capability, spec)
    from app.services.blueprint_equity import explicit_request
    if explicit_request(prompt):
        result.setdefault(INVESTMENT_REQUIREMENT.capability, INVESTMENT_REQUIREMENT)
    return tuple(result.values())


def _work_candidates(world, state, configs):
    from app.services.oae2_lifecycle import _location, _player, retired
    from app.services.npl3_life import dead
    from app.services.oae2_authority import operation_allowed
    from app.services.oae_organization import organization_roster
    from app.services.oae2_opportunity import (
        _ability, _demand, _request, _score, _stocks, _strategy_goal,
        _strategy_need, _technology_ready, _technology_authorized,
    )
    from app.services.ure_production_batches import probe_production
    from app.services.oae_operations import pause_key
    player = _player(world)
    people = {c.id: c for c in world.world_bible.characters}
    configured = False
    for fid, policy in configs.items():
        members, offices = organization_roster(world, state, fid)
        workers = [actor for actor in sorted(members)
                   if actor != player and actor in people
                   and people[actor].simulation_tier != "background"
                   and actor in offices and not dead(world, state, actor)]
        if len(members) < 2 or not workers or not policy.opportunities:
            continue
        configured = True
        if retired(state, fid) or state.flags.get(pause_key(fid)) == "paused":
            continue
        tech_cache, rights_cache = {}, {}
        for rule in policy.opportunities.values():
            if (not _strategy_need(state, fid, rule, policy.opportunities)
                    or not _technology_ready(state, rule, state.turn_index, tech_cache)):
                continue
            stocks = _stocks(state, fid, rule)
            if not _demand(rule, stocks):
                continue
            for actor in workers:
                ability = _ability(state, actor, rule)
                if (ability is None or ability < rule.minimum_ability
                        or _location(world, state, actor) != rule.location_id
                        or not operation_allowed(world, state, fid, actor, rule.action, debits=rule.inputs)
                        or not _strategy_goal(state, actor, rule)
                        or not _technology_authorized(world, state, rule, fid, actor, state.turn_index, rights_cache)
                        or _score(rule, stocks, ability)[0] <= 0):
                    continue
                if probe_production(_request(rule, stocks, actor, fid, ability)[0]).batches == 1:
                    # A bounded production probe is not a receipt or a
                    # guarantee the NPC will decide to work at this minute.
                    return True, True
    return configured, False


def _market_competition(world, state, *, contested=True):
    """Use the existing finite-market authorization and utility probes.

    This detects an eligible contested opening market, not a sale or a
    guarantee of a future allocation. No projection is committed.
    """
    from app.services import ame_market as ame
    configured = False
    minimum = 2 if contested else 1
    for entity, spec, account, fingerprint in ame.configurations(world, state).values():
        traders = [t for t in spec.traders if t.side == "sell" and t.unit_value is not None]
        if len({t.faction for t in traders}) < minimum:
            continue
        configured = True
        pool = ame._pool(state, entity, spec, fingerprint)
        # A common finite demand/budget, not two independent scripted sales.
        if spec.demand <= 0 or pool.cash <= 0:
            continue
        offers = {}
        for t in traders:
            reps = ame._representatives(world, state, state, entity, t, set())
            if not reps:
                continue
            quantity = min(t.quantity, max(0, ame._goods(state, t.faction, spec)
                       - max(t.stock_target, ame._standing_order_reservations(world, state, t.faction, spec.resource))))
            if quantity:
                offers[t.faction] = (t, reps, quantity)
        if len(offers) < minimum:
            continue
        funded = min(max(0, spec.demand-pool.stock), pool.cash//spec.base_price)
        price = ame._quote(spec, min(spec.demand, pool.stock)+funded,
                           pool.stock+sum(q for _,_,q in offers.values()))
        selected, eligible = set(), {}
        for fid, (t, reps, quantity) in sorted(offers.items()):
            if price < t.limit_price:
                continue
            quantity = min(quantity, (account.maximum-ame._cash(state,fid,spec,account))//price)
            actor, actual = ame._choose(world,state,state,entity,
                [x for x in reps if x.actor not in selected], quantity, spec.resource, price, "sell")
            if actor is not None and actual:
                selected.add(actor.actor)
                eligible[fid] = actual
        capacity = min(max(0, spec.demand-pool.stock), pool.cash//price,
                       spec.stock_capacity-pool.stock)
        if len(eligible) >= minimum and capacity > 0 and (not contested or capacity < sum(eligible.values())):
            return True, True
    return configured, False


def _market_exchange_candidates(world, state, configs):
    return _market_competition(world, state, contested=False)


def _political_competition_candidates(world, state, configs):
    from app.services.oae2_lifecycle import _player, retired
    from app.services.oae2_authority import operation_allowed
    from app.services.oae_organization import organization_roster
    from app.services.npl3_life import dead
    people = {c.id: c for c in world.world_bible.characters}
    player = _player(world)
    configured = []
    for fid, policy in configs.items():
        rule = policy.politics
        if rule is None or not rule.autonomous or retired(state, fid):
            continue
        members, offices = organization_roster(world, state, fid)
        reps = [actor for actor in sorted(members)
                if actor != player and actor in people and actor in offices
                and people[actor].simulation_tier != "background"
                and not dead(world, state, actor)]
        if reps:
            configured.append((fid, rule, reps))
    compatible = False
    for i, (fid, rule, reps) in enumerate(configured):
        for target, other, opponents in configured[i + 1:]:
            if (rule.action, rule.weights, rule.exponent, rule.stake) != (
                    other.action, other.weights, other.exponent, other.stake):
                continue
            compatible = True
            if any(actor != opponent and
                   operation_allowed(world, state, fid, actor, rule.action, target=target, debits={}) and
                   operation_allowed(world, state, target, opponent, other.action, target=fid, debits={})
                   for actor in reps for opponent in opponents):
                # Actual rivalry/knowledge/utility and due-time checks belong
                # to proposals_for; this is eligibility of reviewed channels.
                return True, True
    return compatible, False


def _competition_candidates(world, state, configs):
    market_configured, market_available = _market_competition(world,state)
    if market_available:
        return True, True
    political_configured, political_available = _political_competition_candidates(world,state,configs)
    return market_configured or political_configured, political_available


def _election_candidates(world, state, configs):
    # Reuse the bounded, actor-visible live UI catalogue, including its
    # independent authority probes. Do not enumerate private candidates.
    from app.services.ui_actions import catalogue
    configured = any(p.governance and p.governance.mode == "vote"
                     for p in configs.values())
    if not configured:
        return False, False
    menu = catalogue(world, state, all_information=False, institutions=True)
    for action in menu["actions"]:
        parts = action["command"].split()
        if (len(parts) >= 4 and parts[0] == "组织治理"
                and parts[1] in {"交接", "任命", "罢免"}
                and parts[2] in configs
                and configs[parts[2]].governance
                and configs[parts[2]].governance.mode == "vote"):
            return True, True
    return True, False


def _equity_candidates(world, state, configs):
    from app.services.urs_rights import current_entries
    from app.services.urs_transactions import actor_for
    from app.services.oae2_lifecycle import _player, _location
    player = _player(world)
    declared = {(a.entity_kind, a.entity_id, a.attribute_id): a.value
                for a in world.initial_accounts}
    configured = False
    for _, pool in current_entries(world, state).values():
        if (pool.target.kind != "faction" or pool.mode != "share"
                or "ownership" not in pool.rights or not pool.cash_attribute
                or pool.target.id not in configs):
            continue
        fid, attribute = pool.target.id, pool.cash_attribute
        configured = True
        if (("character", player, attribute) not in declared
                or ("faction", fid, attribute) not in declared
                or type(state.entity_attributes.get("character:" + player, {}).get(attribute)) is not int
                or type(state.entity_attributes.get("faction:" + fid, {}).get(attribute)) is not int):
            continue
        representative = actor_for(world, state, pool, pool.target)
        if (representative and representative != player
                and _location(world, state, representative) == state.current_location_id):
            # A negotiation can begin without fixed price or share count.
            # Only a reviewed term and the existing consent chain can settle.
            return True, True
    return configured, False


_CHECKS = {
    "autonomous_work": _work_candidates,
    "organization_competition": _competition_candidates,
    "political_competition": _political_competition_candidates,
    "market_exchange": _market_exchange_candidates,
    "governance_election": _election_candidates,
    "equity_negotiation": _equity_candidates,
}


def opening_checks(world, state, prompt):
    """Required setup and available entry are distinct from actual execution.

    Only return public, aggregate gaps. Do not expose secret votes, attitudes,
    identities or assets; do not mutate the detached or committed snapshot.
    """
    from app.services.oae_organization import policies
    specs = requested(prompt)
    if not specs:
        return []
    try:
        configs = policies(world)
    except (ValueError, TypeError, KeyError, AttributeError, StopIteration):
        configs = {}
    result = []
    for spec in specs:
        try:
            configured, available = _CHECKS[spec.capability](world, state, configs)
        except (ValueError, TypeError, KeyError, AttributeError, StopIteration):
            configured, available = False, False
        status = "candidate_present" if available else "configured_blocked" if configured else "missing"
        result.append({
            "capability": spec.capability, "description": spec.description,
            "provider": spec.provider, "entry": spec.entry,
            "dependencies": list(spec.dependencies), "required": True,
            "status": status, "authority": "pending_review",
            "execution_verified": False,
            "detail": ("已通过当前审核配置及有限入口预检；尚未发生业务结算。"
                       if available else spec.missing),
        })
    return result
