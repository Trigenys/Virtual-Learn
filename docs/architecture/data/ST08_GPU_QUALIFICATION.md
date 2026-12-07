# ST-08 — GPU resource qualification, WebGL candidate (2026-12-07)

## Scope
D-012/D-015 remain the school target: 4 GB RAM, integrated Intel HD 4000+ (subject to survey), 30 fps, load <15 s, offline. No engine decision. WebGL2 is an independent portability probe, not Unity/Babylon renderer qualification. Reuses prior texture-fidelity principle with a deliberately simple exact RGBA8 oracle on 64 sampled points per texture; not a full texture/image scientific oracle.

Reference APIs: https://developer.mozilla.org/en-US/docs/Web/API/WebGL_API/Compressed_texture_formats ; https://developer.mozilla.org/en-US/docs/Web/API/WEBGL_compressed_texture_s3tc ; https://developer.mozilla.org/en-US/docs/Web/API/EXT_disjoint_timer_query ; https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_4/ns-dxgi1_4-dxgi_query_video_memory_info . DXGI reports process-specific budget/usage; no WebGL physical VRAM inference. No attempt to allocate until OOM.

## Protocol
Single offline HTML laboratory, no Python/native dependency/network or installation. Source spikes/glb-reference/gpu_webgl_lab.html, Git blob 6edfdc1b2f886c6b67063c75fcc3f5bad301722f, SHA256 36938ef988160da34a8dd34886163bb190d618af085826443cc5eae5a328994e, matches local handoff. WebGL2, RGBA8, BC1 opaque and BC3 alpha via S3TC extension; unsupported configurations recorded, not silently substituted. Synthetic quadrant colors/alpha, distinct seed per texture, sizes 256/1024/2048, 1 or 4 simultaneous resident textures, 3 repetitions per configuration = 54 trials, 8640 sampled pixel checks if all formats execute. GPU shader texelFetch to independent RGBA8 framebuffer, readPixels, exact RGBA comparison, GL error/context-loss checks. Each trial releases resources; stops after first failure. Upload wall includes GL calls and finish; draw/readback wall includes readPixels, JS oracle and finish. Optional disjoint-aware timer query wraps draw/readback loop, not pure shader or upload time; null for absent/invalid timer. Maximum requested logical texture data 64 MiB per trial, not an actual GPU memory cap (driver allocations and CPU copies additional). One mip level only, no KTX2 transcoder, no BC7/ETC2/ASTC or real asset test. Software renderer string flagged where recognizable; absence of flag not proof of hardware. VRAM remains null. Browser-local JSON generated automatically, manual save fallback.

## Local evidence and handoff
Node v22.16.0 syntax check passed, 15/15 fixture checks (sizes and representative RGBA/block endpoints). At 2048x2048 and four textures logical bytes RGBA8 67108864 / BC1 8388608 / BC3 16777216. Chromium local policy blocked file:// loading; testing same HTML content produced PARTIAL, WebGL2 unavailable, zero graphical trials. No GPU or software-renderer benchmark is claimed. Handoff Lancer-ST08-GPU.html, double-click in installed Edge/Chrome; keep tab foreground, send gpu-report-*.json even PARTIAL. No special browser flags required or security setting changes requested. Full execution and automatic file download on actual Windows browser pending. Local report does not attest physical GPU usage.

Next: validate actual adapter report, then KTX2 transcode to supported GPU block format and representative content; native renderer budget/usage (DXGI local/nonlocal), upload and residency under controlled pressure, actual school hardware, integrate with existing Storage Admission/CAS/DC-03 without duplicate scheduler. CI previous ad10151 five failed workflows, cause not newly established. ST-08 PARTIEL, D-027 unchanged, no merge or production adoption.


## Windows WebGL execution — 2026-12-07
Raw report [Windows](../../../spikes/glb-reference/results/st08-gpu-webgl-windows-2026-12-07.json), commit 646713f. Exact uploaded bytes 28561, SHA256 9c17ad176d5007ae01420fa68c9f0d8a9cbe2a23e5d64bc51cd43ea2c39c194e, Git blob bbe9529659d5236e6c88cebd891cc675fb33f1ad verified by local computation and remote readback. Report schema vl-st08-gpu-webgl/1, EXECUTED, 15 fixture checks; 54/54 PASS, full unique 3 formats x 3 dimensions x 2 texture counts x 3 repeats, 8640/8640 checked pixels match, max channel error 0, all 54 timer queries AVAILABLE. All logical/upload byte counts and checked pixel counts independently recomputed from parameters. Report does not include source hash, browser version, or independent execution attestation; do not claim cryptographic binding to harness. Report renderer ANGLE (Intel UHD Graphics 0x00009A60, D3D11), software_indicated false; integrated graphics reported, not evidence on the NVIDIA adapter or Intel HD 4000 target. Max texture dimension 16384, max texture units 16, S3TC and sRGB S3TC extensions reported; BPTC and RGTC also advertised, not experimentally exercised. Physical VRAM null throughout.

Median times, three observations per configuration. Each tuple = upload wall ms / draw+readback wall ms / GPU query ms (includes draw/readback sequence, not isolated shader time). No frame-rate inference.

| Dimension | Textures | RGBA8 | BC1 | BC3 |
|---|---:|---|---|---|
| 256 |1|1.1/1.5/0.703|0.3/0.8/0.501|0.3/1.0/0.639|
| 256 |4|1.5/3.7/3.132|0.9/2.6/2.336|1.0/2.6/2.445|
| 1024 |1|3.4/2.7/1.064|0.7/1.1/0.708|1.3/1.0/0.660|
| 1024 |4|5.7/7.7/5.830|2.4/3.7/3.336|4.1/4.3/3.785|
| 2048 |1|7.2/7.4/3.815|1.8/1.4/0.970|3.4/2.0/1.086|
| 2048 |4|14.5/18.2/15.925|7.4/4.5/3.987|13.3/5.8/5.092|

Four 2048² textures: logical payload 64/8/16 MiB, BC1/BC3 reduce bytes 87.5%/75%, upload median -48.97%/-8.28%, draw/readback median -75.27%/-68.13%, query median -74.96%/-68.03%. These are descriptive synthetic comparisons; formats represent different alpha capabilities, fixtures deliberately use representable colors, only 64 sampled points per texture, no full-frame fidelity or general losslessness. No randomized order, 3 repeats, browser/driver timing and stalls included; no physical VRAM, mip chain, actual scene, KTX2 transcoding or hard budget. Do not equate logical payload savings with measured VRAM savings or 30 fps target. Native GPU telemetry remains a separate gate.

Next: KTX2-to-GPU actual transcode and upload on identical content with RGBA8 reference, compare errors and sizes across compatible BC formats and fallback, then integrate evidence into existing admission/CAS/DC-03 without new competing scheduler. D-027 unchanged, ST-08 PARTIEL, no merge. CI ef791f2 five failed workflows, cause not newly established.
