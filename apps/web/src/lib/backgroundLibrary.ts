/** F11 V2 keeps scene backgrounds separate from the retired modular portrait system. */
export interface Background {
  id: string;
  src: string;
  width: 1920;
  height: 1080;
  theme: string;
  locations?: string[];
}
export interface BackgroundManifest {
  version: 1;
  packVersion: string;
  backgrounds: Background[];
}
const ID = /^[a-z0-9][a-z0-9_-]{0,63}$/;
const WEBP = /^\\/assets\\/eden-pack\\/backgrounds\\/(?:[a-z0-9_-]+\\/)*[a-z0-9_-]+\\.webp$/;
const isObject = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);
const tags = (v: unknown): v is string[] =>
  Array.isArray(v) && v.length <= 32 &&
  v.every(x => typeof x === "string" && x.length > 0 && x.length <= 100);

/** Parse only background metadata. Legacy V1 portrait parts are never loaded. */
export function parseBackgroundManifest(raw: unknown): BackgroundManifest | null {
  if (!isObject(raw) || raw.version !== 1 ||
      typeof raw.packVersion !== "string" || !ID.test(raw.packVersion) ||
      !Array.isArray(raw.backgrounds) || raw.backgrounds.length > 512 ||
      Object.keys(raw).some(key => !["version", "packVersion", "backgrounds"].includes(key))) return null;
  const ids = new Set<string>();
  const paths = new Set<string>();
  const backgrounds: Background[] = [];
  for (const value of raw.backgrounds) {
    if (!isObject(value) || typeof value.id !== "string" || !ID.test(value.id) ||
        typeof value.src !== "string" || !WEBP.test(value.src) ||
        value.width !== 1920 || value.height !== 1080 ||
        typeof value.theme !== "string" || !ID.test(value.theme) ||
        (value.locations !== undefined && !tags(value.locations)) ||
        Object.keys(value).some(key => !["id", "src", "width", "height", "theme", "locations"].includes(key)) ||
        ids.has(value.id) || paths.has(value.src)) return null;
    ids.add(value.id);
    paths.add(value.src);
    backgrounds.push({
      id: value.id, src: value.src, width: 1920, height: 1080,
      theme: value.theme, ...(value.locations ? {locations: [...value.locations]} : {})
    });
  }
  return {version: 1, packVersion: raw.packVersion, backgrounds};
}

export function resolveBackground(manifest: BackgroundManifest, theme: string, location: string): Background | null {
  const sorted = (items: Background[]) => [...items].sort((a, b) => a.id.localeCompare(b.id));
  const exact = sorted(manifest.backgrounds.filter(b => b.theme === theme && b.locations?.includes(location)));
  const general = sorted(manifest.backgrounds.filter(b => b.theme === theme && !b.locations?.length));
  const shared = sorted(manifest.backgrounds.filter(b => b.theme === "shared" && !b.locations?.length));
  return exact[0] ?? general[0] ?? shared[0] ?? null;
}

export function visualTheme(genre: string, era: string): string {
  const text = (genre + " " + era).toLowerCase();
  if (/科幻|science.fiction|scifi|未来/.test(text)) return "scifi";
  if (/校园|campus|school/.test(text)) return "campus";
  if (/修仙|仙侠|cultivation|xianxia/.test(text)) return "cultivation";
  if (/西方古代|western.ancient/.test(text)) return "western_ancient";
  if (/古代|历史|武侠|ancient|historical|wuxia/.test(text)) return "eastern_ancient";
  if (/现代|职场|商业|modern|business/.test(text)) return "modern";
  return "shared";
}
