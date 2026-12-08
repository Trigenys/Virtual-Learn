'use strict';
const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {createHash,generateKeyPairSync,sign}=require('node:crypto');
const {createRequire}=require('node:module');
const {DatabaseSync}=require('node:sqlite');
const {verifyBatch,restoreAccepted,recoverVerifierLock}=require('./trust_session.cjs');
const entry=process.env.TUF_MODULE;
assert(entry&&path.isAbsolute(entry));
const r=require('node:module').createRequire(require.resolve(entry));
const {canonicalize}=createRequire(r.resolve('@tufjs/models'))('@tufjs/canonical-json');
const sha=b=>createHash('sha256').update(b).digest('hex');
const json=o=>Buffer.from(JSON.stringify(o));
const canon=o=>Buffer.from(canonicalize(o));
const b64=b=>b.toString('base64');
const expires=()=>new Date(Date.now()+86400000).toISOString();
function key(){const {publicKey,privateKey}=generateKeyPairSync('ed25519');const data={keytype:'ed25519',scheme:'ed25519',keyval:{public:publicKey.export({format:'der',type:'spki'}).subarray(-32).toString('hex')}};return {id:sha(canon(data)),data,privateKey};}
function signed(type,v,fields,keys,expiry=expires()){const body={_type:type,spec_version:'1.0.31',version:v,expires:expiry,...fields};return json({signed:body,signatures:keys.map(k=>({keyid:k.id,sig:sign(null,canon(body),k.privateKey).toString('hex')}))});}
function fixture(t){
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'trust-session-'));t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
 const cache=path.join(dir,'cache');fs.mkdirSync(cache);const roots=[key(),key(),key()],timestamp=key(),snapshot=key(),targets=key();
 const role=(ks,n=1)=>({keyids:ks.map(k=>k.id),threshold:n});
 const root=signed('root',1,{consistent_snapshot:true,keys:Object.fromEntries([...roots,timestamp,snapshot,targets].map(k=>[k.id,k.data])),roles:{root:role(roots,2),timestamp:role([timestamp]),snapshot:role([snapshot]),targets:role([targets])}},roots.slice(0,2));
 fs.writeFileSync(path.join(cache,'root.json'),root);fs.writeFileSync(path.join(dir,'cache.trust-state.json'),JSON.stringify({v:2,lastSeenMs:Date.now()-1000,metadata:{'root.json':sha(root)}}));
 const authority=path.join(dir,'authority');fs.mkdirSync(authority);const anchorPath=path.join(authority,'trust.db'),identity='fixture-installation';
 const db=new DatabaseSync(anchorPath);db.exec('CREATE TABLE trust_anchor(identity TEXT PRIMARY KEY,digest TEXT NOT NULL,sequence INTEGER NOT NULL) STRICT');db.prepare('INSERT INTO trust_anchor VALUES(?,?,0)').run(identity,sha(fs.readFileSync(path.join(dir,'cache.trust-state.json'))));db.close();
 const manifest=(pack,deps=[])=>json({v:1,pack,version:'1',platform:'win-x64',sequence:1,assets:[{sha256:sha(Buffer.from('asset')),size:5,media_type:'application/octet-stream',purpose:'fixture'}],dependencies:deps});
 const base=manifest('base'),mid=manifest('mid',[sha(base)]),top=manifest('pct',[sha(mid)]),all=[base,mid,top];
 const publish=(v=1,authorized=all,expiry=expires(),variants={})=>{const tt=signed('targets',v,{targets:{...Object.fromEntries(authorized.map(b=>['manifests/'+sha(b)+'.json',{length:b.length,hashes:{sha256:sha(b)}}])),...variants}},[targets]);const sn=signed('snapshot',v,{meta:{'targets.json':{version:v,length:tt.length,hashes:{sha256:sha(tt)}}}},[snapshot]);const ts=signed('timestamp',v,{meta:{'snapshot.json':{version:v,length:sn.length,hashes:{sha256:sha(sn)}}}},[timestamp],expiry);return {'timestamp.json':b64(ts),[v+'.snapshot.json']:b64(sn),[v+'.targets.json']:b64(tt)};};
 const verify=(metadata=publish(),manifests=all)=>verifyBatch({entry,cache,anchorPath,identity,metadata,manifests:manifests.map(b64)});
 const rotate=(v=2,bad=false)=>{
 const next=[key(),key(),key()];
 return signed('root',v,{consistent_snapshot:true,keys:Object.fromEntries([...next,timestamp,snapshot,targets].map(k=>[k.id,k.data])),roles:{root:role(next,2),timestamp:role([timestamp]),snapshot:role([snapshot]),targets:role([targets])}},bad?next.slice(0,2):[...roots.slice(0,2),...next.slice(0,2)]);
 };
 return {cache,dir,anchorPath,identity,all,base,mid,top,publish,verify,rotate};
}
test('verify all three exact manifests in one snapshot',async t=>{const f=fixture(t);assert.deepEqual(await f.verify(),f.all.map(sha).sort());});
test('signed parent cannot authorize missing transitive dependency',async t=>{const f=fixture(t);await assert.rejects(f.verify(f.publish(1,[f.mid,f.top])));});
test('changed bytes not authorized',async t=>{const f=fixture(t);await assert.rejects(f.verify(f.publish(),[...f.all.slice(0,2),Buffer.concat([f.top,Buffer.from(' ')])]));});
test('rollback metadata refused across sessions',async t=>{const f=fixture(t);await f.verify(f.publish(2));await assert.rejects(f.verify(f.publish(1)));});
test('expired timestamp refused',async t=>{const f=fixture(t);await assert.rejects(f.verify(f.publish(1,f.all,new Date(Date.now()-10000).toISOString())));});
test('clock rollback refused',async t=>{const f=fixture(t);const p=path.join(f.dir,'cache.trust-state.json');const r=JSON.parse(fs.readFileSync(p));r.lastSeenMs=Date.now()+60000;fs.writeFileSync(p,JSON.stringify(r));const db=new DatabaseSync(f.anchorPath);db.prepare('UPDATE trust_anchor SET digest=? WHERE identity=?').run(sha(fs.readFileSync(p)),f.identity);db.close();await assert.rejects(f.verify(),/rolled back trust clock/);});
test('missing trust clock refused',async t=>{const f=fixture(t);const p=path.join(f.dir,'cache.trust-state.json');const r=JSON.parse(fs.readFileSync(p));delete r.lastSeenMs;fs.writeFileSync(p,JSON.stringify(r));await assert.rejects(f.verify(),/invalid trust receipt/);});
test('missing trust root refused even if supplied as media root',async t=>{const f=fixture(t);const root=fs.readFileSync(path.join(f.cache,'root.json'));fs.unlinkSync(path.join(f.cache,'root.json'));await assert.rejects(f.verify({...f.publish(),'1.root.json':b64(root)}));});
test('second writer refused',async t=>{const f=fixture(t);fs.mkdirSync(path.join(f.cache,'.verify-lock'));await assert.rejects(f.verify());});
test('traversal name refused',async t=>{const f=fixture(t);await assert.rejects(f.verify({...f.publish(),'../root.json':'YQ=='}));});
test('duplicate manifest refused',async t=>{const f=fixture(t);await assert.rejects(f.verify(f.publish(),[f.base,f.base]));});
test('oversized batch refused',async t=>{const f=fixture(t);await assert.rejects(f.verify(f.publish(),[Buffer.alloc(262145)]));});
test('revoked dependency rejected on next activation snapshot',async t=>{const f=fixture(t);await f.verify(f.publish(1));await assert.rejects(f.verify(f.publish(2,[f.mid,f.top])));});
test('existing Packs and CAS use real TUF closure on stage and activation',async t=>{
 const f=fixture(t),{spawnSync}=require('node:child_process');
 const input=JSON.stringify({dir:f.dir,cache:f.cache,anchorPath:f.anchorPath,identity:f.identity,node:process.execPath,manifests:f.all.map(b64),m1:f.publish(1),m2:f.publish(2,[f.mid,f.top])});
 const result=spawnSync(process.env.PYTHON||'python3',[path.join(__dirname,'integration_pack.py')],{input,encoding:'utf8',timeout:90000});
 assert.equal(result.status,0,result.stderr||String(result.error));assert.match(result.stdout,/verified stage\/activate/);
});

