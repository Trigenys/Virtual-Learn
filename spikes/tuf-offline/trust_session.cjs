'use strict';
// Experimental offline trust bridge. The caller provisions a private trusted cache.
const fs = require('node:fs');
const path = require('node:path');
const { Readable } = require('node:stream');
const { createHash, randomUUID } = require('node:crypto');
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
  const s=fs.lstatSync(file);check(s.isFile()&&!s.isSymbolicLink()&&s.size<=max,'invalid cache file');
  const b=fs.readFileSync(file);check(b.length<=max,'cache bounds');return b;
}
function persistClock(dir,now) {
  const file=path.join(dir,'trust-clock.json'), tmp=path.join(dir,'.clock-'+randomUUID());
  const old=JSON.parse(readSmall(file,128));
  check(plain(old)&&Object.keys(old).length===1&&Number.isSafeInteger(old.lastSeenMs)&&old.lastSeenMs>=0&&now>=old.lastSeenMs,'missing/rolled back trust clock');
  const fd=fs.openSync(tmp,'wx',0o600);
  try {fs.writeFileSync(fd,JSON.stringify({lastSeenMs:now}));fs.fsyncSync(fd);} finally {fs.closeSync(fd);}
  try {fs.renameSync(tmp,file);} finally {fs.rmSync(tmp,{force:true});}
}
async function verifyBatch({entry,cache,metadata,manifests}) {
  check(path.isAbsolute(entry)&&path.isAbsolute(cache),'trusted absolute paths required');
  const lib=require(entry); // version-specific error adapter; no custom TUF implementation
  const {DownloadHTTPError}=require(path.join(entry,'dist/error.js'));
  check(plain(metadata)&&Object.keys(metadata).length<=64&&Array.isArray(manifests)&&manifests.length>=1&&manifests.length<=257,'batch bounds');
  const files=new Map(), targets=new Map();let total=0;
  for (const [name,value] of Object.entries(metadata)) {
    check(metaName.test(name),'unexpected metadata name');const b=bytes(value,LIMIT);total+=b.length;check(total<=BUDGET,'aggregate bounds');files.set(BASE+name,b);
  }
  for (const value of manifests) {const b=bytes(value,LIMIT),h=sha(b);total+=b.length;check(total<=BUDGET&&!targets.has(h),'batch bounds or duplicate');targets.set(h,b);}
  const d=fs.lstatSync(cache);check(d.isDirectory()&&!d.isSymbolicLink(),'private cache required');
  const lock=path.join(cache,'.verify-lock');fs.mkdirSync(lock,{mode:0o700});
  try {
    // Refuse a missing bootstrap; never source root.json from removable media.
    readSmall(path.join(cache,'root.json'),LIMIT);
    for (const name of ['timestamp.json','snapshot.json','targets.json']) {
      const p=path.join(cache,name);try {readSmall(p,LIMIT);} catch(e) {if(e.code!=='ENOENT') throw e;}
    }
    persistClock(cache,Date.now());
    class Fetcher extends lib.BaseFetcher {async fetch(url){if(!files.has(url))throw new DownloadHTTPError('offline metadata absent',404);return Readable.toWeb(Readable.from([files.get(url)],{objectMode:false}));}}
    const u=new lib.Updater({metadataDir:cache,metadataBaseUrl:BASE,targetDir:cache,targetBaseUrl:'https://offline.invalid/targets/',fetcher:new Fetcher(),config:{maxRootRotations:8,maxDelegations:0,rootMaxLength:LIMIT,timestampMaxLength:16384,snapshotMaxLength:LIMIT,targetsMaxLength:LIMIT}});
    await u.refresh();
    for (const [h,b] of targets) {
      const info=await u.getTargetInfo('manifests/'+h+'.json');check(info,'manifest not authorized in current snapshot');
      await info.verify(Readable.from([b]));
    }
    return [...targets.keys()].sort();
  } finally {fs.rmdirSync(lock);}
}
module.exports={verifyBatch};
if(require.main===module) {
  (async()=>{
    let chunks=[],n=0;for await(const b of process.stdin){n+=b.length;check(n<=12*1024*1024,'request limit');chunks.push(b);}
    const r=JSON.parse(Buffer.concat(chunks).toString('utf8'));check(plain(r)&&Object.keys(r).sort().join(',')==='manifests,metadata','request schema');
    const verified=await verifyBatch({entry:process.argv[2],cache:process.argv[3],...r});process.stdout.write(JSON.stringify({verified}));
  })().catch(()=>{process.stderr.write('TUF verification failed\n');process.exitCode=1;});
}
