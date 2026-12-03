export type DirectorPreference = "no_intervention";

export interface StructuredActionSelection {
  action_id: string;
  revision: number;
  option_id: string;
}

export interface StructuredActionOption {
  selection: StructuredActionSelection;
  label: string;
  minutes: number;
  target?: { character_id: string; name: string };
  minutes_are_limit?: true;
}

export interface ActionOptionsResponse {
  revision: number;
  options: StructuredActionOption[];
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
  selection?: StructuredActionSelection
): PendingSavedTurn {
  if (pending?.sessionId === sessionId && pending.action === action &&
      pending.directorPreference === directorPreference &&
      pending.selection?.action_id === selection?.action_id &&
      pending.selection?.revision === selection?.revision &&
      pending.selection?.option_id === selection?.option_id) {
    return pending;
  }
  return { sessionId, action, requestId: createId(), directorPreference, selection: selection ? { ...selection } : undefined };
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