test('physical variant and manifest closure authorized together by both trust adapters',async t=>{
 const f=fixture(t),{spawnSync}=require('node:child_process'),python=process.env.PYTHON||'python3';
 const script=path.join(__dirname,'test_bound_archive.py');
 const built=spawnSync(python,[script,'build'],{input:b64(f.base),encoding:'utf8',timeout:20000});
 assert.equal(built.status,0,built.stderr||String(built.error));
 const archive=Buffer.from(built.stdout.trim(),'base64');
 const descriptor=json({v:1,manifest:sha(f.base),format:'zip32',sha256:sha(archive),size:archive.length});
 const variants={['variants/'+sha(f.base)+'/zip32.json']:{length:descriptor.length,hashes:{sha256:sha(descriptor)}}};
 const unsigned=f.publish(1),approved=f.publish(2,f.all,expires(),variants),revoked=f.publish(3);
 await f.verify(unsigned);
 const initial={};for(const role of ['root','timestamp','snapshot','targets'])initial[role]=b64(fs.readFileSync(path.join(f.cache,role+'.json')));
 const input=JSON.stringify({dir:f.dir,cache:f.cache,anchorPath:f.anchorPath,identity:f.identity,node:process.execPath,base:b64(f.base),archive:b64(archive),unsigned,approved,revoked,initial,clock:JSON.parse(fs.readFileSync(path.join(f.dir,'cache.trust-state.json'))).lastSeenMs});
 const result=spawnSync(python,[script,'verify'],{input,encoding:'utf8',timeout:90000});
 assert.equal(result.status,0,(result.stderr||'')+'\n'+(result.stdout||'')+'\n'+String(result.error));
 assert.match(result.stdout,/PASS both trust adapters/);
 if(process.env.VL_ST07_COMPOSED_CORE){
  const journal=process.env.VL_ST07_COMPOSED_JOURNAL;
  assert.ok(['wal','delete'].includes(journal));
  for(const adapter of ['TrustSession','ContinuityTrustSession'])
   assert.ok(result.stdout.includes('VL_ST07_SIGNED_COMPOSED_PASS '+adapter+' '+journal+' '),result.stdout);
  console.log(result.stdout);
 }
});

