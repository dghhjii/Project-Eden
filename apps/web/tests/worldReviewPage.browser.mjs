import assert from "node:assert/strict";
import test from "node:test";
import { chromium } from "playwright";
import { createServer } from "vite";

test("actual review page: preview, recompile, edit and explicit confirmation", { timeout: 90000 }, async () => {
  const server = await createServer({ logLevel: "error", server: { host: "127.0.0.1", port: 0, strictPort: true } });
  let browser;
  try {
    await server.listen();
    const port = server.httpServer.address().port;
    const { demoWorld } = await server.ssrLoadModule("/src/data/demoWorld.ts");
    const world = { ...demoWorld, id: "review-browser-fixture", title: "审核初版" };
    const draftId = "a".repeat(32);
    const calls = [];
    let current;
    let latestTurn;
    let turnCount = 0;
    function revision(nextWorld, origin) {
      const previous = current;
      const number = (previous?.revision.number ?? 0) + 1;
      const rev = { revision_id: String(number).repeat(32), parent_revision_id: previous?.revision.revision_id ?? null,
        number, origin, world_sha256: "b".repeat(64), source_sha256: "c".repeat(64), input_sha256: "d".repeat(64), source_name: "" };
      current = { draft_id: draftId, status: "pending_review", world: nextWorld, revision: rev,
        history: [...(previous?.history ?? []), rev], candidates: { extraction: null, entity_groups: null, provenance_bindings: [],
          previous_model_candidates_invalidated: origin === "manual_edit",
          unreviewed_links: origin === "manual_edit" ? null : { items: [{ owner_kind: "character", owner_id: "fixture", owner_name: "测试人物", field: "relationships", value: "未确认的友谊", status: "unresolved" }], omitted_count: 0 },
          review_candidates: { report_status: "not_reported", input_coverage: "no_source", input_gap: "no_source", conflicts: [], unknowns: [] } } };
      return current;
    }
    browser = await chromium.launch({ headless: true, args: ["--no-sandbox"] });
    const page = await browser.newPage();
    await page.route("**/api/**", async route => {
      const req = route.request();
      const path = new URL(req.url()).pathname;
      const method = req.method();
      const body = method === "POST" ? req.postDataJSON() : null;
      calls.push({ path, method, body });
      if (method === "GET" && path === "/api/sessions") return route.fulfill({ json: { sessions: latestTurn ? [{
        session_id: "review-browser-session", world_id: world.id, title: "结局交互存档",
        world_title: current.world.title, turn_count: turnCount, created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
      }] : [] } });
      if (method === "GET" && path === "/api/sessions/review-browser-session") {
        return route.fulfill({ json: { session_id: "review-browser-session", world_id: world.id,
          title: "结局交互存档", world: current.world, current_turn: latestTurn,
          turn_count: turnCount, history: ["观察", "等待"], world_state: null,
          created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" } });
      }
      if (method === "POST" && path === "/api/worlds/review/compile") {
        return route.fulfill({ json: revision({ ...world, title: current ? "重新构筑版" : "审核初版" }, current ? "recompile" : "compile") });
      }
      if (method === "POST" && path === "/api/worlds/review/" + draftId + "/edit") {
        return route.fulfill({ json: revision(body.world, "manual_edit") });
      }
      if (method === "POST" && path === "/api/worlds/review/" + draftId + "/confirm") {
        // Inject a failure on the first explicit click. No implicit retry/save.
        const count = calls.filter(call => call.path.endsWith("/confirm")).length;
        if (count === 1) return route.fulfill({ status: 500, json: { detail: "测试事务回滚，未保存" } });
        const w = current.world;
        return route.fulfill({ json: { session_id: "review-browser-session", world: w,
          opening_turn: { chapter: "测试序章", narration: w.opening_narration, speaker_name: w.protagonist_name,
            speaker_role: w.protagonist_role, dialogue: w.opening_line, choices: w.choices },
          world_state: null, source_index: null, review: { status: "user_confirmed", draft_id: draftId,
            confirmed_revision_id: current.revision.revision_id, history: current.history } } });
      }
      if (method === "POST" && path === "/api/sessions/review-browser-session/turns") {
        const count = calls.filter(c => c.path.endsWith("/turns")).length;
        if (count === 1) return route.fulfill({ status: 503, json: { detail: "测试暂时失败" } });
        turnCount = count - 1;
        latestTurn = { chapter: "测试回合", narration: "测试叙述", speaker_name: world.protagonist_name,
          speaker_role: world.protagonist_role, dialogue: "继续",
          choices: [{ id: "continue", label: "继续探索", intent: "neutral" }],
          story_result: count === 2
            ? { rule_id: "branch", title: "放弃旧路线", scope: "branch", outcome: "abandoned", resolved_turn: 1 }
            : { rule_id: "ending", title: "共同结局", scope: "global", outcome: "completed", resolved_turn: 2 },
        };
        return route.fulfill({ json: { session_id: "review-browser-session", turn_index: turnCount,
          turn: latestTurn, world_state: null } });
      }
      return route.fulfill({ status: 500, json: { detail: "unexpected fixture request" } });
    });
    const writes = () => calls.filter(call => call.method === "POST");
    await page.goto("http://127.0.0.1:" + port);
    await page.locator(".nav-cta").click();
    await page.getByRole("textbox").first().fill("测试世界设定");
    await page.getByRole("button", { name: /构筑世界档案/ }).click();
    await page.getByRole("heading", { name: "待审核 · 第 1 版" }).waitFor();
    assert.equal(writes().length, 1);
    await page.getByText("未确认的成员与关系建议", { exact: true }).waitFor();
    await page.getByText(/测试人物.*未确认的友谊/).waitFor();
    await page.getByRole("button", { name: "返回修改设定" }).click();
    await page.getByRole("textbox").first().fill("修订后的世界设定");
    await page.getByRole("button", { name: /构筑世界档案/ }).click();
    await page.getByRole("heading", { name: "待审核 · 第 2 版" }).waitFor();
    assert.equal(writes().length, 2);
    assert.equal(writes()[1].body.draft_id, draftId);
    assert.equal(writes()[1].body.expected_revision_id, "1".repeat(32));
    await page.getByRole("button", { name: "手动修订世界 JSON" }).click();
    assert.equal(await page.getByRole("button", { name: /确认第 2 版并创建新存档/ }).isDisabled(), true);
    const editor = page.getByRole("textbox", { name: "世界 JSON 修订" });
    const edited = JSON.parse(await editor.inputValue());
    edited.title = "人工审核修订版";
    await editor.fill(JSON.stringify(edited));
    await page.getByRole("button", { name: "生成修订版（不保存）" }).click();
    await page.getByRole("heading", { name: "待审核 · 第 3 版" }).waitFor();
    assert.equal(writes().length, 3);
    assert.equal(writes()[2].body.expected_revision_id, "2".repeat(32));
    assert.equal(writes()[2].body.world.title, "人工审核修订版");
    await page.getByText("手动修改后旧模型候选已失效；来源摘录重新进行字面核验。").waitFor();
    assert.equal(await page.getByText("未确认的成员与关系建议", { exact: true }).count(), 0);
    const confirm = page.getByRole("button", { name: /确认第 3 版并创建新存档/ });
    await confirm.click();
    await page.getByRole("alert").filter({ hasText: "测试事务回滚，未保存" }).waitFor();
    assert.equal(writes().length, 4);
    assert.equal(await page.locator(".game-page").count(), 0);
    await confirm.click();
    await page.locator(".game-page").waitFor();
    await page.getByText("本机自动存档已开启", { exact: true }).waitFor();
    assert.deepEqual(writes().map(c => c.path), [
      "/api/worlds/review/compile", "/api/worlds/review/compile",
      "/api/worlds/review/" + draftId + "/edit",
      "/api/worlds/review/" + draftId + "/confirm",
      "/api/worlds/review/" + draftId + "/confirm"
    ]);
    for (const call of writes().slice(3)) assert.deepEqual(call.body, { expected_revision_id: "3".repeat(32), confirmed: true });
    const result = page.getByRole("status", { name: "剧情结果" });
    assert.equal(await result.count(), 0);
    const preference = page.getByRole("checkbox", { name: /本回合不新增导演机会/ });
    assert.equal(await preference.isChecked(), false);
    await preference.check();
    const action = page.getByRole("textbox", { name: "输入自己的行动" });
    await action.fill("观察");
    const submit = page.getByRole("button", { name: "提交行动" });
    await submit.click();
    await page.getByRole("alert").filter({ hasText: "测试暂时失败" }).waitFor();
    assert.equal(await preference.isChecked(), true);
    assert.equal(await preference.isDisabled(), true);
    await submit.click();
    await page.getByText("测试叙述", { exact: true }).waitFor();
    await result.getByText("分支结果 · 放弃", { exact: true }).waitFor();
    await result.getByText("放弃旧路线", { exact: true }).waitFor();
    assert.equal(await result.getByText(/全局结局/).count(), 0);
    await preference.waitFor();
    assert.equal(await preference.isChecked(), false);
    await action.fill("等待");
    await Promise.all([page.waitForResponse(response => response.url().endsWith("/turns") && response.status() === 200), submit.click()]);
    const turns = writes().filter(c => c.path.endsWith("/turns"));
    assert.equal(turns.length, 3);
    assert.equal(turns[0].body.director_preference, "no_intervention");
    assert.deepEqual(turns[0].body, turns[1].body);
    assert.equal(turns[2].body.player_action, "等待");
    assert.equal("director_preference" in turns[2].body, false);
    assert.notEqual(turns[2].body.request_id, turns[0].body.request_id);
    await result.getByText("全局结局 · 完成", { exact: true }).waitFor();
    await result.getByText("共同结局", { exact: true }).waitFor();
    assert.equal(await result.getByText("放弃旧路线", { exact: true }).count(), 0);
    // Reload through the actual saved-session entry, not a detached component.
    await page.reload();
    await page.getByRole("button", { name: "继续故事" }).click();
    await result.getByText("全局结局 · 完成", { exact: true }).waitFor();
    await result.getByText("共同结局", { exact: true }).waitFor();
    await page.getByRole("button", { name: /继续探索/ }).click();
    await result.getByText("共同结局", { exact: true }).waitFor();
    assert.equal(writes().filter(c => c.path.endsWith("/turns")).at(-1).body.player_action, "继续探索");
  } finally {
    await browser?.close();
    await server.close();
  }
});
