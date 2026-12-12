import assert from "node:assert/strict";
import test from "node:test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createServer } from "vite";

const apiDir = fileURLToPath(new URL("../../api/", import.meta.url));
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

// No HTTP interception or browser API mocking. Only the model ports inside
// the isolated actual backend are synthetic. All saves and backup bytes are real.
test("F8 live browser: import, review, play, feedback, save and restore", { timeout: 120000 }, async () => {
  let backend, server, browser;
  let output = "";
  const previousBase = process.env.VITE_API_BASE_URL, previousUse = process.env.VITE_USE_LOCAL_API;
  // Force the actual page through the isolated loopback proxy, not a developer API URL.
  process.env.VITE_API_BASE_URL = "";
  process.env.VITE_USE_LOCAL_API = "true";
  try {
    backend = spawn(process.env.PYTHON || "python", ["-u", "tests/f8_browser_backend.py"], {
      cwd: apiDir, env: { ...process.env, PYTHONPATH: apiDir },
      stdio: ["ignore", "pipe", "pipe"]
    });
    backend.stdout.on("data", data => { output += data; });
    backend.stderr.on("data", data => { output += data; });
    let origin;
    for (let i = 0; i < 200; i++) {
      assert.equal(backend.exitCode, null, output);
      const match = output.match(/F8_BROWSER_PORT=(\d+)/);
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
    server = await createServer({
      logLevel: "error", server: { host: "127.0.0.1", port: 0, strictPort: true,
        proxy: { "/api": { target: origin, changeOrigin: true } } }
    });
    await server.listen();
    const url = "http://127.0.0.1:" + server.httpServer.address().port;
    browser = await chromium.launch({ headless: true, args: ["--no-sandbox"] });
    let page = await browser.newPage({ acceptDownloads: true });
    await page.goto(url);
    await page.locator(".nav-cta").click();
    await page.getByRole("tab", { name: "从小说 / 文本开始" }).click();
    const novel = "# 港口\n港口开放。米拉负责核对库存。";
    await page.locator('input[type="file"]').setInputFiles({
      name: "港口原文.txt", mimeType: "text/plain", buffer: Buffer.from(novel, "utf8")
    });
    await page.getByText("港口原文.txt", { exact: true }).waitFor();
    await page.getByRole("button", { name: /构筑世界档案/ }).click();
    await page.getByRole("heading", { name: "待审核 · 第 1 版" }).waitFor();
    assert.deepEqual((await read("/api/sessions")).sessions, []);
    await page.getByRole("button", { name: "手动修订世界 JSON" }).click();
    const editor = page.getByRole("textbox", { name: "世界 JSON 修订" });
    const world = JSON.parse(await editor.inputValue());
    world.title = "港口旅人验收";
    world.world_bible.characters.find(c => c.id === "hero").name = "港口旅人";
    world.protagonist_name = "港口旅人";
    world.protagonist_role = "库存记录员";
    world.world_bible.characters.find(c=>c.id==="mira").secret="UI2_PRIVATE_FIXTURE";
    await editor.fill(JSON.stringify(world));
    await page.getByRole("button", { name: "生成修订版（不保存）" }).click();
    await page.getByRole("heading", { name: "待审核 · 第 2 版" }).waitFor();
    assert.deepEqual((await read("/api/sessions")).sessions, []);
    await page.getByRole("button", { name: /确认第 2 版并创建新存档/ }).click();
    await page.getByText("本机自动存档已开启", { exact: true }).waitFor();
    await page.locator(".speaker-line").getByText("港口旅人", { exact: true }).waitFor();
    await page.locator(".world-state-location").getByText("港口", { exact: true }).waitFor();
    await page.locator(".world-source-index").getByText("港口原文.txt", { exact: true }).waitFor();
    const [summary] = (await read("/api/sessions")).sessions;
    const sid = summary.session_id;
    const sessionPath = "/api/sessions/" + sid;
    await page.locator(".director-style select").selectOption("daily_life");
    assert.equal(await page.locator("html").getAttribute("data-eden-theme"),"light");
    await page.getByRole("button",{name:"人物档案",exact:true}).click();
    await page.getByRole("textbox",{name:"查找当前记录"}).waitFor();
    assert.equal(await page.getByText("UI2_PRIVATE_FIXTURE",{exact:true}).count(),0);
    await page.getByRole("button",{name:"游戏设置",exact:true}).click();
    await page.getByLabel("信息模式",{exact:true}).selectOption("all");
    await page.getByLabel("主题",{exact:true}).selectOption("dark");
    assert.equal(await page.locator("html").getAttribute("data-eden-theme"),"dark");
    await page.getByRole("button",{name:"← 返回游戏"}).click();
    await page.locator(".ui-info-card").filter({hasText:"米拉"}).locator("summary").click();
    await page.getByText("UI2_PRIVATE_FIXTURE",{exact:true}).waitFor();
    await page.getByRole("button",{name:"游戏设置",exact:true}).click();
    await page.getByLabel("信息模式",{exact:true}).selectOption("known");
    await page.getByLabel("主题",{exact:true}).selectOption("light");
    await page.getByRole("button",{name:"← 返回游戏"}).click();
    assert.equal(await page.getByText("UI2_PRIVATE_FIXTURE",{exact:true}).count(),0);
    await page.getByRole("button",{name:"总览",exact:true}).click();
    assert.equal((await read(sessionPath)).world_state.turn_index, 0);
    // Responsive layout uses the same actual saved revision.
    for(const viewport of [{width:1440,height:900},{width:768,height:1024},{width:390,height:844}]){
      await page.setViewportSize(viewport);
      await page.getByRole("button",{name:"总览",exact:true}).click();
      await page.getByRole("textbox",{name:"输入自己的行动"}).waitFor();
      const g=await page.locator(".game-shell").evaluate(el=>{const scene=el.querySelector(".ui-scene"),nav=el.querySelector(".ui-game-nav"),compose=el.querySelector(".ui-action-compose"),options=el.querySelector(".ui-action-options");return {width:el.getBoundingClientRect().width,screen:window.innerWidth,overflow:document.documentElement.scrollWidth-window.innerWidth,scene:scene.getBoundingClientRect().height,nav:nav.getBoundingClientRect().width,compose:compose.getBoundingClientRect().top,options:options.getBoundingClientRect().top};});
      assert.ok(g.width<=g.screen+1&&g.overflow<=2&&g.scene>100&&g.nav>0&&g.compose<g.options,JSON.stringify(g));
      await page.getByRole("button",{name:"主动行动",exact:true}).click();
      await page.getByRole("button",{name:"定位可执行玩法",exact:true}).click();
      await page.getByLabel("等待分钟数").waitFor();
      await page.getByRole("button",{name:"定位信息记录",exact:true}).click();
      await page.getByRole("button",{name:"总览",exact:true}).click();
    }
    await page.setViewportSize({width:1280,height:720});
    assert.equal((await read(sessionPath)).world_state.turn_index,0);
    await page.getByRole("button",{name:"主动行动",exact:true}).click();
    await page.getByRole("button",{name:"结算记录",exact:true}).click();
    await page.getByRole("heading",{name:"URE 真实结算记录"}).waitFor();
    await page.getByText("没有当前可见的记录。",{exact:true}).waitFor();
    assert.equal((await read(sessionPath)).world_state.turn_index,0);
    await page.getByRole("button",{name:"← 返回剧情",exact:true}).click();
    const trusted = () => page.locator('[aria-label="可信行动"]');
    const clickTurn = async (button, revision) => {
      const [response] = await Promise.all([
        page.waitForResponse(r => r.url().endsWith(sessionPath + "/turns") && r.request().method() === "POST"),
        button.click()
      ]);
      assert.equal(response.status(), 200, await response.text());
      assert.equal(response.request().postDataJSON().director_style, "daily_life");
      const result = await response.json();
      assert.equal(result.world_state.turn_index, revision);
      await page.locator(".narration-text").filter({ hasText: result.turn.narration }).waitFor();
      assert.deepEqual((await read(sessionPath)).world_state, result.world_state);
      return result;
    };
    await clickTurn(trusted().getByRole("button", { name: /检查库存/ }), 1);
    await page.getByRole("textbox", { name: "输入自己的行动" }).fill("我想歇一会儿");
    const second = await clickTurn(page.getByRole("button", { name: "提交行动" }), 2);
    assert.equal(second.world_state.entity_attributes["character:hero"].supply, 3);
    const [observed] = await Promise.all([
      page.waitForResponse(r=>r.url().endsWith(sessionPath+"/turns")&&r.request().method()==="POST"),
      page.getByRole("button",{name:/观察周围的变化/}).click()
    ]);
    assert.equal(observed.status(),200,await observed.text());
    const observation=await observed.json();
    assert.equal(observation.execution_status,"read_only");
    assert.deepEqual(observation.world_state,second.world_state);
    await page.getByText("只读反馈 · 未推进回合", {exact:true}).waitFor();
    await page.locator(".narration-text").filter({hasText:second.turn.narration}).waitFor();
    assert.deepEqual((await read(sessionPath)).world_state,second.world_state);
    const third=await clickTurn(page.getByRole("button",{name:/与在场人物交流/}),3);
    assert.ok(third.world_state.events.some(e=>e.id==="turn-3-help"&&e.summary==="玩家与米拉讨论港口库存"));
    // The deliberately injected unapproved relationship/task deltas must not
    // settle through an ordinary conversation. UI and restored save must agree.
    assert.deepEqual(third.world_state.relationships,second.world_state.relationships);
    assert.deepEqual(third.world_state.tasks,second.world_state.tasks);
    const verifyFeedback=async()=>{
      await page.locator(".narration-text").filter({hasText:third.turn.narration}).waitFor();
      assert.deepEqual((await read(sessionPath)).world_state.relationships,second.world_state.relationships);
      assert.deepEqual((await read(sessionPath)).world_state.tasks,second.world_state.tasks);
    };
    await verifyFeedback();

    // Close and reopen the real browser page; resume from persisted state.
    await page.close();
    page = await browser.newPage({ acceptDownloads: true });
    await page.goto(url);
    await page.getByRole("button", { name: "继续故事" }).click();
    await page.locator(".director-style select").selectOption("daily_life");
    await verifyFeedback();
    assert.equal((await read(sessionPath)).turn_count, 3);
    await page.locator(".game-brand").click();
    await page.getByRole("button", { name: "模型设置" }).click();
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "下载存档备份" }).click()
    ]);
    const backup = await readFile(await download.path());
    assert.ok(backup.subarray(0, 16).equals(Buffer.from("SQLite format 3\0")));
    await page.getByText(/备份文件已生成/).waitFor();
    await page.getByRole("button", { name: "← 返回首页" }).click();
    await page.getByRole("button", { name: /删除.*存档/ }).click();
    await page.getByRole("button", { name: "继续故事" }).waitFor({ state: "detached" });
    assert.deepEqual((await read("/api/sessions")).sessions, []);
    await page.getByRole("button", { name: "模型设置" }).click();
    page.once("dialog", dialog => dialog.accept());
    await page.locator(".backup-file-input").setInputFiles({
      name: "restore.sqlite3", mimeType: "application/vnd.sqlite3", buffer: backup
    });
    await page.getByText("恢复成功，已恢复 1 个游戏存档。", { exact: true }).waitFor();
    await page.getByRole("button", { name: "← 返回首页" }).click();
    await page.getByRole("button", { name: "继续故事" }).click();
    await verifyFeedback();
    assert.deepEqual((await read(sessionPath)).world_state, third.world_state);
    // Director style is a per-turn UI preference, not part of the SQLite save.
    // Re-select it after restoring the backup before asserting the next request.
    await page.locator(".director-style select").selectOption("daily_life");
    await page.getByRole("textbox",{name:"输入自己的行动"}).fill("前往「档案馆」");
    const fourth=await clickTurn(page.getByRole("button",{name:"提交行动"}),4);
    assert.equal(fourth.world_state.current_location_id, "archive");
    assert.equal(fourth.world_state.explored_location_ids.length, 2);
    await page.locator(".world-state-location").getByText("档案馆", { exact: true }).waitFor();
    await page.locator(".world-state-metrics").getByText("2 处", { exact: true }).waitFor();
    assert.equal((await read(sessionPath)).turn_count, 4);
    await page.getByRole("button",{name:"主动行动",exact:true}).click();
    await page.getByLabel("等待分钟数").fill("35");
    const fifth=await clickTurn(page.getByRole("button",{name:"等待",exact:true}),5);
    assert.equal((fifth.world_state.day_index-fourth.world_state.day_index)*1440+fifth.world_state.minute_of_day-fourth.world_state.minute_of_day,35);
    await page.locator(".ui-turn-receipt summary").click();
    await page.locator(".ui-turn-receipt").getByText("35 分钟",{exact:true}).waitFor();
    await page.getByRole("button",{name:"世界地图",exact:true}).click();
    assert.equal(await page.locator(".game-shell").evaluate(el=>el.classList.contains("ui-workspace-active")),true);
    const travel=page.locator(".ui-map-travel").filter({hasText:"港口"});
    await travel.waitFor();
    const sixth=await clickTurn(travel,6);
    assert.equal(sixth.world_state.current_location_id,"harbor");
    assert.equal((await read(sessionPath)).turn_count,6);
    await page.getByRole("button",{name:"总览",exact:true}).click();
    assert.equal(await page.locator(".game-shell").evaluate(el=>el.classList.contains("ui-workspace-active")),false);
    await page.getByRole("button",{name:"显示真实在场",exact:true}).click();
    await page.locator('.scene-stage[data-presence-only="true"]').waitFor();
    await page.getByRole("button",{name:"恢复剧情演出",exact:true}).click();
    await page.getByRole("button",{name:"隐藏界面",exact:true}).click();
    await page.getByRole("button",{name:"恢复界面",exact:true}).click();
    assert.equal((await read(sessionPath)).turn_count,6);
    await page.getByRole("button",{name:"查看对白历史",exact:true}).click();
    await page.locator('[aria-label="对白历史"]').getByText("第 6 回合 · 时间与移动",{exact:true}).waitFor();
    await page.getByRole("button",{name:"自动回放已有对白",exact:true}).click();
    await page.locator('[aria-label="历史回放"]').waitFor();
    await page.getByRole("button",{name:"停止回放",exact:true}).click();
    await page.getByRole("button",{name:"消息中心",exact:true}).click();
    await page.getByLabel("消息分类").selectOption("人物互动");
    assert.equal((await read(sessionPath)).turn_count,6);
    await page.getByRole("button",{name:"存档管理",exact:true}).click();
    await page.getByRole("button",{name:"重命名存档",exact:true}).click();
    await page.getByLabel("新存档名称").fill("测试改名");
    await page.getByRole("button",{name:"确认重命名",exact:true}).click();
    await page.getByText("已重命名：测试改名",{exact:true}).waitFor();
    assert.equal((await read(sessionPath)).title,"测试改名");
    await page.getByRole("button",{name:"创建独立存档",exact:true}).click();
    await page.getByLabel("独立存档名称").fill("测试独立副本");
    await page.getByRole("button",{name:"确认创建副本",exact:true}).click();
    await page.getByText("已创建独立存档：测试独立副本（原存档不变）",{exact:true}).waitFor();
    const slots=(await read("/api/sessions")).sessions;
    const copy=slots.find(s=>s.title==="测试独立副本");
    assert.ok(copy&&copy.session_id!==sid);
    assert.deepEqual((await read("/api/sessions/"+copy.session_id)).world_state,sixth.world_state);
    assert.equal((await read(sessionPath)).turn_count,6);
    // Search is a real read-only admission operation, not a local mock.
    await page.getByRole("button",{name:"主动行动",exact:true}).click();
    await page.getByLabel("搜索审核行动").fill("检查库存");
    await page.getByRole("button",{name:"搜索行动目录",exact:true}).click();
    const rule=page.locator(".ui-playable").getByRole("button",{name:/检查库存/});
    await rule.waitFor();
    assert.equal((await read(sessionPath)).turn_count,6);
    await rule.click();
    const seventh=await clickTurn(page.getByRole("button",{name:"执行规则行动",exact:true}),7);
    assert.equal(seventh.world_state.turn_index,7);
    await page.getByLabel("等待分钟数").fill("5");
    await page.getByLabel("连续等待次数").fill("2");
    await page.getByRole("button",{name:"开始连续等待",exact:true}).click();
    await page.getByText(/连续等待完成，共 2 个实际接受回合|重要事件中断：|剧情结果已出现，连续等待已停止/).waitFor({timeout:30000});
    const afterSequence=await read(sessionPath);
    const count=afterSequence.turn_count-7;
    assert.ok(count===1||count===2);
    assert.equal((afterSequence.world_state.day_index-seventh.world_state.day_index)*1440+afterSequence.world_state.minute_of_day-seventh.world_state.minute_of_day,count*5);
    assert.equal((await read("/api/sessions/"+copy.session_id)).turn_count,6);
    await page.locator(".ui-playable").getByRole("button",{name:/检查库存/}).click();
    await page.getByLabel("连续规则行动次数").fill("2");
    const selections=[];
    const observe=request=>{if(request.url().endsWith(sessionPath+"/turns")&&request.method()==="POST")selections.push(request.postDataJSON().structured_action);};
    page.on("request",observe);
    await page.getByRole("button",{name:"开始连续规则行动",exact:true}).click();
    await page.getByText(/连续规则行动完成，共 2 个实际接受回合|重要事件中断：|剧情结果已出现，连续行动已停止/).waitFor({timeout:30000});
    page.off("request",observe);
    const afterRules=await read(sessionPath);
    assert.ok(selections.length===1||selections.length===2);
    assert.equal(afterRules.turn_count-afterSequence.turn_count,selections.length);
    assert.equal(selections[0].revision,afterSequence.turn_count);
    if(selections.length===2){assert.equal(selections[1].revision,selections[0].revision+1);assert.notEqual(selections[1].option_id,selections[0].option_id);}
    assert.equal((await read("/api/sessions/"+copy.session_id)).turn_count,6);
  } catch (error) {
    throw new Error("Live F8 browser flow failed: " + error.stack + "\nBackend output:\n" + output);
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
