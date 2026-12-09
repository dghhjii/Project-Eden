import { useState } from "react";
import type { WorldDefinition } from "../types";

type EntityRow = { ref?: { kind?: string; id?: string }; components?: Record<string,{ data?: Record<string,unknown> }> };
type Trigger = "elapsed" | "owner_death" | "player_death";
const POLICY="eden_npl3_rewind_policy";
const LIFE="eden_npl3_life_policy";

export function NpcLoopReviewPanel({world,busy,onEdit}:{world:WorldDefinition;busy:boolean;onEdit:(world:WorldDefinition)=>Promise<void>|void}) {
  const bible=world.world_bible as typeof world.world_bible & {entities?:EntityRow[]};
  const entities=bible.entities ?? [];
  const isLoop=(row:EntityRow)=>row.ref?.kind==="rewind_policy" && !!row.components?.[POLICY]?.data?.reset_trigger;
  const existing=entities.find(isLoop);
  const config=existing?.components?.[POLICY]?.data;
  const npcs=bible.characters.filter(c=>c.name!==world.protagonist_name);
  const hero=bible.characters.find(c=>c.name===world.protagonist_name);
  const [owner,setOwner]=useState(String(config?.owner_id ?? npcs[0]?.id ?? ""));
  const [keepers,setKeepers]=useState<string[]>(Array.isArray(config?.memory_keepers) ? config.memory_keepers.filter((id):id is string=>typeof id==="string") : [owner]);
  const [trigger,setTrigger]=useState<Trigger>((config?.reset_trigger as Trigger) ?? "elapsed");
  const [minutes,setMinutes]=useState(Number(config?.loop_after_minutes ?? 10080));
  const [restores,setRestores]=useState(Number(config?.max_restores ?? 3));
  const [distance,setDistance]=useState(Number(config?.max_turn_distance ?? 512));
  const hasLife=(id?:string)=>!!id && entities.some(row=>row.components?.[LIFE]?.data?.owner_id===id);
  const deathReady=trigger==="elapsed" || hasLife(trigger==="owner_death"?owner:hero?.id);
  const valid=npcs.some(c=>c.id===owner) && keepers.includes(owner) && keepers.length>=1 && keepers.length<=8 &&
    keepers.every(id=>npcs.some(c=>c.id===id)) && deathReady &&
    Number.isInteger(restores)&&restores>=1&&restores<=8 &&
    Number.isInteger(distance)&&distance>=1&&distance<=1024 &&
    (trigger!=="elapsed" || (Number.isInteger(minutes)&&minutes>=1&&minutes<=5256000));
  const apply=(remove=false)=>{
    if (busy || (!remove&&!valid)) return;
    const next=JSON.parse(JSON.stringify(world)) as WorldDefinition;
    const target=next.world_bible as typeof bible;
    const retained=(target.entities ?? []).filter(row=>!isLoop(row));
    if (!remove) {
      // Keep the other reviewed world entities untouched; choose a noncolliding
      // identifier, then use the existing versioned manual review operation.
      let id=existing?.ref?.id ?? "npc-opening-loop";
      let n=1;
      while(retained.some(row=>row.ref?.kind==="rewind_policy"&&row.ref?.id===id)) id="npc-opening-loop-"+n++;
      const data={owner_id:owner,memory_keepers:keepers,reset_trigger:trigger,max_turn_distance:distance,max_restores:restores,
        ...(trigger==="elapsed"?{loop_after_minutes:minutes}:{})};
      const row={ref:{kind:"rewind_policy",id},name:"隐藏轮回",provenance:{source_kind:"creative_addition",source_excerpt:"",
        note:"玩家在世界审核阶段明确设置的NPC轮回政策。"},components:{[POLICY]:{type_id:POLICY,schema_version:1,data}}};
      retained.push(row);
    }
    target.entities=retained;
    void onEdit(next);
  };
  if(!npcs.length)return null;
  return <details className="preview-card">
    <summary>NPC 轮回与记忆继承{existing?"（已配置）":""}</summary>
    <p>只在确认新存档后生效。世界回到开局，指定 NPC 保留上一轮亲历或已知的有限记忆；其他人物及客观状态恢复。游戏中不自动公开谁拥有此能力。</p>
    <label>轮回能力持有人 <select aria-label="轮回能力持有人" value={owner} disabled={busy} onChange={event=>{
      const id=event.currentTarget.value;setOwner(id);setKeepers(old=>[id,...old.filter(other=>other!==id)].slice(0,8));
    }}>{npcs.map(c=><option value={c.id} key={c.id}>{c.name}</option>)}</select></label>
    <div>记忆继承者（最多8名，能力持有人必须选中）</div>
    {npcs.map(c=><label key={c.id} style={{display:"block"}}><input type="checkbox" checked={keepers.includes(c.id)}
      disabled={busy || c.id===owner || (!keepers.includes(c.id)&&keepers.length>=8)}
      onChange={event=>{const checked=event.currentTarget.checked;setKeepers(old=>checked?[...old,c.id]:old.filter(id=>id!==c.id));}}/>{c.name}</label>)}
    <label>自动重置条件 <select aria-label="自动重置条件" value={trigger} disabled={busy} onChange={event=>setTrigger(event.currentTarget.value as Trigger)}>
      <option value="elapsed">游戏时间到期</option>
      <option value="owner_death">持有人死亡</option>
      <option value="player_death">玩家角色死亡</option>
    </select></label>
    {!deathReady&&<p role="status">死亡触发需要该人物已审核的生命属性与生命策略。可先通过高级世界 JSON 修订补充，或者选时间触发。</p>}
    {trigger==="elapsed"&&<label>开局后游戏分钟数 <input aria-label="轮回间隔（游戏分钟）" type="number" min={1} max={5256000} value={minutes} disabled={busy} onChange={e=>setMinutes(Number(e.currentTarget.value))}/></label>}
    <label>最大轮回次数 <input type="number" min={1} max={8} value={restores} disabled={busy} onChange={e=>setRestores(Number(e.currentTarget.value))}/></label>
    <label>单轮最大回合数 <input type="number" min={1} max={1024} value={distance} disabled={busy} onChange={e=>setDistance(Number(e.currentTarget.value))}/></label>
    <small>已结算的模型费用不会重置；旧时间线记忆不是当前事实。超过存档安全容量或轮回次数后不再自动回溯。</small>
    <div><button type="button" className="button-quiet" disabled={busy||!valid} onClick={()=>apply()}>生成轮回配置修订版（不开始游戏）</button>
    {existing&&<button type="button" className="button-quiet" disabled={busy} onClick={()=>apply(true)}>移除轮回配置</button>}</div>
  </details>;
}
