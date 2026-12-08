import { useState } from "react";
import type { FullPortrait as Portrait } from "../lib/fullPortraitLibrary";

/** V2: one entire image per NPC; fallback never changes the saved portrait id. */
export function FullPortrait({ portrait, uploadSrc = null, name, sex, active = true }: {
  portrait: Portrait | null;
  uploadSrc?: string | null;
  name: string;
  sex: "male" | "female" | null;
  active?: boolean;
}) {
  const [failed, setFailed] = useState<string[]>([]);
  const source = uploadSrc ?? portrait?.src ?? null;
  const placeholder = sex ? "/assets/eden-pack/full-portraits/placeholders/" + sex + ".png" : null;
  const primaryOK = source && !failed.includes(source);
  const chosen = primaryOK ? source : placeholder;
  const showText = !chosen || failed.includes(chosen);
  return (
    <div className="scene-layered-portrait"
      role="img" aria-label={name + "的角色立绘"}
      style={{ opacity: active ? 1 : 0.55 }}>
      {showText || !chosen
        ? <div className="scene-character-placeholder" aria-hidden="true">
            <span>{name.slice(0, 1)}</span><b>{name}</b>
          </div>
        : <img key={chosen} src={chosen} alt="" aria-hidden="true"
            onError={() => setFailed(previous =>
              previous.includes(chosen) ? previous : [...previous, chosen])}
            draggable={false} />}
    </div>
  );
}
