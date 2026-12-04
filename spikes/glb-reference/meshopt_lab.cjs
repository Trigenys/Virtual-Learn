'use strict';
// Offline lab on deterministic trusted buffers, not a GLB import adapter.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
const zlib = require('node:zlib');
const PIN = '6daea4695c48338363b08022d2fb15deaef6ac09';
const BLOBS = { 'meshopt_encoder.js': 'e080185184a43b97040e06cd985f946c57c4370c',
                'meshopt_decoder.js': '07b368e15040827ddb009ff92001b3450f424a65' };
const sha = b => createHash('sha256').update(b).digest('hex');
const gitBlob = b => createHash('sha1').update(`blob ${b.length}\0`).update(b).digest('hex');
function fixture(name) {
  const positions = [], indices = [];
  if (name === 'fine') {
    positions.push(0,0,0, 1,0,0, 0,1,0, .50001,.5,0, .50011,.5,0, .50001,.5001,0);
    indices.push(0,1,2, 3,4,5);
  } else if (name === 'grid') {
    const n=64;
    for (let y=0;y<n;y++) for (let x=0;x<n;x++) positions.push(x/63,y/63,(x+y)%8/1024);
    for (let y=0;y<n-1;y++) for (let x=0;x<n-1;x++) {
      const a=y*n+x; indices.push(a,a+1,a+n,a+1,a+n+1,a+n);
    }
  } else throw Error('unknown fixture');
  const v=Buffer.alloc(positions.length*4), i=Buffer.alloc(indices.length*4);
  positions.forEach((p,k)=>v.writeFloatLE(p,k*4));
  indices.forEach((p,k)=>i.writeUInt32LE(p,k*4));
  return {name,v,i,count:positions.length/3, indexCount:indices.length};
}
function triangles(buf, count) {
  assert.equal(buf.length%12,0);
  const rows=[];
  for(let k=0;k<buf.length;k+=12) {
    const a=buf.readUInt32LE(k), b=buf.readUInt32LE(k+4), c=buf.readUInt32LE(k+8);
    assert.ok(a<count && b<count && c<count && new Set([a,b,c]).size===3);
    rows.push([`${a},${b},${c}`,`${b},${c},${a}`,`${c},${a},${b}`].sort()[0]);
  }
  return rows.sort();
}
function validate(f,v,i) {
  assert.deepEqual(v,f.v,'vertex bytes changed');
  assert.deepEqual(triangles(i,f.count),triangles(f.i,f.count),'oriented topology changed');
}
function baseline(f) {
  const raw=Buffer.concat([f.v,f.i]), zipped=zlib.deflateSync(raw,{level:9});
  assert.deepEqual(zlib.inflateSync(zipped),raw);
  return {raw_bytes:raw.length,deflate_bytes:zipped.length,raw_sha256:sha(raw)};
}
function provision(root) {
  const files=Object.keys(BLOBS).map(n=>path.join(path.resolve(root),'js',n));
  files.forEach((p,k)=>assert.equal(gitBlob(fs.readFileSync(p)),Object.values(BLOBS)[k],`wrong upstream blob: ${p}`));
  return files.map(p=>require(p));
}
async function main() {
  const arg=process.argv[2];
  const fixtures=['fine','grid'].map(fixture);
  if(arg==='--self-test') {
    for(const f of fixtures) {
      validate(f,Buffer.from(f.v),Buffer.from(f.i));
      const rotated=Buffer.from(f.i);const a=rotated.readUInt32LE(0);rotated.writeUInt32LE(rotated.readUInt32LE(4),0);rotated.writeUInt32LE(rotated.readUInt32LE(8),4);rotated.writeUInt32LE(a,8);
      validate(f,f.v,rotated);
      const flipped=Buffer.from(f.i);flipped.writeUInt32LE(f.i.readUInt32LE(8),4);flipped.writeUInt32LE(f.i.readUInt32LE(4),8);
      assert.throws(()=>validate(f,f.v,flipped));
      const changed=Buffer.from(f.v);changed[0]^=1;assert.throws(()=>validate(f,changed,f.i));
    }
    console.log(JSON.stringify({scope:'self-test only; meshopt not executed',fixtures:fixtures.map(f=>({name:f.name,...baseline(f)}))},null,2));
    return;
  }
  if(!arg || process.argv.length!==3) throw Error('provide pinned upstream checkout or --self-test');
  if(require('node:os').endianness()!=='LE') throw Error('lab requires little endian');
  const [encoder,decoder]=provision(arg);
  assert.ok(encoder.supported && decoder.supported); await Promise.all([encoder.ready,decoder.ready]);
  const cases=[];
  for(const f of fixtures) {
    const samples=[];
    for(let k=0;k<14;k++) {
      let t=process.hrtime.bigint();
      const ev=encoder.encodeVertexBufferLevel(f.v,f.count,12,3,0);
      const ei=encoder.encodeIndexBuffer(f.i,f.indexCount,4);
      const encode_ns=Number(process.hrtime.bigint()-t);
      assert.equal(ev[0],0xa0,'expected vertex codec v0');
      const v=Buffer.alloc(f.v.length), i=Buffer.alloc(f.i.length);
      t=process.hrtime.bigint();
      decoder.decodeVertexBuffer(v,f.count,12,ev);
      decoder.decodeIndexBuffer(i,f.indexCount,4,ei);
      const decode_ns=Number(process.hrtime.bigint()-t);
      validate(f,v,i);
      const encoded=Buffer.concat([ev,ei]);
      if(k>=2) samples.push({encode_ns,decode_ns,vertex_bytes:ev.length,index_bytes:ei.length,encoded_sha256:sha(encoded),meshopt_deflate_bytes:zlib.deflateSync(encoded,{level:9}).length});
    }
    assert.equal(new Set(samples.map(s=>s.encoded_sha256)).size,1,'non-repeatable bytes');
    cases.push({name:f.name,vertex_count:f.count,index_count:f.indexCount,...baseline(f),samples});
  }
  console.log(JSON.stringify({schema:'vl-st08-meshopt-lab/1',upstream:PIN,blobs:BLOBS,node:process.version,platform:process.platform,arch:process.arch,scope:'codec buffers only, not GLB or scientific acceptance',cases},null,2));
}
main().catch(e=>{console.error(e);process.exitCode=1;});
