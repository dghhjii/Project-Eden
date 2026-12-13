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
    const { createLocalInitialWorldState } = await server.ssrLoadModule("/src/lib/worldClient.ts");
    const world = { ...demoWorld, id: "review-browser-fixture", title: "审核初版" };
    const draftId = "a".repeat(32);
    const calls = [];
    let current;
    let latestTurn;
    let latestState;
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
        return route.fulfill({ headers: { "X-Eden-View-Revision": String(turnCount).repeat(64) }, json: { session_id: "review-browser-session", world_id: world.id,
          title: "结局交互存档", world: current.world, current_turn: latestTurn,
          turn_count: turnCount, history: ["观察", "等待"], world_state: latestState,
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
        if (count === 2) return route.fulfill({ status: 409, json: { detail: {
          code: "required_gameplay_missing", message: "测试缺项，尚未保存",
          gaps: [{ description: "区域粮食交易", status: "missing", capability: "market" }]
        } } });
        const w = current.world;
        const opening = { chapter: "测试序章", narration: w.opening_narration, speaker_name: w.protagonist_name,
          speaker_role: w.protagonist_role, dialogue: w.opening_line, choices: w.choices };
        latestState = createLocalInitialWorldState(w, opening);
        return route.fulfill({ headers: { "X-Eden-View-Revision": "0".repeat(64) }, json: { session_id: "review-browser-session", world: w,
          opening_turn: opening, world_state: latestState, source_index: null, review: { status: "user_confirmed", draft_id: draftId,
            confirmed_revision_id: current.revision.revision_id, history: current.history } } });
      }
      if (method === "POST" && path.endsWith("/action-options")) {
        return route.fulfill({ json: { revision: latestState?.turn_index ?? 0, options: [] } });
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
        // A successful saved turn has an authoritative state, not the old
        // null-state narrative-only fixture. Keep its exact turn identity.
        latestState = { ...latestState, turn_index: turnCount, world_time: "测试时间-" + turnCount };
        return route.fulfill({ headers: { "X-Eden-View-Revision": String(turnCount).repeat(64) }, json: { session_id: "review-browser-session", turn_index: turnCount,
          turn: latestTurn, world_state: latestState } });
      }
      return route.fulfill({ status: 500, json: { detail: "unexpected fixture request" } });
    });
    // Action-option queries are POST reads, not save/review mutations.
    const writes = () => calls.filter(call => call.method === "POST" && !call.path.endsWith("/action-options"));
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
    await page.getByText("区域粮食交易", { exact: true }).waitFor();
    assert.equal(await page.locator(".game-page").count(), 0);
    assert.equal(writes().length, 5);
    await page.getByRole("button", { name: /仍开局（接受缺失玩法）/ }).click();
    await page.locator(".game-page").waitFor();
    await page.getByText("本机自动存档已开启", { exact: true }).waitFor();
    assert.deepEqual(writes().map(c => c.path), [
      "/api/worlds/review/compile", "/api/worlds/review/compile",
      "/api/worlds/review/" + draftId + "/edit",
      "/api/worlds/review/" + draftId + "/confirm",
      "/api/worlds/review/" + draftId + "/confirm",
      "/api/worlds/review/" + draftId + "/confirm"
    ]);
    for (const call of writes().slice(3, 5)) assert.deepEqual(call.body, { expected_revision_id: "3".repeat(32), confirmed: true });
    assert.deepEqual(writes()[5].body, { expected_revision_id: "3".repeat(32), confirmed: true, accept_missing_required: true });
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
    assert.equal(turns[0].body.expected_view_revision, "0".repeat(64));
    assert.deepEqual(turns[0].body, turns[1].body);
    assert.equal(turns[2].body.player_action, "等待");
    assert.equal(turns[2].body.expected_view_revision, "1".repeat(64));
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


