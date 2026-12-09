# DC-05 — Persistence Adapter (candidate increment 1)

Canonical status remains À FAIRE until reconciled with the roadmap governance. Research-only, stacked on DC04 #108 at qualified 929af8d9. D-027 not ratified.

## Dependency direction
Domain caller -> SessionStore / VersionReceipt (persistence_port.rs, std-only) <- SqliteSessionStore (persistence_sqlite.rs) -> DC04 transaction / DC03 runtime -> DC02 factory -> native SQLite. No generic SQL, native handle, rusqlite types or engine ABI in the port.

Reuse: canonical lab_sessions schema and version field, read_queries.py bound parameter discipline, DB06 migration and classroom roster/context fixtures, DC04 typed outcomes and DC03 scheduler. No new dependency or migration.

## Candidate vertical slice
Validated nonzero 16-byte IDs and nonnegative signed 64-bit versions; checked next version (no overflow). DTO contains key, scope and version. Profile is checked against the admitted application_id; classroom role must match the profile. Exact predicates for session, mode, school, classroom, academic year and teacher membership are bound on both read and CAS. Null predicates enforce autonomous scope. Absence and out-of-scope are indistinguishable within a profile. No raw SQL input.

Caller must derive scope from an authorized trusted context. This slice is NOT authorization, student identity/assignment entitlement, or a full tenant isolation proof. No public engine API. Version-only CAS is a technical probe, not a business state transition. Real use-case adapters and authorizations remain to be qualified.

## Outcomes
The adapter maps DC04 outcomes to driver-neutral WriteState; no automatic replay. Pending is nonterminal; all terminal states cached on the receipt to prevent accidental consumption and false Unknown on repeated observation. Unknown requires reconciliation, not resubmission. Read and submission errors are distinct from accepted write outcomes. A closed/disconnected process cannot reconstruct the in-memory receipt; durable command identity/outcome reconciliation remains open. No sensitive native error text crosses the port.

## Qualification plan
Two domain-port tests (value objects, driver-neutral double). Six real migrated DB06 profile/journal tests per OS with independent fixtures, scoped reads/CAS, stale conflict, wrong profile, wrong school/classroom/year/teacher, overflow, terminal receipt replay, final version and integrity/FK checks. Reuse the DC04 composed workflow and existing DC02/03/04 regressions. No PASS claimed until exact-head logs.

Remaining: real use-case operations, trusted authorization-context construction, driver-independent contract tests across implementations, durable identity/reconciliation, composed recovery and engine integration, D-027 and SR03 #105.
