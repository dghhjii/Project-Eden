import type { BudgetSettings, BudgetSettingsInput, JevSettings, JevSettingsInput, JevTestResult, ProviderSettings, ProviderSettingsInput, ProviderTestResult, SessionCreateResult, SessionDetail, SessionSummary, SessionTurnResult, StoryTurn, WorldDefinition, WorldState } from "../types";
import { advanceLocally, createOpeningTurn } from "./localRuntime";
import { withSavedTurnDeadline, savedTurnHttpError, playerIntentBody, parseActionOptions, parseRecipeTurnMetadata, parseActionFeedback, isNonCommittedTurn, assertStructuredTurnIdentity, type RecipeTurnMetadata, type DirectorPreference, type DirectorStyle, type StructuredActionSelection, type ActionOptionsResponse } from "./sessionTurnRequest";
import { createReviewClient } from "./worldReviewClient";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
const USE_LOCAL_API = import.meta.env.VITE_USE_LOCAL_API !== "false";
const apiUrl = (path: string) => API_BASE + path;

export async function compileWorld(
  prompt: string,
  sourceText: string,
  sourceName: string
): Promise<WorldDefinition> {
  if (USE_LOCAL_API) {
    try {
      const response = await fetch(apiUrl("/api/worlds/compile"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt: prompt, source_text: sourceText, source_name: sourceName })
      });
      if (!response.ok) throw new Error("World compiler returned HTTP " + response.status);
      const payload = await response.json();
      return payload.world as WorldDefinition;
    } catch (error) {
      console.warn("Local API unavailable; using local draft.", error);
    }
  }
  return compileWorldLocally(prompt, sourceText, sourceName);
}

export const { compileReviewWorld, editReviewWorld, confirmReviewWorld, discardReviewWorld } =
  createReviewClient(apiUrl, USE_LOCAL_API, compileWorldLocally);

// Null authoritative snapshot means the backend must initialize its own state.
export async function requestNextTurn(
  world: WorldDefinition,
  history: string[],
  playerAction: string,
  state: WorldState | null = null,
  allowOffline = true,
  onServerContact?: () => void,
  directorStyle: DirectorStyle = "balanced"
): Promise<{ turn: StoryTurn; world_state: WorldState | null } & Partial<RecipeTurnMetadata>> {
  if (USE_LOCAL_API) {
    let response: Response | undefined;
    // Only an actual transport failure permits an initial offline preview.
    // An authoritative rejection or malformed response must never manufacture
    // a successful local turn, even when the option pool was empty.
    const body = JSON.stringify({ world, history: history.slice(-6), player_action: playerAction, world_state: state ?? undefined, director_style: directorStyle });
    try {
      response = await fetch(apiUrl("/api/game/turn"), {
        method: "POST", headers: { "Content-Type": "application/json" }, body
      });
    } catch (error) {
      if (!allowOffline || state || playerAction.trim().startsWith("机制 ") || !(error instanceof TypeError)) throw error;
      console.warn("Local API unavailable; using local turn.", error);
    }
    if (response) {
      onServerContact?.();
      return readAuthoritativeTurn(response);
    }
  }
  if (playerAction.trim().startsWith("机制 ")) throw new Error("机制必须由本机 API 验证，离线不会执行。");
  return { turn: advanceLocally(world, playerAction, history.length + 1), world_state: null };
}

export async function requestActionOptions(world: WorldDefinition, state: WorldState | null, sessionId: string | null, signal?: AbortSignal, onServerContact?: () => void, catalogue?:{page:number;query:string}): Promise<ActionOptionsResponse & {next_page?:number|null}> {
  if (!USE_LOCAL_API) return { revision: state?.turn_index ?? 0, options: [], cohort_promotions: [] };
  const response = await fetch(apiUrl((sessionId ? "/api/sessions/" + encodeURIComponent(sessionId) + "/action-options" : "/api/game/action-options")+(catalogue?"?page="+catalogue.page+"&q="+encodeURIComponent(catalogue.query):"")),
    sessionId ? { signal } : { signal, method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ world, world_state: state ?? undefined }) });
  if (!signal?.aborted) onServerContact?.();
  if (!response.ok) throw savedTurnHttpError(response.status, (await response.json().catch(() => ({})))?.detail);
  const raw=await response.json();
  const parsed=parseActionOptions(raw);
  if(raw.next_page!==undefined&&(!Number.isSafeInteger(raw.next_page)||raw.next_page<1||raw.next_page>8))throw new Error("行动目录页码无效。");
  return {...parsed,next_page:raw.next_page??null};
}

