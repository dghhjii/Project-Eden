import { useEffect, useRef, useState } from "react";
import type { ReviewDraft } from "../types";
import { discardReviewWorld } from "../lib/worldClient";

const api = (path: string) => (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "") + path;
const requestId = () => globalThis.crypto.randomUUID();
const askBody = (text: string, paid: boolean) =>
  ({ text: text.trim(), request_id: requestId(), max_cost_usd: paid ? "0.02" : "0" });

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(api(path), {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(typeof error?.detail === "string" ? error.detail : "请求未核实，请先刷新当前页面。");
  }
  return await response.json() as T;
}
const err = (error: unknown) => error instanceof Error ? error.message : "本机服务未响应。";

export function startLocalBlueprint(prompt: string, identity: string, sourceText: string, sourceName: string, prior?: ReviewDraft|null) {
  return post<ReviewDraft>("/api/worlds/blueprint", {
    prompt, ...(identity.trim() ? { identity: identity.trim() } : {}),
    source_text: sourceText, source_name: sourceName,
    ...(prior ? {draft_id:prior.draft_id,expected_revision_id:prior.revision.revision_id} : {}),
  });
}
const fields: Record<string,string> = {
  title:"标题", identity:"玩家身份", protagonist:"主角", guide:"开场角色",
  location:"开场地点", archive:"案牍房", organization:"机构", meeting_required:"必需会议", weekdays:"值班日",
};
type DraftReply = { reply:string; patch:Record<string,unknown>; offer:string|null; usage:{estimated_usd:number} };
type HelpReply = {
  category:"conditions"|"fix"|"development"|"unknown"; reply:string;
  proposal_status?:"offered"|"unavailable"|"not_requested";
  evidence:{turn:number; day:number; minute:number; location:string|null; present:string[]; facts:{id:string;turn:number;summary:string}[]};
  offer:{token:string; label:string; minutes:number}|null;
  usage:{estimated_usd:number};
};
type Committed = { status:"committed"; turn:number; location:string; receipt:string };

function PaidConsent({ paid, onPaid, disabled }: {paid:boolean;onPaid:(value:boolean)=>void;disabled:boolean}) {
  return <label><input type="checkbox" checked={paid} disabled={disabled}
    onChange={event=>onPaid(event.currentTarget.checked)}/>同意发送这次请求，助手模型费用预留最多 US$0.02</label>;
}

export function BlueprintChat({ draft, setDraft, onPreview, onExit }: {
  draft:ReviewDraft|null; setDraft:(draft:ReviewDraft|null)=>void; onPreview:(draft:ReviewDraft)=>void; onExit:()=>void;
}) {
  const [premise,setPremise]=useState("");
  const [question,setQuestion]=useState("");
  const [paid,setPaid]=useState(false);
  const [reply,setReply]=useState<DraftReply|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const locking=useRef(false);
  async function run(action:()=>Promise<void>){
    if(locking.current)return;
    locking.current=true;setBusy(true);setError("");
    try{await action();}catch(error){setError(err(error));}
    finally{locking.current=false;setBusy(false);}
  }
  const data=draft?.candidates.blueprint;
  const readiness=draft?.candidates.wcs_readiness as {gaps?:{code:string;detail:string}[];meeting_checks?:{minute:number;available:boolean}[];opening_rule_preview?:{count:number}}|undefined;
  const path=draft?"/api/worlds/review/"+encodeURIComponent(draft.draft_id)+"/assistant":"";
  return <main className="setup-page">
    <header className="setup-header"><button className="back-link" disabled={busy}
      onClick={()=>void run(async()=>{if(draft)await discardReviewWorld(draft);setDraft(null);onExit();})}>← 关闭构筑</button><h1>聊着构筑世界</h1></header>
    <section className="setup-card" aria-label="构筑助手">
      {!draft ? <form onSubmit={event=>{event.preventDefault();void run(async()=>{
        setDraft(await startLocalBlueprint(premise,"","",""));
      });}}>
        <label className="field-label">你的世界设定<textarea aria-label="构筑助手设定" value={premise}
          maxLength={6000} rows={4} onChange={event=>setPremise(event.currentTarget.value)}/></label>
        <button disabled={busy||!premise.trim()}>准备本地草稿（免费）</button>
      </form> : <>
        <p>当前草稿第 {draft.revision.number} 版 · 尚未建档 · {readiness?.opening_rule_preview?.count ?? 0} 项开局普通行动</p>
        <ul>{data && Object.entries(data.fields).filter(([name])=>fields[name]).map(([name,value])=>
          <li key={name}>{fields[name]}：{Array.isArray(value)?value.length?value.join("、"):"每天":
            typeof value==="boolean"?value?"是":"否":String(value)}</li>)}</ul>
        {draft.candidates.equity_candidate && <p>待审核 · {draft.candidates.equity_candidate.opening_narration}</p>}
        {draft.candidates.equity_hint && <p>{draft.candidates.equity_hint}</p>}
        {readiness?.gaps?.map(gap=><p key={gap.code} role="status">{gap.detail}</p>)}
        {readiness?.meeting_checks?.map(check=><p key={check.minute}>
          {Math.floor(check.minute/60)}:{String(check.minute%60).padStart(2,"0")} 会议{check.available?"可用":"不可用"}</p>)}
        <form onSubmit={event=>{event.preventDefault();void run(async()=>{
          setReply(null);setPaid(false);
          setReply(await post<DraftReply>(path,{...askBody(question,paid),expected_revision_id:draft.revision.revision_id}));
        });}}>
          <label className="field-label">这轮想改哪一点？<textarea aria-label="构筑助手消息" value={question}
            maxLength={600} rows={3} onChange={event=>setQuestion(event.currentTarget.value)}/></label>
          <PaidConsent paid={paid} onPaid={setPaid} disabled={busy}/>
          <button disabled={busy||!question.trim()||!paid||!data?.editable}>发送给构筑助手</button>
        </form>
        {reply&&<div aria-label="草稿建议"><p>{reply.reply}</p><small>技术费用估算：US${reply.usage.estimated_usd}</small>
          {reply.offer&&<><ul>{Object.entries(reply.patch).map(([key,value])=>
            <li key={key}>{fields[key]??key}：{JSON.stringify(value)}</li>)}</ul>
          <button disabled={busy} onClick={()=>void run(async()=>{
            setDraft(await post<ReviewDraft>(path+"/apply",{offer:reply.offer,accepted:true,expected_revision_id:draft.revision.revision_id}));
            setReply(null);
          })}>采纳这项草稿修改</button><button disabled={busy} onClick={()=>setReply(null)}>暂不采纳</button></>}
        </div>}
        <button disabled={busy||!data?.previous||!data.editable} onClick={()=>void run(async()=>{
          setDraft(await post<ReviewDraft>(path+"/undo",{expected_revision_id:draft.revision.revision_id}));
          setReply(null);
        })}>撤回上一次修改</button>
        <button disabled={busy} onClick={()=>onPreview(draft)}>预览并审核开局</button>
      </>}
      {error&&<p className="form-error" role="alert">{error}</p>}
    </section>
  </main>;
}

