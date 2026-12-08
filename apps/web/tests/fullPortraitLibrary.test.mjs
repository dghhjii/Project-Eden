import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {createHash} from "node:crypto";
import test from "node:test";
import ts from "typescript";
const source = await readFile(new URL("../src/lib/fullPortraitLibrary.ts", import.meta.url), "utf8");
const {outputText} = ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}});
const {parseFullPortraitManifest, chooseFullPortrait, resolveFullPortrait, isFullPortraitProfile, visiblePortraitPlans, previewPortrait} =
  await import("data:text/javascript;base64,"+Buffer.from(outputText).toString("base64"));

const entry = (id,sex="female",age="young") => ({id,sex,age,src:"/assets/eden-pack/full-portraits/"+sex+"/"+id+".png",width:512,height:768,sha256:createHash("sha256").update(id).digest("hex")});
const fixture = () => ({version:2,packVersion:"fixture-only",portraits:[entry("a"),entry("b"),entry("c","male"),entry("d","female","old")]});

test("catalogue rejects malformed and duplicated local entries",()=>{
  assert.ok(parseFullPortraitManifest(fixture()));
  for (const changes of [{src:"https://example.invalid/a.png"},{src:"/assets/eden-pack/full-portraits/male/a.png"},{sha256:"bad"},{width:511},{id:"../a"},{age:"child"}]) {
    const m=fixture();Object.assign(m.portraits[0],changes);
    assert.equal(parseFullPortraitManifest(m),null);
  }
  const m=fixture();m.portraits.push({...m.portraits[0]});assert.equal(parseFullPortraitManifest(m),null);
  const duplicateHash=fixture();duplicateHash.portraits[1].sha256=duplicateHash.portraits[0].sha256;
  assert.equal(parseFullPortraitManifest(duplicateHash),null);
  assert.equal(parseFullPortraitManifest({...fixture(),unexpected:true}),null);
  assert.equal(parseFullPortraitManifest({...fixture(),portraits:[]}),null);
});

test("least used choice filters sex and age; stable binding survives reordered and appended catalogue",()=>{
  const m=parseFullPortraitManifest(fixture());
  assert.equal(chooseFullPortrait(m,"female","young",new Map([["a",3]]),0).id,"b");
  const p={version:2,source:"catalog",portraitId:"a",packVersion:m.packVersion,sex:"female"};
  assert.equal(isFullPortraitProfile(p),true);
  assert.equal(resolveFullPortrait({...m,portraits:[entry("e"),...m.portraits.slice().reverse()]},p).id,"a");
  assert.equal(resolveFullPortrait({...m,portraits:[]},p),null);
  assert.equal(p.portraitId,"a");
});

test("five visible actors, including late speaker; full scene is not changed",()=>{
  const plans=Array.from({length:7},(_,i)=>({character_id:String(i)}));
  const result=visiblePortraitPlans(plans,"6");
  assert.equal(result.length,5);
  assert.ok(result.some(p=>p.character_id==="6"));
  assert.equal(plans.length,7);
  assert.equal(visiblePortraitPlans([plans[0],...plans],"6").length,5);
});

test("placeholder PNGs are stable, distinct, transparent and excluded from the official manifest",async()=>{
  const root=new URL("../public/assets/eden-pack/full-portraits/",import.meta.url);
  for (const [sex,hash] of Object.entries({male:"2ebe5176d38a655c42b2667bd3a0338c318f7619dec83fcbe143db2b80f8f22f",female:"c294dc674d50e51da6bc707466f67a3571707c19c7ec68f83b2ac5ea806fd5e5"})) {
    const bytes=await readFile(new URL("placeholders/"+sex+".png",root));
    assert.equal(bytes.readUInt32BE(16),512);
    assert.equal(bytes.readUInt32BE(20),768);
    assert.ok(bytes.includes(Buffer.from("tRNS")));
    assert.equal(createHash("sha256").update(bytes).digest("hex"),hash);
  }
  const manifest=JSON.parse(await readFile(new URL("manifest.json",root),"utf8"));
  assert.ok(parseFullPortraitManifest(manifest));
  assert.ok(manifest.portraits.every(p=>!p.src.includes("/placeholders/")));
});


test("all checked-in portrait files match the strict catalogue and provenance hashes",async()=>{
  const root=new URL("../public/assets/eden-pack/full-portraits/",import.meta.url);
  const manifest=JSON.parse(await readFile(new URL("manifest.json",root),"utf8"));
  const provenance=JSON.parse(await readFile(new URL("provenance.json",root),"utf8"));
  assert.ok(parseFullPortraitManifest(manifest));
  assert.equal(Object.keys(provenance).length,manifest.portraits.length);
  const seenHashes=new Set();
  for(const portrait of manifest.portraits){
    assert.ok(!seenHashes.has(portrait.sha256),portrait.id+" duplicates a content hash");
    seenHashes.add(portrait.sha256);
    const relative=portrait.src.replace("/assets/eden-pack/full-portraits/","");
    const bytes=await readFile(new URL(relative,root));
    assert.equal(bytes.subarray(0,8).toString("hex"),"89504e470d0a1a0a",portrait.id+" PNG signature");
    assert.equal(bytes.readUInt32BE(16),512,portrait.id+" width");
    assert.equal(bytes.readUInt32BE(20),768,portrait.id+" height");
    assert.equal(bytes[24],8,portrait.id+" bit depth");
    assert.equal(bytes[25],6,portrait.id+" RGBA colour type");
    assert.equal(createHash("sha256").update(bytes).digest("hex"),portrait.sha256,portrait.id+" file hash");
    assert.equal(provenance[portrait.id]?.sha256,portrait.sha256,portrait.id+" provenance hash");
    assert.match(provenance[portrait.id]?.source_sha256 ?? "",/^[a-f0-9]{64}$/);
  }
});

test("temporary preview uses explicit age and sex, no random face change on the same pack",()=>{
  const m=parseFullPortraitManifest(fixture());
  const a=previewPortrait(m,"world","npc","性别：女；年龄段：老年；");
  assert.equal(a.id,"d");
  assert.equal(previewPortrait(m,"world","npc","性别：女；年龄段：老年；").id,a.id);
  assert.equal(previewPortrait(m,"world","npc","性别：女；年龄：12岁"),null);
  assert.equal(previewPortrait(m,"world","npc","性别：女"),null);
  assert.equal(previewPortrait(m,"world","npc","无明确资料"),null);
});


test("ambiguous age labels and mismatched saved sex fall back without reroll",()=>{
  const m=parseFullPortraitManifest(fixture());
  for(const description of [
    "性别：女；年龄：12岁；年龄：25岁；年龄段：青年；",
    "性别：女；年龄：25岁；年龄：52岁；年龄段：青年；"
  ]) assert.equal(previewPortrait(m,"world","npc",description),null);
  const profile={version:2,source:"catalog",portraitId:"a",packVersion:m.packVersion,sex:"male"};
  assert.equal(resolveFullPortrait(m,profile),null);
  assert.equal(profile.portraitId,"a");
});
