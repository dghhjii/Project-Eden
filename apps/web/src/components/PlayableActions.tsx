import {matchingActions,discussionTopic} from "../lib/dialogueReview";
import {useEffect,useState} from "react";
import type {WorldDefinition,WorldState} from "../types";
import type {StructuredActionOption} from "../lib/sessionTurnRequest";
import {requestUiActions,type UiActionCatalogue,type UiMapLocation,type UiOrganizationForm} from "../lib/worldClient";
import {visiblePlayerId,visibleCharacters} from "../lib/uiInformation";
import {ruleDetails,repeatableRule,type SequencePlan} from "../lib/uiRuleDetails";

type Props={dialogue?:string;world:WorldDefinition;displayWorld?:WorldDefinition;state:WorldState|null;apiState:WorldState|null;sessionId:string|null;online:boolean;all:boolean;busy:boolean;locked:boolean;options:StructuredActionOption[];onRefresh:()=>void;cataloguePage:{page:number;query:string}|null;nextPage:number|null;onCatalogue:(value:{page:number;query:string}|null)=>void;waitSequence:SequencePlan|null;onStartSequence:(minutes:number,count:number)=>void;onStartRuleSequence:(option:StructuredActionOption,count:number)=>void;onContact:()=>void;onAction:(command:string)=>Promise<void>;onStructured:(option:StructuredActionOption)=>Promise<void>;tab:"actions"|"map"|"organizations"|"economy"|"tasks"|"resources"|"relations"};
const kindLabels:Record<string,string>={organization:"组织",department:"部门",faction:"派系",alliance:"联盟"};
function Formation({form,disabled,onAction}:{form:UiOrganizationForm;disabled:boolean;onAction:(command:string)=>Promise<void>}){
 const [operation,setOperation]=useState<"创建"|"分裂">("创建");
 const [kind,setKind]=useState(form.kinds[0]??"");
 const [name,setName]=useState("");
 const [members,setMembers]=useState<string[]>([]);
 const command=["组织演化",operation,form.organization,kind,name.trim(),members.join(",")].filter(Boolean).join(" ");
 return <details className="ui-info-card"><summary>{form.name} · 创建或分裂组织</summary>
 <label>方式<select aria-label="组织演化方式" value={operation} onChange={e=>setOperation(e.target.value as "创建"|"分裂")}><option>创建</option>{form.can_split&&<option>分裂</option>}</select></label>
 <label>类型<select aria-label="新组织类型" value={kind} onChange={e=>setKind(e.target.value)}>{form.kinds.map(k=><option key={k} value={k}>{kindLabels[k]||k}</option>)}</select></label>
 <label>名称<input aria-label="新组织名称" maxLength={60} value={name} onChange={e=>setName(e.target.value)} placeholder="不含空格"/></label>
 <fieldset><legend>参与成员（独立意愿由系统判断）</legend>{form.members.map(m=><label key={m.id}><input type="checkbox" checked={members.includes(m.id)} onChange={e=>setMembers(old=>e.target.checked?[...old,m.id]:old.filter(x=>x!==m.id))}/>{m.name}</label>)}</fieldset>
 <button type="button" disabled={disabled||!kind||!name.trim()||/\s/.test(name.trim())||command.length>180||(operation==="分裂"&&!members.length)} onClick={()=>void onAction(command)}>提交{operation}申请</button>
 <small>不保证成员同意或创建成功，按既有组织演化规则结算。</small></details>;
}
function MapView({locations,world,state,all,disabled,onAction}:{locations:UiMapLocation[];world:WorldDefinition;state:WorldState|null;all:boolean;disabled:boolean;onAction:(command:string)=>Promise<void>}){
 const [selected,setSelected]=useState(state?.current_location_id??"");
 const [parent,setParent]=useState<string|null>(null);
 const current=locations.find(l=>l.current);
 const chosen=locations.find(l=>l.id===selected)??current;
 const inside=locations.filter(l=>l.parent===parent);
 const shown=inside.length?inside:parent===null?locations.filter(l=>!l.parent):[];
 const people=visibleCharacters(world,state,all);
 return <div className="ui-map">
 <div className="ui-map-toolbar"><button type="button" onClick={()=>setParent(null)}>世界层级</button>{parent&&<button type="button" onClick={()=>setParent(locations.find(l=>l.id===parent)?.parent??null)}>返回上层</button>}<button type="button" onClick={()=>{setParent(current?.parent??null);setSelected(current?.id??"")}}>定位玩家</button></div>
 <small>二维层级示意图，不代表实际比例或距离。</small>
 <div className="ui-map-grid">{shown.map(l=><div className={"ui-map-node"+(l.current?" current":"")} key={l.id}><button type="button" aria-pressed={chosen?.id===l.id} onClick={()=>setSelected(l.id)}>{l.current?"● ":""}{l.name}<small>{l.level??"地点"} · {l.explored?"已探索":"未探索"}</small></button>{locations.some(x=>x.parent===l.id)&&<button type="button" onClick={()=>{setParent(l.id);setSelected(l.id)}}>进入下层地图</button>}{people.filter(c=>c.presence?.location_id===l.id).map(c=><small key={c.id}>{c.name}</small>)}</div>)}</div>
 {!shown.length&&<p>此层没有可见地点。</p>}
 {chosen&&<article className="ui-info-card"><h3>{chosen.name}</h3>{chosen.description&&<p>{chosen.description}</p>}<p>连接：{chosen.connections.map(id=>locations.find(x=>x.id===id)?.name).filter(Boolean).join("、")||"暂无已知连接"}</p>{chosen.current?<p>玩家当前位置</p>:chosen.move?<button type="button" disabled={disabled} onClick={()=>void onAction(chosen.move!)}>前往（{chosen.minutes} 分钟）</button>:<small>{chosen.reason}</small>}</article>}
 <h4>当前可达地点</h4>{locations.filter(l=>l.move).map(l=><button className="ui-map-travel" key={l.id} type="button" disabled={disabled} onClick={()=>void onAction(l.move!)}>{l.name} · {l.minutes} 分钟</button>)}
 </div>;
}
export function PlayableActions(props:Props){
 const [data,setData]=useState<{state:WorldState|null;all:boolean;world:WorldDefinition;sessionId:string|null;focus:string;person:string;value:UiActionCatalogue}|null>(null);
 const [message,setMessage]=useState("");
 const [ruleSearch,setRuleSearch]=useState(props.cataloguePage?.query??"");
 const [refresh,setRefresh]=useState(0);
 const [minutes,setMinutes]=useState(60);
 const [repeat,setRepeat]=useState(4);
 const [confirm,setConfirm]=useState<StructuredActionOption|null>(null);
 const [ruleRepeat,setRuleRepeat]=useState(2);
 const [focus,setFocus]=useState("");
 const [person,setPerson]=useState("");
 const [institutionCommand,setInstitutionCommand]=useState("");
 const [commandSearch,setCommandSearch]=useState("");
 const {world,state,apiState,sessionId,online,all,busy,tab}=props;
 const disabled=busy||props.locked||!online||!state;
 const institutionTab=["organizations","economy","resources"].includes(tab);
 const detailed=props.options.map(option=>({option,...ruleDetails(world,state,option)}));
 const allowedGroups=tab==="economy"||tab==="resources"?["生产制造","资源分配","组合与剧情程序","成长演化"]:tab==="tasks"?["持续工作与项目","组合与剧情程序","技能检定","普通规则"]:tab==="organizations"?["对抗与竞争","资源分配","持续工作与项目"]:null;
 const rules=tab==="map"||tab==="relations"?[]:detailed.filter(x=>!allowedGroups||allowedGroups.includes(x.group));
 const selectedRule=confirm&&props.options.includes(confirm)?detailed.find(x=>x.option===confirm):undefined;
 useEffect(()=>{if(!online||busy||tab==="relations")return;const ctl=new AbortController();setMessage("正在读取可用行动…");
  void requestUiActions(world,apiState,sessionId,all,ctl.signal,tab==="tasks",institutionTab,focus,person).then(value=>{if(ctl.signal.aborted)return;props.onContact();if(value.revision!==(state?.turn_index??0))throw Error("回合已经变化，请刷新。");setData({state,all,world,sessionId,focus,person,value});setMessage("");}).catch(e=>{if(!ctl.signal.aborted)setMessage(e instanceof Error?e.message:"行动读取失败");});return()=>ctl.abort();
 },[world,state,apiState,sessionId,online,all,busy,refresh,tab,institutionTab,focus,person]);
 const scopeData=data?.state===state&&data?.all===all&&data?.world===world&&data?.sessionId===sessionId?data:null;
 const current=scopeData?.focus===focus&&scopeData?.person===person?scopeData.value:null;
 const targets=scopeData?.value.institution_targets;
 const term=current?.terms.find(t=>t.command===institutionCommand);
 const confirmed=current?.actions.find(a=>a.command===institutionCommand);
 useEffect(()=>{setInstitutionCommand("")},[world,state,sessionId,all,focus,person]);
 const commandGroups=tab==="organizations"?["组织管理","治理与表决","授权审批","组织关系","组织演化"]:tab==="economy"?["权益交易","治理与表决"]:tab==="resources"?["权益交易"]:tab==="actions"?null:[];
 const commands=(current?.actions??[]).filter(a=>(commandGroups===null||commandGroups.includes(a.group))&&(!institutionTab||!commandSearch.trim()||a.label.includes(commandSearch.trim())||a.command.includes(commandSearch.trim())));
 const groups=[...new Set(commands.map(a=>a.group))];
 const discussion=props.dialogue??"";
 const topic=discussionTopic(discussion);
 const related=current && topic?.tab===tab && !commandSearch.trim()
   ? matchingActions(discussion,tab,current) : null;
 if(tab==="relations")return <RelationNetwork world={props.displayWorld??world} state={state} all={all}/>;
 return <section className="ui-playable" aria-label="可执行玩法">
 {!online?<p>离线预览无法执行权威操作。</p>:message&&<p role="status">{message}</p>}
 {tab==="map"&&current&&<MapView locations={current.locations} world={props.displayWorld??world} state={state} all={all} disabled={disabled} onAction={props.onAction}/>}
 {tab==="tasks"&&current&&<section aria-label="真实机会"><h3>当前与历史机会</h3>{current.opportunities.length?current.opportunities.map(o=><article key={o.id} className="ui-info-card"><h4>{o.name} · {o.status}</h4><p>{o.title} · {o.location}</p><p>截至第 {Math.floor(o.deadline_minute/1440)+1} 天 {String(Math.floor(o.deadline_minute%1440/60)).padStart(2,"0")}:{String(o.deadline_minute%60).padStart(2,"0")} · 剩余 {o.remaining_minutes} 分钟</p><p>审核奖励：{o.reward}</p>{o.claimant&&<p>已知领取人：{o.claimant}</p>}<small>{o.condition}</small>{[o.claim,o.decline].filter((a):a is NonNullable<typeof a>=>a!==null).map(a=>{const option=props.options.find(x=>x.selection.action_id===a.id&&x.selection.revision===state?.turn_index);return <button key={a.id} type="button" disabled={disabled} onClick={()=>{if(option)setConfirm(option);else props.onCatalogue({page:0,query:a.id})}}>{option?a.label:"查找可信行动 · "+a.label}</button>})}</article>):<p>暂无已发生的机会。</p>}</section>}
 {tab==="actions"&&<><h3>时间推进</h3><div className="ui-action-line"><input aria-label="等待分钟数" type="number" min={1} max={720} value={minutes} onChange={e=>setMinutes(Number(e.target.value))}/><span>分钟</span><button type="button" disabled={disabled||!Number.isInteger(minutes)||minutes<1||minutes>720} onClick={()=>void props.onAction("界面行动 "+state!.turn_index+" 等待 "+minutes)}>等待</button></div><small>真实推进时间与世界结算，单次最多 720 分钟。</small><h4>连续等待（正式存档）</h4><div className="ui-action-line"><input aria-label="连续等待次数" type="number" min={2} max={24} value={repeat} onChange={e=>setRepeat(Number(e.target.value))}/><span>次 × {minutes} 分钟</span><button type="button" disabled={disabled||!sessionId||!Number.isInteger(repeat)||repeat<2||repeat>24||!Number.isInteger(minutes)||minutes<1||minutes>720} onClick={()=>props.onStartSequence(minutes,repeat)}>开始连续等待</button></div><small>逐回合接受并保存，最多24次；玩家已知重大事件、剧情结果或提交错误会自动停止。不是一次跳过全部世界结算。</small>{props.waitSequence&&<p role="status">已确认 {props.waitSequence.completed}/{props.waitSequence.total} 次；可在顶部停止。</p>}
 </>}
 {(tab==="actions"||rules.length>0||props.cataloguePage!==null)&&<><h3>可执行规则</h3><div className="ui-story-buttons"><input aria-label="搜索审核行动" value={ruleSearch} maxLength={80} onChange={e=>setRuleSearch(e.target.value)} placeholder="搜索规则名称"/><button type="button" disabled={disabled} onClick={()=>props.onCatalogue({page:0,query:ruleSearch.trim()})}>搜索行动目录</button><button type="button" disabled={disabled} onClick={()=>{setRuleSearch("");props.onCatalogue({page:0,query:""})}}>全部审核行动</button>{props.cataloguePage&&<><button type="button" disabled={disabled||props.cataloguePage.page===0} onClick={()=>props.onCatalogue({...props.cataloguePage!,page:props.cataloguePage!.page-1})}>上一页</button><small>第 {props.cataloguePage.page+1} 页</small><button type="button" disabled={disabled||props.nextPage===null} onClick={()=>props.onCatalogue({...props.cataloguePage!,page:props.nextPage!})}>下一页</button><button type="button" disabled={disabled} onClick={()=>props.onCatalogue(null)}>恢复快捷行动</button></>}</div><button type="button" disabled={disabled} onClick={props.onRefresh}>刷新可信行动</button>{!rules.length&&<p>当前无可执行的已审核规则；仍可使用剧情选择。</p>}
 {[...new Set(rules.map(r=>r.group))].map(group=><details className="ui-info-card" key={group} open><summary>{group}</summary>{rules.filter(r=>r.group===group).map(({option:o})=><button className="ui-action-entry" key={o.selection.option_id} type="button" disabled={disabled} onClick={()=>setConfirm(o)}>{o.label} · {o.minutes_are_limit?"最多 ":""}{o.minutes} 分钟</button>)}</details>)}
 {selectedRule&&<article className="ui-info-card" aria-label="规则行动预览"><b>确认：{selectedRule.option.label}</b><p>{selectedRule.option.target?"目标："+selectedRule.option.target.name:"目标由已审核规则决定"}</p><p>耗时：{selectedRule.option.minutes_are_limit?"最多 ":""}{selectedRule.option.minutes} 分钟</p>
 {selectedRule.conditions.length>0&&<><h4>本人条件</h4>{selectedRule.conditions.map((x,i)=><p key={i}>{x}</p>)}</>}
 {selectedRule.costs.length>0&&<><h4>审核投入（非最终结算）</h4>{selectedRule.costs.map((x,i)=><p key={i}>{x}</p>)}</>}
 {selectedRule.possible.length>0&&<><h4>规则可能产出</h4>{selectedRule.possible.map((x,i)=><p key={i}>{x}</p>)}</>}
 {selectedRule.failure.length>0&&<><h4>失败分支效果</h4>{selectedRule.failure.map((x,i)=><p key={i}>{x}</p>)}</>}
 <small>不预测实际成败、对手私有属性或最终数量，全部由服务端重新验证。</small><button type="button" disabled={disabled} onClick={()=>{const option=selectedRule.option;setConfirm(null);void props.onStructured(option)}}>执行规则行动</button>{sessionId&&repeatableRule(world,selectedRule.option)&&<div className="ui-action-line"><label>连续次数<input type="number" aria-label="连续规则行动次数" min={2} max={24} value={ruleRepeat} onChange={e=>setRuleRepeat(Number(e.target.value))}/></label><button type="button" disabled={disabled||!Number.isInteger(ruleRepeat)||ruleRepeat<2||ruleRepeat>24} onClick={()=>{const o=selectedRule.option;setConfirm(null);props.onStartRuleSequence(o,ruleRepeat)}}>开始连续规则行动</button><small>每次重新获取可信资格；失败、时间变化、地点变化、重大事件或错误时停止。</small></div>}<button type="button" onClick={()=>setConfirm(null)}>取消</button></article>}</>}

 {institutionTab&&targets&&<section className="ui-info-card" aria-label="制度参数工作台"><h3>制度参数工作台</h3><label>组织或权益池<select aria-label="制度对象" value={focus} disabled={disabled} onChange={e=>{setFocus(e.target.value);setPerson("");setInstitutionCommand("");setCommandSearch("")}}><option value="">全部快捷入口</option>{tab==="organizations"&&targets.organizations.map(t=><option key={t.id} value={"organization:"+t.id}>{t.name}</option>)}{tab!=="organizations"&&targets.pools.map(t=><option key={t.id} value={"rights:"+t.id}>{t.name}</option>)}</select></label>{focus.startsWith("organization:")&&<label>已知目标人物<select aria-label="制度目标人物" value={person} disabled={disabled} onChange={e=>{setPerson(e.target.value);setInstitutionCommand("")}}><option value="">全部已知人物</option>{targets.people.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>}<label>行动搜索<input aria-label="制度行动搜索" value={commandSearch} onChange={e=>setCommandSearch(e.target.value)}/></label><small>仅展示既有规则允许提出的申请，不预判同意、胜负或审批结果。</small></section>}
 {related && topic && !confirmed && <section className="ui-info-card" aria-label="对白相关操作">
   <h3>刚才谈到的{topic.label}</h3>
   {related.length ? <>
     <p>从当前可用操作中选择，核对详情后再决定是否提交。</p>
     {related.map(a=><button key={a.command} type="button" disabled={disabled}
       onClick={()=>setInstitutionCommand(a.command)}>核对 · {a.label}</button>)}
   </> : <p>当前列表中没有匹配操作。可切换制度对象查看，口头提议不会自动生效。</p>}
 </section>}
 {groups.map(group=><details key={group} className="ui-info-card" open><summary>{group}</summary>{commands.filter(a=>a.group===group).map(a=><button type="button" className="ui-action-entry" key={a.command} disabled={disabled} title={a.command} onClick={()=>institutionTab?setInstitutionCommand(a.command):void props.onAction(a.command)}>{a.label} · {a.minutes} 分钟</button>)}</details>)}
 {institutionTab&&confirmed&&<article className="ui-info-card" aria-label="制度行动确认"><h3>{confirmed.label}</h3>{term&&<><h4>{term.name} · {term.operation}</h4><p>标的：{term.target} · 代表签署：{term.principal}</p>{term.source&&<p>转出：{term.source}</p>}{term.recipient&&<p>接收：{term.recipient}</p>}<p>审核单位 {term.units} · 审核款项 {term.cash}</p>{term.own_changes.map(c=><p key={c.attribute}>本签署主体结算变化：{c.attribute} {c.delta>0?"+":""}{c.delta}</p>)}<p>必要主体数 {term.required_count} · {term.approval}</p><p>已知同意：{term.known_signatures.join("、")||"暂无已知签署"}</p>{term.deadline_minute!==null&&<p>待签有效截至世界分钟 {term.deadline_minute}</p>}{term.quote_period!==null&&<p>审核投资报价期 {term.quote_period}</p>}<small>{term.withdraw?"撤回只终止待签事项，不会转移权益或资金。":"签署不保证即时结算，全部必要同意和资金条件由服务端验证。"}</small></>}<p>本操作会提交真实回合。当前结果及实际权限由本机规则重新验证。</p><button type="button" disabled={disabled} onClick={()=>{setInstitutionCommand("");void props.onAction(confirmed.command)}}>{term?.withdraw?"确认撤回":term?"确认独立签署":"确认提交制度行动"}</button><button type="button" onClick={()=>setInstitutionCommand("")}>取消</button></article>}
 {(tab==="actions"||tab==="organizations")&&current?.forms.map(f=><Formation key={f.organization+":"+state?.turn_index} form={f} disabled={disabled} onAction={props.onAction}/>)}
 {(tab==="organizations"||tab==="economy"||tab==="resources")&&current&&!commands.length&&<p>当前无可提出的制度行动；查看权限不等于管理权限。</p>}
 {online&&<button type="button" disabled={busy} onClick={()=>setRefresh(x=>x+1)}>刷新玩法入口</button>}
 </section>;
}
function RelationNetwork({world,state,all}:{world:WorldDefinition;state:WorldState|null;all:boolean}){
 const player=visiblePlayerId(world);
 const [center,setCenter]=useState(player??"");
 const people=visibleCharacters(world,state,all);
 const names=new Map(people.map(c=>[c.id,c.name]));if(player)names.set(player,world.protagonist_name);
 const edges=[...(state?.relationships??[]).filter(r=>!!player&&names.has(r.character_id)).map(r=>({a:player!,b:r.character_id,label:r.label+" "+r.score})),...(all?(state?.npc_relationships??[]).filter(r=>names.has(r.source_character_id)&&names.has(r.target_character_id)).map(r=>({a:r.source_character_id,b:r.target_character_id,label:"好感 "+r.affinity+" / 信任 "+r.trust})):[])];
 const root=names.has(center)?center:player??"";
 const links=edges.filter(e=>e.a===root||e.b===root).slice(0,18);
 return <div className="ui-network"><h3>二维关系网络</h3><label>中心人物<select value={root} onChange={e=>setCenter(e.target.value)}>{[...names].map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label><div className="ui-network-center">{names.get(root)||"未识别人物"}</div><div className="ui-network-edges">{links.map((e,i)=><button key={i} type="button" onClick={()=>setCenter(e.a===root?e.b:e.a)}><strong>{names.get(e.a===root?e.b:e.a)}</strong><small>{e.label}</small></button>)}</div>{!links.length&&<p>没有该人物的可见关系记录。</p>}</div>;
}
