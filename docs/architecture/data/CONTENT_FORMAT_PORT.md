# Candidate: engine-independent pack transport and TholosVault reuse

2026-12-03 — user authorization to start ST-07 implementation and upstream
hardening. No ratification of production format or Rust runtime under D-027.
No ST-08 execution until a bounded sequencing amendment is approved. No
dependency added by this PR; the actual native adapter is contingent on
upstream hardening and review.

## Separation of contracts
- Windows installer (MSI/EXE) independent of content containers.
- PackRelease / ResolvedDependencyManifest already specify artifact variants
  and exact digests: reuse that contract, no new v1 manifest fields or DDL.
- Logical asset identity: existing SHA-256, exact size, signed TUF manifest and
  transitive closure. The selected container's exact bytes/format must be bound
  to a signed variant before final qualification; current v1 lab does not
  provide that binding. No BLAKE3/Merkle/CRC as a substitute for authorization.
- Format adapter: explicit trusted selection, bounded private staging,
  exact manifest/asset set, SHA-256 and length checks, no arbitrary extracted
  filenames, failure cleanup; CAS publication and SQLite lifecycle remain
  centralized. ZIP32 delegates to existing staged_archive. THOLOS_V1 is
  recognized but disabled, with no silent fallback. The adapter returns staged
  paths in this increment, not a second file registry.
- Future ContentRead port: verified immutable handle, stat and read_at(offset,
  caller buffer), deterministic EOF, bounded bytes/inflight, no untrusted path
  or native pointer. Only open authenticated active release and authorized
  dependency; recheck exact identity on materialization. Engine adapters consume
  the common read contract or materialized CAS; loader ABI is a separate
  versioned capability and must be qualified on each actual build.
- Future .vlpack: candidate application profile over tholos v1, not a new binary
  container, not a claim about a published format. Same logical manifest and
  assets; compare ZIP transport and TholosVault on identical bytes.

