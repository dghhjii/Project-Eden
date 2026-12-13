import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/lib/worldReviewClient.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext }
});
const { createReviewClient, RequiredGameplayMissingError } = await import("data:text/javascript;base64," + Buffer.from(outputText).toString("base64"));
const draft = { draft_id: "draft", revision: { revision_id: "r1" }, world: { id: "w" } };
const revised = { ...draft, revision: { revision_id: "r2" } };
const response = (data, status = 200) => new Response(JSON.stringify(data), { status });

test("required gaps need separate acknowledgement for the exact reviewed revision", async () => {
  const requests = [];
  const client = createReviewClient(path => path, true, () => draft.world, async (_path, init) => {
    requests.push(JSON.parse(init.body));
    if (!requests.at(-1).accept_missing_required) return response({
      detail: { code: "required_gameplay_missing", message: "尚缺玩法", gaps: [{ description: "区域粮食交易" }] }
    }, 409);
    return new Response(JSON.stringify({ session_id: "fixture" }), {
      headers: { "X-Eden-View-Revision": "a".repeat(64) }
    });
  });
  await assert.rejects(client.confirmReviewWorld(revised),
    error => error instanceof RequiredGameplayMissingError && error.gaps[0] === "区域粮食交易");
  const created = await client.confirmReviewWorld(revised, true);
  assert.equal(created.view_revision, "a".repeat(64));
  assert.deepEqual(requests, [
    { expected_revision_id: "r2", confirmed: true },
    { expected_revision_id: "r2", confirmed: true, accept_missing_required: true },
  ]);
});

test("preview and revision do not call create; confirm submits exact revision only", async () => {
  const calls = [];
  const client = createReviewClient(path => path, true, () => { throw Error("unexpected fallback"); },
    async (path, init) => {
      calls.push([path, JSON.parse(init.body)]);
      return response(calls.length === 1 ? draft : calls.length === 2 ? revised : { review: { confirmed_revision_id: "r2" } });
    });
  const first = await client.compileReviewWorld("premise", "source", "name", null);
  assert.deepEqual(first.review, draft);
  const second = await client.editReviewWorld(first.review, { id: "w", title: "changed" });
  assert.deepEqual(second, revised);
  assert.equal(calls.length, 2);
  await client.confirmReviewWorld(second);
  assert.deepEqual(calls, [
    ["/api/worlds/review/compile", { prompt: "premise", source_text: "source", source_name: "name" }],
    ["/api/worlds/review/draft/edit", { expected_revision_id: "r1", world: { id: "w", title: "changed" } }],
    ["/api/worlds/review/draft/confirm", { expected_revision_id: "r2", confirmed: true }]
  ]);
});

test("recompile includes exact parent; stale response cannot become local preview or legacy save", async () => {
  const calls = [];
  const client = createReviewClient(path => path, true, () => { throw Error("unexpected fallback"); },
    async (path, init) => {
      calls.push([path, JSON.parse(init.body)]);
      return response({ detail: "stale" }, 409);
    });
  await assert.rejects(client.compileReviewWorld("changed", "", "", draft), /stale/);
  await assert.rejects(client.confirmReviewWorld(draft), /stale/);
  assert.deepEqual(calls[0][1], { prompt: "changed", source_text: "", source_name: "", draft_id: "draft", expected_revision_id: "r1" });
  assert.equal(calls.length, 2);
  assert.ok(calls.every(([path]) => path.startsWith("/api/worlds/review/")));
});

test("offline preview has no server revision; network failure on existing draft rejects", async () => {
  const local = { id: "offline" };
  const offline = createReviewClient(path => path, false, () => local, async () => { throw Error("no HTTP"); });
  assert.deepEqual(await offline.compileReviewWorld("p", "", "", null), { world: local, review: null });
  const failing = createReviewClient(path => path, true, () => local, async () => { throw new TypeError("network"); });
  assert.deepEqual(await failing.compileReviewWorld("p", "", "", null), { world: local, review: null });
  await assert.rejects(failing.compileReviewWorld("p", "", "", draft), /network/);
  await assert.rejects(failing.confirmReviewWorld(draft), /network/);
});


test("discard sends only the exact draft revision; it never calls saved-session deletion", async () => {
  const calls = [];
  const client = createReviewClient(path => path, true, () => draft.world,
    async (path, init) => { calls.push([path, JSON.parse(init.body)]); return response({ discarded: true }); });
  assert.deepEqual(await client.discardReviewWorld(revised), { discarded: true });
  assert.deepEqual(calls, [["/api/worlds/review/draft/discard", { expected_revision_id: "r2" }]]);
});
