// Research-only adapter for the reviewed AppFactory impact engine.
import {readFileSync,appendFileSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
import {matchesGlob} from 'node:path';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import {routeQualification} from './qualification-route.mjs';
const engineSha='db234f62338dc44a520e214b5e713573c012895a';
const git=(args,cwd=process.cwd())=>spawnSync('git',args,{cwd,encoding:'buffer',timeout:15000,maxBuffer:4*1024*1024});
const sha=x=>typeof x==='string'&&/^[a-f0-9]{40}$/.test(x)&&!/^0+$/.test(x);
const policy=JSON.parse(readFileSync('.github/qualification-route.json','utf8'));
const config=JSON.parse(readFileSync('.github/appfactory-impact.json','utf8'));
const event=JSON.parse(readFileSync(process.env.GITHUB_EVENT_PATH,'utf8'));
const name=process.env.GITHUB_EVENT_NAME;
const engineRoot=resolve('.appfactory-impact');
const actual=git(['rev-parse','HEAD'],engineRoot);
const clean=git(['status','--porcelain','--untracked-files=all'],engineRoot);
if(actual.status!==0||actual.stdout.toString().trim()!==engineSha||clean.status!==0||clean.stdout.length!==0)throw Error('reviewed engine identity required');
const {analyzeImpact}=await import(pathToFileURL(resolve(engineRoot,'src/impact/engine.mjs')).href);
const pull=event.pull_request;
const branch=name==='pull_request'?pull?.base?.ref:typeof event.ref==='string'&&event.ref.startsWith('refs/heads/')?event.ref.slice(11):null;
const base=name==='pull_request'?pull?.base?.sha:event.before;
const head=name==='pull_request'?pull?.head?.sha:event.after;
let files=[],complete=false,analysis=null;
if(name!=='workflow_dispatch'&&sha(base)&&sha(head)){
  // Disable rename detection: both the removed and added path must be classified.
  // NUL delimiters preserve filenames; any unsupported path falls back to full.
  let start=base;
  if(name==='pull_request'){
    const merge=git(['merge-base',base,head]);
    start=merge.status===0?merge.stdout.toString().trim():null;
  }
  if(sha(start)){
    const diff=git(['diff','--name-only','-z','--no-renames',start,head,'--']);
    if(diff.status===0&&!diff.error){
      try{
        const raw=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(diff.stdout);
        if(raw===''||raw.endsWith('\0')){
          files=raw===''?[]:raw.slice(0,-1).split('\0');
          complete=files.length<=policy.maxPaths;
          if(complete)analysis=analyzeImpact(config,files);
        }
      }catch{complete=false;}
    }
  }
}
const result=routeQualification({policy,event:{name,branch,message:event.head_commit?.message,authority_release:event.inputs?.authority_release===true||event.inputs?.authority_release==='true'},files,analysis,complete,match:matchesGlob});
if(process.env.GITHUB_OUTPUT)appendFileSync(process.env.GITHUB_OUTPUT,Object.entries(result).map(([k,v])=>k+'='+v).join('\n')+'\n');
console.log(JSON.stringify(result,null,2));
