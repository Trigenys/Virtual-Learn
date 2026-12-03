# Supply-chain vulnerability watch (SR-03)

Status: **PROTO**. Declared-component inventory, deterministic CycloneDX SBOM, advisory watch and triage for the surfaces this repository currently runs. Not a validation of the product stack (none is chosen yet).

## Files
| File | Owner | Purpose |
|---|---|---|
| `components.json` | maintainers | Declared components: native libraries, runtimes, SHA-pinned Actions, with version source and advisory coordinates (CPE, OSV). |
| `components.cdx.json` | generated | CycloneDX 1.5 SBOM, deterministic (no timestamp); regenerate, never hand-edit. |
| `cve-triage.json` | maintainers | Decisions per component + advisory: `NOT_AFFECTED`/`FIXED` need evidence, every non-`FIXED` decision expires. |

## Tooling (reused, not built here)
- **Declared components** — AppFactory `security-assurance/component-watch.mjs`: OSV batch API (Ubuntu 26.04, Debian 13, npm), NVD CVE API 2.0 for CPE-only components, triage, SBOM, `verify` drift check.
- **Scheduled watch** — `.github/workflows/sr03-cve-watch.yml`: weekly (Monday 05:17 UTC), on demand, and on pull requests touching the inventory, workflows, the authority Dockerfile or the npm lockfile. Calls AppFactory `reusable-component-watch.yml` pinned by SHA (SBOM freshness, advisory check, undeclared-Action guard) and checks drift on the CI runners (`ubuntu-24.04`, `windows-latest`) and in the built image.
- **Drift guard** — `verify-installed.sh ENGINE host|image IMAGE` compares installed versions (`observed-versions.sh`) with the inventory; also run by `st06-qualification.yml` before packaging the authority image.
- **npm lockfile** (`spikes/tuf-offline/package-lock.json`) — AppFactory source scan (`scan-source.mjs`: OSV-Scanner + gitleaks).
- **Container image** (trust-authority) — AppFactory container scan (`scan-container.mjs`, Trivy).

## Run
From a reviewed AppFactory checkout (`$AF`), at the repository root:
```sh
node $AF/security-assurance/component-watch.mjs sbom security/supply-chain/components.json security/supply-chain/components.cdx.json
node $AF/security-assurance/component-watch.mjs check security/supply-chain/components.json security/supply-chain/cve-triage.json "$TMPDIR/watch.json" --nvd --workflows=.github/workflows
bash security/supply-chain/verify-installed.sh "$AF" image vl-trust-authority:sr03
```
`check` exits `0` clear, `2` action required or incomplete, `1` invalid input; `verify` exits `2` on drift. Keep reports out of the repository: they list advisories.

