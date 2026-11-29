import { PixiBackdrop } from "./PixiBackdrop";
import { resolveCharacterAsset } from "../data/assetManifest";
import type { ScenePlan, WorldDefinition } from "../types";

interface SceneStageProps {
  world: WorldDefinition;
  scene?: ScenePlan;
  speakerName: string;
  currentLocationId: string | null;
}

export function SceneStage({
  world,
  scene,
  speakerName,
  currentLocationId
}: SceneStageProps) {
  const locationId = scene?.background_location_id || currentLocationId;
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

  const mood = scene?.mood || "mystery";
  const transition = scene?.transition || "fade";

  return (
    <section
      className={"scene-stage scene-mood-" + mood + " scene-transition-" + transition}
      aria-label="当前剧情场景"
    >
      <div className="scene-background" />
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
              {asset ? (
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
