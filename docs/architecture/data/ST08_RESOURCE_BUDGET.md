# ST-08 — Resource budget laboratory (2026-12-06)

D-012: Windows 10 x64, dual core circa 2014, 4 GB RAM, Intel HD 4000+ (subject to field survey), 30 fps, installed <2 GB, offline. D-015: load <15 s and zero crashes in 30 minutes on oldest school PC. These are product goals, not per-process budgets. Reuse measurement conventions from ST07_DIFFERENTIAL_PROTOCOL.md (psutil 7.2.2, sampled process tree RSS, logical disk); no shared observer module located in default-branch search, separate trusted lab only. References: https://psutil.readthedocs.io/stable/ and https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_4/nf-dxgi1_4-idxgiadapter3-queryvideomemoryinfo. GPU budget/usage requires instrumented renderer; no inferred VRAM from texture file size.

## Executed locally
resource_lab.py Git blob 2d4db15816e62618c2b2ed6823cd98dec4291491 matches local source SHA256 cbf16533d2524451f3c101624288271c4519feef993a63c61a760a5bcc4d44f2. Python 3.13.5, psutil 7.2.2, Linux x86_64, OS reports 6236819456 bytes total RAM and 5 logical CPUs; container not school PC, host/cgroup limits not established. 18/18 scenarios, 42 worker executions, four 4 MiB blocks per worker (2 MiB repetitive + 2 MiB deterministic pseudo-random), 168 exact roundtrips (672 MiB decoded across all workers), same ordered hashes in all workers, raw and zlib level 6. Each worker retains decoded blocks and stages to disk, not a pure decoder benchmark. Three repetitions per mode/concurrency, worker CPU includes generation, encoding, IO, decoding, hashing, staging; wall includes startup. Max across three repeats for sampled RSS/disk/gaps, median wall and sum of self-reported CPU. No read errors. Refused existing output (exit 2).

| mode | workers | median wall ms | max sampled tree RSS MiB | max logical disk MiB | median sum worker CPU ms | max sample gap ms |
|---|---:|---:|---:|---:|---:|---:|
| raw |1|747.66|119.05|32.00|53.05|14.57|
| raw |2|746.97|230.68|64.00|102.74|20.01|
| raw |4|945.02|458.10|128.00|178.18|31.98|
| deflate |1|959.63|128.41|24.01|280.01|21.96|
| deflate |2|1004.27|254.95|48.03|565.44|28.24|
| deflate |4|1181.46|501.75|96.06|1147.67|28.01|

Descriptive sample, not SLA or upper bound. RSS sums may double-count shared pages, short-lived processes and peaks may be missed; sampling target 10 ms exceeded, logical temporary-file sizes include logs but not physical allocation or filesystem cache. CPU sampled from tree is a lower estimate, worker self CPU is exact within measured scope. System available memory is not isolated to benchmark. No resource cap or admission integration. Raw report supplied as handoff artifact (not committed in this increment). No GPU, real geometry or production renderer measured. Do not equate 4 workers with 4 students or adopt limit from this experiment.

Windows handoff: resource_lab.py plus previous KTX2 lab in portable archive; psutil 7.2.2 installed by operator (version specified, wheel hash not independently pinned for handoff). python resource_lab.py --output resource-report.json ; optional archive-only KTX aggregate using --ktx (Get-Command ktx).Source, new output. Optional whole-suite KTX includes CLI, I/O and prior oracles; inspect nested status/exit codes independently of baseline top-level status. Not executed locally. Next: Windows report, per-codec comparable loading with pre-provisioned assets, representative corpus, physical renderer GPU telemetry and contention with CAS/SQL/DC-03, then propose explicit budgets. No new production dependency, no merge, ST-08 PARTIEL, D-027 unchanged.


## Windows evidence — 2026-12-07
Raw report [Windows](../../../spikes/glb-reference/results/st08-resource-windows-2026-12-07.json), commit 7ac1655. Original SHA256 722fba3a4f86407fc7d35b075d74ff724258f06af73c56511efcc380ced9ab8b (94697 bytes); CRLF normalized to LF (92030 bytes), verified Git blob 10678707d636001b1b45e8488ffe16494c7825a8. Declared harness SHA256 cbf16533d2524451f3c101624288271c4519feef993a63c61a760a5bcc4d44f2 matches documented local source. Windows AMD64, Python 3.14.7, psutil 7.1.1 (7.2.2 unavailable from operator's package index; compatible fallback launcher succeeded), RAM total 34070147072 bytes, 16 logical CPUs. 18/18 staging scenarios, 42 workers, 168 exact roundtrips as reported, 672 MiB cumulative; all exit codes zero, no timeouts, one consistent ordered hash list across all workers. Not independently attested.

| mode | workers | median wall ms | max sampled tree RSS MiB | max logical disk MiB | median sum worker CPU ms | max sample gap ms |
|---|---:|---:|---:|---:|---:|---:|
| raw |1|305.89|49.25|32.00|140.625|47.84|
| raw |2|335.40|86.30|64.00|312.50|88.03|
| raw |4|387.23|176.21|128.00|703.125|192.53|
| deflate |1|497.96|55.05|24.01|312.50|76.21|
| deflate |2|548.50|99.39|48.03|718.75|100.42|
| deflate |4|608.95|199.96|96.06|1609.375|173.99|

Four-worker DEFLATE vs raw: ~24.95% less logical staging disk, ~13.48% greater observed RSS, 2.29x self-reported CPU, ~57.25% higher median wall. Sampling quality is inadequate for hard memory budgets: 22 read errors across 18 scenarios, only 3 samples per raw four-worker trial, gaps up to 192.53 ms vs target 10 ms. Do not compare absolute RSS to Linux as equivalent OS/platform metrics. System available memory fluctuated independently of the workload; physical installed RAM is not the memory budget of the application. No VRAM measurement.

KTX aggregate: exit 0, EXECUTED, 8.4652882 s total, 44.082 MiB observed tree RSS, 263355 bytes observed logical temporary disk, sampled CPU 5.453125 s (lower estimate), 158 samples, max gap 95.06 ms, 16 read errors. The nested KTX report matches the previous Windows report in bytes, encoded/decoded hashes and fidelity metrics for all 54 base samples and all 16 mip probe metrics (checked against GitHub report, excluding timings); same declared KTX binary and harness hashes. 16/18 configurations meet experimental criteria, 15/18 pixel-exact, no new real corpus or GPU. Aggregate CLI suite, not a single texture load or renderer benchmark.

Next: improve observer quality before hard admission thresholds (distinguish process disappearance from read denial, retain final process metrics where available, separate discovery/disk scans from fast sampling and verify observer overhead); reuse existing CAS/admission/DC-03, do not add a competing scheduler. Then per-codec comparable loading on representative corpus and actual target renderer/hardware. CI c989e22: five failed workflows, cause not newly established. No production budget fixed, no merge, ST-08 PARTIEL, D-027 unchanged.
