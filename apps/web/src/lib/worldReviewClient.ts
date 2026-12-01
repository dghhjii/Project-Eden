import type { ReviewDraft, ReviewedSessionResult, WorldDefinition } from "../types";

export function createReviewClient(
  apiUrl: (path: string) => string,
  useLocalApi: boolean,
  localDraft: (prompt: string, sourceText: string, sourceName: string) => WorldDefinition,
  fetcher: typeof fetch = fetch
) {
  async function reviewRequest<T>(path: string, body: unknown): Promise<T> {
    const response = await fetcher(apiUrl(path), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      throw new Error(typeof error?.detail === "string" ? error.detail : "审核请求失败，请检查输入或重新构筑。");
    }
    return await response.json() as T;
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

  function confirmReviewWorld(prior: ReviewDraft): Promise<ReviewedSessionResult> {
    return reviewRequest("/api/worlds/review/" + prior.draft_id + "/confirm",
                         { expected_revision_id: prior.revision.revision_id, confirmed: true });
  }

  function discardReviewWorld(prior: ReviewDraft): Promise<{ discarded: boolean }> {
    return reviewRequest("/api/worlds/review/" + prior.draft_id + "/discard",
                         { expected_revision_id: prior.revision.revision_id });
  }


  return { compileReviewWorld, editReviewWorld, confirmReviewWorld, discardReviewWorld };
}