export interface MechanismPresentation {
  name: string | null;
  style: "system" | "narrative" | "persona";
  tone: "neutral" | "warm" | "formal";
  visibility: "private" | "co_present" | "selected";
  recipients: string[];
}
export interface WorldEvolutionMarket {
  id: string;
  name: string;
  resource: string;
  facts: Record<string, number>;
  period: number;
  pending_periods: number;
}

export interface MechanismPanelData {
  world_evolution?: WorldEvolutionMarket[];
  revision: number;
  available: boolean;
  items: { key: string; name: string; details: string; commands: string[]; editable: boolean;
    configuration: Record<string, unknown>; count: number; experience: number; last_reward: string | null;
    level?: number | null; cooldown_remaining_minutes?: number;
    required_task?: { id:string;title:string;progress:number|null;required_progress:number;status:string;rewarded:boolean } | null }[];
  resources?: {id:string;label:string;value:number;unit:string|null}[];
  abilities?: {id:string;name:string;remaining_minutes:number|null}[];
  family: { template_id: string; remaining_minutes: number }[];
  rewinds: {key:string;name:string;anchor_turn:number|null;remaining:number;max_turn_distance:number;
    pending_usage:boolean;commands:("锚定"|"回溯")[]}[];
  disclosure_recipients: { id: string; name: string }[];
}

export interface MechanismDesign {
  revision: number;
  status: "exact" | "approximate" | "unsupported";
  explanation: string;
  differences: string[];
  offer: { command: string; key: string; action: "create" | "edit"; configuration: Record<string, unknown> } | null;
  model: string;
  trial?: { status: "accepted" | "blocked" | "not_tested"; message: string } | null;
  world_state?: WorldState;
  usage?: { pending_calls: number; total_estimated_cost_usd: number };
}

function mechanismPath(sessionId: string | null) {
  return sessionId ? "/api/sessions/" + encodeURIComponent(sessionId) + "/mechanisms" : "/api/game/mechanisms";
}

export async function requestMechanismPanel(world: WorldDefinition, state: WorldState | null, sessionId: string | null, signal?: AbortSignal): Promise<MechanismPanelData> {
  if (!USE_LOCAL_API) throw new Error("机制需要本机 API。");
  const response = await fetch(apiUrl(mechanismPath(sessionId)), sessionId ? {signal} : {
    signal, method: "POST", headers: {"Content-Type":"application/json"},
    body: JSON.stringify({world, world_state: state ?? undefined})
  });
  if (!response.ok) throw savedTurnHttpError(response.status,(await response.json().catch(()=>({})))?.detail);
  const data = await response.json() as MechanismPanelData;
  if (!Number.isSafeInteger(data.revision) || data.revision < 0 || typeof data.available !== "boolean" ||
      !Array.isArray(data.items) || data.items.length > 16 || !Array.isArray(data.family) ||
      !Array.isArray(data.rewinds) || data.rewinds.length>4 ||
      data.rewinds.some(item=>!/^[A-Za-z0-9_-]{1,64}$/.test(item.key) || typeof item.name!=="string" ||
        (item.anchor_turn!==null && (!Number.isSafeInteger(item.anchor_turn) || item.anchor_turn<0 || item.anchor_turn>data.revision)) ||
        !Number.isSafeInteger(item.remaining) || item.remaining<0 || item.remaining>8 ||
        !Number.isSafeInteger(item.max_turn_distance) || item.max_turn_distance<1 || item.max_turn_distance>128 ||
        typeof item.pending_usage!=="boolean" || !Array.isArray(item.commands) ||
        item.commands.some(command=>!["锚定","回溯"].includes(command))) ||
      (data.world_evolution !== undefined && (!Array.isArray(data.world_evolution) || data.world_evolution.length>32 ||
        data.world_evolution.some(row=>!row || typeof row.id!=="string" || typeof row.name!=="string" ||
          typeof row.resource!=="string" || !Number.isSafeInteger(row.period) || row.period<0 ||
          !Number.isSafeInteger(row.pending_periods) || row.pending_periods<0 ||
          !row.facts || typeof row.facts!=="object" || Array.isArray(row.facts) ||
          Object.keys(row.facts).length>32 || Object.values(row.facts).some(v=>!Number.isSafeInteger(v)||v<0)))) ||
      !Array.isArray(data.disclosure_recipients) || data.disclosure_recipients.some(item=>typeof item.id!=="string" || typeof item.name!=="string") ||
      data.items.some(item => !/^[A-Za-z0-9_-]{1,64}$/.test(item.key) || typeof item.details !== "string" ||
        !Array.isArray(item.commands) || item.commands.some(command => !["使用","暂停","恢复","删除","领取"].includes(command)))) {
    throw new Error("本机 API 返回的机制面板无效。");
  }
  return data;
}

