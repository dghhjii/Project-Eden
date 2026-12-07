import { useState } from "react";
import type { ResolvedLayer } from "../lib/portraitAssembly";

export function LayeredPortrait({ layers, name }: { layers: ResolvedLayer[]; name: string }) {
  const identity = JSON.stringify(layers.map(layer => layer.src));
  const [failed, setFailed] = useState<string | null>(null);
  if (failed === identity) return (
    <div className="scene-character-placeholder" aria-hidden="true">
      <span>{name.slice(0, 1)}</span><b>{name}</b>
    </div>
  );
  return (
    <div className="scene-layered-portrait" role="img" aria-label={name + "的角色立绘"}>
      {layers.map(layer => <img key={layer.layer} src={layer.src} alt="" aria-hidden="true"
        onError={() => setFailed(identity)} draggable={false} />)}
    </div>
  );
}
