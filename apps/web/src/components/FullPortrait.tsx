import { useState } from "react";
import type { FullPortrait as Portrait } from "../lib/fullPortraitLibrary";

/** A single complete V2 image. Failure never mutates the NPC's saved portrait id. */
export function FullPortrait({ portrait, name, sex, active = true }: {
  portrait: Portrait | null;
  name: string;
  sex: "male" | "female";
  active?: boolean;
}) {
  const [brokenSrc, setBrokenSrc] = useState<string | null>(null);
  const source = portrait?.src ?? null;
  const placeholder = "/assets/eden-pack/full-portraits/placeholders/" + sex + ".png";
  const src = source && source !== brokenSrc ? source : placeholder;
  const fallbackFailed = brokenSrc === placeholder;
  return (
    <div className="scene-layered-portrait"
      role="img" aria-label={name + "的角色立绘"}
      style={{ opacity: active ? 1 : 0.55 }}>
      {!fallbackFailed && <img key={src} src={src} alt="" aria-hidden="true"
        onError={() => setBrokenSrc(src)} draggable={false} />}
      {fallbackFailed && <div className="scene-character-placeholder" aria-hidden="true">
        <span>{name.slice(0, 1)}</span><b>{name}</b>
      </div>}
    </div>
  );
}
