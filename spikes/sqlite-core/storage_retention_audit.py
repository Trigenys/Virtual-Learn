"""ST12 P-03 candidate inventory, no destructive or export capability.

The real policy_versions ledger has no approval proof. Its presence/digest
does not authorize any lifecycle operation. All observed records retained.
Only aggregate diagnostics are returned; no payload, personal ID or digest
of student content is emitted. Trusted offline/reader snapshot only.
"""
import hashlib
import json

from local_cas import StorageError

POLICY_VERSION='P-03/V3.2/candidate-1'
POLICY_SOURCE_BLOB='5e427c33387f2b80bbf29ff32638718f01748af7'
MAX_ROWS=100000
# Values faithfully transcribed from P-03, not enforced timers or law.
CANDIDATE={
    'checkpoints': {'active_valid_keep':2,'closed_days_if_useful':30},
    'scientific_journal': {'closed_days':30},
    'student_confirmed_bundle': {'closed_days_min':30,'reconciliation_required':True},
    'official_school_record': {'current_school_year':True,'months_after_close':12},
    'quarantine': {'resolved_days':7},
    'automatic_retry': {'closed_days':30},
    'logs': {'days':14,'bytes':20*1024*1024},
    'teacher_backup': {'daily':7,'weekly':4,'restore_test_monthly':True},
}
BLOCKERS=('policy-not-ratified','approval-authority-unqualified',
          'external-holds-and-reconciliation-unqualified',
          'purge-not-authorized','export-not-authorized')


def policy_record():
    record=dict(version=POLICY_VERSION,source_blob=POLICY_SOURCE_BLOB,
                status='PROPOSED',legal_obligation=False,
                settings=CANDIDATE)
    raw=json.dumps(record,sort_keys=True,separators=(',',':')).encode()
    return dict(json.loads(raw),digest=hashlib.sha256(raw).hexdigest())


def inspect_retention(db,profile):
    if profile not in ('A','S','T') or not db.in_transaction or db.execute('PRAGMA query_only').fetchone()!=(1,):
        raise StorageError('retention requires read-only profile snapshot')
    # Never infer approval from a policy row or elapsed time. Aggregate only.
    report={}
    total=0

    def scan(name,sql):
        nonlocal total
        n=0
        for _ in db.execute(sql+' LIMIT ?', (MAX_ROWS+1,)):
            n+=1;total+=1
            if total>MAX_ROWS: raise StorageError('retention scan bound')
        report[name]=n

    scan('policy_versions','SELECT 1 FROM policy_versions')
    scan('assignments','SELECT 1 FROM session_assignments')
    if profile in ('A','S'):
        scan('attempts','SELECT 1 FROM experiment_attempts')
        scan('unsubmitted_attempts','SELECT 1 FROM experiment_attempts a WHERE NOT EXISTS(SELECT 1 FROM submissions s WHERE s.attempt_id=a.attempt_id)')
        scan('submissions','SELECT 1 FROM submissions')
        scan('unconfirmed_submissions',"""SELECT 1 FROM submissions s
            LEFT JOIN outbox_messages o USING(submission_id)
            LEFT JOIN delivery_receipts r USING(submission_id)
            WHERE s.delivery_status<>'received' OR o.state IS NULL OR o.state<>'confirmed' OR r.receipt_id IS NULL""")
        scan('confirmed_still_retained',"""SELECT 1 FROM submissions s
            JOIN outbox_messages o USING(submission_id)
            JOIN delivery_receipts r USING(submission_id)
            WHERE s.delivery_status='received' AND o.state='confirmed'""")
        scan('checkpoints','SELECT 1 FROM state_checkpoints')
        scan('scientific_evidence','SELECT 1 FROM measurement_evidence')
        scan('report_revisions','SELECT 1 FROM report_revisions')
        scan('outbox','SELECT 1 FROM outbox_messages')
        scan('delivery_receipts','SELECT 1 FROM delivery_receipts')
    if profile in ('A','T'):
        scan('received_submissions','SELECT 1 FROM received_submissions')
        scan('inbox','SELECT 1 FROM inbox_messages')
        scan('acceptance_receipts','SELECT 1 FROM acceptance_receipts')
    if profile=='T':
        scan('official_selections','SELECT 1 FROM official_submission_selections')
        scan('selection_history','SELECT 1 FROM selection_history')
        scan('evaluations','SELECT 1 FROM evaluations')
        scan('evaluation_revisions','SELECT 1 FROM evaluation_revisions')
        scan('individual_results','SELECT 1 FROM individual_results')
        scan('received_evidence','SELECT 1 FROM received_evidence')
        scan('grade_publications','SELECT 1 FROM grade_publications')
    return dict(policy=policy_record(),profile=profile,counts=report,
                disposition='retain-all',blockers=list(BLOCKERS),
                complete=False,delete_authorized=False,export_authorized=False,
                quota_release_authorized=False)


