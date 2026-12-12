import assert from "node:assert/strict";
import test from "node:test";
import {spawn} from "node:child_process";
import {once} from "node:events";
import {fileURLToPath} from "node:url";
import {chromium} from "playwright";
import {createServer} from "vite";

const apiDir=fileURLToPath(new URL("../../api/",import.meta.url));
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));

test("UWE live browser reads authorized saved evolution facts after a real turn", {timeout:120000},async()=>{
  let backend,server,browser,output="";
  const previousBase=process.env.VITE_API_BASE_URL,previousUse=process.env.VITE_USE_LOCAL_API;
  process.env.VITE_API_BASE_URL="";
  process.env.VITE_USE_LOCAL_API="true";
  try {
    backend=spawn(process.env.PYTHON||"python",["-u","tests/uwe_browser_backend.py"],{
      cwd:apiDir,env:{...process.env,PYTHONPATH:apiDir},stdio:["ignore","pipe","pipe"]});
    backend.stdout.on("data",data=>output+=data);
    backend.stderr.on("data",data=>output+=data);
    let origin;
    for(let i=0;i<200;i++){
      assert.equal(backend.exitCode,null,output);
      const match=output.match(/UWE_BROWSER_PORT=(\d+)/);
      if(match){
        origin="http://127.0.0.1:"+match[1];
        if(await fetch(origin+"/api/health").then(r=>r.ok).catch(()=>false))break;
      }
      await delay(100);
    }
    assert.ok(origin,output);
    const read=async path=>{
      const response=await fetch(origin+path);
      assert.equal(response.status,200,await response.clone().text());
      return response.json();
    };
    const [saved]=(await read("/api/sessions")).sessions;
    const path="/api/sessions/"+saved.session_id;
    const before=await read(path+"/mechanisms");
    assert.equal(before.revision,1);
    assert.equal(before.world_evolution[0].facts.population,100);
    assert.equal(before.world_evolution[0].facts.credit_balance,12);
    server=await createServer({logLevel:"error",server:{host:"127.0.0.1",port:0,strictPort:true,
      proxy:{"/api":{target:origin,changeOrigin:true}}}});
    await server.listen();
    const url="http://127.0.0.1:"+server.httpServer.address().port;
    browser=await chromium.launch({headless:true,args:["--no-sandbox"]});
    const page=await browser.newPage();
    const show=async balance=>{
      await page.goto(url);
      await page.getByRole("button",{name:"继续故事"}).click();
      await page.getByRole("button",{name:"世界演化",exact:true}).click();
      assert.equal(await page.locator(".game-shell").evaluate(el=>el.classList.contains("ui-workspace-active")),true);
      const panel=page.getByRole("region",{name:"世界演化"});
      await panel.getByText("聚合人口：100",{exact:true}).waitFor();
      await panel.getByText("本组织贷款余额："+balance,{exact:true}).waitFor();
      const credit=page.locator(".ui-info-card").filter({hasText:"信贷与担保"});
      await credit.getByText("实际余额",{exact:true}).waitFor();
      await credit.getByText(String(balance),{exact:true}).waitFor();
      assert.equal(await panel.getByText("基本生活物资缺口：50",{exact:true}).count(),1);
      assert.equal(await panel.getByText(/^cash：|^stock：/).count(),0);
      const history=page.getByRole("region",{name:"经济历史趋势"});
      await history.getByText("贷款余额："+(balance===12?"0":"12")+" → "+balance,{exact:true}).waitFor();
      await page.getByRole("region",{name:"技术依赖网络"}).getByText("暂无授权可见的技术项目。").waitFor();
      assert.equal((await read(path)).world_state.turn_index,balance===12?1:2);
    };
    await show(12);
    // Actual saved HTTP turn on the isolated API. No intercept/mock response.
    const next=await fetch(origin+path+"/turns",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({player_action:`界面行动 ${before.revision} 等待 15`,request_id:"uwe-browser-next",director_preference:"no_intervention"})});
    assert.equal(next.status,200,await next.clone().text());
    assert.equal((await next.json()).execution_status,"accepted");
    const after=await read(path+"/mechanisms");
    assert.equal(after.revision,2);
    assert.equal(after.world_evolution[0].facts.credit_balance,5);
    await show(5);
  }catch(error){
    throw new Error("UWE live browser failed: "+error.stack+"\nBackend output:\n"+output);
  }finally{
    if(previousBase===undefined)delete process.env.VITE_API_BASE_URL;else process.env.VITE_API_BASE_URL=previousBase;
    if(previousUse===undefined)delete process.env.VITE_USE_LOCAL_API;else process.env.VITE_USE_LOCAL_API=previousUse;
    await browser?.close();
    await server?.close();
    if(backend&&backend.exitCode===null){
      const closed=once(backend,"exit");backend.kill();
      await Promise.race([closed,delay(3000)]);
    }
  }
});