## Upstream review and evidence
[TholosVault revision 4c2529c](https://github.com/Trigenys/tholosvault/tree/4c2529c57b7dafa46c338786fb097b439e37cb84),
Apache-2.0, vault-core 0.1.0; spec v1 explicitly draft/unpublished. Existing
Archive::open/read_range_into/write_file_to, chunk cache (index-scoped), diff,
FastCDC/zstd and parity. CI 46420518735 success, historic benchmark report
78aa77a is not Virtual Learn proof (H4/H9 refuted; H6/H7/H8 not measured).
[Upstream PR #39](https://github.com/Trigenys/tholosvault/pull/39) addresses
impossible table counts and fallible allocation; CI pending. Remaining:
per-caller limits before allocating/decoding, exact frame/window bound, section
layout/parity bounds, private immutable snapshot before mmap, cache namespace
per archive, fuzz tests and signed archive integration. RFC 8878 and memmap2
safety docs support these requirements. No install or mount driver required.
Only enable adapter after upstream qualification and dependency/SBOM review;
pinned commit, no dynamic DLL or executable from pack, no CLI requirement in
production. Start with bounded stream into existing CAS, compare archive-only
storage against CAS and hybrid without changing GC/quotas yet.

## Evidence plan (existing milestones, no new issue)
ST-07: shared format port, identical signed corpus, invalid/unsupported format
fail closed, compare adapters under existing guard. ST-08: compression, parity
and quotas; ST-09: cache and range; ST-10: coordinated references/GC; ST-11:
repair/restore; DT-06: performance on target. All later execution remains
subject to sequencing authorization. D-015, D-029, science and terrain gates
unchanged; no engine choice, no actual Rust integration or final ABI claim.

## Research and admission ordering (ST-07, 2026-12-04)

- Xia et al., [FastCDC, USENIX ATC 2016](https://www.usenix.org/conference/atc16/technical-sessions/presentation/xia), and [IEEE TPDS 2020](https://ieeexplore.ieee.org/abstract/document/9055082/): evaluate content-defined chunking on the same corpus as ZIP; published throughput is not a Virtual Learn measurement (ST-08/DT-06).
- Fifield, [A better zip bomb, USENIX WOOT 2019](https://www.usenix.org/conference/woot19/presentation/fifield): expansion can be extreme without recursion. Keep actual expanded bytes, input, entry count and time bounded; format-specific attacks do not automatically transfer to Tholos.
- Samuel et al., [Survivable Key Compromise in Software Update Systems, CCS 2010](https://theupdateframework.io/papers/survivable-key-compromise-ccs2010.pdf): preserve authorization, freshness and consistency separately from internal archive integrity.
- [RFC 8878](https://www.rfc-editor.org/rfc/rfc8878.html) and [RFC 9659](https://www.rfc-editor.org/rfc/rfc9659.html): bound decoder resources and fuzz malformed input; HTTP-specific window rules are not a local pack profile.

Increment: reuse the existing signed TUF closure and ZIP limits; reject unsupported format and invalid limits, then authenticate before invoking the transport parser. This deliberately permits trusted TUF metadata to advance even if archive staging later fails (existing verifier anti-rollback semantics). No CAS publication/SQL registration on rejected admission. The exact physical archive digest is still not authorized by the current v1 lab; no claim that signed manifests authorize arbitrary container bytes. Tests use actual signed fixture and parser/trust sentinels. New CI pending at commit creation; no new dependencies or infrastructure.

R&D hypothesis (not a novelty claim): resource-bounded admission combining authorized logical closure, physical artifact binding, codec memory limits and resource consumption on school hardware. Compare ZIP/CAS/Tholos on the same bytes and cold/warm runs; report rejection latency, peak RSS, disk high-water mark, CPU and false rejection of legitimate assets. No change to ST-08 sequencing or production baseline.

## Physical identity primitive and research (2026-12-04)

Sources: [Dolstra, PhD thesis, 2006](https://research-portal.uu.nl/en/publications/the-purely-functional-software-deployment-model/), [Torres-Arias et al., USENIX Security 2019](https://www.usenix.org/conference/usenixsecurity19/presentation/torres-arias), [Uptane, IEEE 2018](https://doi.org/10.1109/MVT.2017.2778751), [TUF specification v1.0.37](https://theupdateframework.github.io/specification/v1.0.37/index.html). Immutable artifacts, explicit dependencies and exact target length/hash are established techniques, not claimed novel. Provenance attestation is distinct from authorization and scientific validity.

Reuse ZIP's existing bounded private snapshot; optional typed ArchiveIdentity checks expected size before copy and SHA-256 over the bytes actually copied, before parsing. No additional copy or unbounded buffer. Tests cover a valid bound archive, same-size logically equivalent repack, malformed identity, wrong size and no parser invocation on rejection. No new runtime dependency. This is a byte-identity primitive only: passing an expected digest is not authentication. Legacy lab admission remains unchanged, and TrustedPacks does not expose a caller-supplied digest bypass. Next: derive the descriptor only from an authenticated target/variant in the same anchored TUF snapshot, with equivalent behavior in both TrustSession and ContinuityTrustSession, no fallback on missing binding; then require it at the production gate. No format/manifest schema ratification. CI pending for the new revision.

Research hypothesis: distinguish canonical scientific content identity from physical distribution variants, preserve reproducibility and exact authorization across repacking. Measure cost of streamed hashing and memory/disk peaks; compare cold/warm runs on representative hardware. No claim of novel algorithm or measured speedup.

## Authenticated variant binding (2026-12-04)

Research: [Kirk et al., JLAMP 130 (2023), doi:10.1016/j.jlamp.2022.100812](https://doi.org/10.1016/j.jlamp.2022.100812), [Coventry doctoral research on systematic OTA security testing](https://pureportal.coventry.ac.uk/en/studentTheses/systematic-threat-assessment-and-security-testing-of-automotive-o/), [Uptane 2.1.0 threat model](https://uptane.org/docs/latest/standard/uptane-standard), [TUF specification](https://theupdateframework.github.io/specification/latest/). Apply mix-and-match rejection and model-derived negative cases to the existing ST-07 contract; no new cryptography or novelty claim.

Candidate variant descriptor: exact UTF-8 compact JSON in fixed order {v:1,manifest,format,sha256,size}; target path variants/<manifest SHA256>/<format>.json, distinct from manifests/<digest>.json. v1 logical manifest unchanged. Both TUF bridges pass the same optional typed artifact request to shared authorizeTargets; target.verify authenticates the descriptor in the exact snapshot used for the manifest closure. Strict import_bound_archive requires an ArchiveIdentity, derives the manifest digest internally, then verifies copied physical bytes before parsing. No fallback on missing/revoked/incorrect descriptor. Legacy import_archive and stage are explicitly lab paths; no global production enforcement or activation provenance yet. One authorized descriptor per manifest/format in this candidate profile; distribution publisher, real authority and variant governance pending. Tests exercise both actual verifier bridges using signed metadata fixtures and MemoryAnchor (not a physical TPM), including wrong descriptor, equivalent repack, missing/revoked variant and rollback. New CI pending.

## Bounded decoder upstream and CI readback (2026-12-04)

[TholosVault #74](https://github.com/Trigenys/tholosvault/pull/74) adds an opt-in strict single-frame zstd decode primitive (input/output/window ceilings, exact frame size, fallible allocation and EOF) with four test methods; CI pending. [RFC 8878](https://www.rfc-editor.org/rfc/rfc8878.html), [RFC 9659](https://www.rfc-editor.org/rfc/rfc9659.html), [GRIMOIRE, Blazytko et al., USENIX Security 2019](https://www.usenix.org/conference/usenixsecurity19/presentation/blazytko), [Fifield, USENIX WOOT 2019](https://www.usenix.org/conference/woot19/presentation/fifield). No decoder wiring to Archive, no global bound or fuzz campaign claim. PR #39 is independent. Reader budget, private snapshot, native adapter and tests on real school PCs remain.

Virtual Learn f1f7d37: 11/13 successful checks including ST-06 on Ubuntu/Windows and SQL; two image drift failures from Debian OpenSSL observed 3.5.10-1~deb13u1 vs declared 3.5.9-1~deb13u1 ([job](https://github.com/Trigenys/Virtual-Learn/actions/runs/47274295494/job/144844236730)). Update declared inventory and deterministic CycloneDX output with pinned AppFactory projection (old output reproduced exactly before version change); existing triage decisions not silently modified. New advisory watch and image drift checks required; no claim that version fixes specific CVEs or is externally verified.

## Bounded archive candidate and verified prior evidence (2026-12-04)

Virtual Learn #93 merged at 7b49145. [Main ST-06 47277176288](https://github.com/Trigenys/Virtual-Learn/actions/runs/47277176288), [SQL 47277176136](https://github.com/Trigenys/Virtual-Learn/actions/runs/47277176136) and AppFactory reconciliation successful; 13 success / 8 skipped, zero failures, #53 still open. Upstream #39 merged f447c0d, #74 merged 96f74fa after 7/7 checks on each PR; #74 correction validated on both OS (explicit Zstd effective window, RFC 8878). Upstream main CI to verify. [TholosVault #77](https://github.com/Trigenys/tholosvault/pull/77) combines existing table parser and bounded decoder in a borrowed immutable byte view, with caller limits and writer fixture tests. No shared cache, repair, mmap or arbitrary filesystem path in that view. It is not a trusted Virtual Learn adapter yet: signed snapshot acquisition, exact manifest/asset set, SHA-256, native integration and end-to-end gates remain. No proof of total RSS or repeated-read CPU bound; parity opaque, Merkle roots not recalculated by the candidate, no coverage fuzzing or hardware benchmark. Full paper sections reviewed: [EverParse](https://www.usenix.org/conference/usenixsecurity19/presentation/delignat-lavaud), [NAUTILUS](https://www.ndss-symposium.org/ndss-paper/nautilus-fishing-for-deep-bugs-with-grammars/); [Anantharaman doctoral thesis](https://digitalcommons.dartmouth.edu/dissertations/80/) abstract; no claim of formal verification/systematic review. Next qualify #77, integrate with strict signed artifact path and same CAS staging, then measure on fixed corpus. No ST-08 waiver or change to accepted criteria.

## Private snapshot acquisition (2026-12-04)

[Saltzer and Schroeder, 1975](https://www.cs.virginia.edu/~evans/cs551/saltzer/): complete mediation, least privilege and fail-safe defaults; [TUF specification](https://theupdateframework.github.io/specification/latest/): exact authorized target length/hash; [Python tempfile](https://docs.python.org/3/library/tempfile.html): temporary files with exclusive creation and controlled lifetime. The shared `archive_snapshot` context now uses TemporaryFile, validates regular source and bound identity, copies under the existing cooperative budget, checks exact size/hash, flushes/fsyncs, and hands the same seekable descriptor to canonical ZIP layout and decoding. Tests cover descriptor reuse and source mutation after capture/cleanup on consumer failure. No pathname reopen of the archive; no new dependency. Identity remains distinct from TUF authorization. The private root and trusted caller remain required; same-process writable handle is not an OS-enforced immutable capability or a sandbox. No native Rust descriptor transport, no Tholos activation, no parity/fuzz/RSS qualification. Tholos #77 SHA 4d0fcf3: 5/7 checks, two rustfmt failures; formatting corrected b66de72, new CI required. Source-level research only, no full systematic review.

## Signed Tholos import — explicit laboratory candidate (2026-12-04)

TholosVault #39/#74/#77/#82/#84 merged; #82 7/7 checks including real Python/Rust roundtrip; README main 6c4a09d. Virtual Learn #95 merged ce0b831. The upstream example reads one object and cannot prove exact inventory. Reuse its descriptor transport and pinned vault-core (6c4a09d8e80ec97e1213580bc2ca4af60d2c8682) in a thin lab adapter that enumerates canonical entries or reads one named object. No duplicate parser, no new library or ABI choice. `import_tholos_lab` is explicit and requires typed identity and separately configured bridge; supported_formats() remains ZIP32. Existing TUF same-snapshot authorization precedes snapshot and native execution; validate exact inventory, manifest bytes, size and SHA-256 per object before shared media validation, CAS publication and SQL stage. No fallback. Signed fixture for both trust sessions uses real writer and native bridge, signed extra entry rejected, exact valid variant and revocation/rollback; CI in separate narrow lab workflow, no credentials. [Saltzer/Schroeder](https://www.cs.virginia.edu/~evans/cs551/saltzer/), [TUF specification](https://theupdateframework.github.io/specification/latest/), [Python subprocess](https://docs.python.org/3/library/subprocess.html) inform complete mediation and controlled subprocess lifecycle. Fixed native lab ceilings, cooperative parent deadline; temporary output is bounded by trusted helper, not OS quota. No sandbox, no production dependency or activation, no hard process resource limit or parity/fuzz/performance result. New CI required. Gates #18/#19/#20/#23/#31/#32/#33/#44/#52 unchanged.

## Differential staging pilot (2026-12-04)

PR #96 merged at 86e4d8a after 15/15 checks on cc82b7f; native signed fixture actually passed on both OS ([run 47300668255](https://github.com/Trigenys/Virtual-Learn/actions/runs/47300668255)). New [differential protocol](ST07_DIFFERENTIAL_PROTOCOL.md) and executable four-corpus pilot reuse both staging adapters; paired order, raw observations, provenance and exact output verification. First CI pending. No TUF/CAS/SQL timing, no global RSS or disk peak claim, no production format decision. No new dependency. ST-07 remains partial.

## Release qualification corrections (2026-12-04)
Pilot c126e6a 9/9, native run 47306193281; real size/median results recorded in ST07_DIFFERENTIAL_PROTOCOL.md. New release profile, internal GLB fixture, 12 pairs, sampled process-tree RSS on both OS, logical staging high-water accounting, four actual signed-import timings (two formats/two trust sessions). Lab-only psutil 7.2.2 wheels hash-pinned; no production dependency. New CI pending. Physical allocation peak, field corpus/PC, repeated signed-import and p95/p99 remain unqualified; do not infer production performance. #53 PARTIEL.

Corpus externe réel : deux GLB texturés Microsoft CC0 (Khronos e124e8d), tailles et identifiants Git vérifiés, SHA-256 dans rapport, téléchargement borné. Aucun asset propriétaire/NC ni validation E5. 7 corpus, 168 observations/OS prévues. Voir protocole, CI requise.

## Batch bridge candidate
One process/open per archive with bounded VLB1 response spool; exact inventory and SHA-256 validation before publication. Explicit legacy path retained for paired benchmark. No new parser, format, ABI or background service. Workflow YAML corrected (native run failed before jobs). See ST07_DIFFERENTIAL_PROTOCOL.md. New CI pending.

## Streaming candidate
Same VLB1 batch producer, bounded consumer directly to private staging, SHA-256 in write path, EOF and child exit checked, watchdog/cleanup. Explicit opt-in; spool remains default for signed fixture until comparative evidence. Research Parks 1995 and platform pipe contracts, no proof of hard OS limits. See ST07_DIFFERENTIAL_PROTOCOL.md. New CI pending.

## Consumer handoff (2026-12-04)
TholosVault R&D continues independently; upstream handoff PR #93 merged 7a5537e. Virtual Learn #97 merged 52fb933, historical premerge release 9/9; postmerge qualification has failures without usable logs. #98 is preserved as draft; suspend new Tholos-specific integration in this session. Keep ZIP32 as the laboratory reference, neutral port and explicit experimental candidate; no production selection, no closure of ST-07 or ST-06. ST-08 independent prototype authorized; D-027 and existing gates unchanged.
