// Refresh the standalone BAT using Cherry Studio's public model and provider registry.
// Source: CherryHQ/cherry-studio (see https://github.com/CherryHQ/cherry-studio/blob/main/LICENSE).
// Only data blocks are replaced; curated family fallback and query logic remain unchanged.
import { readFileSync, writeFileSync, lstatSync } from "node:fs";
import { createHash } from "node:crypto";

function refreshBat(bat, modelsDoc, overridesDoc, meta) {
  const fail = message => { throw new Error(message); };
  const alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  const blockRE=/^> "%AI_MODELS_B64%" echo [A-Za-z0-9+/=]+\r?\n(?:^>> "%AI_MODELS_B64%" echo [A-Za-z0-9+/=]+\r?\n)*/gm;
  const findBlock=text=>{const m=[...text.matchAll(blockRE)];if(m.length!==1)fail("Expected exactly one embedded script");return m[0];};
  const encode=source=>{
    const bytes=[];
    for(let i=0;i<source.length;i++){const c=source.charCodeAt(i);bytes.push(c&255,c>>>8);}
    let out="";
    for(let i=0;i<bytes.length;i+=3){const v=(bytes[i]<<16)|((bytes[i+1]||0)<<8)|(bytes[i+2]||0);out+=alphabet[(v>>>18)&63]+alphabet[(v>>>12)&63]+(i+1<bytes.length?alphabet[(v>>>6)&63]:"=")+(i+2<bytes.length?alphabet[v&63]:"=");}
    return out;
  };
  const decode=block=>{
    const b64=[...block.matchAll(/echo ([A-Za-z0-9+/=]+)/g)].map(m=>m[1]).join("");
    if(!/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(b64))fail("Malformed base64");
    let text="",acc=0,bits=0,low=-1;
    for(const c of b64.replace(/=+$/,"")){acc=(acc<<6)|alphabet.indexOf(c);bits+=6;if(bits>=8){bits-=8;const byte=(acc>>>bits)&255;if(low<0)low=byte;else{text+=String.fromCharCode(low|(byte<<8));low=-1;}}}
    if(low!==-1||encode(text)!==b64)fail("Malformed UTF-16LE payload");return text;
  };
  const block=findBlock(bat), original=decode(block[0]), nl=original.includes("\r\n")?"\r\n":"\n", batNL=block[0].includes("\r\n")?"\r\n":"\n";
  const dataRE=name=>new RegExp("^\\$"+name+" = @'\\r?\\n([\\s\\S]*?)^'@(?=\\r?$)","gm");
  const extract=(source,name)=>{const m=[...source.matchAll(dataRE(name))];if(m.length!==1)fail("Missing or duplicate "+name);return m[0][1].replace(/\r?\n$/,"");};
  const replaceOne=(source,re,value,label)=>{if([...source.matchAll(re)].length!==1)fail("Unexpected "+label+" layout");return source.replace(re,()=>value);};
  const oldCatalog=extract(original,"catalogText"),oldAliases=extract(original,"aliasText"),oldFamily=extract(original,"familyText");
  const oldCount=oldCatalog.split(/\r?\n/).reduce((n,row)=>n+row.split("|")[4].trim().split(/\s+/).length,0);
  if(!Array.isArray(modelsDoc?.models)||modelsDoc.models.length<Math.max(100,Math.floor(oldCount*.8)))fail("Model catalog missing or unexpectedly reduced");
  if(!Array.isArray(overridesDoc?.overrides)||overridesDoc.overrides.length<100)fail("Provider model catalog missing or unexpectedly reduced");
  const idRE=/^[A-Za-z0-9._:/@~()+\[\]-]{1,512}$/,modeRE=/^[a-z][a-z0-9_-]{0,39}$/i;
  const id=(v,label)=>{if(typeof v!=="string"||!idRE.test(v))fail("Unsupported identifier in "+label);return v.toLowerCase();};
  const models=new Map(), groups=new Map();
  let reasoningCount=0;
  for(const model of modelsDoc.models){
    const name=id(model.id,"models.json");
    if(models.has(name))fail("Duplicate canonical model ID: "+name);
    if(!Array.isArray(model.capabilities)||model.capabilities.some(v=>typeof v!=="string"))fail("Invalid capabilities for "+name);
    const r=model.reasoning;
    if(r!=null&&(typeof r!=="object"||Array.isArray(r)))fail("Invalid reasoning for "+name);
    const controls=r?.controls??[];
    if(!Array.isArray(controls))fail("Invalid controls for "+name);
    const byKind=new Map();
    for(const c of controls){if(!c||!["effort","budget","toggle"].includes(c.kind)||byKind.has(c.kind))fail("Unknown or duplicate reasoning control for "+name);byKind.set(c.kind,c);}
    const efforts=r?.supportedEfforts??byKind.get("effort")?.values??[];
    if(!Array.isArray(efforts)||efforts.some(v=>typeof v!=="string"||!modeRE.test(v)))fail("Invalid effort list for "+name);
    const budget=byKind.get("budget");
    if(budget&&(!Number.isSafeInteger(budget.min)||!Number.isSafeInteger(budget.max)||budget.min<0||budget.max<budget.min))fail("Invalid budget for "+name);
    const hasReasoning=model.capabilities.includes("reasoning")||r!=null;
    if(hasReasoning)reasoningCount++;
    const signature=[[...new Set(efforts)].join(","),budget?`${budget.min}:${budget.max}`:"",byKind.has("toggle")?"T":"",hasReasoning?"Y":""].join("|");
    models.set(name,signature);if(!groups.has(signature))groups.set(signature,[]);groups.get(signature).push(name);
  }
  const oldReasoning=oldCatalog.split(/\r?\n/).reduce((n,row)=>n+(row.split("|")[3]==="Y"?row.split("|")[4].trim().split(/\s+/).length:0),0);
  if(reasoningCount<Math.floor(oldReasoning*.8))fail("Reasoning metadata unexpectedly reduced");
  const aliasTargets=new Map();
  for(const row of overridesDoc.overrides){
    const target=id(row.modelId,"provider-models.json modelId"),alias=id(row.apiModelId??row.modelId,"provider-models.json apiModelId");
    if(!aliasTargets.has(alias))aliasTargets.set(alias,new Set());aliasTargets.get(alias).add(target);
  }
  const byTarget=new Map();
  let ambiguous=0,missingTarget=0,aliasCount=0;
  for(const [alias,targets] of aliasTargets){if(targets.size!==1){ambiguous++;continue;}const target=[...targets][0];if(!models.has(target)){missingTarget++;continue;}if(alias===target||models.has(alias))continue;if(!byTarget.has(target))byTarget.set(target,[]);byTarget.get(target).push(alias);aliasCount++;}
  const oldAliasCount=oldAliases.split(/\r?\n/).reduce((n,row)=>n+row.split("|")[1].trim().split(/\s+/).length,0);
  if(aliasCount<Math.floor(oldAliasCount*.8))fail("Alias catalog unexpectedly reduced");
  const catalog=[...groups].sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0).map(([s,ids])=>s+"|"+ids.sort().join(" ")).join(nl);
  const aliases=[...byTarget.keys()].sort().map(k=>k+"|"+byTarget.get(k).sort().join(" ")).join(nl);
  for(const k of ["commit","modelsBlob","aliasesBlob","familiesBlob"])if(!/^[0-9a-f]{40}$/.test(meta[k]))fail("Invalid source revision "+k);
  if(!/^\d{4}-\d{2}-\d{2}$/.test(meta.date))fail("Invalid source date");
  const currentFamily=original.match(/^# Family patterns adapted from reasoning-families\.gen\.ts blob ([0-9a-f]{40})\.$/m)?.[1];
  if(!currentFamily)fail("Missing curated family rule provenance");
  let next=original;
  const changedData=catalog!==oldCatalog||aliases!==oldAliases;
  if(changedData){
    next=replaceOne(next,dataRE("catalogText"),"$catalogText = @'"+nl+catalog+nl+"'@","catalog block");
    next=replaceOne(next,dataRE("aliasText"),"$aliasText = @'"+nl+aliases+nl+"'@","alias block");
    next=replaceOne(next,/^# Embedded projection of Cherry Studio public registry,[^\r\n]*\r?\n# models\.json blob [^\r\n]*\r?\n# provider-models\.json blob [^\r\n]*(?=\r?$)/gm,
    "# Embedded projection of Cherry Studio public registry, "+meta.date+" (commit "+meta.commit+")."+nl+"# models.json blob "+meta.modelsBlob+" (all "+models.size+" IDs)."+nl+"# provider-models.json blob "+meta.aliasesBlob+" ("+aliasCount+" unambiguous aliases).","catalog provenance");
    next=replaceOne(next,/Cherry Studio 推理资料快照: \d{4}-\d{2}-\d{2}；/g,"Cherry Studio 推理资料快照: "+meta.date+"；","report snapshot date");
  }
  if(/(?:^|\n)exit \$(?:\r?\n)?$/.test(next))next=next.replace(/exit \$(?:\r?\n)?$/,()=> "exit $rc"+nl);
  if(!/(?:^|\n)exit \$rc(?:\r?\n)?$/.test(next))fail("Unexpected exit statement");
  if(extract(next,"familyText")!==oldFamily)fail("Curated family fallback was modified");
  if(extract(next,"catalogText")!==catalog||extract(next,"aliasText")!==aliases)fail("Data embedding verification failed");
  let output=bat;
  if(next!==original){const chunks=encode(next).match(/.{1,120}/g);const embedded=chunks.map((c,i)=>(i===0?">":">>")+' "%AI_MODELS_B64%" echo '+c).join(batNL)+batNL;output=bat.slice(0,block.index)+embedded+bat.slice(block.index+block[0].length);if(decode(findBlock(output)[0])!==next)fail("BAT round-trip verification failed");}
  return {bat:output,changed:output!==bat,changedData,models:models.size,reasoning:reasoningCount,aliases:aliasCount,ambiguous,missingTarget,familyChanged:currentFamily!==meta.familiesBlob,sourceCommit:meta.commit};
}

