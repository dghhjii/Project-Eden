import assert from "node:assert/strict";
import test from "node:test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createServer } from "vite";

test("legacy recovery UI separates review, upgrade, real rest and reload", {timeout:90000}, async()=>{
 const api=fileURLToPath(new URL("../../api/",import.meta.url));
 const oldBase=process.env.VITE_API_BASE_URL,oldUse=process.env.VITE_USE_LOCAL_API;
 process.env.VITE_API_BASE_URL=""; process.env.VITE_USE_LOCAL_API="true";
 const delay=ms=>new Promise(r=>setTimeout(r,ms));
 let backend,server,browser,log="";
 try{
  backend=spawn(process.env.PYTHON||"python",["-u","tests/legacy_recovery_browser_backend.py"],
      {cwd:api,env:{...process.env,PYTHONPATH:api},stdio:["ignore","pipe","pipe"]});
  backend.stdout.on("data",d=>log+=d); backend.stderr.on("data",d=>log+=d);
  let origin=null;
  for(let i=0;i<150;i++){
   assert.equal(backend.exitCode,null,log);
   const match=log.match(/RECOVERY_BROWSER_PORT=(\d+)/);
   if(match){
    const candidate="http://127.0.0.1:"+match[1];
    if(await fetch(candidate+"/api/health").then(r=>r.ok).catch(()=>false)){origin=candidate;break;}
   }
   await delay(100);
  }
  assert.ok(origin,log);
  const read=async path=>{const res=await fetch(origin+path);assert.equal(res.status,200,await res.clone().text());return res.json();};
  const {sessions:[summary]}=await read("/api/sessions");
  const savePath="/api/sessions/"+summary.session_id;
  const before=await read(savePath);
  server=await createServer({logLevel:"error",server:{host:"127.0.0.1",port:0,strictPort:true,proxy:{"/api":{target:origin}}}});
  await server.listen();
  browser=await chromium.launch({headless:true,args:["--no-sandbox"]});
  const page=await browser.newPage();
  await page.goto("http://127.0.0.1:"+server.httpServer.address().port);
  await page.getByRole("button",{name:"检查旧档恢复行动"}).click();
  await page.getByLabel("旧档恢复行动审核").waitFor();
  assert.deepEqual(await read(savePath),before);
  await page.getByRole("button",{name:"不升级"}).click();
  assert.deepEqual(await read(savePath),before);
  await page.getByRole("button",{name:"检查旧档恢复行动"}).click();
  await page.getByRole("button",{name:"确认添加休整行动"}).click();
  await page.getByText("已添加新行动。",{exact:false}).waitFor();
  const upgraded=await read(savePath);
  assert.equal(upgraded.world.id,before.world.id);
  assert.equal(upgraded.turn_count,before.turn_count);
  assert.deepEqual(upgraded.world_state,before.world_state);
  assert.ok(upgraded.world.world_bible.mechanics.actions.wcr_recover_energy);
  await page.getByRole("button",{name:"继续故事",exact:true}).click();
  await page.getByRole("navigation",{name:"游戏导航"}).getByRole("button",{name:"主动行动",exact:true}).click();
  await page.locator(".ui-playable").getByRole("button",{name:/休整恢复精力/}).click();
  await page.getByRole("button",{name:"执行规则行动",exact:true}).click();
  for(let i=0;i<100&&(await read(savePath)).turn_count!==1;i++) await delay(50);
  const played=await read(savePath);
  assert.equal(played.turn_count,1);
  assert.equal(played.world_state.entity_attributes["character:hero"].energy,5);
  await page.reload();
  await page.getByRole("button",{name:"继续游戏",exact:true}).click();
  await page.getByText("本机自动存档已开启",{exact:true}).waitFor();
  assert.deepEqual((await read(savePath)).world_state,played.world_state);
 }catch(error){throw new Error(error.stack+"\nBackend:\n"+log);}
 finally{
  if(oldBase===undefined)delete process.env.VITE_API_BASE_URL;else process.env.VITE_API_BASE_URL=oldBase;
  if(oldUse===undefined)delete process.env.VITE_USE_LOCAL_API;else process.env.VITE_USE_LOCAL_API=oldUse;
  await browser?.close(); await server?.close();
  if(backend&&backend.exitCode===null){const closed=once(backend,"exit");backend.kill();await Promise.race([closed,delay(2000)]);}
 }
});