export async function requestMechanismDesign(world: WorldDefinition, state: WorldState | null, sessionId: string | null,
  action: "create" | "edit", key: string, text: string, presentation?: MechanismPresentation): Promise<MechanismDesign> {
  if (!USE_LOCAL_API) throw new Error("机制配置需要本机 API。");
  const body={action,key,text,presentation,request_id:globalThis.crypto?.randomUUID?.() ?? ("mechanism-"+Date.now()+"-"+Math.random().toString(36).slice(2)),
    ...(!sessionId ? {world,world_state:state ?? undefined} : {})};
  const response=await fetch(apiUrl(mechanismPath(sessionId)+"/design"),{
    method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)
  });
  if (!response.ok) throw savedTurnHttpError(response.status,(await response.json().catch(()=>({})))?.detail);
  const result=await response.json() as MechanismDesign;
  if (!Number.isSafeInteger(result.revision) || !["exact","approximate","unsupported"].includes(result.status) ||
      typeof result.explanation !== "string" || !Array.isArray(result.differences) ||
      (result.status === "unsupported") !== (result.offer === null) ||
      (result.offer !== null && (!/^机制 确认 [a-f0-9]{64}$/.test(result.offer.command) ||
         result.offer.key !== key || result.offer.action !== action)) ||
      (!sessionId && result.world_state?.turn_index !== result.revision)) {
    throw new Error("机制配置预览响应无效。");
  }
  return result;
}

export async function requestEphemeralStructuredTurn(world: WorldDefinition, state: WorldState | null, history: string[], selection: StructuredActionSelection, directorStyle: DirectorStyle = "balanced"): Promise<{ turn: StoryTurn; world_state: WorldState } & RecipeTurnMetadata> {
  if (!USE_LOCAL_API) throw new Error("可信行动需要本机 API。");
  const response = await fetch(apiUrl("/api/game/turn"), {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ world, world_state: state ?? undefined, history: history.slice(-6), director_style: directorStyle, ...playerIntentBody("", selection) })
  });
  const result = await readAuthoritativeTurn(response);
  assertStructuredTurnIdentity(result, selection, undefined, isNonCommittedTurn(result));
  return result;
}

async function readAuthoritativeTurn(response: Response): Promise<{ turn: StoryTurn; world_state: WorldState } & RecipeTurnMetadata> {
  if (!response.ok) throw savedTurnHttpError(response.status, (await response.json().catch(() => ({})))?.detail);
  return validateAuthoritativeTurn(await response.json());
}

function validateAuthoritativeTurn(payload: any): { turn: StoryTurn; world_state: WorldState } & RecipeTurnMetadata {
  if (!payload?.turn || typeof payload.turn.narration !== "string" ||
      !Array.isArray(payload.turn.choices) || !payload.world_state ||
      !Number.isInteger(payload.world_state.turn_index) || payload.world_state.turn_index < 0 ||
      !Number.isInteger(payload.world_state.schema_version)) {
    throw new Error("本机 API 返回的回合状态不完整，本回合未应用。");
  }
  const actionFeedback=parseActionFeedback(payload);
  return { turn: payload.turn, world_state: payload.world_state, ...parseRecipeTurnMetadata(payload, payload.world_state.turn_index),
    ...(actionFeedback ? {actionFeedback} : {}) };
}

export function openingTurn(world: WorldDefinition): StoryTurn {
  return createOpeningTurn(world);
}

export function createLocalInitialWorldState(
  world: WorldDefinition,
  opening: StoryTurn
): WorldState {
  const location = world.world_bible.locations[0];
  const speaker = world.world_bible.characters.find(
    (character) => character.name === opening.speaker_name
  );
  const eventId = "opening-scene";
  return {
    schema_version: 11,
    turn_index: 0,
    world_time: "故事开始",
    current_location_id: location?.id || null,
    explored_location_ids: location ? [location.id] : [],
    events: [{
      id: eventId,
      turn_index: 0,
      summary: (opening.narration + " " + opening.speaker_name + "：" + opening.dialogue).slice(0, 500),
      location_id: location?.id || null,
      participant_character_ids: speaker ? [speaker.id] : [],
      known_by_character_ids: speaker ? [speaker.id] : [],
      importance: 2
    }],
    npc_memories: speaker ? [{
      id: "memory-opening-" + speaker.id,
      character_id: speaker.id,
      content: "我在故事开场与玩家相遇，并记得当时的场景。",
      source_event_id: eventId,
      turn_index: 0,
      importance: 2
    }] : [],
    relationships: [],
    npc_relationships: [],
    model_usage: [],
    inventory: [],
    flags: {}
  };
}

