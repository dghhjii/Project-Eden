import { useEffect, useState } from "react";
import type { WorldDefinition, WorldState } from "../types";
import { requestMechanismPanel, type MechanismPanelData, type MechanismDesign, type MechanismPresentation } from "../lib/worldClient";

interface Props {
  mode?:"combined"|"world"|"mechanisms";
  world: WorldDefinition;
  state: WorldState | null;
  apiState: WorldState | null;
  sessionId: string | null;
  disabled: boolean;
  online: boolean;
  onContact: () => void;
  onAction: (command: string) => Promise<void>;
  onDesign: (action: "create" | "edit", key: string, text: string, presentation?: MechanismPresentation) => Promise<MechanismDesign>;
}

const evolutionLabels: Record<string,string> = {
  price:"参考价格",unmet:"市场消费缺口",employment_bp:"就业指数",phase:"经济状态",
  population:"聚合人口",household_shortfall:"基本生活物资缺口",credit_balance:"本组织贷款余额",
  arrears:"本组织合同欠付",policy_active:"条件政策"
};
function evolutionFact(key:string,value:number): [string,string] {
  const label=evolutionLabels[key] || (key.startsWith("knowledge:")?"技术 "+key.slice(10):
    key.startsWith("pressure:")?"群体压力 "+key.slice(9):key);
  const display=key==="phase" ? (["平衡","短缺","生产过剩","衰退","恢复"][value] ?? "未知") :
    key==="policy_active" ? (value?"启用":"常态") :
    key.startsWith("knowledge:") ? (value?"已掌握且可用":"尚未掌握或无使用权") :
    key==="employment_bp" || key.startsWith("pressure:") ? (value/100).toLocaleString("zh-CN")+"%" :
    value.toLocaleString("zh-CN");
  return [label,display];
}

