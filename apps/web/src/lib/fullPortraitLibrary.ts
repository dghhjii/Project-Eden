/** F11 V2 full-image catalogue (one image per person), presentation-only. */
export type PortraitSex = "male" | "female";
export type PortraitAge = "young" | "middle" | "old";
export interface FullPortrait {
  id: string;
  sex: PortraitSex;
  age: PortraitAge;
  src: string;
  width: 512;
  height: 768;
  sha256: string;
}
export interface FullPortraitManifest {
  version: 2;
  packVersion: string;
  portraits: FullPortrait[];
}
export interface FullPortraitProfile {
  version: 2;
  portraitId: string;
  source: "catalog" | "player-upload";
  packVersion: string;
  sex: PortraitSex;
}
const IDENTIFIER = /^[a-z0-9][a-z0-9_-]{0,63}$/;
const PNG_PATH = /^\/assets\/eden-pack\/full-portraits\/(male|female)\/[a-z0-9][a-z0-9_-]{0,63}\.png$/;
const HASH = /^[a-f0-9]{64}$/;
const isObject = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);
const sexOK = (v: unknown): v is PortraitSex => v === "male" || v === "female";
const ageOK = (v: unknown): v is PortraitAge => v === "young" || v === "middle" || v === "old";

/** Fail closed for corrupt/untrusted catalogues. No genre, profession or outfit tags. */
export function parseFullPortraitManifest(raw: unknown): FullPortraitManifest | null {
  if (!isObject(raw) || raw.version !== 2 ||
      typeof raw.packVersion !== "string" || !IDENTIFIER.test(raw.packVersion) ||
      Object.keys(raw).some(key => !["version", "packVersion", "portraits"].includes(key)) ||
      !Array.isArray(raw.portraits) || raw.portraits.length < 1 || raw.portraits.length > 10000) return null;
  const portraits: FullPortrait[] = [];
  const ids = new Set<string>();
  const paths = new Set<string>();
  const hashes = new Set<string>();
  for (const p of raw.portraits) {
    if (!isObject(p) || typeof p.id !== "string" || !IDENTIFIER.test(p.id) ||
        !sexOK(p.sex) || !ageOK(p.age) || typeof p.src !== "string" ||
        !PNG_PATH.test(p.src) || !p.src.includes("/" + p.sex + "/") ||
        !p.src.endsWith("/" + p.id + ".png") ||
        p.width !== 512 || p.height !== 768 ||
        typeof p.sha256 !== "string" || !HASH.test(p.sha256) ||
        Object.keys(p).some(key => !["id", "sex", "age", "src", "width", "height", "sha256"].includes(key)) ||
        ids.has(p.id) || paths.has(p.src) || hashes.has(p.sha256)) return null;
    ids.add(p.id);
    paths.add(p.src);
    hashes.add(p.sha256);
    portraits.push({id:p.id, sex:p.sex, age:p.age, src:p.src,
      width:512, height:768, sha256:p.sha256});
  }
  return {version:2, packVersion:raw.packVersion, portraits};
}

/**
 * Select a least-assigned eligible picture. This is a candidate only: server-side
 * session ownership and first-writer-wins CAS must commit the identity.
 */
export function chooseFullPortrait(
  manifest: FullPortraitManifest,
  sex: PortraitSex,
  age: PortraitAge,
  usageCounts: ReadonlyMap<string, number>,
  pick: number = Math.random()
): FullPortrait | null {
  const candidates = manifest.portraits.filter(p => p.sex === sex && p.age === age);
  if (!candidates.length) return null;
  let min = Infinity;
  for (const p of candidates) {
    const count = usageCounts.get(p.id) ?? 0;
    if (!Number.isSafeInteger(count) || count < 0) return null;
    min = Math.min(min, count);
  }
  const least = candidates.filter(p => (usageCounts.get(p.id) ?? 0) === min);
  const index = Number.isFinite(pick) && pick >= 0 && pick < 1 ?
    Math.floor(pick * least.length) : 0;
  return least[index];
}

export function resolveFullPortrait(
  manifest: FullPortraitManifest,
  profile: FullPortraitProfile
): FullPortrait | null {
  if (profile.version !== 2 || profile.source !== "catalog") return null;
  // Once assigned, reference the stable id; never reroll based on changed order.
  return manifest.portraits.find(p => p.id === profile.portraitId && p.sex === profile.sex) ?? null;
}

/** Runtime validation for API records; an absent image is not an invalid binding. */
export function isFullPortraitProfile(value: unknown): value is FullPortraitProfile {
  return isObject(value) && value.version === 2 && (value.source === "catalog" || value.source === "player-upload") &&
    typeof value.portraitId === "string" && IDENTIFIER.test(value.portraitId) &&
    typeof value.packVersion === "string" && IDENTIFIER.test(value.packVersion) && sexOK(value.sex) &&
    (value.source !== "player-upload" || (HASH.test(value.portraitId) && value.packVersion === "player-upload"));
}

/** Keep speaker visible, deduplicate, preserve plan order and never mutate the scene. */
export function visiblePortraitPlans<T extends {character_id: string}>(plans: T[], speakerId: string | undefined): T[] {
  const distinct = plans.filter((p, i) => plans.findIndex(q => q.character_id === p.character_id) === i);
  const result = distinct.slice(0, 5);
  const speaker = distinct.find(p => p.character_id === speakerId);
  if (speaker && !result.includes(speaker)) result[result.length - 1] = speaker;
  return result;
}

/** Non-saved preview never writes state and uses only explicit world appearance labels. */
export function previewPortrait(manifest: FullPortraitManifest, worldId: string, characterId: string, description: string): FullPortrait | null {
  const sexValues = [...description.matchAll(/(?:^|[；;，,。\s])性别\s*[:：]\s*(男(?:性)?|女(?:性)?)(?=$|[；;，,。\s])/g)].map(m=>m[1].startsWith("男")?"male":"female");
  const sexes = [...new Set(sexValues)];
  const stages = [...new Set([...description.matchAll(/(?:^|[；;，,。\s])(?:外观)?年龄段\s*[:：]\s*(青年|中年|老年|儿童|少年)(?=$|[；;，,。\s])/g)].map(m=>m[1]))];
  const years = [...new Set([...description.matchAll(/(?:^|[；;，,。\s])年龄\s*[:：]\s*(\d{1,3})\s*岁?(?=$|[；;，,。\s])/g)].map(m=>Number(m[1])))];
  if(sexes.length!==1 || stages.some(s=>s==="儿童"||s==="少年") || years.some(value=>value<18))return null;
  if(years.length>1)return null;
  const stageMap:Record<string,PortraitAge>={青年:"young",中年:"middle",老年:"old"};
  const age=stages.length===1?stageMap[stages[0]]:stages.length>1?undefined:years.length===1&&years[0]<=150?(years[0]<40?"young":years[0]<65?"middle":"old"):undefined;
  if(!age)return null;
  const candidates=manifest.portraits.filter(p=>p.sex===sexes[0]&&p.age===age).sort((a,b)=>a.id.localeCompare(b.id));
  let hash=2166136261;
  for(const ch of JSON.stringify([worldId,characterId]))hash=Math.imul(hash^ch.charCodeAt(0),16777619);
  return candidates[(hash>>>0)%candidates.length]??null;
}