function compileWorldLocally(prompt: string, sourceText: string, sourceName: string): WorldDefinition {
  const heading = sourceText.match(/^#\s+(.+)$/m);
  const firstSentence = prompt.trim().split(/[。.!?\n]/)[0].trim();
  const filenameTitle = sourceName.replace(/\.(txt|md)$/i, "").trim();
  const title = (heading?.[1] || filenameTitle || firstSentence || "未命名世界").slice(0, 28);
  const sourceExcerpt = sourceText.trim().slice(0, 900);
  const premise = prompt.trim() || sourceExcerpt || "一个等待被探索的未知世界。";
  return {
    id: "world-local-draft",
    title: title,
    tagline: "一个由你的想象开启、仍在等待书写的世界。",
    premise: premise.slice(0, 1200),
    setting: sourceExcerpt || premise.slice(0, 500),
    protagonist_name: "莉雅",
    protagonist_role: "这个世界的引路人",
    opening_narration: "世界的边界在你眼前缓缓展开。" + title + "的第一束光，落在一封尚未拆开的信上。",
    opening_line: "你终于来了。我一直在等一个能够改变故事走向的人。",
    choices: [
      { id: "open-letter", label: "拆开那封等待已久的信", intent: "investigate" },
      { id: "look-around", label: "先观察这个世界的环境", intent: "observe" },
      { id: "talk-guide", label: "询问引路人关于这个世界的秘密", intent: "ask" }
    ],
    world_bible: {
      genre: "未明确",
      era: "未明确",
      tone: "待由故事确定",
      central_premise: premise.slice(0, 1200),
      rules: [],
      history: [],
      locations: [{
        id: "starting-location",
        name: "故事起点",
        description: sourceExcerpt || premise.slice(0, 500),
        atmosphere: "待探索",
        key_features: [],
        provenance: {
          source_kind: "inference",
          source_excerpt: "",
          note: "本地回退根据输入摘要生成的临时入口，尚未进行模型解析。"
        }
      }],
      factions: [],
      characters: [{
        id: "protagonist",
        name: "莉雅",
        role: "这个世界的引路人",
        appearance: "外观设定待补充",
        personality: [],
        motivation: "随着故事推进逐步明确",
        secret: "尚未设定",
        knowledge_boundaries: ["仅能使用本人经历、观察或合理获知的信息"],
        relationships: [],
        provenance: {
          source_kind: "creative_addition",
          source_excerpt: "",
          note: "本地回退角色，用于保持演示流程可玩。"
        }
      }],
      conflicts: [],
      story_hooks: [
        { id: "hook-1", title: "探索故事起点", description: "从当前场景寻找第一条线索。", entry_point: "观察周围环境", provenance: { source_kind: "creative_addition", source_excerpt: "", note: "本地演示线索。" } },
        { id: "hook-2", title: "了解引路人", description: "询问引路人对当前世界的了解。", entry_point: "与莉雅交谈", provenance: { source_kind: "creative_addition", source_excerpt: "", note: "本地演示线索。" } }
      ],
      unresolved_questions: ["当前使用本地回退构筑，未进行大模型解析。", "世界规则、历史和势力尚待进一步构筑。"]
    }
  };
}


export async function listSavedSessions(): Promise<SessionSummary[]> {
  if (!USE_LOCAL_API) return [];
  try {
    const response = await fetch(apiUrl("/api/sessions"));
    if (!response.ok) throw new Error("Session list returned HTTP " + response.status);
    const payload = await response.json();
    return Array.isArray(payload.sessions) ? (payload.sessions as SessionSummary[]) : [];
  } catch (error) {
    console.warn("Unable to load local save list.", error);
    return [];
  }
}

export async function createSavedSession(
  world: WorldDefinition,
  opening: StoryTurn,
  sourceText = "",
  sourceName = ""
): Promise<SessionCreateResult | null> {
  if (!USE_LOCAL_API) {
    if (sourceText.trim()) throw new Error("导入小说需要启用本机 API，才能建立本地索引和存档。");
    return null;
  }
  try {
    const response = await fetch(apiUrl("/api/sessions"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        world,
        opening_turn: opening,
        title: world.title,
        source_text: sourceText,
        source_name: sourceName
      })
    });
    if (!response.ok) throw new Error("Session create returned HTTP " + response.status);
    const payload = await response.json();
    return typeof payload.session_id === "string"
      ? { ...payload, view_revision: response.headers.get("X-Eden-View-Revision") } as SessionCreateResult : null;
  } catch (error) {
    console.warn("Unable to create local save; continuing without a persistent session.", error);
    if (sourceText.trim()) throw error;
    return null;
  }
}

