"""NPL3-04: read-only mechanism catalogue, typed proposals and explicit confirmation.

Uses the existing JEV decision port, budget/preview ledger and F3 upsert.
No provider result is executed. Offers are revision-bound and process-local.
"""
from dataclasses import dataclass
from secrets import token_hex
from threading import RLock
from typing import Literal
import json,re

from pydantic import Field,StrictStr
from app.domain.entities import DomainModel
from app.schemas import WorldDefinition,WorldState
from app.compat.legacy_runtime import RUNTIME_PROJECTION_FIELDS
from app.services import npl3_mechanism as m
from app.services.world_profile import resolve_world_profile
from app.services.budget_manager import check_runtime_budget
from app.services.jev_port import prepare_jev_batch

MAX_OFFERS=64
_OFFERS={}
_CACHE={}
_LOCK=RLock()
QUESTION="mechanism_configuration"


class DesignInput(DomainModel):
    action: Literal["create","edit"]="create"
    key: StrictStr=Field(pattern=r"^[A-Za-z0-9_-]{1,48}$")
    text: StrictStr=Field(min_length=1,max_length=1000)
    presentation: m.Presentation | None=None
    request_id: StrictStr|None=Field(default=None,min_length=1,max_length=96)


class EphemeralDesignInput(DesignInput):
    world: WorldDefinition
    world_state: WorldState=Field(default_factory=WorldState)


@dataclass
class DesignResult:
    command: m.ConfigurationCommand|None=None
    status: str="unsupported"
    explanation: str="当前没有符合现有能力的配置。"
    differences: tuple=()
    model: str="local-rule-engine"
    usage: dict|None=None
    estimated_cost_usd: float|None=None


def _world(world,state):
    from app.services.npl3_spawn import project_world
    return project_world(world,state)


def _snapshot(world,state):
    return m.digest([_world(world,state).model_dump(mode="json"),
                     state.model_dump(mode="json",exclude=RUNTIME_PROJECTION_FIELDS)])


def _scope(scope):
    if scope[0]=="saved":
        from app.database import get_database_generation
        return ("saved",scope[1],get_database_generation())
    return ("ephemeral","ephemeral")


def _bounded_put(mapping,key,value):
    with _LOCK:
        if len(mapping)>=MAX_OFFERS:
            mapping.pop(next(iter(mapping)),None)
        mapping[key]=value


