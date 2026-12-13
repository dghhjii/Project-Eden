import { useEffect, useState } from "react";
import type { ReviewDraft } from "../types";

const API = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
const BASE = API + "/api/worlds/construction";
const KEY = "eden-wcs-task";
type Stage = { number: number; name: string; status: string; product: Record<string, unknown> | null };
type Task = { task_id: string; status: string; stages: Stage[]; error: string | null;
  resume_stage?: number|null; resume_count?:number; model_elapsed_ms?:number;
  budget: { limit_usd: number; charged_usd: number; reserved_usd: number; remaining_usd: number; charges: { stage: number; model: string; input_tokens: number | null; output_tokens: number | null; source: string; elapsed_ms?:number|null; failure_code?:string|null; error_paths?:string[] }[] };
  events: { cursor: number; kind: string; stage: number | null }[] };
type Location = { id: string; name: string; description: string; location_level?: string | null; parent_location_id?: string | null; connections?: string[] };
type Person = { id: string; name: string };
type Edge = { source_kind: string; source_id: string; target_kind: string; target_id: string; relation_type: string; evidence?: string };
const statuses: Record<string,string> = { queued:"排队",running:"执行中",stage_ready:"阶段交接",completed:"完成",pending:"待执行",failed:"失败",budget_stopped:"预算停止",interrupted:"中断",discarded:"已丢弃",confirmed:"已确认" };
const active = (status: string) => ["queued","running","stage_ready"].includes(status);
export function rememberedConstruction(): string | null { try { const id=localStorage.getItem(KEY); return id && /^[a-f0-9]{32}$/.test(id) ? id : null; } catch { return null; } }
export function forgetConstruction() { try { localStorage.removeItem(KEY); } catch { /* unavailable */ } }
class ConstructionHttpError extends Error { constructor(public status:number,message:string){super(message);} }
async function call<T>(path: string, body?: object): Promise<T> {
  // The job runs on the server. A lost poll must never restart a paid stage.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), body === undefined ? 15_000 : 60_000);
  try {
    const options: RequestInit = { signal: controller.signal };
    if (body !== undefined) {
      options.method = "POST";
      options.headers = {"Content-Type": "application/json"};
      options.body = JSON.stringify(body);
    }
    const r = await fetch(BASE + path, options);
    if (!r.ok) {
      let message = "构筑接口 HTTP " + r.status;
      try {
        const payload = await r.json();
        if (typeof payload.detail === "string") message = payload.detail;
      } catch { /* no JSON error body */ }
      throw new ConstructionHttpError(r.status, message);
    }
    return await r.json() as T;
  } catch (error) {
    if (controller.signal.aborted) {
      throw new Error(body === undefined
        ? "读取进度超时，正在重新连接原任务。"
        : "构筑请求超时，请重新打开原任务核对进度。");
    }
    throw error;
  } finally {
    clearTimeout(timer);
  }
}
export async function startConstruction(prompt:string,source_text:string,source_name:string) {
  // Reuse the ID on a lost start response; never silently start another job.
  const existing=rememberedConstruction();
  const id=existing || Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,"0")).join("");
  localStorage.setItem(KEY,id);
  if(existing) return existing;
  try{await call<Task>("",{task_id:id,prompt,source_text,source_name});}catch(e){if(e instanceof ConstructionHttpError&&e.status>=400&&e.status<500)forgetConstruction();throw e;}
  return id;
}

