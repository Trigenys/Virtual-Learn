'use strict';
// Experimental offline trust bridge. The caller provisions a private trusted cache.
const fs = require('node:fs');
const path = require('node:path');
const { Readable } = require('node:stream');
const { createHash, randomUUID } = require('node:crypto');
const {openAnchor}=require('./trust_anchor.cjs');
const {acquireVerifierGuard,acquireVerifierSession}=require('./verifier_guard.cjs');
const LIMIT = 262144, BUDGET = 8 * 1024 * 1024;
const BASE = 'https://offline.invalid/metadata/';
const metaName = /^(?:timestamp\.json|[1-9][0-9]{0,14}\.(?:root|snapshot|targets)\.json|snapshot\.json|targets\.json)$/;
const sha = b => createHash('sha256').update(b).digest('hex');
const check = (ok, msg) => { if (!ok) throw Error(msg); };
const plain = x => x !== null && typeof x === 'object' && !Array.isArray(x);
function bytes(value,limit) {
  check(typeof value === 'string' && value.length <= Math.ceil(limit/3)*4 && /^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(value), 'invalid base64');
  const b=Buffer.from(value,'base64');check(b.length>0&&b.length<=limit&&b.toString('base64')===value,'byte bounds');return b;
}
function readSmall(file,max) {
  const s=fs.lstatSync(file);check(s.isFile()&&!s.isSymbolicLink()&&s.nlink===1&&s.size<=max,'invalid cache file');
  const b=fs.readFileSync(file);check(b.length<=max,'cache bounds');return b;
}
const META_FILES=['root.json','timestamp.json','snapshot.json','targets.json'];
const receiptPath=dir=>path.join(path.dirname(dir),path.basename(dir)+'.trust-state.json');
function syncDir(dir) {
  // Directory fsync is qualified on POSIX only; Windows power-loss durability remains open.
  if(process.platform==='win32') return;
  const fd=fs.openSync(dir,'r'); try {fs.fsyncSync(fd);} finally {fs.closeSync(fd);}
}
function atomicBytes(file,value) {
  const dir=path.dirname(file), tmp=path.join(dir,'.state-'+randomUUID());
  try {
    const fd=fs.openSync(tmp,'wx',0o600);
    try {fs.writeFileSync(fd,value);fs.fsyncSync(fd);} finally {fs.closeSync(fd);}
    fs.renameSync(tmp,file);syncDir(dir);
  } finally {fs.rmSync(tmp,{force:true});}
}
function metadataState(dir,flush=false) {
  const state={};
  for(const name of META_FILES) {
    const file=path.join(dir,name);
    try {
      state[name]=sha(readSmall(file,LIMIT));
      if(flush) {const fd=fs.openSync(file,'r+');try{fs.fsyncSync(fd);}finally{fs.closeSync(fd);}}
    } catch(e) {if(e.code!=='ENOENT'||name==='root.json')throw e;}
  }
  return state;
}
function atomicJson(file,value) {atomicBytes(file,JSON.stringify(value));}
function loadReceipt(dir) {
  const raw=readSmall(receiptPath(dir),2048), receipt=JSON.parse(raw);
  check(plain(receipt)&&Object.keys(receipt).sort().join(',')==='lastSeenMs,metadata,v'&&receipt.v===2&&
    Number.isSafeInteger(receipt.lastSeenMs)&&receipt.lastSeenMs>=0&&plain(receipt.metadata)&&
    Object.keys(receipt.metadata).every(k=>META_FILES.includes(k)&&/^[0-9a-f]{64}$/.test(receipt.metadata[k]))&&
    Object.hasOwn(receipt.metadata,'root.json'),'invalid trust receipt');
  return {raw,receipt};
}
function sameState(a,b) {
  return META_FILES.every(k=>a[k]===b[k]);
}
function checkedDir(dir) {
  check(path.isAbsolute(dir),'trusted absolute paths required');
  const d=fs.lstatSync(dir);check(d.isDirectory()&&!d.isSymbolicLink(),'private directory required');
}
function anchoredReceipt(dir,anchor,value) {
  const previous=loadReceipt(dir).raw, next=Buffer.from(JSON.stringify(value));
  // Advance independently first. An interruption between commits leaves a mismatch, never an authorization.
  anchor.advance(previous,next);atomicBytes(receiptPath(dir),next);
}
function beginSession(dir,now,anchor) {
  const {raw,receipt}=loadReceipt(dir);
  anchor.assert(raw);
  check(sameState(receipt.metadata,metadataState(dir)),'trust cache differs from last accepted state; operator recovery required');
  check(Number.isSafeInteger(now)&&now>=receipt.lastSeenMs,'rolled back trust clock');
  // The time floor and metadata hashes are a single atomic record; no separate rollback-able clock file.
  anchoredReceipt(dir,anchor,{v:2,lastSeenMs:now,metadata:receipt.metadata});
  return now;
}
function sealReceipt(dir,now,anchor) {
  const state=metadataState(dir,true);syncDir(dir);
  anchoredReceipt(dir,anchor,{v:2,lastSeenMs:now,metadata:state});
}
// Maintenance primitive only. Caller must quiesce ALL pack writers and child verifiers,
// hold the existing operation locks, and supply a receipt digest from an independent trusted authority.
// Never restore a different root here; root repair/rotation requires the separate trust-bootstrap procedure.
function restoreAccepted({cache,backup,expectedReceiptSha256}) {
  checkedDir(cache);checkedDir(backup);
  check(fs.realpathSync(cache)!==fs.realpathSync(backup),'separate backup required');
  check(typeof expectedReceiptSha256==='string'&&/^[0-9a-f]{64}$/.test(expectedReceiptSha256),'external receipt digest required');
  const release=acquireVerifierSession(cache);
  try {
    const {raw,receipt}=loadReceipt(cache);
    check(sha(raw)===expectedReceiptSha256,'external trust anchor mismatch');
    check(sha(readSmall(path.join(cache,'root.json'),LIMIT))===receipt.metadata['root.json'],'root recovery requires trusted bootstrap');
    // Validate and retain the complete bounded backup BEFORE any write.
    const data=new Map();
    for(const name of META_FILES) {
      if(Object.hasOwn(receipt.metadata,name)) {
        const b=readSmall(path.join(backup,name),LIMIT);
        check(sha(b)===receipt.metadata[name],'backup differs from accepted receipt');data.set(name,b);
      } else {
        try {readSmall(path.join(backup,name),LIMIT);throw Error('unexpected backup metadata');}
        catch(e){if(e.code!=='ENOENT')throw e;}
      }
    }
    for(const name of META_FILES.slice(1)) {
      const file=path.join(cache,name);
      // Refuse special files even in a corrupt cache.
      try {readSmall(file,LIMIT);}catch(e){if(e.code!=='ENOENT')throw e;}
    }
    for(const name of META_FILES.slice(1)) {
      const file=path.join(cache,name);
      if(data.has(name)) atomicBytes(file,data.get(name));
      else fs.rmSync(file,{force:true});
    }
    syncDir(cache);
    check(sameState(receipt.metadata,metadataState(cache)),'recovery incomplete');
    // Never re-seal or lower the external receipt/time floor.
    return true;
  } finally {release();}
}
// Privileged maintenance only, called after admission is disabled and parent guards are held.
function recoverVerifierLock({cache,anchorPath,identity,incident,auditPath}) {
  checkedDir(cache);
  check(typeof incident==='string'&&/^[a-zA-Z0-9._-]{1,128}$/.test(incident),'incident required');
  check(typeof auditPath==='string'&&path.isAbsolute(auditPath),'protected audit path required');
  const release=acquireVerifierGuard(cache);let anchor;
  try {
    const marker=path.join(cache,'.verify-lock'),st=fs.lstatSync(marker);
    check(st.isDirectory()&&!st.isSymbolicLink()&&fs.readdirSync(marker).length===0,'unsafe orphan marker');
    anchor=openAnchor(anchorPath,identity,cache);
    const {raw,receipt}=loadReceipt(cache);anchor.assert(raw);
    check(sameState(receipt.metadata,metadataState(cache)),'inconsistent trust state requires authority recovery');
    try{const a=fs.lstatSync(auditPath);check(a.isFile()&&!a.isSymbolicLink()&&a.nlink===1,'unsafe audit path');}catch(e){if(e.code!=='ENOENT')throw e;}
    const fd=fs.openSync(auditPath,'a',0o600);
    try{fs.writeFileSync(fd,JSON.stringify({incident,identity,action:'authorized-verifier-orphan-removal-intent',receipt:sha(raw)})+'\n');fs.fsyncSync(fd);}finally{fs.closeSync(fd);}
    fs.rmdirSync(marker);syncDir(cache);return true;
  }finally{try{if(anchor)anchor.close();}finally{release();}}
}
function parseBatch(metadata,manifests) {
  check(plain(metadata)&&Object.keys(metadata).length<=64&&Array.isArray(manifests)&&manifests.length>=1&&manifests.length<=257,'batch bounds');
  const files=new Map(), targets=new Map();let total=0;
  for (const [name,value] of Object.entries(metadata)) {
    check(metaName.test(name),'unexpected metadata name');const b=bytes(value,LIMIT);total+=b.length;check(total<=BUDGET,'aggregate bounds');files.set(BASE+name,b);
  }
  for (const value of manifests) {const b=bytes(value,LIMIT),h=sha(b);total+=b.length;check(total<=BUDGET&&!targets.has(h),'batch bounds or duplicate');targets.set(h,b);}
  return {files,targets};
}
async function refreshSnapshot(entry,cache,files) {
  const lib=require(entry);
  const {DownloadHTTPError}=require(path.join(entry,'dist/error.js'));
  class Fetcher extends lib.BaseFetcher {async fetch(url){if(!files.has(url))throw new DownloadHTTPError('offline metadata absent',404);return Readable.toWeb(Readable.from([files.get(url)],{objectMode:false}));}}
  const u=new lib.Updater({metadataDir:cache,metadataBaseUrl:BASE,targetDir:cache,targetBaseUrl:'https://offline.invalid/targets/',fetcher:new Fetcher(),config:{maxRootRotations:8,maxDelegations:0,rootMaxLength:LIMIT,timestampMaxLength:16384,snapshotMaxLength:LIMIT,targetsMaxLength:LIMIT}});
  await u.refresh();
  return u;
}
async function authorizeTargets(u,targets,artifact) {
  // A variant descriptor is a separate exact TUF target, not a manifest.
  // Canonical bytes and path are constructed here from a bounded typed request.
  if(artifact!==undefined){
    check(plain(artifact)&&Object.keys(artifact).sort().join(',')==='format,manifest,sha256,size','artifact schema');
    const {manifest,format,sha256,size}=artifact;
    const hex=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x);
    check(hex(manifest)&&targets.has(manifest)&&hex(sha256)&&
      ['zip32','tholos-v1'].includes(format)&&Number.isSafeInteger(size)&&size>0&&size<=16*1024*1024,'artifact identity');
    const target=await u.getTargetInfo('variants/'+manifest+'/'+format+'.json');
    check(target,'artifact variant not authorized');
    await target.verify(Readable.from([Buffer.from(JSON.stringify({v:1,manifest,format,sha256,size}))]));
  }
  for (const [h,b] of targets) {
    const info=await u.getTargetInfo('manifests/'+h+'.json');check(info,'manifest not authorized in current snapshot');
    await info.verify(Readable.from([b]));
  }
  return [...targets.keys()].sort();
}
async function verifyBatch({entry,cache,anchorPath,identity,metadata,manifests,artifact}) {
  check(path.isAbsolute(entry)&&path.isAbsolute(cache),'trusted absolute paths required');
  const {files,targets}=parseBatch(metadata,manifests);
  const d=fs.lstatSync(cache);check(d.isDirectory()&&!d.isSymbolicLink(),'private cache required');
  const release=acquireVerifierSession(cache);
  let anchor;
  try {
    anchor=openAnchor(anchorPath,identity,cache);
    // Refuse a missing bootstrap; never source root.json from removable media.
    readSmall(path.join(cache,'root.json'),LIMIT);
    for (const name of ['timestamp.json','snapshot.json','targets.json']) {
      const p=path.join(cache,name);try {readSmall(p,LIMIT);} catch(e) {if(e.code!=='ENOENT') throw e;}
    }
    const started=beginSession(cache,Date.now(),anchor);
    const u=await refreshSnapshot(entry,cache,files);
    // Persist the accepted repository state even when the requested target is later rejected.
    // Never re-seal a partially failed refresh or reconstruct a missing receipt automatically.
    sealReceipt(cache,started,anchor);
    return await authorizeTargets(u,targets,artifact);
  } finally {try{if(anchor)anchor.close();}finally{release();}}
}
module.exports={verifyBatch,restoreAccepted,recoverVerifierLock,parseBatch,refreshSnapshot,authorizeTargets};
if(require.main===module) {
  (async()=>{
    let chunks=[],n=0;for await(const b of process.stdin){n+=b.length;check(n<=12*1024*1024,'request limit');chunks.push(b);}
    const r=JSON.parse(Buffer.concat(chunks).toString('utf8'));check(plain(r)&&['manifests,metadata','artifact,manifests,metadata'].includes(Object.keys(r).sort().join(',')),'request schema');
    const verified=await verifyBatch({entry:process.argv[2],cache:process.argv[3],anchorPath:process.argv[4],identity:process.argv[5],...r});process.stdout.write(JSON.stringify({verified}));
  })().catch(()=>{process.stderr.write('TUF verification failed\n');process.exitCode=1;});
}