def catalogue(world,state):
    world=_world(world,state)
    owner=m.player(world)
    package=resolve_world_profile(world.world_bible).rule_package
    if owner is None or package is None:
        return None
    from app.services.npl_resource_capabilities import _protected
    from app.services.npl3_modifiers import slot_registry
    attrs={key:{"label":a.label,"unit":a.unit,"minimum":a.minimum,"maximum":a.maximum}
           for key,a in package.attributes.items() if a.kind=="integer" and a.minimum is not None
           and a.maximum is not None and key not in _protected(package)}
    from app.services.npl3_automation import supported_rule
    rules={key:{"label":rule.label,"modifier_slots":slot_registry(world,package,key),
                "automation_eligible":supported_rule(world,package,key)}
           for key,rule in package.actions.items()}
    # Only declared capability metadata and player-visible identifiers.
    # Do not send source facts, hidden NPC attributes or arbitrary components.
    from app.services.npl3_orders import contracts
    from app.services.npl3_spaces import spaces
    from app.services.npl3_life import policies as life_policies
    from app.services.npl3_insight import grants as insight_grants
    from app.services.npl3_spawn import templates as spawn_templates,SLOT_PREFIX
    from app.services.npl3_effects import templates as asset_templates,owned_assets
    from app.services.oae_organization import permitted,policies
    from app.services.actor_evidence import actor_known_events
    reviewed=[]
    for key,(entity,spec,_) in sorted(contracts(world).items()):
        if spec.seller_actor==owner and permitted(world,state,spec.seller_faction,owner,"trade"):
            reviewed.append({"id":key,"kind":"purchase_contract","name":entity.name,
                "operations":["order_open","order_deliver","order_cancel"],
                "seller_faction":spec.seller_faction,"goods":spec.goods,
                "unit_price":spec.unit_price,"max_quantity":spec.max_quantity,
                "buyer_authorized":permitted(world,state,spec.buyer_faction,spec.buyer_actor,"trade")})
    for key,(entity,spec,_) in sorted(spaces(world).items()):
        if spec.owner_id==owner:
            reviewed.append({"id":key,"kind":"private_space","name":entity.name,"capacity":spec.capacity,
                "location_id":spec.location_id,"operations":["space_enter","space_exit","space_store","space_take","space_produce"],
                "work_rules":spec.work_rules,"production":{k:{"period_minutes":v.period_minutes,
                    "phase_minute":v.phase_minute,"inputs":v.inputs,"outputs":v.outputs}
                    for k,v in spec.production.items()}})
    for key,(entity,spec,_,_) in sorted(life_policies(world).items()):
        if key==owner or spec.controller_id==owner:
            reviewed.append({"id":entity.ref.id,"kind":"life_policy","target_id":key,
                "health_attribute":spec.health_attribute,"operations":["life_restore","life_extend","life_protect","life_revive"]})
    for key,spec in sorted(insight_grants(world).items()):
        if spec.owner_id==owner:
            reviewed.append({"id":key,"kind":"insight_grant","target_id":spec.target_id,
                "field":spec.field,"operations":["inspect_mind"]})
    for key,(entity,spec,_) in sorted(spawn_templates(world).items()):
        if spec.owner_id==owner and not key.startswith(SLOT_PREFIX):
            reviewed.append({"id":key,"kind":"native_spawn","name":entity.name,
                "repeat_limit":spec.repeat_limit,"family":bool(spec.parents),
                "gestation_minutes":spec.gestation_minutes,
                "operations":["spawn_group"]})
    for key,(entity,spec,_) in sorted(asset_templates(world).items()):
        reviewed.append({"id":key,"kind":spec.kind,"name":entity.name,"rule_id":spec.rule_id,
            "owned_count":len(owned_assets(world,state,owner,key)),
            "operations":["create_asset","consume_asset","copy_asset"]+
                (["lease_ability"] if spec.kind=="ability" else [])})
    organizations=[]
    configured_orgs=policies(world)
    for f in world.world_bible.factions:
        roster=next((row for row in state.faction_states if row.faction_id==f.id),None)
        if (roster is not None and owner in roster.member_character_ids
                and permitted(world,state,f.id,owner,"internal_reform")):
            organizations.append({"id":f.id,"name":f.name,"resources":f.resources,
                "member_growth_eligible":f.id in configured_orgs})
    grants=sorted({key for _,spec,_,_ in m.configs(world).values()
                   if spec.owner_id==owner for key in spec.member_reads})
    present=m.select_refs(world,state,owner,m.ScopeSelector(kind="co_present")) if state.current_location_id else ()
    present_ids={r.id for r in present}
    known_events=[{"id":e.id,"type":e.event_type} for e in actor_known_events(state,owner)[-12:]]
    from app.services.npl31_bridge import catalogue as system_catalogue
    return {"owner_id":owner,"attributes":attrs,"rules":rules,
            "system_capabilities":system_catalogue(world,state,owner),
            "reviewed_templates":reviewed[:48],"member_reads":grants,
            "organizations":organizations[:16],
            "present_actors":[{"id":c.id,"name":c.name} for c in world.world_bible.characters
                              if c.id in present_ids and c.id!=owner][:24],
            "explored_locations":[{"id":loc.id,"name":loc.name} for loc in world.world_bible.locations
                                  if loc.id in state.explored_location_ids][:24],
            "known_events":known_events}


