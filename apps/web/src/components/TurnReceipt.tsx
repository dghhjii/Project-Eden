import type {WorldDefinition,WorldState} from "../types";
import {visiblePlayerId,visibleEvents} from "../lib/uiInformation";
export interface Receipt{world:WorldDefinition;before:WorldState;after:WorldState;action:string}
export function receiptRows({world,before,after}:Receipt,all:boolean){
 const rows:{label:string;value:string}[]=[];
 const elapsed=((after.day_index??1)-(before.day_index??1))*1440+(after.minute_of_day??480)-(before.minute_of_day??480);
 rows.push({label:"实际时间变化",value:elapsed+" 分钟"});
 if(before.current_location_id!==after.current_location_id)rows.push({label:"地点",value:world.world_bible.locations.find(l=>l.id===after.current_location_id)?.name??"位置已改变"});
 const player=visiblePlayerId(world);
 if(player){
 const a=before.entity_attributes?.["character:"+player]??{},b=after.entity_attributes?.["character:"+player]??{};
 for(const key of new Set([...Object.keys(a),...Object.keys(b)])){if(a[key]!==b[key])rows.push({label:key,value:String(a[key]??"未记录")+" → "+String(b[key]??"未记录")});}
 const old=new Map(before.inventory.map(i=>[i.item_id,i]));const next=new Map(after.inventory.map(i=>[i.item_id,i]));
 for(const id of new Set([...old.keys(),...next.keys()])){const x=old.get(id),y=next.get(id);if((x?.quantity??0)!==(y?.quantity??0))rows.push({label:y?.name??x?.name??id,value:(x?.quantity??0)+" → "+(y?.quantity??0)});}
 for(const r of after.relationships){const prev=before.relationships.find(x=>x.character_id===r.character_id);if(prev?.score!==r.score)rows.push({label:world.world_bible.characters.find(c=>c.id===r.character_id)?.name??"人物关系",value:String(prev?.score??"未记录")+" → "+r.score});}
 for(const t of after.tasks??[]){if(!all&&!t.owner_character_ids.includes(player))continue;const oldTask=before.tasks?.find(x=>x.id===t.id);if(oldTask?.progress!==t.progress||oldTask?.status!==t.status)rows.push({label:t.title,value:(oldTask?.progress??"未开始")+" → "+t.progress+"% · "+t.status});}
 }
 const oldIds=new Set(before.events.map(e=>e.id));
 const events=visibleEvents(world,after,all).filter(e=>!oldIds.has(e.id));
 // All-information mode can show the real net turn changes of accepted
 // rule participants, but not attribute them solely to a single solver.
 if(all){
   const keys=new Set<string>();
   for(const e of events.filter(e=>e.event_type==="rule_action"&&e.source_action_id===e.id)){
     const raw=(world.world_bible.mechanics?.actions??{}) as Record<string,{reviewed_allocation?:{claimants?:{claimant_key:string}[]}}>;
     const prefix="turn-"+e.turn_index+"-rule-";
     if(e.id.startsWith(prefix))for(const c of raw[e.id.slice(prefix.length)]?.reviewed_allocation?.claimants??[]){if(/^(character|faction):/.test(c.claimant_key))keys.add(c.claimant_key);}
     for(const ref of [e.actor_ref,...(e.target_refs??[])]){
       if(ref&&(ref.kind==="character"||ref.kind==="faction"))keys.add(ref.kind+":"+ref.id);
     }
   }
   keys.delete("character:"+player);
   const defs=(world.world_bible.mechanics?.attributes??{}) as Record<string,{label?:string;unit?:string}>;
   for(const key of keys){
     const id=key.slice(key.indexOf(":")+1),name=key.startsWith("character:")?world.world_bible.characters.find(c=>c.id===id)?.name:world.world_bible.factions.find(f=>f.id===id)?.name;
     const a=before.entity_attributes?.[key]??{},b=after.entity_attributes?.[key]??{};
     for(const attribute of new Set([...Object.keys(a),...Object.keys(b)]))if(a[attribute]!==b[attribute]){
       const d=defs[attribute];
       rows.push({label:(name??id)+" · "+(d?.label??attribute)+"（回合净变化）",value:String(a[attribute]??"未记录")+" → "+String(b[attribute]??"未记录")+(d?.unit?" "+d.unit:"")});
     }
   }
 }
 return {rows,events};
}
export function TurnReceipt({receipt,all}:{receipt:Receipt;all:boolean}){
 const {rows,events}=receiptRows(receipt,all);
 return <details className="ui-turn-receipt"><summary>已接受回合 {receipt.after.turn_index} · {rows.length} 项状态变化 · {events.length} 条可见新事件</summary><dl className="ui-rows">{rows.map((r,i)=><div key={i}><dt>{r.label}</dt><dd>{r.value}</dd></div>)}</dl>{events.map(e=><p key={e.id}>{e.summary}</p>)}{!rows.length&&!events.length&&<p>本回合没有可见数值变化或新事件；不代表规则保证成功。</p>}</details>;
}