def inspect_offline(installation):
    """Reuse the DC03 owner and DB06 history check for a real installation."""
    from contextlib import closing
    from pathlib import Path
    import sqlite3
    import migration_runner as runner
    from dc03_runtime import maintenance
    with maintenance(installation) as dbpath:
        path=Path(dbpath).absolute()
        if path.parent!=Path(installation.root).absolute():
            raise StorageError('retention installation layout')
        profile=next((k for k,v in runner.APPLICATION_ID.items()
                      if v==installation.application_id),None)
        if profile is None:
            raise StorageError('unknown retention profile')
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,autocommit=True)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            try:
                if runner.inspect(db,profile)[1]!=installation.version or installation.version<9:
                    raise StorageError('retention schema version mismatch')
                return inspect_retention(db,profile)
            finally:
                db.execute('ROLLBACK')


# Proposed authority matrix. This is a reviewable model, not an access
# control provider. Scope and role assertions are synthetic inputs only.
MATRIX_VERSION='P-03/authority/candidate-1'
# Exact scope kinds, no implicit inheritance from school/installation.
# Entries express who MAY REQUEST review, never who may perform a mutation.
_RULES=(
    ('unsubmitted_work','assignment','student','export-review'),
    ('unsubmitted_work','assignment','teacher','export-review'),
    ('pending_submission','assignment','student','export-review'),
    ('pending_submission','assignment','teacher','export-review'),
    ('confirmed_bundle','assignment','student','export-review'),
    ('confirmed_bundle','assignment','teacher','export-review'),
    ('confirmed_bundle','assignment','retention_officer','purge-review'),
    ('official_school_record','assignment','teacher','export-review'),
    ('official_school_record','assignment','retention_officer','archive-review'),
    ('official_school_record','assignment','retention_officer','purge-review'),
    ('scientific_evidence','assignment','student','export-review'),
    ('scientific_evidence','assignment','teacher','export-review'),
    ('checkpoint','assignment','retention_officer','purge-review'),
    ('scientific_journal','assignment','retention_officer','purge-review'),
    ('exchange_ledger','session','retention_officer','compact-review'),
    ('quarantine','installation','retention_officer','purge-review'),
    ('diagnostic_log','installation','operator','rotate-review'),
    ('teacher_backup','installation','operator','restore-review'),
    ('teacher_backup','installation','retention_officer','rotation-review'),
    ('pack_asset','installation','operator','gc-review'),
)
_PROTECTED=('unsubmitted_work','pending_submission')
_SCOPE_KINDS=('assignment','session','installation')


def authority_matrix():
    """Fresh, versioned representation pinned to the existing policy digest."""
    record=dict(version=MATRIX_VERSION,policy_digest=policy_record()['digest'],
                source_blob=POLICY_SOURCE_BLOB,status='PROPOSED',
                rules=[dict(category=c,scope=s,role=r,request=a) for c,s,r,a in _RULES],
                default='deny',authority_provider_qualified=False)
    raw=json.dumps(record,sort_keys=True,separators=(',',':')).encode('ascii')
    return dict(json.loads(raw),digest=hashlib.sha256(raw).hexdigest())


def _scope_valid(scope):
    # (kind, installation-id, exact object-id). Opaque UUID bytes, not names.
    # An installation scope uses the same identity in both positions.
    return (type(scope) is tuple and len(scope)==3 and type(scope[0]) is str
            and scope[0] in _SCOPE_KINDS and all(type(v) is bytes and
            len(v)==16 and v!=bytes(16) for v in scope[1:])
            and (scope[0]!='installation' or scope[1]==scope[2]))


