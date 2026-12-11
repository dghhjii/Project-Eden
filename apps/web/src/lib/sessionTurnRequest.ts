export type DirectorPreference = "no_intervention";
export type DirectorStyle = "natural_simulation" | "daily_life" | "balanced" | "epic" | "high_pressure";

export interface StructuredActionSelection {
  action_id: string;
  revision: number;
  option_id: string;
}

export interface StructuredActionOption {
  selection: StructuredActionSelection;
  label: string;
  minutes: number;
  target?: { character_id: string; name: string } | { kind: "faction"; faction_id: string; name: string };
  minutes_are_limit?: true;
}

export interface ActionOptionsResponse {
  revision: number;
  options: StructuredActionOption[];
  cohort_promotions: StructuredActionOption[];
}

// Validate the wire envelope before displaying a trusted option. An invalid
// member invalidates the whole bounded pool; never silently truncate it.
export function parseActionOptions(payload: unknown): ActionOptionsResponse {
  const fail = (): never => { throw new Error("本机 API 返回的可信行动列表无效。"); };
  if (typeof payload !== "object" || payload === null) return fail();
  const value = payload as {
    revision: number;
    options: StructuredActionOption[];
    cohort_promotions?: StructuredActionOption[];
  };
  const cohortPromotions = value.cohort_promotions === undefined ? [] : value.cohort_promotions;
  if (!Number.isSafeInteger(value.revision) || value.revision < 0 ||
      !Array.isArray(value.options) || !Array.isArray(cohortPromotions) ||
      value.options.length + cohortPromotions.length > 18 || cohortPromotions.length > 1) return fail();
  const actions = new Set<string>(), ids = new Set<string>();
  for (const option of [...value.options, ...cohortPromotions]) {
    if (!option || typeof option !== "object" || typeof option.label !== "string" ||
        !option.label.trim() || option.label.length > 100 ||
        !Number.isInteger(option.minutes) || option.minutes < 0 || option.minutes > 720) return fail();
    const selection = option.selection;
    if (!selection || typeof selection.action_id !== "string" ||
        !/^[a-zA-Z0-9_-]{1,64}$/.test(selection.action_id) ||
        selection.revision !== value.revision || typeof selection.option_id !== "string" ||
        !/^[a-f0-9]{64}$/.test(selection.option_id) ||
        actions.has(selection.action_id) || ids.has(selection.option_id)) return fail();
    if (option.target !== undefined) {
      const target = option.target;
      if (!target || typeof target !== "object" || typeof target.name !== "string") return fail();
      if ("character_id" in target) {
        if (typeof target.character_id !== "string" || !target.character_id || "faction_id" in target || "kind" in target) return fail();
      } else if (!("kind" in target) || target.kind !== "faction" ||
          typeof target.faction_id !== "string" || !target.faction_id) return fail();
    }
    if (option.minutes_are_limit !== undefined && option.minutes_are_limit !== true) return fail();
    actions.add(selection.action_id);
    ids.add(selection.option_id);
  }
  return { revision: value.revision, options: value.options, cohort_promotions: cohortPromotions };
}

// A successful HTTP response is not sufficient evidence that the submitted
// structured action advanced this exact session and revision.
export function assertStructuredTurnIdentity(payload: unknown, selection: StructuredActionSelection, sessionId?: string): void {
  const value = payload as { session_id?: string; turn_index?: number; world_state?: { turn_index?: number } } | null;
  const expected = selection.revision + 1;
  if (!value || !Number.isSafeInteger(expected) || value.world_state?.turn_index !== expected ||
      (sessionId !== undefined && (value.session_id !== sessionId || value.turn_index !== expected))) {
    throw new Error("本机 API 返回的回合身份不一致，本回合未应用。");
  }
}

export function playerIntentBody(action: string, selection?: StructuredActionSelection) {
  return selection ? { structured_action: { action_id: selection.action_id, revision: selection.revision, option_id: selection.option_id } } : { player_action: action };
}

export interface PendingSavedTurn {
  sessionId: string;
  action: string;
  requestId: string;
  selection?: StructuredActionSelection;
  directorPreference?: DirectorPreference;
  directorStyle: DirectorStyle;
}

function createRequestId(): string {
  // getRandomValues is available even when randomUUID is unavailable on HTTP.
  return Array.from(
    crypto.getRandomValues(new Uint8Array(16)),
    byte => byte.toString(16).padStart(2, "0")
  ).join("");
}

export function selectPendingSavedTurn(
  pending: PendingSavedTurn | null,
  sessionId: string,
  action: string,
  createId: () => string = createRequestId,
  directorPreference?: DirectorPreference,
  selection?: StructuredActionSelection,
  directorStyle: DirectorStyle = "balanced"
): PendingSavedTurn {
  if (pending?.sessionId === sessionId && pending.action === action &&
      pending.directorPreference === directorPreference &&
      pending.directorStyle === directorStyle &&
      pending.selection?.action_id === selection?.action_id &&
      pending.selection?.revision === selection?.revision &&
      pending.selection?.option_id === selection?.option_id) {
    return pending;
  }
  return { sessionId, action, requestId: createId(), directorPreference, directorStyle,
    selection: selection ? { ...selection } : undefined };
}

export class SavedTurnRequestError extends Error {
  readonly code: string;
  readonly reloadRequired: boolean;
  readonly status: number;

  constructor(message: string, code = "", reloadRequired = false, status = 0) {
    super(message);
    this.name = "SavedTurnRequestError";
    this.code = code;
    this.status = status;
    this.reloadRequired = reloadRequired;
  }
}

