import assert from "node:assert/strict";
import test from "node:test";
import {spawn} from "node:child_process";
import {once} from "node:events";
import {readFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import {chromium} from "playwright";
import {createServer} from "vite";

const apiDir=fileURLToPath(new URL("../../api/",import.meta.url));
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));

test("F11 real browser: five roles, durable NPCs, image fallback, player selection and upload", {timeout:120000}, async()=>{
  let backend,server,browser,output="";
  const previousBase=process.env.VITE_API_BASE_URL,previousUse=process.env.VITE_USE_LOCAL_API;
  process.env.VITE_API_BASE_URL="";process.env.VITE_USE_LOCAL_API="true";
  try{
    backend=spawn(process.env.PYTHON||"python",["-u","tests/f11_browser_backend.py"],{
      cwd:apiDir,env:{...process.env,PYTHONPATH:apiDir},stdio:["ignore","pipe","pipe"]});
    backend.stdout.on("data",data=>{output+=data;});backend.stderr.on("data",data=>{output+=data;});
    let origin;
    for(let i=0;i<200;i++){
      assert.equal(backend.exitCode,null,output);
      const match=output.match(/F11_BROWSER_PORT=(\d+)/);
      if(match){origin="http://127.0.0.1:"+match[1];if(await fetch(origin+"/api/health").then(r=>r.ok).catch(()=>false))break;}
      await delay(100);
    }
    assert.ok(origin,output);assert.equal((await fetch(origin+"/api/health")).status,200);
    const read=async path=>{const r=await fetch(origin+path);assert.equal(r.status,200,path);return r.json();};
    const [summary]=(await read("/api/sessions")).sessions;
    const session="/api/sessions/"+summary.session_id;
    const before=(await read(session)).world_state;
    server=await createServer({logLevel:"error",server:{host:"127.0.0.1",port:0,strictPort:true,proxy:{
      "/api":{target:origin,changeOrigin:true},
      "/assets/eden-pack/full-portraits/":{target:origin,changeOrigin:true}
    }}});
    await server.listen();
    const url="http://127.0.0.1:"+server.httpServer.address().port;
    browser=await chromium.launch({headless:true,args:["--no-sandbox"]});
    let page=await browser.newPage();
    const resume=async()=>{await page.goto(url);await page.getByRole("button",{name:"继续故事"}).click();await page.getByText("本机自动存档已开启",{exact:true}).waitFor();};
    await resume();
    const visualStage=page.locator('.scene-stage[data-visual-theme="shared"][data-background-state="fallback"]');
    await visualStage.waitFor();
    const fallbackPaint=await page.locator(".scene-stage .scene-background").evaluate(el=>getComputedStyle(el,"::before").backgroundImage);
    assert.notEqual(fallbackPaint,"none");
    const stage=()=>page.locator(".scene-stage .scene-character");
    assert.equal(await stage().count(),5);
    const speaker=()=>page.locator(".scene-stage .scene-character.is-speaking");
    assert.equal(await speaker().count(),1);
    assert.match(await speaker().getAttribute("aria-label"),/米拉/);
    await page.locator('.scene-stage [data-portrait-id="fixture_missing"] img[src$="/placeholders/male.png"]').waitFor();
    await page.waitForFunction(()=>document.querySelectorAll(".scene-stage [data-portrait-id]").length===4);
    const npcIds=await stage().evaluateAll(nodes=>nodes.map(n=>n.getAttribute("data-portrait-id")).filter(Boolean).sort());
    assert.deepEqual(npcIds,["fixture_a","fixture_b","fixture_c","fixture_missing"]);
    const dimmed=page.locator(".scene-stage .scene-character:not(.is-speaking) .scene-full-portrait");
    assert.equal(await dimmed.count(),4);
    for(const actor of await dimmed.all()){
      assert.equal(await actor.evaluate(el=>getComputedStyle(el).opacity),"0.55");
    }
    await page.getByRole("button",{name:"玩家外貌"}).click();
    const editor=()=>page.getByRole("dialog",{name:"玩家外貌编辑"});
    await editor().getByRole("button",{name:/fixture_c/}).click();
    await editor().getByRole("button",{name:"应用完整立绘"}).click();
    await editor().waitFor({state:"detached"});
    await page.locator('.scene-stage .scene-character[data-character-id="lyra"][data-portrait-id="fixture_c"] img').waitFor();
    assert.equal((await read(session+"/appearances/lyra")).profile.portraitId,"fixture_c");
    await page.getByRole("button",{name:"玩家外貌"}).click();
    const image=await readFile(new URL("../public/assets/eden-pack/full-portraits/placeholders/female.png",import.meta.url));
    await editor().getByLabel("自定义图片").setInputFiles({name:"test-only.png",mimeType:"image/png",buffer:image});
    await editor().getByLabel("自定义图片").setInputFiles({name:"invalid.png",mimeType:"image/png",buffer:Buffer.alloc(0)});
    await editor().getByRole("alert").waitFor();
    assert.equal(await editor().getByRole("button",{name:"应用完整立绘"}).isDisabled(),true);
    assert.equal((await read(session+"/appearances/lyra")).profile.portraitId,"fixture_c");
    await editor().getByLabel("自定义图片").setInputFiles({name:"test-only.png",mimeType:"image/png",buffer:image});
    await editor().getByRole("button",{name:"应用完整立绘"}).click();
    await editor().waitFor({state:"detached"});
    const uploaded=(await read(session+"/appearances/lyra")).profile;
    assert.equal(uploaded.source,"player-upload");assert.equal("png" in uploaded,false);
    const uploadedUrl=session+"/appearances/lyra/image/"+uploaded.portraitId;
    await page.locator('.scene-stage .scene-character[data-character-id="lyra"] img[src="'+uploadedUrl+'"]').waitFor();
    await page.waitForFunction(src=>[...document.images].some(i=>i.getAttribute("src")===src&&i.complete&&i.naturalWidth===512),uploadedUrl);
    assert.deepEqual((await read(session)).world_state,before);
    await page.close();page=await browser.newPage();await resume();
    await page.locator('.scene-stage .scene-character[data-character-id="lyra"] img[src="'+uploadedUrl+'"]').waitFor();
    await page.waitForFunction(()=>document.querySelectorAll(".scene-stage [data-portrait-id]").length===5);
    assert.deepEqual(await stage().evaluateAll(nodes=>nodes.filter(n=>n.getAttribute("data-character-id")!=="lyra").map(n=>n.getAttribute("data-portrait-id")).filter(Boolean).sort()),npcIds);
    assert.deepEqual((await read(session)).world_state,before);
  }catch(error){throw new Error("F11 browser flow failed: "+error.stack+"\nBackend output:\n"+output);}
  finally{
    if(previousBase===undefined)delete process.env.VITE_API_BASE_URL;else process.env.VITE_API_BASE_URL=previousBase;
    if(previousUse===undefined)delete process.env.VITE_USE_LOCAL_API;else process.env.VITE_USE_LOCAL_API=previousUse;
    await browser?.close();await server?.close();
    if(backend&&backend.exitCode===null){const closed=once(backend,"exit");backend.kill();await Promise.race([closed,delay(3000)]);if(backend.exitCode===null&&backend.signalCode===null)backend.kill("SIGKILL");}
  }
});