export async function loadSavedSession(sessionId: string): Promise<SessionDetail | null> {
  if (!USE_LOCAL_API) return null;
  const response = await fetch(apiUrl("/api/sessions/" + encodeURIComponent(sessionId)));
  if (response.status === 404) return null;
  if (!response.ok) throw new Error("Session load returned HTTP " + response.status);
  return { ...(await response.json()), view_revision: response.headers.get("X-Eden-View-Revision") } as SessionDetail;
}

export async function deleteSavedSession(sessionId: string): Promise<boolean> {
  if (!USE_LOCAL_API) return false;
  const response = await fetch(apiUrl("/api/sessions/" + encodeURIComponent(sessionId)), {
    method: "DELETE"
  });
  if (!response.ok) throw new Error("Session delete returned HTTP " + response.status);
  const payload = await response.json();
  return payload.deleted === true;
}

export async function requestSavedSessionTurn(
  sessionId: string,
  playerAction: string,
  requestId: string,
  directorPreference?: DirectorPreference,
  selection?: StructuredActionSelection,
  directorStyle: DirectorStyle = "balanced",
  expectedViewRevision?: string
): Promise<SessionTurnResult & RecipeTurnMetadata> {
  const payload = await withSavedTurnDeadline(async signal => {
    const response = await fetch(apiUrl("/api/sessions/" + encodeURIComponent(sessionId) + "/turns"), {
      method: "POST", signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...playerIntentBody(playerAction, selection), request_id: requestId,
        director_preference: directorPreference, director_style: directorStyle,
        expected_view_revision: expectedViewRevision })
    });
    if (!response.ok) {
      const failure = await response.json().catch(() => ({}));
      throw savedTurnHttpError(response.status, failure?.detail);
    }
    return { ...(await response.json()), view_revision: response.headers.get("X-Eden-View-Revision") };
  });
  const validated = validateAuthoritativeTurn(payload);
  // Keep the structured response's exact session/revision rejection contract.
  // Validate it before the generic saved-envelope check, so its identity
  // error remains actionable to the existing same-request retry path.
  const automaticReset=payload.turn_index===0 && validated.world_state.turn_index===0
    && Array.isArray(payload.rewind_history) && payload.rewind_history.length===0;
  if (selection && !automaticReset) assertStructuredTurnIdentity(payload, selection, sessionId, isNonCommittedTurn(validated));
  if (payload.session_id !== sessionId || payload.turn_index !== validated.world_state.turn_index) {
    throw new Error("本机 API 返回的存档身份不一致。");
  }
  const rewindCommand=!selection && /^机制 [A-Za-z0-9_-]{1,64} (锚定|回溯)$/.test(playerAction.trim());
  if ((rewindCommand || automaticReset) && (!Array.isArray(payload.rewind_history) ||
      payload.rewind_history.some((value:unknown)=>typeof value!=="string"))) {
    throw new Error("本机 API 未返回完整回档历史，请重新载入存档。");
  }
  return { ...payload, ...validated } as SessionTurnResult & RecipeTurnMetadata;
}


export async function getProviderSettings(): Promise<ProviderSettings> {
  const response = await fetch(apiUrl("/api/settings/provider"));
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "读取本机模型设置失败。");
  }
  return (await response.json()) as ProviderSettings;
}

export async function saveProviderSettings(
  settings: ProviderSettingsInput
): Promise<ProviderSettings> {
  const response = await fetch(apiUrl("/api/settings/provider"), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(settings)
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "保存本机模型设置失败。");
  }
  return (await response.json()) as ProviderSettings;
}

export async function testProviderConnection(): Promise<ProviderTestResult> {
  const response = await fetch(apiUrl("/api/settings/provider/test"), {
    method: "POST"
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "模型连接测试失败。");
  }
  return (await response.json()) as ProviderTestResult;
}


export async function getJevSettings(): Promise<JevSettings> {
  const response = await fetch(apiUrl("/api/settings/jev"));
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "读取 JEV 设置失败。");
  }
  return (await response.json()) as JevSettings;
}

export async function saveJevSettings(settings: JevSettingsInput): Promise<JevSettings> {
  const response = await fetch(apiUrl("/api/settings/jev"), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(settings)
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "保存 JEV 设置失败。");
  }
  return (await response.json()) as JevSettings;
}

