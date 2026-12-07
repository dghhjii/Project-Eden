/** F11 presentation-only asset selection; never writes story state. */
export const LAYERS = ["hair_back", "body", "outfit", "face", "eyes", "eyebrows",
  "nose", "mouth", "hair_front", "age", "accessory_ear", "accessory_face", "accessory_head"] as const;
export type Layer = typeof LAYERS[number];
export type Expression = "happy" | "angry" | "sad" | "surprised";
export type BodyGroup = "male" | "female";
const REQUIRED = LAYERS.slice(0, 9);
const EXPRESSIONS = ["happy", "angry", "sad", "surprised"] as const;
const ID = /^[a-z0-9][a-z0-9_-]{0,63}$/;
const PNG = /^\/assets\/eden-pack\/portraits\/(?:[a-z0-9_-]+\/)*[a-z0-9_-]+\.png$/;
const WEBP = /^\/assets\/eden-pack\/backgrounds\/(?:[a-z0-9_-]+\/)*[a-z0-9_-]+\.webp$/;
export interface Part {
  id: string; layer: Layer; src: string; width: 512; height: 768;
  bodies?: BodyGroup[]; skin?: string; hairColor?: string; theme?: string;
  roles?: string[]; ageStages?: string[]; variants?: Partial<Record<Expression, string>>;
}
export interface Background {
  id: string; src: string; width: 1920; height: 1080; theme: string; locations?: string[];
}
export interface PortraitManifest {
  version: 1; packVersion: string; parts: Part[]; backgrounds: Background[];
}
export interface AppearanceContext {
  body?: BodyGroup; theme: string; role?: string; ageStage?: string;
}
export interface AppearanceProfile {
  version: 1; packVersion: string; seed: number; body: BodyGroup; skin: string;
  hairColor: string; parts: Partial<Record<Layer, string>>;
}
export interface ResolvedLayer { layer: Layer; id: string; src: string }
const record = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);
const id = (v: unknown): v is string => typeof v === "string" && ID.test(v);
const body = (v: unknown): v is BodyGroup => v === "male" || v === "female";
const tags = (v: unknown): v is string[] => Array.isArray(v) && v.length <= 32 &&
  v.every(x => typeof x === "string" && x.length > 0 && x.length <= 100);
const path = (v: unknown, re: RegExp): v is string => typeof v === "string" && re.test(v);
const isLayer = (v: unknown): v is Layer => LAYERS.includes(v as Layer);
const isExpression = (v: unknown): v is Expression => EXPRESSIONS.includes(v as Expression);
const seedOK = (v: unknown): v is number => typeof v === "number" && Number.isSafeInteger(v) && v >= 0 && v <= 0xffffffff;

export function parsePortraitManifest(v: unknown): PortraitManifest | null {
  if (!record(v) || v.version !== 1 || !id(v.packVersion) ||
      !Array.isArray(v.parts) || v.parts.length > 8192 ||
      !Array.isArray(v.backgrounds) || v.backgrounds.length > 512) return null;
  const seen = new Set<string>(), parts: Part[] = [], backgrounds: Background[] = [];
  for (const p of v.parts) {
    if (!record(p) || !id(p.id) || seen.has(p.id) || !isLayer(p.layer) ||
        !path(p.src, PNG) || p.width !== 512 || p.height !== 768 ||
        (p.bodies !== undefined && (!Array.isArray(p.bodies) || !p.bodies.length || !p.bodies.every(body))) ||
        (p.skin !== undefined && !id(p.skin)) || (p.hairColor !== undefined && !id(p.hairColor)) ||
        (p.theme !== undefined && !id(p.theme)) || (p.roles !== undefined && !tags(p.roles)) ||
        (p.ageStages !== undefined && !tags(p.ageStages))) return null;
    if ((p.layer === "body" && (!p.bodies || !p.skin)) ||
        (p.layer === "face" && !p.skin) ||
        ((p.layer === "hair_front" || p.layer === "hair_back") && !p.hairColor) ||
        (p.layer === "outfit" && (!p.theme || !p.bodies))) return null;
    if (p.variants !== undefined && (!["eyes", "eyebrows", "mouth"].includes(p.layer) ||
        !record(p.variants) || Object.entries(p.variants).some(([k, src]) => !isExpression(k) || !path(src, PNG)))) return null;
    seen.add(p.id);
    parts.push(p as unknown as Part);
  }
  for (const b of v.backgrounds) {
    if (!record(b) || !id(b.id) || seen.has(b.id) || !path(b.src, WEBP) ||
        b.width !== 1920 || b.height !== 1080 || !id(b.theme) ||
        (b.locations !== undefined && !tags(b.locations))) return null;
    seen.add(b.id); backgrounds.push(b as unknown as Background);
  }
  return { version: 1, packVersion: v.packVersion, parts, backgrounds };
}