test('Tholos laboratory signed import through real pinned native bridge',{skip:!process.env.VL_THOLOS_BRIDGE},async t=>{
 const f=fixture(t),{spawnSync}=require('node:child_process'),python=process.env.PYTHON||'python3';
 const script=path.join(__dirname,'test_bound_archive.py');
 const build=mode=>{const b=spawnSync(python,[script,mode],{input:b64(f.base),encoding:'utf8',timeout:45000});assert.equal(b.status,0,b.stderr||String(b.error));return Buffer.from(b.stdout.trim(),'base64');};
 const archive=build('build-tholos'),extra=build('build-tholos-extra');
 const variant=bytes=>{const d=json({v:1,manifest:sha(f.base),format:'tholos-v1',sha256:sha(bytes),size:bytes.length});return {['variants/'+sha(f.base)+'/tholos-v1.json']:{length:d.length,hashes:{sha256:sha(d)}}};};
 const unsigned=f.publish(1),extraApproved=f.publish(2,f.all,expires(),variant(extra)),approved=f.publish(3,f.all,expires(),variant(archive)),revoked=f.publish(4);
 await f.verify(unsigned);
 const initial={};for(const role of ['root','timestamp','snapshot','targets'])initial[role]=b64(fs.readFileSync(path.join(f.cache,role+'.json')));
 const input=JSON.stringify({dir:f.dir,cache:f.cache,anchorPath:f.anchorPath,identity:f.identity,node:process.execPath,format:'tholos-v1',base:b64(f.base),archive:b64(archive),extra:b64(extra),unsigned,approved,extraApproved,revoked,initial,clock:JSON.parse(fs.readFileSync(path.join(f.dir,'cache.trust-state.json'))).lastSeenMs});
 const result=spawnSync(python,[script,'verify'],{input,encoding:'utf8',timeout:90000});
 assert.equal(result.status,0,(result.stderr||'')+'\n'+(result.stdout||'')+'\n'+String(result.error));
 assert.match(result.stdout,/PASS both trust adapters/);
});

