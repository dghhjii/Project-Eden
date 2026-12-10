import type {WorldDefinition,WorldState} from "../types";
import type {StructuredActionOption} from "./sessionTurnRequest";
import {visiblePlayerId} from "./uiInformation";
type RawRule=Record<string,unknown>;
const obj=(value:unknown):RawRule=>value&&typeof value==="object"&&!Array.isArray(value)?value as RawRule:{};
const rows=(value:unknown)=>Array.isArray(value)?value.map(obj):[];
const scalar=(value:unknown)=>typeof value==="string"||typeof value==="number"||typeof value==="boolean"?String(value):"未公开";
/** Preview reviewed inputs only for an already admitted, exact server option. */
export function ruleDetails(world:WorldDefinition,state:WorldState|null,option:StructuredActionOption){
 const mechanics=obj(world.world_bible.mechanics),rule=obj(obj(mechanics.actions)[option.selection.action_id]),attrs=obj(mechanics.attributes);
 const label=(key:unknown)=>{const a=obj(attrs[String(key)]);return typeof a.label==="string"?a.label:String(key);};
 const unit=(key:unknown)=>{const a=obj(attrs[String(key)]);return typeof a.unit==="string"&&a.unit?" "+a.unit:"";};
 const val=(value:unknown)=>typeof value==="boolean"?(value?"是":"否"):scalar(value);
 const group=rule.reviewed_production?"生产制造":rule.reviewed_allocation?"资源分配":rule.reviewed_composition||option.label.endsWith("（剧情组合）")?"组合与剧情程序":rule.reviewed_evolution?"成长演化":rule.objective_contest||rule.directed_contest||(option.target&&"faction_id" in option.target)?"对抗与竞争":rule.objective_work?"持续工作与项目":rule.graded_check||rule.objective_check?"技能检定":option.target?"目标互动":"普通规则";
 const owner=visiblePlayerId(world),current=owner?state?.entity_attributes?.["character:"+owner]??{}:{};
 const ops:Record<string,string>={eq:"等于",ne:"不等于",gte:"至少",lte:"至多",add:"变化",set:"设为",transfer:"转移"};
 const conditions=rows(rule.conditions).filter(c=>c.role==="actor"||c.role===undefined).map(c=>label(c.attribute)+" "+(ops[String(c.op)]??scalar(c.op))+" "+val(c.value)+unit(c.attribute)+(Object.prototype.hasOwnProperty.call(current,String(c.attribute))?"（当前 "+val(current[String(c.attribute)])+unit(c.attribute)+"）":""));
 const effects=(v:unknown)=>rows(v).filter(c=>c.role==="actor"||c.role===undefined).map(c=>label(c.attribute)+" "+(ops[String(c.op)]??scalar(c.op))+" "+val(c.value)+unit(c.attribute));
 const costs=effects(rule.costs),possible=effects(rule.success_effects),failure=effects(rule.failure_effects);
 const work=obj(rule.objective_work);
 if(work.kind==="progress"||work.kind==="production"){
   for(const i of rows(work.inputs))costs.push(label(i.attribute)+"：每"+(work.kind==="progress"?"分钟":"批")+" "+scalar(i.amount)+unit(i.attribute));
   possible.push(label(work.output_attribute)+"：由已审核"+(work.kind==="progress"?"长期项目":"批次生产")+"规则实际结算"+unit(work.output_attribute));
   if(work.kind==="production")conditions.push("计划批数："+scalar(work.requested_batches)+"；每批 "+scalar(work.minutes_per_batch)+" 分钟");
 }
 const allocation=obj(rule.reviewed_allocation);
 if(allocation.version===1){conditions.push("分配方式："+(allocation.policy==="max_min"?"最大最小公平":"按优先级")+"；审核库存 "+scalar(allocation.stock_ticks)+" "+scalar(allocation.resource_unit)+"；审核容量 "+scalar(allocation.capacity_ticks));possible.push(label(allocation.resource_attribute)+"：按现有分配规则实际结算，不承诺个人获得量");}
 const production=obj(rule.reviewed_production);
 if(production.version===1){costs.push(label(production.input_attribute)+"：每批 "+scalar(production.input_per_batch)+unit(production.input_attribute));possible.push(label(production.output_attribute)+"：按审核生产计划实际结算");}
 if(production.version===2){conditions.push("审核批次数："+scalar(production.requested_batches)+"；每批 "+scalar(production.minutes_per_batch)+" 分钟");for(const outcome of rows(production.outcomes)){const grade=({standard:"标准",high:"高品质",executed_failure:"执行失败"} as Record<string,string>)[String(outcome.grade)]??"审核结果";costs.push(grade+"投入："+rows(outcome.inputs).map(i=>label(i.attribute)+" "+scalar(i.amount)+unit(i.attribute)).join("、"));possible.push(grade+"产出："+(rows(outcome.outputs).map(i=>label(i.attribute)+" "+scalar(i.amount)+unit(i.attribute)).join("、")||"无"));}}
 return {group,conditions,costs,possible,failure};
}


/** Bounded actor-only repeat admission; the server still admits every step. */
export function repeatableRule(world:WorldDefinition,option:StructuredActionOption):boolean {
 const key=option.selection.action_id;
 const rule=obj(obj(obj(world.world_bible.mechanics).actions)[key]);
 if(!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(key)||/^(opportunity_|decline_opportunity_|u11-)/.test(key)||
    option.target||!Number.isInteger(option.minutes)||option.minutes<1||option.minutes>720||
    rule.label!==option.label||rule.requires_target||rule.same_location)return false;
 if(["graded_check","objective_check","objective_contest","directed_contest","reviewed_composition","reviewed_evolution","reviewed_allocation","objective_work_gate","objective_allocation_gate"].some(k=>!!rule[k]))return false;
 if(rule.reviewed_production)return obj(rule.reviewed_production).version===1;
 if(rule.objective_work)return ["progress","production"].includes(String(obj(rule.objective_work).kind));
 return (rule.success_percent===undefined||rule.success_percent===100)&&!option.minutes_are_limit;
}

export type SequencePlan={minutes:number;remaining:number;total:number;completed:number;rule?:{id:string;label:string}};
