import { parsePortraitManifest, type PortraitManifest } from "../lib/portraitAssembly";

let pending: Promise<PortraitManifest | null> | undefined;
// Local independent asset pack. Missing pack must not block the game.
export function loadPortraitPack(): Promise<PortraitManifest | null> {
  if (!pending) pending = fetch("/assets/eden-pack/manifest.json", {
    credentials: "same-origin", redirect: "error",
  }).then(async response => {
    if (!response.ok) return null;
    const text = await response.text();
    if (text.length > 4_000_000) return null;
    return parsePortraitManifest(JSON.parse(text));
  }).catch(() => null);
  return pending;
}