test('signed GLB admission requires reference validation before CAS publication',async t=>{
 const f=fixture(t),{spawnSync}=require('node:child_process');
 const python=process.env.PYTHON||'python3';
 const script=path.join(__dirname,'..','glb-reference','signed_admission.py');
 const generated=spawnSync(python,[script,'fixtures'],{encoding:'utf8',timeout:20000});
 assert.equal(generated.status,0,generated.stderr||String(generated.error));
 const assets=JSON.parse(generated.stdout).map(x=>Buffer.from(x,'base64'));
 const manifests=assets.map((asset,i)=>json({v:1,pack:'glb-fixture-'+i,version:'1',platform:'win-x64',sequence:1,assets:[{sha256:sha(asset),size:asset.length,media_type:i===3?'application/octet-stream':'model/gltf-binary',purpose:'fixture'}],dependencies:[]}));
 const dependent= json({v:1,pack:'glb-dependent',version:'1',platform:'win-x64',sequence:1,assets:[{sha256:sha(Buffer.from('dependency-probe')),size:16,media_type:'application/octet-stream',purpose:'fixture'}],dependencies:[sha(manifests[0])]});
 const input=JSON.stringify({dir:f.dir,cache:f.cache,anchorPath:f.anchorPath,identity:f.identity,node:process.execPath,manifests:manifests.map(b64),assets:assets.map(b64),dependent:b64(dependent),metadata:f.publish(1,[...manifests,dependent])});
 const result=spawnSync(python,[script,'qualify'],{input,encoding:'utf8',timeout:90000});
 assert.equal(result.status,0,result.stderr||String(result.error));
 assert.match(result.stdout,/PASS signed GLB admission/);
});
test('missing separate trust receipt fails closed',async t=>{const f=fixture(t);fs.unlinkSync(path.join(f.dir,'cache.trust-state.json'));await assert.rejects(f.verify(),/ENOENT/);});
test('partial cache restore rejected against retained receipt; exact restore recovers',async t=>{
 const f=fixture(t);await f.verify(f.publish(1));const old=fs.readFileSync(path.join(f.cache,'timestamp.json'));
 await f.verify(f.publish(2));const current=fs.readFileSync(path.join(f.cache,'timestamp.json'));
 fs.writeFileSync(path.join(f.cache,'timestamp.json'),old);
 await assert.rejects(f.verify(f.publish(2)),/trust cache differs/);
 fs.writeFileSync(path.join(f.cache,'timestamp.json'),current);
 await f.verify(f.publish(2));
});
test('missing cached metadata cannot silently reset rollback state',async t=>{
 const f=fixture(t);await f.verify(f.publish(2));fs.unlinkSync(path.join(f.cache,'snapshot.json'));
 await assert.rejects(f.verify(f.publish(1)),/trust cache differs/);
});

