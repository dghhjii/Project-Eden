import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/lib/backgroundLibrary.ts", import.meta.url), "utf8");
const styles = await readFile(new URL("../src/styles.css", import.meta.url), "utf8");
const {outputText} = ts.transpileModule(source, {compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}});
const {parseBackgroundManifest, resolveBackground, visualTheme} =
  await import("data:text/javascript;base64," + Buffer.from(outputText).toString("base64"));

const bg=(id,theme,locations)=>({id,src:"/assets/eden-pack/backgrounds/"+id+".webp",width:1920,height:1080,theme,...(locations?{locations}:{})});
const fixture=()=>({version:1,packVersion:"backgrounds-v1",backgrounds:[
  bg("campus_room","modern",["room"]),bg("city","modern"),bg("forest","shared")
]});

test("background catalogue validates local paths, fixed canvas and unique entries",()=>{
  assert.ok(parseBackgroundManifest(fixture()));
  for(const change of [
    {src:"https://example.invalid/bg.webp"},
    {src:"/assets/eden-pack/backgrounds/../evil.webp"},
    {width:1280},
    {height:720},
    {id:"../bg"},
    {theme:"bad theme"}
  ]){
    const m=fixture();Object.assign(m.backgrounds[0],change);
    assert.equal(parseBackgroundManifest(m),null);
  }
  const dup=fixture();dup.backgrounds.push({...dup.backgrounds[0]});
  assert.equal(parseBackgroundManifest(dup),null);
  assert.equal(parseBackgroundManifest({...fixture(),parts:[]}),null);
});

test("background resolution prioritizes location, then theme, then shared",()=>{
  const m=parseBackgroundManifest(fixture());
  assert.equal(resolveBackground(m,"modern","room").id,"campus_room");
  assert.equal(resolveBackground(m,"modern","street").id,"city");
  assert.equal(resolveBackground(m,"scifi","bridge").id,"forest");
  assert.equal(resolveBackground(parseBackgroundManifest({version:1,packVersion:"empty",backgrounds:[]}),"modern","x"),null);
});

test("theme mapping remains deterministic and independent of portrait parts",()=>{
  assert.equal(visualTheme("校园恋爱","现代"),"campus");
  assert.equal(visualTheme("修仙","古代"),"cultivation");
  assert.equal(visualTheme("科幻","未来"),"scifi");
  assert.equal(visualTheme("企业职场","现代"),"modern");
  assert.equal(visualTheme("未知","未知"),"shared");
});

test("the checked-in manifest is background-only and parses without V1 parts",async()=>{
  const raw=JSON.parse(await readFile(new URL("../public/assets/eden-pack/backgrounds/manifest.json",import.meta.url),"utf8"));
  assert.ok(parseBackgroundManifest(raw));
  assert.equal("parts" in raw,false);
});

test("checked-in campus background is matched to campus worlds only",async()=>{
  const raw=JSON.parse(await readFile(new URL("../public/assets/eden-pack/backgrounds/manifest.json",import.meta.url),"utf8"));
  const manifest=parseBackgroundManifest(raw);
  assert.equal(resolveBackground(manifest,"campus","campus_spring")?.id,"campus_spring");
  assert.equal(resolveBackground(manifest,"modern","office"),null);
});

test("every supported visual theme has a local CSS fallback layer",()=>{
  for(const theme of ["shared","modern","campus","eastern_ancient","western_ancient","cultivation","scifi"]){
    assert.ok(styles.includes(".scene-theme-"+theme+" .scene-background::before"),"missing fallback for "+theme);
  }
});
