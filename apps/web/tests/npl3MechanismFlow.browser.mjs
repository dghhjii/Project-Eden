import assert from "node:assert/strict";
import test from "node:test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createServer } from "vite";

const apiDir=fileURLToPath(new URL("../../api/",import.meta.url));
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const clock=state=>(state.day_index-1)*1440+state.minute_of_day;

test("NPL3 live browser: design, auto-action, scoped persona, pause, reload and actual rewind",{timeout:120000},async()=>{
  let backend,server,browser,output="";
  const previousBase=process.env.VITE_API_BASE_URL,previousUse=process.env.VITE_USE_LOCAL_API;
  process.env.VITE_API_BASE_URL="";
  process.env.VITE_USE_LOCAL_API="true";
  try{
    backend=spawn(process.env.PYTHON||"python",["-u","tests/npl3_browser_backend.py"],{
      cwd:apiDir,env:{...process.env,PYTHONPATH:apiDir},stdio:["ignore","pipe","pipe"]
    });
    backend.stdout.on("data",data=>{output+=data});
    backend.stderr.on("data",data=>{output+=data});
    let origin;
    for(let i=0;i<200;i++){
      assert.equal(backend.exitCode,null,output);
      const match=output.match(/NPL3_BROWSER_PORT=(\d+)/);
      if(match){
        origin="http://127.0.0.1:"+match[1];
        if(await fetch(origin+"/api/health").then(r=>r.ok).catch(()=>false))break;
      }
      await delay(100);
    }
    assert.ok(origin,output);
    const read=async path=>{
      const r=await fetch(origin+path);
      assert.equal(r.status,200,path);
      return r.json();
    };
    const [summary]=(await read("/api/sessions")).sessions;
    const path="/api/sessions/"+summary.session_id;
    const before=await read(path);
    server=await createServer({logLevel:"error",server:{
      host:"127.0.0.1",port:0,strictPort:true,proxy:{"/api":{target:origin,changeOrigin:true}}
    }});
    await server.listen();
    const url="http://127.0.0.1:"+server.httpServer.address().port;
    browser=await chromium.launch({headless:true,args:["--no-sandbox"]});
    let page=await browser.newPage();
    const enter=async()=>{
      await page.goto(url);
      await page.getByRole("button",{name:"继续故事"}).click();
      await page.getByText("本机自动存档已开启",{exact:true}).waitFor();
      await page.getByText("自定义机制 / 金手指",{exact:true}).click();
    };
    await enter();
    const panel=()=>page.locator("details").filter({has:page.locator("summary").getByText("自定义机制 / 金手指",{exact:true})}).first();
    const p=panel();
    await p.getByText("设计机制（先审核，再确认）",{exact:true}).waitFor();
    await p.getByLabel("机制标识").fill("auto-study");
    await p.getByLabel("自然语言需求").fill("自动选择练习");
    await p.getByText("表现方式与知情范围",{exact:true}).click();
    await p.getByLabel("显示名称").fill("青羽");
    await p.getByLabel("表现方式",{exact:true}).selectOption("persona");
    await p.getByLabel("语气").selectOption("warm");
    await p.getByLabel("知情范围").selectOption("selected");
    await p.getByLabel("米拉",{exact:true}).check();

    const preview=async()=>{
      const [r]=await Promise.all([page.waitForResponse(r=>r.url().endsWith(path+"/mechanisms/design")),
        p.getByRole("button",{name:"生成待确认配置"}).click()]);
      assert.equal(r.status(),200,await r.text());
      const data=await r.json();
      assert.equal(data.offer.configuration.authority,"automation");
      assert.deepEqual(data.offer.configuration.presentation.recipients,["mira"]);
      await p.getByRole("button",{name:"确认配置",exact:true}).waitFor();
      assert.deepEqual((await read(path)).world_state,before.world_state);
      return data;
    };
    const first=await preview();
    await p.getByRole("button",{name:"放弃（不执行）"}).click();
    assert.deepEqual((await read(path)).world_state,before.world_state);
    const acceptedOffer=await preview();
    const turn=async button=>{
      const [r]=await Promise.all([page.waitForResponse(r=>r.url().endsWith(path+"/turns") && r.request().method()==="POST"),
        button.click()]);
      assert.equal(r.status(),200,await r.text());
      return r.json();
    };
    const confirmed=await turn(p.getByRole("button",{name:"确认配置",exact:true}));
    assert.equal(confirmed.world_state.turn_index,before.world_state.turn_index+1);
    assert.deepEqual(confirmed.world_state.entity_attributes,before.world_state.entity_attributes);
    await p.getByRole("button",{name:"设置回档锚点",exact:true}).waitFor();
    const anchorBefore=await read(path);
    const anchored=await turn(p.getByRole("button",{name:"设置回档锚点",exact:true}));
    assert.deepEqual(anchored.world_state,anchorBefore.world_state);
    assert.deepEqual(anchored.rewind_history,anchorBefore.history);
    await p.getByText(/锚点：第 1 回合/).waitFor();
    await p.getByRole("button",{name:"使用",exact:true}).waitFor();
    const result=await turn(p.getByRole("button",{name:"使用",exact:true}));
    assert.equal(result.world_state.turn_index,confirmed.world_state.turn_index+1);
    assert.equal(clock(result.world_state)-clock(confirmed.world_state),15);
    assert.equal(result.world_state.entity_attributes["character:hero"].skill,1);
    const receipt=result.world_state.events.find(e=>e.actor_ref?.id==="live-auto-study" && /^npl3-[a-f0-9]{48}$/.test(e.id));
    const disclosure=result.world_state.events.find(e=>e.id.startsWith("npl3-public-"));
    assert.ok(receipt && disclosure);
    assert.deepEqual(receipt.known_by_character_ids,["hero"]);
    assert.deepEqual(disclosure.known_by_character_ids,["hero","mira"]);
    assert.ok(result.turn.narration.includes("青羽"));
    assert.deepEqual((await read(path)).world_state,result.world_state);
    await p.getByRole("button",{name:"暂停",exact:true}).waitFor();
    const paused=await turn(p.getByRole("button",{name:"暂停",exact:true}));
    await p.getByRole("button",{name:"恢复",exact:true}).waitFor();
    assert.equal(await p.getByRole("button",{name:"使用",exact:true}).count(),0);
    assert.notEqual(first.offer.command,acceptedOffer.offer.command);
    await page.close();
    page=await browser.newPage();
    await enter();
    await panel().getByRole("button",{name:"恢复",exact:true}).waitFor();
    assert.equal(await panel().getByRole("button",{name:"使用",exact:true}).count(),0);
    assert.deepEqual((await read(path)).world_state,paused.world_state);
    await panel().getByRole("button",{name:"回溯至锚点",exact:true}).waitFor();
    // Rewind is destructive, so declining must not submit any saved change.
    page.once("dialog",dialog=>dialog.dismiss());
    await panel().getByRole("button",{name:"回溯至锚点",exact:true}).click();
    assert.deepEqual((await read(path)).world_state,paused.world_state);
    page.once("dialog",dialog=>dialog.accept());
    const restored=await turn(panel().getByRole("button",{name:"回溯至锚点",exact:true}));
    assert.deepEqual(restored.world_state,anchorBefore.world_state);
    assert.deepEqual(restored.rewind_history,anchorBefore.history);
    const stored=await read(path);
    assert.deepEqual(stored.history,anchorBefore.history);
    assert.deepEqual(stored.current_turn,anchorBefore.current_turn);
    await panel().getByRole("button",{name:"使用",exact:true}).waitFor();
    await panel().getByText(/剩余回档 0 次/).waitFor();
    assert.equal(await panel().getByRole("button",{name:"回溯至锚点",exact:true}).count(),0);
    const replayed=await turn(panel().getByRole("button",{name:"使用",exact:true}));
    assert.equal(replayed.world_state.turn_index,anchorBefore.world_state.turn_index+1);
    assert.equal(replayed.world_state.entity_attributes["character:hero"].skill,1);
    assert.deepEqual((await read(path)).world_state,replayed.world_state);
  }catch(error){
    throw new Error("NPL3 browser flow failed: "+error.stack+"\nBackend output:\n"+output);
  }finally{
    if(previousBase===undefined)delete process.env.VITE_API_BASE_URL;else process.env.VITE_API_BASE_URL=previousBase;
    if(previousUse===undefined)delete process.env.VITE_USE_LOCAL_API;else process.env.VITE_USE_LOCAL_API=previousUse;
    await browser?.close();
    await server?.close();
    if(backend&&backend.exitCode===null){
      const closed=once(backend,"exit");backend.kill();
      await Promise.race([closed,delay(3000)]);
      if(backend.exitCode===null&&backend.signalCode===null)backend.kill("SIGKILL");
    }
  }
});
