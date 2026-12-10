import {useState} from "react";
export type SlotOperation=(id:string,kind:"rename"|"snapshot",title:string,revision:number)=>Promise<string>;
export function SaveSlotControls({id,title,revision,disabled,manage}:{id:string;title:string;revision:number;disabled:boolean;manage:SlotOperation}){
 const [kind,setKind]=useState<"rename"|"snapshot"|null>(null);
 const [name,setName]=useState("");
 const [running,setRunning]=useState(false);
 const [message,setMessage]=useState("");
 const [error,setError]=useState(false);
 const run=async()=>{if(!kind||!name.trim()||running||disabled)return;setRunning(true);setMessage("");setError(false);
 try{setMessage(await manage(id,kind,name.trim(),revision));setKind(null);}catch(e){setError(true);setMessage(e instanceof Error?e.message:"存档操作失败。");}finally{setRunning(false)}};
 return <div className="ui-save-controls">
 <div className="ui-story-buttons"><button type="button" disabled={disabled||running} onClick={()=>{setKind("rename");setName(title.slice(0,80));setMessage("")}}>重命名存档</button>
 <button type="button" disabled={disabled||running} onClick={()=>{setKind("snapshot");setName((title+" · 第"+revision+"回合副本").slice(0,80));setMessage("")}}>创建独立存档</button></div>
 {kind&&<div className="ui-story-buttons"><input aria-label={kind==="rename"?"新存档名称":"独立存档名称"} maxLength={80} value={name} disabled={running} onChange={e=>setName(e.target.value)}/><button type="button" disabled={disabled||running||!name.trim()} onClick={()=>void run()}>{kind==="rename"?"确认重命名":"确认创建副本"}</button><button type="button" disabled={running} onClick={()=>setKind(null)}>取消</button></div>}
 {message&&<p role={error?"alert":"status"}>{message}</p>}
 <small>独立副本不会覆盖原存档，保留当前真实状态与既有对白。新副本对当前及以后回合生成新身份承诺；原档历史证据不变。会话绑定审计或回溯记录存在时，请使用完整数据库备份。</small>
 </div>;
}
export function HelpPanel(){return <section className="ui-story-tools" aria-label="本地玩法帮助">
 <details open className="ui-info-card"><summary>怎样真正使用游戏系统？</summary><p>在主动行动中选择已审核规则并检查耗时、条件、投入与可能产出。提交后以实际回合回执为准，不以旁白承诺为准。</p></details>
 <details className="ui-info-card"><summary>权限、组织与权益</summary><p>管理权限、股东或主权权利、表决资格分别判断。能看见组织不代表能管理。邀请、提案、交易均保留其他人物的独立决定。</p></details>
 <details className="ui-info-card"><summary>时间、地图与人物</summary><p>地图逐层查看，只有当前已确认通路可以实际移动。等待推进真实时钟；人物互动选择在场角色。阅读历史或切换信息模式不推进世界。</p></details>
 <details className="ui-info-card"><summary>为什么行动不可用？</summary><p>可能缺少规则、身份、资源、地点、授权或当前有效的行动选项。刷新可信行动；若提交失败，请按提示重新载入或重试同一个未确认请求。</p></details>
 <details className="ui-info-card"><summary>存档与恢复</summary><p>正式存档自动提交每个接受回合；独立副本可从首页或游戏中创建。带专属审计证据的档案不可任意复制。完整数据库备份包含全部本机存档；恢复前确认将替换当前数据库。</p></details>
 <details className="ui-info-card"><summary>新世界与题材</summary><p>快捷题材只填写构筑方向，不自动生成能力。进入游戏前需审核真实规则、角色身份、组织、地点和机制；不支持的玩法不会被虚构。</p></details>
 </section>}