const receiptFile=f=>path.join(f.dir,'cache.trust-state.json');
function backupCache(f,name) {
 const backup=path.join(f.dir,name);fs.mkdirSync(backup);
 for(const n of ['root.json','timestamp.json','snapshot.json','targets.json']){
   const p=path.join(f.cache,n);if(fs.existsSync(p))fs.copyFileSync(p,path.join(backup,n));
 }
 return backup;
}
test('operator restores exact accepted metadata without resealing the receipt',async t=>{
 const f=fixture(t);await f.verify(f.publish(2));const backup=backupCache(f,'backup');
 const receipt=fs.readFileSync(receiptFile(f)), anchor=sha(receipt);
 fs.unlinkSync(path.join(f.cache,'snapshot.json'));
 assert.equal(restoreAccepted({cache:f.cache,backup,expectedReceiptSha256:anchor}),true);
 assert.deepEqual(fs.readFileSync(receiptFile(f)),receipt);
 await f.verify(f.publish(2));
});
test('stale backup rejected before any writes; current state unchanged',async t=>{
 const f=fixture(t);await f.verify(f.publish(1));const backup=backupCache(f,'old');
 await f.verify(f.publish(2));const anchor=sha(fs.readFileSync(receiptFile(f)));
 const current=fs.readFileSync(path.join(f.cache,'timestamp.json'));
 assert.throws(()=>restoreAccepted({cache:f.cache,backup,expectedReceiptSha256:anchor}),/backup differs/);
 assert.deepEqual(fs.readFileSync(path.join(f.cache,'timestamp.json')),current);
});
test('coordinated cache and receipt rollback detected during anchored recovery',async t=>{
 const f=fixture(t);await f.verify(f.publish(1));const backup=backupCache(f,'old');
 const oldReceipt=fs.readFileSync(receiptFile(f));
 await f.verify(f.publish(2));const anchor=sha(fs.readFileSync(receiptFile(f)));
 for(const name of fs.readdirSync(backup))fs.copyFileSync(path.join(backup,name),path.join(f.cache,name));
 fs.writeFileSync(receiptFile(f),oldReceipt);
 assert.throws(()=>restoreAccepted({cache:f.cache,backup,expectedReceiptSha256:anchor}),/external trust anchor mismatch/);
});
test('normal recovery will not replace a changed root',async t=>{
 const f=fixture(t);await f.verify();const backup=backupCache(f,'backup');
 const anchor=sha(fs.readFileSync(receiptFile(f)));fs.writeFileSync(path.join(f.cache,'root.json'),'corrupt');
 assert.throws(()=>restoreAccepted({cache:f.cache,backup,expectedReceiptSha256:anchor}),/root recovery requires/);
 assert.equal(fs.readFileSync(path.join(f.cache,'root.json'),'utf8'),'corrupt');
});
test('maintenance restore cannot run while verifier lock is held',async t=>{
 const f=fixture(t);await f.verify();const backup=backupCache(f,'backup');
 const anchor=sha(fs.readFileSync(receiptFile(f)));fs.mkdirSync(path.join(f.cache,'.verify-lock'));
 assert.throws(()=>restoreAccepted({cache:f.cache,backup,expectedReceiptSha256:anchor}),/EEXIST/);
});

test('normal verification refuses coordinated client cache and receipt rollback',async t=>{
 const f=fixture(t);await f.verify(f.publish(1));const backup=backupCache(f,'old'),oldReceipt=fs.readFileSync(receiptFile(f));
 await f.verify(f.publish(2));
 for(const n of fs.readdirSync(backup))fs.copyFileSync(path.join(backup,n),path.join(f.cache,n));
 fs.writeFileSync(receiptFile(f),oldReceipt);
 await assert.rejects(f.verify(f.publish(1)),/external trust anchor mismatch/);
});
test('missing or wrong authority cannot bootstrap a new anchor',async t=>{
 const f=fixture(t);fs.unlinkSync(f.anchorPath);
 await assert.rejects(f.verify(),/ENOENT/);assert.equal(fs.existsSync(f.anchorPath),false);
});
test('interrupted anchor advance fails closed on next operation',async t=>{
 const f=fixture(t);await f.verify();const db=new DatabaseSync(f.anchorPath);
 db.prepare('UPDATE trust_anchor SET digest=?,sequence=sequence+1 WHERE identity=?').run('a'.repeat(64),f.identity);db.close();
 await assert.rejects(f.verify(),/external trust anchor mismatch/);
});