def assess_authority(*,category,request,role,actor_scope,target_scope,
                     policy_digest,matrix_digest,claimed_status='PROPOSED',
                     protected=False,hold=False):
    """Pure candidate decision. Never grants actual permissions.

    Exact match of caller-provided fixture scopes demonstrates a rule shape
    only. Real identity, school membership, ownership, holds, reconciliation
    and approval must come from qualified authorities in later increments.
    Caller claims of ratification are rejected, not promoted to approval.
    Output intentionally excludes scope ids and payloads.
    """
    matrix=authority_matrix()
    blockers=set(BLOCKERS)
    reasons=[]
    strings=(category,request,role,policy_digest,matrix_digest,claimed_status)
    valid=all(type(v) is str and 0<len(v)<=128 for v in strings)
    if not valid or type(protected) is not bool or type(hold) is not bool:
        reasons.append('invalid-request')
    else:
        if policy_digest!=matrix['policy_digest'] or matrix_digest!=matrix['digest']:
            reasons.append('version-mismatch')
        if claimed_status!='PROPOSED':
            reasons.append('ratification-claim-unverified')
        if not _scope_valid(actor_scope) or not _scope_valid(target_scope):
            reasons.append('invalid-scope')
        elif actor_scope!=target_scope:
            reasons.append('scope-mismatch')
        elif (category,target_scope[0],role,request) not in _RULES:
            reasons.append('no-candidate-rule')
        if request in ('purge-review','compact-review','rotation-review','gc-review','rotate-review'):
            if category in _PROTECTED or protected:
                reasons.append('protected-record')
            if hold:
                reasons.append('hold-present')
    blockers.update(reasons)
    # "review compatible" only means the proposal contains such a rule.
    # Even a compatible review request does not authenticate or authorize.
    return dict(matrix_version=MATRIX_VERSION,policy_status='PROPOSED',
                candidate_review_compatible=not reasons,
                decision='DENY',reasons=sorted(set(reasons)),blockers=sorted(blockers),
                authorized=False,delete_authorized=False,export_authorized=False,
                quota_release_authorized=False)


# R2: closed synthetic catalogue, not a database or user-data export API.
# Fixed local fixture identities are deliberately unrelated to real IDs.
FIXTURE_EXPORT_VERSION='P-03/export-fixture/1'
_FIXTURE_SCOPE=('assignment',b'F'*16,b'A'*16)
_FIXTURE_ACTORS={'fixture-owner':'student','fixture-peer':'student','fixture-teacher':'teacher'}
_FIXTURE_ROWS={
    'unsubmitted_work':dict(state='draft',revision_count=1,evidence_count=2),
    'pending_submission':dict(state='pending_delivery',revision_count=1,evidence_count=2),
    'confirmed_bundle':dict(state='received',revision_count=1,evidence_count=2),
    'official_school_record':dict(state='official',evaluation_count=1,revision_count=2),
    'scientific_evidence':dict(state='captured',evidence_count=2),
}
# Deliberate synthetic sensitive fields exercise the projection boundary.
_FIXTURE_PRIVATE=dict(student_name='SYNTHETIC_NAME_DO_NOT_EXPORT',
                      external_id='SYNTHETIC_ID_DO_NOT_EXPORT',
                      report_body='SYNTHETIC_BODY_DO_NOT_EXPORT',
                      raw_evidence='SYNTHETIC_EVIDENCE_DO_NOT_EXPORT',
                      score=17,secret='SYNTHETIC_SECRET_DO_NOT_EXPORT')
_EXPORT_FIELDS={
    'unsubmitted_work':('state','revision_count','evidence_count'),
    'pending_submission':('state','revision_count','evidence_count'),
    'confirmed_bundle':('state','revision_count','evidence_count'),
    'official_school_record':('state','evaluation_count','revision_count'),
    'scientific_evidence':('state','evidence_count'),
}


def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')


def _digest(value):
    return hashlib.sha256(_canonical(value)).hexdigest()


