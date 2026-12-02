// ST-06 isolated proof: real TUF client, synthetic keys and content only.
// TUF_MODULE is an absolute path to the explicitly selected installed package.
const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { Readable } = require('node:stream');
const { createHash, generateKeyPairSync, sign } = require('node:crypto');
const { createRequire } = require('node:module');
const entry = process.env.TUF_MODULE;
assert(entry && path.isAbsolute(entry), 'Set TUF_MODULE to the installed package path');
const lib = require(entry);
const fromTuf = createRequire(require.resolve(entry));
const fromModels = createRequire(fromTuf.resolve('@tufjs/models'));
const { canonicalize } = fromModels('@tufjs/canonical-json');
// Version-specific fixture support only: missing metadata is represented as HTTP 404.
const { DownloadHTTPError } = require(path.join(entry, 'dist/error.js'));
const sha = b => createHash('sha256').update(b).digest('hex');
const json = o => Buffer.from(JSON.stringify(o));
const canon = o => Buffer.from(canonicalize(o));
const future = () => new Date(Date.now()+86400000).toISOString();
const past = () => new Date(Date.now()-86400000).toISOString();
const key = () => {
  const {publicKey,privateKey} = generateKeyPairSync('ed25519');
  const data = {keytype:'ed25519',scheme:'ed25519',keyval:{public:publicKey.export({format:'der',type:'spki'}).subarray(-32).toString('hex')}};
  return {id:sha(canon(data)),data,privateKey};
};
const metadata = (type,version,fields={},expires=future()) => ({_type:type,spec_version:'1.0.31',version,expires,...fields});
const signed = (body,keys) => json({signed:body,signatures:keys.map(k=>({keyid:k.id,sig:sign(null,canon(body),k.privateKey).toString('hex')}))});
const descriptor = (version,b) => ({version,length:b.length,hashes:{sha256:sha(b)}});
const META = 'https://offline.invalid/metadata/';
const TARGET = 'https://offline.invalid/targets/';
const NAME = 'packs/pct/manifest.json';
const LIMIT = 262144;
class OfflineFetcher extends lib.BaseFetcher {
  constructor(files){super();this.files=files;this.requests=[];}
  async fetch(url){
    this.requests.push(url);
    // Exact keys only, no URI-to-filesystem conversion and no network fallback.
    if(!this.files.has(url)) throw new DownloadHTTPError('absent from offline medium',404);
    const bytes=this.files.get(url);
    assert(bytes.length<=LIMIT,'fixture medium size limit');
    // tuf-js >=5 uses WHATWG streams for BaseFetcher.fetch; TargetFile.verify still uses Node streams.
    return Readable.toWeb(Readable.from([bytes], {objectMode:false}));
  }
}
function repo(t){
  const roots=[key(),key(),key()], timestamp=key(), snapshot=key(), targets=key();
  const role=(ks,threshold=1)=>({keyids:ks.map(k=>k.id),threshold});
  const rootBody=(version,rs=roots)=>metadata('root',version,{consistent_snapshot:true,keys:Object.fromEntries([...rs,timestamp,snapshot,targets].map(k=>[k.id,k.data])),roles:{root:role(rs,2),timestamp:role([timestamp]),snapshot:role([snapshot]),targets:role([targets])}});
  const bootstrap=signed(rootBody(1),roots.slice(0,2));
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'expertise-tuf-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const trusted=path.join(dir,'trusted'), output=path.join(dir,'output');
  fs.mkdirSync(trusted);fs.mkdirSync(output);
  // Provision from a separate trusted source, NEVER from imported repository files.
  fs.writeFileSync(path.join(trusted,'root.json'),bootstrap);
  const files=new Map();
  const publish=(version=1,opts={})=>{
    const raw=json({v:1,pack:'pct',version:String(version),platform:'win-x64',sequence:version,assets:[{sha256:sha(Buffer.from('synthetic asset')),size:15,media_type:'application/octet-stream',purpose:'fixture'}],dependencies:[]});
    const targetMetadata=signed(metadata('targets',version,{targets:{[NAME]:{length:raw.length,hashes:{sha256:sha(raw)}}}},opts.targetsExpiry||future()),opts.targetKeys||[targets]);
    const snap=signed(metadata('snapshot',version,{meta:{'targets.json':descriptor(version,targetMetadata)}}),[snapshot]);
    const ts=signed(metadata('timestamp',version,{meta:{'snapshot.json':descriptor(version,snap)}},opts.timestampExpiry||future()),[timestamp]);
    files.set(META+'timestamp.json',ts);files.set(META+version+'.snapshot.json',snap);files.set(META+version+'.targets.json',targetMetadata);
    files.set(TARGET+'packs/pct/'+sha(raw)+'.manifest.json',raw);
    return raw;
  };
  const client=()=>new lib.Updater({metadataDir:trusted,metadataBaseUrl:META,targetDir:output,targetBaseUrl:TARGET,fetcher:new OfflineFetcher(files),config:{maxRootRotations:8,maxDelegations:4,rootMaxLength:LIMIT,timestampMaxLength:16384,snapshotMaxLength:LIMIT,targetsMaxLength:LIMIT}});
  const verify=async(raw,u=client())=>{
    await u.refresh();const info=await u.getTargetInfo(NAME);assert(info,'target not authorized');
    // Reuse the TUF library's target verification on exact manifest bytes.
    await info.verify(Readable.from([raw]));return true;
  };
  return {roots,rootBody,bootstrap,files,publish,client,verify,trusted};
}
test('trusted root and signed metadata verify exact target offline',async t=>{const r=repo(t),raw=r.publish();assert.equal(await r.verify(raw),true);});
test('modified target rejected',async t=>{const r=repo(t),raw=r.publish();await assert.rejects(r.verify(Buffer.concat([raw,Buffer.from(' ')])));});
test('wrong targets signing key rejected',async t=>{const r=repo(t),raw=r.publish(1,{targetKeys:[key()]});await assert.rejects(r.verify(raw));});
test('expired timestamp rejected on fresh client',async t=>{const r=repo(t),raw=r.publish(1,{timestampExpiry:past()});await assert.rejects(r.verify(raw));});
test('expired targets rejected',async t=>{const r=repo(t),raw=r.publish(1,{targetsExpiry:past()});await assert.rejects(r.verify(raw));});
test('mix and match snapshot rejected',async t=>{const r=repo(t);r.publish(1);const old=r.files.get(META+'1.snapshot.json');const raw=r.publish(2);r.files.set(META+'2.snapshot.json',old);await assert.rejects(r.verify(raw));});
test('metadata rollback rejected with persistent trusted cache',async t=>{const r=repo(t);await r.verify(r.publish(2));await assert.rejects(r.verify(r.publish(1)));});
test('root rotation requires old and new threshold',async t=>{const r=repo(t),raw=r.publish(),next=[key(),key(),key()];r.files.set(META+'2.root.json',signed(r.rootBody(2,next),[...r.roots.slice(0,2),...next.slice(0,2)]));await r.verify(raw);assert.equal(JSON.parse(fs.readFileSync(path.join(r.trusted,'root.json'))).signed.version,2);});
test('rotation missing old threshold rejected',async t=>{const r=repo(t),raw=r.publish(),next=[key(),key(),key()];r.files.set(META+'2.root.json',signed(r.rootBody(2,next),[r.roots[0],...next.slice(0,2)]));await assert.rejects(r.verify(raw));});
test('rotation missing new threshold rejected',async t=>{const r=repo(t),raw=r.publish(),next=[key(),key(),key()];r.files.set(META+'2.root.json',signed(r.rootBody(2,next),[...r.roots.slice(0,2),next[0]]));await assert.rejects(r.verify(raw));});
test('unknown target not authorized',async t=>{const r=repo(t);r.publish();const u=r.client();await u.refresh();assert.equal(await u.getTargetInfo('packs/other/manifest.json'),undefined);});
test('missing offline snapshot fails closed',async t=>{const r=repo(t),raw=r.publish();r.files.delete(META+'1.snapshot.json');await assert.rejects(r.verify(raw));});
test('download verified target from offline medium',async t=>{const r=repo(t),raw=r.publish();const u=r.client();await u.refresh();const info=await u.getTargetInfo(NAME);const f=await u.downloadTarget(info);assert.deepEqual(fs.readFileSync(f),raw);});
test('download corrupted target fails verification',async t=>{const r=repo(t),raw=r.publish();const bad=Buffer.from(raw);bad[0]^=1;r.files.set(TARGET+'packs/pct/'+sha(raw)+'.manifest.json',bad);const u=r.client();await u.refresh();const info=await u.getTargetInfo(NAME);await assert.rejects(u.downloadTarget(info));});
