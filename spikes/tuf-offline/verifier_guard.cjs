'use strict';
// A persistent SQLite guard, separate from the crash marker. Never unlink the guard database.
const fs=require('node:fs'),path=require('node:path');
const {DatabaseSync}=require('node:sqlite');
function acquireVerifierGuard(cache){
 const file=path.join(path.dirname(cache),path.basename(cache)+'.verifier-guard.sqlite');
 try{const st=fs.lstatSync(file);if(!st.isFile()||st.isSymbolicLink()||st.nlink!==1)throw Error('unsafe verifier guard');}catch(e){if(e.code!=='ENOENT')throw e;}
 const db=new DatabaseSync(file);
 try{db.exec('PRAGMA busy_timeout=0; BEGIN IMMEDIATE');}catch(e){db.close();throw Error('active verifier guard',{cause:e});}
 return ()=>db.close();
}
function acquireVerifierSession(cache){
 const release=acquireVerifierGuard(cache),marker=path.join(cache,'.verify-lock');
 try{fs.mkdirSync(marker,{mode:0o700});}catch(e){release();throw e;}
 return ()=>{try{fs.rmdirSync(marker);}finally{release();}};
}
module.exports={acquireVerifierGuard,acquireVerifierSession};