test('live verifier cannot be recovered; actual killed verifier can be recovered with consistent anchored state',async t=>{
 const f=fixture(t);await f.verify();
 const {spawn}=require('node:child_process'),{once}=require('node:events');
 const script="const fs=require('node:fs'),p=require('node:path');require(process.argv[1]).acquireVerifierSession(process.argv[2]);console.log('locked');setInterval(()=>{},1000);";
 const child=spawn(process.execPath,['-e',script,path.join(__dirname,'verifier_guard.cjs'),f.cache],{stdio:['ignore','pipe','pipe']});
 const exited=once(child,'exit');let timeout;
 try {
  await Promise.race([new Promise((resolve,reject)=>{child.stdout.once('data',b=>{if(String(b).includes('locked'))resolve();else reject(Error('missing handshake'));});child.once('error',reject);}),new Promise((_,reject)=>{timeout=setTimeout(()=>reject(Error('verifier handshake timeout')),5000);})]);
  const opts={cache:f.cache,anchorPath:f.anchorPath,identity:f.identity,incident:'test-killed-verifier',auditPath:path.join(f.dir,'recovery.jsonl')};
  assert.throws(()=>recoverVerifierLock(opts),/active verifier guard/);
  child.kill();await exited;
  assert.throws(()=>recoverVerifierLock({...opts,auditPath:path.join(f.dir,'missing','audit')}),/ENOENT/);
  assert.equal(fs.existsSync(path.join(f.cache,'.verify-lock')),true);
  assert.equal(recoverVerifierLock(opts),true);
  assert.equal(JSON.parse(fs.readFileSync(opts.auditPath,'utf8')).incident,opts.incident);
  await f.verify();
 }finally{clearTimeout(timeout);if(child.exitCode===null&&child.signalCode===null){child.kill();await exited;}}
});
test('orphan recovery refuses corrupted anchored metadata and retains marker',async t=>{
 const f=fixture(t);await f.verify();const marker=path.join(f.cache,'.verify-lock');fs.mkdirSync(marker);
 fs.unlinkSync(path.join(f.cache,'snapshot.json'));
 assert.throws(()=>recoverVerifierLock({cache:f.cache,anchorPath:f.anchorPath,identity:f.identity,incident:'corrupt-cache',auditPath:path.join(f.dir,'recovery.jsonl')}),/inconsistent trust state/);
 assert.equal(fs.existsSync(marker),true);
});

test('Python parent and Node verifier die in sequence; maintenance wrapper refuses live child and recovers both',async t=>{
 const f=fixture(t);await f.verify();
 const {spawnSync}=require('node:child_process');
 const input=JSON.stringify({dir:f.dir,cache:f.cache,anchorPath:f.anchorPath,identity:f.identity,node:process.execPath});
 const result=spawnSync(process.env.PYTHON||'python3',[path.join(__dirname,'test_parent_child_recovery.py')],{input,encoding:'utf8',timeout:35000});
 assert.equal(result.status,0,result.stderr||String(result.error));assert.match(result.stdout,/PASS: parent killed/);
 await f.verify();
});

