import assert from "node:assert/strict";
import test from "node:test";
import {readFile} from "node:fs/promises";
import ts from "typescript";
const load=async(name,replace={})=>{
 let source=await readFile(new URL("../src/lib/"+name+".ts",import.meta.url),"utf8");
 for(const [a,b] of Object.entries(replace))source=source.replace(a,b);
 return "data:text/javascript;base64,"+Buffer.from(ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText).toString("base64");
};
const url=await load("playerVisibleEvents");
const lib=await import(await load("uiInformation",{"./playerVisibleEvents":url}));
const world={protagonist_name:"主角",world_bible:{characters:[{id:"p",name:"主角"},{id:"npc",name:"乙",secret:"SECRET",personality:["PRIVATE"]},{id:"remote",name:"陌生人",secret:"REMOTE"}],mechanics:{attributes:{money:{label:"钱",unit:"coin"}}}}};
const state={current_location_id:"here",events:[{id:"private",turn_index:1,summary:"PRIVATE_EVENT",known_by_character_ids:["npc"],participant_character_ids:["remote"]},{id:"known",turn_index:2,summary:"KNOWN_EVENT",known_by_character_ids:["p"],participant_character_ids:["npc"]}],npc_presence:[{character_id:"npc",location_id:"here",activity:"观察"}],relationships:[],entity_attributes:{"character:p":{money:10},"character:npc":{money:99}},npc_memories:[{character_id:"npc",content:"PRIVATE_MEMORY"}],tasks:[{id:"mine",title:"own",owner_character_ids:["p"],related_event_ids:["known","private"]},{id:"hidden",title:"HIDDEN_TASK",owner_character_ids:["npc"],related_event_ids:["private"]}]};
test("hidden mode excludes private profiles, private tasks, private evidence and attributes; toggle never changes source",()=>{
 const before=structuredClone(state);
 const known=()=>JSON.stringify([lib.visibleCharacters(world,state,false),lib.visibleTasks(world,state,false),lib.eventProjection(world,state,false),lib.ownAttributes(world,state)]);
 for(const word of ["SECRET","PRIVATE","REMOTE","陌生人","HIDDEN_TASK","99"])assert.ok(!known().includes(word),word);
 const full=JSON.stringify([lib.visibleCharacters(world,state,true),lib.visibleTasks(world,state,true),lib.eventProjection(world,state,true)]);
 for(const word of ["SECRET","PRIVATE_MEMORY","PRIVATE_EVENT","REMOTE","HIDDEN_TASK","99"])assert.ok(full.includes(word),word);
 assert.ok(!known().includes("SECRET"));assert.deepEqual(state,before);
});