export function MechanismPanel(props: Props) {
  const [open,setOpen]=useState(props.mode==="world"||props.mode==="mechanisms");
  const [data,setData]=useState<MechanismPanelData|null>(null);
  const [error,setError]=useState("");
  const [action,setAction]=useState<"create"|"edit">("create");
  const [key,setKey]=useState("");
  const [text,setText]=useState("");
  const [offer,setOffer]=useState<MechanismDesign|null>(null);
  const [planning,setPlanning]=useState(false);
  const [presentation,setPresentation]=useState<MechanismPresentation>({name:null,style:"system",tone:"neutral",visibility:"private",recipients:[]});
  const changePresentation=(patch:Partial<MechanismPresentation>)=>{
    setPresentation(old=>({...old,...patch}));setOffer(null);
  };
  const revision=props.state?.turn_index ?? 0;
  const scope=JSON.stringify([props.sessionId,props.world.id,revision]);

  useEffect(()=>{
    setOffer(null);
    setData(null);
    setError("");
  },[scope]);
  useEffect(()=>{
    if (!open || !props.online || props.disabled) return;
    const controller=new AbortController();
    setData(null);
    void requestMechanismPanel(props.world,props.apiState,props.sessionId,controller.signal).then(result=>{
      if (controller.signal.aborted) return;
      props.onContact();
      if (result.revision!==revision) throw new Error("机制面板版本已变化，请重新载入。");
      setData(result);
      setError("");
    }).catch(err=>{
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "机制面板读取失败。");
    });
    return ()=>controller.abort();
  },[open,props.online,props.disabled,props.world,props.apiState,props.sessionId,revision]);

  const locked=props.disabled || planning || !props.online;
  const design=async()=>{
    if (locked || !/^[A-Za-z0-9_-]{1,48}$/.test(key) || !text.trim() ||
      (presentation.visibility==="selected" && presentation.recipients.length===0)) return;
    setPlanning(true);setOffer(null);setError("");
    try { setOffer(await props.onDesign(action,key,text.trim(),presentation)); }
    catch(err){setError(err instanceof Error ? err.message : "配置预览失败。");}
    finally {setPlanning(false);}
  };
  return <details className="choice-list" open={open} onToggle={event=>setOpen(event.currentTarget.open)}>
    <summary>{props.mode==="world"?"地区与世界演化":props.mode==="mechanisms"?"自定义机制 / 金手指":"世界演化 / 自定义机制 / 金手指"}</summary>
    {open && <>
      {!props.online && <small>离线不运行自定义机制。</small>}
      {error && <p role="alert" className="form-error">{error}</p>}
      {props.online && !data && !error && <small>正在读取权威机制状态……</small>}
      {data && data.revision===revision && <>
        {props.mode!=="mechanisms"&&!!data.world_evolution?.length && <section aria-label="世界演化">
          <b>世界演化 · 当前可知事实</b>
          <small style={{display:"block"}}>仅显示经后端权限核验的状态，未显示的指标不代表为零。</small>
          {data.world_evolution.map(row=><div className="world-state-relationship" key={row.id}>
            <b>{row.name} · {row.resource}</b>
            <small>已结算周期 {row.period}{row.pending_periods>0?" · 待补算 "+row.pending_periods+" 期":""}</small>
            {Object.entries(row.facts).map(([key,value])=>{
              const [label,display]=evolutionFact(key,value);
              return <small style={{display:"block"}} key={key}>{label}：{display}</small>;
            })}
          </div>)}
        </section>}
        {props.mode==="world"&&!data.world_evolution?.length&&<p>没有当前获授权的演化数据；此世界可能未启用演化配置，或当前身份无查看权限。</p>}
        {props.mode!=="world"&&<>
        {data.items.length===0 && data.rewinds.length===0 && <small>目前没有归你持有的机制。</small>}
        {(data.resources?.length || data.abilities?.length) ? <details>
          <summary>当前资源与已拥有能力</summary>
          {data.resources?.map(resource=><small key={resource.id} style={{display:"block"}}>{resource.label}：{resource.value} {resource.unit ?? ""}</small>)}
          {data.abilities?.map(ability=><small key={ability.id} style={{display:"block"}}>{ability.name} · {ability.remaining_minutes===null?"永久":"剩余 "+ability.remaining_minutes+" 游戏分钟"}</small>)}
        </details> : null}
        {data.items.map(item=><div key={item.key} className="world-state-relationship">
          <b>{item.name}</b><small>{item.details}</small>
          {item.last_reward && <small>最近奖励：{item.last_reward}</small>}
          {!!item.cooldown_remaining_minutes && <small>冷却剩余 {item.cooldown_remaining_minutes} 游戏分钟</small>}
          {item.required_task && <small>成长任务：{item.required_task.title} · {item.required_task.progress===null?"尚未出现":item.required_task.progress+"% / "+item.required_task.required_progress+"%"}{item.required_task.rewarded?" · 奖励已结算":""}</small>}
          {item.commands.map(command=><button type="button" className="button-quiet" key={command}
            disabled={locked} onClick={()=>void props.onAction("机制 "+item.key+" "+command)}>{command}</button>)}
          {item.editable && <button type="button" className="button-quiet" disabled={locked}
            onClick={()=>{setAction("edit");setKey(item.key.slice(5));setText("");setOffer(null);
              const previous=item.configuration.presentation as MechanismPresentation|undefined;
              setPresentation(previous ?? {name:null,style:"system",tone:"neutral",visibility:"private",recipients:[]});
            }}>修改配置</button>}
          <details><summary>实际配置</summary><pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{JSON.stringify(item.configuration,null,2)}</pre></details>
        </div>)}
        {data.rewinds.map(item=><div key={"rewind-"+item.key} className="world-state-relationship">
          <b>{item.name} · 存档回溯</b>
          <small>锚点：{item.anchor_turn===null?"未设置":("第 "+item.anchor_turn+" 回合")}｜剩余回档 {item.remaining} 次｜最远 {item.max_turn_distance} 回合</small>
          {item.pending_usage && <small>存在待结算的模型调用，需先完成结算才能回档。</small>}
          {item.commands.map(command=><button type="button" key={command} className="button-quiet"
            disabled={locked} onClick={()=>{
              if (command==="回溯" && !window.confirm("回到锚点会放弃之后的游戏进度，已产生的模型费用不会退回。确认回溯？")) return;
              setOffer(null);void props.onAction("机制 "+item.key+" "+command);
            }}>{command==="锚定"?"设置回档锚点":"回溯至锚点"}</button>)}
        </div>)}
        {data.family.map(item=><p key={item.template_id}><small>已受理家庭生育计划 · 剩余 {item.remaining_minutes} 游戏分钟</small></p>)}
        {data.available && <div className="world-state-relationship">
          <b>设计机制（先审核，再确认）</b>
          <label>操作 <select aria-label="操作" value={action} disabled={locked} onChange={event=>{setAction(event.currentTarget.value as "create"|"edit");setOffer(null);}}>
            <option value="create">创建</option><option value="edit">修改</option>
          </select></label>
          <label>机制标识 <input value={key} maxLength={48} placeholder="daily-reward" disabled={locked}
            onChange={event=>{setKey(event.currentTarget.value);setOffer(null);}} /></label>
          <label>自然语言需求 <textarea value={text} maxLength={1000} disabled={locked} rows={3}
            placeholder="例如：每天增加100资金；自动选择练习、静坐" onChange={event=>{setText(event.currentTarget.value);setOffer(null);}} /></label>
          <details><summary>表现方式与知情范围</summary>
            <label>显示名称 <input value={presentation.name ?? ""} maxLength={40} disabled={locked}
              onChange={event=>changePresentation({name:event.currentTarget.value || null})} /></label>
            <label>表现方式 <select aria-label="表现方式" value={presentation.style} disabled={locked}
              onChange={event=>changePresentation({style:event.currentTarget.value as MechanismPresentation["style"]})}>
              <option value="system">系统通知</option><option value="narrative">自然叙事</option><option value="persona">人格化提示</option>
            </select></label>
            {presentation.style==="persona" && <label>语气 <select aria-label="语气" value={presentation.tone} disabled={locked}
              onChange={event=>changePresentation({tone:event.currentTarget.value as MechanismPresentation["tone"]})}>
              <option value="neutral">中性</option><option value="warm">温和</option><option value="formal">正式</option>
            </select></label>}
            <label>知情范围 <select aria-label="知情范围" value={presentation.visibility} disabled={locked}
              onChange={event=>changePresentation({visibility:event.currentTarget.value as MechanismPresentation["visibility"],recipients:[]})}>
              <option value="private">仅自己（隐藏）</option><option value="co_present">向实际在场人物公开</option><option value="selected">向指定在场人物公开</option>
            </select></label>
            {presentation.visibility==="selected" && <>
              {data.disclosure_recipients.map(person=><label key={person.id}>
                <input type="checkbox" checked={presentation.recipients.includes(person.id)}
                  disabled={locked || (presentation.recipients.length>=8 && !presentation.recipients.includes(person.id))}
                  onChange={event=>changePresentation({recipients:event.currentTarget.checked ?
                    [...presentation.recipients,person.id] : presentation.recipients.filter(id=>id!==person.id)})} />{person.name}
              </label>)}
              {presentation.recipients.filter(id=>!data.disclosure_recipients.some(person=>person.id===id)).map(id=><label key={id}>
                <input type="checkbox" checked disabled={locked} onChange={()=>changePresentation({recipients:presentation.recipients.filter(other=>other!==id)})} />
                已选人物 {id}（当前不在场）
              </label>)}
            </>}
            <small>公开仅告知授权人物已完成机制结算，不公开私有属性、鉴定内容或其他秘密。</small>
          </details>
          <button type="button" className="choice-button" disabled={locked || !/^[A-Za-z0-9_-]{1,48}$/.test(key) || !text.trim() ||
            (presentation.visibility==="selected" && presentation.recipients.length===0)}
            onClick={()=>void design()}>{planning?"正在审核……":"生成待确认配置"}</button>
          {offer && offer.revision===revision && <div aria-label="机制配置提议">
            <b>{offer.status==="exact"?"配置提议":offer.status==="approximate"?"近似方案":"暂不支持"}</b>
            <p>{offer.explanation}</p>
            {offer.differences.map((difference,index)=><p key={index}>差异：{difference}</p>)}
            {offer.usage && <small>规划待结算调用：{offer.usage.pending_calls}</small>}
            {offer.trial && <p role="status">{offer.trial.message}</p>}
            {offer.offer && <>
              <pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{JSON.stringify(offer.offer.configuration,null,2)}</pre>
              <small>实际执行仍受现有规则、资源和权限限制。</small>
              <button type="button" className="choice-button" disabled={locked} onClick={()=>{
                const command=offer.offer!.command;setOffer(null);void props.onAction(command);
              }}>确认{offer.status==="approximate"?"近似":""}配置</button>
            </>}
            <button type="button" className="button-quiet" disabled={locked} onClick={()=>setOffer(null)}>放弃（不执行）</button>
          </div>}
        </div>}
        </>}
      </>}
    </>}
  </details>;
}
