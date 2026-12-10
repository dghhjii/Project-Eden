import {useState} from "react";
import type {UiPoliticalNetwork,UiMarketHistory,UiTechnologyGraph} from "../lib/worldClient";

const kinds:Record<string,string>={office:"职位与成员",report:"制度汇报",hierarchy:"上下级组织",support:"支持",alliance:"联盟",grant:"委托与审批",rights:"权益持有"};
export function PoliticalNetwork({network}:{network:UiPoliticalNetwork}){
 const [center,setCenter]=useState("");
 const [filter,setFilter]=useState("");
 const [kind,setKind]=useState("");
 const [limit,setLimit]=useState(24);
 const names=new Map(network.nodes.map(n=>[n.id,n.name]));
 const root=names.has(center)?center:"";
 const edges=network.edges.filter(e=>(!root||e.source===root||e.target===root)&&(!kind||e.kind===kind)&&(!filter.trim()||[names.get(e.source),names.get(e.target),e.label].some(v=>v?.includes(filter.trim()))));
 return <section className="ui-info-card" aria-label="政治权力网络">
 <h3>政治与制度权力网络</h3>
 <div className="ui-story-buttons"><label>中心节点<select aria-label="政治网络中心" value={root} onChange={e=>{setCenter(e.target.value);setLimit(24)}}><option value="">全部可见节点</option>{network.nodes.map(n=><option key={n.id} value={n.id}>{n.name} · {n.kind==="faction"?"组织":"人物"}</option>)}</select></label>
 <label>关系<select aria-label="政治网络关系" value={kind} onChange={e=>{setKind(e.target.value);setLimit(24)}}><option value="">全部关系</option>{Object.entries(kinds).map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label>
 <label>搜索<input aria-label="政治网络搜索" value={filter} onChange={e=>{setFilter(e.target.value);setLimit(24)}}/></label></div>
 {root&&<div className="ui-network-center">{names.get(root)}</div>}
 <div className="ui-network-edges">{edges.slice(0,limit).map((e,i)=><article className="ui-info-card" key={e.source+":"+e.target+":"+e.kind+":"+i}><button type="button" onClick={()=>setCenter(e.source)}>{names.get(e.source)}</button><small> → {kinds[e.kind]??e.kind} → </small><button type="button" onClick={()=>setCenter(e.target)}>{names.get(e.target)}</button><p>{e.label}</p></article>)}</div>
 {!edges.length&&<p>当前没有符合条件的真实可见政治关系。</p>}
 {edges.length>limit&&<button type="button" onClick={()=>setLimit(n=>n+24)}>显示更多关系</button>}
 <small>支持、职位、实际控制与所有权相互独立，网络关系不自动授予行动权限。</small></section>;
}
const metricLabels:Record<string,string>={price:"参考价",unmet:"消费缺口",employment_bp:"就业率（基点）",population:"人口",household_shortfall:"生活物资缺口",credit_balance:"贷款余额",arrears:"累计欠付",policy_active:"条件政策"};
export function MarketHistory({history}:{history:UiMarketHistory[]}){
 const [selected,setSelected]=useState("");
 const [metric,setMetric]=useState<"price"|"unmet"|"household_shortfall"|"bought"|"sold">("price");
 const h=history.find(x=>x.id===selected)??history[0];
 if(!h)return <section aria-label="经济历史趋势"><h3>经济历史趋势</h3><p>没有可见结算或当前授权指标。</p></section>;
 const max=Math.max(1,...h.points.map(p=>p[metric]));
 const min=Math.min(...h.points.map(p=>p.turn),0);
 const span=Math.max(1,...h.points.map(p=>p.turn))-min;
 const coords=h.points.map(p=>[20+320*(p.turn-min)/span,112-90*p[metric]/max]);
 return <section className="ui-info-card" aria-label="经济历史趋势"><h3>经济历史趋势</h3>
 <label>市场<select aria-label="历史市场" value={h.id} onChange={e=>setSelected(e.target.value)}>{history.map(x=><option key={x.id} value={x.id}>{x.name} · {x.resource}</option>)}</select></label>
 <label>指标<select aria-label="历史指标" value={metric} onChange={e=>setMetric(e.target.value as typeof metric)}>{Object.entries({...metricLabels,bought:"市场购入",sold:"市场售出"}).filter(([id])=>["price","unmet","household_shortfall","bought","sold"].includes(id)).map(([id,n])=><option key={id} value={id}>{n}</option>)}</select></label>
 {h.points.length>0&&<><svg role="img" aria-label="保留回合的实际指标折线" viewBox="0 0 360 145" width="100%" style={{maxHeight:180}}><path d="M20 10 V112 H340" fill="none" stroke="currentColor" opacity=".35"/><text x="22" y="12" fill="currentColor" fontSize="10">{max}</text><polyline fill="none" stroke="currentColor" strokeWidth="2" points={coords.map(p=>p.join(",")).join(" ")}/>{coords.map(([x,y],i)=><circle key={h.points[i].id} cx={x} cy={y} r="3" fill="currentColor"><title>回合 {h.points[i].turn}：{h.points[i][metric]}</title></circle>)}<text x="20" y="135" fill="currentColor" fontSize="10">保留回合记录（无缺失期插值）</text></svg>
 <div style={{overflowX:"auto"}}><table><thead><tr><th>回合</th><th>参考价</th><th>购入</th><th>售出</th><th>缺口</th><th>阶段</th></tr></thead><tbody>{h.points.slice().reverse().map(p=><tr key={p.id}><td>{p.turn}</td><td>{p.price}</td><td>{p.bought}</td><td>{p.sold}</td><td>{p.unmet}</td><td>{p.phase??"—"}</td></tr>)}</tbody></table></div></>}
 {!h.points.length&&<p>历史事件已裁剪或尚未获知，不能绘制连续历史。</p>}
 {h.comparisons.length>0&&<><h4>最近接受结算前后（第 {h.period} 期）</h4>{h.comparisons.map(c=><p key={c.metric}>{metricLabels[c.metric]??c.metric}：{c.before} → {c.after}</p>)}</>}
 {h.flows.length>0&&<><h4>最近一期实际账户净变化</h4>{h.flows.map(f=><p key={f.id}>{f.name}：资源 {f.goods>0?"+":""}{f.goods} · 资金 {f.cash>0?"+":""}{f.cash}</p>)}</>}
 <small>仅使用仍保留且可见的真实事件及最近一期权威记录，不补造历史；净变化不是预测利润。</small></section>;
}
export function TechnologyNetwork({graph}:{graph:UiTechnologyGraph}){
 const [selected,setSelected]=useState("");
 const n=graph.nodes.find(n=>n.id===selected)??graph.nodes[0];
 const names=new Map(graph.nodes.map(n=>[n.id,n.name]));
 if(!n)return <section aria-label="技术依赖网络"><h3>技术依赖网络</h3><p>暂无授权可见的技术项目。</p></section>;
 return <section className="ui-info-card" aria-label="技术依赖网络"><h3>技术依赖网络</h3>
 <label>技术<select aria-label="选择技术" value={n.id} onChange={e=>setSelected(e.target.value)}>{graph.nodes.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
 <div className="ui-network-center">{n.name} · {n.mastered?"已掌握":"尚未掌握"}</div><p>研究材料 {n.materials}/{n.required} · 已审核产出增益 {n.bonus_bp/100}%</p>
 <div className="world-progress-track"><i style={{width:Math.min(100,n.materials*100/Math.max(1,n.required))+"%"}}/></div>
 {n.sponsor&&<p>研究责任组织：{n.sponsor}</p>}{n.rights_pool&&<p>使用资格：{n.access}（{n.rights_pool}）</p>}
 <h4>前置与传播</h4>{graph.edges.filter(e=>e.target===n.id).map(e=><p key={e.source+":"+e.kind}>{names.has(e.source)?<button type="button" onClick={()=>setSelected(e.source)}>{names.get(e.source)}</button>:e.label} → {n.name} · {e.kind==="source"?"跨地区传播":"前置技术"} · {e.status}</p>)}
 {graph.edges.filter(e=>e.source===n.id&&names.has(e.target)).map(e=><p key={e.target+":"+e.kind}>{n.name} → <button type="button" onClick={()=>setSelected(e.target)}>{names.get(e.target)}</button></p>)}
 <small>依赖来自已审核定义与实际掌握游标；研究进度由现有世界结算推进，不直接修改技术或赋予使用权。</small></section>;
}
