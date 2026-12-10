import {useEffect,useRef,useState} from "react";
import type {WorldDefinition,WorldState,WorldEventState,StoryTurn} from "../types";
import type {StructuredActionOption} from "../lib/sessionTurnRequest";
import {requestDialogueHistory,type DialogueHistoryEntry} from "../lib/worldClient";
import {visibleEvents,visiblePlayerId,visibleCharacters} from "../lib/uiInformation";

export function eventCategory(event:WorldEventState){
 if(event.importance>=4)return "重要事件";
 if(event.event_type==="npc_arrival"||event.event_type==="npc_interaction")return "人物互动";
 if(event.event_type==="faction_action")return "组织与制度";
 if(event.event_type==="npc_schedule"||event.event_type==="npc_action")return "世界活动";
 return "剧情与行动";
}
export function playerContacts(world:WorldDefinition,state:WorldState|null){
 const actor=visiblePlayerId(world);
 if(!actor||!state)return [];
 return visibleEvents(world,state,false).filter(e=>e.turn_index===state.turn_index&&
  (e.event_type==="npc_arrival"||e.event_type==="npc_interaction")&&
  (e.participant_character_ids.includes(actor)||(e.target_refs??[]).some(r=>r.kind==="character"&&r.id===actor)||
   e.event_type==="npc_arrival"&&e.location_id===state.current_location_id));
}
export function MessageCenter({world,state,all}:{world:WorldDefinition;state:WorldState|null;all:boolean}){
 const [category,setCategory]=useState("全部");
 const [search,setSearch]=useState("");
 const [limit,setLimit]=useState(30);
 const events=visibleEvents(world,state,all).sort((a,b)=>b.turn_index-a.turn_index);
 const visible=events.filter(e=>(category==="全部"||eventCategory(e)===category)&&e.summary.includes(search.trim()));
 const lookup=new Map(events.map(e=>[e.id,e]));
 return <section className="ui-story-tools" aria-label="分类消息">
 <label>消息分类<select aria-label="消息分类" value={category} onChange={e=>{setCategory(e.target.value);setLimit(30)}}>{["全部","重要事件","人物互动","组织与制度","世界活动","剧情与行动"].map(c=><option key={c}>{c}</option>)}</select></label>
 <label>搜索<input aria-label="搜索消息" value={search} onChange={e=>{setSearch(e.target.value);setLimit(30)}}/></label>
 <small>{all?"全部真实记录":"仅玩家可见记录"} · {visible.length} 条保留消息</small>
 {visible.slice(0,limit).map(e=><details className="ui-info-card" key={e.id}><summary>{eventCategory(e)} · {e.world_time||"第 "+e.turn_index+" 回合"} · {e.summary}</summary><p>{e.summary}</p>{(e.caused_by_event_ids??[]).filter(id=>lookup.has(id)).map(id=><p key={id}>前因：{lookup.get(id)?.summary}</p>)}</details>)}
 {!visible.length&&<p>当前没有符合条件的可见记录。</p>}
 {visible.length>limit&&<button type="button" onClick={()=>setLimit(n=>n+30)}>显示更多消息</button>}
 <small>已被底层历史裁剪的事件不会凭空恢复。</small>
 </section>;
}

