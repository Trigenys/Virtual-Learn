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
