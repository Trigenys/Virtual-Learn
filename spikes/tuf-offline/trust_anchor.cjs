'use strict';
// Reference adapter: the authority DB must be independently protected and excluded from client restores.
// No automatic provisioning, no network fallback, no production TPM claim.
const fs=require('node:fs'),path=require('node:path');
const {DatabaseSync}=require('node:sqlite');
const {createHash}=require('node:crypto');
const sha=b=>createHash('sha256').update(b).digest('hex');
function openAnchor(file,identity,cache){
 if(typeof file!=='string'||!path.isAbsolute(file)||typeof identity!=='string'||!/^[a-zA-Z0-9._-]{1,128}$/.test(identity))throw Error('trusted anchor configuration required');
 const st=fs.lstatSync(file);
 if(!st.isFile()||st.isSymbolicLink()||st.nlink!==1)throw Error('invalid anchor file');
 const relative=path.relative(fs.realpathSync(cache),fs.realpathSync(file));
 if(!relative||(!relative.startsWith('..'+path.sep)&&relative!=='..'&&!path.isAbsolute(relative)))throw Error('anchor cannot reside inside cache');
 const db=new DatabaseSync(file);
 try {
  db.exec('PRAGMA busy_timeout=0; PRAGMA synchronous=FULL');
  const row=()=>{const r=db.prepare('SELECT digest,sequence FROM trust_anchor WHERE identity=?').get(identity);if(!r||!/^[0-9a-f]{64}$/.test(r.digest)||!Number.isSafeInteger(r.sequence)||r.sequence<0)throw Error('anchor not provisioned');return r;};
  row();
  return {
   assert(raw){if(row().digest!==sha(raw))throw Error('external trust anchor mismatch');},
   advance(previous,next){
    const result=db.prepare('UPDATE trust_anchor SET digest=?, sequence=sequence+1 WHERE identity=? AND digest=? AND sequence<9007199254740991').run(sha(next),identity,sha(previous));
    if(Number(result.changes)!==1)throw Error('external anchor compare-and-swap failed');
   },
   close(){db.close();}
  };
 }catch(e){db.close();throw e;}
}
module.exports={openAnchor};
