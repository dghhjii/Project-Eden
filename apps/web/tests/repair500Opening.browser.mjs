import assert from "node:assert/strict";
import test from "node:test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createServer } from "vite";

const apiDir = fileURLToPath(new URL("../../api/", import.meta.url));
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

test("Repair500 R1 ordinary browser opening: required gaps and reviewed non-share governance", {timeout: 120000}, async () => {
  let backend, server, browser, output = "";
  const oldBase = process.env.VITE_API_BASE_URL, oldUse = process.env.VITE_USE_LOCAL_API;
  process.env.VITE_API_BASE_URL = "";
  process.env.VITE_USE_LOCAL_API = "true";
  try {
    backend = spawn(process.env.PYTHON || "python", ["-u", "tests/wcs_browser_backend.py"],
      {cwd: apiDir, env: {...process.env, PYTHONPATH: apiDir}, stdio: ["ignore", "pipe", "pipe"]});
    backend.stdout.on("data", d => output += d);
    backend.stderr.on("data", d => output += d);
    let origin;
    for (let i = 0; i < 200; i++) {
      assert.equal(backend.exitCode, null, output);
      const match = output.match(/WCS_BROWSER_PORT=(\d+)/);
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
    server = await createServer({logLevel: "error", server: {host: "127.0.0.1", port: 0,
      strictPort: true, proxy: {"/api": {target: origin, changeOrigin: true}}}});
    await server.listen();
    const url = "http://127.0.0.1:" + server.httpServer.address().port;
    browser = await chromium.launch({headless: true, args: ["--no-sandbox"],
      executablePath: process.env.EDEN_BROWSER_EXECUTABLE || undefined});
    const page = await browser.newPage();
    const start = async prompt => {
      await page.goto(url);
      await page.locator(".nav-cta").click();
      await page.getByRole("textbox").first().fill(prompt);
      await page.getByRole("button", {name: /构筑世界档案/}).click();
      await page.getByRole("heading", {name: "待审核 · 第 1 版"}).waitFor();
    };
    await start("我希望建立有自主工作团队的组织，还要有竞争对手。");
    await page.getByText(/必需：组织自主分工和工作.*尚缺合法候选配置/).waitFor();
    await page.getByText(/必需：组织之间的自主竞争.*尚缺合法候选配置/).waitFor();
    const confirmFirst = page.getByRole("button", {name: /确认第 1 版并创建新存档/});
    const [blocked] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith("/confirm") && r.request().method() === "POST"),
      confirmFirst.click(),
    ]);
    assert.equal(blocked.status(), 409);
    assert.equal((await read("/api/sessions")).sessions.length, 0);
    await page.getByRole("region", {name:"自治团队开局审核"}).getByRole("button",
      {name:"载入团队与需求市场方案"}).click();
    await page.getByRole("heading", {name:"待审核 · 第 2 版"}).waitFor();
    await page.getByRole("button", {name:/确认第 2 版并创建新存档/}).click();
    await page.getByText("本机自动存档已开启", {exact:true}).waitFor();
    const teamSessions=(await read("/api/sessions")).sessions;
    assert.equal(teamSessions.length,1);
    const teamPath="/api/sessions/"+teamSessions[0].session_id;
    const initialTeam=await read(teamPath);
    assert.equal(initialTeam.world_state.faction_states.length,2);
    assert.equal(initialTeam.turn_count,0);
    await page.getByRole("navigation", {name:"游戏导航"}).getByRole("button",
      {name:"主动行动", exact:true}).click();
    await page.getByLabel("等待分钟数").fill("15");
    for(let i=0;i<6;i++){
      const wait=page.getByRole("button",{name:"等待",exact:true});
      const [reply]=await Promise.all([
        page.waitForResponse(r=>r.url().endsWith(teamPath+"/turns")&&r.request().method()==="POST"),
        wait.click(),
      ]);
      assert.equal(reply.status(),200,await reply.text());
      await page.waitForFunction(async ({path,turn})=>{
        const r=await fetch(path);return r.ok&&(await r.json()).turn_count===turn;
      },{path:teamPath,turn:i+1});
    }
    const team=await read(teamPath);
    assert.ok(team.world_state.entity_states.some(e=>e.ref.kind==="oae_opportunity"&&e.components.eden_oae2_opportunity_receipt.data.stage==="success"));
    assert.ok(team.world_state.events.some(e=>e.id.startsWith("ame-period-")));
    assert.equal(team.world_state.entity_attributes["faction:office"].market_credit,32);
    assert.equal(team.world_state.entity_attributes["faction:rival"].market_credit,32);
    await page.goto(url);
    await page.locator(".nav-cta").click();
    await page.getByRole("textbox").first().fill("我要和社员推选新负责人。");
    await page.getByRole("button", {name: /构筑世界档案/}).click();
    await page.getByRole("heading", {name: "待审核 · 第 1 版"}).waitFor();
    await page.getByRole("region", {name: "成员制治理开局审核"}).getByRole("button",
      {name: "载入成员与表决方案"}).click();
    await page.getByRole("heading", {name: "待审核 · 第 2 版"}).waitFor();
    await page.getByRole("button", {name: /确认第 2 版并创建新存档/}).click();
    await page.getByText("本机自动存档已开启", {exact: true}).waitFor();
    const sessions = (await read("/api/sessions")).sessions;
    assert.equal(sessions.length, 2);
    const path = "/api/sessions/" + sessions.find(s=>s.session_id!==teamSessions[0].session_id).session_id;
    const before = await read(path);
    assert.equal(before.turn_count, 0);
    assert.ok(!before.world_state.entity_states.some(e => e.ref.kind === "rights_pool"));
    await page.getByRole("navigation", {name: "游戏导航"}).getByRole("button",
      {name: "组织势力", exact: true}).click();
    await page.getByLabel("制度对象").selectOption("organization:office");
    // A visible, server-probed governance action is required. No direct
    // database mutation and no substitution of a story-only action.
    const motion = page.getByRole("button", {name: /交接职位给/}).first();
    await motion.waitFor();
    await motion.click();
    const confirmation = page.getByRole("article", {name: "制度行动确认"});
    await confirmation.waitFor();
    assert.equal((await read(path)).turn_count, 0, "preview must not commit");
    const [accepted] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith(path + "/turns") && r.request().method() === "POST"),
      confirmation.getByRole("button", {name: "确认提交制度行动"}).click(),
    ]);
    assert.equal(accepted.status(), 200, await accepted.text());
    const after = await read(path);
    assert.equal(after.turn_count, 1);
    assert.ok(after.world_state.entity_states.some(e => e.ref.kind === "oae_governance"));
  } catch (error) {
    throw new Error(error.stack + "\nBackend:\n" + output);
  } finally {
    if (oldBase === undefined) delete process.env.VITE_API_BASE_URL;
    else process.env.VITE_API_BASE_URL = oldBase;
    if (oldUse === undefined) delete process.env.VITE_USE_LOCAL_API;
    else process.env.VITE_USE_LOCAL_API = oldUse;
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
