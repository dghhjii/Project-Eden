"""WCR: detached construction capability checks and bounded recovery candidates.

Nothing here grants runtime authority. Proposed mechanics still pass the existing
WorldReview, rule package, cross-reference and local action catalogue gates.
"""
from copy import deepcopy

CAPABILITIES=("organization","organization_meeting","market","rights","technology","finance","long_projects","recovery")


def recovery_candidates(mechanics):
    """Offer a normal, time-consuming reviewed rule for an exhausted stamina loop.

    Only conventional integer stamina attributes qualify; never synthesize
    monetary, health, cultivation, or arbitrary attribute grants.
    """
    from app.services.rule_engine import ActionRule, AttributeSpec
    out=deepcopy(mechanics)
    attributes=out.get("attributes")
    actions=out.get("actions")
    if not isinstance(attributes,dict) or not isinstance(actions,dict):
        return out,[]
    added=[]
    for key,raw in attributes.items():
        if key not in {"energy","stamina","endurance","vigor"}:
            continue
        try:
            spec=AttributeSpec.model_validate(raw)
        except (ValueError,TypeError):
            continue
        if (spec.kind!="integer" or spec.minimum is None or spec.maximum is None
                or type(spec.default) is not int or spec.maximum<=spec.minimum
                or spec.unit not in (None,"point","points","stamina","energy")):
            continue
        ordinary=[]
        for value in actions.values():
            try:
                ordinary.append(ActionRule.model_validate(value))
            except (ValueError,TypeError):
                continue
        consumed=any(e.attribute==key and e.role=="actor" and e.op=="add"
                     and type(e.value) is int and e.value<0 for rule in ordinary
                     for e in rule.costs+rule.success_effects+rule.failure_effects)
        replenished=any(e.attribute==key and e.role=="actor" and
                        ((e.op=="add" and type(e.value) is int and e.value>0) or
                         (e.op=="set" and type(e.value) is int and e.value>spec.minimum))
                        for rule in ordinary for e in rule.success_effects)
        if not consumed or replenished:
            continue
        amount=min(10,spec.maximum-spec.minimum)
        rule_id="wcr_recover_"+key
        if rule_id in actions or len(actions)>=64:
            continue
        rule=ActionRule(label="休整恢复"+spec.label[:70],minutes=60,success_percent=100,
                        conditions=[{"attribute":key,"role":"actor","op":"lte",
                                     "value":spec.maximum-amount}],
                        success_effects=[{"attribute":key,"role":"actor","op":"add","value":amount}])
        actions[rule_id]=rule.model_dump(mode="json")
        added.append({"action_id":rule_id,"attribute":key,"amount":amount,"minutes":60,
                      "status":"pending_review","reason":"消耗型体力属性缺少可执行恢复规则"})
    return out,added