export async function testJevConnection(): Promise<JevTestResult> {
  const response = await fetch(apiUrl("/api/settings/jev/test"), {
    method: "POST"
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "JEV 连接测试失败。");
  }
  return (await response.json()) as JevTestResult;
}


export async function getBudgetSettings(): Promise<BudgetSettings> {
  const response = await fetch(apiUrl("/api/settings/budget"));
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "读取模型预算设置失败。");
  }
  return (await response.json()) as BudgetSettings;
}

export async function saveBudgetSettings(settings: BudgetSettingsInput): Promise<BudgetSettings> {
  const response = await fetch(apiUrl("/api/settings/budget"), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(settings)
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "保存模型预算设置失败。");
  }
  return (await response.json()) as BudgetSettings;
}


export async function downloadDatabaseBackup(): Promise<void> {
  const response = await fetch(apiUrl("/api/system/backup"));
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "下载本机存档备份失败。");
  }

  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") || "";
  const filename = disposition.match(/filename="?([^";]+)"?/i)?.[1] || "project-eden-backup.sqlite3";
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

export async function restoreDatabaseBackup(file: File): Promise<number> {
  if (file.size > 100 * 1024 * 1024) {
    throw new Error("备份文件超过 100 MB 限制。");
  }

  const response = await fetch(apiUrl("/api/system/restore"), {
    method: "POST",
    headers: { "Content-Type": "application/vnd.sqlite3" },
    body: file
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "恢复本机存档失败。");
  }

  const payload = await response.json();
  if (payload.restored !== true || !Number.isInteger(payload.session_count)) {
    throw new Error("恢复结果无法确认，请重新检查本机存档。");
  }
  return payload.session_count as number;
}

/** V2 appearance is presentation-only and scoped to the selected session. */
export interface SavedAppearanceRecord {
  generation: number;
  profile: import("./fullPortraitLibrary").FullPortraitProfile | null;
  sex: import("./fullPortraitLibrary").PortraitSex | null;
}
export type FullAppearanceRecord = SavedAppearanceRecord;
function appearanceUrl(sessionId: string, characterId: string): string {
  return apiUrl("/api/sessions/" + encodeURIComponent(sessionId) + "/appearances/" + encodeURIComponent(characterId));
}
export function playerPortraitImageUrl(sessionId: string, characterId: string, portraitId: string): string {
  return appearanceUrl(sessionId, characterId) + "/image/" + encodeURIComponent(portraitId);
}
async function readAppearanceResponse(response: Response): Promise<SavedAppearanceRecord> {
  if (!response.ok) throw new Error(response.status === 409 ? "外貌冲突、图片无效或图库不可用，请重新读取。" : "无法读取或保存外貌。");
  const value = await response.json();
  if (!Number.isSafeInteger(value.generation) || value.generation < 0 || !("profile" in value)) throw new Error("外貌记录无效。");
  return value;
}
export async function readSavedAppearance(sessionId: string, characterId: string): Promise<SavedAppearanceRecord> {
  return readAppearanceResponse(await fetch(appearanceUrl(sessionId, characterId), {cache:"no-store"}));
}
export async function savePlayerAppearance(sessionId: string, characterId: string, previous: SavedAppearanceRecord,
    selection: {portrait_id:string} | {image_base64:string;sex:import("./fullPortraitLibrary").PortraitSex}): Promise<SavedAppearanceRecord> {
  return readAppearanceResponse(await fetch(appearanceUrl(sessionId, characterId), {
    method:"PATCH", headers:{"Content-Type":"application/json"},
    body:JSON.stringify({generation:previous.generation,expected_profile:previous.profile,...selection}),
  }));
}
export async function loadOrInitializeFullAppearance(sessionId: string, characterId: string): Promise<FullAppearanceRecord | null> {
  const current = await readSavedAppearance(sessionId, characterId);
  if (current.profile) return current;
  return readAppearanceResponse(await fetch(appearanceUrl(sessionId, characterId)+"/full",{
    method:"PUT", headers:{"Content-Type":"application/json"},body:JSON.stringify({generation:current.generation}),
  }));
}

