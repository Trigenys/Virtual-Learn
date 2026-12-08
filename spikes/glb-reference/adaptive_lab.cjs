'use strict';
// Trusted offline fixtures only; experimental envelope, not a GLB runtime format.
const A=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path');
const z=require('node:zlib'), {createHash}=require('node:crypto');
const CAP=16*1024*1024, HEADER=28;
const modes=['raw','deflate','meshopt','meshopt-deflate'];
const sha=b=>createHash('sha256').update(b).digest('hex');
function fixture(name,n) {
  const v=Buffer.alloc(n*n*12), i=Buffer.alloc((n-1)*(n-1)*24);
  let offset=0;
  for(let y=0;y<n;y++) for(let x=0;x<n;x++) {
    const k=(y*n+x)*12;
    v.writeFloatLE(x/(n-1),k); v.writeFloatLE(y/(n-1),k+4);
    v.writeFloatLE(name==='irregular'?Math.sin(x*12.7+y*8.3)*.13:((x+y)%8)/1024,k+8);
    if(x<n-1&&y<n-1) { const a=y*n+x; for(const t of [a,a+1,a+n,a+1,a+n+1,a+n]) { i.writeUInt32LE(t,offset); offset+=4; } }
  }
  return {name,v,i};
}
function bounds(vc,ic) { A.ok(Number.isInteger(vc)&&Number.isInteger(ic)&&vc>=3&&ic>=3&&ic%3===0&&vc*12+ic*4<=CAP); }
function frame(f,mode,E) {
  const vc=f.v.length/12,ic=f.i.length/4; bounds(vc,ic);
  let v=f.v,i=f.i;
  if(mode>=2) { v=Buffer.from(E.encodeVertexBufferLevel(v,vc,12,3,0)); A.equal(v[0],0xa0); i=Buffer.from(E.encodeIndexSequence(i,ic,4)); }
  const plain=Buffer.concat([v,i]); A.ok(plain.length<=CAP);
  const payload=mode%2?z.deflateSync(plain,{level:9}):plain;
  const h=Buffer.alloc(HEADER); h.write('VLA1');
  [mode,vc,ic,v.length,i.length,payload.length].forEach((x,j)=>h.writeUInt32LE(x,4+j*4));
  return Buffer.concat([h,payload]);
}
function unframe(b,D) {
  A.ok(b.length>=HEADER&&b.subarray(0,4).toString()==='VLA1');
  const [mode,vc,ic,vn,in_,pn]=Array.from({length:6},(_,j)=>b.readUInt32LE(4+j*4));
  bounds(vc,ic); A.ok(mode<4&&vn>0&&in_>0&&vn+in_<=CAP&&pn===b.length-HEADER);
  if(mode<2) A.ok(vn===vc*12&&in_===ic*4);
  const payload=b.subarray(HEADER);
  const plain=mode%2?z.inflateSync(payload,{maxOutputLength:vn+in_}):payload;
  A.equal(plain.length,vn+in_);
  let v=plain.subarray(0,vn),i=plain.subarray(vn);
  if(mode>=2) { A.equal(v[0],0xa0); const dv=Buffer.alloc(vc*12),di=Buffer.alloc(ic*4); D.decodeVertexBuffer(dv,vc,12,v); D.decodeIndexSequence(di,ic,4,i); v=dv;i=di; }
  return {v,i};
}
function verify(f,g) { A.deepEqual(g.v,f.v); A.deepEqual(g.i,f.i); }
function probes() {
  const f=fixture('small',2);
  for(const mode of [0,1]) { const b=frame(f,mode); verify(f,unframe(b));
    A.throws(()=>unframe(b.subarray(0,b.length-1)));
    const bad=Buffer.from(b);bad.writeUInt32LE(0xffffffff,8);A.throws(()=>unframe(bad));
    const changed=Buffer.from(f.v);changed[0]^=1;A.throws(()=>verify(f,{v:changed,i:f.i}));
  }
  const b=frame(f,1); b.writeUInt32LE(4,12); A.throws(()=>unframe(b));
}
function readFixtures(root) {
  const f=[fixture('small',2),fixture('grid',64),fixture('irregular',64)];
  if(root) for(const name of fs.readdirSync(root).sort()) {
    if(!name.endsWith('.json')) continue;
    const meta=JSON.parse(fs.readFileSync(path.join(root,name),'utf8'));
    const v=fs.readFileSync(path.join(root,name+'.v')),i=fs.readFileSync(path.join(root,name+'.i'));
    bounds(v.length/12,i.length/4);A.equal(sha(v),meta.vertex_sha256);A.equal(sha(i),meta.index_sha256);
    f.push({name,source:meta,v,i});
  }
  return f;
}
async function main() {
  probes(); const root=process.argv[2]; A.ok(root);
  let E,D;const count=root==='--baseline'?2:4;
  if(count===4) { E=require(path.resolve(root,'js/meshopt_encoder.js'));D=require(path.resolve(root,'js/meshopt_decoder.js'));A.ok(E.supported&&D.supported);await Promise.all([E.ready,D.ready]); }
  const cases=[];
  for(const f of readFixtures(process.argv[3])) {
    const rows=modes.slice(0,count).map(mode=>({mode,samples:[]}));
    for(let k=0;k<10;k++) for(let j=0;j<count;j++) {
      const mode=(j+k)%count;let t=process.hrtime.bigint();const b=frame(f,mode,E);const encode_ns=Number(process.hrtime.bigint()-t);
      t=process.hrtime.bigint();const g=unframe(b,D);const decode_ns=Number(process.hrtime.bigint()-t);
      verify(f,g);if(k>=2) rows[mode].samples.push({bytes:b.length,encode_ns,decode_ns,sha256:sha(b)});
    }
    for(const row of rows) A.equal(new Set(row.samples.map(s=>s.sha256)).size,1);
    cases.push({name:f.name,source:f.source||null,vertex_count:f.v.length/12,index_count:f.i.length/4,raw_bytes:f.v.length+f.i.length,rows});
  }
  console.log(JSON.stringify({schema:'vl-st08-adaptive/1',node:process.version,platform:process.platform,arch:process.arch,header_bytes:HEADER,codec_status:count===4?'EXECUTED':'BASELINE_ONLY',cases},null,2));
}
main().catch(e=>{console.error(e);process.exitCode=1;});
