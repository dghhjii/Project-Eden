import assert from "node:assert/strict";
import test from "node:test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createServer } from "vite";

const apiDir = fileURLToPath(new URL("../../api/", import.meta.url));
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

test("N14 live browser: N02 grant unlocks URE2 production and N04 task is visible", { timeout: 120000 }, async () => {
  let backend, server, browser, output = "";
  const previousBase = process.env.VITE_API_BASE_URL;
  const previousUse = process.env.VITE_USE_LOCAL_API;
  process.env.VITE_API_BASE_URL = "";
  process.env.VITE_USE_LOCAL_API = "true";

  try {
    backend = spawn(process.env.PYTHON || "python", ["-u", "tests/n14_browser_backend.py"], {
      cwd: apiDir,
      env: { ...process.env, PYTHONPATH: apiDir },
      stdio: ["ignore", "pipe", "pipe"],
    });
    backend.stdout.on("data", data => { output += data; });
    backend.stderr.on("data", data => { output += data; });

    let origin;
    for (let i = 0; i < 200; i++) {
      assert.equal(backend.exitCode, null, output);
      const match = output.match(/N14_BROWSER_PORT=(\d+)/);
      if (match) {
        origin = "http://127.0.0.1:" + match[1];
        if (await fetch(origin + "/api/health").then(r => r.ok).catch(() => false)) break;
      }
      await delay(100);
    }
    assert.ok(origin, output);
    assert.equal((await fetch(origin + "/api/health")).status, 200);

    const read = async path => {
      const response = await fetch(origin + path);
      assert.equal(response.status, 200, path);
      return response.json();
    };
    const [summary] = (await read("/api/sessions")).sessions;
    assert.ok(summary?.session_id);
    const sessionId = summary.session_id;
    const sessionPath = "/api/sessions/" + sessionId;

    server = await createServer({
      logLevel: "error",
      server: {
        host: "127.0.0.1",
        port: 0,
        strictPort: true,
        proxy: { "/api": { target: origin, changeOrigin: true } },
      },
    });
    await server.listen();
    const url = "http://127.0.0.1:" + server.httpServer.address().port;
    browser = await chromium.launch({ headless: true, args: ["--no-sandbox"] });
    const page = await browser.newPage();
    await page.goto(url);
    await page.getByRole("button", { name: "继续故事" }).waitFor();
    await page.getByRole("button", { name: "继续故事" }).click();
    await page.getByText("本机自动存档已开启", { exact: true }).waitFor();

    const trusted = () => page.locator('[aria-label="可信行动"]');
    const smeltButton = () => trusted().getByRole("button", { name: /冶炼矿石/ });
    assert.equal(await smeltButton().count(), 0);

    // Player free text attempts the blocked ordinary ore consumer. N02 grants
    // the reviewed two-ore resource through the actual Saved Turn endpoint.
    await page.getByRole("textbox", { name: "输入自己的行动" }).fill("使用矿石");
    const [grantResponse] = await Promise.all([
      page.waitForResponse(response =>
        response.url().endsWith(sessionPath + "/turns") &&
        response.request().method() === "POST"),
      page.getByRole("button", { name: "提交行动" }).click(),
    ]);
    assert.equal(grantResponse.status(), 200, await grantResponse.text());
    const grantRequest = grantResponse.request().postDataJSON();
    assert.equal(grantRequest.player_action, "使用矿石");
    assert.equal("structured_action" in grantRequest, false);
    const granted = await grantResponse.json();
    assert.equal(granted.world_state.turn_index, 1);
    assert.equal(granted.world_state.entity_attributes["character:hero"].ore, 2);
    assert.equal(granted.world_state.entity_attributes["character:hero"].flux, 10);

    // The actual rendered F8 option pool now exposes the URE2 action.
    // The deterministic structured-action path deliberately does not call the
    // prose completion port; its accepted event receipt supplies the narration.
    await smeltButton().waitFor();

    const [productionResponse] = await Promise.all([
      page.waitForResponse(response =>
        response.url().endsWith(sessionPath + "/turns") &&
        response.request().method() === "POST"),
      smeltButton().click(),
    ]);
    assert.equal(productionResponse.status(), 200, await productionResponse.text());
    const productionRequest = productionResponse.request().postDataJSON();
    assert.equal(productionRequest.structured_action.action_id, "smelt");
    assert.equal(productionRequest.structured_action.revision, 1);
    assert.equal("player_action" in productionRequest, false);
    const production = await productionResponse.json();
    const after = production.world_state;
    assert.equal(after.turn_index, 2);
    assert.deepEqual(after.entity_attributes["character:hero"], {
      ore: 0, flux: 9, iron: 1, slag: 1,
    });

    const task = after.tasks.find(item => item.title === "核查冶炼产物");
    assert.ok(task);
    assert.equal(task.status, "open");
    assert.equal(task.goal_character_id, "hero");
    assert.equal(task.goal_id, "workshop");
    const productionEvent = after.events.find(item => item.id === "turn-2-rule-smelt");
    assert.ok(productionEvent);
    assert.equal(productionEvent.actor_ref.id, "hero");
    assert.ok(task.related_event_ids.includes(productionEvent.id));

    // Structured local actions use the authoritative accepted receipt, not
    // the Fake primary completion port's prose. The player-facing narration
    // must therefore be the exact accepted F2 event summary.
    assert.equal(production.turn.chapter, "行动结算 · 冶炼矿石");
    assert.equal(production.turn.narration, productionEvent.summary);
    assert.ok(production.turn.narration.trim());

    // The browser must render the accepted F2 event and N04 task, not just
    // receive a successful HTTP response or update a hidden data structure.
    const narration = page.locator(".narration-text");
    await narration.filter({ hasText: production.turn.narration }).waitFor();
    assert.equal((await narration.textContent())?.trim(), production.turn.narration);
    const taskRow = page.locator(".world-task-row").filter({ hasText: "核查冶炼产物" });
    await taskRow.waitFor();
    await taskRow.getByText("待开始", { exact: true }).waitFor();
    await taskRow.getByText(/依据：/).waitFor();
    await page.locator(".world-event-timeline__summary")
      .filter({ hasText: "冶炼矿石" }).waitFor();

    const stored = await read(sessionPath);
    assert.equal(stored.turn_count, 2);
    assert.deepEqual(stored.world_state, after);
    const receipt = await read(sessionPath + "/world-review");
    assert.equal(receipt.status, "user_confirmed");

    // Reload the real UI: the accepted production event and follow-up task
    // remain visible, and the consumed action is no longer offered.
    await page.reload();
    await page.getByRole("button", { name: "继续故事" }).waitFor();
    await page.getByRole("button", { name: "继续故事" }).click();
    await page.getByText("本机自动存档已开启", { exact: true }).waitFor();
    const restoredNarration = page.locator(".narration-text");
    await restoredNarration.filter({ hasText: production.turn.narration }).waitFor();
    assert.equal((await restoredNarration.textContent())?.trim(), production.turn.narration);
    await page.locator(".world-task-row").filter({ hasText: "核查冶炼产物" }).waitFor();
    await page.locator(".world-event-timeline__summary")
      .filter({ hasText: "冶炼矿石" }).waitFor();
    assert.equal(await smeltButton().count(), 0);
    assert.deepEqual((await read(sessionPath)).world_state, after);
  } catch (error) {
    throw new Error("N14 browser flow failed: " + error.stack + "\nBackend output:\n" + output);
  } finally {
    if (previousBase === undefined) delete process.env.VITE_API_BASE_URL;
    else process.env.VITE_API_BASE_URL = previousBase;
    if (previousUse === undefined) delete process.env.VITE_USE_LOCAL_API;
    else process.env.VITE_USE_LOCAL_API = previousUse;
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