const target = "Version_History/AI_API_Get_Models_Cherry_Rules.bat";
const registry = "packages/provider-registry";
async function download(url, limit) {
  const response = await fetch(url, {redirect:"error",signal:AbortSignal.timeout(45000),headers:{"User-Agent":"AI-Portable-Cherry-Catalog-Updater","Accept":url.startsWith("https://api.github.com/")?"application/vnd.github+json":"*/*"}});
  if (!response.ok) throw new Error("Source download failed: HTTP " + response.status);
  if (Number(response.headers.get("content-length") || 0) > limit) throw new Error("Source response too large");
  const reader = response.body.getReader();
  let total = 0; const chunks = [];
  try {
    while (true) {
      const {done,value} = await reader.read();
      if (done) break;
      total += value.length;
      if (total > limit) throw new Error("Source response too large");
      chunks.push(Buffer.from(value));
    }
  } finally { await reader.cancel().catch(()=>{}); }
  return Buffer.concat(chunks,total);
}
function blobSha(bytes) {
  return createHash("sha1").update("blob "+bytes.length+"\0").update(bytes).digest("hex");
}
const revision = process.env.CHERRY_REVISION || "main";
if (revision !== "main" && !/^[0-9a-f]{40}$/.test(revision)) throw new Error("Invalid pinned revision");
const ref = JSON.parse((await download("https://api.github.com/repos/CherryHQ/cherry-studio/commits/"+revision,4*1024*1024)).toString("utf8"));
const commit = ref.sha;
if ((revision !== "main" && revision !== commit) || !/^[0-9a-f]{40}$/.test(commit)) throw new Error("Invalid upstream commit");
const date = ref.commit.committer.date.slice(0,10);
const base = "https://raw.githubusercontent.com/CherryHQ/cherry-studio/"+commit+"/"+registry+"/";
const [modelBytes,aliasBytes,familyBytes] = await Promise.all([
  download(base+"data/models.json",16*1024*1024),
  download(base+"data/provider-models.json",32*1024*1024),
  download(base+"src/patterns/reasoning-families.gen.ts",4*1024*1024)
]);
const metadata = {commit,date,modelsBlob:blobSha(modelBytes),aliasesBlob:blobSha(aliasBytes),familiesBlob:blobSha(familyBytes)};
const models = JSON.parse(modelBytes.toString("utf8")), aliases = JSON.parse(aliasBytes.toString("utf8"));
if (!lstatSync(target).isFile()) throw new Error("Target is not a regular file");
const result = refreshBat(readFileSync(target,"utf8"),models,aliases,metadata);
if (refreshBat(result.bat,models,aliases,metadata).changed) throw new Error("Idempotence verification failed");
if (result.changed) writeFileSync(target,result.bat,"utf8");
const {bat,...summary} = result;
console.log(JSON.stringify(summary,null,2));
if (result.familyChanged) console.log("::warning::Upstream family patterns changed; curated BAT fallback rules remain unchanged. Review separately.");
