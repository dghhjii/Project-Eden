import { useEffect, useState } from "react";
import type { WorldDefinition, WorldState } from "../types";
import { requestMechanismPanel, type MechanismPanelData, type MechanismDesign } from "../lib/worldClient";

interface Props {
  world: WorldDefinition;
  state: WorldState | null;
  apiState: WorldState | null;
  sessionId: string | null;
  disabled: boolean;
  online: boolean;
  onContact: () => void;
  onAction: (command: string) => Promise<void>;
  onDesign: (action: "create" | "edit", key: string, text: string) => Promise<MechanismDesign>;
}

export function MechanismPanel(props: Props) {
  const [open,setOpen]=useState(false);
  const [data,setData]=useState<MechanismPanelData|null>(null);
  const [error,setError]=useState("");
  const [action,setAction]=useState<"create"|"edit">("create");
  const [key,setKey]=useState("");
  const [text,setText]=useState("");
  const [offer,setOffer]=useState<MechanismDesign|null>(null);
  const [planning,setPlanning]=useState(false);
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
    if (locked || !/^[A-Za-z0-9_-]{1,48}$/.test(key) || !text.trim()) return;
    setPlanning(true);setOffer(null);setError("");
    try { setOffer(await props.onDesign(action,key,text.trim())); }
    catch(err){setError(err instanceof Error ? err.message : "配置预览失败。");}
    finally {setPlanning(false);}
  };
  return <details className="choice-list" onToggle={event=>setOpen(event.currentTarget.open)}>
    <summary>自定义机制 / 金手指</summary>
    {open && <>
      {!props.online && <small>离线不运行自定义机制。</small>}
      {error && <p role="alert" className="form-error">{error}</p>}
      {props.online && !data && !error && <small>正在读取权威机制状态……</small>}
      {data && data.revision===revision && <>
        {data.items.length===0 && <small>目前没有归你持有的机制。</small>}
        {data.items.map(item=><div key={item.key} className="world-state-relationship">
          <b>{item.name}</b><small>{item.details}</small>
          {item.last_reward && <small>最近奖励：{item.last_reward}</small>}
          {item.commands.map(command=><button type="button" className="button-quiet" key={command}
            disabled={locked} onClick={()=>void props.onAction("机制 "+item.key+" "+command)}>{command}</button>)}
          {item.editable && <button type="button" className="button-quiet" disabled={locked}
            onClick={()=>{setAction("edit");setKey(item.key.slice(5));setText("");setOffer(null);}}>修改配置</button>}
          <details><summary>实际配置</summary><pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{JSON.stringify(item.configuration,null,2)}</pre></details>
        </div>)}
        {data.family.map(item=><p key={item.template_id}><small>已受理家庭生育计划 · 剩余 {item.remaining_minutes} 游戏分钟</small></p>)}
        {data.available && <div className="world-state-relationship">
          <b>设计机制（先审核，再确认）</b>
          <label>操作 <select value={action} disabled={locked} onChange={event=>{setAction(event.currentTarget.value as "create"|"edit");setOffer(null);}}>
            <option value="create">创建</option><option value="edit">修改</option>
          </select></label>
          <label>机制标识 <input value={key} maxLength={48} placeholder="daily-reward" disabled={locked}
            onChange={event=>{setKey(event.currentTarget.value);setOffer(null);}} /></label>
          <label>自然语言需求 <textarea value={text} maxLength={1000} disabled={locked} rows={3}
            placeholder="例如：每天增加100资金" onChange={event=>{setText(event.currentTarget.value);setOffer(null);}} /></label>
          <button type="button" className="choice-button" disabled={locked || !/^[A-Za-z0-9_-]{1,48}$/.test(key) || !text.trim()}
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
  </details>;
}
