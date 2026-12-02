export type DirectorPreference = "no_intervention";

export interface PendingSavedTurn {
  sessionId: string;
  action: string;
  requestId: string;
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
  directorPreference?: DirectorPreference
): PendingSavedTurn {
  if (pending?.sessionId === sessionId && pending.action === action &&
      pending.directorPreference === directorPreference) {
    return pending;
  }
  return { sessionId, action, requestId: createId(), directorPreference };
}

export class SavedTurnRequestError extends Error {
  readonly code: string;
  readonly reloadRequired: boolean;

  constructor(message: string, code = "", reloadRequired = false) {
    super(message);
    this.name = "SavedTurnRequestError";
    this.code = code;
    this.reloadRequired = reloadRequired;
  }
}

export function savedTurnHttpError(status: number, detail: unknown): SavedTurnRequestError {
  const fallback = "行动未能保存（HTTP " + status + "），请稍后重试。";
  if (typeof detail === "string") return new SavedTurnRequestError(detail);
  if (status === 409 && detail !== null && typeof detail === "object") {
    const value = detail as Record<string, unknown>;
    const code = typeof value.code === "string" ? value.code : "";
    const message = typeof value.message === "string" ? value.message : fallback;
    return new SavedTurnRequestError(
      message, code, code === "request_already_committed" && value.reload_required === true
    );
  }
  return new SavedTurnRequestError(fallback);
}