// Exercise the actual App, not a detached button component. HTTP fixtures are
// deterministic; the backend admission/rollback contract is tested in pytest.
for (const saved of [true, false]) {
  test("F8 trusted action browser flow: " + (saved ? "saved" : "ephemeral"), { timeout: 90000 }, async () => {
    const server = await createServer({ logLevel: "error", server: { host: "127.0.0.1", port: 0, strictPort: true } });
    let browser;
    try {
      await server.listen();
      const { demoWorld: world } = await server.ssrLoadModule("/src/data/demoWorld.ts");
      const { createLocalInitialWorldState, openingTurn } = await server.ssrLoadModule("/src/lib/worldClient.ts");
      const opening = openingTurn(world);
      const initial = { ...createLocalInitialWorldState(world, opening), schema_version: 14 };
      let state = initial, turn = opening, generation = 1, optionQueries = 0, fail = false, conflict = false, malformedPool = false, wrongIdentity = false;
      const submissions = [], queries = [];
      const sid = "f8-browser";
      const counterpart = world.world_bible.characters.find(c => c.name !== world.protagonist_name);
      assert.ok(counterpart);
      const selection = () => ({ action_id: "inspect", revision: state.turn_index, option_id: String(generation).repeat(64) });
      const snapshot = () => ({ session_id: sid, world, world_id: world.id, title: world.title, world_state: state,
        current_turn: turn, history: [], turn_count: state.turn_index, source_index: null });
      function advance() {
        state = { ...state, turn_index: state.turn_index + 1, world_time: "权威时间-" + (state.turn_index + 1),
          flags: { ...state.flags, server_marker: "accepted-" + (state.turn_index + 1) } };
        turn = { ...opening, narration: "权威叙事-" + state.turn_index, choices: [{ id: "story", label: "继续剧情", intent: "neutral" }] };
        generation++;
      }
      browser = await chromium.launch({ headless: true, args: ["--no-sandbox"] });
      const page = await browser.newPage();
      await page.route("**/api/**", async route => {
        const req = route.request(), path = new URL(req.url()).pathname, method = req.method();
        const body = method === "POST" ? req.postDataJSON() : null;
        if (path === "/api/sessions" && method === "GET") return route.fulfill({ json: { sessions: [] } });
        if (path === "/api/sessions" && method === "POST") return route.fulfill({ json: saved ? { ...snapshot(), opening_turn: opening } : {} });
        if (path === "/api/sessions/" + sid && method === "GET") return route.fulfill({ json: snapshot() });
        if (path.endsWith("/action-options")) {
          queries.push(body);
          optionQueries++;
          if (malformedPool) return route.fulfill({ json: { revision: state.turn_index, options: [{ label: "非法选项", minutes: 1, selection: { ...selection(), revision: state.turn_index + 1 } }] } });
          return route.fulfill({ json: { revision: state.turn_index, options: state.turn_index >= 2 ? [] :
            [{ label: "可信检查-" + generation, minutes: 1, selection: selection(),
              ...(generation === 2 ? { target: { character_id: counterpart.id, name: counterpart.name }, minutes_are_limit: true } : {}) }] } });
        }
        if (path.endsWith("/turns") || path === "/api/game/turn") {
          submissions.push(body);
          if (fail) { fail = false; return route.abort("failed"); }
          if (conflict) {
            conflict = false;
            if (saved) advance();
            return route.fulfill({ status: 409, json: { detail: { code: "invalid_action_option", message: "选项失效" } } });
          }
          if (body.structured_action && JSON.stringify(body.structured_action) !== JSON.stringify(selection()))
            return route.fulfill({ status: 409, json: { detail: { code: "invalid_action_option", message: "选项失效" } } });
          if (wrongIdentity) {
            wrongIdentity = false;
            return route.fulfill({ json: { session_id: saved ? "wrong-save" : sid, turn, world_state: state, turn_index: state.turn_index } });
          }
          advance();
          return route.fulfill({ json: { session_id: sid, turn, world_state: state, turn_index: state.turn_index } });
        }
        return route.fulfill({ status: 500, json: { detail: "unexpected fixture request" } });
      });
      await page.goto("http://127.0.0.1:" + server.httpServer.address().port);
      await page.getByRole("button", { name: /进入序章试玩/ }).click();
      const trusted = page.locator('[aria-label="可信行动"]');
      await trusted.getByRole("button", { name: /可信检查-1/ }).waitFor();
      if (!saved) assert.equal("world_state" in queries[0], false);
      malformedPool = true;
      await trusted.getByRole("button", { name: "刷新行动" }).click();
      await trusted.getByText(/可信行动读取失败/).waitFor();
      assert.equal(await trusted.getByRole("button", { name: /非法选项|可信检查-1/ }).count(), 0);
      assert.equal(submissions.length, 0);
      malformedPool = false;
      generation++;
      await trusted.getByRole("button", { name: "刷新行动" }).click();
      const fresh = trusted.getByRole("button", { name: /可信检查-2/ });
      await fresh.waitFor();
      assert.ok((await fresh.innerText()).includes("目标：" + counterpart.name));
      assert.ok((await fresh.innerText()).includes("最多 1 分钟"));
      assert.equal(await trusted.getByRole("button", { name: /可信检查-1/ }).count(), 0);
      assert.ok(optionQueries >= 2);
      fail = true;
      await fresh.click();
      const retry = trusted.getByRole("button", { name: /重试：可信检查-2/ });
      await retry.waitFor();
      assert.ok((await retry.innerText()).includes("目标：" + counterpart.name));
      assert.ok((await retry.innerText()).includes("最多 1 分钟"));
      assert.equal(await page.getByRole("button", { name: "提交行动" }).isDisabled(), true);
      wrongIdentity = true;
      await retry.click();
      await page.getByRole("alert").filter({ hasText: "回合身份不一致" }).waitFor();
      await retry.waitFor();
      assert.equal(await page.getByText("权威叙事-1", { exact: true }).count(), 0);
      assert.deepEqual(submissions[0], submissions[1]);
      await retry.click();
      await page.getByText("权威叙事-1", { exact: true }).waitFor();
      assert.deepEqual(submissions[0], submissions[2]);
      assert.equal("player_action" in submissions[1], false);
      assert.equal(submissions[1].structured_action.option_id, "2".repeat(64));
      assert.deepEqual(Object.keys(submissions[1].structured_action).sort(), ["action_id", "option_id", "revision"]);
      assert.equal("target" in submissions[1], false);
      if (saved) assert.match(submissions[1].request_id, /^[a-f0-9]{32}$/);
      else assert.equal("world_state" in submissions[1], false);
      const next = trusted.getByRole("button", { name: /可信检查-3/ });
      await next.waitFor();
      if (!saved) assert.deepEqual(queries.at(-1).world_state, state);
      conflict = true;
      await next.click();
      if (saved) {
        await page.getByText("权威叙事-2", { exact: true }).waitFor();
        await page.getByRole("alert").filter({ hasText: "行动状态冲突" }).waitFor();
      } else {
        await page.getByRole("alert").filter({ hasText: "选项失效" }).waitFor();
        await next.waitFor();
        assert.equal(await page.getByText("权威叙事-1", { exact: true }).count(), 1);
        await next.click();
        await page.getByText("权威叙事-2", { exact: true }).waitFor();
      }
      await trusted.getByText(/当前没有可信行动/).waitFor();
      const beforeText = structuredClone(state);
      await page.getByRole("textbox", { name: "输入自己的行动" }).fill("自由观察");
      await page.getByRole("button", { name: "提交行动" }).click();
      await page.getByText("权威叙事-3", { exact: true }).waitFor();
      assert.equal(submissions.at(-1).player_action, "自由观察");
      assert.equal("structured_action" in submissions.at(-1), false);
      if (!saved) assert.deepEqual(submissions.at(-1).world_state, beforeText);
      const beforeStory = structuredClone(state);
      await page.getByRole("button", { name: /继续剧情/ }).click();
      await page.getByText("权威叙事-4", { exact: true }).waitFor();
      assert.equal(submissions.at(-1).player_action, "继续剧情");
      if (!saved) assert.deepEqual(submissions.at(-1).world_state, beforeStory);
    } finally {
      await browser?.close();
      await server.close();
    }
  });
}