type HistoryProps={sessionId:string|null;revision:number;snapshot:WorldState|null;local:DialogueHistoryEntry[];busy:boolean;current:StoryTurn};
export function DialogueHistory({sessionId,revision,snapshot,local,busy,current}:HistoryProps){
 const [page,setPage]=useState<{revision:number;entries:DialogueHistoryEntry[];next:number|null}|null>(null);
 const [before,setBefore]=useState<number|null>(null);
 const [error,setError]=useState("");
 const [retry,setRetry]=useState(0);
 const [playing,setPlaying]=useState(false);
 const [index,setIndex]=useState(0);
 const loaded=useRef<number|null>(null);
 useEffect(()=>{setPage(null);setBefore(null);setPlaying(false);loaded.current=null;},[sessionId,revision,snapshot]);
 useEffect(()=>{if(!sessionId||busy)return;
 const ctl=new AbortController();
 void requestDialogueHistory(sessionId,before,ctl.signal).then(value=>{
  if(ctl.signal.aborted)return;
  if(value.revision!==revision){setError("存档已变化，请重新载入。");return;}
  setPage(old=>({revision,entries:before!==null&&old?.revision===revision?
   [...old.entries,...value.entries.filter(x=>!old.entries.some(e=>e.turn_index===x.turn_index))]:value.entries,next:value.next_before}));
  loaded.current=revision;setError("");
 }).catch(e=>{if(!ctl.signal.aborted)setError(e instanceof Error?e.message:"历史读取失败");});
 return()=>ctl.abort();
 },[sessionId,revision,snapshot,before,busy,retry]);
 const entries=sessionId?(page?.revision===revision?page.entries:[]):local.filter(x=>x.turn_index<=revision).slice().reverse();
 const chronological=entries.slice().reverse();
 const selected=chronological[index];
 useEffect(()=>{if(busy)setPlaying(false)},[busy]);
 useEffect(()=>{if(!playing)return;if(!selected){setPlaying(false);return;}
  const timer=window.setTimeout(()=>{if(index+1>=chronological.length)setPlaying(false);else setIndex(i=>i+1)},Math.min(10000,Math.max(1800,(selected.turn.narration.length+selected.turn.dialogue.length)*35)));
  return()=>window.clearTimeout(timer);
 },[playing,index,selected?.turn_index,chronological.length]);
 return <section className="ui-story-tools" aria-label="对白历史">
 <p>{sessionId?"读取已提交的存档对白，不会推进时间。":"仅保留本次临时游玩中的已显示文本。"}</p>
 {error&&<p role="alert">{error} <button type="button" onClick={()=>setRetry(x=>x+1)}>重试</button></p>}
 {sessionId&&loaded.current!==revision&&!error&&<small>读取历史中……</small>}
 <div className="ui-story-buttons"><button type="button" disabled={!entries.length||playing} onClick={()=>{setIndex(0);setPlaying(true)}}>自动回放已有对白</button>{playing&&<button type="button" onClick={()=>setPlaying(false)}>停止回放</button>}</div>
 {playing&&selected&&<article className="ui-info-card" aria-label="历史回放"><b>第 {selected.turn_index} 回合 · {selected.turn.chapter}</b><p>{selected.turn.narration}</p><strong>{selected.turn.speaker_name}</strong><p>{selected.turn.dialogue}</p><small>{index+1}/{chronological.length} · 只读回放，不执行行动</small></article>}
 {entries.map(e=><details className="ui-info-card" key={e.turn_index}><summary>第 {e.turn_index} 回合 · {e.turn.chapter}</summary><p>行动：{e.action}</p><p>{e.turn.narration}</p><b>{e.turn.speaker_name}</b><p>{e.turn.dialogue}</p></details>)}
 {sessionId&&page?.next!=null&&<button type="button" disabled={busy} onClick={()=>{setPlaying(false);setBefore(page.next)}}>加载更早回合</button>}
 {!entries.length&&(!sessionId||loaded.current===revision)&&<p>尚无已提交的对白历史。当前：{current.chapter}</p>}
 </section>;
}
type InteractionProps={world:WorldDefinition;state:WorldState|null;selected:string;onSelect:(id:string)=>void;options:StructuredActionOption[];disabled:boolean;onDraft:(text:string)=>void;onStructured:(option:StructuredActionOption)=>Promise<void>;onMap:()=>void};
export function SceneInteraction({world,state,selected,onSelect,options,disabled,onDraft,onStructured,onMap}:InteractionProps){
 const people=visibleCharacters(world,state,false).filter(c=>c.presence&&c.presence.location_id===state?.current_location_id);
 const target=people.find(c=>c.id===selected);
 const [text,setText]=useState("");
 const named=target?target.name+(people.filter(c=>c.name===target.name).length>1?"（"+target.id+"）":""):selected==="all"&&people.length?"当前在场的"+people.map(c=>c.name).join("、"):"";
 const matches=target?options.filter(o=>o.target&&"character_id" in o.target&&o.target.character_id===target.id):[];
 const contacts=playerContacts(world,state);
 return <section className="ui-story-tools" aria-label="在场人物互动">
 <h3>当前在场人物</h3>
 {contacts.map(e=><p role="status" className="ui-contact-notice" key={e.id}>{e.summary}</p>)}
 {people.length?<><div className="ui-story-buttons">{people.map(p=><button type="button" key={p.id} aria-pressed={selected===p.id} onClick={()=>onSelect(p.id)}>{p.name}{p.presence?.activity?" · "+p.presence.activity:""}</button>)}<button type="button" aria-pressed={selected==="all"} onClick={()=>onSelect("all")}>所有在场人物</button></div>
 {named&&<><label>互动内容<input aria-label="互动内容" value={text} maxLength={100} onChange={e=>setText(e.target.value)} placeholder="想说什么或做什么？"/></label><button type="button" disabled={disabled} onClick={()=>onDraft(("与"+named+"交谈"+(text.trim()?"："+text.trim():"")).slice(0,180))}>填写交谈行动</button><small>先填写自由行动，由你确认提交；NPC反应由现有规则与叙事决定。</small></>}
 {matches.map(o=><button type="button" key={o.selection.option_id} disabled={disabled} onClick={()=>void onStructured(o)}>{o.label} · {o.minutes} 分钟</button>)}
 <button type="button" disabled={disabled} onClick={()=>onDraft("观察在场人物的互动，不主动打断。")}>填写旁观行动</button></>:<p>当前没有已确认在场的其他人物。</p>}
 <button type="button" onClick={onMap}>离开场景 · 选择目的地</button>
 </section>;
}
