import { useEffect, useState } from "react";
import { LayeredPortrait } from "./LayeredPortrait";
import { loadPortraitPack } from "../data/portraitPack";
import { readSavedAppearance, savePlayerAppearance, type SavedAppearanceRecord } from "../lib/worldClient";
import { LAYERS, assembleAppearance, resolvePortrait, editableParts, replaceAppearancePart,
  visualTheme, previewSeed, type AppearanceProfile, type PortraitManifest, type Layer, type BodyGroup } from "../lib/portraitAssembly";
import type { CharacterProfile, WorldDefinition } from "../types";

const labels: Record<Layer,string> = {
  hair_back:"后发", body:"身体", outfit:"服装", face:"脸型", eyes:"眼睛", eyebrows:"眉毛",
  nose:"鼻子", mouth:"嘴", hair_front:"前发", age:"年龄特征",
  accessory_ear:"耳饰", accessory_face:"面饰", accessory_head:"头饰",
};
interface Props {
  world: WorldDefinition; player: CharacterProfile; sessionId: string | null;
  applied?: AppearanceProfile; onApply: (profile: AppearanceProfile) => void; onClose: () => void;
}
export function AppearanceEditor({world,player,sessionId,applied,onApply,onClose}: Props) {
  const [pack,setPack] = useState<PortraitManifest | null>(null);
  const [draft,setDraft] = useState<AppearanceProfile | null>(null);
  const [previous,setPrevious] = useState<SavedAppearanceRecord | null>(null);
  const [expression,setExpression] = useState("happy");
  const [loading,setLoading] = useState(true);
  const [saving,setSaving] = useState(false);
  const [error,setError] = useState("");
  const context = {theme:visualTheme(world.world_bible.genre,world.world_bible.era),role:player.role};
  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const m = await loadPortraitPack();
        if (!active) return;
        if (!m) { setError("尚无可用的立绘素材清单。"); return; }
        setPack(m);
        const stored = sessionId ? await readSavedAppearance(sessionId, player.id) : null;
        if (!active) return;
        setPrevious(stored);
        const current = stored?.profile ?? applied;
        setDraft(current && resolvePortrait(m,current,"neutral") ? current :
          assembleAppearance(m, {theme:visualTheme(world.world_bible.genre,world.world_bible.era),role:player.role},
            previewSeed(sessionId || world.id,player.id)));
      } catch { if (active) setError("无法读取外貌，未修改存档。"); }
      finally { if (active) setLoading(false); }
    })();
    return () => {active=false;};
  }, [sessionId,player,world,applied]);
  const reroll = (body?: BodyGroup) => {
    if (!pack) return;
    const seed = crypto.getRandomValues(new Uint32Array(1))[0];
    const candidate = assembleAppearance(pack,{...context,body},seed);
    if (candidate) {setDraft(candidate);setError("");}
    else setError("此题材或体型尚无完整兼容部件。");
  };
  const save = async () => {
    if (!pack || !draft || !resolvePortrait(pack,draft,"neutral") || saving) return;
    setSaving(true);setError("");
    try {
      if (sessionId) {
        if (!previous) throw new Error("未取得存档外貌记录。");
        const accepted = await savePlayerAppearance(sessionId,player.id,previous,draft);
        if (!accepted.profile || !resolvePortrait(pack,accepted.profile,"neutral")) throw new Error("保存结果无法显示。");
        onApply(accepted.profile);
      } else onApply(draft);
      onClose();
    } catch (e) {setError(e instanceof Error ? e.message : "保存失败。");}
    finally {setSaving(false);}
  };
  const layers = pack && draft ? resolvePortrait(pack,draft,expression) : null;
  return <div className="appearance-editor-shade">
    <section className="appearance-editor" role="dialog" aria-modal="true" aria-label="玩家外貌编辑">
      <header><h2>玩家外貌 · {player.name}</h2><button className="button-quiet" disabled={saving} onClick={onClose}>关闭</button></header>
      <p>仅调整演出外貌，不改变角色能力、身份或剧情。</p>
      {loading ? <p>读取素材与外貌记录…</p> : <>
        {error && <p role="alert">{error}</p>}
        {pack && <div className="appearance-editor-grid">
          <div className="appearance-preview">{layers ? <LayeredPortrait layers={layers} name={player.name} /> : <p>暂无兼容立绘</p>}</div>
          <div className="appearance-controls">
            <div className="appearance-actions">
              <button className="button-quiet" disabled={saving} onClick={()=>reroll()}>随机组合</button>
              <button className="button-quiet" disabled={saving} onClick={()=>reroll("male")}>男性体型</button>
              <button className="button-quiet" disabled={saving} onClick={()=>reroll("female")}>女性体型</button>
            </div>
            <label>表情预览<select value={expression} onChange={e=>setExpression(e.target.value)}>
              <option value="happy">开心</option><option value="angry">愤怒</option><option value="sad">悲伤</option><option value="surprised">惊讶</option>
            </select></label>
            {draft && LAYERS.map((l,index) => {
              const pool=editableParts(pack,draft,context,l);
              if (!pool.length) return null;
              return <label key={l}>{labels[l]}<select disabled={saving} value={draft.parts[l] || ""}
                onChange={e=>{const next=replaceAppearancePart(pack,draft,context,l,e.target.value || null);if(next)setDraft(next);}}>
                {index>=9 && <option value="">无</option>}
                {pool.map(p=><option key={p.id} value={p.id}>{p.id}</option>)}
              </select></label>;
            })}
            <button className="button-primary" disabled={!layers || saving || (!!sessionId && !previous)} onClick={()=>void save()}>
              {saving?"保存中…":sessionId?"保存玩家外貌":"应用临时外貌"}
            </button>
          </div>
        </div>}
      </>}
    </section>
  </div>;
}
