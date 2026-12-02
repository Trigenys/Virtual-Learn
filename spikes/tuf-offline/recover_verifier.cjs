'use strict';
// Privileged offline maintenance; never callable by pack metadata.
const {recoverVerifierLock}=require('./trust_session.cjs');
const [cache,anchorPath,identity,incident,auditPath]=process.argv.slice(2);
try{if(process.argv.length!==7)throw Error('maintenance arguments');recoverVerifierLock({cache,anchorPath,identity,incident,auditPath});console.log('verifier orphan recovered');}catch(e){console.error('verifier recovery refused');process.exitCode=1;}
