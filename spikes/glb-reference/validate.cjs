// CI-only official Khronos validator. No URI fetching or filesystem resolution.
const fs=require('node:fs');
const validator=require('gltf-validator');
const data=fs.readFileSync(0);
if(data.length<20||data.length>16*1024*1024)throw Error('input bounds');
if(validator.version()!=='2.0.0-dev.3.10')throw Error('validator drift');
validator.validateBytes(new Uint8Array(data),{
  format:'glb',maxIssues:100,
  externalResourceFunction:async()=>{throw Error('external resources forbidden');}
}).then(report=>{
  if(!report.issues||!Number.isInteger(report.issues.numErrors))throw Error('invalid report');
  process.stdout.write(JSON.stringify({version:validator.version(),errors:report.issues.numErrors,warnings:report.issues.numWarnings,codes:report.issues.messages.map(x=>x.code)}));
}).catch(e=>{console.error(String(e));process.exitCode=1;});
