import { parseBackgroundManifest, type BackgroundManifest } from "../lib/backgroundLibrary";

let pending: Promise<BackgroundManifest | null> | undefined;

/** Local-only scene background catalogue; it contains no character parts. */
export function loadBackgroundPack(): Promise<BackgroundManifest | null> {
  if (!pending) {
    pending = fetch("/assets/eden-pack/backgrounds/manifest.json", {
      credentials: "same-origin", redirect: "error",
    }).then(async response => {
      if (!response.ok) return null;
      const body = await response.text();
      if (body.length > 1_000_000) return null;
      return parseBackgroundManifest(JSON.parse(body));
    }).catch(() => null);
  }
  return pending;
}