def export_fixture(*,actor,category,actor_scope,target_scope,fields,
                   request_id,policy_digest,matrix_digest,claimed_status='PROPOSED'):
    """Only predefined synthetic records. No DB, file, network or raw input.

    Receipt is deterministic and diagnostic, not signed, durable, or an
    operational approval. A compatible fixture can simulate a projection
    while R1's actual export decision remains DENY.
    """
    matrix=authority_matrix()
    reasons=[]
    # No caller-supplied payload or arbitrary field mapping is accepted.
    # Do not echo arbitrary identifiers, role claims or invalid field names.
    valid=(type(actor) is str and actor in _FIXTURE_ACTORS and
           type(category) is str and category in _FIXTURE_ROWS and
           type(request_id) is int and 1<=request_id<=1000000)
    if not valid:
        reasons.append('unknown-fixture-request')
    if not _scope_valid(actor_scope) or not _scope_valid(target_scope):
        reasons.append('invalid-scope')
    elif actor_scope!=_FIXTURE_SCOPE or target_scope!=_FIXTURE_SCOPE:
        reasons.append('outside-fixture-scope')
    if (type(fields) is not tuple or not 1<=len(fields)<=3 or
            not all(type(v) is str and 0<len(v)<=32 for v in fields)):
        reasons.append('invalid-field-selection')
    elif len(set(fields))!=len(fields):
        reasons.append('duplicate-field')
    elif valid and not set(fields)<=set(_EXPORT_FIELDS[category]):
        reasons.append('field-not-allowlisted')
    if valid:
        decision=assess_authority(category=category,request='export-review',
                    role=_FIXTURE_ACTORS[actor],actor_scope=actor_scope,target_scope=target_scope,
                    policy_digest=policy_digest,matrix_digest=matrix_digest,claimed_status=claimed_status)
        reasons.extend(decision['reasons'])
        # Same assignment does not imply individual ownership.
        if actor=='fixture-peer':
            reasons.append('fixture-subject-mismatch')
    if reasons:
        receipt=dict(schema=FIXTURE_EXPORT_VERSION,outcome='DENIED',
                     policy_digest=matrix['policy_digest'],matrix_digest=matrix['digest'],
                     reasons=sorted(set(reasons)),request_digest=None,payload_digest=None,
                     field_count=0,synthetic_only=True,export_authorized=False,
                     delete_authorized=False,quota_release_authorized=False)
        return dict(projection=None,receipt=dict(receipt,receipt_digest=_digest(receipt)))
    row={**_FIXTURE_ROWS[category],**_FIXTURE_PRIVATE}
    projection={key:row[key] for key in sorted(fields)}
    # Bind exact synthetic request, fixture scope and projection without
    # recording personal identifiers or arbitrary user-controlled strings.
    request=dict(schema=FIXTURE_EXPORT_VERSION,request_id=request_id,actor=actor,
                 category=category,scope='fixture-assignment-A',fields=sorted(fields),
                 policy_digest=matrix['policy_digest'],matrix_digest=matrix['digest'])
    receipt=dict(schema=FIXTURE_EXPORT_VERSION,outcome='FIXTURE_PROJECTED',
                 policy_digest=matrix['policy_digest'],matrix_digest=matrix['digest'],
                 reasons=[],request_digest=_digest(request),payload_digest=_digest(projection),
                 field_count=len(projection),synthetic_only=True,export_authorized=False,
                 delete_authorized=False,quota_release_authorized=False)
    return dict(projection=projection,receipt=dict(receipt,receipt_digest=_digest(receipt)))


# R3 is deliberately fixture-only: no real subject identifiers, payloads,
# authorization tokens, DELETE statements or runtime activation capability.
LEDGER_VERSION='P-03/suppression-fixture/1'
MAX_DECISIONS=64
MAX_DECISION_BYTES=4096
_FIXTURE_RECORDS=((1,'confirmed_bundle',1),(2,'pending_submission',0),
                  (3,'official_school_record',0),(4,'confirmed_bundle',0))
_ACTIONS=('request-review','hold','cancel-review')
GENESIS='0'*64


