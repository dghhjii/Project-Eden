import assert from "node:assert/strict";
import test from "node:test";
import {readFile} from "node:fs/promises";
import ts from "typescript";
const source=await readFile(new URL("../src/lib/dialogueReview.ts",import.meta.url),"utf8");
const mod=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}});
const {matchingActions,sceneText}=await import("data:text/javascript;base64,"+Buffer.from(mod.outputText).toString("base64"));

test("finance warning remains available without occupying the narration slot",()=>{
 const note="（人物说法和剧情中的付款描述不等于已结算资金；实际金额以本地回执与账户为准。）";
 assert.deepEqual(sceneText(note),{narration:"",caution:note});
 assert.deepEqual(sceneText("她略作停顿。\n\n"+note),{narration:"她略作停顿。",caution:note});
 assert.deepEqual(sceneText(""),{narration:"",caution:""});
});
test("only admitted actions with an exact term can be highlighted for a subscription",()=>{
 const actions=["subscribe","withdraw","other","missing"].map(command=>({command,group:"权益交易"}));
 const terms=actions.slice(0,3).map(({command},i)=>({command,withdraw:i===1,operation:i===2?"收益分配":"增发"}));
 const catalogue={actions,terms};
 assert.deepEqual(matchingActions("建议增资。","economy",catalogue),[actions[0]]);
 assert.deepEqual(matchingActions("讨论分红","economy",catalogue),[actions[2]]);
 assert.deepEqual(matchingActions("建议增资。","organizations",catalogue),[]);
 assert.deepEqual(matchingActions("凭空签署","economy",catalogue),[]);
 assert.deepEqual(matchingActions("提议召开会议","organizations",{actions:[{group:"组织管理",label:"召开会议"}],terms:[]}).length,1);
});
