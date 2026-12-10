import {useEffect,useRef} from "react";
import type {InformationTab} from "./InformationPanel";
type Tab={id:InformationTab;label:string;icon:string};
const groups:{name:string;icon:string;ids:InformationTab[]}[]=[
 {name:"剧情",icon:"⌂",ids:["overview","interactions"]},
 {name:"人物",icon:"人",ids:["characters","player","relationships"]},
 {name:"地图",icon:"▦",ids:["map"]},
 {name:"行动",icon:"▶",ids:["actions","settlements"]},
 {name:"目标",icon:"✓",ids:["tasks"]},
 {name:"组织",icon:"旗",ids:["organizations"]},
 {name:"经济",icon:"币",ids:["economy","resources"]},
 {name:"世界",icon:"地",ids:["world"]},
 {name:"机制",icon:"✦",ids:["mechanisms"]},
 {name:"系统",icon:"⚙",ids:["messages","history","saves","help"]},
];
export function workspaceTab(tab:InformationTab){return tab!=="overview"&&tab!=="interactions";}
export function WorkspaceNavigation({tabs,tab,opened,collapsed,onCollapse,onSelect,onSettings,locked}:{tabs:Tab[];tab:InformationTab;opened:boolean;collapsed:boolean;onCollapse:()=>void;onSelect:(id:InformationTab)=>void;onSettings:()=>void;locked:boolean}){
 const available=groups.map(g=>({...g,tabs:g.ids.flatMap(id=>tabs.filter(t=>t.id===id))})).filter(g=>g.tabs.length);
 const active=available.find(g=>g.ids.includes(tab));
 const navRef=useRef<HTMLElement>(null);
 useEffect(()=>{const nav=navRef.current;const selected=nav?.querySelector<HTMLElement>('[aria-current="page"]');if(!nav||!selected)return;const a=nav.getBoundingClientRect(),c=selected.getBoundingClientRect();if(c.left<a.left)nav.scrollLeft-=a.left-c.left+8;else if(c.right>a.right)nav.scrollLeft+=c.right-a.right+8;if(c.top<a.top)nav.scrollTop-=a.top-c.top+8;else if(c.bottom>a.bottom)nav.scrollTop+=c.bottom-a.bottom+8;},[tab,opened,collapsed]);
 return <nav ref={navRef} className="ui-game-nav ui-workspace-nav" aria-label="游戏导航">
 <button type="button" title={collapsed?"展开导航":"折叠导航"} aria-label={collapsed?"展开导航":"折叠导航"} aria-expanded={!collapsed} onClick={onCollapse}>☰ {!collapsed&&"菜单"}</button>
 {available.map(g=><div className="ui-nav-group" key={g.name}>
 <button type="button" className="ui-nav-primary" aria-label={g.tabs[0].label} title={g.name+" · "+g.tabs[0].label} aria-pressed={opened&&active===g} aria-current={opened&&g.tabs[0].id===tab?"page":undefined} onClick={()=>onSelect(g.tabs[0].id)}><span>{g.icon}</span>{!collapsed&&<span>{g.name}</span>}</button>
 {opened&&active===g&&g.tabs.length>1&&<div className="ui-nav-secondary">{g.tabs.slice(1).map(t=><button type="button" key={t.id} title={t.label} aria-label={t.label} aria-pressed={tab===t.id} aria-current={tab===t.id?"page":undefined} onClick={()=>onSelect(t.id)}>{collapsed?t.icon:t.label}</button>)}</div>}
 </div>)}
 <button type="button" aria-label="打开设置" title="游戏设置" disabled={locked} onClick={onSettings}>⚙ {!collapsed&&"设置"}</button>
 </nav>
}
