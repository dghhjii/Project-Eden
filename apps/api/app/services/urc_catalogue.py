"""URC-01: a read-only catalogue and finite, reviewed configuration selections.

The existing F1/F2/F3, NPL, URE, OAE, AME, URS and UWE contracts own
semantics and authority. This module does not execute actions, add a
state writer, grant permissions or invent participants/resources.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from types import MappingProxyType

from pydantic import Field, StrictStr
from app.domain.entities import DomainModel

CATALOGUE_VERSION=2
MAX_SELECTIONS=64


class TemplateSelection(DomainModel):
    template_id: StrictStr=Field(min_length=1,max_length=64)
    target_id: StrictStr=Field(min_length=1,max_length=64)
    option_id: StrictStr=Field(min_length=1,max_length=64)


@dataclass(frozen=True)
class Template:
    id: str
    family: str
    description: str
    scope: str
    key: str
    path: tuple[str,...]
    options: tuple[tuple[str,str,int|str|bool],...]
    dependencies: tuple[str,...]

    def record(self):
        return {"id":self.id,"family":self.family,"description":self.description,
                "scope":self.scope,"target_key":self.key,"field_path":list(self.path),
                "options":[{"id":k,"label":label} for k,label,_ in self.options],
                "dependencies":list(self.dependencies),"review_required":True}


def _template(id,family,description,scope,key,path,options,deps):
    return Template(id,family,description,scope,key,tuple(path.split(".")),tuple(options),tuple(deps))


# Fixed choices alter only a single declared field of an explicitly designed
# entity. These are parameter presets, not prebuilt genre worlds. Values are
# deliberately a small subset of native legal ranges. No grant/holding/actor,
# market balance or rule outcome can be selected through these presets.
_TEMPLATES=(
    _template("market.cadence","market","市场周期结算频率","markets","id","period_minutes",
        (("hour","每小时",60),("day","每日",1440),("week","每周",10080)),("market.base",)),
    _template("organization.governance_mode","organization","已设计治理机构的决策方式","organizations","faction_id","governance.mode",
        (("vote","表决", "vote"),("appointment","任命","appointment"),("strength","实力竞争","strength")),("organization.governance",)),
    _template("organization.governance_autonomy","organization","治理机构是否自主提出治理行动","organizations","faction_id","governance.autonomous",
        (("manual","显式行动",False),("autonomous","允许自主行动",True)),("organization.governance",)),
    _template("organization.governance_interval","organization","治理自主检查周期","organizations","faction_id","governance.interval_minutes",
        (("hour","每小时",60),("quarter_day","每六小时",360),("day","每日",1440)),("organization.governance",)),
    _template("organization.ballot_visibility","organization","表决内容公开方式","organizations","faction_id","governance.secret_ballot",
        (("secret","秘密投票",True),("open","公开投票",False)),("organization.governance",)),
    _template("organization.voting_duration","organization","治理投票期限","organizations","faction_id","governance.voting_minutes",
        (("hour","一小时",60),("six_hours","六小时",360),("day","一天",1440)),("organization.governance",)),
    _template("organization.approval_threshold","organization","治理表决通过比例","organizations","faction_id","governance.approval_bp",
        (("majority","过半",5001),("two_thirds","至少三分之二",6667),("unanimous","全票",10000)),("organization.governance",)),
    _template("organization.quorum","organization","治理表决参与门槛","organizations","faction_id","governance.quorum_bp",
        (("half","至少一半",5000),("two_thirds","至少三分之二",6667),("all","全体",10000)),("organization.governance",)),
    _template("organization.formation_capacity","organization","每个根组织的直接子组织上限","organizations","faction_id","formation.max_children",
        (("one","一个",1),("four","四个",4),("eight","八个",8)),("organization.formation",)),
    _template("organization.formation_autonomy","organization","已有生命周期根组织是否允许自主演化","organizations","faction_id","formation.autonomous",
        (("manual","显式创建请求",False),("autonomous","允许自主演化",True)),("organization.formation",)),
    _template("organization.formation_interval","organization","生命周期自主检查周期","organizations","faction_id","formation.interval_minutes",
        (("hour","每小时",60),("quarter_day","每六小时",360),("day","每日",1440)),("organization.formation",)),
    _template("organization.merit_visibility","organization","已设功绩政策的成员报告范围","organizations","faction_id","merit.report_to_members",
        (("members","报告给成员",True),("restricted","不自动报告给全体成员",False)),("organization.merit",)),
    _template("organization.merit_nomination","organization","功绩提名的最低门槛；不是直接晋升","organizations","faction_id","merit.nomination_minimum",
        (("low","10功绩",10),("medium","30功绩",30),("high","60功绩",60)),("organization.merit",)),
    _template("market.credit_delay","evolution","已有信用条款首次还款等待周期数","markets","id","credit.delay_periods",
        (("one","1个结算周期",1),("three","3个结算周期",3),("twelve","12个结算周期",12)),("world.credit",)),
    _template("rights.transfer_policy","rights","已设计权益池的转让规则；不代替交易同意","rights","id","transfer_rule",
        (("none","禁止转让","none"),("consent","独立同意","consent"),("approved","审核批准","approved")),("rights.pool",)),
)
TEMPLATES=MappingProxyType({t.id:t for t in _TEMPLATES})


def template_catalogue():
    return [t.record() for t in _TEMPLATES]


def apply_templates(design, selections):
    """Compile a finite list of named selections onto a detached explicit design.

    Only a pre-existing typed target and pre-existing nested policy may be
    configured. Explicit authored values must agree, not be silently replaced.
    The caller must run WorldDesign and the native consumers afterwards.
    """
    if not isinstance(design,dict) or len(selections)>MAX_SELECTIONS:
        raise ValueError("invalid URC selection batch")
    out=deepcopy(design)
    seen=set()
    for raw in selections:
        sel=TemplateSelection.model_validate(raw)
        t=TEMPLATES.get(sel.template_id)
        if t is None:
            raise ValueError("unknown URC template")
        options={key:value for key,_,value in t.options}
        if sel.option_id not in options:
            raise ValueError("unknown URC option")
        rows=out.get(t.scope,[])
        matches=[r for r in rows if isinstance(r,dict) and r.get(t.key)==sel.target_id]
        if len(matches)!=1:
            raise ValueError("URC target missing or ambiguous")
        key=(t.scope,sel.target_id,t.path)
        if key in seen:
            raise ValueError("duplicate URC field selection")
        seen.add(key)
        node=matches[0]
        for field in t.path[:-1]:
            node=node.get(field)
            if not isinstance(node,dict):
                raise ValueError("URC prerequisite policy absent")
        field=t.path[-1]
        value=options[sel.option_id]
        if field in node and (type(node[field]) is not type(value) or node[field]!=value):
            raise ValueError("URC selection conflicts with explicit design")
        node[field]=value
    return out


def capability_catalogue():
    """Inventory from actual native schema classes and the existing NPL registry.

    An inventory row is not an executable permission. 'compact' means the
    current WCS compiler can author this portion of the contract; 'native'
    means its existing native reviewed path is required. NPL rows are sourced
    directly from CAPABILITIES and retain their declared authority/version.
    """
    from app.services import rule_engine as rules, ame_market as ame, urs_rights as urs, uwe_evolution as uwe
    from app.services import oae_organization as org, oae2_lifecycle as life, oae2_governance as gov, oae2_opportunity as work
    from app.services import npl3_mechanism as custom, npl3_spawn as spawn, npl3_life as living
    from app.services.npl_capability_registry import CAPABILITIES
    from app.services.wcs_design_compiler import OrdinaryDesign,OrganizationDesign,FormationDesign,MarketDesign,RightsDesign,ResearchDesign
    from app.schemas import ReviewedInitialAccount
    entries=[]
    def add(key,family,label,model,mode,deps=()):
        entries.append({"id":key,"family":family,"label":label,
                        "contract":model.__module__+"."+model.__name__,
                        "fields":list(model.model_fields),
                        "schema_digest":sha256(json.dumps(model.model_json_schema(),sort_keys=True,separators=(",",":")).encode()).hexdigest(),
                        "authoring":mode,"dependencies":list(deps),
                        "review_required":True,"runtime_authority":"existing_consumer"})
    add("attribute.base","foundation","类型化属性及上下界",rules.AttributeSpec,"compact")
    add("attribute.typed","foundation","带单位和尺度的属性",rules.TypedAttributeSpec,"native")
    add("account.opening","foundation","明确实体初始账户",ReviewedInitialAccount,"compact",("attribute.base",))
    add("action.ordinary","action","有界普通行动",OrdinaryDesign,"compact",("attribute.base",))
    add("ure.check","objective","分级检定",rules.GradedActionRule,"native",("attribute.base",))
    add("ure.contest","objective","有界对抗",rules.DirectedContestActionRule,"native",("attribute.base",))
    add("ure.progress","objective","持续项目进度",rules.ActionRule,"native",("attribute.base",))
    add("ure.production","objective","投入产出生产",rules.ReviewedProductionActionRule,"native",("attribute.base",))
    add("ure.allocation","objective","多方资源分配",rules.ReviewedAllocationActionRule,"native",("attribute.base",))
    add("ure.evolution","objective","状态增长与衰减",rules.ReviewedEvolutionActionRule,"native",("attribute.base",))
    add("ure.composition","objective","有界组合配方",rules.ReviewedCompositionActionRule,"native")
    add("organization.base","organization","组织职位、成员及权限",OrganizationDesign,"compact")
    add("organization.governance","organization","已审核治理",gov.GovernancePolicy,"compact",("organization.base",))
    add("organization.formation","organization","已审核组织生命周期",FormationDesign,"compact",("organization.base",))
    add("organization.opportunity","organization","具名成员自主发现并完成经营机会",work.OpportunityPolicy,"compact",("organization.base",))
    add("organization.merit","organization","根据真实收益计功绩与提名",work.MeritPolicy,"compact",("organization.opportunity",))
    add("organization.politics","organization","政治利益竞争",org.PoliticalPolicy,"native",("organization.base",))
    add("organization.operating_shift","organization","固定班次投入产出",org.OperatingShift,"native",("organization.base",))
    add("organization.advanced","organization","完整组织政策及高级自治",org.OrganizationPolicy,"native",("organization.base",))
    add("organization.lifecycle_native","organization","完整生命周期根政策",life.RootPolicy,"native",("organization.base",))
    add("market.base","market","资金库存与供需",MarketDesign,"compact")
    add("market.macro","market","宏观与市场冲击",ame.MacroPolicy,"native",("market.base",))
    add("market.import","market","跨市场贸易路径",ame.ImportRoute,"native",("market.base",))
    add("market.native","market","完整市场政策",ame.Market,"native",("market.base",))
    add("rights.pool","rights","权益池、持有、转让及治理",RightsDesign,"compact")
    add("rights.native","rights","完整权益配置",urs.RightsPool,"native",("rights.pool",))
    add("rights.distribution","rights","常设分配",urs.StandingDistribution,"native",("rights.pool",))
    add("rights.investment","rights","审核投资策略",urs.InvestmentPolicy,"compact",("rights.pool",))
    add("world.research","evolution","知识与研究项目",ResearchDesign,"compact",("market.base",))
    add("world.society","evolution","人口抽象与社会演化",uwe.Society,"native",("market.base",))
    add("world.credit","evolution","审核信用",uwe.CreditPolicy,"compact",("market.base",))
    add("world.obligation","evolution","审核履行义务",uwe.ObligationPolicy,"native",("market.base",))
    add("special.mechanism","special","自定义条件、触发和效果",custom.Mechanism,"native")
    add("special.spawn","special","审核实体生成模板",spawn.Template,"native")
    add("special.life","special","审核生命状态机制",living.Policy,"native")
    for (family,operation),definition in sorted(CAPABILITIES.items()):
        entries.append({"id":f"npl.{family}.{operation}","family":"narrative_primitive",
                        "label":family+"/"+operation,"contract":"npl_capability_registry.CAPABILITIES",
                        "authoring":"existing_registry","enabled":definition.enabled,
                        "versions":list(definition.versions),"parameter":definition.parameter,
                        "dependencies":[],"review_required":True,
                        "runtime_authority":definition.authority})
    return entries


def catalogue_digest():
    """Version/content identity for future JEV selection and cache invalidation."""
    payload={"version":CATALOGUE_VERSION,"capabilities":capability_catalogue(),
             "templates":[{**t.record(),"values":[v for _,_,v in t.options]} for t in _TEMPLATES]}
    return sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def choice_records(design, *, limit=64, allow_target=None):
    """Only offer omitted fields on exact, existing policy targets.

    These are draft choices, not runtime capabilities. Native cross-reference
    and execution preflight remain required after the whole design is compiled.
    Explicit values stay authoritative. No remote provider is called here.
    """
    from app.services.wcs_design_compiler import WorldDesign
    if type(limit) is not int or not 1<=limit<=MAX_SELECTIONS:
        raise ValueError("invalid URC option limit")
    validated=WorldDesign.model_validate(design)
    raw=validated.model_dump(mode="json",exclude_unset=True,exclude={"template_selections"})
    raw=apply_templates(raw,validated.template_selections)
    result=[]
    for t in _TEMPLATES:
        rows=raw.get(t.scope,[])
        for row in rows:
            target=row[t.key]
            if (allow_target is not None and not allow_target(t.scope,target)) or sum(r[t.key]==target for r in rows)!=1:
                continue
            node=row
            for field in t.path[:-1]:
                node=node.get(field) if isinstance(node,dict) else None
            if not isinstance(node,dict) or t.path[-1] in node:
                continue
            options={}
            for option,label,_ in t.options:
                try:
                    proposal=apply_templates(raw,[{"template_id":t.id,"target_id":target,"option_id":option}])
                    WorldDesign.model_validate(proposal)
                except (ValueError,TypeError,KeyError):
                    continue
                options[option]=label
            if options:
                result.append({"template_id":t.id,"target_id":target,"description":t.description,"options":options})
            if len(result)>=limit:
                return result
    return result


def player_entry_coverage(world,state,scope,*,contest_review=None):
    """WP1 offline audit: derive actual configured player-entry rows.

    Do not treat registry membership as player permission or a test result.
    Runtime receipt/persistence evidence must come from real consumer tests;
    this detached scan intentionally leaves those fields unverified.
    """
    from app.services.structured_actions import _action_options,resolve_selection,registered_consumer_for_rule
    from app.services.world_profile import resolve_world_profile
    from app.services.npl_composition_executor import player_plan_for_rule
    from app.services.npl_capability_registry import CAPABILITIES
    from app.services.decision_router import native_action_binding_for_command
    from app.services.ui_actions import catalogue
    from app.services.npl3_configuration import panel as mechanism_panel
    from app.services.jse_discovery import discover
    package=resolve_world_profile(world.world_bible).rule_package
    rows=[]
    def row(**data):
        return {**data,"executed":None,"settled":None,"persisted":None}
    if package is not None:
        for key,rule in sorted(package.actions.items()):
            plan=player_plan_for_rule(world,key)
            consumer=registered_consumer_for_rule(rule,player_entry_present=plan is not None)
            options=_action_options(world,state,scope,contest_review=contest_review,
                include_cohort_promotions=True,rule_keys={key},catalogue=True)
            options=[o for o in options if o.selection.action_id==key]
            bindings=[r.binding for o in options
                if (r:=resolve_selection(world,state,o.selection,scope,
                    contest_review=contest_review)) is not None and r.binding is not None]
            # Only advertise an actual natural-language entry when the
            # same reviewed option can be recovered through that entry.
            natural_entry=None
            for option in options:
                query=f"查找行动：「{rule.label}」"
                if option.target is not None:
                    query+=f"，对象「{option.target.name}」"
                discovered=discover(world,state,query,scope=scope,contest_review=contest_review)
                if len(discovered)==1 and discovered[0].selection==option.selection and any(
                        b.selection==option.selection for b in bindings):
                    natural_entry="exact_reviewed_discovery"
                    break
            rows.append(row(kind="configured_rule",id=key,registered=consumer is not None,
                configured=True,enabled=consumer is not None,consumer=consumer,
                discoverable=bool(options),bound=bool(bindings),
                authorized_preflight=bool(bindings),
                player_entry="structured_reviewed_option" if bindings else None,
                natural_language_entry=natural_entry))
    from app.services.native_intent import _menu_rows,resolve_bound_native_intent,quoted_rights_alias
    native=catalogue(world,state,all_information=False,institutions=True)
    commands={a["command"] for a in native.get("actions",[])}
    aliases={}
    def collect(menu,org=None):
        commands.update(a["command"] for a in menu.get("actions",[]))
        for entry in _menu_rows(menu)[0]:
            aliases.setdefault(entry["command"],[]).extend([entry["alias"],*entry["aliases"]])
        for term in menu.get("terms",[]):
            phrase=quoted_rights_alias(term)
            if phrase:
                aliases.setdefault(term["command"],[]).append(phrase)
        if org is not None:
            for action in menu.get("actions",[]):
                label=action.get("label","")
                if label and "「" not in label and "」" not in label:
                    phrase=f"在「{org['name']}」执行「{label}」"
                    if len(phrase)<=180:
                        aliases.setdefault(action["command"],[]).append(phrase)
    collect(native)
    # Audit only: enumerate known focused panels, not just the shortcut page.
    targets=native.get("institution_targets",{})
    for field,prefix in (("organizations","organization:"),("pools","rights:")):
        for target in targets.get(field,[]):
            menu=catalogue(world,state,all_information=False,institutions=True,focus=prefix+target["id"])
            collect(menu,target if field=="organizations" else None)
    for loc in native.get("locations",[]):
        if loc.get("move"):
            commands.add(loc["move"])
            aliases.setdefault(loc["move"],[]).append("前往「"+loc["name"]+"」")
    for item in mechanism_panel(world,state)["items"]:
        for operation in [*item["commands"],"查看"]:
            command=f"机制 {item['key']} {operation}"
            commands.add(command)
            aliases.setdefault(command,[]).append(operation+"「"+item["name"]+"」机制")
    commands.add("权益 查看")
    aliases["权益 查看"]=["查看我的权益"]
    for command in sorted(commands):
        source=next((phrase for phrase in aliases.get(command,[])
                     if resolve_bound_native_intent(world,state,phrase)==command),None)
        binding=native_action_binding_for_command(world,state,source or command,command,scope=scope)
        verified=source is not None and binding is not None
        rows.append(row(kind="visible_native_command",id=command,
            registered=binding is not None,configured=True,enabled=binding is not None,
            consumer=binding.consumer_id if binding else None,discoverable=True,
            bound=binding is not None,authorized_preflight=True if verified else None,
            player_entry="native_command",
            natural_language_entry="exact_visible_alias" if verified else None,
            evidence="exact_native_alias_preflight" if verified else "visible_menu_and_binding_only"))
    for (family,operation),definition in sorted(CAPABILITIES.items()):
        rows.append(row(kind="npl_registry",id=f"npl.{family}.{operation}",
            registered=True,configured=None,enabled=definition.enabled,
            authority=definition.authority,versions=list(definition.versions),
            consumer=None,dispatch_registry="npl_capability_registry" if definition.enabled else None,
            discoverable=None,bound=None,authorized_preflight=None,
            player_entry=("reviewed_program" if definition.enabled else None),
            natural_language_entry=None))
    return {"revision":state.turn_index,"scope_kind":scope[0],
            "rows":rows,"evidence":"detached_preflight_only"}