export interface UiInformationGroup { id:string; title:string; rows:{label:string;value:string}[]; }
export interface UiInformationResponse { revision:number; all_information:boolean; organizations:UiInformationGroup[]; economy:UiInformationGroup[]; rights:UiInformationGroup[]; assets:UiInformationGroup[]; player:UiInformationGroup[]; evolution:UiInformationGroup[]; characters:UiInformationGroup[]; processes:UiInformationGroup[]; settlements:UiInformationGroup[]; projects:UiInformationGroup[]; political_network:UiPoliticalNetwork; market_history:UiMarketHistory[]; technology_graph:UiTechnologyGraph; }
export async function requestUiInformation(world:WorldDefinition,state:WorldState|null,sessionId:string|null,all:boolean,signal:AbortSignal,evolution=false,characters=false,processes=false,settlements=false,institutions=false):Promise<UiInformationResponse>{
  if(!USE_LOCAL_API)throw new Error("本机服务未启用。");
  const path=(sessionId?"/api/sessions/"+encodeURIComponent(sessionId)+"/ui-information":"/api/game/ui-information")+"?all_information="+String(all)+"&evolution="+String(evolution)+"&characters="+String(characters)+"&processes="+String(processes)+"&settlements="+String(settlements)+"&institutions="+String(institutions);
  const response=await fetch(apiUrl(path),sessionId?{signal}:{signal,method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({world,world_state:state??undefined})});
  if(!response.ok)throw new Error("无法读取当前制度信息。");
  const data=await response.json() as UiInformationResponse;
  if(data.all_information!==all||!Number.isSafeInteger(data.revision)||![data.organizations,data.economy,data.rights,data.assets,data.player,data.evolution,data.characters,data.processes,data.settlements,data.projects,data.political_network?.nodes,data.political_network?.edges,data.market_history,data.technology_graph?.nodes,data.technology_graph?.edges].every(Array.isArray))throw new Error("信息投影格式无效。");
  return data;
}


export interface UiActionCommand {group:string;label:string;command:string;minutes:number}
export interface UiMapLocation {id:string;name:string;level:string|null;parent:string|null;connections:string[];current:boolean;explored:boolean;description:string;move:string|null;minutes:number|null;reason:string|null}
export interface UiOrganizationForm {organization:string;name:string;kinds:string[];members:{id:string;name:string}[];can_split:boolean}
export interface UiOpportunity {id:string;title:string;name:string;location:string;status:string;deadline_minute:number;remaining_minutes:number;reward:string;condition:string;claim:{id:string;label:string}|null;decline:{id:string;label:string}|null;claimant:string|null}
export interface UiInstitutionTarget {id:string;name:string}
export interface UiRightsTerm {id:string;pool:string;name:string;term:string;operation:string;source:string|null;recipient:string|null;target:string|null;principal:string|null;units:number;cash:number;own_changes:{attribute:string;delta:number}[];known_signatures:string[];required_count:number;deadline_minute:number|null;approval:string;quote_period:number|null;withdraw:boolean;command:string}
export interface UiMarketHistory {id:string;name:string;resource:string;period:number|null;points:{id:string;turn:number;time:string;price:number;bought:number;sold:number;unmet:number;household_shortfall:number;phase:string|null;employment_percent:number|null}[];comparisons:{metric:string;before:number;after:number}[];flows:{id:string;name:string;goods:number;cash:number}[]}
export interface UiTechnologyGraph {nodes:{id:string;name:string;market:string;mastered:boolean;materials:number;required:number;bonus_bp:number;sponsor:string|null;rights_pool:string|null;access:string}[];edges:{source:string;target:string;kind:string;label:string;status:string}[]}
export interface UiPoliticalNetwork {nodes:{id:string;name:string;kind:string}[];edges:{source:string;target:string;kind:string;label:string}[]}
export interface UiActionCatalogue {revision:number;all_information:boolean;actions:UiActionCommand[];locations:UiMapLocation[];forms:UiOrganizationForm[];opportunities:UiOpportunity[];institution_targets:{organizations:UiInstitutionTarget[];pools:UiInstitutionTarget[];people:UiInstitutionTarget[]};terms:UiRightsTerm[]}
export async function requestUiActions(world:WorldDefinition,state:WorldState|null,sessionId:string|null,all:boolean,signal:AbortSignal,opportunities=false,institutions=false,focus="",person=""):Promise<UiActionCatalogue>{
  if(!USE_LOCAL_API)throw new Error("本机服务未启用。");
  const path=(sessionId?"/api/sessions/"+encodeURIComponent(sessionId)+"/ui-actions":"/api/game/ui-actions")+"?all_information="+String(all)+"&opportunities="+String(opportunities)+"&institutions="+String(institutions)+"&focus="+encodeURIComponent(focus)+"&person="+encodeURIComponent(person);
  const response=await fetch(apiUrl(path),sessionId?{signal}:{signal,method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({world,world_state:state??undefined})});
  if(!response.ok)throw new Error("无法读取当前行动菜单。");
  const data=await response.json() as UiActionCatalogue;
  if(data.all_information!==all||!Number.isSafeInteger(data.revision)||![data.actions,data.locations,data.forms,data.opportunities,data.terms,data.institution_targets?.organizations,data.institution_targets?.pools,data.institution_targets?.people].every(Array.isArray))throw new Error("行动菜单格式无效。");
  return data;
}


