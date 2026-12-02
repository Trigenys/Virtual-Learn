'use strict';
// Independent authority-side verification from its own trusted prior bundle.
// Lab scope: same root only. Root rotation needs the full intermediate signed root chain.
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {refreshSnapshot}=require('./trust_session.cjs');
const roles=['root','timestamp','snapshot','targets'];
const need=(x,m)=>{if(!x)throw Error(m);};
function decode(obj){
 need(obj&&Object.keys(obj).sort().join(',')==='root,snapshot,targets,timestamp','metadata shape');
 return Object.fromEntries(roles.map(k=>{
  const v=obj[k];need(typeof v==='string'&&v.length<=349528,'size');
  const b=Buffer.from(v,'base64');need(b.length>0&&b.length<=262144&&b.toString('base64')===v,'encoding');
  return [k,b];
 }));
}
(async()=>{
 let n=0,parts=[];for await(const b of process.stdin){n+=b.length;need(n<=3000000,'request size');parts.push(b);}
 const r=JSON.parse(Buffer.concat(parts)),a=decode(r.active),c=decode(r.candidate);
 need(a.root.equals(c.root),'root rotation outside lab');
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'vl-authority-tuf-'));
 try{
  for(const k of roles)fs.writeFileSync(path.join(dir,k+'.json'),a[k],{mode:0o600,flag:'wx'});
  const files=new Map();
  for(const k of roles.slice(1)){
   const version=JSON.parse(c[k]).signed.version;
   need(Number.isSafeInteger(version)&&version>0,'version');
   const name=k==='timestamp'?'timestamp.json':version+'.'+k+'.json';
   files.set('https://offline.invalid/metadata/'+name,c[k]);
  }
  await refreshSnapshot(process.argv[2],dir,files);
  for(const k of roles)need(fs.readFileSync(path.join(dir,k+'.json')).equals(c[k]),'candidate bytes not accepted');
  process.stdout.write('verified');
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
})().catch(()=>{process.stderr.write('authority TUF rejected\n');process.exitCode=1;});
