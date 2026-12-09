import assert from "node:assert/strict";
import test from "node:test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createServer } from "vite";
const apiDir=fileURLToPath(new URL("../../api/",import.meta.url));
const delay=ms=>new Promise(r=>setTimeout(r,ms));
const cases=[
 ["现代企业","星桥公司","新任经理","陆总监","办公楼","董事会议室"],
 ["古代朝堂","大梁朝堂","新任县令","沈尚书","衙署","议事堂"],
 ["修仙宗门","青山宗","外门弟子","周长老","宗门大殿","传功室"],
 ["现代校园","青禾学院","学生会成员","林会长","教学楼","活动室"],
 ["科幻社会","远航空间站","维修工程师","许舰长","指挥舱","控制室"]
];
test("WCS04 actual browser and SQLite: five genres, refresh, review, stop and discard", {timeout:180000},async()=>{
 let backend,server,browser,output="";
 const oldBase=process.env.VITE_API_BASE_URL,oldUse=process.env.VITE_USE_LOCAL_API;
 process.env.VITE_API_BASE_URL="";process.env.VITE_USE_LOCAL_API="true";
 try{
  backend=spawn(process.env.PYTHON||"python",["-u","tests/wcs_browser_backend.py"],{cwd:apiDir,env:{...process.env,PYTHONPATH:apiDir},stdio:["ignore","pipe","pipe"]});
  backend.stdout.on("data",d=>output+=d);backend.stderr.on("data",d=>output+=d);
  let origin;
  for(let i=0;i<200;i++){assert.equal(backend.exitCode,null,output);const m=output.match(/WCS_BROWSER_PORT=(\d+)/);if(m){origin="http://127.0.0.1:"+m[1];if(await fetch(origin+"/api/health").then(r=>r.ok).catch(()=>false))break;}await delay(100);}
  assert.ok(origin,output);
  const read=async path=>{const r=await fetch(origin+path);assert.equal(r.status,200,path);return r.json();};
  server=await createServer({logLevel:"error",server:{host:"127.0.0.1",port:0,strictPort:true,proxy:{"/api":{target:origin,changeOrigin:true}}}});
  await server.listen();
  const url="http://127.0.0.1:"+server.httpServer.address().port;
  browser=await chromium.launch({headless:true,args:["--no-sandbox"]});
  const page=await browser.newPage();
  const start=async prompt=>{
   await page.goto(url);
   await page.locator(".nav-cta").click();
   await page.getByRole("textbox").first().fill(prompt);
   const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith("/api/worlds/construction")&&r.request().method()==="POST"),page.getByRole("button",{name:/开始七阶段构筑/}).click()]);
   assert.equal(response.status(),200,await response.text());
   return (await response.json()).task_id;
  };
  for(const [index,[genre,title,role,speaker,building,room]] of cases.entries()){
   const id=await start(genre+"：以"+role+"开始");
   const path="/api/worlds/construction/"+id;
   if(index===0){
    await page.reload();
    await page.getByRole("main",{name:"世界构筑工作台"}).waitFor();
    assert.equal(await page.evaluate(()=>localStorage.getItem("eden-wcs-task")),id);
   }
   await page.getByRole("button",{name:"进入统一审核"}).waitFor({timeout:30000});
   const task=await read(path);
   assert.equal(task.status,"completed");assert.equal(task.budget.charges.length,7);assert.equal(task.budget.charged_usd,0.0014);
   assert.equal((await read("/api/sessions")).sessions.length,index);
   const map=page.getByRole("img",{name:"二维地图"});
   await map.waitFor();
   for(const name of [title,"所在区域",building,"一层",room])await page.getByRole("button",{name,exact:true}).click();
   await page.getByText("此地点没有已构筑的下级空间。").waitFor();
   await page.getByRole("img",{name:"候选关系图"}).waitFor();
   await page.getByRole("button",{name:"进入统一审核"}).click();
   await page.getByRole("heading",{name:"待审核 · 第 1 版"}).waitFor();
   await page.getByRole("checkbox",{name:/hero → guild · 成员/}).check();
   await page.getByRole("checkbox",{name:/hero → mentor · 合作/}).check();
   assert.equal(await page.getByRole("checkbox",{name:/hero → missing/}).isDisabled(),true);
   await page.getByRole("checkbox",{name:/将候选制度及实体配置载入编辑器/}).check();
   await page.getByRole("button",{name:"将选中建议载入修订"}).click();
   const editor=page.getByRole("textbox",{name:"世界 JSON 修订"});
   const edited=JSON.parse(await editor.inputValue());
   assert.equal(edited.protagonist_role,role);assert.equal(edited.opening_location_id,"room");
   assert.deepEqual(edited.world_bible.characters.find(c=>c.id==="hero").faction_ids,["guild"]);
   assert.equal(edited.initial_relations.length,1);
   await page.getByRole("button",{name:"生成修订版（不保存）"}).click();
   await page.getByRole("heading",{name:"待审核 · 第 2 版"}).waitFor();
   if(index===0){await page.reload();await page.getByRole("button",{name:"进入统一审核"}).click();await page.getByRole("heading",{name:"待审核 · 第 2 版"}).waitFor();}
   assert.equal((await read("/api/sessions")).sessions.length,index);
   await page.getByRole("button",{name:/确认第 2 版并创建新存档/}).click();
   await page.getByText("本机自动存档已开启",{exact:true}).waitFor();
   await page.locator(".speaker-line").getByText(speaker,{exact:true}).waitFor();
   await page.locator(".world-state-location").getByText(room,{exact:true}).waitFor();
   const sessions=(await read("/api/sessions")).sessions;
   assert.equal(sessions.length,index+1);
   const saved=await read("/api/sessions/"+sessions.find(s=>s.world_title===title).session_id);
   assert.equal(saved.world_state.current_location_id,"room");
   assert.equal(saved.world_state.relationships.find(r=>r.character_id==="mentor").label,"合作");
   assert.ok(saved.world_state.faction_states.find(r=>r.faction_id==="guild").member_character_ids.includes("hero"));
   assert.ok(saved.world_state.entity_states.some(e=>e.ref.kind==="rights_pool"));
   assert.equal((await read(path)).status,"confirmed");
   assert.equal(await page.evaluate(()=>localStorage.getItem("eden-wcs-task")),null);
   console.log("WCS04 genre confirmed:",genre);
  }
  const stopped=await start("现代企业：预算中断");
  await page.getByRole("button",{name:"丢弃构筑"}).waitFor({timeout:30000});
  const task=await read("/api/worlds/construction/"+stopped);
  assert.equal(task.status,"budget_stopped");assert.equal(task.budget.charges.length,3);assert.equal(task.stages[2].status,"completed");
  assert.equal(await page.getByRole("button",{name:"进入统一审核"}).count(),0);
  await page.reload();
  await page.getByRole("button",{name:"丢弃构筑"}).click();
  await page.locator(".nav-cta").waitFor();
  assert.equal((await read("/api/worlds/construction/"+stopped)).status,"discarded");
  assert.equal((await read("/api/sessions")).sessions.length,5);
 }catch(e){throw new Error(e.stack+"\nBackend:\n"+output);}
 finally{
  if(oldBase===undefined)delete process.env.VITE_API_BASE_URL;else process.env.VITE_API_BASE_URL=oldBase;
  if(oldUse===undefined)delete process.env.VITE_USE_LOCAL_API;else process.env.VITE_USE_LOCAL_API=oldUse;
  await browser?.close();await server?.close();
  if(backend&&backend.exitCode===null){const closed=once(backend,"exit");backend.kill();await Promise.race([closed,delay(3000)]);if(backend.exitCode===null&&backend.signalCode===null)backend.kill("SIGKILL");}
 }
});