export function savedTurnHttpError(status: number, detail: unknown): SavedTurnRequestError {
  const fallback = "行动未能保存（HTTP " + status + "），请稍后重试。";
  if (typeof detail === "string") return new SavedTurnRequestError(detail, "", false, status);
  if (status === 409 && detail !== null && typeof detail === "object") {
    const value = detail as Record<string, unknown>;
    const code = typeof value.code === "string" ? value.code : "";
    const message = typeof value.message === "string" ? value.message : fallback;
    return new SavedTurnRequestError(
      message, code, code === "request_already_committed" && value.reload_required === true, status
    );
  }
  return new SavedTurnRequestError(fallback, "", false, status);
}


// U11 proposals are separate from ordinary F8 options and carry no authority.
// The exact server token is returned unchanged on explicit confirmation.
export interface RecipeOffer {
  recipe_id: string;
  nodes: { node_id: string; label: string; operation: string; minutes: number; repeat: number; time_mode: string }[];
  edges: [string, string][];
  option: StructuredActionOption;
}

export interface RecipeTurnMetadata {
  recipeOffer: RecipeOffer | null;
  recipePreview: boolean;
  recipePendingCalls: number;
  semanticPreview?: boolean;
  semanticOptions?: StructuredActionOption[];
  literaryText?: string;
}

export function parseRecipeTurnMetadata(payload: unknown, revision: number): RecipeTurnMetadata {
  const fail = (): never => { throw new Error("本机 API 返回的组合提议无效。"); };
  if (!payload || typeof payload !== "object" || !Number.isSafeInteger(revision) || revision < 0) return fail();
  const value = payload as Record<string, unknown>;
  const raw = value.recipe_proposal;
  const usage = value.recipe_usage;
  let pending = 0;
  if (usage != null) {
    if (typeof usage !== "object") return fail();
    const calls = (usage as { pending_calls?: number }).pending_calls;
    if (typeof calls !== "number" || !Number.isSafeInteger(calls) || calls < 0) return fail();
    pending = calls;
  }
  const semantic = usage != null && (usage as { semantic_read_only?: unknown }).semantic_read_only;
  if (semantic !== false && semantic !== undefined && semantic !== true) return fail();
  if (semantic === true && raw != null) return fail();
  let semanticOptions: StructuredActionOption[] | undefined;
  if (value.semantic_options != null) {
    if (semantic !== true || raw != null || !Array.isArray(value.semantic_options)) return fail();
    // Normalize only nullable optional fields emitted by Pydantic.
    const options=value.semantic_options.map(item=>{
      if (!item || typeof item!=="object") return fail();
      const normalized={...item};
      if (normalized.target===null) delete normalized.target;
      if (normalized.minutes_are_limit===null) delete normalized.minutes_are_limit;
      return normalized;
    });
    semanticOptions=parseActionOptions({revision,options}).options;
  }
  const literary = typeof value.literary_text === "string" && value.literary_text.length <= 180
    && value.literary_text.trim() && !/[\x00-\x1f]/.test(value.literary_text) ? value.literary_text : undefined;
  if (raw == null) return { recipeOffer: null, recipePreview: usage != null, recipePendingCalls: pending,
    ...(semantic === true ? { semanticPreview: true } : {}),
    ...(semanticOptions !== undefined ? { semanticOptions } : {}),
    ...(usage == null && literary ? { literaryText: literary } : {}) };
  if (typeof raw !== "object") return fail();
  const offer = raw as {
    version: number; recipe_id: string; revision: number; structure_digest: string; dependency_commitment: string;
    nodes: RecipeOffer["nodes"]; edges: RecipeOffer["edges"];
    max_total_minutes: number; selection: StructuredActionSelection;
  };
  const id = (x: unknown): x is string => typeof x === "string" && /^[A-Za-z0-9_-]{1,64}$/.test(x);
  const digest = (x: unknown): x is string => typeof x === "string" && /^[a-f0-9]{64}$/.test(x);
  if (offer.version !== 2 || !id(offer.recipe_id) || offer.revision !== revision ||
      !digest(offer.structure_digest) || !digest(offer.dependency_commitment) ||
      !offer.selection || !id(offer.selection.action_id) || !offer.selection.action_id.startsWith("u11-") ||
      offer.selection.revision !== revision || !digest(offer.selection.option_id) ||
      !Number.isInteger(offer.max_total_minutes) || offer.max_total_minutes < 1 || offer.max_total_minutes > 720 ||
      !Array.isArray(offer.nodes) || offer.nodes.length < 2 || offer.nodes.length > 12 ||
      !Array.isArray(offer.edges) || offer.edges.length > 24) return fail();
  const ids = new Set<string>();
  for (const node of offer.nodes) {
    if (!node || !id(node.node_id) || ids.has(node.node_id) ||
        typeof node.label !== "string" || !node.label.trim() || node.label.length > 100 ||
        !["production", "allocation", "evolution"].includes(node.operation) ||
        !Number.isInteger(node.minutes) || node.minutes < 1 || node.minutes > 720 ||
        !Number.isInteger(node.repeat) || node.repeat < 1 || node.repeat > 16 ||
        !["elapsed", "instant"].includes(node.time_mode)) return fail();
    ids.add(node.node_id);
  }
  for (const edge of offer.edges) {
    if (!Array.isArray(edge) || edge.length !== 2 || !ids.has(edge[0]) || !ids.has(edge[1]) || edge[0] === edge[1]) return fail();
  }
  return {
    recipeOffer: { recipe_id: offer.recipe_id, nodes: offer.nodes, edges: offer.edges,
      option: { label: "确认组合提议", minutes: offer.max_total_minutes, minutes_are_limit: true,
        selection: { ...offer.selection } } },
    recipePreview: usage != null,
    recipePendingCalls: pending,
  };
}
