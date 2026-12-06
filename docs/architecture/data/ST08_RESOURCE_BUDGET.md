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
