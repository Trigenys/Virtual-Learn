# ST-07 — final qualification contract (candidate, no evidence fabricated)

Existing gates D-001, D-012, D-015, D-027 and D-029 remain authoritative. Same exact asset bytes, scientific fixture, resolution, scenario and physical machine for Babylon.js and Unity. E5 v0.2 is a draft (teacher review required); do not implement or approve the experiment under this storage waiver. No engine/ABI selection by this PR.

## Evidence required (fail closed)

1. Structure: bounded preflight and pinned Khronos validation report, exact asset SHA256, validator version, zero errors; warnings reviewed. Corpus includes malformed structure and valid-but-scientifically-wrong geometry. This proves only tested subset.
2. Science: validated E5 sheet, explicit model and solver IDs/versions, exact signed manifest and asset hashes, independently derived reference measurements, tolerances/units, actual outputs on both quality levels. Same physics independent of frame rate. Synthetic triangle oracle demonstrates the distinction only. Teacher/cofounder validation under D-001/D-027.
3. Compatibility: actual packaged builds of each candidate, precise engine/loader/adapter ABI versions, exact content contract, supported/required extensions, offline resource resolution disabled, successful import/render and scientific checks. A file-format validator never establishes runtime ABI compatibility. Reject missing/unknown. Keep GLB/glTF formats and manifest v1 unchanged until D-015.
4. Target: use existing docs/fiche-releve-pc.md for 3–5 schools and actual oldest representative machine, anonymized device profile. D-012 baseline Windows 10 x64, 4 GB RAM, dual-core, Intel HD 4000+ and 1366x768 subject to survey. D-015: >=30 fps during experience, <15 s load, <2 GB installation, no crash for 30 min, offline. Same E5 fixture on both engines, >=3 runs, cold/warm timing, frame-time p50/p95/p99, 1% lows, process-tree RAM, GPU/shared RAM, paging, disk, quality-level parity; teacher blind test per D-015. Record raw evidence linked to exact builds/asset hashes. Use existing resource budgets, not new success thresholds. No CI VM substituted for school hardware.

## Current status

Reference and synthetic geometry corpus passed on Ubuntu and Windows (CI 47209338978, PR #87 merged 8e38f28). 215 tests per OS; exact reference reports verified. Actual E5 science, native loader ABI, comparative rendering and school target are NOT_EXECUTED: no approved E5, no final engine/build, no completed terrain survey evidence. No status VALIDÉ, no ST-08. Next field evidence must be supplied by POC/field owners; no new issue, no expansion of their tasks.

Signed GLB laboratory admission: preflight and reference adapter required for declared GLB in TrustedPacks.import_archive before CAS publication. Synthetic signed fixtures verify fail-closed missing adapter, malformed header, out-of-range index, valid staging and retry. CI pending. Other legacy prototype entry points, media type authentication, full scientific semantics and engine compatibility remain outside this proof. No runtime engine or production validator chosen.
