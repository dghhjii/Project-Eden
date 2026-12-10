import {useEffect,useRef,useState} from "react";
export type UiPreferences={theme:"light"|"dark";layout:"immersive"|"balanced"|"management";information:"known"|"all";fontSize:14|16|18;zoom:90|100|110|125;textSpeed:"instant"|"fast"|"normal";transitions:boolean};
const KEY="eden.ui.preferences.v1";
export const DEFAULT_UI:UiPreferences={theme:"light",layout:"balanced",information:"known",fontSize:16,zoom:100,textSpeed:"instant",transitions:true};
export function parseUiPreferences(raw:unknown):UiPreferences{
 const x=raw&&typeof raw==="object"?raw as Partial<UiPreferences>:{};
 return {theme:x.theme==="dark"?"dark":"light",layout:x.layout==="immersive"||x.layout==="management"?x.layout:"balanced",information:x.information==="all"?"all":"known",fontSize:x.fontSize===14||x.fontSize===18?x.fontSize:16,zoom:x.zoom===90||x.zoom===110||x.zoom===125?x.zoom:100,textSpeed:x.textSpeed==="fast"||x.textSpeed==="normal"?x.textSpeed:"instant",transitions:x.transitions!==false};
}
export function useUiPreferences(){
 const [value,setValue]=useState<UiPreferences>(()=>{try{return parseUiPreferences(JSON.parse(localStorage.getItem(KEY)||"null"));}catch{return DEFAULT_UI;}});
 useEffect(()=>{const root=document.documentElement;root.dataset.edenTheme=value.theme;root.dataset.edenTransitions=String(value.transitions);root.style.setProperty("--ui-font",value.fontSize+"px");root.style.setProperty("--ui-zoom",String(value.zoom/100));try{localStorage.setItem(KEY,JSON.stringify(value));}catch{}},[value]);
 return [value,setValue] as const;
}
export function DisplaySettings({value,onChange}:{value:UiPreferences;onChange:(v:UiPreferences)=>void}){
 const set=<K extends keyof UiPreferences,>(key:K,v:UiPreferences[K])=>onChange({...value,[key]:v});
 return <section className="settings-card ui-display-settings" aria-label="显示、演出与玩法">
 <h2>显示与布局</h2>
 <label>主题<select aria-label="主题" value={value.theme} onChange={e=>set("theme",e.target.value as UiPreferences["theme"])}><option value="light">浅色</option><option value="dark">深色</option></select></label>
 <label>布局<select aria-label="布局" value={value.layout} onChange={e=>set("layout",e.target.value as UiPreferences["layout"])}><option value="immersive">沉浸</option><option value="balanced">均衡</option><option value="management">管理</option></select></label>
 <label>字号<select aria-label="字号" value={value.fontSize} onChange={e=>set("fontSize",Number(e.target.value) as UiPreferences["fontSize"])}>{[14,16,18].map(n=><option key={n} value={n}>{n}px</option>)}</select></label>
 <label>界面缩放<select aria-label="界面缩放" value={value.zoom} onChange={e=>set("zoom",Number(e.target.value) as UiPreferences["zoom"])}>{[90,100,110,125].map(n=><option key={n} value={n}>{n}%</option>)}</select></label>
 <h2>剧情演出</h2><label>文字速度<select aria-label="文字速度" value={value.textSpeed} onChange={e=>set("textSpeed",e.target.value as UiPreferences["textSpeed"])}><option value="instant">立即显示</option><option value="fast">快速</option><option value="normal">普通</option></select></label>
 <label><input type="checkbox" checked={value.transitions} onChange={e=>set("transitions",e.target.checked)}/>场景过渡动画</label>
 <h2>游戏玩法</h2><label>信息模式<select aria-label="信息模式" value={value.information} onChange={e=>set("information",e.target.value as UiPreferences["information"])}><option value="known">隐藏未知信息</option><option value="all">显示全部信息</option></select></label>
 <p>仅影响查看，不改变世界状态或授予操作权限；保存在本机浏览器。</p>
 <button type="button" className="button-quiet" onClick={()=>onChange(DEFAULT_UI)}>恢复默认显示设置</button>
 </section>;
}
export function RevealText({text,speed}:{text:string;speed:UiPreferences["textSpeed"]}){
 const [frame,setFrame]=useState({text,count:text.length});
 const timer=useRef<number|null>(null);
 const stop=()=>{if(timer.current!==null){window.clearInterval(timer.current);timer.current=null;}};
 useEffect(()=>{stop();if(speed==="instant"){setFrame({text,count:text.length});return;}let count=0;setFrame({text,count});timer.current=window.setInterval(()=>{count=Math.min(text.length,count+2);setFrame({text,count});if(count>=text.length)stop();},speed==="fast"?12:38);return stop;},[text,speed]);
 return <span onClick={()=>{stop();setFrame({text,count:text.length});}}>{speed==="instant"?text:frame.text===text?text.slice(0,frame.count):""}</span>;
}
