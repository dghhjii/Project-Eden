import type {WorldDefinition,WorldState,WorldEventState} from "../types";
import {projectPlayerVisibleEvents} from "./playerVisibleEvents";
export function visiblePlayerId(world:WorldDefinition):string|null{
  const found=world.world_bible.characters.filter(c=>c.name===world.protagonist_name);
  return found.length===1&&found[0].id&&world.world_bible.characters.filter(c=>c.id===found[0].id).length===1?found[0].id:null;
}
export function visibleEvents(world:WorldDefinition,state:WorldState|null,all:boolean):WorldEventState[]{
  const player=visiblePlayerId(world),events=state?.events??[],counts=new Map<string,number>();
  for(const event of events)counts.set(event.id,(counts.get(event.id)??0)+1);
  return events.filter(e=>e.id&&counts.get(e.id)===1&&(all||!!player&&Array.isArray(e.known_by_character_ids)&&e.known_by_character_ids.includes(player)));
}
export function eventProjection(world:WorldDefinition,state:WorldState|null,all:boolean){
  if(!all)return projectPlayerVisibleEvents(world,state);
  const events=visibleEvents(world,state,true),ids=new Map(events.map(e=>[e.id,e]));
  return {count:events.length,recent:[...events].sort((a,b)=>b.turn_index-a.turn_index).slice(0,4).map(event=>({event,causes:(event.caused_by_event_ids??[]).map(id=>ids.get(id)?.summary).filter(Boolean).join("；")}))};
}
export function attributes(world:WorldDefinition,state:WorldState|null,id:string){
  const defs=(world.world_bible.mechanics?.attributes??{}) as Record<string,{label?:string;unit?:string;minimum?:number;maximum?:number}>;
  return Object.entries(state?.entity_attributes?.["character:"+id]??{}).map(([key,value])=>({key,value,label:defs[key]?.label??key,unit:defs[key]?.unit,min:defs[key]?.minimum,max:defs[key]?.maximum}));
}
export function ownAttributes(world:WorldDefinition,state:WorldState|null){const id=visiblePlayerId(world);return id?attributes(world,state,id):[];}
export function visibleTasks(world:WorldDefinition,state:WorldState|null,all:boolean){
  const id=visiblePlayerId(world),events=new Map(visibleEvents(world,state,all).map(e=>[e.id,e.summary]));
  return (state?.tasks??[]).filter(t=>all||!!id&&t.owner_character_ids.includes(id)).map(task=>({...task,evidence:task.related_event_ids.map(id=>events.get(id)).filter(Boolean).join("；")}));
}
export function visibleCharacters(world:WorldDefinition,state:WorldState|null,all:boolean){
  const player=visiblePlayerId(world);if(!all&&!player)return [];
  const known=new Set<string>([player??""]);
  for(const e of visibleEvents(world,state,all)){for(const id of e.participant_character_ids??[])known.add(id);for(const ref of [e.actor_ref,...(e.target_refs??[])])if(ref?.kind==="character")known.add(ref.id);}
  for(const r of state?.relationships??[])known.add(r.character_id);
  for(const p of state?.npc_presence??[])if(p.location_id===state?.current_location_id&&state?.current_location_id)known.add(p.character_id);
  return world.world_bible.characters.filter(c=>c.id!==player&&(all||known.has(c.id))).map(c=>{
    const presence=(state?.npc_presence??[]).find(p=>p.character_id===c.id&&(all||p.location_id===state?.current_location_id));
    return {id:c.id,name:c.name,role:all||presence?c.role:undefined,presence,relationship:state?.relationships.find(r=>r.character_id===c.id),
      ...(all?{secret:c.secret,personality:c.personality,motivation:c.motivation,psychology:c.psychology,attributes:attributes(world,state,c.id),
        goals:(state?.npc_goals??[]).filter(g=>g.character_id===c.id).map(g=>({...g,title:c.goals?.find(d=>d.id===g.goal_id)?.title??g.goal_id})),
        plans:(state?.npc_plans??[]).filter(p=>p.character_id===c.id),memories:(state?.npc_memories??[]).filter(m=>m.character_id===c.id)}:{})};
  });
}