def capability_coverage(requested,world,*,opening=False,state=None):
    """Read actual detached definitions, not narrative claims or genre names."""
    from app.services import ame_market as ame, urs_rights as urs, oae2_lifecycle as lifecycle
    from app.services.world_profile import resolve_world_profile
    mechanics=world.world_bible.mechanics
    # Require the actual configuration validators, including cross-entity
    # bindings, reviewed provenance and representative authority. A JSON
    # shape that parses is not enough to report a supported capability.
    try:
        roots=lifecycle.configured(world)
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
        roots={}
    try:
        markets=ame.configurations(world)
        market_specs=[entry[1] for entry in markets.values()]
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
        market_specs=[]
    try:
        rights=urs.configurations(world)
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
        rights={}
    from app.services.oae_organization import policies
    try:
        organizations=policies(world)
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
        organizations={}
    package=resolve_world_profile(world.world_bible).rule_package
    native_rules=list(package.actions.values()) if package else []
    _, missing_recovery=recovery_candidates(mechanics)
    # An empty world has no recovery gap only vacuously; it does not
    # satisfy an explicit recovery requirement. Require an actual typed
    # resource with both a consumption path and a replenishment candidate.
    consumed={e.attribute for rule in native_rules
              for e in rule.costs+rule.success_effects+rule.failure_effects
              if e.role=="actor" and e.op=="add" and type(e.value) is int and e.value<0}
    replenished=set()
    if package:
        for rule in native_rules:
            for e in rule.success_effects:
                spec=package.attributes.get(e.attribute)
                if (e.role=="actor" and type(e.value) is int
                    and getattr(spec,"kind",None)=="integer"
                    and ((e.op=="add" and e.value>0)
                         or (e.op=="set" and getattr(spec,"minimum",None) is not None
                             and e.value>spec.minimum))):
                    replenished.add(e.attribute)
    meeting = False
    if "organization_meeting" in requested and organizations:
        # Early construction lacks an opening location and actor state. A
        # configured office pair is only a detached candidate, not permission.
        if not opening and state is None:
            meeting = any(
                any("internal_reform" in policy.offices[office].actions and
                    any(other != actor and "other" in policy.offices[other_office].actions
                        for other, other_office in policy.assignments.items())
                    for actor, office in policy.assignments.items())
                for policy in organizations.values())
        else:
            try:
                from app.services.oae_management import can_convene_opening_meeting
                from app.services.state_engine import create_initial_world_state
                meeting = can_convene_opening_meeting(
                    world, state if state is not None else create_initial_world_state(world))
            except (ValueError, TypeError, KeyError, StopIteration, AttributeError):
                meeting = False
    checks={
        "organization":bool(roots),
        "organization_meeting":meeting,
        "market":bool(market_specs),
        "rights":bool(rights) or any(r.formation_rights for r in roots.values()),
        "technology":any(m.society and (m.society.projects or m.society.knowledge) for m in market_specs),
        "finance":any(m.credit is not None or m.cash_flows for m in market_specs),
        "long_projects":any(getattr(r,"objective_work",None) is not None for r in native_rules)
            or any(m.society and m.society.projects for m in market_specs)
            or any(p.opportunities or p.order_opportunities for p in organizations.values()),
        "recovery":bool(consumed & replenished) and not missing_recovery,
    }
    return [{"capability":key,"status":"candidate_present" if checks[key] else "missing",
             "authority":"pending_review"} for key in dict.fromkeys(requested) if key in checks]



def requirement_coverage(intent, world, *, opening=False, state=None):
    """Map proposed requirements to validated candidate families, not receipts.

    A family match cannot prove a specific scenario, entry or consent. An
    unmapped request stays explicit. Legacy tasks retain their family coverage.
    """
    requirements = intent.get("requirements", [])
    requested = [*intent.get("capabilities", []),
                 *(row["capability"] for row in requirements if row.get("capability"))]
    coverage = capability_coverage(requested, world, opening=opening, state=state)
    by_capability = {row["capability"]: row["status"] for row in coverage}
    # An explicit ordinary-action reference is a draft binding only. Re-read
    # the validated package on each edit so removal invalidates old coverage.
    actions = {}
    if any(row.get("action_id") for row in requirements):
        from app.services.world_profile import validated_rule_package
        try:
            package = validated_rule_package(world.world_bible)
            actions = package.actions if package else {}
        except (ValueError, TypeError, KeyError):
            pass
    checks = []
    for row in requirements:
        capability = row["capability"]
        status = ("unmapped" if capability is None
                  else by_capability.get(capability, "missing"))
        if capability is None and row.get("action_id"):
            from app.services.rule_engine import ActionRule
            rule = actions.get(row["action_id"])
            present = (type(rule) is ActionRule and not rule.requires_target
                       and rule.success_percent > 0 and any(
                           effect.role == "actor" and effect.op == "add"
                           and type(effect.value) is int and effect.value != 0
                           for effect in rule.costs + rule.success_effects))
            status = "candidate_present" if present else "missing"
        checks.append({**row, "status": status, "authority": "pending_review",
                       "execution_verified": False})
    return coverage, checks


