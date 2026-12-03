# Supply-chain vulnerability watch (SR-03)

Status: **PROTO**. Declared-component inventory, deterministic CycloneDX SBOM, advisory watch and triage for the surfaces this repository currently runs. Not a validation of the product stack (none is chosen yet).

## Files
| File | Owner | Purpose |
|---|---|---|
| `components.json` | maintainers | Declared components: native libraries, runtimes, SHA-pinned Actions, with version source and advisory coordinates (CPE, OSV). |
| `components.cdx.json` | generated | CycloneDX 1.5 SBOM, deterministic (no timestamp); regenerate, never hand-edit. |
| `cve-triage.json` | maintainers | Decisions per component + advisory: `NOT_AFFECTED`/`FIXED` need evidence, every non-`FIXED` decision expires. |

## Tooling (reused, not built here)
- **Declared components** — AppFactory `security-assurance/component-watch.mjs` (OSV batch API, NVD CVE API 2.0 for CPE-only components, triage, findings in the release-gate shape).
- **npm lockfile** (`tuf-js` trust-authority client) — AppFactory source scan (`scan-source.mjs`, OSV-Scanner). Not yet run against this repository.
- **Container image** (trust-authority Debian packages) — AppFactory container scan (`scan-container.mjs`, Trivy). Not yet run against this repository.

## Run
From a reviewed AppFactory checkout (`$AF`), at the repository root:
```sh
node $AF/security-assurance/component-watch.mjs sbom security/supply-chain/components.json security/supply-chain/components.cdx.json
node $AF/security-assurance/component-watch.mjs check security/supply-chain/components.json security/supply-chain/cve-triage.json "$TMPDIR/watch.json" --nvd --workflows=.github/workflows
```
Exit `0` clear, `2` action required or incomplete, `1` invalid input. Keep the report out of the repository: it lists open advisories.

## Current result (2026-12-03)
`ACTION_REQUIRED`: 8 components, 20 advisories (1 critical, 9 high), 0 uncovered, 0 undeclared Actions. Blocking findings are Node.js < 24.22.1 and SQLite < 3.54.1, triaged `UNDER_INVESTIGATION` until 2027-01-15; remediation tracked in issue #62.

## Known gaps
- CI Python is the floating `3.13` line (`st06-qualification.yml`); the inventory records the local 3.14.7 runtime. Pin a patch version to make the watch exact.
- `swtpm` and `tpm2-tools` are installed from apt without a version pin; not inventoried.
- Distribution backports without a version change are not detected by version matching.
- No scheduled CI run yet: added once the AppFactory module is merged and pinned by SHA.