export interface DialogueHistoryEntry {turn_index:number;action:string;turn:StoryTurn}
export interface DialogueHistoryPage {revision:number;entries:DialogueHistoryEntry[];next_before:number|null}
export async function requestDialogueHistory(sessionId:string,before:number|null,signal:AbortSignal):Promise<DialogueHistoryPage>{
 const path="/api/sessions/"+encodeURIComponent(sessionId)+"/history?limit=30"+(before!==null?"&before="+before:"");
 const res=await fetch(apiUrl(path),{signal});
 if(!res.ok)throw new Error("无法读取已保存的对白历史。");
 const data=await res.json() as DialogueHistoryPage;
 if(!Number.isSafeInteger(data.revision)||!Array.isArray(data.entries))throw new Error("历史记录格式无效。");
 return data;
}
async function slotRequest(path:string,method:"POST"|"PATCH",body:object){
 const res=await fetch(apiUrl(path),{method,headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
 const data=await res.json().catch(()=>({}));
 if(!res.ok)throw new Error(typeof data.detail==="string"?data.detail:"存档操作失败（HTTP "+res.status+"）。");
 return data as {session_id:string;title:string;turn_count?:number};
}
export function renameSavedSession(id:string,title:string){return slotRequest("/api/sessions/"+encodeURIComponent(id)+"/title","PATCH",{title});}
export function snapshotSavedSession(id:string,title:string,revision:number){return slotRequest("/api/sessions/"+encodeURIComponent(id)+"/snapshot","POST",{title,expected_revision:revision});}


export interface LegacyRecoveryPreview {
 revision_id:string; status:"pending_review"; expires_in_seconds:number;
 turn_index:number; action:{action_id:string;attribute:string;amount:number;minutes:number};
 writes_gameplay_state:false;
}
export async function previewLegacyRecovery(id:string):Promise<LegacyRecoveryPreview>{
 const res=await fetch(apiUrl("/api/sessions/"+encodeURIComponent(id)+"/legacy-recovery/preview"),{method:"POST"});
 const data=await res.json().catch(()=>({}));
 if(!res.ok)throw new Error(typeof data.detail==="string"?data.detail:"无法审核此存档。");
 if(data.status!=="pending_review"||!(/^[a-f0-9]{32}$/.test(data.revision_id??""))||
    !Number.isSafeInteger(data.turn_index)||typeof data.action?.action_id!=="string"||
    !Number.isSafeInteger(data.action?.amount)||data.action.amount<1||
    !Number.isSafeInteger(data.action?.minutes)||data.action.minutes<1||data.writes_gameplay_state!==false)
  throw new Error("升级预览结果无效。");
 return data as LegacyRecoveryPreview;
}
export async function confirmLegacyRecovery(id:string,revisionId:string):Promise<void>{
 const res=await fetch(apiUrl("/api/sessions/"+encodeURIComponent(id)+"/legacy-recovery/confirm"),{
  method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({revision_id:revisionId,confirmed:true})});
 const data=await res.json().catch(()=>({}));
 if(!res.ok)throw new Error(typeof data.detail==="string"?data.detail:"确认未完成，请重新读取存档核对。");
 if(data.status!=="confirmed"||data.session_id!==id)throw new Error("升级确认结果未知，请重新读取存档。");
}

export interface UiRoster {revision:number;all_information:boolean;characters:import("../types").CharacterProfile[];locations:import("../types").WorldLocation[]}
export async function requestUiRoster(world:WorldDefinition,state:WorldState|null,sessionId:string|null,all:boolean,signal:AbortSignal):Promise<UiRoster>{
 if(!USE_LOCAL_API)throw new Error("本机服务未启用。");
 const path=(sessionId?"/api/sessions/"+encodeURIComponent(sessionId)+"/ui-roster":"/api/game/ui-roster")+"?all_information="+String(all);
 const res=await fetch(apiUrl(path),sessionId?{signal}:{signal,method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({world,world_state:state??undefined})});
 if(!res.ok)throw new Error("运行时人物目录不可用。");
 const data=await res.json() as UiRoster;
 if(data.all_information!==all||!Number.isSafeInteger(data.revision)||!Array.isArray(data.characters)||!Array.isArray(data.locations))throw new Error("运行时目录无效。");
 return data;
}