function randomFrom(seed: number) {
  let n = seed >>> 0;
  return () => {
    n = (n + 0x6D2B79F5) | 0;
    let t = Math.imul(n ^ (n >>> 15), 1 | n);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function pick<T extends {id: string}>(pool: T[], random: () => number): T | undefined {
  const sorted = [...pool].sort((a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  return sorted[Math.floor(random() * sorted.length)];
}
function compatible(p: Part, b: BodyGroup, skin: string, hair: string) {
  return (!p.bodies || p.bodies.includes(b)) && (!p.skin || p.skin === skin) &&
    (!p.hairColor || p.hairColor === hair);
}
function outfits(pool: Part[], context: AppearanceContext) {
  const same = pool.filter(p => p.theme === context.theme);
  const roles = same.filter(p => context.role && p.roles?.includes(context.role));
  return roles.length ? roles : same.filter(p => !p.roles?.length);
}
function eligible(p: Part, c: AppearanceContext) {
  return (!p.theme || p.theme === c.theme) &&
    (!p.roles?.length || (!!c.role && p.roles.includes(c.role))) &&
    (!p.ageStages?.length || (!!c.ageStage && p.ageStages.includes(c.ageStage)));
}

/** Select individual compatible parts. Caller stores actual IDs, not just seed. */
export function assembleAppearance(m: PortraitManifest, c: AppearanceContext, seed: number): AppearanceProfile | null {
  if (!seedOK(seed)) return null;
  const random = randomFrom(seed);
  const parts = m.parts.filter(p => p.layer === "outfit" || eligible(p, c));
  const choices: {id: string; body: BodyGroup; skin: string; hair: string}[] = [];
  const bodies: BodyGroup[] = c.body ? [c.body] : ["male", "female"];
  const skins = [...new Set(parts.filter(p => p.layer === "body").map(p => p.skin!))];
  const hairs = [...new Set(parts.filter(p => p.layer === "hair_back").map(p => p.hairColor!))];
  for (const b of bodies) for (const skin of skins) for (const hair of hairs) {
    const pool = parts.filter(p => compatible(p, b, skin, hair));
    if (REQUIRED.every(l => l === "outfit" ? outfits(pool.filter(p => p.layer === l), c).length > 0 :
      pool.some(p => p.layer === l))) choices.push({id: [b, skin, hair].join(":"), body: b, skin, hair});
  }
  const chosen = pick(choices, random);
  if (!chosen) return null;
  const pool = parts.filter(p => compatible(p, chosen.body, chosen.skin, chosen.hair));
  const selected: AppearanceProfile["parts"] = {};
  for (const l of LAYERS) {
    let candidates = pool.filter(p => p.layer === l);
    if (l === "outfit") candidates = outfits(candidates, c);
    if (l === "age") candidates = candidates.filter(p => !!c.ageStage && p.ageStages?.includes(c.ageStage));
    if (l.startsWith("accessory_") && random() < 0.5) continue;
    const p = pick(candidates, random);
    if (p) selected[l] = p.id;
  }
  return { version: 1, packVersion: m.packVersion, seed, body: chosen.body,
    skin: chosen.skin, hairColor: chosen.hair, parts: selected };
}
export function resolveExpression(expression: string): Expression | undefined {
  return expression === "smile" ? "happy" : isExpression(expression) ? expression : undefined;
}
export function resolvePortrait(m: PortraitManifest, v: unknown, expression: string): ResolvedLayer[] | null {
  if (!record(v) || v.version !== 1 || v.packVersion !== m.packVersion || !seedOK(v.seed) ||
      !body(v.body) || !id(v.skin) || !id(v.hairColor) || !record(v.parts) ||
      Object.keys(v.parts).some(k => !isLayer(k))) return null;
  const profile = v as unknown as AppearanceProfile;
  const emotional = resolveExpression(expression);
  const byId = new Map(m.parts.map(p => [p.id, p]));
  const result: ResolvedLayer[] = [];
  for (const l of LAYERS) {
    const key = profile.parts[l];
    if (key === undefined && !REQUIRED.includes(l)) continue;
    const p = id(key) ? byId.get(key) : undefined;
    if (!p || p.layer !== l || !compatible(p, profile.body, profile.skin, profile.hairColor)) return null;
    result.push({layer: l, id: p.id, src: (emotional && p.variants?.[emotional]) || p.src});
  }
  return result;
}
export function changeOutfit(m: PortraitManifest, p: AppearanceProfile, c: AppearanceContext,
                             seed: number): AppearanceProfile | null {
  if (!seedOK(seed) || !resolvePortrait(m, p, "neutral") || (c.body && c.body !== p.body)) return null;
  const next = pick(outfits(m.parts.filter(a => a.layer === "outfit" &&
    compatible(a, p.body, p.skin, p.hairColor)), c), randomFrom(seed));
  return next ? {...p, parts: {...p.parts, outfit: next.id}} : null;
}
export function resolveBackground(m: PortraitManifest, theme: string, location: string): Background | null {
  const exact = m.backgrounds.filter(b => b.theme === theme && b.locations?.includes(location));
  const general = m.backgrounds.filter(b => b.theme === theme && !b.locations?.length);
  const shared = m.backgrounds.filter(b => b.theme === "shared" && !b.locations?.length);
  return pick(exact.length ? exact : general.length ? general : shared, () => 0) ?? null;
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
export function previewSeed(world: string, character: string): number {
  let h = 2166136261;
  for (const c of JSON.stringify([world, character])) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return h >>> 0;
}


/** The player editor can change one compatible part at a time. */
export function editableParts(m: PortraitManifest, p: AppearanceProfile, c: AppearanceContext,
                              l: Layer): Part[] {
  if (!resolvePortrait(m, p, "neutral")) return [];
  const pool = m.parts.filter(a => a.layer === l && compatible(a, p.body, p.skin, p.hairColor));
  if (l === "outfit") return outfits(pool, c);
  return pool.filter(a => eligible(a, c) && (l !== "age" || !!c.ageStage));
}
export function replaceAppearancePart(m: PortraitManifest, p: AppearanceProfile, c: AppearanceContext,
                                      l: Layer, partId: string | null): AppearanceProfile | null {
  if (partId === null) {
    if (REQUIRED.includes(l)) return null;
    const parts = {...p.parts};
    delete parts[l];
    const candidate = {...p, parts};
    return resolvePortrait(m, candidate, "neutral") ? candidate : null;
  }
  if (!editableParts(m, p, c, l).some(a => a.id === partId)) return null;
  return {...p, parts: {...p.parts, [l]: partId}};
}