export function GameAssistant({ sessionId, revision, onClose, onCommitted }: {
  sessionId:string; revision:string; onClose:()=>void; onCommitted:()=>Promise<void>;
}) {
  const [question,setQuestion]=useState("");
  const [paid,setPaid]=useState(false);
  const [reply,setReply]=useState<HelpReply|null>(null);
  const [result,setResult]=useState<Committed|null>(null);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const locking=useRef(false);
  const scope=useRef(revision);scope.current=revision;
  useEffect(()=>{setReply(null);setPaid(false);},[revision]);
  const path="/api/sessions/"+encodeURIComponent(sessionId)+"/assistant";
  async function run(action:()=>Promise<void>){
    if(locking.current)return;
    locking.current=true;setBusy(true);setError("");
    try{await action();}catch(error){setError(err(error));}
    finally{locking.current=false;setBusy(false);}
  }
  const categories={conditions:"条件说明",fix:"可经授权操作",development:"需要开发处理",unknown:"证据不足"};
  return <div className="ui-settings-overlay" role="dialog" aria-modal="true" aria-label="遇到问题">
    <section className="setup-card">
      <button disabled={busy} onClick={onClose}>关闭求助</button><h2>遇到问题</h2>
      <p>提问本身不推进回合。只有你确认的原生动作才会执行。</p>
      <form onSubmit={event=>{event.preventDefault();void run(async()=>{
        setResult(null);setReply(null);setPaid(false);
        const answer=await post<HelpReply>(path,{...askBody(question,paid),expected_view_revision:revision});
        if(scope.current===revision)setReply(answer);
      });}}>
        <label className="field-label">哪里卡住了？<textarea aria-label="描述你的问题"
          value={question} maxLength={600} onChange={event=>setQuestion(event.currentTarget.value)}/></label>
        <PaidConsent paid={paid} onPaid={setPaid} disabled={busy}/>
        <button disabled={busy||!paid||!question.trim()}>查看卡点</button>
      </form>
      {reply&&<div aria-label="求助结果"><h3>{reply.offer?"可经授权操作":categories[reply.category]}</h3><p>助手判断（未执行）：{reply.reply}</p>
        {!reply.offer&&reply.proposal_status==="unavailable"&&<p role="status">未找到可确认的移动选项，未执行任何动作。</p>}
        <small>当前第 {reply.evidence.turn} 回合 · 第 {reply.evidence.day} 日 {reply.evidence.location} · 技术费用估算 US${reply.usage.estimated_usd}</small>
        {reply.evidence.facts.length>0&&<ul>{reply.evidence.facts.map(item=>
          <li key={item.id}>第 {item.turn} 回合 · {item.summary}</li>)}</ul>}
        {reply.offer&&<button disabled={busy} onClick={()=>void run(async()=>{
          const offer=reply.offer;
          if(!offer)return;
          setReply(null);
          const completed=await post<Committed>(path+"/execute",{offer:offer.token,accepted:true,expected_view_revision:revision});
          setResult(completed);
          await onCommitted();
        })}>确认前往{reply.offer.label}（{reply.offer.minutes} 分钟）</button>}
      </div>}
      {result&&<p role="status">已到达{result.location}。第 {result.turn} 回合，回执 {result.receipt}。</p>}
      {error&&<p className="form-error" role="alert">{error} 如执行结果不明，请关闭并重新载入存档，不要重复提交。</p>}
    </section>
  </div>;
}
