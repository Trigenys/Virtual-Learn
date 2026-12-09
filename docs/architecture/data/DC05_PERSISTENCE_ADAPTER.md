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

## Increment 2 exact evidence

CI [48257146986](https://github.com/Trigenys/Virtual-Learn/actions/runs/48257146986), 39369a93: 56 Linux + 59 Windows = 115 executed tests PASS, with GroupStore assertions in the 12 real adapter cases. APL DC05-002: 188.173 s / 600 s, −68.64%. SR03 remains failing.

## Increment 3 — durable effect reconciliation (candidate)

FreezeIntent carries the scoped group key, expected membership version and requested timestamp. The caller must retain this intent before submission; it is not itself a unique command ID. GroupStore.reconcile_freeze is a read-only observation via the existing port and query, with no second writer, retry or change to the database. It returns:
- NotVisible: absent or out of scope (same result).
- NotObserved: observed unfrozen group with original version; does not exclude pending work.
- MatchingEffect: persisted frozen_at and version match the requested effect; cannot prove which command caused it.
- DifferentState: observed state differs; do not overwrite or automatically replay.

Invalid timestamps, version overflow, mismatched returned key and read failures remain errors rather than evidence. Caller authorization remains mandatory. This observes the current durable state after a new Runtime acquires ownership; it does not claim physical crash durability or exactly-once command execution.

New assertions: dropped first receipt, second identical intent receives Conflict, both intents have indistinguishable desired effect; runtime close/reopen, read-only reconciliation, different timestamp and out-of-scope cases. Independent classifier unit test. The additional group fixture uses existing DB06 roster/member helpers. Exact-head CI pending.

## Durable command identity — architecture decision required

Existing exchange schema has outbox_messages, delivery_receipts, inbox_messages and acceptance_receipts with immutable exchange-specific identities, payload digest and authenticated receipts. Do not repurpose these tables for local group mutations: their scope and semantics are distinct. Reuse their invariant patterns, not their rows.

Proposed future local-command ledger (not a ratified migration): stable caller-generated nonzero command ID, trusted installation/subject/scope binding, canonical operation and payload digest, typed terminal result (including resulting version), immutable result recorded atomically with the effect through DC04, explicit same-ID/different-payload conflict. Query by authenticated scope and command ID; absence is not proof of failure while work may be queued. Store retention horizon and recovery/backup behavior must be ratified before any expiry; no blind retry after an uncertain observation. Require proof for crash before commit, crash after commit before response, duplicates, concurrent writers, different payload, unauthorized scope and restore/retention. No schema or migration modified in this increment. Full command attribution, durable intent retention and engine integration remain open.

## Increment 3 exact evidence

CI [48257810815](https://github.com/Trigenys/Virtual-Learn/actions/runs/48257810815), fa9fb9f5: Linux 57 + Windows 60 = 117 executed tests PASS, including 18 DC05. APL DC05-003: 170.841 s / 600 s, −71.53%. SR03 remains failing.

## Increment 4 — isolated local command ledger POC

The test-only command_ledger_poc.rs module extends the existing DC03 recovery harness, with the real Factory, Runtime and DC04 transaction manager. Its disposable schema is separate from DB06 and the exchange tables. Scope, subject and command ID form the namespace; the group key, operation discriminator (freeze v1), expected version and requested timestamp are compared exactly as bounded typed fields. No digest library introduced; canonical digest/versioning for future heterogeneous commands remains a design gate. Context is synthetic trusted fixture input, not a proof of authentication.

Atomic effect + immutable result are written in one transaction. Duplicate same key and payload returns the recorded outcome without reapplying; same namespace/ID and different payload is rejected; competing different command IDs record their own conflict when the group is visible. Missing/out-of-scope group produces no receipt; no record is not proof of failure while work may still be queued. No automatic replay. Results are immutable under UPDATE, DELETE and REPLACE in the admitted fixture. A successful outer transaction delivering a stored Conflict or PayloadMismatch is not a successful business mutation.

Four additional test cases: duplicate, conflicting payload, scope/subject separation, rollback injection and reopened result in WAL and DELETE; forced termination of a disposable test process before COMMIT (after both writes) and after COMMIT (before parent receives any result), in each journal mode. Recovery checks both rows together under a newly acquired runtime owner, and integrity/FK checks. This is process interruption, not electrical power-loss proof. New tests require exact-head CI evidence. No canonical migrations, no new dependencies, no ABI or changes to product authorization, no generic ledger adoption. Future gates: approved D-027/ledger design, authenticated namespace construction, canonical encoding/digest, retention and restore semantics, real DB06 integration, full engine integration, SR03.

## Increment 4 exact evidence
CI [48259254178](https://github.com/Trigenys/Virtual-Learn/actions/runs/48259254178), 4cec4b5b: Linux 61 + Windows 64 = 125 executed tests PASS, including 26 DC05 and eight isolated ledger cases. APL DC05-004: 231.597 s / 720 s, −67.83%. SR03 remains failing.

## Increment 5 — experimental DB06 ledger composition
Test-only command_ledger_db06.rs extends independently generated reference and migrated DB06 fixture copies; the original schema evidence must reject the extension before the experimental evidence is admitted. No canonical migration or schema-history change. The same freeze_scoped helper is used by GroupStore and the ledger to avoid SQL divergence. Scope encoding is a fixed 81-byte tuple (profile, session and four school scope IDs, zero placeholders for A), namespace includes synthetic subject and command ID; exact typed operation/payload comparison, no digest claim. The ledger references the real session/group composite key. Scope visibility precedes result lookup. The result row and actual group mutation share one DC04 transaction. The S profile does not submit a freeze. Synthetic subject is not authorization; no engine surface is added.
Six new ignored-by-default real fixture cases are explicitly selected in composed CI per OS, separate from unmodified DB06 adapter and transaction campaigns. Assertions: original evidence refusal, injected rollback of both writes, duplicate result, competing command conflict, same-ID changed payload, subject separation, missing or mismatched scope, T empty-group trigger rollback, immutable receipts, reopen, integrity and FK checks. Exact-head qualification pending. Process kill was qualified only in the isolated POC; real-schema process kill and backup/restore retention remain open. No canonical promotion or merge.

## Increment 5 exact evidence
CI [48259944875](https://github.com/Trigenys/Virtual-Learn/actions/runs/48259944875), 85503eff: Linux 67 + Windows 70 = 137 executed tests PASS, including 38 DC05 and twelve real DB06 ledger cases. APL DC05-005: 191.482 s / 720 s, −73.41%. SR03 remains failing.

## Increment 6 — backup, restore and retention boundary (candidate)
Reuse the existing DC03 test-only SQLite backup and integrity helpers with exclusive installation ownership. For each extended DB06 A/S/T and WAL/DELETE case, take a snapshot after the first applied and competing conflict receipts (A/T); acknowledge a new command on a different group after that snapshot; restore only the disposable candidate from the earlier snapshot. Verify schema/history evidence, journal mode, integrity/FKs and exclusive ownership. A/T must retain both earlier receipts and original effect, and lose the later receipt and its effect together. S must retain its read-only baseline with no freeze or receipt. No new independent test cases counted: assertions extend the twelve real cases.
 
A previously acknowledged result retained outside the snapshot is compared to the restored receipt. Its absence is classified HistoryDiverged, not NotStarted and not a permission to replay. The witness exists only in the test harness memory; no production recovery fence or external durable witness is implemented. No command is resubmitted in the recovery experiment. Immutability and explicit refusal of deletion of applied and conflict receipts remain required after restore.

Proposed retention/recovery decision, not ratified: no time-based deletion while callers or restored copies may reuse command IDs. Any finite retention must exceed the supported command replay/reconciliation horizon and account for maximum backup age, offline use and disaster recovery. Preserve a verified independent recovery generation/watermark or equivalent durable external receipt evidence; reconcile or quarantine affected write scopes before accepting old intents after a rewind. An old snapshot may be internally consistent yet historically incomplete; local schema and integrity checks alone cannot prove history continuity. A compact tombstone/deduplication index, if selected, must preserve namespace, command identity and payload binding and define which result remains recoverable. Retention horizon, privacy erasure, external witness design, restore fencing and actual DB06 process-kill remain open. No schema migration, cleanup job, TTL or production restore API introduced. Exact-head CI pending.

## Increment 6 exact evidence
CI [48261056087](https://github.com/Trigenys/Virtual-Learn/actions/runs/48261056087), 225b0fac: Linux 67 + Windows 70 = 137 executed tests PASS, including 38 DC05 and twelve real ledger cases with restore assertions. APL DC05-006: 187.114 s / 600 s, −68.81%. SR03 remains failing.

## Increment 7 — experimental recovery fence
A test-only guarded_submit evaluates the supplied out-of-snapshot known-receipt set in the same DC04 writer transaction as the proposed command. Missing/empty/invalid/wrong-session evidence returns Blocked(Unknown); missing or contradictory known receipt returns Blocked(Diverged). No application mutation or result insert occurs in either case. A matching witness permits the existing apply path, including duplicate handling. Read-only reconciliation remains available. A successful outer transaction returning Blocked is not a successful domain write. The S write restriction remains unchanged.

The same six real A/S/T WAL/DELETE cases per OS exercise the fence: pre-restore witness comparison admits a new command and duplicate; post-restore known missing receipt blocks a duplicate, a lost command and a fresh command. Missing/empty/malformed and contradictory witness are rejected, count and group state remain unchanged, read observations still work. Exact-head CI pending. No new independent test count. The witness is lab-controlled in-memory evidence; a matching subset is not proof of completeness or authenticity. No production authorization, persistent fencing service, global writer guard or guaranteed restore continuity: this only guards the experimental ledger entry point. The original submit remains for the pre-restore lab campaign, not an authorized product bypass.

## Consolidated DC05 candidate exit gates
- Port/DTO, real A/S/T driver, GroupStore, typed outcome and scope tests: qualified at 225b0fac and earlier proofs.
- Durable command identity and rollback/process-kill: isolated POC qualified; real extended DB06 atomic effect/receipt and snapshot restore qualified. Actual DB06 process-kill remains a separate proof gap.
- Recovery fence: implemented in test-only integration; exact-head evidence pending. External trusted and complete witness, installation generation binding, global enforcement, offline/retention/privacy/restore semantics must be approved and implemented before adoption.
- DC01 driver selection and D-027, DC03 canonical dependencies, DC04/DC05 engine/ABI integration, physical target and SR03 remain gates; no canonical status promotion or merge. This is a bounded laboratory candidate, not final production readiness.

## Increment 7 exact evidence
CI [48261819597](https://github.com/Trigenys/Virtual-Learn/actions/runs/48261819597), 49c65f54: Linux 67 + Windows 70 = 137 executed tests PASS, including 38 DC05 and twelve real ledger cases with recovery fence assertions. APL DC05-007: 160.011 s / 600 s, −73.33%. SR03 remains failing.

## Increment 8 — real extended DB06 process interruption
Reuse DC03's bounded child-process termination harness and the existing DB06 extension provisioning, scoped group lookup and atomic apply implementation. Four independent ignored-by-default A/T × WAL/DELETE tests explicitly selected per OS on a separate fixture matrix. Each runs two forced process interruptions on separate groups and command identities: before COMMIT after the effect and receipt writes, and after the committed outcome before the parent receives any domain reply. The synchronized marker carries no domain result. The parent verifies exclusive owner before termination, opens a new runtime, checks absence of both rows/effects before COMMIT and presence of both after COMMIT, ensures the first interrupted group stays unchanged, and verifies schema evidence, integrity, FKs and marker stability. No replay. S has no freeze writes in this candidate and its read-only baseline was qualified separately. Eight new independent test executions across Linux/Windows, sixteen interruption scenarios; child helper not counted as an independent test. Exact-head CI pending.

## Laboratory exit decision
The eighth increment completes the planned implementation of this bounded experimental campaign. Closure requires exact-head successful CI and consolidation of its evidence. Do not equate this with canonical DC05 validation. The retained gates are trusted scope/subject authorization, complete authenticated external continuity witness and global recovery fencing, ratified retention/restore/privacy and canonical ledger migration, DC01 driver/D027 decision and DC03 dependencies, engine/ABI integration, physical target and SR03. No electrical power-loss proof, product migration, or deployment. Stop adding speculative ledger features after the exact-head qualification; proceed to review and dependency reconciliation rather than an unbounded research loop.

## Laboratory exit — exact final proof
CI [48264180416](https://github.com/Trigenys/Virtual-Learn/actions/runs/48264180416), afa2029f: 71 Linux + 74 Windows = 145 executed tests PASS, including 46 DC05, eight real process-recovery cases and sixteen interruption scenarios. Initial 73f58f47 had four Windows test failures (owner marker read under exclusive byte lock); the corrective diff releases database and owner before marker read, with no assertion removed or production lock change. APL DC05-008/008-R1 recorded in #44 comment 7545603919. All eight laboratory increments qualified. SR03 remains failing. This is not canonical approval.

## DC02 parity reconciliation and composed CI gate
Reconcile the historic Python DC02 oracle (PR #76, dc02_profile_integration_test.py) with the native candidate. Extend the existing six real DB06 cases rather than inflating the test count. The approved independent schema supplies every view identifier; query each view under a hardened reader, using quoted identifiers and LIMIT 1. Check preserved migrated policy, valid new policy/asset writes in one transaction, exact extended JSON CHECK, immutable asset/policy trigger, missing parent FK, unchanged committed rows and rejected read-only DML. This is execution/constraint parity on disposable fixtures, not exhaustive populated business-view correctness or authorization. No production code or migration change.
The complete DC05 workflow no longer restricts target branch or gates fixture/test steps on github.base_ref; it listens to PR edits (including retarget) as well as normal PR events and changes anywhere in the native spike. Its complete source layout is mandatory, and each explicitly selected ignored-by-default suite must report its exact expected execution count (6+6+6+6+4 per OS). Missing components and zero matching tests fail rather than silently skip. Earlier DC04-only workflow revisions are unchanged. This design does not itself configure branch protection or prove retarget integration; exact-head CI pending. No new runner, package or production dependency. DC03 pending cancellation, error taxonomy, external maintenance ownership, D027 and SR03 remain review gates.
