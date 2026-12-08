# CI FinOps — shared qualification candidate (not promoted)

Baseline: `fee1774f0ce965f454e2d1a979911c34bcc2b15b`. This branch is intentionally isolated; no pull request/dispatch or active consumer change requested.

## Exact overlap
ST-06 calls SR-03 on every qualification, allocating one advisory watch, two host-drift runners and one image-drift runner in addition to the qualification matrix. The ST-06 matrix already checks the same reviewed AppFactory engine, host inventory, shell verification, checkout and Node/Python pins. Linux SR-03 also installs TPM packages, whereas ST-06 previously installed them only in conditional laboratories. DT-01 executes unittest discovery and additionally rejects missing baseline IDs and unauthorized skips. Baseline at the reviewed revision: 268 test IDs, one explicit skip rule. The standalone DT-01 report is stronger than the original ST-06 discovery command.

## Candidate
- Full ST-06 Linux/Windows matrix: pass explicit host_drift_in_qualification=true to the nested SR-03 call, skipping only its two separate host-drift runners. ST-06 now installs the same Linux packages, verifies the identical reviewed inventory on both actual qualification runners, and executes the drift guard before release packaging. Remove the two redundant conditional TPM package installations.
- Single Linux ST-06 matrix: retain both nested SR-03 host-drift jobs to preserve Windows coverage. The input is the negation of the exact matrix reduction predicate.
- Direct SR-03 schedule, PR, dispatch or any caller without opt-in: default false, retain watch, both host checks and image verification.
- ST-06 SQLite step uses the existing DT-01 baseline checker, requires a nonempty baseline and preserves the report in ST-06 evidence. Do not remove standalone DT-01 or its required checks. This is a prerequisite to future deduplication, not elimination of cross-workflow SQLite duplication.
- No changes to advisory triage, dependency audit, image drift, release conditions, TPM tests, native matrix selection, authority deployment, credentials or pinned dependencies.

## Workload job projection
Full ST-06 with nested SR-03: 6 -> 4 runner allocations (2 qualification, 1 watch, 1 image drift); 33.3% reduction for that scenario, not billed minutes. Linux-only scenario retains original nested jobs. Standalone SR-03 unchanged. The actual component-watch reusable workflow may allocate its own extra jobs; count assumes its current one watch allocation, verify before promotion. Linux host setup may become longer; measure net billed time, not just allocations.

## Promotion blockers
Inspect branch protection/rulesets for named nested host-drift checks and existing ST-06/DT-01 required status checks. If a separate host-drift check is mandatory, preserve equivalent required evidence before any promotion. Run full and reduced ST-06 matrix, standalone SR-03, forced drift mismatch, allowed and missing regression test cases, release qualification and report retention. Confirm all required packages on Linux, runner images, actual watcher count and non-regression. Compare matched billed windows and do not dispatch private hosted jobs while capacity is unavailable. No claim of CI execution or measured savings on this branch. Existing main workflows remain unchanged.

## Shared DT-01 evidence contract (candidate)

Both workflows now invoke the same strict-baseline report mode. The report retains individual test IDs/outcomes, skip reasons, platform, baseline SHA-256, strictness, and unchanged-baseline flag. The standalone content verifier recomputes the verdict against the actual baseline and refuses missing/duplicate tests, nonpassing outcomes, unauthorized skips, incompatible platforms and inconsistent aggregates. The historical baseline is not rewritten. Newly introduced tests remain permitted under the existing non-strict-new policy.

Important: content validation is not trusted provenance. Before replacing a DT-01 execution, bind the report to the exact source SHA, workflow identity, GitHub run/attempt, successful job, runner/toolchain and artifact digest using the reviewed AppFactory proof approach, or use one workflow with a canonical owning job and preserved required checks. Do not treat arbitrary downloaded JSON as proof. Both suites still execute independently in this increment. Branch protection detail API returned 403; required-check migration cannot be certified. No private CI dispatch or production activation.
