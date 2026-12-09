"""Finite NPL3 parameter slots consumed by the existing F2/F3 rule and URE paths.

No world mutation, arbitrary dotted-path execution, rule permission escalation,
or alternative solver. Unmodified worlds return the identical base package.
"""
from fractions import Fraction
from app.services.rule_engine import ActionRule, DirectedContestActionRule, GradedActionRule, RulePackage, validate_work_binding
from app.services.objective_resolution import ObjectiveCheckSpec, ObjectiveCheckV2Spec, MixedObjectiveCheckSpec, LayeredObjectiveCheckSpec, MAX_CHECK_VALUE
from app.services.npl_resource_capabilities import _protected


def slot_registry(world, package, rule_id):
    from app.services.opportunity_rules import is_opportunity_rule
    from app.services.ure_cohort_initialization import is_cohort_promotion_rule
    rule = package.actions.get(rule_id)
    if rule is None or is_opportunity_rule(world,rule_id) or is_cohort_promotion_rule(world,rule_id):
        return {}
    if type(rule) is DirectedContestActionRule:
        return {f"contest.{side}.{factor}": (10000,0,20000,None)
                for side in ("actor","target")
                for factor in ("organization","command","morale","supply")}
    if (type(rule) not in (ActionRule,GradedActionRule) or rule.requires_target or rule.same_location
            or rule.objective_allocation_gate is not None or rule.objective_contest is not None):
        return {}
    check=rule.objective_check
    if isinstance(check,(MixedObjectiveCheckSpec,LayeredObjectiveCheckSpec)) or type(rule) is GradedActionRule:
        # Only outer reviewed numerical factors; never edit equipment, hard
        # interaction gates, typed scales, channel membership or branch costs.
        if not isinstance(check,ObjectiveCheckV2Spec):
            return {}
        slots={"objective_check.difficulty":(check.difficulty,0,MAX_CHECK_VALUE,check.unit),
               "objective_check.efficiency_bp":(check.efficiency_bp,0,20000,None),
               "objective_check.compatibility_bp":(check.compatibility_bp,0,0 if check.compatibility_bp==0 else 20000,None),
               "objective_check.probability_exponent":(check.probability_exponent,1,4,None)}
        # Preserve the independently reviewed lower grade thresholds.
        lower=max((c.partial_difficulty_ticks for candidate in package.actions.values()
                   if isinstance(candidate,GradedActionRule) for c in candidate.graded_check.channels
                   if c.source_rule_id==rule_id),default=0)
        slots["objective_check.difficulty"]=(check.difficulty,lower,MAX_CHECK_VALUE,check.unit)
        return slots
    if check is not None and type(check) not in (ObjectiveCheckSpec,ObjectiveCheckV2Spec):
        return {}
    protected=_protected(package)
    slots={}
    if rule.objective_work is None and rule.objective_check is None:
        slots["success_percent"]=(rule.success_percent,0,100,None)
    # Modifiers cannot turn a cost into income or a negative effect into a grant.
    if rule.objective_work is None:
        for group in ("costs","success_effects","failure_effects"):
            for index,effect in enumerate(getattr(rule,group)):
                attr=package.attributes[effect.attribute]
                if (effect.role=="actor" and effect.op=="add" and type(effect.value) is int
                        and attr.kind=="integer" and attr.minimum is not None and attr.maximum is not None
                        and effect.attribute not in protected):
                    cap=min(10**9,attr.maximum-attr.minimum)
                    lo,hi=(-cap,0) if group=="costs" else (-cap,0) if effect.value<0 else (0,cap)
                    if lo<=effect.value<=hi:
                        slots[f"{group}.{index}.value"]=(effect.value,lo,hi,attr.unit)
        for index,condition in enumerate(rule.conditions):
            attr=package.attributes[condition.attribute]
            if (condition.role=="actor" and condition.op in {"gte","lte"} and attr.kind=="integer"
                    and attr.minimum is not None and attr.maximum is not None and condition.attribute not in protected):
                slots[f"conditions.{index}.value"]=(condition.value,attr.minimum,attr.maximum,attr.unit)
    if rule.minutes>0 and not (rule.objective_work is not None and rule.objective_work.kind=="progress"):
        slots["minutes"]=(rule.minutes,1,720,None)
    for group in ("objective_check","objective_work_gate"):
        check=getattr(rule,group)
        supported = (type(check) is ObjectiveCheckSpec or
                     group == "objective_check" and type(check) is ObjectiveCheckV2Spec)
        if supported and check.capability_attribute not in protected:
            slots[group+".difficulty"]=(check.difficulty,0,MAX_CHECK_VALUE,check.unit)
            for name in ("efficiency_bp","compatibility_bp"):
                upper=0 if (type(check) is ObjectiveCheckV2Spec and name=="compatibility_bp" and check.compatibility_bp==0) else 20000
                slots[group+"."+name]=(getattr(check,name),0,upper,None)
            if type(check) is ObjectiveCheckV2Spec:
                lower=max((c.partial_difficulty_ticks for candidate in package.actions.values()
                           if isinstance(candidate,GradedActionRule) for c in candidate.graded_check.channels
                           if c.source_rule_id==rule_id),default=0)
                slots[group+".difficulty"]=(check.difficulty,lower,MAX_CHECK_VALUE,check.unit)
                slots[group+".probability_exponent"]=(check.probability_exponent,1,4,None)
    work=rule.objective_work
    if work is not None and not ({work.output_attribute,*(i.attribute for i in work.inputs)}&protected):
        if work.kind=="progress":
            slots["objective_work.base_rate"]=(work.base_rate,0,MAX_CHECK_VALUE,work.output_unit)
            for name in ("efficiency_bp","compatibility_bp"):
                slots["objective_work."+name]=(getattr(work,name),0,20000,None)
        else:
            slots["objective_work.yield_per_batch"]=(work.yield_per_batch,1,MAX_CHECK_VALUE,work.output_unit)
    return slots