def panel(world,state):
    world=_world(world,state)
    m.validate_snapshot(world,state)
    owner=m.player(world)
    from app.services.npl3_life import dead
    from app.services.npl3_spawn import templates,_stage_record,PENDING
    from app.services.npl3_presentation import name
    from app.services.npl3_effects import level_for,owned_assets,templates as asset_templates
    package=resolve_world_profile(world.world_bible).rule_package
    now=m.clock(state)
    owned=owned_assets(world,state,owner) if owner else ()
    available_templates=asset_templates(world) if owned else {}
    abilities=[{"id":row.ref.id,"name":available_templates[rec.template_id][0].name,
                "remaining_minutes":None if rec.expires_minute is None else max(0,rec.expires_minute-now)}
               for row,rec in owned if row.ref.kind=="ability"]
    account=state.entity_attributes.get("character:"+owner,{}) if owner else {}
    resources=[{"id":key,"label":attr.label,"value":account[key],"unit":attr.unit}
               for key,attr in sorted(package.attributes.items())
               if type(account.get(key)) is int] if package else []
    items=[]
    for key,(entity,spec,_,fp) in sorted(m.configs(world,state).items()):
        cursor=m.cursor_for(state,entity,fp)
        if m.effective_owner(spec,cursor)!=owner:
            continue
        _,details=m.control(world,state,key,"查看")
        commands=[]
        expired=m.expires(spec,cursor,state)
        cooldown=max(0,cursor.last_minute+spec.trigger.cooldown_minutes-now) if cursor.count else 0
        growth=spec.bundle.growth if spec.bundle else None
        required_task=None
        if growth and growth.required_task_id:
            task=next((t for t in state.tasks if t.id==growth.required_task_id and owner in t.owner_character_ids),None)
            required_task={"id":growth.required_task_id,"title":task.title if task else "任务尚不可用",
                "progress":task.progress if task else None,"required_progress":growth.required_progress,
                "status":task.status if task else "unavailable",
                "rewarded":growth.required_task_id in cursor.rewarded_tasks}
        if not cursor.retired and not expired and not dead(world,state,owner):
            if spec.acquire_event_id and cursor.acquired_turn is None:
                commands.append("领取")
            elif cursor.enabled:
                if (spec.trigger.kind=="manual" and spec.authority!="modifier"
                        and cursor.count<spec.max_executions and not cooldown):
                    if spec.authority=="automation":
                        from app.services.npl3_automation import select
                        try:
                            select(world,state,key,("ephemeral","ephemeral"))
                            commands.append("使用")
                        except (ValueError,TypeError,KeyError,StopIteration):
                            pass
                    else:
                        commands.append("使用")
                commands.append("暂停")
            else:
                commands.append("恢复")
            if key.startswith("live-") and any(r.ref==entity.ref and m.RUNTIME in r.components for r in state.entity_states):
                commands.append("删除")
        elif not cursor.retired and not expired and dead(world,state,owner):
            from app.services.npl3_life import revival_spec
            if revival_spec(spec,owner) and cursor.enabled and cursor.count<spec.max_executions and not cooldown:
                commands.append("使用")
        items.append({"key":key,"name":name(entity,spec),"details":details,
                      "commands":commands,"editable":key.startswith("live-") and not cursor.retired
                        and not expired and cursor.holder_id is None and any(
                            r.ref==entity.ref and m.RUNTIME in r.components for r in state.entity_states),
                      "configuration":m.canonical_spec(spec),"count":cursor.count,"experience":cursor.experience,
                      "last_reward":cursor.last_reward,"level":level_for(growth,cursor.experience) if growth else None,
                      "cooldown_remaining_minutes":cooldown,"required_task":required_task})
    family=[]
    for entry in templates(world).values():
        pending=_stage_record(state,entry,PENDING)
        if pending is not None and owner in pending.source_parent_ids:
            family.append({"template_id":entry[0].ref.id,"remaining_minutes":max(
                0,pending.conceived_minute+entry[1].gestation_minutes-m.clock(state))})
    from app.services.ame_market import evolution_panel
    return {"revision":state.turn_index,"available":owner is not None and package is not None,
            "world_evolution":evolution_panel(world,state,owner),
            "items":items,"family":family,"rewinds":[],"resources":resources,"abilities":abilities,
            "disclosure_recipients":[{"id":c.id,"name":c.name} for c in world.world_bible.characters
                if c.id!=owner and any(p.character_id==c.id and p.location_id==state.current_location_id
                    for p in state.npc_presence) and not dead(world,state,c.id)]}


def _admit(world,state,command):
    from app.services.npl3_life import dead
    if dead(world,state) or command.spec.owner_id!=m.player(world):
        raise ValueError("configuration owner unavailable")
    # Actual F3 configuration admission on a detached snapshot, not invented
    # business execution or a random reward draw.
    candidate,_=m.upsert(world,state.model_copy(deep=True),command)
    if candidate.turn_index!=state.turn_index:
        raise ValueError("configuration preview must not advance time")
    return command


