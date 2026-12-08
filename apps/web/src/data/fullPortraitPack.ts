import { parseFullPortraitManifest, type FullPortraitManifest } from "../lib/fullPortraitLibrary";

let pending: Promise<FullPortraitManifest | null> | undefined;

/** Local manifest only. No CDN, external URLs, or image-generation calls. */
export function loadFullPortraitPack(): Promise<FullPortraitManifest | null> {
  if (!pending) {
    pending = fetch("/assets/eden-pack/full-portraits/manifest.json", {
      credentials: "same-origin", redirect: "error",
    }).then(async response => {
      if (!response.ok) return null;
      const body = await response.text();
      if (body.length > 4_000_000) return null;
      return parseFullPortraitManifest(JSON.parse(body));
    }).catch(() => null);
  }
  return pending;
}
