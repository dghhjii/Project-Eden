import { useEffect, useState } from "react";
import { loadPortraitPack } from "../data/portraitPack";
import { loadOrInitializeFullAppearance, playerPortraitImageUrl, type FullAppearanceRecord } from "../lib/worldClient";
import { FullPortrait } from "./FullPortrait";
import { loadFullPortraitPack } from "../data/fullPortraitPack";
import { isFullPortraitProfile, resolveFullPortrait, visiblePortraitPlans, previewPortrait, type FullPortraitManifest, type FullPortraitProfile } from "../lib/fullPortraitLibrary";
import { resolveBackground, visualTheme, type PortraitManifest } from "../lib/portraitAssembly";
import { PixiBackdrop } from "./PixiBackdrop";
import { resolveCharacterAsset } from "../data/assetManifest";
import type { ScenePlan, WorldDefinition } from "../types";

interface SceneStageProps {
  world: WorldDefinition;
  scene?: ScenePlan;
  speakerName: string;
  currentLocationId: string | null;
  previewPortraits?: boolean;
  sessionId?: string | null;
  playerAppearance?: {characterId: string; profile: FullPortraitProfile};
}

export function SceneStage({
  world,
  scene,
  speakerName,
  currentLocationId,
  previewPortraits = false,
  sessionId = null,
  playerAppearance
}: SceneStageProps) {
  const [pack, setPack] = useState<PortraitManifest | null>(null);
  const [fullPack, setFullPack] = useState<FullPortraitManifest | null>(null);
  const [savedAppearances, setSavedAppearances] = useState<{session: string; worldId: string; profiles: Map<string, FullAppearanceRecord | null>} | null>(null);
  const [brokenBackground, setBrokenBackground] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    void loadPortraitPack().then(value => { if (active) setPack(value); });
    void loadFullPortraitPack().then(value => { if (active) setFullPack(value); });
    return () => { active = false; };
  }, []);
  const theme = visualTheme(world.world_bible.genre, world.world_bible.era);
  const locationId = scene?.background_location_id || currentLocationId;
  const background = pack ? resolveBackground(pack, theme, locationId || "") : null;
  const location = world.world_bible.locations.find((item) => item.id === locationId);
  const allPlannedCharacters = scene?.characters?.length
    ? scene.characters
    : (() => {
        const speaker = world.world_bible.characters.find(
          (item) => item.name === speakerName
        );
        return speaker
          ? [{
              character_id: speaker.id,
              slot: "center" as const,
              expression: "neutral" as const,
              emphasis: true
            }]
          : [];
      })();

  const speaker = world.world_bible.characters.find(c => c.name === speakerName);
  const slotOrder = ["far_left", "left", "center", "right", "far_right"];
  const plannedCharacters = visiblePortraitPlans(allPlannedCharacters, speaker?.id).sort((a,b)=>slotOrder.indexOf(a.slot)-slotOrder.indexOf(b.slot));

  // Only actors actually displayed receive a durable presentation profile.
  const visibleIds = JSON.stringify(plannedCharacters.map(p => p.character_id));
  useEffect(() => {
    if (!sessionId) return;
    let active = true;
    const visible: string[] = JSON.parse(visibleIds);
    void Promise.all(visible.map(async id => {
      const character = world.world_bible.characters.find(c => c.id === id);
      if (!character) return [id, null] as const;
      try {
        return [id, await loadOrInitializeFullAppearance(sessionId, id)] as const;
      } catch { return [id, null] as const; }
    })).then(rows => {
      if (active) setSavedAppearances({session: sessionId, worldId: world.id, profiles: new Map(rows)});
    });
    return () => { active = false; };
  }, [sessionId, visibleIds, world, playerAppearance]);

  const mood = scene?.mood || "mystery";
  const transition = scene?.transition || "fade";

  return (
    <section
      className={"scene-stage scene-mood-" + mood + " scene-transition-" + transition}
      aria-label="当前剧情场景"
    >
      <div className="scene-background" />
      {background && brokenBackground !== background.src && <img className="scene-pack-background"
        src={background.src} alt="" aria-hidden="true" onError={() => setBrokenBackground(background.src)} /> }
      <PixiBackdrop />
      <div className="scene-atmosphere" />
      <div className="scene-location-label">
        <span>LOCATION</span>
        <strong>{location?.name || world.title}</strong>
      </div>
      <div className="scene-character-layer">
        {plannedCharacters.map((plan, index) => {
          const character = world.world_bible.characters.find(
            (item) => item.id === plan.character_id
          );
          const name = character?.name || (plan.character_id === "speaker" ? speakerName : plan.character_id);
          const asset = character ? resolveCharacterAsset(character) : null;
          const record = character && savedAppearances?.session === sessionId && savedAppearances.worldId === world.id
            ? savedAppearances.profiles.get(character.id) : null;
          const appearance = character && playerAppearance?.characterId === character.id ? playerAppearance.profile : record?.profile;
          const fullProfile = isFullPortraitProfile(appearance) ? appearance : null;
          const portrait = fullPack && fullProfile ? resolveFullPortrait(fullPack, fullProfile) : fullPack && previewPortraits && !sessionId && character ? previewPortrait(fullPack,world.id,character.id,character.appearance) : null;
          const uploadSrc = fullProfile?.source === "player-upload" && sessionId && character
            ? playerPortraitImageUrl(sessionId, character.id, fullProfile.portraitId) : null;
          const isSpeaker = name === speakerName;
          return (
            <div
              className={
                "scene-character scene-slot-" + plan.slot +
                (isSpeaker ? " is-emphasized" : "") +
                (isSpeaker ? " is-speaking" : "")
              }
              style={{left: ((index + 0.5) * 100 / plannedCharacters.length) + "%", right: "auto",
                transform: "translateX(-50%)", width: Math.min(46, 100 / plannedCharacters.length) + "%"}}
              data-portrait-id={fullProfile?.portraitId}
              key={plan.character_id}
              aria-label={name + (isSpeaker ? "，当前发言人物" : "")}
            >
              {!fullProfile && !portrait && !record?.sex && asset && !sessionId ? <img src={asset.src} alt={asset.alt} style={{opacity:isSpeaker ? 1 : 0.55}} />
                : <FullPortrait portrait={portrait} uploadSrc={uploadSrc} name={name} sex={fullProfile?.sex ?? portrait?.sex ?? record?.sex ?? null} active={isSpeaker} />}
              <span className="scene-character-name">{name}</span>
            </div>
          );
        })}
        {plannedCharacters.length === 0 && (
          <div className="scene-character scene-slot-center is-emphasized is-speaking">
            <div className="scene-character-placeholder" aria-hidden="true">
              <span>{speakerName.slice(0, 1)}</span>
              <b>{speakerName}</b>
            </div>
            <span className="scene-character-name">{speakerName}</span>
          </div>
        )}
      </div>
    </section>
  );
}
