import { useEffect, useState } from "react";
import { LayeredPortrait } from "./LayeredPortrait";
import { loadPortraitPack } from "../data/portraitPack";
import { loadOrInitializeAppearance } from "../lib/worldClient";
import { assembleAppearance, resolvePortrait, resolveBackground, visualTheme, previewSeed, type PortraitManifest, type AppearanceProfile } from "../lib/portraitAssembly";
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
  playerAppearance?: {characterId: string; profile: AppearanceProfile};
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
  const [savedAppearances, setSavedAppearances] = useState<{session: string; profiles: Map<string, unknown>} | null>(null);
  const [brokenBackground, setBrokenBackground] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    void loadPortraitPack().then(value => { if (active) setPack(value); });
    return () => { active = false; };
  }, []);
  const theme = visualTheme(world.world_bible.genre, world.world_bible.era);
  const locationId = scene?.background_location_id || currentLocationId;
  const background = pack ? resolveBackground(pack, theme, locationId || "") : null;
  const location = world.world_bible.locations.find((item) => item.id === locationId);
  const plannedCharacters = scene?.characters?.length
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

  // Only actors actually displayed receive a durable presentation profile.
  const visibleIds = JSON.stringify(plannedCharacters.map(p => p.character_id));
  useEffect(() => {
    if (!pack || !sessionId) return;
    let active = true;
    const visible: string[] = JSON.parse(visibleIds);
    void Promise.all(visible.map(async id => {
      const character = world.world_bible.characters.find(c => c.id === id);
      if (!character) return [id, null] as const;
      const candidate = resolveCharacterAsset(character) ? null : assembleAppearance(pack, {theme, role: character.role},
        previewSeed(sessionId, character.id));
      try {
        return [id, await loadOrInitializeAppearance(sessionId, id, candidate)] as const;
      } catch { return [id, null] as const; }
    })).then(rows => {
      if (active) setSavedAppearances({session: sessionId, profiles: new Map(rows)});
    });
    return () => { active = false; };
  }, [pack, sessionId, visibleIds, world, theme]);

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
        {plannedCharacters.map((plan) => {
          const character = world.world_bible.characters.find(
            (item) => item.id === plan.character_id
          );
          const name = character?.name || (plan.character_id === "speaker" ? speakerName : plan.character_id);
          const asset = character ? resolveCharacterAsset(character) : null;
          const appearance = pack && character
            ? playerAppearance?.characterId === character.id ? playerAppearance.profile : sessionId
              ? savedAppearances?.session === sessionId ? savedAppearances.profiles.get(character.id) : null
              : previewPortraits && !asset ? assembleAppearance(pack,
                { theme, role: character.role }, previewSeed(world.id, character.id)) : null
            : null;
          const layers = pack && appearance ? resolvePortrait(pack, appearance, plan.expression) : null;
          const isSpeaker = name === speakerName;
          return (
            <div
              className={
                "scene-character scene-slot-" + plan.slot +
                (plan.emphasis || isSpeaker ? " is-emphasized" : "") +
                (isSpeaker ? " is-speaking" : "")
              }
              data-expression={plan.expression}
              key={plan.character_id}
              aria-label={name + (isSpeaker ? "，当前发言人物" : "")}
            >
              {layers ? <LayeredPortrait layers={layers} name={name} /> : asset ? (
                <img src={asset.src} alt={asset.alt} />
              ) : (
                <div className="scene-character-placeholder" aria-hidden="true">
                  <span>{name.slice(0, 1)}</span>
                  <b>{name}</b>
                </div>
              )}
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