test('NV binding journal uses exact verified TUF snapshots and recovers interrupted commits',async t=>{
 const f=fixture(t), snapshots=[];
 for(let version=1;version<=5;version++){
   await f.verify(f.publish(version));
   const metadata={};
   for(const role of ['root','timestamp','snapshot','targets']) metadata[role]=b64(fs.readFileSync(path.join(f.cache,role+'.json')));
   snapshots.push({metadata,clock:JSON.parse(fs.readFileSync(receiptFile(f))).lastSeenMs});
 }
 const {spawnSync}=require('node:child_process');
 const result=spawnSync(process.env.PYTHON||'python3',[path.join(__dirname,'test_nv_binding.py')],{input:JSON.stringify(snapshots),encoding:'utf8',timeout:60000});
 assert.equal(result.status,0,result.stderr||result.stdout||String(result.error));console.log(result.stdout);
 assert.match(result.stdout,/missing prepared journal after extend fails closed/);
});

test('NV continuity pack lifecycle verifies isolated candidate, commits and denies revoked or rolled back metadata',async t=>{
 const f=fixture(t),updates=[f.publish(1),f.publish(2),f.publish(3),f.publish(4,[f.mid,f.top])];
 await f.verify(updates[0]);
 const initial={};for(const role of ['root','timestamp','snapshot','targets'])initial[role]=b64(fs.readFileSync(path.join(f.cache,role+'.json')));
 const input=JSON.stringify({node:process.execPath,manifests:f.all.map(b64),initial,clock:JSON.parse(fs.readFileSync(receiptFile(f))).lastSeenMs,updates});
 const {spawnSync}=require('node:child_process');
 const result=spawnSync(process.env.PYTHON||'python3',[path.join(__dirname,'test_continuity_integration.py')],{input,encoding:'utf8',timeout:90000});
 assert.equal(result.status,0,(result.stderr||'')+'\n'+(result.stdout||'')+'\n'+String(result.error));console.log(result.stdout);
 assert.match(result.stdout,/restored journal rejected in actual pack operation/);
});

test('NV attestation laboratory with genuine AK and challenge reconciliation',{skip:process.env.ST06_NV_ATTESTATION_REAL!=='1'},async t=>{
 const f=fixture(t),snapshots=[];
 for(let version=1;version<=4;version++){
   await f.verify(f.publish(version));
   const metadata={};for(const role of ['root','timestamp','snapshot','targets'])metadata[role]=b64(fs.readFileSync(path.join(f.cache,role+'.json')));
   snapshots.push({metadata,clock:JSON.parse(fs.readFileSync(receiptFile(f))).lastSeenMs});
 }
 const {spawnSync}=require('node:child_process');
 const result=spawnSync(process.env.PYTHON||'python3',[path.join(__dirname,'test_nv_attestation.py')],{input:JSON.stringify({snapshots,node:process.execPath,manifests:f.all.map(b64)}),encoding:'utf8',timeout:120000});
 assert.equal(result.status,0,(result.stderr||'')+'\n'+(result.stdout||'')+'\n'+String(result.error));console.log(result.stdout);
 assert.match(result.stdout,/checkpoint and accepted challenge audit atomic/);
});

test('authority independently verifies dual-threshold TUF root rotation and rejects missing predecessor',async t=>{
 const f=fixture(t);await f.verify(f.publish(1));
 const active={};for(const role of ['root','timestamp','snapshot','targets'])active[role]=b64(fs.readFileSync(path.join(f.cache,role+'.json')));
 const m=f.publish(2),candidate={root:b64(f.rotate()),timestamp:m['timestamp.json'],snapshot:m['2.snapshot.json'],targets:m['2.targets.json']};
 const {spawnSync}=require('node:child_process');
 const verify=c=>spawnSync(process.execPath,[path.join(__dirname,'authority_tuf.cjs'),entry],{input:JSON.stringify({active,candidate:c}),encoding:'utf8',timeout:15000});
 let result=verify(candidate);assert.equal(result.status,0,result.stderr);assert.equal(result.stdout,'verified');
 assert.notEqual(verify({...candidate,root:b64(f.rotate(2,true))}).status,0);
 assert.notEqual(verify({...candidate,root:b64(f.rotate(3))}).status,0);
});
