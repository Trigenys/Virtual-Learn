export function routeQualification({policy,event,files,analysis,complete,match}={}){
  if(policy?.version!==1||typeof match!=="function"||!event||typeof event.name!=="string")throw Error("invalid routing input");
  if(event.name==="workflow_dispatch")return {st06:true,dt01:true,reduced_linux:false,authority_release:event.authority_release===true,legacy_st06_scope:false,reason:"manual-full"};
  const push=event.name==="push",pr=event.name==="pull_request";
  if(!push&&!pr)throw Error("unsupported event");
  if(!(push?policy.legacyPushBranches:policy.legacyPrBranches).includes(event.branch))throw Error("unsupported branch");
  const valid=complete===true&&Array.isArray(files)&&files.length>0&&files.length<=policy.maxPaths&&files.every(x=>typeof x==="string"&&x.length>0&&!/[\0\r\n\\]/.test(x)&&!x.startsWith("/")&&!x.split("/").some(part=>part===".."||part==="."||part===""));
  if(!valid)return {st06:true,dt01:true,reduced_linux:false,authority_release:false,legacy_st06_scope:false,reason:"unavailable-diff-full"};
  const names=[...new Set(files)];
  const legacy=names.some(x=>(push?policy.legacyPushPaths:policy.legacyPrPaths).some(pattern=>match(x,pattern)));
  const fallback=analysis?.fallbackApplied!==false||!Array.isArray(analysis?.gates)||analysis.gates.some(x=>x!=="sql-tests")||!Array.isArray(analysis?.changedFiles)||analysis.changedFiles.length!==names.length||new Set(analysis.changedFiles).size!==names.length||names.some(x=>!analysis.changedFiles.includes(x));
  const global=names.some(x=>policy.globalPaths.includes(x));
  if(fallback||global)return {st06:true,dt01:true,reduced_linux:false,authority_release:false,legacy_st06_scope:legacy,reason:global?"global-change-full":"impact-fallback-full"};
  const dt01=(pr||event.branch==="main")&&analysis.gates.includes("sql-tests");
  // Preserve the legacy reduced matrix only on the explicit development push.
  const reduced=legacy&&push&&event.branch!=="main"&&typeof event.message==="string"&&["tpm(st06):","attest(st06):","deploy(st06):"].some(x=>event.message.includes(x));
  return {st06:legacy,dt01,reduced_linux:reduced,authority_release:false,legacy_st06_scope:legacy,reason:"classified"};
}
