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

## Increment 1 exact evidence

CI [48256121022](https://github.com/Trigenys/Virtual-Learn/actions/runs/48256121022), revision 6dbe56c7: Linux 56 and Windows 59 executed tests PASS, including 16 DC05 tests across both OS. APL DC05-001: 188.040 s / 720 s, −73.88%; original observation in #44. SR03 remains failing.

## Increment 2 — group composition freeze

Narrow GroupStore port uses GroupKey (session scope + group ID), GroupSnapshot (membership version, count, frozen_at only; no student identity), and freeze_group. On admitted A/T profiles the SQL atomically sets frozen_at and increments membership_version using a bound expected version, full session scope and group ownership, and an unfrozen predicate. A repeated/stale/out-of-scope command cannot overwrite the freeze. Existing classroom roster/size and immutable group triggers are retained. The candidate excludes S writes for this operation (not a ratified product authorization matrix), and rejects negative timestamps and version overflow. Trusted scope construction and authorization remain caller prerequisites. No schema migration, identity exposure, or new ABI.

The same six DB06 profile/journal cases now verify scoped group reads, school/class/year/teacher mismatches, missing session/group, a student write refusal, teacher rollback for an empty group, A/T competing freeze commands, repeated receipt observation, re-freeze refusal, and persisted membership version and time after runtime close. Fixture setup reuses original roster/member helpers. These are additional assertions in existing cases, not extra independent test cases. Qualification of the new revision is pending; no claim of completion.
