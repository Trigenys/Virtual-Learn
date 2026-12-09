'use strict';
// Internal subprocess only. Trusted parent supplies exact anchored metadata; never expose as public endpoint.
// All writes are confined to a disposable private cache. No trust commit or pack authorization here.
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {parseBatch,refreshSnapshot,authorizeTargets}=require('./trust_session.cjs');
const roles=['root','timestamp','snapshot','targets'];
const check=(ok,msg)=>{if(!ok)throw Error(msg);};
async function candidate(entry,request){
 check(path.isAbsolute(entry),'trusted TUF entry required');
 check(request&&['active,manifests,metadata','active,artifact,manifests,metadata'].includes(Object.keys(request).sort().join(',')),'candidate request schema');
 check(request.active&&Object.keys(request.active).sort().join(',')==='root,snapshot,targets,timestamp','exact active snapshot required');
 const {files,targets}=parseBatch(request.metadata,request.manifests);
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'vl-continuity-'));
 try {
  for(const role of roles){
   const encoded=request.active[role];
   check(typeof encoded==='string'&&encoded.length<=349528,'active bounds');
   const raw=Buffer.from(encoded,'base64');
   check(raw.length>0&&raw.length<=262144&&raw.toString('base64')===encoded,'active encoding');
   fs.writeFileSync(path.join(dir,role+'.json'),raw,{mode:0o600,flag:'wx'});
  }
  const u=await refreshSnapshot(entry,dir,files);
  let verified=null;
  // A rejected target cannot erase newer verified repository metadata.
  try{verified=await authorizeTargets(u,targets,request.artifact);}catch(e){verified=null;}
  const metadata={};
  for(const role of roles){
   const name=path.join(dir,role+'.json'),st=fs.lstatSync(name);
   check(st.isFile()&&!st.isSymbolicLink()&&st.nlink===1&&st.size>0&&st.size<=262144,'candidate metadata bounds');
   metadata[role]=fs.readFileSync(name).toString('base64');
  }
  return {metadata,verified};
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
}
if(require.main===module){
 (async()=>{
  const parts=[];let n=0;
  for await(const b of process.stdin){n+=b.length;check(n<=14*1024*1024,'request limit');parts.push(b);}
  const r=await candidate(process.argv[2],JSON.parse(Buffer.concat(parts).toString('utf8')));
  process.stdout.write(JSON.stringify(r));
 })().catch(()=>{process.stderr.write('isolated TUF candidate rejected\n');process.exitCode=1;});
}