def _local(request,cat):
    system=re.fullmatch(r"系统行动[:：]\s*(.+)",request.text.strip())
    if system:
        hits=[x for x in cat["system_capabilities"]["commands"] if x["command"]==system.group(1)]
        if len(hits)==1:
            return m.ConfigurationCommand(action=request.action,key=request.key,
                spec=m.Mechanism(owner_id=cat["owner_id"],authority="system_action",
                    trigger=m.Trigger(kind="manual"),system_action=m.SystemAction.model_validate(hits[0])))
    auto=re.fullmatch(r"自动(?:选择)?[:：]?\s*(.+?)\s*[。]?",request.text.strip())
    if auto:
        labels=[label.strip() for label in re.split(r"[、，,]",auto.group(1))]
        ids=[]
        for label in labels:
            hits=[key for key,rule in cat["rules"].items()
                  if rule["automation_eligible"] and label in (key,rule["label"])]
            if len(hits)!=1:
                return None
            ids.append(hits[0])
        if 1<=len(ids)<=8 and len(set(ids))==len(ids):
            return m.ConfigurationCommand(action=request.action,key=request.key,
                spec=m.Mechanism(owner_id=cat["owner_id"],authority="automation",
                    trigger=m.Trigger(kind="manual"),auto_rule_ids=ids))
    match=re.fullmatch(r"(每天|每月|主动使用时)\s*(?:给我|为我)?\s*(增加|减少)\s*([0-9]{1,9})\s*(?:点|单位)?\s*(.+?)\s*[。]?",request.text.strip())
    if not match:
        return None
    frequency,direction,amount,label=match.groups()
    names=[key for key,a in cat["attributes"].items() if label.strip() in (key,a["label"])]
    if len(names)!=1 or int(amount)==0:
        return None
    trigger=m.Trigger(kind="manual") if frequency=="主动使用时" else m.Trigger(
        kind="period",period_minutes=1440 if frequency=="每天" else 43200,phase_minute=480)
    spec=m.Mechanism(owner_id=cat["owner_id"],authority="external_grant" if direction=="增加" else "external_debit",
        attribute_id=names[0],max_delta=int(amount),amount=m.Expression(op="const",value=int(amount)),trigger=trigger)
    return m.ConfigurationCommand(action=request.action,key=request.key,spec=spec)


def _decode_answer(answer,request):
    if not isinstance(answer,dict) or set(answer)!={"status","spec_json","explanation","differences"}:
        raise ValueError("invalid mechanism response envelope")
    status,raw,explanation,differences=(answer[k] for k in ("status","spec_json","explanation","differences"))
    if (status not in {"exact","approximate","unsupported"} or not isinstance(raw,str) or len(raw)>7800
            or not isinstance(explanation,str) or not 1<=len(explanation)<=500
            or not isinstance(differences,list) or len(differences)>5
            or any(not isinstance(x,str) or not 1<=len(x)<=200 for x in differences)
            or status=="exact" and differences or status=="approximate" and not differences):
        raise ValueError("invalid mechanism proposal fields")
    if status=="unsupported":
        return DesignResult(status=status,explanation=explanation,differences=tuple(differences))
    command=m.ConfigurationCommand(action=request.action,key=request.key,spec=m.Mechanism.model_validate_json(raw))
    return DesignResult(command,status,explanation,tuple(differences))


async def propose(world,state,request,runtime,port):
    cat=catalogue(world,state)
    if cat is None:
        return DesignResult(explanation="当前世界没有可用规则包。")
    key=m.digest([_snapshot(world,state),request.action,request.key,request.text.strip(),cat,
        request.presentation.model_dump(mode="json") if request.presentation is not None else None])
    with _LOCK:
        cached=_CACHE.get(key)
    if cached is not None:
        try:
            _admit(world,state,cached.command)
            return DesignResult(cached.command,cached.status,cached.explanation,cached.differences)
        except (ValueError,KeyError,TypeError,StopIteration):
            pass
    command=_local(request,cat)
    if command is not None:
        if request.presentation is not None:
            command=command.model_copy(update={"spec":command.spec.model_copy(update={"presentation":request.presentation})})
        try:
            _admit(world,state,command)
            result=DesignResult(command,"exact","本地语法已匹配；请确认实际配置。")
            _bounded_put(_CACHE,key,result)
            return result
        except (ValueError,KeyError,TypeError,StopIteration):
            return DesignResult(explanation="请求不符合当前世界的配置权限或数值边界。")
    if not port.configured:
        return DesignResult(explanation="无法用明确本地语法解析；复杂配置需启用 JEV。")
    context={"request":request.text,"catalogue":cat,"schema":m.Mechanism.model_json_schema()}
    questions={QUESTION:{"type":"recipe","instructions":
        "为玩家提议一个 Mechanism JSON。只用目录中真实属性、规则槽、审核模板和读取授权；不得编造消费者或权限。system_action 只可使用目录中的真实制度命令；必须由玩家主动使用，不能代替其他人同意或投票。"
        "spec_json 为符合提供 schema 的 JSON 字符串；不能准确实现时列出具体差异并标 approximate，无法实现标 unsupported。"
        "组织成长反馈只使用 member_growth + member_delta，需已审核 member_reads 和当前组织权限；不得用总余额冒充实际增量。"
        "这是待玩家确认的配置，不执行、不写世界、不保证效果；不要返回任意代码。",
        "schema":{"type":"object","additionalProperties":False,
                  "required":["status","spec_json","explanation","differences"],
                  "properties":{"status":{"type":"string","enum":["exact","approximate","unsupported"]},
                                "spec_json":{"type":"string","maxLength":7800},
                                "explanation":{"type":"string","maxLength":500},
                                "differences":{"type":"array","maxItems":5,"items":{"type":"string","maxLength":200}}}}}}
    try:
        prepare_jev_batch(context,questions)
    except ValueError:
        return DesignResult(explanation="当前规则目录超出单次安全规划容量，请使用明确本地命令。")
    budget=check_runtime_budget(runtime.budget,"jev",json.dumps([context,questions],ensure_ascii=False),2400,purpose="mechanism_design")
    if not budget.allowed:
        return DesignResult(explanation="当前预算不允许模型配置调用。")
    try:
        response=await port.evaluate(context,questions)
    except Exception as error:
        from app.services.model_attempts import AttemptAdmissionError
        if isinstance(error, AttemptAdmissionError):
            return DesignResult(explanation="费用账本拒绝本次调用，未发送模型请求。")
        return DesignResult(explanation="模型规划失败，未生成可确认配置。",model=port.model,usage=getattr(error, "eden_attempt_usage", {}),
                            estimated_cost_usd=budget.estimated_cost_usd)
    try:
        result=_decode_answer(response.answers.get(QUESTION),request)
        if result.command is not None:
            # The UI's explicit choice wins. Model-inferred disclosures are
            # forbidden unless the player actually selected a visibility mode.
            proposed=result.command.spec.presentation
            if request.presentation is not None:
                result.command=result.command.model_copy(update={"spec":result.command.spec.model_copy(
                    update={"presentation":request.presentation})})
            elif proposed is not None and proposed.visibility!="private":
                raise ValueError("public disclosure requires explicit player scope")
            _admit(world,state,result.command)
            _bounded_put(_CACHE,key,result)
    except (ValueError,KeyError,TypeError,StopIteration,RecursionError):
        result=DesignResult(explanation="模型配置未通过本地类型、权限或消费者检查。")
    return DesignResult(result.command,result.status,result.explanation,result.differences,
                        response.model,response.usage or {},budget.estimated_cost_usd)


