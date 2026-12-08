import assert from "node:assert/strict";
import test from "node:test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createServer } from "vite";

const apiDir = fileURLToPath(new URL("../../api/", import.meta.url));
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

test("U12 live browser: read-only recipe preview, discard, confirm and reload", { timeout: 120000 }, async () => {
  let backend, server, browser, output = "";
  const previousBase = process.env.VITE_API_BASE_URL, previousUse = process.env.VITE_USE_LOCAL_API;
  process.env.VITE_API_BASE_URL = "";
  process.env.VITE_USE_LOCAL_API = "true";
  try {
    backend = spawn(process.env.PYTHON || "python", ["-u", "tests/u12_browser_backend.py"], {
      cwd: apiDir, env: { ...process.env, PYTHONPATH: apiDir }, stdio: ["ignore", "pipe", "pipe"]
    });
    backend.stdout.on("data", data => { output += data; });
    backend.stderr.on("data", data => { output += data; });
    let origin;
    for (let i = 0; i < 200; i++) {
      assert.equal(backend.exitCode, null, output);
      const match = output.match(/U12_BROWSER_PORT=(\d+)/);
      if (match) {
        origin = "http://127.0.0.1:" + match[1];
        if (await fetch(origin + "/api/health").then(r => r.ok).catch(() => false)) break;
      }
      await delay(100);
    }
    assert.ok(origin, output);
    const read = async path => {
      const response = await fetch(origin + path);
      assert.equal(response.status, 200, path);
      return response.json();
    };
    const [summary] = (await read("/api/sessions")).sessions;
    const path = "/api/sessions/" + summary.session_id;
    const before = await read(path);
    server = await createServer({ logLevel: "error", server: {
      host: "127.0.0.1", port: 0, strictPort: true,
      proxy: { "/api": { target: origin, changeOrigin: true } },
    }});
    await server.listen();
    const url = "http://127.0.0.1:" + server.httpServer.address().port;
    browser = await chromium.launch({ headless: true, args: ["--no-sandbox"] });
    let page = await browser.newPage();
    await page.goto(url);
    await page.getByRole("button", { name: "继续故事" }).click();
    await page.getByText("本机自动存档已开启", { exact: true }).waitFor();
    const panel = () => page.locator('[aria-label="组合提议"]');
    const turn = async button => {
      const [response] = await Promise.all([
        page.waitForResponse(r => r.url().endsWith(path + "/turns") && r.request().method() === "POST"),
        button.click()
      ]);
      assert.equal(response.status(), 200, await response.text());
      return { body: await response.json(), request: response.request().postDataJSON() };
    };
    const preview = async pendingCalls => {
      await page.getByRole("textbox", { name: "输入自己的行动" }).fill("设计一套生产工序");
      const result = (await turn(page.getByRole("button", { name: "提交行动" }))).body;
      await panel().getByRole("button", { name: /确认组合提议/ }).waitFor();
      assert.equal(result.recipe_proposal.version, 2);
      assert.equal(result.recipe_usage.pending_calls, pendingCalls);
      assert.equal(result.world_state.turn_index, before.world_state.turn_index);
      const stored = await read(path);
      assert.deepEqual(stored.world_state, before.world_state);
      assert.deepEqual(stored.history, before.history);
      assert.deepEqual(stored.current_turn, before.current_turn);
      return result.recipe_proposal.selection;
    };
    await preview(1);
    await panel().getByRole("button", { name: "关闭提议（不执行）" }).click();
    await panel().waitFor({ state: "detached" });
    assert.deepEqual((await read(path)).world_state, before.world_state);
    const selection = await preview(2);
    const accepted = await turn(panel().getByRole("button", { name: /确认组合提议/ }));
    assert.deepEqual(accepted.request.structured_action, selection);
    assert.equal("player_action" in accepted.request, false);
    await panel().waitFor({ state: "detached" });
    const after = accepted.body.world_state;
    const old = before.world_state.entity_attributes["character:hero"];
    const now = after.entity_attributes["character:hero"];
    assert.equal(now.steel, old.steel - 9);
    assert.equal(now.power, old.power - 6);
    assert.equal(now.parts, old.parts - 3);
    assert.equal(now.vehicle, old.vehicle + 6);
    assert.equal(now.waste, old.waste + 3);
    assert.equal(now.skill, old.skill + 50);
    assert.equal(after.turn_index, before.world_state.turn_index + 1);
    const absolute = s => (s.day_index - 1) * 1440 + s.minute_of_day;
    assert.equal(absolute(after) - absolute(before.world_state), 17);
    assert.equal(after.model_usage_total_calls, before.world_state.model_usage_total_calls + 2);
    assert.deepEqual((await read(path)).world_state, after);
    // An old selector is not an ordinary action; server must refuse replay.
    const replay = await fetch(origin + path + "/turns", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ structured_action: selection, request_id: "u12-replay" })
    });
    assert.equal(replay.status, 409);
    assert.deepEqual((await read(path)).world_state, after);
    await page.close();
    page = await browser.newPage();
    await page.goto(url);
    await page.getByRole("button", { name: "继续故事" }).click();
    await page.getByText("本机自动存档已开启", { exact: true }).waitFor();
    assert.equal(await panel().count(), 0);
    assert.deepEqual((await read(path)).world_state, after);
  } catch (error) {
    throw new Error("Live U12 recipe flow failed: " + error.stack + "\nBackend output:\n" + output);
  } finally {
    if (previousBase === undefined) delete process.env.VITE_API_BASE_URL; else process.env.VITE_API_BASE_URL = previousBase;
    if (previousUse === undefined) delete process.env.VITE_USE_LOCAL_API; else process.env.VITE_USE_LOCAL_API = previousUse;
    await browser?.close();
    await server?.close();
    if (backend && backend.exitCode === null) {
      const closed = once(backend, "exit");
      backend.kill();
      await Promise.race([closed, delay(3000)]);
      if (backend.exitCode === null && backend.signalCode === null) backend.kill("SIGKILL");
    }
  }
});