def native_examples():
    """Compact illustrative contracts; replace every example ID/value in context.

    Schema validation and actual cross-references remain the source of truth.
    """
    from app.services import ame_market as ame, urs_rights as urs, oae2_lifecycle as life
    from app.services.oae_organization import CONFIG as OAE
    return {
        "organization":{"mechanics_key":OAE,"data":{"version":1,"organizations":{"org_a":{
            "offices":{"manager":{"title":"负责人","actions":["internal_reform","trade"]}},
            "assignments":{"person_a":"manager"}}}}},
        "autonomous_work":{"merge_into":"existing organization policy; use existing faction resources, named member offices and location",
            "opportunities":{"work_a":{"title":"满足短缺需求","action":"other",
                "location_id":"region_a","minutes":60,"cooldown":120,
                "inputs":{"raw_material":2},"outputs":{"product":5},"demand":{"product":60},
                "values":{"raw_material":1,"product":3},"standard_weight":100,"failure_weight":0}},
            "merit":{"nomination_minimum":10,"report_to_members":True}},
        "formation":{"mechanics_key":life.CONFIG,"data":{"roots":{"org_a":{
            "kinds":["organization"],"autonomous":False,"interval_minutes":1440,
            "max_children":4,"transferable_attributes":["money"],
            "formation_rights":{"kind":"organization","rights":["ownership","revenue"],
                "mode":"share","initial_units":100,"representative_office":"manager",
                "resource_attribute":"money","initial_amount":5,"reserve":10,
                "resource_action":"internal_reform"}}}}},
        "market":{"ref":{"kind":ame.KIND,"id":"market_a"},"name":"市场","provenance":{"source_kind":"creative_addition","note":"待审核市场配置示例"},
            "components":{ame.CONFIG:{"type_id":ame.CONFIG,"schema_version":1,
                "data":{"resource":"goods","cash_attribute":"money","period_minutes":1440,
                    "initial_cash":100,"initial_stock":20,"stock_capacity":100,"cash_capacity":1000,
                    "demand":6,"base_price":2,"min_price":1,"max_price":4,
                    "traders":[{"faction":"org_a","actor":"person_a","side":"sell","quantity":3,"limit_price":1}]}}}},
        "rights":{"ref":{"kind":urs.KIND,"id":"rights_a"},"name":"权益","provenance":{"source_kind":"creative_addition","note":"待审核权益配置示例"},
            "components":{urs.CONFIG:{"type_id":urs.CONFIG,"schema_version":1,
                "data":{"target":{"kind":"faction","id":"org_a"},"mode":"share",
                    "rights":["ownership","revenue","vote"],"issued_units":100,
                    "holders":[{"holder":{"kind":"character","id":"person_a"},"units":100}],
                    "transfer_rule":"consent"}}}},
        "technology":{"background":{"production":30},"society":{"region_id":"region_a","carrying_capacity":200,
            "household_need_bp":1000,"cohorts":[{"id":"population","initial":100}],
            "knowledge":{"material_per_period":4,"materials_required":8,"yield_bonus_bp":5000}}},
        "finance":{"credit":{"faction":"org_a","actor":"person_a","principal":10,
            "draw_below_cash":21,"interest_bp":2000,"delay_periods":1,"installment":7}},
    }


def validate_initial_accounts(world):
    """Only reviewed ordinary integer monetary attributes, exact initial entities."""
    from app.services.director_system_context import monetary_attributes
    from app.services.world_profile import validated_rule_package
    from app.services.rule_engine import protected_layered_keys
    if not world.initial_accounts:
        return
    package=validated_rule_package(world.world_bible)
    allowed=monetary_attributes(world)
    protected=protected_layered_keys(package)
    refs={"character":{c.id for c in world.world_bible.characters},
          "faction":{f.id for f in world.world_bible.factions}}
    seen=set()
    for row in world.initial_accounts:
        key=(row.entity_kind,row.entity_id,row.attribute_id)
        if (key in seen or row.entity_id not in refs[row.entity_kind]
                or row.attribute_id not in allowed or row.attribute_id in protected):
            raise ValueError("invalid, duplicate or protected initial account")
        allowed[row.attribute_id].check(row.value)
        if row.value<0:
            raise ValueError("negative opening monetary account")
        seen.add(key)


def apply_initial_accounts(world,state):
    """Only called from fresh initialization, before native market/right setup."""
    validate_initial_accounts(world)
    for row in world.initial_accounts:
        state.entity_attributes[row.entity_kind+":"+row.entity_id][row.attribute_id]=row.value


def opening_account_issues(world):
    """Do not treat a positive shared default as intentional player-only wealth."""
    from app.services.director_system_context import monetary_attributes
    specs=monetary_attributes(world)
    rows=world.initial_accounts
    refs={("character",c.id) for c in world.world_bible.characters}|{("faction",f.id) for f in world.world_bible.factions}
    issues=[]
    for key,spec in specs.items():
        if spec.default<=0 or len(refs)<2:
            continue
        covered={(r.entity_kind,r.entity_id) for r in rows if r.attribute_id==key}
        if refs-covered:
            issues.append("正数货币默认值会分配给所有未单独配置的初始实体: "+key)
    return issues[:8]
