import assert from "node:assert/strict";
import test from "node:test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { randomBytes } from "node:crypto";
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
test("WCS04/UI07 actual browser and SQLite: five genres, review, play, save and restore", {timeout:300000},async()=>{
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
  browser=await chromium.launch({headless:true,executablePath:process.env.EDEN_BROWSER_EXECUTABLE||undefined,args:["--no-sandbox"]});
  const page=await browser.newPage();
  const viewOld=async()=>{
   await page.locator(".nav-cta").click();
   await page.getByRole("button",{name:"查看旧构筑草稿",exact:true}).click();
   await page.getByRole("main",{name:"世界构筑工作台"}).waitFor();
  };
  const retire=await fetch(origin+"/api/worlds/construction",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({task_id:randomBytes(16).toString("hex"),prompt:"不应再启动七阶段"})});
  assert.equal(retire.status,410);
  const start=async prompt=>{
   const id=randomBytes(16).toString("hex");
   const response=await fetch(origin+"/api/__fixture__/retained-wcs",{method:"POST",
     headers:{"Content-Type":"application/json"},body:JSON.stringify({task_id:id,prompt})});
   assert.equal(response.status,200,await response.text());
   await page.goto(url);
   await page.evaluate(id=>localStorage.setItem("eden-wcs-task",id),id);
   await viewOld();
   return id;
  };
  for(const [index,[genre,title,role,speaker,building,room]] of cases.entries()){
   const id=await start(genre+"：以"+role+"开始");
   const path="/api/worlds/construction/"+id;
   if(index===0){
    await page.reload();
    await viewOld();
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
   await page.getByText(/必需：迁移意识.*尚未匹配本地机制/).waitFor();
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
   // Same reviewed resource/rule contract, genre-specific labels only.
   const resources=["工作资源","政务资源","修炼资源","活动资源","能源储备"];
   const actions=["办理经营事务","办理政务","修习功法","组织活动","维护设备"];
   const resource=resources[index], action=actions[index], secret="UI07_PRIVATE_"+index;
   Object.assign(edited.world_bible.mechanics,{version:1,
      attributes:{ui07_resource:{kind:"integer",label:resource,default:2,minimum:0,maximum:5}},
      actions:{ui07_work:{label:action,minutes:10,costs:[{role:"actor",attribute:"ui07_resource",op:"add",value:-2}]}}});
   edited.world_bible.characters.find(c=>c.id==="mentor").secret=secret;
   await editor.fill(JSON.stringify(edited));
   await page.getByRole("button",{name:"生成修订版（不保存）"}).click();
   await page.getByRole("heading",{name:"待审核 · 第 2 版"}).waitFor();
   await page.getByText(/必需：迁移意识.*尚未匹配本地机制/).waitFor();
   await page.getByText(/当前审核版本开局预检：1 项行动通过绑定检查/).waitFor();
   if(index===0){await page.reload();await viewOld();await page.getByRole("button",{name:"进入统一审核"}).click();await page.getByRole("heading",{name:"待审核 · 第 2 版"}).waitFor();}
   assert.equal((await read("/api/sessions")).sessions.length,index);
   const [blocked]=await Promise.all([
    page.waitForResponse(r=>r.url().includes("/api/worlds/review/")&&r.url().endsWith("/confirm")&&r.request().method()==="POST"),
    page.getByRole("button",{name:/确认第 2 版并创建新存档/}).click(),
   ]);
   const rejection=await blocked.json();
   assert.equal(blocked.status(),409,JSON.stringify(rejection));
   assert.equal(rejection.detail.code,"required_gameplay_missing");
   assert.equal((await read("/api/sessions")).sessions.length,index);
   await page.getByRole("region",{name:"缺失的必需玩法"}).getByText("迁移意识",{exact:true}).waitFor();
   const [confirmed]=await Promise.all([
    page.waitForResponse(r=>r.url().includes("/api/worlds/review/")&&r.url().endsWith("/confirm")&&r.request().method()==="POST"),
    page.getByRole("button",{name:/仍开局（接受缺失玩法）/}).click(),
   ]);
   assert.equal(confirmed.status(),200,await confirmed.text());
   assert.equal(confirmed.request().postDataJSON().accept_missing_required,true);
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
   const sid=saved.session_id??sessions.find(s=>s.world_title===title).session_id;
   const savePath="/api/sessions/"+sid;
   const before=saved.world_state;
   assert.equal(before.entity_attributes["character:hero"].ui07_resource,2);
   assert.equal(await page.locator("html").getAttribute("data-eden-theme"),"light");
   const nav=page.getByRole("navigation",{name:"游戏导航"});
   const panel=page.getByRole("complementary",{name:"世界信息面板"});
   await nav.getByRole("button",{name:"人物档案",exact:true}).click();
   const dossier=panel.locator(".ui-info-card").filter({hasText:speaker});
   await dossier.locator("summary").waitFor();
   await dossier.locator("summary").click();
   assert.equal(await panel.getByText(secret,{exact:true}).count(),0);
   await page.getByRole("button",{name:"游戏设置",exact:true}).click();
   await page.getByLabel("信息模式",{exact:true}).selectOption("all");
   await page.getByLabel("布局",{exact:true}).selectOption("management");
   await page.getByLabel("主题",{exact:true}).selectOption("dark");
   await page.getByRole("button",{name:"← 返回游戏"}).click();
   await nav.getByRole("button",{name:"人物档案",exact:true}).click();
   await dossier.locator("summary").waitFor();
   if(await dossier.evaluate(el=>!el.open))await dossier.locator("summary").click();
   await panel.getByText(secret,{exact:true}).waitFor();
   await page.getByRole("button",{name:"游戏设置",exact:true}).click();
   await page.getByLabel("信息模式",{exact:true}).selectOption("known");
   await page.getByLabel("布局",{exact:true}).selectOption("balanced");
   await page.getByLabel("主题",{exact:true}).selectOption("light");
   await page.getByRole("button",{name:"← 返回游戏"}).click();
   await nav.getByRole("button",{name:"组织势力",exact:true}).click();
   await page.getByRole("region",{name:"政治权力网络"}).waitFor();
   await page.getByLabel("制度对象").selectOption("organization:guild");
   await nav.getByRole("button",{name:"经济权益",exact:true}).click();
   await page.getByRole("region",{name:"经济历史趋势"}).waitFor();
   await page.getByLabel("制度对象").selectOption("rights:charter");
   await nav.getByRole("button",{name:"关系",exact:true}).count().then(async n=>{if(!n)await nav.getByRole("button",{name:"人物档案",exact:true}).click();});
   await nav.getByRole("button",{name:"关系",exact:true}).click();
   await panel.locator(".ui-network").waitFor();
   await nav.getByRole("button",{name:"目标任务",exact:true}).click();
   await page.getByLabel("任务状态筛选").waitFor();
   await nav.getByRole("button",{name:"主动行动",exact:true}).click();
   const rule=page.locator(".ui-playable").getByRole("button",{name:new RegExp(action)});
   await rule.waitFor();
   assert.deepEqual((await read(savePath)).world_state,before);
   await rule.click();
   await page.getByRole("article",{name:"规则行动预览"}).waitFor();
   const accept=async(button,revision)=>{
      const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith(savePath+"/turns")&&r.request().method()==="POST"),button.click()]);
      assert.equal(response.status(),200,await response.text());
      const result=await response.json();
      assert.equal(result.world_state.turn_index,revision);
      assert.deepEqual((await read(savePath)).world_state,result.world_state);
      return result;
   };
   const worked=await accept(page.getByRole("button",{name:"执行规则行动",exact:true}),1);
   assert.equal(worked.world_state.entity_attributes["character:hero"].ui07_resource,0);
   assert.ok(worked.world_state.events.some(e=>e.id==="turn-1-rule-ui07_work"));
   await page.locator(".ui-turn-receipt").waitFor();
   await nav.getByRole("button",{name:"结算记录",exact:true}).click();
   await page.getByRole("heading",{name:"URE 真实结算记录"}).waitFor();
   await nav.getByRole("button",{name:"主动行动",exact:true}).click();
   await page.getByLabel("等待分钟数").fill("15");
   const waited=await accept(page.getByRole("button",{name:"等待",exact:true}),2);
   assert.equal((waited.world_state.day_index-worked.world_state.day_index)*1440+waited.world_state.minute_of_day-worked.world_state.minute_of_day,15);
   await nav.getByRole("button",{name:"世界地图",exact:true}).click();
   const moved=await accept(page.locator(".ui-map-travel").filter({hasText:"一层"}),3);
   assert.equal(moved.world_state.current_location_id,"floor");
   assert.equal((moved.world_state.day_index-waited.world_state.day_index)*1440+moved.world_state.minute_of_day-waited.world_state.minute_of_day,45);
   await nav.getByRole("button",{name:"消息中心",exact:true}).click();
   await nav.getByRole("button",{name:"对白历史",exact:true}).click();
   await page.locator('[aria-label="对白历史"]').getByText("第 3 回合 · 时间与移动",{exact:true}).waitFor();
   await page.reload();
   await page.getByRole("button",{name:"继续游戏",exact:true}).click();
   await page.locator(".world-state-location").getByText("一层",{exact:true}).waitFor();
   assert.deepEqual((await read(savePath)).world_state,moved.world_state);
   console.log("UI07 genre passed: "+genre+"; reviewed creation, privacy, institutions, actual rule, wait, movement, history, reload; turns=3");
  }
  const stopped=await start("现代企业：预算中断");
  await page.getByRole("button",{name:"丢弃构筑"}).waitFor({timeout:30000});
  const task=await read("/api/worlds/construction/"+stopped);
  assert.equal(task.status,"budget_stopped");assert.equal(task.budget.charges.length,3);assert.equal(task.stages[2].status,"completed");
  assert.equal(await page.getByRole("button",{name:"进入统一审核"}).count(),0);
  await page.reload();
  await viewOld();
  await page.getByRole("button",{name:"丢弃构筑"}).click();
  await page.locator(".nav-cta").waitFor();
  assert.equal((await read("/api/worlds/construction/"+stopped)).status,"discarded");
  assert.equal((await read("/api/sessions")).sessions.length,5);

  // Ordinary new-world entry cannot call a generation or assistant route.
  const traffic=[];
  page.on("request", request=>traffic.push(new URL(request.url()).pathname));
  await page.locator(".nav-cta").click();
  await page.getByLabel("初始身份",{exact:true}).fill("经办人");
  await page.getByRole("textbox").first().fill("普通本地蓝图");
  await page.getByRole("button",{name:/构筑世界档案/}).click();
  await page.getByRole("heading",{name:"待审核 · 第 1 版"}).waitFor();
  await page.getByRole("button",{name:/确认第 1 版并创建新存档/}).click();
  await page.getByText("本机自动存档已开启",{exact:true}).waitFor();
  assert.equal(traffic.filter(p=>p.includes("/assistant")||p.includes("/construction")).length,0);
  await page.goto(url);
  await page.getByRole("button",{name:"聊着构筑（可选）",exact:true}).click();
  await page.getByLabel("构筑助手设定").fill("经办官先读粮簿，再议赈务。");
  await page.getByRole("button",{name:"准备本地草稿（免费）",exact:true}).click();
  await page.getByLabel("构筑助手消息").fill("明确需要开会，改成助手机构小档");
  await page.getByLabel(/同意发送这次请求/).check();
  await page.getByRole("button",{name:"发送给构筑助手",exact:true}).click();
  await page.getByRole("button",{name:"采纳这项草稿修改",exact:true}).click();
  await page.getByText("08:05 会议可用").or(page.getByText("8:05 会议可用")).waitFor();
  await page.getByRole("button",{name:"预览并审核开局",exact:true}).click();
  await page.getByRole("button",{name:/确认第 2 版并创建新存档/}).click();
  await page.getByText("本机自动存档已开启",{exact:true}).waitFor();
  const newSave=(await read("/api/sessions")).sessions.find(s=>s.world_title==="助手机构小档");
  assert.ok(newSave);
  await page.getByRole("button",{name:"遇到问题",exact:true}).click();
  await page.getByLabel("描述你的问题").fill("帮我找去案牍房的路");
  await page.getByLabel(/同意发送这次请求/).check();
  await page.getByRole("button",{name:"查看卡点",exact:true}).click();
  assert.equal((await read("/api/sessions/"+newSave.session_id)).turn_count,0);
  await page.getByRole("button",{name:/确认前往案牍房/}).click();
  await page.getByText(/已到达案牍房.*turn-1-ui-action-1/).waitFor();
  const verified=await read("/api/sessions/"+newSave.session_id);
  assert.equal(verified.turn_count,1);
  assert.equal(verified.world_state.current_location_id,"archive");
  await page.getByRole("button",{name:"关闭求助",exact:true}).click();
  await page.locator(".world-state-location").getByText("案牍房",{exact:true}).waitFor();
  console.log("Optional blueprint chat and in-game helper: normal entry no assistant, saved movement receipt verified.");
 }catch(e){throw new Error(e.stack+"\nBackend:\n"+output);}
 finally{
  if(oldBase===undefined)delete process.env.VITE_API_BASE_URL;else process.env.VITE_API_BASE_URL=oldBase;
  if(oldUse===undefined)delete process.env.VITE_USE_LOCAL_API;else process.env.VITE_USE_LOCAL_API=oldUse;
  await browser?.close();await server?.close();
  if(backend&&backend.exitCode===null){const closed=once(backend,"exit");backend.kill();await Promise.race([closed,delay(3000)]);if(backend.exitCode===null&&backend.signalCode===null)backend.kill("SIGKILL");}
 }
});
