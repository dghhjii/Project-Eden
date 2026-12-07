
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import test from "node:test";
import ts from "typescript";
const source = await readFile(new URL("../src/lib/portraitAssembly.ts", import.meta.url), "utf8");
const {outputText} = ts.transpileModule(source, {compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}});
const {parsePortraitManifest,assembleAppearance,resolvePortrait,changeOutfit,resolveBackground,editableParts,replaceAppearancePart,LAYERS} =
  await import("data:text/javascript;base64," + Buffer.from(outputText).toString("base64"));
const part=(id,layer,tags={})=>({id,layer,src:"/assets/eden-pack/portraits/"+id+".png",width:512,height:768,...tags});
const fixture=()=>({version:1,packVersion:"pilot-1",backgrounds:[],parts:[
  part("body_m","body",{bodies:["male"],skin:"skin_1"}),part("body_f","body",{bodies:["female"],skin:"skin_1"}),
  part("back","hair_back",{hairColor:"black"}),part("front","hair_front",{hairColor:"black"}),
  part("red","hair_front",{hairColor:"red"}),
  part("face_a","face",{skin:"skin_1"}),part("face_b","face",{skin:"skin_1"}),
  part("eyes","eyes",{variants:{happy:"/assets/eden-pack/portraits/happy.png",sad:"/assets/eden-pack/portraits/sad.png"}}),
  part("brows","eyebrows"),part("nose","nose"),part("mouth","mouth"),
  part("general","outfit",{bodies:["male","female"],theme:"modern"}),
  part("office","outfit",{bodies:["male","female"],theme:"modern",roles:["office"]})
]});
test("compatible independent selection is reproducible and order-independent",()=>{
  const m=parsePortraitManifest(fixture()), c={theme:"modern",body:"female",role:"office"};
  assert.ok(m);const p=assembleAppearance(m,c,12);assert.ok(p);
  assert.equal(p.parts.body,"body_f");assert.equal(p.parts.outfit,"office");assert.equal(p.parts.hair_front,"front");
  assert.deepEqual(assembleAppearance({...m,parts:[...m.parts].reverse()},c,12),p);
  assert.deepEqual(resolvePortrait(m,p,"neutral").map(l=>l.layer),LAYERS.slice(0,9));
  assert.equal(new Set(Array.from({length:40},(_,i)=>assembleAppearance(m,c,i).parts.face)).size,2);
});
test("expressions and outfit changes preserve identity; missing IDs fail closed",()=>{
  const m=parsePortraitManifest(fixture()),p=assembleAppearance(m,{theme:"modern"},9);
  const q=changeOutfit(m,p,{theme:"modern",role:"office"},10);
  assert.equal(q.parts.outfit,"office");assert.deepEqual({...q.parts,outfit:p.parts.outfit},p.parts);
  assert.equal(resolvePortrait(m,p,"smile").find(l=>l.layer==="eyes").src,"/assets/eden-pack/portraits/happy.png");
  assert.equal(resolvePortrait(m,p,"sad").find(l=>l.layer==="eyes").src,"/assets/eden-pack/portraits/sad.png");
  assert.equal(resolvePortrait(m,{...p,parts:{...p.parts,face:"missing"}},"neutral"),null);
  assert.equal(resolvePortrait(m,{...p,parts:{...p.parts,hair_front:"red"}},"neutral"),null);
  assert.equal(assembleAppearance(m,{theme:"scifi"},1),null);
});
test("manifest rejects traversal, external URL, wrong canvas, duplicate ID",()=>{
  for(const bad of [{src:"https://example.org/a.png"},{src:"/assets/eden-pack/portraits/../a.png"},
    {src:"/assets/eden-pack/portraits/%2e%2e/a.png"},{width:511},{id:"front"}]){
    const m=fixture();Object.assign(m.parts[0],bad);assert.equal(parsePortraitManifest(m),null);
  }
});
test("background selection uses theme and safe shared fallback",()=>{
  const m=fixture();const bg=(id,theme,locations)=>({id,theme,locations,width:1920,height:1080,src:"/assets/eden-pack/backgrounds/"+id+".webp"});
  m.backgrounds=[bg("office_bg","modern",["office"]),bg("city","modern"),bg("forest","shared")];
  const parsed=parsePortraitManifest(m);
  assert.equal(resolveBackground(parsed,"modern","office").id,"office_bg");
  assert.equal(resolveBackground(parsed,"modern","street").id,"city");
  assert.equal(resolveBackground(parsed,"scifi","bridge").id,"forest");
});

test("manual edit preserves other parts and rejects incompatible choices",()=>{
  const m=parsePortraitManifest(fixture()), c={theme:"modern",body:"female",role:"office"};
  const p=assembleAppearance(m,c,12);
  const next=replaceAppearancePart(m,p,c,"face",p.parts.face==="face_a"?"face_b":"face_a");
  assert.ok(next);assert.notEqual(next.parts.face,p.parts.face);
  assert.deepEqual({...next.parts,face:p.parts.face},p.parts);
  assert.equal(replaceAppearancePart(m,p,c,"hair_front","red"),null);
  assert.equal(replaceAppearancePart(m,p,c,"face",null),null);
  assert.equal(replaceAppearancePart(m,p,c,"body","body_m"),null);
  assert.deepEqual(editableParts(m,p,c,"outfit").map(x=>x.id),["office"]);
});