export function ConstructionMap({locations}:{locations:Location[]}) {
  const [parent,setParent]=useState<string|null>(null);
  const selected=locations.find(l=>l.id===parent);
  const children=locations.filter(l=>(l.parent_location_id||null)===(selected?.id||null));
  const nodes=children.map((l,i)=>({...l,x:70+(i%4)*165,y:52+Math.floor(i/4)*94}));
  const edges=nodes.flatMap(n=>(n.connections||[]).filter(id=>id>n.id).map(id=>[n,nodes.find(x=>x.id===id)] as const)).filter(pair=>pair[1]);
  return <section><h2>二维地点层级</h2><p>布局为本地确定性预览，不代表真实地理距离。</p>
    {selected&&<button onClick={()=>setParent(selected.parent_location_id||null)}>↑ 返回上层</button>} <strong>{selected?.name||"世界总览"}</strong>
    {selected&&<p>{selected.description}</p>}
    <svg viewBox={`0 0 680 ${Math.max(120,Math.ceil(nodes.length/4)*94+30)}`} style={{width:"100%",maxHeight:560}} role="img" aria-label="二维地图">
      {edges.map(([a,b])=><line key={a.id+b!.id} x1={a.x} y1={a.y} x2={b!.x} y2={b!.y} stroke="#64748b" strokeWidth="2"/>)}
      {nodes.map(n=><g key={n.id} onClick={()=>setParent(n.id)} style={{cursor:"pointer"}}><rect x={n.x-65} y={n.y-24} width="130" height="48" rx="6" fill="#dbeafe" stroke="#64748b"/><text x={n.x} y={n.y} textAnchor="middle" fill="#172554" fontSize="12">{n.name.slice(0,10)}</text><text x={n.x} y={n.y+15} textAnchor="middle" fill="#475569" fontSize="10">{n.location_level||"地点"}</text></g>)}
    </svg>
    {children.map(l=><button key={l.id} className="button-quiet" onClick={()=>setParent(l.id)}>{l.name}</button>)}
    {!children.length&&<p>此地点没有已构筑的下级空间。</p>}
  </section>;
}
export function ConstructionRelations({characters,factions,edges}:{characters:Person[];factions:Person[];edges:Edge[]}) {
  const nodes=[...characters.map(n=>({...n,key:"character:"+n.id})),...factions.map(n=>({...n,key:"faction:"+n.id}))].slice(0,64).map((n,i)=>({...n,x:70+(i%4)*165,y:45+Math.floor(i/4)*76}));
  const byKey=new Map(nodes.map(n=>[n.key,n]));
  const valid=edges.filter(e=>byKey.has(e.source_kind+":"+e.source_id)&&byKey.has(e.target_kind+":"+e.target_id)&&!(e.source_kind===e.target_kind&&e.source_id===e.target_id));
  return <section><h2>人物与组织关系候选</h2><p>虚线为待审核关系，尚未成为正式世界事实。</p>
    <svg viewBox={`0 0 680 ${Math.max(100,Math.ceil(nodes.length/4)*76+25)}`} style={{width:"100%",maxHeight:620}} role="img" aria-label="候选关系图">
      {valid.map((e,i)=>{const a=byKey.get(e.source_kind+":"+e.source_id)!;const b=byKey.get(e.target_kind+":"+e.target_id)!;return <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="#64748b" strokeDasharray="5 4"><title>{e.relation_type}</title></line>;})}
      {nodes.map(n=><g key={n.key}><rect x={n.x-60} y={n.y-20} width="120" height="40" rx="8" fill={n.key.startsWith("faction:")?"#e9d5ff":"#dcfce7"} stroke="#64748b"/><text x={n.x} y={n.y+4} textAnchor="middle" fill="#172554" fontSize="12">{n.name.slice(0,10)}</text></g>)}
    </svg>
    {edges.map((e,i)=><p key={i}>{byKey.get(e.source_kind+":"+e.source_id)?.name||e.source_id} — {e.relation_type} — {byKey.get(e.target_kind+":"+e.target_id)?.name||e.target_id} · {valid.includes(e)?"待审核":"无效端点，已隔离"} {e.evidence||""}</p>)}
  </section>;
}