def validate_modifier(world,package,spec,modifier):
    if modifier.slot.startswith("system."):
        from app.services.npl31_incentives import validate_modifier as validate_system
        return validate_system(world,spec,modifier)
    from app.services.npl3_effects import _expression
    slots=slot_registry(world,package,modifier.rule_id)
    if modifier.slot not in slots:
        raise ValueError("modifier slot has no registered actual consumer")
    _,_,_,unit=slots[modifier.slot]
    _expression(world,package,spec,modifier.amount,
        unit=None if modifier.mode in {"percent_bp","multiply_bp"} else unit)


def stack(base,lower,upper,entries):
    """Exact integer result: additive, percent sum, independent multipliers,
    winning override, explicit caps; stable priority and identity tie-break."""
    groups={}
    selected=[]
    for key,index,modifier,value in entries:
        rank=(modifier.priority,key,index)
        if modifier.exclusive_group:
            old=groups.get(modifier.exclusive_group)
            if old is None or rank>old[0]:
                groups[modifier.exclusive_group]=(rank,modifier,value)
        else:
            selected.append((rank,modifier,value))
    selected+=list(groups.values())
    selected.sort(key=lambda row:row[0])
    additions=sum(v for _,m,v in selected if m.mode=="add")
    percentage=sum(v for _,m,v in selected if m.mode=="percent_bp")
    if percentage<-10000 or percentage>1000000:
        raise ValueError("percent stack out of bounds")
    value=Fraction(base+additions,1)*Fraction(10000+percentage,10000)
    for _,modifier,n in selected:
        if modifier.mode=="multiply_bp":
            if not 0<=n<=1000000:
                raise ValueError("multiplier outside bound")
            value*=Fraction(n,10000)
    result=value.numerator//value.denominator
    for _,modifier,n in selected:
        if modifier.mode=="override":
            result=n
    caps=[n for _,m,n in selected if m.mode=="min"]
    floors=[n for _,m,n in selected if m.mode=="max"]
    lo=max([lower,*floors]); hi=min([upper,*caps])
    if lo>hi:
        raise ValueError("incompatible modifier bounds")
    return min(hi,max(lo,result))


def project_contest_factors(world,state,package,owners,rule_id,side,bases):
    """Resolve player-owned U05 factor modifiers once per side and bind them to replay evidence."""
    from app.services.npl3_mechanism import configs,cursor_for,effective_owner,expires,evaluate,number,definitions
    registry=slot_registry(world,package,rule_id)
    if type(package.actions.get(rule_id)) is not DirectedContestActionRule:
        raise ValueError("contest factor modifiers require the dedicated U05 action")
    if side not in {"actor","target"}:
        raise ValueError("invalid contest modifier side")
    owner_ids=set(owners)
    entries={name:[] for name in bases}
    evidence={}
    raw=definitions(world,state)
    if not raw or not owner_ids:
        return dict(bases),evidence
    for key,(entity,spec,_,fp) in sorted(configs(world,state).items()):
        if spec.authority!="modifier":
            continue
        matching=[(index,modifier) for index,modifier in enumerate(spec.modifiers or [])
                  if modifier.rule_id==rule_id and modifier.slot.startswith("contest."+side+".")]
        if not matching:
            continue
        cursor=cursor_for(state,entity,fp)
        effective=effective_owner(spec,cursor)
        active=effective in owner_ids and cursor.enabled and not cursor.retired and not expires(spec,cursor,state)
        for index,modifier in matching:
            factor=modifier.slot.rsplit(".",1)[-1]
            if factor not in bases or modifier.slot not in registry:
                raise ValueError("unregistered U05 factor modifier")
            amount=None
            if active:
                amount=number(evaluate(modifier.amount,world,state,effective))
                if abs(amount)>10**9:
                    raise ValueError("contest modifier amount outside bound")
                entries[factor].append((key,index,modifier,amount))
            evidence.setdefault(modifier.slot,[]).append({
                "mechanism_id":key,"fingerprint":fp,"owner_id":effective,
                "cursor":cursor.model_dump(mode="json"),"modifier":modifier.model_dump(mode="json"),
                "active":active,"amount":amount})
    result={}
    for factor,base in bases.items():
        slot=f"contest.{side}.{factor}"
        if slot not in registry or type(base) is not int or not 0<=base<=20000:
            raise ValueError("invalid reviewed contest factor operand")
        result[factor]=stack(base,registry[slot][1],registry[slot][2],entries[factor])
    return result,{slot:sorted(rows,key=lambda row:(row["mechanism_id"],row["modifier"]["priority"]))
                   for slot,rows in evidence.items()}