def _fixture_event(snapshot,sequence,previous,subject,action):
    from local_cas import hash_name
    hash_name(snapshot);hash_name(previous)
    if type(sequence) is not int or not 1<=sequence<=MAX_DECISIONS:
        raise StorageError('fixture decision sequence')
    if type(subject) is not int or subject not in (1,2,3,4) or type(action) is not str or action not in _ACTIONS:
        raise StorageError('fixture decision contract')
    matrix=authority_matrix()
    record=dict(schema=LEDGER_VERSION,sequence=sequence,previous=previous,
                snapshot=snapshot,subject=subject,action=action,
                policy_digest=matrix['policy_digest'],matrix_digest=matrix['digest'],
                synthetic_only=True,delete_authorized=False)
    return dict(record,digest=_digest(record))


def _read_fixture_ledger(root,*,snapshot,expected_anchor):
    from dc03_owner import MARKER
    from storage_consistent_backup import _private,require
    from local_cas import hash_name
    import os
    hash_name(snapshot)
    require(type(expected_anchor) is tuple and len(expected_anchor)==2 and
            type(expected_anchor[0]) is int and 0<=expected_anchor[0]<=MAX_DECISIONS,
            'fixture ledger anchor')
    hash_name(expected_anchor[1])
    _private(root,True)
    names=[]
    with os.scandir(root) as entries:
        for entry in entries:
            if entry.name==MARKER: continue
            names.append(entry.name)
            require(len(names)<=MAX_DECISIONS,'fixture ledger bound')
    names.sort()
    require(names==[f'decision-{i:06}.json' for i in range(1,len(names)+1)],
            'fixture ledger layout or interrupted publication')
    previous=GENESIS
    records=[]
    for i,name in enumerate(names,1):
        path=root/name
        _private(path)
        with path.open('rb') as fd: raw=fd.read(MAX_DECISION_BYTES+1)
        require(len(raw)<=MAX_DECISION_BYTES,'fixture ledger record bound')
        try:
            row=json.loads(raw)
            require(type(row) is dict and _canonical(row)==raw,'fixture ledger encoding')
            expected=_fixture_event(snapshot,i,previous,row['subject'],row['action'])
        except (ValueError,TypeError,KeyError,RecursionError) as e:
            raise StorageError('fixture ledger record invalid') from e
        require(_canonical(expected)==raw,'fixture ledger chain mismatch')
        previous=row['digest'];records.append(row)
    require((len(records),previous)==expected_anchor,'fixture ledger anchor mismatch')
    return records


def append_fixture_decision(directory,*,snapshot,expected_anchor,subject,action,policy):
    """Persist a synthetic decision under a separately owned private root.

    Caller must retain new anchor outside backup/ledger. An old anchor
    cannot resume a newer ledger; interrupted files are never promoted.
    """
    from pathlib import Path
    from dc03_owner import InstallationOwner
    from storage_consistent_backup import _open_private,require
    from storage_inventory import inventory
    from storage_quota import Bytes,admit
    import migration_durability as durability
    root=Path(directory).absolute()
    with InstallationOwner(root):
        records=_read_fixture_ledger(root,snapshot=snapshot,expected_anchor=expected_anchor)
        row=_fixture_event(snapshot,len(records)+1,expected_anchor[1],subject,action)
        raw=_canonical(row)
        require(len(raw)<=MAX_DECISION_BYTES,'fixture ledger record bound')
        state=inventory(root,db_name='candidate.sqlite')
        admit(policy,state.used,Bytes(),Bytes(other=len(raw)),free_bytes=state.free_bytes)
        target=root/f'decision-{row["sequence"]:06}.json'
        partial=root/'decision.partial'
        with _open_private(partial) as fd:
            require(fd.write(raw)==len(raw),'short fixture decision write')
        # DB06 publication never overwrites an existing record.
        durability.publish_backup(partial,target)
        return (row['sequence'],row['digest'])


