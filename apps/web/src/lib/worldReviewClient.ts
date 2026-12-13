import type { ReviewDraft, ReviewedSessionResult, WorldDefinition } from "../types";

export class RequiredGameplayMissingError extends Error {
  constructor(message: string, readonly gaps: string[]) {
    super(message);
  }
}

export function createReviewClient(
  apiUrl: (path: string) => string,
  useLocalApi: boolean,
  localDraft: (prompt: string, sourceText: string, sourceName: string) => WorldDefinition,
  fetcher: typeof fetch = fetch
) {
  async function reviewRequest<T>(path: string, body: unknown, withSavedView = false): Promise<T> {
    const response = await fetcher(apiUrl(path), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      const detail = error?.detail;
      if (response.status === 409 && detail?.code === "required_gameplay_missing"
          && Array.isArray(detail.gaps)) {
        throw new RequiredGameplayMissingError(
          typeof detail.message === "string" ? detail.message : "必需玩法尚未配置。",
          detail.gaps.flatMap((gap: unknown) => {
            if (gap && typeof gap === "object" && "description" in gap
                && typeof gap.description === "string") return [gap.description];
            return [];
          }));
      }
      throw new Error(typeof error?.detail === "string" ? error.detail : "审核请求失败，请检查输入或重新构筑。");
    }
    const payload = await response.json();
    return (withSavedView
      ? { ...payload, view_revision: response.headers?.get("X-Eden-View-Revision") ?? null }
      : payload) as T;
  }

  async function compileReviewWorld(
    prompt: string, sourceText: string, sourceName: string, prior: ReviewDraft | null
  ): Promise<{ world: WorldDefinition; review: ReviewDraft | null }> {
    if (!useLocalApi) {
      return { world: localDraft(prompt, sourceText, sourceName), review: null };
    }
    try {
      const review = await reviewRequest<ReviewDraft>("/api/worlds/review/compile", {
        prompt, source_text: sourceText, source_name: sourceName,
        ...(prior ? { draft_id: prior.draft_id, expected_revision_id: prior.revision.revision_id } : {})
      });
      return { world: review.world, review };
    } catch (error) {
      // Only an initial network failure permits an unsaved local preview.
      // A stale revision / HTTP rejection never becomes a legacy save.
      if (!prior && error instanceof TypeError) {
        return { world: localDraft(prompt, sourceText, sourceName), review: null };
      }
      throw error;
    }
  }

  function editReviewWorld(prior: ReviewDraft, world: WorldDefinition): Promise<ReviewDraft> {
    return reviewRequest("/api/worlds/review/" + prior.draft_id + "/edit",
                         { expected_revision_id: prior.revision.revision_id, world });
  }

  function confirmReviewWorld(prior: ReviewDraft, acceptMissingRequired = false): Promise<ReviewedSessionResult> {
    return reviewRequest("/api/worlds/review/" + prior.draft_id + "/confirm",
                         { expected_revision_id: prior.revision.revision_id, confirmed: true,
                           ...(acceptMissingRequired ? { accept_missing_required: true } : {}) }, true);
  }

  function discardReviewWorld(prior: ReviewDraft): Promise<{ discarded: boolean }> {
    return reviewRequest("/api/worlds/review/" + prior.draft_id + "/discard",
                         { expected_revision_id: prior.revision.revision_id });
  }


  return { compileReviewWorld, editReviewWorld, confirmReviewWorld, discardReviewWorld };
}