export function ConstructionStudio({id,onReview,onExit}:{id:string;onReview:(review:ReviewDraft)=>void;onExit:()=>void}) {
  const [task,setTask]=useState<Task|null>(null),[error,setError]=useState(""),[busy,setBusy]=useState(false),[selected,setSelected]=useState(1),[missing,setMissing]=useState(false),[pollVersion,setPollVersion]=useState(0);
  useEffect(()=>{
    let stopped=false;let timer:ReturnType<typeof setTimeout>|undefined;
    const poll=async()=>{try{const t=await call<Task>("/"+id);if(stopped)return;setTask(t);setError("");if(active(t.status))timer=setTimeout(poll,1200);}
    catch(e){if(stopped)return;setError(e instanceof Error?e.message:"连接中断");if(e instanceof ConstructionHttpError&&e.status===404){setMissing(true);return;}timer=setTimeout(poll,2500);}};
    void poll();return()=>{stopped=true;if(timer)clearTimeout(timer);};
  },[id,pollVersion]);
  const products=Object.fromEntries((task?.stages||[]).map(s=>[s.number,s.product]));
  const repair=products[6];
  if(repair&&typeof repair.repair_stage==="number"){
    if(repair.repair&&typeof repair.repair==="object") products[repair.repair_stage]=repair.repair as Record<string,unknown>;
    else if(repair.repair_fields&&typeof repair.repair_fields==="object") products[repair.repair_stage]={...products[repair.repair_stage],...(repair.repair_fields as Record<string,unknown>)};
  }
  const locations=(products[3]?.locations||[]) as Location[];
  const characters=(products[5]?.characters||[]) as Person[];
  const factions=(products[4]?.factions||[]) as Person[];
  const edges=(products[5]?.relationships||[]) as Edge[];
  const perform=async(review:boolean)=>{if(busy)return;setBusy(true);try{if(review)onReview(await call<ReviewDraft>("/"+id+"/review",{}));else{await call<Task>("/"+id+"/discard",{});forgetConstruction();onExit();}}catch(e){setError(e instanceof Error?e.message:"操作失败");}finally{setBusy(false);}};
  const resume=async()=>{if(busy||!task?.resume_stage)return;setBusy(true);setError("");try{const t=await call<Task>("/"+id+"/resume",{});setTask(t);setSelected(task.resume_stage);setPollVersion(v=>v+1);}catch(e){setError(e instanceof Error?e.message:"续接失败");setPollVersion(v=>v+1);}finally{setBusy(false);}};
  return <main className="preview-page" aria-label="世界构筑工作台"><header className="preview-header"><strong>世界构筑工作台</strong><span>{task?statuses[task.status]||task.status:"连接中"}</span></header>
    <section className="preview-card"><h1>{task?.status==="completed"?"构筑完成，等待审核":task?.resume_stage?"构筑暂停，可继续":active(task?.status||"queued")?"世界正在构筑":"构筑任务"}</h1><p>已完成成果会保存；只有全部阶段完成才能进入审核。</p>
      {task&&<><p>阶段 {task.stages.filter(s=>s.status==="completed").length} / 7</p><progress max={7} value={task.stages.filter(s=>s.status==="completed").length}/>
      <p>应用侧费用 US$ {task.budget.charged_usd.toFixed(6)} · 预留 {task.budget.reserved_usd.toFixed(6)} · 剩余 {task.budget.remaining_usd.toFixed(6)} / 0.50</p>
      {typeof task.model_elapsed_ms==="number"&&<p>已结算调用累计耗时 {(task.model_elapsed_ms/1000).toFixed(1)} 秒 · 已调用 {task.budget.charges.length} 次</p>}
      {task.budget.charges.map((c,i)=><div key={i}><p>阶段 {c.stage} · {c.model} · 输入 {c.input_tokens??"未返回"} / 输出 {c.output_tokens??"未返回"} token · {c.source}{typeof c.elapsed_ms==="number"? " · "+(c.elapsed_ms/1000).toFixed(1)+"秒":""}</p>
      {c.failure_code&&<p>失败类型：{c.failure_code}{c.error_paths?.length?" · "+c.error_paths.join("；"):""}</p>}</div>)}</>}
      {error&&<p role="alert">{error}（不自动重新构筑）</p>}{task?.error&&<p role="alert">{task.error}</p>}{task?.resume_stage&&<p>可从第 {task.resume_stage} 阶段继续；此前成果及已结算费用不清除。继续会按剩余预算发起新调用，不自动退款。</p>}
    </section>
    {!task&&<div className="preview-actions"><button className="button-quiet" onClick={onExit}>返回首页（保留任务编号）</button>{missing&&<button className="button-quiet" onClick={()=>{forgetConstruction();onExit();}}>清除不存在的任务编号</button>}</div>}
    {task&&<><section className="preview-card"><h2>阶段成果</h2>{task.stages.map(s=><button key={s.number} className="button-quiet" onClick={()=>setSelected(s.number)} aria-pressed={selected===s.number}>{s.number}. {s.name} · {statuses[s.status]||s.status}</button>)}<pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere",maxHeight:350,overflow:"auto"}}>{products[selected]?JSON.stringify(products[selected],null,2):"该阶段暂无已接受成果"}</pre></section>
    {locations.length>0&&<section className="preview-card"><ConstructionMap locations={locations}/></section>}
    {(characters.length>0||factions.length>0)&&<section className="preview-card"><ConstructionRelations characters={characters} factions={factions} edges={edges}/></section>}
    <section className="preview-card"><h2>任务事件</h2>{task.events.map(e=><p key={e.cursor}>#{e.cursor} {e.stage?"阶段 "+e.stage+" · ":""}{e.kind}</p>)}</section>
    <div className="preview-actions">{task.resume_stage&&<button className="button-primary" disabled={busy} onClick={()=>void resume()}>从第 {task.resume_stage} 阶段继续</button>}{task.status==="completed"&&<button className="button-primary" disabled={busy} onClick={()=>void perform(true)}>进入统一审核</button>}{!active(task.status)&&!["confirmed","discarded"].includes(task.status)&&<button className="button-quiet" disabled={busy} onClick={()=>void perform(false)}>丢弃构筑</button>}<button className="button-quiet" onClick={()=>{if(task.status==="confirmed"||task.status==="discarded")forgetConstruction();onExit();}}>返回首页（保留任务）</button></div></>}
  </main>;
}