def reconcile_fixture_restore(ledger,backup,recovery,*,expected_anchor,
                              expected_backup_digest,expected_restore_digest):
    """Verify exact ST11 fixture restoration and compute a simulated view.

    Requires a separate current ledger and externally supplied expected
    anchor/receipts. No real data is removed, hidden, exported or activated.
    The fixed synthetic table exists only in integration fixtures.
    """
    from pathlib import Path
    from contextlib import closing
    import sqlite3
    from dc03_owner import InstallationOwner,MARKER
    from dc02_connection_factory import Installation
    from storage_consistent_backup import _target,_private,_verify_owned,require,MAX_RECORD
    from storage_gc_audit import _fingerprint,audit_owned
    import migration_runner as runner
    from local_cas import hash_name
    log,src,dest=(Path(x).absolute() for x in (ledger,backup,recovery))
    _target(log,src,False);_target(log,dest,False);_target(src,dest,False)
    with InstallationOwner(log),InstallationOwner(src),InstallationOwner(dest):
        records=_read_fixture_ledger(log,snapshot=expected_backup_digest,expected_anchor=expected_anchor)
        backup_record=_verify_owned(src,expected_digest=expected_backup_digest)
        receipt_path=dest/'restored.json'
        _private(receipt_path)
        with receipt_path.open('rb') as fd: raw=fd.read(MAX_RECORD+1)
        require(len(raw)<=MAX_RECORD and hashlib.sha256(raw).hexdigest()==hash_name(expected_restore_digest),
                'fixture restore receipt mismatch')
        receipt=json.loads(raw)
        require(type(receipt) is dict and _canonical(receipt)==raw and
                receipt.get('schema')=='vl-restore-candidate/1' and
                receipt.get('backup_digest')==expected_backup_digest and
                receipt.get('profile')==backup_record['profile'] and
                receipt.get('version')==backup_record['version'] and
                receipt.get('journal')=='delete' and
                receipt.get('activation_authorized') is False and
                receipt.get('delete_authorized') is False and
                receipt.get('quota_release_authorized') is False,
                'fixture restore policy mismatch')
        root=dest/'candidate';_private(root,True)
        require(not (root/MARKER).exists(),'fixture candidate must remain inactive')
        dbfile=root/'candidate.sqlite';_private(dbfile)
        n=backup_record['database']['bytes']
        require(_fingerprint(dbfile,n)==dict(bytes=n,sha256=backup_record['database']['sha256']),
                'fixture restored database mismatch')
        require(not any(Path(str(dbfile)+s).exists() for s in ('-wal','-shm','-journal')),
                'fixture restored database sidecar')
        install=Installation(root,Path(dbfile.name),runner.APPLICATION_ID[receipt['profile']],receipt['version'],'delete')
        report=audit_owned(install,dbfile)
        require(report['observation_digest']==receipt.get('reconciliation_digest') and
                not(report['missing'] or report['size_mismatch'] or report['content_digest_mismatch'] or
                    report['unknown_entries'] or report['unregistered_observed']),
                'fixture restore reconciliation changed')
        with closing(sqlite3.connect(dbfile.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
            db.execute('PRAGMA query_only=ON')
            rows=db.execute('SELECT subject,category,reconciled FROM st12_retention_fixture ORDER BY subject LIMIT 5').fetchall()
        require(tuple(rows)==_FIXTURE_RECORDS,'fixture catalogue mismatch')
        state={subject:dict(category=category,reconciled=bool(reconciled),requested=False,hold=False)
               for subject,category,reconciled in rows}
        for event in records:
            item=state[event['subject']]
            if event['action']=='hold': item['hold']=True
            elif event['action']=='cancel-review': item['requested']=False
            else: item['requested']=True
        # A hold is sticky in this prototype; official and pending are
        # always preserved. Even a reconciled confirmed row is only a
        # candidate for simulated suppression, never an executed deletion.
        simulated=[];preserved=[]
        for subject,item in sorted(state.items()):
            if (item['category']=='confirmed_bundle' and item['reconciled'] and
                    item['requested'] and not item['hold']):
                simulated.append(subject)
            else: preserved.append(subject)
        return dict(schema=LEDGER_VERSION,snapshot=expected_backup_digest,
                    anchor=list(expected_anchor),simulated_suppression=simulated,
                    preserved=preserved,synthetic_only=True,complete=False,
                    activation_authorized=False,delete_authorized=False,
                    export_authorized=False,quota_release_authorized=False)