// A backend rejection is not an offline story success, including before the
// first authoritative snapshot and when the server's legal pool is empty.
test("F8 ephemeral authority: reject invalid responses, preserve snapshot, isolate true offline preview", { timeout: 90000 }, async () => {
  const server = await createServer({ logLevel: "error", server: { host: "127.0.0.1", port: 0, strictPort: true } });
  let browser;
  try {
    await server.listen();
    const { demoWorld: world } = await server.ssrLoadModule("/src/data/demoWorld.ts");
    const { createLocalInitialWorldState, openingTurn } = await server.ssrLoadModule("/src/lib/worldClient.ts");
    const opening = openingTurn(world);
    const state = { ...createLocalInitialWorldState(world, opening), schema_version: 14, turn_index: 1,
      world_time: "权威时间-1", flags: { server_marker: "accepted-1" } };
    const accepted = { ...opening, narration: "权威叙事-1", choices: [{ id: "continue", label: "继续剧情", intent: "neutral" }] };
    const url = "http://127.0.0.1:" + server.httpServer.address().port;
    browser = await chromium.launch({ headless: true, args: ["--no-sandbox"] });
    const page = await browser.newPage();
    let mode = "rejected", revision = 0, optionFailure = false;
    const submitted = [];
    await page.route("**/api/**", async route => {
      const req = route.request(), path = new URL(req.url()).pathname;
      if (path === "/api/sessions") return route.fulfill({ json: req.method() === "GET" ? { sessions: [] } : {} });
      if (path.endsWith("/action-options")) {
        if (optionFailure) return route.abort("failed");
        return route.fulfill({ json: { revision, options: [] } });
      }
      if (path === "/api/game/turn") {
        submitted.push(req.postDataJSON());
        if (mode === "rejected") return route.fulfill({ status: 409, json: { detail: "权威拒绝，未提交" } });
        if (mode === "missing") return route.fulfill({ json: { turn: accepted } });
        if (mode === "network") return route.abort("failed");
        revision = 1;
        return route.fulfill({ json: { turn: accepted, world_state: state } });
      }
      return route.fulfill({ status: 500, json: { detail: "unexpected fixture request" } });
    });
    await page.goto(url);
    await page.getByRole("button", { name: /进入序章试玩/ }).click();
    const pool = page.locator('[aria-label="可信行动"]');
    const empty = pool.getByText(/当前没有可信行动/);
    await empty.waitFor();
    const input = page.getByRole("textbox", { name: "输入自己的行动" });
    const submit = page.getByRole("button", { name: "提交行动" });
    const alert = page.getByRole("alert");
    const send = async action => { await input.fill(action); await submit.click(); };
    for (const [failure, expected] of [
      ["rejected", /权威拒绝，未提交/],
      ["missing", /本机 API 返回的回合状态不完整/],
      ["network", /Failed to fetch/i],
    ]) {
      mode = failure;
      await send("拒绝测试-" + failure);
      await alert.filter({ hasText: expected }).waitFor();
      await empty.waitFor();
      assert.equal(await page.getByText("权威叙事-1", { exact: true }).count(), 0);
      assert.equal(await pool.getByText(/离线预览/).count(), 0);
      assert.equal("world_state" in submitted.at(-1), false);
    }
    // A completed read-only discovery is proof of backend contact. Clearing
    // the pool on failed refresh must not erase that proof before turn one.
    optionFailure = true;
    await pool.getByRole("button", { name: "刷新行动" }).click();
    await pool.getByText(/可信行动读取失败/).waitFor();
    mode = "network";
    await send("刷新失败后仍需服务端");
    await alert.filter({ hasText: /Failed to fetch/i }).waitFor();
    await pool.getByText(/可信行动读取失败/).waitFor();
    assert.equal(await pool.getByText(/离线预览/).count(), 0);
    assert.equal("world_state" in submitted.at(-1), false);
    optionFailure = false;
    await pool.getByRole("button", { name: "刷新行动" }).click();
    await empty.waitFor();
    mode = "accepted";
    await send("合法行动");
    await page.getByText("权威叙事-1", { exact: true }).waitFor();
    await empty.waitFor();
    mode = "network";
    await send("服务器失联");
    await alert.filter({ hasText: /Failed to fetch/i }).waitFor();
    assert.deepEqual(submitted.at(-1).world_state, state);
    assert.equal(await page.getByText("权威叙事-1", { exact: true }).count(), 1);
    assert.equal(await pool.getByText(/离线预览/).count(), 0);
    await page.close();

    // Even a rejected HTTP action proves server contact when discovery
    // never succeeded. A subsequent transport failure may not go offline.
    const rejectedPage = await browser.newPage();
    let rejectedAttempts = 0;
    await rejectedPage.route("**/api/**", async route => {
      const req = route.request(), path = new URL(req.url()).pathname;
      if (path === "/api/sessions") return route.fulfill({ json: req.method() === "GET" ? { sessions: [] } : {} });
      if (path === "/api/game/turn" && ++rejectedAttempts === 1)
        return route.fulfill({ status: 409, json: { detail: "服务端明确拒绝" } });
      return route.abort("failed");
    });
    await rejectedPage.goto(url);
    await rejectedPage.getByRole("button", { name: /进入序章试玩/ }).click();
    const rejectedPool = rejectedPage.locator('[aria-label="可信行动"]');
    await rejectedPool.getByText(/可信行动读取失败/).waitFor();
    const rejectedInput = rejectedPage.getByRole("textbox", { name: "输入自己的行动" });
    const rejectedSubmit = rejectedPage.getByRole("button", { name: "提交行动" });
    await rejectedInput.fill("第一次行动");
    await rejectedSubmit.click();
    await rejectedPage.getByRole("alert").filter({ hasText: "服务端明确拒绝" }).waitFor();
    await rejectedPool.getByText(/可信行动读取失败/).waitFor();
    await rejectedInput.fill("第二次行动");
    await rejectedSubmit.click();
    await rejectedPage.getByRole("alert").filter({ hasText: /Failed to fetch/i }).waitFor();
    assert.equal(rejectedAttempts, 2);
    assert.equal(await rejectedPool.getByText(/离线预览/).count(), 0);
    await rejectedPage.close();

    // Separate fresh demo: only a transport failure with no authoritative
    // snapshot permits the explicitly isolated local preview.
    const offlinePage = await browser.newPage();
    let turnAttempts = 0, optionAttempts = 0;
    await offlinePage.route("**/api/**", async route => {
      const req = route.request(), path = new URL(req.url()).pathname;
      if (path === "/api/sessions") return route.fulfill({ json: req.method() === "GET" ? { sessions: [] } : {} });
      if (path.endsWith("/action-options")) optionAttempts++;
      if (path === "/api/game/turn") turnAttempts++;
      return route.abort("failed");
    });
    await offlinePage.goto(url);
    await offlinePage.getByRole("button", { name: /进入序章试玩/ }).click();
    const offlinePool = offlinePage.locator('[aria-label="可信行动"]');
    await offlinePool.getByText(/可信行动读取失败/).waitFor();
    const offlineInput = offlinePage.getByRole("textbox", { name: "输入自己的行动" });
    const offlineSubmit = offlinePage.getByRole("button", { name: "提交行动" });
    await offlineInput.fill("离线观察");
    await offlineSubmit.click();
    await offlinePool.getByText(/离线预览不提供可信行动/).waitFor();
    assert.equal(turnAttempts, 1);
    const count = optionAttempts;
    await offlineInput.fill("继续离线");
    await offlineSubmit.click();
    await offlineSubmit.waitFor({ state: "visible" });
    await offlinePage.waitForFunction(() => document.querySelector(".free-action-form input")?.value === "");
    assert.equal(turnAttempts, 1);
    assert.equal(optionAttempts, count);
  } finally {
    await browser?.close();
    await server.close();
  }
});