## Current result (2026-12-03)
- **Declared components**: `CLEAR` — 18 components, 76 advisories (0 critical, 52 high, 22 medium, 2 low), 0 action required, 0 uncovered, 0 undeclared Actions. The 52 high advisories carry a decision: 50 `NOT_AFFECTED` (evidence below), 2 `ACCEPTED` until 2027-01-15. Medium and low advisories stay visible as `OPEN` and do not block.
- **Remediation (#62)**: Node.js 24.23.0 everywhere (CI `setup-node`, image base digest-pinned) clears the Node.js advisories. The image moved from Debian 12 to Debian 13 (`node:24.23.0-trixie-slim`), which removes the critical SQLite advisory (CVE-2025-7458) and the tpm2-tools/tpm2-tss ones. CI Python is pinned per OS: 3.13.18 on Ubuntu, 3.13.17 on Windows (the newest 3.13 build published for Windows by `actions/python-versions`); each is declared and drift-checked separately. On Ubuntu, CI installs the declared `libsqlite3-0` security update before running.
- **SQLite >= 3.54.1 is not reachable today**: no Debian 13 package, no Ubuntu 26.04 package and no CPython build (checked through 3.14.10 / 3.13.18) ships it. Covered by the `NOT_AFFECTED` decisions below until then.
- **npm lockfile**: OSV-Scanner, 0 known vulnerabilities. gitleaks: 1 finding, reviewed false positive (identifier `TokenGate` in an import list, `spikes/tuf-offline/oidc_keys.py:10`), fingerprint in `.gitleaksignore`. AppFactory `scan-source` deliberately ignores product suppressions, so its secrets status stays `FINDINGS` until the platform supports reviewed suppressions (Trigenys/appfactory#208).
- **Container image**: 0 critical, 0 fixable; see "Container scan" below.

## Container scan (trust-authority image, Trivy 0.77.0 via AppFactory `scan-container`)
| Image | Findings | Critical | High | Fixable |
|---|---|---|---|---|
| `node:24.15.0-bookworm-slim` (Debian 12, before) | 598 | 2 | — | — |
| `node:24.23.0-trixie-slim` (Debian 13) | 509 | 0 | 105 | 27 |
| trixie + hardening (current Dockerfile) | 482 | 0 | 85 | 0 |

- Hardening: `apt-get upgrade` takes Debian security point releases newer than the pinned base digest (libzstd1, passwd/login.defs), and npm/corepack are removed after `npm ci` (build tools; their bundled glob/minimatch/tar left the runtime image). Declared components unchanged: `verify-installed.sh … image` reports 6/6, no drift.
- Remaining HIGH findings are base-OS packages with no Debian fix (`fix_deferred` / not yet assigned): util-linux family, curl, expat, systemd, ncurses, perl-base, and the declared python3.13, SQLite and OpenSSL, whose advisories are decided in `cve-triage.json` (evidence above). The weekly watch and the rebuild on base-digest bumps pick fixes up when Debian ships them.

## Triage evidence 2026-12-03
Reproducible from the repository root (`spikes/tuf-offline`, `deploy/trust-authority`, test files excluded).
- **E1 — static SQL, own database, no extension.** Every `execute`/`executemany`/`executescript` call in authority code takes a literal SQL string with bound parameters (`grep -rnE "\.execute(many|script)?\(" … | grep -vE "execute(many|script)?\(\s*['\"]"` returns only `integration_pack.py`, a fixture generator not used by the authority). No `load_extension`, FTS, R-Tree, session or zipfile use. The state database lives in the private volume written only by uid 10001.
- **E2 — no SQLite shell.** `docker run --rm --entrypoint sh vl-trust-authority:sr03 -c 'command -v sqlite3'` returns nothing; CPython does not ship the shell.
- **E3 — Python modules not reached.** No authority code imports `imaplib`, `poplib`, `http.cookiejar`, `http.cookies`, `html.parser`, `xml`, `csv`, `stringprep`, or calls `tarfile` extraction, `zipfile`, `ssl.get_server_certificate`, `SSLContext.wrap_bio` or `sni_callback`. `tarfile` is used write-only by `authority_backup.py`. The authority entrypoint makes no outbound HTTP request (it imports only constants from `auth_client`). Hosts and ports come from operator arguments.
- **E4 — OpenSSL features not reached.** The image uses OpenSSL through Python `ssl` (TLS 1.2/1.3 over TCP) and the CLI `openssl verify` / `openssl dgst` only: no QUIC, CMS/PKCS#7, AES-SIV, AES-GCM-SIV or DANE.
- **ACCEPTED** (re-evaluate on expiry or when Debian ships a fix): CPython `ssl` compromised-certificate denylist (hardening, Debian "unimportant"; authority peers are pinned certificates) and OpenSSL `PEM_X509_INFO_read_bio_ex` failure path (reachable only through operator-written trust-anchor PEM files).

## Known gaps
- Distribution backports without a version change are not detected by version matching; Debian and Ubuntu advisories marked "not yet assigned" may later receive a fix: the weekly run and decision expiry force a re-check.
- The schedule runs only once `sr03-cve-watch.yml` is on the default branch.
- AppFactory module pinned at the reviewed pull-request head until Trigenys/appfactory#207 is merged, then re-pinned to the merge commit.
