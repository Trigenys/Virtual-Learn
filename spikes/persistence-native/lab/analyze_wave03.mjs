// Offline, dependency-free evidence audit. Input is normalized records from exact CI logs, not cryptographic proof.
import {readFileSync} from "node:fs";
export function analyzeWave03(data){
  const assert=(ok,msg)=>{if(!ok)throw Error(msg)};
  const int=(x)=>Number.isSafeInteger(x)&&x>=0;
  const positive=(x)=>int(x)&&x>0;
  const percentile=(a,p)=>[...a].sort((x,y)=>x-y)[Math.ceil(a.length*p)-1];
  const resources=["stress","low","standard"],profiles=["A","S","T"],journals=["wal","delete"];
  const expected=new Set(), actual=new Set();
  for(const resource of resources)for(const profile of profiles){
    for(const journal of journals){
      for(const repeat of [1,2,3])expected.add(`baseline/${resource}/${profile}/${journal}/${repeat}`);
      expected.add(`contention/${resource}/${profile}/${journal}`);
    }
    for(const variant of ["fresh","keeper"])for(const repeat of [1,2,3])expected.add(`paired/${resource}/${profile}/${variant}/${repeat}`);
    expected.add(`endurance/${resource}/${profile}`);
  }
  assert(data.schema===1&&data.repository==="Trigenys/Virtual-Learn","wrong input");
  const sourceKeys=new Set(data.sources.map(s=>`${s.kind}/${s.resource}/${s.run}/${s.job}`));
  assert(sourceKeys.size===data.sources.length,"duplicate source");
  for(const x of data.records){
    assert(sourceKeys.has(`${x.kind}/${x.resource}/${x.run}/${x.job}`),"unattributed record");
    const key=x.kind==="baseline"?`baseline/${x.resource}/${x.profile}/${x.journal}/${x.repeat}`:x.kind==="paired"?`paired/${x.resource}/${x.profile}/${x.variant}/${x.repeat}`:x.kind==="contention"?`contention/${x.resource}/${x.profile}/${x.journal}`:`endurance/${x.resource}/${x.profile}`;
    assert(expected.has(key)&&!actual.has(key),`unexpected/duplicate ${key}`);actual.add(key);
    const n=x.kind==="contention"?32:x.kind==="endurance"?256:24;
    assert(Array.isArray(x.samples_us)&&x.samples_us.length===n&&x.samples_us.every(positive),`bad samples ${key}`);
    if(x.kind==="baseline"||x.kind==="paired"){
      assert(x.warmup_us.length===4&&x.warmup_us.every(positive)&&positive(x.startup_us)&&positive(x.peak_rss_kib)&&positive(x.sqlite_heap_peak_bytes),`bad metrics ${key}`);
      const w=x.kind==="baseline"?x.worker_queue_service_us:x.queue_service_us;
      assert(w.length===n&&w.every(v=>v.length===2&&v.every(int)),`bad worker ${key}`);
      assert(w.every((v,i)=>v[0]+v[1]<=x.samples_us[i]+2),`worker exceeds ticket ${key}`);
      if(x.kind==="baseline")assert(x.p50_us===percentile(x.samples_us,.5)&&x.p95_us===percentile(x.samples_us,.95)&&x.max_us===Math.max(...x.samples_us),`bad stored percentile ${key}`);
      else{
        assert(int(x.shutdown_us)&&int(x.wal_bytes_before_close),`bad shutdown ${key}`);
        const p=x.admission_operation_finish_us;
        assert(p.length===n&&p.every((v,i)=>v.length===3&&v.every(int)&&v.reduce((a,b)=>a+b,0)<=w[i][1]+3),`bad phases ${key}`);
      }
    }else if(x.kind==="contention"){
      assert(x.rounds===16&&x.accepted===50&&x.refused===16&&x.p95_us===percentile(x.samples_us,.95)&&x.max_us===Math.max(...x.samples_us),`bad contention ${key}`);
    }else if(x.kind==="endurance"){
      assert(x.elapsed_ms>=64000&&x.peak_wal_bytes<16*1024*1024&&x.peak_rss_kib<32768,`endurance budget ${key}`);
      assert(x.epochs.length===8&&x.epochs.every((v,i)=>v.length===7&&v.every(int)&&v[0]===i+1&&v[1]>v[2]&&v[3]===v[4]&&v[3]>0&&v[5]<=x.peak_wal_bytes&&v[6]<=x.peak_rss_kib),`bad checkpoints ${key}`);
    }else throw Error("unknown kind");
  }
  assert(actual.size===expected.size,`missing ${[...expected].filter(x=>!actual.has(x)).join(",")}`);
  const ck=new Set();
  for(const c of data.crashes){
    assert(sourceKeys.has(`crash/low/${c.run}/${c.job}`)&&profiles.includes(c.profile)&&["before","after"].includes(c.boundary)&&c.kill===`HOST_SIGKILL_CONFIRMED wal ${c.boundary} keeper_seed ${c.profile}`&&c.pass===`VL_KEEPER_CRASH_PASS ${c.profile} ${c.boundary}`,"bad crash evidence");
    const key=c.profile+"/"+c.boundary;assert(!ck.has(key),"duplicate crash");ck.add(key);
  }
  assert(ck.size===6,"missing crash cases");
  const observedMax=(xs)=>{const values=xs.filter(x=>typeof x==="number");return values.length?Math.max(...values):null;};
  const summary=[];
  for(const kind of ["baseline","contention","paired","endurance"])for(const resource of resources){
    for(const variant of kind==="paired"?["fresh","keeper"]:kind==="endurance"?["wal"]:journals){
      const rows=data.records.filter(x=>x.kind===kind&&x.resource===resource&&(kind==="paired"?x.variant===variant:kind==="endurance"?true:x.journal===variant));
      const a=rows.flatMap(x=>x.samples_us);
      summary.push({kind,resource,variant,records:rows.length,n:a.length,p50_us:percentile(a,.5),p95_us:percentile(a,.95),p99_us:percentile(a,.99),max_us:Math.max(...a),above100ms:a.filter(x=>x>100000).length,above250ms:a.filter(x=>x>250000).length,peak_rss_kib:observedMax(rows.map(x=>x.peak_rss_kib)),peak_wal_bytes:observedMax(rows.map(x=>x.peak_wal_bytes??x.wal_bytes_before_close))});
    }
  }
  return {record_count:actual.size,crash_count:ck.size,sample_count:data.records.reduce((n,x)=>n+x.samples_us.length,0),summary};
}
if (process.argv.length!==3) { console.error("usage: node analyze_wave03.mjs evidence.json"); process.exit(2); }
try { console.log(JSON.stringify(analyzeWave03(JSON.parse(readFileSync(process.argv[2],"utf8"))),null,2)); } catch (e) { console.error(e.message); process.exitCode=1; }