def _set_registered_leaf(payload,slot,value):
    # Registration is checked before this function; no caller-controlled
    # attribute paths, eval, reflection writes, or arbitrary package keys.
    parts=slot.split(".")
    if len(parts)==1:
        payload[parts[0]]=value
    elif len(parts)==2:
        payload[parts[0]][parts[1]]=value
    else:
        payload[parts[0]][int(parts[1])][parts[2]]=value


def project_package(world,state,package,owner,rule_id,*,graded_source=False):
    original_rule=package.actions.get(rule_id)
    if type(original_rule) is DirectedContestActionRule or (type(original_rule) is GradedActionRule and not graded_source):
        return package
    from app.services.npl3_mechanism import configs,cursor_for,effective_owner,expires,evaluate,number,definitions
    raw=definitions(world,state)
    if not raw or not any(item.components.get("eden_npl3_mechanism") is not None and
            item.components["eden_npl3_mechanism"].data.get("authority")=="modifier" for item in raw):
        return package
    entries={}
    for key,(entity,spec,_,fp) in configs(world,state).items():
        if spec.authority!="modifier":
            continue
        cursor=cursor_for(state,entity,fp)
        if effective_owner(spec,cursor)!=owner or not cursor.enabled or cursor.retired or expires(spec,cursor,state):
            continue
        for index,modifier in enumerate(spec.modifiers):
            if modifier.rule_id!=rule_id or modifier.slot.startswith("system."):
                continue
            amount=number(evaluate(modifier.amount,world,state,owner))
            if abs(amount)>10**9:
                raise ValueError("modifier quantity outside bound")
            entries.setdefault(modifier.slot,[]).append((key,index,modifier,amount))
    if not entries:
        return package
    registry=slot_registry(world,package,rule_id)
    payload=package.actions[rule_id].model_dump(mode="json")
    for slot,values in sorted(entries.items()):
        if slot not in registry:
            raise ValueError("unregistered modifier slot")
        _set_registered_leaf(payload,slot,stack(*registry[slot][:3],values))
    # Evidence describes the authored baseline, not the dynamic runtime value.
    # Leave it on the immutable original; the temporary rule is fully validated.
    payload["objective_parameter_evidence"]=[]
    payload["costs"]=[cost for cost in payload["costs"] if cost["value"]!=0]
    effective=type(original_rule).model_validate(payload)
    actions=dict(package.actions); actions[rule_id]=effective
    projected=package.model_copy(update={"actions":actions})
    projected.validate_references()
    validate_work_binding(projected,effective)
    return projected


def verify_modified_ordinary(world,context,package,request,proposal,result,turn_index):
    """Independently run existing rule solver from the original F3 snapshot."""
    from app.services.action_executor import (_initialize_rule_attributes,_build_mechanics_state,
        _store_mechanics_state,_derive_rule_seed)
    from app.services.rule_engine import RuleActionRequest,execute_action
    detached=context.state.model_copy(deep=True)
    _initialize_rule_attributes(detached,world,package)
    mechanics=_build_mechanics_state(world,detached,context.npc_presence_by_id)
    pure=execute_action(package,mechanics,RuleActionRequest(rule_id=proposal.payload.rule_id,
        actor_id=request.actor_ref.storage_key),seed=_derive_rule_seed(world.id,turn_index,proposal.payload.rule_id))
    _store_mechanics_state(detached,pure.state,package)
    if (pure.status=="blocked" or pure.status!=result.outcome or pure.minutes!=result.consumed_minutes
            or detached!=result.candidate_state):
        raise ValueError("modified ordinary action differs from independent settlement")