def _detached_trial(world,state,command):
    spec=command.spec
    if spec.trigger.kind!="manual" or spec.authority in {"modifier","automation","system_action"}:
        return {"status":"not_tested","message":"自动触发或被动修正需在实际触发时结算。"}
    if spec.bundle is not None:
        steps=[*spec.bundle.costs,*spec.bundle.effects]
        if (spec.bundle.rewards is not None or any(
                step.kind not in {"credit","debit","set","copy_attribute"}
                or step.random_max is not None or step.multiplier_min_bp is not None
                or step.multiplier_max_bp is not None for step in steps)):
            return {"status":"not_tested","message":"随机或专用消费者不提前抽样；只在真实执行时结算。"}
    from app.services.state_transition import StateTransitionService
    candidate,_=m.upsert(world,state.model_copy(deep=True),command)
    _,view=StateTransitionService.apply_npl3_command(world,candidate,
        "机制 live-"+command.key+" 使用",scope=("ephemeral","ephemeral"))
    if view is None:
        return {"status":"blocked","message":"当前快照试算暂不满足结算条件；配置并未执行。"}
    return {"status":"accepted","message":"当前快照脱离试算可结算；尚未写入或发放任何效果。"}


def issue(world,state,result,scope):
    offer=None
    trial=None
    if result.command is not None:
        command=_admit(world,state,result.command)
        trial=_detached_trial(world,state,command)
        token=token_hex(32)
        _bounded_put(_OFFERS,token,(_scope(scope),_snapshot(world,state),command))
        offer={"command":"机制 确认 "+token,"key":command.key,"action":command.action,
               "configuration":m.canonical_spec(command.spec)}
    return {"revision":state.turn_index,"status":result.status,"explanation":result.explanation,
            "differences":list(result.differences),"offer":offer,"trial":trial,"model":result.model}


def resolve(world,state,text,scope):
    match=re.fullmatch(r"机制 确认 ([a-f0-9]{64})",text.strip())
    if not match:
        return None
    token=match.group(1)
    with _LOCK:
        entry=_OFFERS.get(token)
    if entry is None or entry[0]!=_scope(scope) or entry[1]!=_snapshot(world,state):
        raise ValueError("mechanism proposal stale or outside scope")
    command=_admit(world,state,entry[2])
    with _LOCK:
        if _OFFERS.pop(token,None)!=entry:
            raise ValueError("mechanism proposal already consumed")
    return command