test("model settings: budget inputs remain interactive and persist without page errors", { timeout: 90000 }, async () => {
  const server = await createServer({ logLevel: "error", server: { host: "127.0.0.1", port: 0, strictPort: true } });
  let browser;
  const previousBase = process.env.VITE_API_BASE_URL;
  try {
    await server.listen();
    browser = await chromium.launch({ headless: true, args: ["--no-sandbox"] });
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    const price = { input_usd_per_million: null, cached_input_usd_per_million: null, output_usd_per_million: null };
    let budget = { enabled: false, session_budget_usd: 0, max_primary_output_tokens: 1800,
      story_reserve_ratio: 0.2, primary: { ...price }, jev: { ...price },
      primary_pricing_complete: false, jev_pricing_complete: false };
    const writes = [];
    await page.route("**/api/**", async route => {
      const req = route.request();
      const path = new URL(req.url()).pathname;
      if (path === "/api/sessions") return route.fulfill({ json: { sessions: [] } });
      if (path === "/api/settings/provider") return route.fulfill({ json: {
        base_url: "https://example.invalid/v1", model: "fixture", chat_completions_path: "/chat/completions",
        api_key_configured: false, configured: false } });
      if (path === "/api/settings/jev") return route.fulfill({ json: {
        enabled: false, model: "typesafe/jev", api_key_configured: false, api_key_source: "missing",
        configured: false, endpoint: "https://example.invalid" } });
      if (path === "/api/settings/budget") {
        if (req.method() === "PUT") {
          const input = req.postDataJSON();
          writes.push(input);
          budget = { ...input, primary_pricing_complete: true, jev_pricing_complete: true };
        }
        return route.fulfill({ json: budget });
      }
      return route.fulfill({ status: 500, json: { detail: "unexpected fixture request" } });
    });
    const url = "http://127.0.0.1:" + server.httpServer.address().port;
    const openBudget = async () => {
      await page.goto(url);
      await page.getByRole("button", { name: "模型设置", exact: true }).click();
      const form = page.locator("form.settings-card").filter({ has: page.getByRole("heading", { name: "单存档预算", exact: true }) });
      await form.getByRole("button", { name: "保存预算与价格设置" }).waitFor();
      await form.getByText(budget.enabled ? "预算保护已启用。" : "预算保护已关闭；价格仍用于成本统计。", { exact: true }).waitFor();
      return form;
    };
    let form = await openBudget();
    const checkbox = form.getByRole("checkbox");
    const numbers = form.locator('input[type="number"]');
    await checkbox.check();
    assert.equal(await checkbox.isChecked(), true);
    assert.equal(await form.getByRole("button", { name: "保存预算与价格设置" }).isDisabled(), true);
    const values = ["5.25", "4096", "0.35", "0.3", "0.03", "1.2", "0.1", "0.01", "0.4"];
    assert.equal(await numbers.count(), values.length);
    for (const [i, value] of values.entries()) {
      await numbers.nth(i).fill(value);
      assert.equal(Number(await numbers.nth(i).inputValue()), Number(value));
      assert.deepEqual(errors, []);
    }
    await checkbox.uncheck();
    await checkbox.check();
    assert.equal(await checkbox.isChecked(), true);
    assert.deepEqual(writes, []);
    await form.getByRole("button", { name: "保存预算与价格设置" }).click();
    await form.getByText("预算保护已启用。", { exact: true }).waitFor();
    assert.deepEqual(writes, [{
      enabled: true, session_budget_usd: 5.25, max_primary_output_tokens: 4096, story_reserve_ratio: 0.35,
      primary: { input_usd_per_million: 0.3, cached_input_usd_per_million: 0.03, output_usd_per_million: 1.2 },
      jev: { input_usd_per_million: 0.1, cached_input_usd_per_million: 0.01, output_usd_per_million: 0.4 }
    }]);
    form = await openBudget();
    assert.equal(await form.getByRole("checkbox").isChecked(), true);
    for (const [i, value] of values.entries()) {
      assert.equal(Number(await form.locator('input[type="number"]').nth(i).inputValue()), Number(value));
    }
    assert.deepEqual(errors, []);
    assert.equal(writes.length, 1);
  } finally {
    if (previousBase === undefined) delete process.env.VITE_API_BASE_URL;
    else process.env.VITE_API_BASE_URL = previousBase;
    await browser?.close();
    await server.close();
  }
});
