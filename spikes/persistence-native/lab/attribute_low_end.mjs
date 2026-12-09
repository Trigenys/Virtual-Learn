// Descriptive phase attribution; not a causal model or proof of fsync latency.
// First run analyze_wave03.mjs to validate the full normalized evidence corpus.
import {readFileSync} from "node:fs";
function attributeLowEnd(data){
 const assert=(ok,msg)=>{if(!ok)throw Error(msg)};
 const keys=new Set(), groups={fresh:[],keeper:[]};
 const int=x=>Number.isSafeInteger(x)&&x>=0;
 const phases=["queue","admission","operation","finish","unattributed"];
 for(const x of data.records.filter(x=>x.kind==="paired"&&x.resource==="low")){
  const key=`${x.variant}/${x.profile}/${x.repeat}`;
  assert(Object.hasOwn(groups,x.variant)&&["A","S","T"].includes(x.profile)&&[1,2,3].includes(x.repeat)&&!keys.has(key),"unexpected or duplicate "+key);keys.add(key);
  assert(x.samples_us.length===24&&x.queue_service_us.length===24&&x.admission_operation_finish_us.length===24,"incomplete "+key);
  for(let i=0;i<24;i++){
   const t=x.samples_us[i],w=x.queue_service_us[i],p=x.admission_operation_finish_us[i];
   assert(w.length===2&&p.length===3&&[t,...w,...p].every(int)&&t>0&&w[0]+w[1]<=t+2&&p.reduce((a,b)=>a+b,0)<=w[1]+3,"inconsistent timing "+key);
   const [q]=w,[a,o,c]=p,values=[q,a,o,c,Math.max(0,t-q-a-o-c)];
   const max=Math.max(...values),dominant=values.filter(v=>v===max).length===1?phases[values.indexOf(max)]:"tie";
   groups[x.variant].push({profile:x.profile,repeat:x.repeat,sample:i+1,t,values,dominant});
  }
 }
 assert(keys.size===18,"missing paired record");
 return Object.fromEntries(Object.entries(groups).map(([k,rows])=>{
  const slow=rows.filter(x=>x.t>100000),counts={};
  for(const x of slow)counts[x.dominant]=(counts[x.dominant]??0)+1;
  return [k,{samples:rows.length,above100ms:slow.length,dominant:counts,byProfile:Object.fromEntries(["A","S","T"].map(p=>[p,slow.filter(x=>x.profile===p).length])),slow:slow.sort((a,b)=>b.t-a.t)}];
 }));
}
if(process.argv.length!==3){console.error("usage: node attribute_low_end.mjs evidence.json");process.exit(2);}
try{console.log(JSON.stringify(attributeLowEnd(JSON.parse(readFileSync(process.argv[2],"utf8"))),null,2));}catch(e){console.error(e.message);process.exitCode=1;}
