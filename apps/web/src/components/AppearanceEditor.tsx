import { useEffect, useState } from "react";
import { FullPortrait } from "./FullPortrait";
import { loadFullPortraitPack } from "../data/fullPortraitPack";
import { readSavedAppearance, savePlayerAppearance, playerPortraitImageUrl, type SavedAppearanceRecord } from "../lib/worldClient";
import { isFullPortraitProfile, resolveFullPortrait, type FullPortraitProfile, type FullPortraitManifest, type PortraitSex } from "../lib/fullPortraitLibrary";
import type { CharacterProfile, WorldDefinition } from "../types";

interface Props {
  world: WorldDefinition; player: CharacterProfile; sessionId: string | null;
  applied?: FullPortraitProfile; onApply: (profile: FullPortraitProfile) => void; onClose: () => void;
}
const ageLabels = {young:"青年",middle:"中年",old:"老年"};
const sexLabels = {male:"男性",female:"女性"};
const MAX_BYTES=4*1024*1024;
function encodeFile(file: File): Promise<string> {
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onerror=()=>reject(new Error("无法读取图片。"));
    reader.onload=()=>{
      const value=reader.result;
      if(typeof value!=="string" || !value.includes(",")) reject(new Error("无法读取图片。"));
      else resolve(value.slice(value.indexOf(",")+1));
    };
    reader.readAsDataURL(file);
  });
}
export function AppearanceEditor({player,sessionId,applied,onApply,onClose}: Props) {
  const [pack,setPack]=useState<FullPortraitManifest|null>(null);
  const [previous,setPrevious]=useState<SavedAppearanceRecord|null>(null);
  const [draft,setDraft]=useState<FullPortraitProfile|null>(null);
  const [file,setFile]=useState<File|null>(null);
  const [fileUrl,setFileUrl]=useState<string|null>(null);
  const [sex,setSex]=useState<PortraitSex>("female");
  const [filter,setFilter]=useState<PortraitSex|"all">("all");
  const [ageFilter,setAgeFilter]=useState<keyof typeof ageLabels|"all">("all");
  const [loading,setLoading]=useState(true);
  const [saving,setSaving]=useState(false);
  const [error,setError]=useState("");
  useEffect(()=>{
    let active=true;
    void (async()=>{
      try {
        const [catalogue,stored]=await Promise.all([loadFullPortraitPack(),sessionId?readSavedAppearance(sessionId,player.id):Promise.resolve(null)]);
        if(!active)return;
        setPack(catalogue);setPrevious(stored);
        const current=stored?.profile??applied;
        if(isFullPortraitProfile(current)){setDraft(current);setSex(current.sex);}
      } catch {if(active)setError("无法读取外貌，未修改存档。");}
      finally {if(active)setLoading(false);}
    })();
    return()=>{active=false;};
  },[sessionId,player.id,applied]);
  useEffect(()=>{
    if(!file){setFileUrl(null);return;}
    const url=URL.createObjectURL(file);setFileUrl(url);
    return()=>URL.revokeObjectURL(url);
  },[file]);
  const chosen=pack&&draft?resolveFullPortrait(pack,draft):null;
  const galleryPortraits=pack?.portraits.filter(p=>(filter==="all"||p.sex===filter)&&(ageFilter==="all"||p.age===ageFilter))??[];
  const uploadSrc=fileUrl??(sessionId&&draft?.source==="player-upload"?playerPortraitImageUrl(sessionId,player.id,draft.portraitId):null);
  const save=async()=>{
    if(saving||(!file&&!chosen))return;
    setSaving(true);setError("");
    try {
      if(sessionId){
        if(!previous)throw new Error("未取得存档外貌记录。");
        const selection=file?{image_base64:await encodeFile(file),sex}:{portrait_id:chosen!.id};
        const accepted=await savePlayerAppearance(sessionId,player.id,previous,selection);
        if(!isFullPortraitProfile(accepted.profile))throw new Error("保存结果无效。");
        onApply(accepted.profile);
      }else if(draft&&chosen&&!file)onApply(draft);
      else throw new Error("自定义图片需先创建本机存档。");
      onClose();
    }catch(e){setError(e instanceof Error?e.message:"保存失败。");}
    finally{setSaving(false);}
  };
  return <div className="appearance-editor-shade">
    <section className="appearance-editor" role="dialog" aria-modal="true" aria-label="玩家外貌编辑">
      <header><h2>完整人物立绘 · {player.name}</h2><button className="button-quiet" disabled={saving} onClick={onClose}>关闭</button></header>
      <p>从共用图库选择一张完整立绘，或导入本机图片。外貌不改变角色能力和剧情。</p>
      {error&&<p role="alert">{error}</p>}
      {loading?<p>读取图库…</p>:<div className="appearance-editor-grid">
        <div className="appearance-preview"><FullPortrait portrait={chosen} uploadSrc={uploadSrc} name={player.name} sex={file?sex:draft?.sex??null}/></div>
        <div className="appearance-controls">
          <label>性别筛选<select value={filter} onChange={e=>setFilter(e.target.value as PortraitSex|"all")}><option value="all">全部</option><option value="male">男性</option><option value="female">女性</option></select></label>
          <label>年龄筛选<select value={ageFilter} onChange={e=>setAgeFilter(e.target.value as keyof typeof ageLabels|"all")}><option value="all">全部年龄</option><option value="young">青年</option><option value="middle">中年</option><option value="old">老年</option></select></label>
          <div className="portrait-gallery-section">
            <div className="portrait-gallery-heading"><strong>完整人物图库</strong><span>{galleryPortraits.length} 张</span></div>
            <div className="portrait-gallery" role="group" aria-label="完整人物图库">
              {galleryPortraits.map(p=><button key={p.id} type="button" className="portrait-gallery-item"
                aria-label={p.id+" · "+sexLabels[p.sex]+" · "+ageLabels[p.age]}
                aria-pressed={!file&&chosen?.id===p.id} disabled={saving}
                onClick={()=>{if(pack){setFile(null);setSex(p.sex);setDraft({version:2,source:"catalog",portraitId:p.id,packVersion:pack.packVersion,sex:p.sex});}}}>
                <img src={p.src} alt="" aria-hidden="true" loading="lazy" decoding="async" draggable={false}/>
                <span>{ageLabels[p.age]} · {p.id}</span>
              </button>)}
            </div>
            {pack&&galleryPortraits.length===0&&<p>当前筛选条件下没有人物。</p>}
            {!pack&&<p>图库暂时不可用，可使用本机自定义图片。</p>}
          </div>
          {sessionId?<><label>自定义图片<input type="file" accept="image/png,image/jpeg,image/webp" disabled={saving} onChange={e=>{
            const next=e.target.files?.[0];
            e.target.value=""; // Allow selecting the same file again after clearing/rejection.
            if(!next)return;
            if(next.size===0||next.size>MAX_BYTES||!["image/png","image/jpeg","image/webp"].includes(next.type)){setFile(null);setDraft(null);setError("请选择非空且不超过4 MB的PNG、JPEG或WebP图片。");return;}
            setError("");setFile(next);setDraft(null);
          }}/></label><label>占位图类型<select value={sex} onChange={e=>setSex(e.target.value as PortraitSex)} disabled={saving||!file}><option value="male">男性</option><option value="female">女性</option></select></label></>:<p>自定义图片需先创建本机存档。</p>}
          <button className="button-primary" disabled={saving||(!chosen&&!file)||!!sessionId&&!previous} onClick={()=>void save()}>{saving?"保存中…":"应用完整立绘"}</button>
        </div>
      </div>}
    </section>
  </div>;
}
