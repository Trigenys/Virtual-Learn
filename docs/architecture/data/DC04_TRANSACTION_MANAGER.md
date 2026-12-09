# DC-04 — Transaction Manager (candidate)

Status: PARTIEL in the canonical roadmap. This document consolidates the Rust laboratory contract only; no D-027 ratification or production adoption. Reference [issue #44](https://github.com/Trigenys/Virtual-Learn/issues/44), [PR #108](https://github.com/Trigenys/Virtual-Learn/pull/108), native candidate [#92](https://github.com/Trigenys/Virtual-Learn/pull/92).

## Reuse-first
- Python reference: `spikes/sqlite-core/exchange_spike.py`, outer transaction and optimistic version comparison.
- Rust: `spikes/persistence-native/src/transaction.rs` uses existing DC03 Runtime, Writer, Ticket, and DC02 Factory; no second queue, connection owner, schema or dependency.
- DB06 fixtures from #100 `eaa99520162519eb92bcafe7c7f468c4934ce5e7`, original migration fixture generator and school roster/context helpers.
- D-027, DC01/02/03 and DB06 gates remain unchanged.

## Boundary and semantics
The callback is trusted internal SQL-only code, not an external command surface. No transaction-control statements, external effects or escaping handles. BEGIN IMMEDIATE; at most two attempts on SQLITE_BUSY before the callback. Existing 3s factory busy timeout applies per attempt, not a hard end-to-end deadline. Callback executes at most once per admitted job. Commit failure is not a license to replay. CAS uses expected lock_version in the WHERE clause and increments once; stale version yields conflict and rolls back earlier writes. No change of schema.

- Committed: COMMIT succeeded and autocommit observed. Not a physical power-loss qualification.
- Conflict: explicit rollback succeeded following conflict decision.
- Rejected: no callback ran; nested outer transaction left untouched.
- RolledBack: rollback explicitly succeeded after callback or commit error; native extended code retained.
- Uncertain: no confirmation of rollback, including already-ended transaction or rollback failure; preserve phase and available codes. Never infer absence of side effects from this result.

Submission rejection is separate from ticket observation. Finished delivers the typed outcome once; Pending is waiting only, not cancellation. NotStarted is limited to known pre-callback refusal paths. Unknown covers ambiguous SQL/cleanup/transport errors, panic and disconnect (including a consumed ticket). Caller must retain terminal result and not treat a later disconnected observation as a new failure. If scheduler cleanup overrides a typed outcome when a transaction remains active or close fails, treat the resulting observation as Unknown; phase information may be lost at this boundary. Do not retry unknown or pending operations. DC05 must reconcile with durable identifiers/state and expose no generic SQL or engine-specific connection types in its domain port.

DC03 metrics track transport/execution, not business success. A typed rollback result may be a successful scheduler delivery. Never count that as committed data.

## Exact historical qualification
| Revision | Linux | Windows | DC04 subset (both OS) | Evidence |
| --- | ---: | ---: | ---: | --- |
| a0401bec | 38 | 41 | 12 | [48114296190](https://github.com/Trigenys/Virtual-Learn/actions/runs/48114296190) |
| a7669572 | 43 | 46 | 22 | [48115176040](https://github.com/Trigenys/Virtual-Learn/actions/runs/48115176040) |
| ae802c9b | 45 | 48 | 26 | [48254860510](https://github.com/Trigenys/Virtual-Learn/actions/runs/48254860510) |

Each count is from distinct executed Rust test cases within that campaign (not summed across revisions); fixture setup and ignored tests outside the selected matrix are excluded. Increments 2–3 qualify all six actual A/S/T × WAL/DELETE combinations per OS, including winning asset present, losing asset absent, version=1, integrity and FK checks. Increment 3 also qualifies real DELETE commit contention, deferred FK failure and automatic rollback conservatively classified. APL observations 001–003 in issue #44; original baselines preserved.

## Latest candidate negative controls
Test-only rollback denial on an in-memory connection (no change to factory authorizer), consumed ticket and queue expiry. These additions require their own exact-head CI evidence before PASS. No claim of physical I/O rollback-failure coverage.

## Remaining integration gates
SR03 watch/image-drift failures tracked by #105; no triage weakening. D-027, engine ABI, adapter scope/identity checks, actual application use cases, physical target and composed recovery evidence remain open. No merge or canonical checkbox closure by this document. Next: DC05 candidate port and real driver adapter, using typed outcomes without exposing the database handle to the domain.
