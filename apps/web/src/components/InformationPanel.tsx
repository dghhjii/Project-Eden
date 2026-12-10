import {useEffect,useState} from "react";
import type {WorldDefinition,WorldState} from "../types";
import {ownAttributes,visibleTasks,visibleCharacters,visiblePlayerId,visibleEvents} from "../lib/uiInformation";
import {requestUiInformation,type UiInformationResponse,type UiInformationGroup} from "../lib/worldClient";
export type InformationTab="overview"|"player"|"characters"|"relationships"|"resources"|"tasks"|"organizations"|"economy"|"mechanisms"|"actions"|"map"|"messages"|"history"|"interactions"|"saves"|"help"|"world";
export function informationTabs(world:WorldDefinition,state:WorldState|null,_all:boolean):{id:InformationTab;label:string;icon:string}[]{
  const rows:{id:InformationTab;label:string;icon:string}[]=[{id:"overview",label:"总览",icon:"◈"},{id:"player",label:"人物状态",icon:"人"},{id:"characters",label:"人物档案",icon:"册"},{id:"relationships",label:"关系",icon:"联"},{id:"resources",label:"物品资源",icon:"箱"}];
  rows.push({id:"tasks",label:"目标任务",icon:"✓"});
  if(world.world_bible.factions.length||(state?.faction_states??[]).length)rows.push({id:"organizations",label:"组织势力",icon:"旗"});
  rows.push({id:"economy",label:"经济权益",icon:"币"});
  if(world.world_bible.mechanics||state?.entity_states?.length)rows.push({id:"world",label:"世界演化",icon:"地"});
  rows.push({id:"actions",label:"主动行动",icon:"▶"});if(world.world_bible.locations.length)rows.push({id:"map",label:"世界地图",icon:"▦"});rows.push({id:"mechanisms",label:"机制",icon:"✦"},{id:"interactions",label:"人物互动",icon:"话"},{id:"messages",label:"消息中心",icon:"讯"},{id:"history",label:"对白历史",icon:"历"},{id:"saves",label:"存档",icon:"存"},{id:"help",label:"玩法帮助",icon:"?"});return rows;
}
function Rows({items}:{items:{label:string;value:string|number|boolean}[]}){
  return <dl className="ui-rows">{items.map((r,i)=><div key={i}><dt>{r.label}</dt><dd>{typeof r.value==="boolean"?r.value?"是":"否":r.value}</dd></div>)}</dl>;
}
function Groups({groups,expandFirst=true}:{groups:UiInformationGroup[];expandFirst?:boolean}){const [query,setQuery]=useState("");const [limit,setLimit]=useState(24);const filtered=groups.filter(g=>!query.trim()||g.title.includes(query.trim())||g.rows.some(r=>r.label.includes(query.trim())||r.value.includes(query.trim())));return groups.length?<><label className="ui-group-search">查找记录<input aria-label="查找当前记录" value={query} onChange={e=>{setQuery(e.target.value);setLimit(24)}}/></label><small>当前显示 {Math.min(filtered.length,limit)}/{filtered.length} 条</small>{filtered.slice(0,limit).map((g,i)=><details className="ui-info-card" key={g.id+":"+i} open={expandFirst&&i<4}><summary>{g.title}</summary><Rows items={g.rows}/></details>)}{filtered.length>limit&&<button type="button" onClick={()=>setLimit(n=>n+24)}>显示更多记录</button>}</>:<p className="ui-muted">没有当前可见的记录。</p>;}
const taskStatuses:Record<string,string>={open:"待开始",in_progress:"进行中",blocked:"受阻",completed:"已完成",cancelled:"已取消",active:"进行中",suspended:"暂缓",failed:"未达成"};
export function InformationPanel({world,state,sessionId,online,apiState,tab,all}:{world:WorldDefinition;state:WorldState|null;sessionId:string|null;online:boolean;apiState:WorldState|null;tab:InformationTab;all:boolean}){
  const [remote,setRemote]=useState<{world:WorldDefinition;state:WorldState|null;sessionId:string|null;all:boolean;data:UiInformationResponse}|null>(null);
  const [notice,setNotice]=useState("");
  const needs=tab==="organizations"||tab==="economy"||tab==="resources"||tab==="player"||tab==="world"||tab==="characters"||tab==="tasks"&&all;
  useEffect(()=>{if(!needs||!online)return;const ctl=new AbortController();setNotice("正在读取本机制度记录……");setRemote(null);
    void requestUiInformation(world,apiState,sessionId,all,ctl.signal,tab==="world",tab==="characters",tab==="tasks").then(data=>{if(ctl.signal.aborted)return;if(data.revision!==(state?.turn_index??0)){setNotice("状态版本已变化，请重新打开面板。");return;}setRemote({world,state,sessionId,all,data});setNotice("");}).catch(()=>{if(!ctl.signal.aborted)setNotice("本机制度记录不可用。");});
    return()=>ctl.abort();},[needs,online,world,state,sessionId,apiState,all,tab]);
  const data=remote&&remote.world===world&&remote.state===state&&remote.sessionId===sessionId&&remote.all===all?remote.data:null;
  const attrs=ownAttributes(world,state),people=visibleCharacters(world,state,all),tasks=visibleTasks(world,state,all),player=visiblePlayerId(world);
  const visibleIds=new Set(people.map(c=>c.id));if(player)visibleIds.add(player);
  const names=(id:string)=>visibleIds.has(id)?world.world_bible.characters.find(c=>c.id===id)?.name??id:"未获知人物";
  const events=visibleEvents(world,state,all);
  const goals=(state?.npc_goals??[]).filter(g=>all||!!player&&g.character_id===player);
  if(tab==="overview"||tab==="player"||tab==="tasks")return <div className="ui-info-content">
    {tab!=="tasks"&&<><h3>身份与属性</h3><Rows items={[{label:"姓名",value:world.protagonist_name},{label:"身份",value:world.protagonist_role},...attrs.map(a=>({label:a.label,value:String(a.value)+(a.unit?" "+a.unit:"")}))]}/></>}
    {(tab==="overview"||tab==="tasks")&&tasks.length>0&&<section className="world-task-list"><b>当前任务</b>{(tab==="overview"?tasks.slice(-3):tasks).map(t=><div className="world-task-row" key={t.id}><div><b>{t.title}</b><em>{taskStatuses[t.status]??t.status}</em></div><p>{t.owner_character_ids.map(names).join("、")}</p>{tab==="tasks"&&t.description&&<p>{t.description}</p>}<div className="world-progress-track"><i style={{width:t.progress+"%"}}/></div><small>{t.progress}%</small>{t.evidence&&<small className="world-task-evidence">依据：{t.evidence}</small>}</div>)}</section>}
    {tab==="tasks"&&goals.map(g=><div className="ui-info-card" key={g.character_id+":"+g.goal_id}><b>{names(g.character_id)} · {world.world_bible.characters.find(c=>c.id===g.character_id)?.goals?.find(d=>d.id===g.goal_id)?.title??g.goal_id}</b><p>{taskStatuses[g.status]??g.status} · {g.progress}%</p><p>{g.current_step}</p></div>)}
    {tab==="tasks"&&!tasks.length&&!goals.length&&<p>当前没有可见任务或目标。</p>}
    {tab==="tasks"&&all&&online&&<section><h3>已接受剧情流程</h3>{notice&&<p role="status">{notice}</p>}{data&&<Groups key="processes" groups={data.processes}/>}<small>展示既有 NPL 流程及其真实等待游标；不会自动推进时间或改变流程。</small></section>}
    {tab==="overview"&&<><h3>在场人物</h3>{people.filter(c=>c.presence?.location_id===state?.current_location_id).map(c=><div key={c.id}>{c.name} · {c.presence?.activity}</div>)}</>}
    {tab==="player"&&<>{data&&data.player.length>0&&<Groups groups={data.player}/>}<h3>近期变化</h3>{events.slice(-6).reverse().map(e=><p key={e.id}>{e.summary}</p>)}</>}
  </div>;
  if(tab==="characters"&&online)return <div className="ui-info-content"><h3>当前世界人物档案</h3>{notice&&<p role="status">{notice}</p>}{data&&<Groups key={String(all)} groups={data.characters} expandFirst={false}/>}<small>仅显示当前真实存在的人物；隐藏信息模式不展示未获知的个人档案。</small></div>;
  if(tab==="characters")return <div className="ui-info-content">{people.length?people.map(c=><details key={c.id} className="ui-info-card"><summary>{c.name}{c.role?" · "+c.role:""}</summary><Rows items={[...(c.presence?[{label:"位置",value:world.world_bible.locations.find(l=>l.id===c.presence?.location_id)?.name??c.presence.location_id},{label:"活动",value:c.presence.activity}]:[]),...(c.relationship?[{label:"与你的关系",value:c.relationship.label+" "+c.relationship.score}]:[])]}/>{all&&<><Rows items={[{label:"性格",value:c.personality?.join("、")??""},{label:"动机",value:c.motivation??""},{label:"秘密",value:c.secret??""},...(c.attributes??[]).map(a=>({label:a.label,value:String(a.value)})),...Object.entries(c.psychology?.facets??{}).map(([label,value])=>({label,value})),...Object.entries(c.psychology?.values??{}).map(([label,value])=>({label,value}))]}/>{c.goals?.map(g=><p key={g.goal_id}>目标：{g.title} · {g.progress}% · {g.current_step}</p>)}{c.plans?.map(p=><div key={p.id}><b>{p.title} · {p.status}</b><p>{p.rationale}</p>{p.steps.map(s=><p key={s.id}>{s.title} · {s.status} · {s.progress}%</p>)}</div>)}{c.memories?.map(m=><p key={m.id}>记忆：{m.content}</p>)}</>}</details>):<p>当前没有已知人物。</p>}</div>;
  if(tab==="relationships")return <div className="ui-info-content"><Rows items={(state?.relationships??[]).filter(r=>visibleIds.has(r.character_id)).map(r=>({label:names(r.character_id),value:r.label+" "+r.score}))}/>{all&&(state?.npc_relationships??[]).map(r=><details className="ui-info-card" key={r.source_character_id+":"+r.target_character_id}><summary>{names(r.source_character_id)} → {names(r.target_character_id)}</summary><Rows items={[{label:"熟悉",value:r.familiarity},{label:"好感",value:r.affinity},{label:"信任",value:r.trust},{label:"尊重",value:r.respect},{label:"紧张",value:r.tension}]}/></details>)}</div>;
  if(tab==="world")return <div className="ui-info-content"><h3>地区、技术与制度演化明细</h3>{notice&&<p role="status">{notice}</p>}{data&&<Groups groups={data.evolution}/>}<small>明细取自真实当前存档及最近一期回执；不恢复已裁剪历史，不提供未审核的政策编辑或借贷。</small></div>;
  if(tab==="organizations"||tab==="economy"||tab==="resources")return <div className="ui-info-content">{!online?<p>离线预览不提供制度账目。</p>:notice&&<p role="status">{notice}</p>}{data&&<Groups groups={tab==="organizations"?data.organizations:tab==="economy"?[...data.economy,...data.rights]:[...data.assets,...data.rights]}/>}</div>;
  return null;
}
